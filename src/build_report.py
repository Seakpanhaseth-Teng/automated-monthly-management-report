"""Build the monthly management report from the raw exports.

    python src/build_report.py 2025-12
    python src/build_report.py 2025-12 --out reports

Writes Management_Report_<month>.xlsx (five sheets) and Validation_Log_<month>.csv.
Business rules are in docs/report_spec.md. Exit code 1 means the report could not be built.

How it works: load and standardize -> validate -> calculate -> write.
Every correction is written to the validation log. Nothing is changed silently.
"""
import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

PROJECT = Path(__file__).resolve().parent.parent
RAW = PROJECT / "data" / "raw"
FIRST_MONTH = "2024-01"

# ------------------------------------------------------------------ rules (docs/report_spec.md)
BRANCHES = ["Phnom Penh", "Kandal", "Siem Reap", "Battambang", "Kampong Cham", "Preah Sihanouk", "Takeo", "Banteay Meanchey"]
BRANCH_ALIASES = {"Sihanoukville": "Preah Sihanouk", "Kompong Cham": "Kampong Cham", "B. Meanchey": "Banteay Meanchey"}
COLUMN_ALIASES = {"sales_amount": "net_sales_usd"}
COLUMNS = {
    "sales": ["invoice_no", "invoice_date", "branch", "product_group", "customer_type", "quantity", "net_sales_usd", "cost_usd"],
    "expenses": ["expense_date", "branch", "expense_type", "amount", "currency"],
    "targets": ["branch", "sales_target_usd", "gross_margin_target_pct", "expense_budget_usd"],
    "headcount": ["branch", "headcount_start", "hires", "leavers", "headcount_end"],
}
NUMBERS = {"quantity", "net_sales_usd", "cost_usd", "amount", "sales_target_usd", "gross_margin_target_pct",
           "expense_budget_usd", "headcount_start", "hires", "leavers", "headcount_end"}
OUTLIER_TIMES = 10                      # an expense this many times the usual amount is flagged
TURNOVER_LIMIT = 2.5                    # % of average staff leaving in one month
ALL_LOGS = {}                           # every month's log from the last run, used by run_checks.py


@dataclass
class Log:
    """The validation log. ERROR = report is incomplete, WARNING = a person must check, INFO = fixed safely."""
    rows: list = field(default_factory=list)

    def add(self, level, file, check, detail, action, rows=0):
        self.rows.append({"level": level, "file": file, "check": check, "rows": int(rows), "detail": detail, "action": action})

    def frame(self):
        df = pd.DataFrame(self.rows, columns=["level", "file", "check", "rows", "detail", "action"])
        return df.sort_values("level", key=lambda s: s.map({"ERROR": 0, "WARNING": 1, "INFO": 2}), kind="stable", ignore_index=True)


