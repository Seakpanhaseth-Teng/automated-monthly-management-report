# Report specification: monthly management report

| | |
|---|---|
| **Audience** | Managing Director, Finance Manager, branch managers |
| **Frequency** | Monthly, by the 5th working day |
| **Owner** | MIS Reporting Analyst |
| **Inputs** | Four CSV exports per month in `data/raw/<YYYY-MM>/`, plus `data/raw/exchange_rates.csv` |
| **Output** | `Management_Report_<YYYY-MM>.xlsx` and `Validation_Log_<YYYY-MM>.csv` |

## 1. Input files
| File | Sent by | One row is | Required |
|---|---|---|---|
| `sales.csv` | Sales system | One invoice line | Yes. The report stops without it |
| `expenses.csv` | Accounting | One expense payment | Yes. The report stops without it |
| `targets.csv` | Finance | One branch's targets for the month | No. See rule B4 |
| `headcount.csv` | HR | One branch's staff numbers | No. Staff KPIs show "n/a" |
| `sales_late.csv` | Sales system | Same as sales.csv | Sometimes. See rule B3 |

Column meanings are in [data_dictionary.md](data_dictionary.md).

## 2. KPIs
| KPI | Formula | Green | Amber | Red |
|---|---|---|---|---|
| Net sales | Sum of `net_sales_usd` | 98% of target or more | 93% to 98% | Below 93% |
| Gross profit | Net sales - sum of `cost_usd`. Target = sales target x margin target | Same as net sales | | |
| Gross margin % | Gross profit / net sales x 100 | No more than 0.2 points below target | 0.2 to 1.0 points below | More than 1.0 point below |
| Operating expenses | Sum of expenses in USD (rule B6) | Up to 102% of budget | 102% to 107% | Above 107% |
| Operating profit | Gross profit - operating expenses. Target = gross profit target - expense budget | 97% of target or more | 90% to 97% | Below 90% |
| Staff turnover % | Leavers / average of start and end headcount x 100 | 2.5% or less | 2.5% to 4.0% | Above 4.0% |
| Sales per employee | Net sales / average headcount | No target. Compare with last year | | |

**Calculation rules**
- A ratio for a group (the company, or year to date) is calculated from the group's totals. Never average the branch ratios.
- Every KPI is shown with its target, last month, the same month last year, and year to date.
- A status always appears as a word, never as colour alone.

## 3. Business rules for data problems
Each rule writes a line to the validation log. **ERROR** means the report is incomplete. **WARNING** means a person must check before sending. **INFO** means the problem was fixed safely.

| ID | Problem | What the script does | Level |
|---|---|---|---|
| B1 | A column has a new name | Map known new names to the standard name. Stop if a required column is missing | INFO |
| B2 | Columns are in a different order | Read columns by name, never by position | INFO |
| B3 | A late file arrives (`sales_late.csv`) | Add it to the main file, then apply B5 | WARNING |
| B4 | A branch target is missing | Use the branch's target from last month and say so | WARNING |
| B5 | A row appears twice | Keep the first copy | WARNING |
| B6 | Amounts are in KHR | Convert with the month's rate in `exchange_rates.csv` | - |
| B7 | A branch name is spelled differently or has extra spaces | Map known variants to the official name. Leave out unknown names | INFO, or ERROR if unknown |
| B8 | A date uses another format, such as DD/MM/YYYY | Convert it. Leave out dates that cannot be read | INFO, or ERROR |
| B9 | A number is stored as text, such as "1,250.00" | Convert it | INFO |
| B10 | A row's date is outside the report month | Leave it out. Finance decides where it belongs | WARNING |
| B11 | An expense is more than 10 times its usual amount (median of the last 6 months, same branch, type and currency) | Keep it, but flag it | WARNING |
| B12 | The last invoice is more than 4 days before the month end | Flag the month as incomplete | ERROR |
| B13 | Headcount: start + hires - leavers is not equal to end | Keep it, but flag it | WARNING |
| B14 | A file is missing | Stop for sales or expenses. Otherwise show "n/a" | ERROR |

**Why B11 keeps the amount:** the script cannot know whether a large amount is wrong. Deleting it would hide a real cost. Flagging it lets a person decide.

## 4. Workbook layout
| Sheet | Content |
|---|---|
| Summary | Data status, KPI table with status, and the main messages |
| Trends | Four line charts for the last 13 months, with the table that feeds them |
| Branches | Branch table with status, and two bar charts of variance |
| Commentary | Sentences written from the numbers, and space for the analyst's notes |
| Data checks | The validation log |

## 5. Commentary rules
1. Headline: net sales and operating profit against target.
2. Change in net sales from the same month last year.
3. The branch furthest below its sales target, and how many months in a row it has missed.
4. The branch furthest above its target.
5. If gross margin is not green: how much of the change from last year comes from product mix.
6. The two largest expense overspends that are red, each with the expense type that grew most.
7. Staff turnover, if above the limit.
8. A data warning, if the log has any ERROR or WARNING line.

The script states facts. The analyst adds the reasons.

## 6. How to run it
```powershell
.\.venv\Scripts\python.exe 04-monthly-management-report\build_report.py 2025-12
```
