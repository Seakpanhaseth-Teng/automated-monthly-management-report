# Rebuilding the report in Excel with Power Query

Many companies build this kind of report in Excel, not Python. This guide rebuilds the same pack with Power Query, so you can talk about both in an interview. Steps use Excel for Microsoft 365. Some menu names may differ a little in other versions.

## 1. Set up a parameter for the month
1. Make a new workbook. On a sheet named **Settings**, type `Month` in A1 and `2025-12` in B1.
2. Select B1. **Formulas > Define Name**, name it `ReportMonth`.
3. Type the full path of the `data\raw` folder in B2, and name it `RawFolder`.

## 2. Load every month's sales files in one query
1. **Data > Get Data > From File > From Folder** and choose `data\raw`. Click **Transform Data**.
2. Filter the **Name** column to `sales.csv` and `sales_late.csv`. The folder path column tells you the month.
3. Add a column for the month: **Add Column > Column From Examples**, or use the formula below.
4. **Combine Files**. Power Query builds a helper query from one sample file.

**Why the order and name changes do not break this:** Power Query matches columns by name when it combines files. Add a rename step before combining, inside the helper query **Transform Sample File**:

```powerquery
= Table.RenameColumns(#"Promoted Headers", {{"<new name you found>", "net_sales_usd"}}, MissingField.Ignore)
```

`MissingField.Ignore` means "rename it if it exists". Older files without the new name still load.

The month column, from the folder path:
```powerquery
= Table.AddColumn(Source, "source_month", each Text.BetweenDelimiters([Folder Path], "raw\", "\"), type text)
```

## 3. Clean the data (same rules as report_spec.md)
| Rule | Power Query step |
|---|---|
| B7 branch names | **Transform > Format > Trim**, then merge with a small `BranchAliases` table and replace the name when a match is found |
| B8 dates | Change type with **Using Locale**. For a column with mixed formats, add a custom column: `try Date.FromText([invoice_date], [Format="yyyy-MM-dd"]) otherwise Date.FromText([invoice_date], [Format="dd/MM/yyyy"])` |
| B9 numbers as text | **Replace Values** "," with nothing, then change type to Decimal Number |
| B5 repeated rows | **Home > Remove Rows > Remove Duplicates** on all columns. Count rows before and after, for the log |
| B10 wrong month | Filter rows where the invoice month is not equal to `source_month`. Keep these rows in a separate query for the log |
| B6 KHR to USD | Merge with the exchange rate table on month, then add `if [currency] = "KHR" then [amount] / [khr_per_usd] else [amount]` |

## 4. Build a validation log query
Make one small query per check, each returning `level`, `file`, `check`, `rows`, `detail`, then **Append Queries** to combine them. Example for repeated rows:

```powerquery
let
    Before = Table.RowCount(SalesRaw),
    After  = Table.RowCount(Table.Distinct(SalesRaw)),
    Result = #table({"level", "file", "check", "rows"}, {{"WARNING", "sales.csv", "Repeated invoice", Before - After}})
in
    Table.SelectRows(Result, each [rows] > 0)
```

## 5. Report sheets
1. Load the clean tables to the **Data Model** (Close & Load To > Only Create Connection, tick "Add to the Data Model").
2. Build a PivotTable by branch and month, filtered by a slicer on month, or by `ReportMonth`.
3. KPI cells use `GETPIVOTDATA` or `CUBEVALUE`, so they stay correct when the month changes.
4. Status: **Conditional Formatting > New Rule > Use a formula**. For example, net sales Red: `=B5/C5<0.93`. Also show the word, with a formula such as `=IF(B5/C5>=0.98,"Green",IF(B5/C5>=0.93,"Amber","Red"))`.
5. Charts: PivotCharts on the last 13 months.
6. Commentary: text formulas, for example `="Net sales were "&TEXT(B5,"$#,##0")&", "&TEXT(E5,"0.0")&"% "&IF(E5<0,"below","above")&" target."`

## 6. Monthly routine
1. Copy the new month's folder into `data\raw`.
2. Change `ReportMonth`.
3. **Data > Refresh All**.
4. Read the validation log first. Send the report only when every WARNING is explained.

## Python or Power Query?
| | Python script | Power Query |
|---|---|---|
| Who can maintain it | Someone who reads Python | Most Excel users |
| Unusual rules, such as outliers against history | Easy | Possible, but harder to read |
| Testing | Can be tested automatically | Mostly checked by hand |
| Runs without Excel | Yes | No |

A good answer in an interview: choose the tool the team can maintain after you leave.