# ---------------------------------------------------------------- 1. load and standardize
def read_file(month, name, kind, log):
    """Read one export as text and give it the standard column names, branch names and types."""
    df = pd.read_csv(RAW / month / f"{name}.csv", dtype=str, keep_default_na=False)
    file = f"{name}.csv"
    renamed = {c: COLUMN_ALIASES[c] for c in df.columns if c in COLUMN_ALIASES}
    if renamed:
        df = df.rename(columns=renamed)
        log.add("INFO", file, "Column renamed", ", ".join(f"{a} = {b}" for a, b in renamed.items()), "Mapped to the standard name", len(df))
    missing = [c for c in COLUMNS[kind] if c not in df.columns]
    if missing:
        raise SystemExit(f"{month}/{file}: required column missing: {', '.join(missing)}. Ask the sender for a correct file.")
    if [c for c in df.columns if c in COLUMNS[kind]] != COLUMNS[kind]:
        log.add("INFO", file, "Column order changed", "Columns are not in the usual order", "Read by name, not by position", len(df))
    df = df[COLUMNS[kind]].copy()

    tidy = df.branch.str.strip().replace(BRANCH_ALIASES)
    changed = tidy != df.branch
    if changed.any():
        names = ", ".join(f"'{a}' = {b}" for a, b in sorted(set(zip(df.branch[changed], tidy[changed]))))
        log.add("INFO", file, "Branch name variant", names, "Mapped to the official name", changed.sum())
    df["branch"] = tidy
    unknown = ~df.branch.isin(BRANCHES)
    if unknown.any():
        log.add("ERROR", file, "Unknown branch", ", ".join(sorted(set(df.branch[unknown]))), "Rows left out of the report", unknown.sum())
        df = df[~unknown].copy()

    for col in [c for c in df.columns if c in NUMBERS]:
        commas = df[col].str.contains(",")
        if commas.any():
            log.add("INFO", file, "Number stored as text", f"{col} uses a thousands separator", "Converted to a number", commas.sum())
        df[col] = pd.to_numeric(df[col].str.replace(",", ""), errors="coerce")
        if df[col].isna().any():
            log.add("ERROR", file, "Missing or invalid number", col, "Rows left out of the report", df[col].isna().sum())
            df = df[df[col].notna()].copy()
    for col in [c for c in df.columns if c.endswith("_date")]:
        day_first = df[col].str.fullmatch(r"\d{2}/\d{2}/\d{4}")
        if day_first.any():
            log.add("INFO", file, "Date format changed", f"{col} uses DD/MM/YYYY", "Converted, day first", day_first.sum())
        iso = pd.to_datetime(df[col].where(~day_first), format="%Y-%m-%d", errors="coerce")
        df[col] = iso.fillna(pd.to_datetime(df[col].where(day_first), format="%d/%m/%Y", errors="coerce"))
        if df[col].isna().any():
            log.add("ERROR", file, "Invalid date", col, "Rows left out of the report", df[col].isna().sum())
            df = df[df[col].notna()].copy()
    return df


def load_month(month, log):
    """Load all files of one month. Returns a dictionary; a missing optional file is None."""
    folder, data = RAW / month, {}
    for kind in COLUMNS:
        if (folder / f"{kind}.csv").exists():
            data[kind] = read_file(month, kind, kind, log)
        elif kind in ("sales", "expenses"):
            raise SystemExit(f"{month}: {kind}.csv is missing. The report cannot be built without it.")
        else:
            data[kind] = None
            log.add("ERROR", f"{kind}.csv", "File missing", "The file was not delivered", "Related KPIs show 'n/a'. Ask for the file")
    late = folder / "sales_late.csv"
    if late.exists():
        extra = read_file(month, "sales_late", "sales", log)
        log.add("WARNING", "sales_late.csv", "Late file", f"Adds sales from {extra.invoice_date.min():%d %b} to {extra.invoice_date.max():%d %b}",
                "Added to the main file, then checked for repeated invoices", len(extra))
        data["sales"] = pd.concat([data["sales"], extra], ignore_index=True)
    return data


