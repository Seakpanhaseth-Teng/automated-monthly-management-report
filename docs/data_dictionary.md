# Data dictionary

Period: **January 2024 to December 2025**. All data is synthetic. Each month has its own folder in `data/raw/`. `generate_data.py` also loads every file, unchanged, into the staging tables of `data/staging.db`, with all columns as text plus `source_month` and `source_file`.

## sales.csv: one row per invoice line
| Column | Meaning |
|---|---|
| invoice_no | Invoice number, `INV-YYYYMM-nnnnn` |
| invoice_date | Date of the invoice |
| branch | One of the 8 branches below |
| product_group | Beverages, Snacks and food, Personal care, Household goods or Baby products |
| customer_type | Retail shop, Minimart, Wholesaler, Restaurant or Market stall |
| quantity | Units sold |
| net_sales_usd | Sales after discounts, in USD |
| cost_usd | Cost of the goods sold, in USD |

## expenses.csv: one row per payment
| Column | Meaning |
|---|---|
| expense_date | Date of payment |
| branch | Branch |
| expense_type | Salaries, Transport, Rent, Marketing or Utilities |
| amount | Amount in the currency below |
| currency | USD or KHR |

## targets.csv: one row per branch
| Column | Meaning |
|---|---|
| branch | Branch |
| sales_target_usd | Net sales target for the month |
| gross_margin_target_pct | Gross margin target, % |
| expense_budget_usd | Operating expense budget for the month |

## headcount.csv: one row per branch
| Column | Meaning |
|---|---|
| branch | Branch |
| headcount_start, headcount_end | Staff on the first and last day of the month |
| hires, leavers | People who joined or left during the month |

## exchange_rates.csv
| Column | Meaning |
|---|---|
| month | YYYY-MM |
| khr_per_usd | Average rate for the month |

## Official branch names
Phnom Penh, Kandal, Siem Reap, Battambang, Kampong Cham, Preah Sihanouk, Takeo, Banteay Meanchey.

## Expect problems
These are real exports, so files are not always the same each month. The report must find and handle the problems, not assume that every file is clean. The rules are in [report_spec.md](report_spec.md).
