"""Generate 24 months of raw exports for a distribution company, with realistic file problems.

Creates data/raw/<month>/ with sales.csv, expenses.csv, targets.csv and headcount.csv, plus
data/raw/exchange_rates.csv. The same raw rows, unchanged, are loaded as text into the staging
database data/staging.db. Fixed seed.

    python generate_data.py

The business scenario and the file problems are set in src/scenario.py.
"""
import shutil
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
RAW, DB = ROOT / "data" / "raw", ROOT / "data" / "staging.db"
sys.path.insert(0, str(ROOT / "src"))
import scenario as pp  # noqa: E402

MONTHS = [str(m) for m in pd.period_range("2024-01", "2025-12", freq="M")]
MONTHLY_SALES, INVOICES = 1_150_000, 2_400
EXPENSES = {"Salaries": 0.052, "Transport": 0.038, "Rent": 0.017, "Marketing": 0.013, "Utilities": 0.007}   # share of sales
CUSTOMERS = ["Retail shop", "Minimart", "Wholesaler", "Restaurant", "Market stall"]
rng = np.random.default_rng(20251204)


def make_sales(i, month):
    days = pd.date_range(f"{month}-01", periods=pd.Period(month).days_in_month)
    days = days[days.day_of_week < 6]
    names, groups = list(pp.BRANCHES), list(pp.PRODUCTS)
    bw = np.array([pp.BRANCHES[b][0] * pp.sales_factor(b, i) for b in names])
    gw = np.array([s + d * i / 23 for s, d, _ in pp.PRODUCTS.values()])
    level = MONTHLY_SALES * 1.006 ** i * pp.SEASON[int(month[5:]) - 1] * bw.sum()
    n = rng.poisson(INVOICES * 1.004 ** i)
    branch, group = rng.choice(names, n, p=bw / bw.sum()), rng.choice(groups, n, p=gw / gw.sum())
    value = rng.lognormal(0, 0.6, n)
    value = value / value.sum() * level * rng.normal(1, 0.012)
    margin = np.array([pp.PRODUCTS[g][2] for g in group]) + rng.normal(0, 0.02, n)
    df = pd.DataFrame({"invoice_date": np.sort(rng.choice(days, n)), "branch": branch, "product_group": group,
                       "customer_type": rng.choice(CUSTOMERS, n, p=[.34, .18, .16, .14, .18]),
                       "quantity": np.maximum(1, (value / rng.uniform(4, 16, n)).round()).astype(int),
                       "net_sales_usd": value.round(2), "cost_usd": (value * (1 - margin)).round(2)})
    df.insert(0, "invoice_no", [f"INV-{month.replace('-', '')}-{k:05d}" for k in range(1, n + 1)])
    return df


def make_expenses(i, month, rate):
    rows = []
    for b, (share, _) in pp.BRANCHES.items():
        for kind, pct in EXPENSES.items():
            total = MONTHLY_SALES * 1.005 ** i * share * pct * pp.expense_factor(b, kind, i) * rng.normal(1, 0.03)
            parts = {"Transport": 6, "Marketing": 3, "Utilities": 2}.get(kind, 1)
            for w in rng.dirichlet(np.full(parts, 8)):
                khr = kind in ("Transport", "Utilities") and rng.random() < 0.6
                day = 25 if kind == "Salaries" else int(rng.integers(1, 28))
                rows.append((f"{month}-{day:02d}", b, kind, round(total * w * rate, -2) if khr else round(total * w, 2), "KHR" if khr else "USD"))
    return pd.DataFrame(rows, columns=["expense_date", "branch", "expense_type", "amount", "currency"]).sort_values("expense_date", ignore_index=True)


def make_targets(i, month):
    share = np.array([s for s, _ in pp.BRANCHES.values()])
    sales = MONTHLY_SALES * 1.006 ** i * pp.SEASON[int(month[5:]) - 1] * share
    return pd.DataFrame({"branch": list(pp.BRANCHES), "sales_target_usd": sales.round(-2),
                         "gross_margin_target_pct": 20.5, "expense_budget_usd": (MONTHLY_SALES * 1.005 ** i * share * 0.129).round(-2)})


def make_headcount(i, staff):
    rows = []
    for b in pp.BRANCHES:
        start = staff[b]
        leavers = int(rng.binomial(start, pp.leaver_rate(b, i)))
        hires = int(rng.poisson(leavers * 0.9 + 0.18))
        staff[b] = start + hires - leavers
        rows.append((b, start, hires, leavers, staff[b]))
    return pd.DataFrame(rows, columns=["branch", "headcount_start", "hires", "leavers", "headcount_end"])


def load_staging(con):
    """Append every raw file to a staging table exactly as it arrived: all columns as text."""
    for path in sorted(RAW.glob("*/*.csv")):
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        df.insert(0, "source_month", path.parent.name)
        df.insert(1, "source_file", path.name)
        df.to_sql("stg_" + path.stem.replace("_late", ""), con, if_exists="append", index=False)
    pd.read_csv(RAW / "exchange_rates.csv").to_sql("exchange_rates", con, if_exists="append", index=False)


def main():
    if RAW.exists():
        shutil.rmtree(RAW)
    RAW.mkdir(parents=True)
    rates, rate = [], 4_100.0
    staff = {b: n for b, (_, n) in pp.BRANCHES.items()}
    for i, month in enumerate(MONTHS):
        rate = round(float(np.clip(rate + 0.3 * (4_060 - rate) + rng.normal(0, 14), 3_990, 4_140)))
        rates.append((month, rate))
        files = {"sales": make_sales(i, month), "expenses": make_expenses(i, month, rate),
                 "targets": make_targets(i, month), "headcount": make_headcount(i, staff)}
        (RAW / month).mkdir()
        for name, df in pp.as_delivered(month, files, rng).items():
            df.to_csv(RAW / month / f"{name}.csv", index=False)
    pd.DataFrame(rates, columns=["month", "khr_per_usd"]).to_csv(RAW / "exchange_rates.csv", index=False)
    DB.unlink(missing_ok=True)
    con = sqlite3.connect(DB)
    con.executescript((ROOT / "sql" / "schema.sql").read_text(encoding="utf-8"))
    load_staging(con)
    con.commit()
    for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        print(f"{name:<16}{con.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0]:>8,} rows")
    con.close()
    print(f"\n{len(MONTHS)} monthly folders in data/raw/")


if __name__ == "__main__":
    main()