# ---------------------------------------------------------------- 2. validate
def validate(month, data, earlier_expenses, log):
    """Remove rows that break a rule, and flag values a person must check."""
    sales, period = data["sales"], pd.Period(month)
    repeated = sales.duplicated()
    if repeated.any():
        log.add("WARNING", "sales.csv", "Repeated invoice", f"Net sales of ${sales.net_sales_usd[repeated].sum():,.0f} would be counted twice",
                "First copy kept, others removed", repeated.sum())
        sales = sales[~repeated]
    conflict = sales.invoice_no.duplicated(keep=False)
    if conflict.any():
        log.add("WARNING", "sales.csv", "Same invoice number, different values", ", ".join(sales.invoice_no[conflict].unique()[:5]), "Kept. Ask the sender", conflict.sum())
    data["sales"] = sales
    for name, col, value in [("sales", "invoice_date", "net_sales_usd"), ("expenses", "expense_date", "amount")]:
        df = data[name]
        outside = df[col].dt.to_period("M") != period
        if outside.any():
            log.add("WARNING", f"{name}.csv", "Date outside the month", f"{df[col][outside].min():%d %b %Y}, total {df.loc[outside, value].sum():,.0f}",
                    "Left out. Finance decides which month they belong to", outside.sum())
        data[name] = df[~outside].copy()
    sales = data["sales"]
    bad = (sales.net_sales_usd <= 0) | (sales.quantity <= 0)
    if bad.any():
        log.add("WARNING", "sales.csv", "Zero or negative sale", "May be a return or an error", "Kept. Please check", bad.sum())
    # A long gap at the end usually means that part of the file is missing. Holidays are shorter than this.
    if (period.end_time - sales.invoice_date.max()).days > 4:
        log.add("ERROR", "sales.csv", "Month is incomplete", f"Last invoice is on {sales.invoice_date.max():%d %b}", "Ask for the rest of the month", 0)

    if earlier_expenses is not None:
        usual = earlier_expenses.groupby(["branch", "expense_type", "currency"]).amount.median().rename("usual")
        high = data["expenses"].join(usual, on=["branch", "expense_type", "currency"])
        for r in high[high.amount > OUTLIER_TIMES * high.usual].itertuples():
            log.add("WARNING", "expenses.csv", "Unusual amount", f"{r.branch}, {r.expense_type}: {r.amount:,.0f} {r.currency}. Usual amount is {r.usual:,.0f}",
                    "Kept. Check the invoice before sending the report", 1)
    h = data["headcount"]
    if h is not None:
        wrong = h.headcount_start + h.hires - h.leavers != h.headcount_end
        if wrong.any():
            log.add("WARNING", "headcount.csv", "Headcount does not add up", ", ".join(h.branch[wrong]), "Kept. Ask HR", wrong.sum())
    return data


def fill_targets(targets, previous, log):
    """A missing branch target would make the company total look too good, so use last month's target."""
    missing = [b for b in BRANCHES if targets is None or b not in set(targets.branch)]
    if not missing or previous is None:
        return targets
    log.add("WARNING", "targets.csv", "Target missing", ", ".join(missing), "Last month's target used as an estimate", len(missing))
    found = targets if targets is not None else previous.iloc[0:0]
    return pd.concat([found, previous[previous.branch.isin(missing)]], ignore_index=True)


# ---------------------------------------------------------------- 3. calculate
def load_history(month):
    """Prepare every month from the first one up to the report month. Only the report month's log is kept."""
    rates = pd.read_csv(RAW / "exchange_rates.csv").set_index("month").khr_per_usd
    facts, products, expense_types, earlier, targets = [], [], [], [], None
    for m in pd.period_range(FIRST_MONTH, month, freq="M").astype(str):
        log = Log()
        if not (RAW / m).is_dir():
            raise SystemExit(f"No folder for {m} in data/raw/. Run generate_data.py, or check the month.")
        if m not in rates.index:
            raise SystemExit(f"No exchange rate for {m} in exchange_rates.csv.")
        ALL_LOGS[m] = log
        data = load_month(m, log)
        data = validate(m, data, pd.concat(earlier[-6:]) if earlier else None, log)
        targets = fill_targets(data["targets"], targets, log)
        s, e = data["sales"], data["expenses"]
        earlier.append(e)
        e = e.assign(usd=e.amount.where(e.currency == "USD", e.amount / rates[m]))
        f = pd.DataFrame(index=pd.Index(BRANCHES, name="branch"))
        f["sales"], f["cost"] = s.groupby("branch").net_sales_usd.sum(), s.groupby("branch").cost_usd.sum()
        f["expenses"] = e.groupby("branch").usd.sum()
        f = f.join(targets.set_index("branch"))
        if data["headcount"] is not None:
            f = f.join(data["headcount"].set_index("branch"))
        else:
            f = f.reindex(columns=[*f.columns, *COLUMNS["headcount"][1:]])
        facts.append(f.reset_index().assign(month=m))
        products.append(s.groupby("product_group")[["net_sales_usd", "cost_usd"]].sum().reset_index().assign(month=m))
        expense_types.append(e.groupby(["branch", "expense_type"]).usd.sum().reset_index().assign(month=m))
    facts = pd.concat(facts, ignore_index=True)
    facts["gp"] = facts.sales - facts.cost
    facts["gp_target"] = facts.sales_target_usd * facts.gross_margin_target_pct / 100
    facts["profit"], facts["profit_target"] = facts.gp - facts.expenses, facts.gp_target - facts.expense_budget_usd
    return facts, pd.concat(products, ignore_index=True), pd.concat(expense_types, ignore_index=True), log


