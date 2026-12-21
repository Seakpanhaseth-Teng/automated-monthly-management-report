"""Automated checks: the SQL queries and the report script against the data and the known file problems.

    python src/run_checks.py [--show]
"""
import sys

import pandas as pd

import build_report as br
import scenario as pp
from sql_runner import connect, run_all, titles

failures = 0


def check(name, ok, detail=""):
    global failures
    failures += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))


def found(month, check_name):
    log = br.ALL_LOGS[month].frame()
    return (log.check == check_name).any()


def main():
    r = run_all(connect())
    if "--show" in sys.argv:
        pd.set_option("display.width", 200, "display.max_columns", 30, "display.max_rows", 100)
        for key, title in titles().items():
            print(f"\n=== {key} {title}\n{r[key].to_string(index=False)}")
    facts, products, expense_types, _ = br.load_history("2025-12")
    t = br.totals(facts)

    print("Integrity")
    q = r["Q12"].set_index("source_month")
    check("SQL and the Python script give the same net sales in all 24 months", (q.clean_net_sales - t.sales.round(2)).abs().max() < 0.05)
    check("Every raw row is accounted for", (q.raw_rows == q.repeats_removed + q.outside_month_removed + q.clean_rows).all())
    check("Company totals equal the sum of branches", abs(facts.sales.sum() - t.sales.sum()) < 0.01)

    print("\nKnown file problems, found by build_report.py in the right month")
    expected = {m: {"Column order changed"} for m in pp.SHUFFLED}
    add = lambda m, c: expected.setdefault(m, set()).add(c)  # noqa: E731
    for m in br.ALL_LOGS:
        if m >= pp.RENAMED_FROM:
            add(m, "Column renamed")
    for m in pp.DUPLICATES:
        add(m, "Repeated invoice")
    for m in pp.BRANCH_SPELLING:
        add(m, "Branch name variant")
    for m in pp.DAY_FIRST_DATES:
        add(m, "Date format changed")
    for m in pp.THOUSANDS_SEPARATOR:
        add(m, "Number stored as text")
    add(pp.LATE_FILE[0], "Late file")
    add(pp.LATE_FILE[0], "Repeated invoice")
    add(pp.MISSING_TARGET[0], "Target missing")
    add(pp.MISSING_HEADCOUNT, "File missing")
    add(pp.WRONG_MONTH_ROWS[0], "Date outside the month")
    add(pp.EXPENSE_TYPO[0], "Unusual amount")
    actual = {m: set(log.frame().check) for m, log in br.ALL_LOGS.items()}
    actual = {m: c for m, c in actual.items() if c}
    missed = {m: expected[m] - actual.get(m, set()) for m in expected if expected[m] - actual.get(m, set())}
    extra = {m: actual[m] - expected.get(m, set()) for m in actual if actual[m] - expected.get(m, set())}
    check("Every known file problem is found", not missed, str(missed) if missed else "")
    check("No false alarms in other months", not extra, str(extra) if extra else "")
    log = br.ALL_LOGS["2024-11"].frame()
    check("Repeated rows counted exactly", log.loc[log.check == "Repeated invoice", "rows"].sum() == pp.DUPLICATES["2024-11"])
    log = br.ALL_LOGS[pp.LATE_FILE[0]].frame()
    check("Late file overlap counted exactly", log.loc[log.check == "Repeated invoice", "rows"].sum() == pp.LATE_FILE[2])
    check("SQL finds the same repeats", set(r["Q06"].source_month) == set(pp.DUPLICATES) | {pp.LATE_FILE[0]})
    check("SQL finds the missing target", r["Q10"].values.tolist() == [list(pp.MISSING_TARGET)])
    check("SQL ranks the typo first", tuple(r["Q09"].iloc[0][["source_month", "branch", "expense_type"]]) == pp.EXPENSE_TYPO[:3])

    print("\nBusiness patterns")
    b = facts.assign(pct=100 * facts.sales / facts.sales_target_usd - 100).pivot(index="month", columns="branch", values="pct")
    check("Siem Reap below target every month from July 2025", (b.loc["2025-07":, "Siem Reap"] < 0).all() and b.loc["2025-09":, "Siem Reap"].mean() < -12)
    mix = products.assign(share=products.net_sales_usd / products.groupby("month").net_sales_usd.transform("sum"))
    a, z = mix[mix.month == "2024-01"].set_index("product_group"), mix[mix.month == "2025-12"].set_index("product_group")
    effect = 100 * ((z.share - a.share) * (a.net_sales_usd - a.cost_usd) / a.net_sales_usd).sum()
    change = t.margin.iloc[-1] - t.margin.iloc[0]
    check("Margin falls and product mix explains most of it", change < -1.2 and effect / change > 0.7, f"{change:.2f} points, mix {effect:.2f}")
    bt = expense_types[(expense_types.branch == "Battambang") & (expense_types.expense_type == "Transport")].set_index("month").usd
    check("Battambang transport roughly doubles", bt["2025-12"] > 1.8 * bt[:"2025-03"].mean())
    k = facts[facts.branch == "Kandal"].set_index("month")
    rate = k.leavers / ((k.headcount_start + k.headcount_end) / 2)
    check("Kandal turnover jumps from May 2025", rate["2025-05":"2025-10"].mean() > 3 * rate[:"2025-04"].mean())
    notes = dict(br.write_commentary("2025-12", t, facts, products, expense_types, br.ALL_LOGS["2025-12"]))
    check("December commentary names Siem Reap, the typo and the data warning",
          "Siem Reap" in notes.get("Branch to watch", "") and "Utilities" in notes.get("Expenses", "") and "Data warning" in notes)
    print(f"\n{'All checks passed.' if not failures else f'{failures} check(s) failed.'}")
    sys.exit(failures > 0)


if __name__ == "__main__":
    main()
