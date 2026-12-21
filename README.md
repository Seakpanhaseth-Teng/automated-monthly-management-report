# Automated Monthly Management Report

**Can a monthly management report be built from messy branch exports in one command, and still be trusted?**

| | |
|---|---|
| **Domain** | MIS reporting for a distribution company with 8 branches |
| **Data** | 24 months of raw exports (January 2024 to December 2025): about 60,000 sales lines, plus expenses, targets and headcount |
| **Tools** | Python (pandas, openpyxl), SQL, Excel, Power Query |
| **Deliverables** | Report script, formatted Excel report with charts and commentary, validation log, report specification |
| **Relevant roles** | MIS Reporting Analyst, Data Analyst, Business Analyst |

## Summary

Every month a distribution company receives CSV exports from its branches, and someone spends days building the management report by hand. This project replaces that with **one command**:

```bash
python src/build_report.py 2025-12
```

The script reads the month's files, **validates them against 14 written rules**, logs every correction, calculates the KPIs with red/amber/green status, writes plain-language commentary and produces a formatted **Excel report** with five sheets: Summary, Trends, Branches, Commentary and Data checks. Across all 24 months it handles every file problem, and its totals reconcile with an independent SQL calculation.

Example output: the [December 2025 report](example_output/Management_Report_2025-12.xlsx) and its [validation log](example_output/Validation_Log_2025-12.csv).

## December 2025 at a glance

| KPI | Actual | Target | Status |
|---|---|---|---|
| Net sales | $1,281,403 | $1,346,000 | Amber (−4.8%) |
| Gross margin | 19.1% | 20.5% | Red |
| Operating profit | $17,581 | $109,430 | Red, **but see the data warning** |

**Data warning raised by the script:** Kampong Cham's utilities bill is $57,477 against a usual $286, almost certainly typed 100 times too large. It makes operating profit look about $57,000 too low. The report marks itself "check before sending" instead of silently publishing a wrong profit figure.

## Key findings

1. **Siem Reap has missed its sales target every month since July 2025,** by 15 to 25% since September.
2. **Margin is falling because of product mix, not pricing.** Gross margin fell about 1.9 points in two years. Almost all of it comes from the growing share of Beverages, the lowest-margin category (from 37% to 44% of sales).
3. **Battambang's transport costs doubled from April 2025,** from about $5,500 to more than $11,000 a month, while its other costs stayed flat.
4. **Kandal lost staff for six months,** with turnover of 6 to 14% a month in most months from May to October 2025, against about 1% elsewhere.

## Data problems found and handled

| Problem in the exports | How the script handles it |
|---|---|
| Columns in a different order in six months | Reads by header name, never by position |
| A column renamed (`net_sales_usd` → `sales_amount`) from September 2024 | Maps known aliases to the standard name, logged |
| Branch names spelled four different ways | Standardizes to the official list, logged |
| Repeated rows (25 and 14 in two months) | Removes exact duplicates, logged |
| Dates as DD/MM/YYYY in one month | Detects the date format per file |
| A late file that repeats 40 rows of the main file | Merges both and removes the overlap |
| Amounts with a thousands separator | Parses them as numbers |
| A missing target, a missing headcount file | Reports "n/a" with a warning instead of guessing |
| Rows dated in the wrong month | Excludes and logs them |
| An amount 100 times its usual size | Keeps it and flags it to check before sending |

Every rule is written down in the [report specification](docs/report_spec.md) (rules B1 to B14), together with each KPI definition and status threshold.

## Charts

![Net sales against target](docs/images/sales_vs_target.png)

![Variance from target by branch and month](docs/images/branch_variance_heatmap.png)

![Battambang costs by type](docs/images/battambang_costs.png)

## Approach

1. **Explored the exports with SQL first,** loading everything as text to find every kind of problem before writing the script.
2. **Wrote the rules down** in a report specification: each KPI, each status limit, and what to do with each data problem.
3. **Built the script** to validate, log, calculate and write the Excel report, with native Excel charts and conditional formatting.
4. **Reconciled the result** with an independent SQL calculation for all 24 months.
5. **Documented a no-code alternative** in Power Query for teams that prefer Excel.

## Repository structure

```
automated-monthly-management-report/
├── data/raw/2024-01 … 2025-12/   # monthly exports: sales, expenses, targets, headcount
├── docs/
│   ├── report_spec.md         # KPIs, status limits, data rules B1-B14, commentary rules
│   ├── power_query_guide.md   # the same cleaning steps in Excel Power Query
│   ├── data_dictionary.md
│   └── images/
├── example_output/            # December 2025 report and validation log
├── notebooks/analysis.ipynb   # exploration of the exports and the business trends
├── sql/
│   ├── schema.sql, postgres_schema.sql   # staging tables (all text)
│   └── analysis.sql           # validation and analysis queries
├── src/
│   ├── build_report.py        # the report script
│   ├── sql_runner.py          # runs analysis.sql block by block
│   ├── run_checks.py          # 15 automated checks, including reconciliation
│   └── scenario.py            # settings for the simulated data
└── generate_data.py
```

## Skills demonstrated

- **Automation:** a reproducible Python reporting pipeline with logging
- **Data validation:** written rules, defensive file reading, reconciliation
- **Excel:** openpyxl formatting, native charts, red/amber/green status, print-ready layout; Power Query
- **SQL:** staging-table profiling and validation
- **Business communication:** automatic plain-language commentary on the numbers that matter

## How to run

Requires Python 3.11 or newer.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows. On macOS or Linux: source .venv/bin/activate
pip install -r requirements.txt

python generate_data.py          # rebuilds the data and the SQLite database (fixed seed: same result every time)
python src/build_report.py 2025-12   # any month from 2024-01 to 2025-12; --out chooses the folder
jupyter lab notebooks/analysis.ipynb
python src/run_checks.py         # automated checks of the results
```

## About the data

All data is synthetic, generated by `generate_data.py` with a fixed seed. It is designed to be realistic for Cambodia: romanized Khmer names, real provinces, riel and US dollars, +855 phone numbers. The business scenario behind it (trends, events and data problems) is set in `src/scenario.py`. No real people or organisations are included. The company is fictional.

## Limitations

- Real exports would contain other problems. The script logs anything it does not recognise rather than guessing.
- The commentary states what the numbers show. The reasons still need a person.