MONEY = ["sales", "gp", "expenses", "profit", "sales_target_usd", "gp_target", "expense_budget_usd", "profit_target"]


def totals(facts):
    """Company totals by month. Ratios are calculated from totals, never averaged across branches."""
    t = facts.groupby("month")[MONEY].sum()
    staff = facts.groupby("month")[["headcount_start", "headcount_end", "leavers"]].sum(min_count=len(BRANCHES))
    average = (staff.headcount_start + staff.headcount_end) / 2
    t["margin"], t["margin_target"] = 100 * t.gp / t.sales, 100 * t.gp_target / t.sales_target_usd
    t["headcount"], t["turnover"], t["sales_per_head"] = staff.headcount_end, 100 * staff.leavers / average, t.sales / average
    return t


def year_to_date(facts, month):
    """Year-to-date totals. Money adds up. Ratios are calculated again from the sums."""
    y = facts[(facts.month >= month[:4] + "-01") & (facts.month <= month)]
    t = y[MONEY].sum()
    t["margin"], t["margin_target"] = 100 * t.gp / t.sales, 100 * t.gp_target / t.sales_target_usd
    return t


def rag(kind, actual, target):
    """Green, Amber or Red, using the limits in docs/report_spec.md."""
    if pd.isna(actual) or pd.isna(target):
        return "n/a"
    if kind == "margin":                                        # percentage points below target
        gap = round(target - actual, 2)
        return "Green" if gap <= 0.2 else "Amber" if gap <= 1.0 else "Red"
    if kind == "turnover":                                      # the limit is a maximum
        return "Green" if actual <= target else "Amber" if actual <= target + 1.5 else "Red"
    ratio = round(actual / target, 4)
    if kind == "expenses":
        return "Green" if ratio <= 1.02 else "Amber" if ratio <= 1.07 else "Red"
    if kind == "profit":
        return "Green" if ratio >= 0.97 else "Amber" if ratio >= 0.90 else "Red"
    return "Green" if ratio >= 0.98 else "Amber" if ratio >= 0.93 else "Red"


KPIS = [  # name, kind, actual column, target column, number format
    ("Net sales (USD)", "sales", "sales", "sales_target_usd", "#,##0"), ("Gross profit (USD)", "sales", "gp", "gp_target", "#,##0"),
    ("Gross margin (%)", "margin", "margin", "margin_target", "0.0"), ("Operating expenses (USD)", "expenses", "expenses", "expense_budget_usd", "#,##0"),
    ("Operating profit (USD)", "profit", "profit", "profit_target", "#,##0"), ("Staff turnover (%)", "turnover", "turnover", None, "0.0"),
    ("Sales per employee (USD)", None, "sales_per_head", None, "#,##0"), ("Headcount at month end", None, "headcount", None, "#,##0"),
]


def branch_table(facts, month):
    f = facts[facts.month == month].copy()
    f["sales_pct"] = 100 * f.sales / f.sales_target_usd - 100
    f["margin"] = 100 * f.gp / f.sales
    f["expense_pct"] = 100 * f.expenses / f.expense_budget_usd - 100
    f["turnover"] = 100 * f.leavers / ((f.headcount_start + f.headcount_end) / 2)
    f["sales_rag"] = [rag("sales", a, b) for a, b in zip(f.sales, f.sales_target_usd)]
    f["margin_rag"] = [rag("margin", a, b) for a, b in zip(f.margin, f.gross_margin_target_pct)]
    f["expense_rag"] = [rag("expenses", a, b) for a, b in zip(f.expenses, f.expense_budget_usd)]
    return f.sort_values("sales", ascending=False, ignore_index=True)


