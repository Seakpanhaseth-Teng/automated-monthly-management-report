"""Business patterns and file problems in the simulated exports."""
import pandas as pd

# Branch: (share of sales, staff at the start of 2024)
BRANCHES = {"Phnom Penh": (0.30, 62), "Kandal": (0.14, 31), "Siem Reap": (0.15, 30), "Battambang": (0.12, 27),
            "Kampong Cham": (0.09, 21), "Preah Sihanouk": (0.08, 19), "Takeo": (0.06, 15), "Banteay Meanchey": (0.06, 14)}
# Product group: (share of sales in January 2024, change in share by December 2025, gross margin)
PRODUCTS = {"Beverages": (0.30, 0.16, 0.13), "Snacks and food": (0.27, 0.00, 0.21), "Personal care": (0.18, -0.07, 0.29),
            "Household goods": (0.16, -0.06, 0.26), "Baby products": (0.09, -0.03, 0.24)}
SEASON = [0.95, 0.93, 1.10, 1.14, 0.97, 0.95, 0.94, 0.97, 1.08, 1.06, 0.98, 1.02]


def sales_factor(branch, i):
    """Month i (0 = January 2024). One branch loses ground in the second half of 2025."""
    return 1 - min(0.06 * (i - 17), 0.24) if branch == "Siem Reap" and i >= 18 else 1.0


def expense_factor(branch, kind, i):
    """Transport costs climb in one branch from April 2025."""
    return 1 + min(0.14 * (i - 14), 0.95) if branch == "Battambang" and kind == "Transport" and i >= 15 else 1.0


def leaver_rate(branch, i):
    return 0.12 if branch == "Kandal" and 16 <= i <= 21 else 0.012


# ---------------------------------------------------------------- file problems, by month
RENAMED_FROM = "2024-09"            # net_sales_usd becomes sales_amount
SHUFFLED = {"2024-04", "2024-07", "2024-12", "2025-02", "2025-06", "2025-11"}      # different column order
DUPLICATES = {"2024-11": 25, "2025-08": 14}                                         # repeated invoice rows
BRANCH_SPELLING = {"2024-05": {"Preah Sihanouk": "Sihanoukville"}, "2024-10": {"Kampong Cham": "Kompong Cham"},
                   "2025-04": {"Banteay Meanchey": "B. Meanchey"}, "2025-09": {"Kandal": "Kandal "}}
DAY_FIRST_DATES = {"2025-01"}       # 31/01/2025 instead of 2025-01-31
THOUSANDS_SEPARATOR = {"2025-05"}   # "1,250.00" in the expense file
LATE_FILE = ("2025-03", 21, 40)     # main file stops on the 21st, late file repeats 40 rows
MISSING_TARGET = ("2025-07", "Takeo")
MISSING_HEADCOUNT = "2025-08"
WRONG_MONTH_ROWS = ("2025-10", 6)   # rows that belong to the previous month
EXPENSE_TYPO = ("2025-12", "Kampong Cham", "Utilities", 100)      # one amount typed 100 times too large


def as_delivered(month, files, rng):
    """Turn four clean tables into the imperfect files that really arrive. Called by generate_data.py."""
    sales, expenses, targets = files["sales"], files["expenses"], files["targets"]
    if month in DUPLICATES:
        sales = pd.concat([sales, sales.sample(DUPLICATES[month], random_state=1)]).sort_values("invoice_no", kind="stable")
    if month == WRONG_MONTH_ROWS[0]:
        rows = sales.sample(WRONG_MONTH_ROWS[1], random_state=2).index
        sales.loc[rows, "invoice_date"] = pd.Timestamp(f"{month}-01") - pd.Timedelta(days=2)
    late = None
    if month == LATE_FILE[0]:
        cut = sales.invoice_date.dt.day > LATE_FILE[1]
        late = pd.concat([sales[~cut].tail(LATE_FILE[2]), sales[cut]])
        sales = sales[~cut]
    if month == EXPENSE_TYPO[0]:
        _, b, kind, times = EXPENSE_TYPO
        row = expenses.index[(expenses.branch == b) & (expenses.expense_type == kind) & (expenses.currency == "USD")]
        row = row if len(row) else expenses.index[(expenses.branch == b) & (expenses.expense_type == kind)]
        expenses.loc[row[0], "amount"] *= times
    if month == MISSING_TARGET[0]:
        targets = targets[targets.branch != MISSING_TARGET[1]]
    out = {"sales": sales, "expenses": expenses, "targets": targets, "headcount": files["headcount"], "sales_late": late}
    if month == MISSING_HEADCOUNT:
        out["headcount"] = None
    out = {k: v.copy() for k, v in out.items() if v is not None}
    for name, df in out.items():
        df["branch"] = df.branch.replace(BRANCH_SPELLING.get(month, {}))
        if name.startswith("sales"):
            df["invoice_date"] = df.invoice_date.dt.strftime("%d/%m/%Y" if month in DAY_FIRST_DATES else "%Y-%m-%d")
            if month >= RENAMED_FROM:
                df = out[name] = df.rename(columns={"net_sales_usd": "sales_amount"})
        if name == "expenses" and month in THOUSANDS_SEPARATOR:
            df["amount"] = df.amount.map("{:,.2f}".format)
        if month in SHUFFLED:
            out[name] = df[list(rng.permutation(df.columns))]
    return out