def write_commentary(month, t, facts, products, expense_types, log):
    """Turn the numbers into short sentences. Returns (heading, text) pairs."""
    now, b = t.loc[month], branch_table(facts, month)
    name = pd.Period(month).strftime("%B %Y")
    out = []
    pct, profit_gap = 100 * now.sales / now.sales_target_usd - 100, now.profit - now.profit_target
    out.append(("Headline", f"{name}: net sales were ${now.sales:,.0f}, {abs(pct):.1f}% {'above' if pct >= 0 else 'below'} target. "
                f"Operating profit was ${now.profit:,.0f}, ${abs(profit_gap):,.0f} {'above' if profit_gap >= 0 else 'below'} plan."))
    last_year = str(pd.Period(month) - 12)
    if last_year in t.index:
        out.append(("Compared with last year", f"Net sales changed by {100 * now.sales / t.sales[last_year] - 100:+.1f}% from {pd.Period(last_year).strftime('%B %Y')}."))
    b["gap"] = b.sales - b.sales_target_usd
    worst = b.loc[b.gap.idxmin()]
    if worst.sales_rag != "Green":
        run = 0
        for m in reversed(t.index):                             # months in a row that are not green
            r = facts[(facts.month == m) & (facts.branch == worst.branch)].iloc[0]
            if rag("sales", r.sales, r.sales_target_usd) == "Green":
                break
            run += 1
        out.append(("Branch to watch", f"{worst.branch} missed its sales target by ${-worst.gap:,.0f} ({worst.sales_pct:+.1f}%). " +
                    ("This is the first month below target." if run == 1 else f"It has been below target for {run} months in a row.")))
    best = b.loc[b.gap.idxmax()]
    if best.gap > 0:
        out.append(("Best result", f"{best.branch} was ${best.gap:,.0f} above target ({best.sales_pct:+.1f}%)."))
    if rag("margin", now.margin, now.margin_target) != "Green":
        text = f"Gross margin was {now.margin:.1f}% against a target of {now.margin_target:.1f}%."
        if last_year in t.index:
            mix = products.assign(gp=products.net_sales_usd - products.cost_usd).set_index(["month", "product_group"])
            a, z = mix.loc[last_year], mix.loc[month]
            sa, sz = a.net_sales_usd / a.net_sales_usd.sum(), z.net_sales_usd / z.net_sales_usd.sum()
            effect = 100 * ((sz - sa) * a.gp / a.net_sales_usd).sum()          # this year's mix at last year's margins
            mover = (sz - sa).idxmax()
            text += (f" It changed by {now.margin - t.margin[last_year]:+.1f} points in a year. The change in product mix explains {effect:+.1f} points: "
                     f"{mover} grew from {100 * sa[mover]:.0f}% to {100 * sz[mover]:.0f}% of sales.")
        out.append(("Gross margin", text))
    over = b.assign(gap=b.expenses - b.expense_budget_usd)
    over = over[over.expense_rag == "Red"].sort_values("gap", ascending=False).head(2)
    sentences = []
    for top in over.itertuples():                               # the two largest overspends, each with its main cause
        types = expense_types[expense_types.branch == top.branch].pivot(index="month", columns="expense_type", values="usd")
        before = types.iloc[-13:-1].median() if len(types) > 1 else types.iloc[0]
        driver = (types.loc[month] - before).idxmax()
        sentences.append(f"{top.branch} spent ${top.gap:,.0f} more than its budget ({top.expense_pct:+.1f}%), mainly {driver}: "
                         f"${types.loc[month, driver]:,.0f} against a usual ${before[driver]:,.0f}.")
    if sentences:
        out.append(("Expenses", " ".join(sentences)))
    if pd.notna(now.turnover) and now.turnover > TURNOVER_LIMIT:
        high = b.loc[b.turnover.idxmax()]
        out.append(("Staff", f"Staff turnover was {now.turnover:.1f}%, above the limit of {TURNOVER_LIMIT}%. "
                    f"{high.branch} is highest at {high.turnover:.1f}% ({high.leavers:.0f} {'person' if high.leavers == 1 else 'people'} left)."))
    serious = log.frame().query("level != 'INFO'")
    if len(serious):
        out.append(("Data warning", f"{len(serious)} item{'s' if len(serious) > 1 else ''} in the validation log need{'' if len(serious) > 1 else 's'} "
                    "a check before this report is sent: " + "; ".join(f"{r.check.lower()} ({r.file})" for r in serious.itertuples()) + "."))
    return out


# ---------------------------------------------------------------- 4. write the workbook
NAVY, BLUE, GREY, LIGHT = "1F2D3D", "257DE0", "A8A8A8", "F3F5F8"
RAG_STYLE = {"Green": ("D9F2E3", "0B6B3A"), "Amber": ("FFEFC7", "7A5200"), "Red": ("FBD9D5", "9C1C10"), "n/a": ("EEEEEE", "666666"),
             "ERROR": ("FBD9D5", "9C1C10"), "WARNING": ("FFEFC7", "7A5200"), "INFO": ("EEEEEE", "555555")}
LINE = Border(bottom=Side(style="thin", color="DDE2E8"))
SIGNED = "+0.0;-0.0;0.0"


def start_sheet(wb, title, heading, subtitle, widths):
    ws = wb.create_sheet(title)
    ws.sheet_view.showGridLines = False
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws["A1"], ws["A2"] = heading, subtitle
    ws["A1"].font, ws["A2"].font = Font(size=18, bold=True, color=NAVY), Font(size=11, color="666666")
    ws.row_dimensions[1].height = 28
    ws.page_setup.orientation, ws.page_setup.paperSize, ws.page_setup.fitToHeight = "landscape", ws.PAPERSIZE_A4, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    return ws


def write_table(ws, row, headers, rows, formats, left=1):
    """Write a table. Status words get their colour. The first `left` columns are aligned left. Returns the last row."""
    for c, h in enumerate(headers, 1):
        cell = ws.cell(row, c, h)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=NAVY)
        cell.alignment = Alignment(horizontal="left" if c <= left else "right", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 45 if any(len(str(h)) > 24 for h in headers) else 32
    for r, values in enumerate(rows, row + 1):
        for c, v in enumerate(values, 1):
            v = "n/a" if not isinstance(v, str) and pd.isna(v) else v
            cell = ws.cell(r, c, v.item() if hasattr(v, "item") else v)
            cell.border, cell.number_format = LINE, formats[c - 1] or "General"
            cell.alignment = Alignment(horizontal="left" if c <= left else "right", vertical="center", wrap_text=isinstance(v, str))
            if v in RAG_STYLE:
                fill, ink = RAG_STYLE[v]
                cell.fill, cell.font = PatternFill("solid", fgColor=fill), Font(bold=True, color=ink)
                cell.alignment = Alignment(horizontal="center", vertical="center")
    return row + len(rows)


def style_chart(chart, title, colors, number_format, height=7.5, width=16):
    chart.title, chart.height, chart.width = title, height, width
    chart.title.overlay = False
    chart.x_axis.delete = chart.y_axis.delete = False
    chart.y_axis.number_format = number_format
    chart.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill="E3E6EA"))
    for s, color in zip(chart.series, colors):
        if isinstance(chart, LineChart):
            s.graphicalProperties.line.solidFill, s.graphicalProperties.line.width, s.smooth = color, 28000, False
        else:
            s.graphicalProperties.solidFill, s.invertIfNegative = color, False
    if len(chart.series) > 1:
        chart.legend.position = "t"
    else:
        chart.legend = None
    return chart


def write_workbook(path, month, facts, products, expense_types, log):
    t = totals(facts)
    now, ytd = t.loc[month], year_to_date(facts, month)
    prev, last_year = str(pd.Period(month) - 1), str(pd.Period(month) - 12)
    nice = pd.Period(month).strftime("%B %Y")
    issues = log.frame()
    serious = issues[issues.level != "INFO"]
    notes = write_commentary(month, t, facts, products, expense_types, log)
    wb = Workbook()
    wb.remove(wb.active)

    # Summary: KPIs against target, last month, last year and year to date
    status = "Ready to send" if serious.empty else f"Check {len(serious)} data issue{'s' if len(serious) > 1 else ''} before sending (see Data checks)"
    ws = start_sheet(wb, "Summary", f"Management report: {nice}", f"All amounts in USD. Data status: {status}", [28, 14, 14, 14, 12, 11, 14, 14, 15, 15, 12])
    if len(serious):
        ws["A2"].font = Font(size=11, bold=True, color=RAG_STYLE["WARNING"][1])
    rows = []
    for name, kind, col, target_col, _ in KPIS:
        target = TURNOVER_LIMIT if kind == "turnover" else now[target_col] if target_col else float("nan")
        variance = now[col] - target
        in_points = kind in ("margin", "turnover")
        ytd_cells = [ytd[col], ytd[target_col], rag(kind, ytd[col], ytd[target_col])] if target_col else ["", "", ""]
        rows.append([name, now[col], target, variance, variance if in_points else 100 * variance / target,
                     rag(kind, now[col], target) if kind else "", t[col].get(prev), t[col].get(last_year), *ytd_cells])
    headers = ["KPI", "Actual", "Target", "Variance", "Variance % (points for % KPIs)", "Status", "Last month", "Same month last year",
               "Year to date", "Year-to-date target", "Year-to-date status"]
    last = write_table(ws, 4, headers, rows, [None] * 11)
    for r, (_, kind, _, _, fmt) in enumerate(KPIS, 5):
        for c in (2, 3, 7, 8, 9, 10):
            ws.cell(r, c).number_format = fmt
        ws.cell(r, 4).number_format, ws.cell(r, 5).number_format = f"+{fmt};-{fmt};0", SIGNED
        if kind is None:
            for c in (3, 4, 5):
                ws.cell(r, c).value = "-"
    ws.cell(last + 2, 1, "Main messages").font = Font(size=13, bold=True, color=NAVY)
    for i, (head, text) in enumerate(notes, last + 3):
        ws.cell(i, 1, head).font = Font(bold=True)
        ws.cell(i, 1).alignment = Alignment(vertical="top")
        ws.cell(i, 2, text).alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=i, start_column=2, end_row=i, end_column=11)
        ws.row_dimensions[i].height = 32 if len(text) > 125 else 18
    ws.freeze_panes = "B5"

    # Trends: the table at the bottom feeds the four charts
    ws = start_sheet(wb, "Trends", "Trends: last 13 months", "The table below the charts holds the numbers", [12, 14, 14, 12, 12, 14, 14, 14, 14])
    h = t.tail(13)
    rows = [[pd.Period(m).strftime("%b %y"), r.sales, r.sales_target_usd, round(r.margin, 2), round(r.margin_target, 2), r.expenses,
             r.expense_budget_usd, r.profit, r.profit_target] for m, r in h.iterrows()]
    top = 37
    end = write_table(ws, top, ["Month", "Net sales", "Sales target", "Gross margin %", "Margin target %", "Expenses", "Expense budget",
                                "Operating profit", "Profit target"], rows, ["General", "#,##0", "#,##0", "0.0", "0.0"] + ["#,##0"] * 4)
    months = Reference(ws, min_col=1, min_row=top + 1, max_row=end)
    for anchor, title, col, fmt in [("A4", "Net sales against target, USD", 2, "#,##0"), ("H4", "Gross margin against target, %", 4, "0.0"),
                                    ("A20", "Operating expenses against budget, USD", 6, "#,##0"), ("H20", "Operating profit against target, USD", 8, "#,##0")]:
        chart = LineChart()
        chart.add_data(Reference(ws, min_col=col, max_col=col + 1, min_row=top, max_row=end), titles_from_data=True)
        chart.set_categories(months)
        chart.x_axis.tickLblSkip = 2
        ws.add_chart(style_chart(chart, title, [BLUE, GREY], fmt, 7.5, 15), anchor)

    # Branches
    ws = start_sheet(wb, "Branches", f"Branch results: {nice}", "Sorted by net sales", [20, 13, 13, 12, 10, 11, 10, 13, 13, 12, 10, 12])
    b = branch_table(facts, month)
    rows = [[r.branch, r.sales, r.sales_target_usd, r.sales_pct, r.sales_rag, r.margin, r.margin_rag, r.expenses, r.expense_budget_usd,
             r.expense_pct, r.expense_rag, r.turnover] for r in b.itertuples()]
    rows.append(["Total", now.sales, now.sales_target_usd, 100 * now.sales / now.sales_target_usd - 100, rag("sales", now.sales, now.sales_target_usd),
                 now.margin, rag("margin", now.margin, now.margin_target), now.expenses, now.expense_budget_usd,
                 100 * now.expenses / now.expense_budget_usd - 100, rag("expenses", now.expenses, now.expense_budget_usd), now.turnover])
    end = write_table(ws, 4, ["Branch", "Net sales", "Sales target", "Variance %", "Sales status", "Gross margin %", "Margin status", "Expenses",
                              "Budget", "Variance %", "Expense status", "Staff turnover %"],
                      rows, ["General", "#,##0", "#,##0", SIGNED, "", "0.0", "", "#,##0", "#,##0", SIGNED, "", "0.0"])
    for cell in ws[end]:
        cell.border = Border(top=Side(style="medium", color=NAVY))
        if cell.value not in RAG_STYLE:
            cell.font = Font(bold=True)
    for anchor, title, col in [("A16", "Sales variance from target, %", 4), ("G16", "Expense variance from budget, %", 10)]:
        chart = BarChart()
        chart.type, chart.gapWidth = "bar", 60
        chart.add_data(Reference(ws, min_col=col, min_row=5, max_row=end - 1))
        chart.set_categories(Reference(ws, min_col=1, min_row=5, max_row=end - 1))
        chart.x_axis.scaling.orientation, chart.x_axis.tickLblPos = "maxMin", "low"
        chart.y_axis.crosses = "max"                             # keeps the value axis at the bottom
        ws.add_chart(style_chart(chart, title, [BLUE], "0", 8.5, 14.5), anchor)
    ws.freeze_panes = "B5"

    # Commentary
    ws = start_sheet(wb, "Commentary", f"Commentary: {nice}", "Written automatically from the numbers. Add the reasons that the data cannot show.", [26, 110])
    for i, (head, text) in enumerate(notes, 4):
        ws.cell(i, 1, head).font = Font(bold=True, color=NAVY)
        ws.cell(i, 2, text)
        for c in (1, 2):
            ws.cell(i, c).alignment, ws.cell(i, c).border = Alignment(wrap_text=True, vertical="top"), LINE
        ws.row_dimensions[i].height = 18 * (1 + len(text) // 115)
    i = len(notes) + 5
    ws.cell(i, 1, "Analyst notes").font = Font(bold=True, color=NAVY)
    ws.cell(i, 1).alignment = Alignment(vertical="top")
    ws.cell(i, 2).fill = PatternFill("solid", fgColor=LIGHT)
    ws.row_dimensions[i].height = 60

    # Data checks
    ws = start_sheet(wb, "Data checks", f"Data checks: {nice}", "ERROR = report is incomplete. WARNING = a person must check. INFO = fixed safely.", [12, 18, 30, 9, 62, 54])
    if issues.empty:
        ws["A4"] = "No problems found."
    else:
        write_table(ws, 4, ["Level", "File", "Check", "Rows", "Detail", "What the script did"], issues.values.tolist(), [None] * 6, left=6)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    issues.to_csv(path.parent / f"Validation_Log_{month}.csv", index=False)
    return issues


def main():
    p = argparse.ArgumentParser(description="Build the monthly management report.")
    p.add_argument("month", help="Month to report, for example 2025-12")
    p.add_argument("--out", type=Path, default=PROJECT / "example_output", help="Output folder")
    a = p.parse_args()
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", a.month) or a.month < FIRST_MONTH:
        p.error(f"month must look like 2025-12 and be {FIRST_MONTH} or later")
    facts, products, expense_types, log = load_history(a.month)
    path = a.out / f"Management_Report_{a.month}.xlsx"
    try:
        issues = write_workbook(path, a.month, facts, products, expense_types, log)
    except PermissionError:
        raise SystemExit(f"Cannot write {path.name}. Close it in Excel and run again.")
    print(f"Report saved: {path.name}")
    print(issues.level.value_counts().reindex(["ERROR", "WARNING", "INFO"], fill_value=0).to_string())


if __name__ == "__main__":
    main()
