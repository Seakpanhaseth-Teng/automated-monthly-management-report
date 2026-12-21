-- =====================================================================
-- Analysis queries (SQLite). Each block answers one business question.
-- Run and check everything:  python src/run_checks.py --show
-- The cleaning rules here are the same as in build_report.py and docs/report_spec.md.
-- =====================================================================

-- @setup ---------------------------------------------------------------
-- Known spelling variants, in one small table that a person can maintain.
CREATE TEMP TABLE branch_map (variant TEXT PRIMARY KEY, official TEXT);
INSERT INTO branch_map VALUES ('Sihanoukville', 'Preah Sihanouk'), ('Kompong Cham', 'Kampong Cham'), ('B. Meanchey', 'Banteay Meanchey');

CREATE TEMP TABLE official (branch TEXT PRIMARY KEY);
INSERT INTO official VALUES ('Phnom Penh'), ('Kandal'), ('Siem Reap'), ('Battambang'), ('Kampong Cham'),
                            ('Preah Sihanouk'), ('Takeo'), ('Banteay Meanchey');

-- One clean sales view. Each line handles one rule.
CREATE TEMP VIEW sales_typed AS
SELECT s.source_month, s.source_file, s.invoice_no,
       CASE WHEN s.invoice_date LIKE '__/__/____'                                     -- B8 day-first dates
            THEN substr(s.invoice_date, 7, 4) || '-' || substr(s.invoice_date, 4, 2) || '-' || substr(s.invoice_date, 1, 2)
            ELSE s.invoice_date END AS invoice_date,
       COALESCE(m.official, TRIM(s.branch)) AS branch,                                -- B7 spelling and spaces
       s.product_group, s.customer_type,
       CAST(s.quantity AS INTEGER) AS quantity,
       CAST(REPLACE(COALESCE(s.net_sales_usd, s.sales_amount), ',', '') AS REAL) AS net_sales_usd,   -- B1 renamed column
       CAST(REPLACE(s.cost_usd, ',', '') AS REAL) AS cost_usd
FROM stg_sales s LEFT JOIN branch_map m ON m.variant = TRIM(s.branch);

CREATE TEMP VIEW sales_dedup AS                                                       -- B5 keep the first copy
SELECT DISTINCT source_month, invoice_no, invoice_date, branch, product_group, customer_type, quantity, net_sales_usd, cost_usd
FROM sales_typed;

CREATE TEMP VIEW sales_clean AS                                                       -- B10 only the file's own month
SELECT * FROM sales_dedup WHERE substr(invoice_date, 1, 7) = source_month;

CREATE TEMP VIEW months AS SELECT month FROM exchange_rates;

-- @Q01 Files received per month ---------------------------------------------
-- Why: check completeness first. A missing file changes what the report can say.
WITH files AS (
    SELECT source_month, 'sales' AS file, COUNT(*) AS n FROM stg_sales WHERE source_file = 'sales.csv' GROUP BY 1
    UNION ALL SELECT source_month, 'expenses', COUNT(*) FROM stg_expenses GROUP BY 1
    UNION ALL SELECT source_month, 'targets', COUNT(*) FROM stg_targets GROUP BY 1
    UNION ALL SELECT source_month, 'headcount', COUNT(*) FROM stg_headcount GROUP BY 1)
SELECT m.month,
       MAX(CASE WHEN file = 'sales' THEN n END) AS sales_rows,
       MAX(CASE WHEN file = 'expenses' THEN n END) AS expense_rows,
       MAX(CASE WHEN file = 'targets' THEN n END) AS target_rows,
       MAX(CASE WHEN file = 'headcount' THEN n END) AS headcount_rows
FROM months m LEFT JOIN files f ON f.source_month = m.month
GROUP BY m.month ORDER BY m.month;

-- @Q02 Where the sales amount is stored -------------------------------------------
SELECT source_month, SUM(net_sales_usd IS NOT NULL) AS rows_in_net_sales_usd, SUM(sales_amount IS NOT NULL) AS rows_in_sales_amount
FROM stg_sales GROUP BY source_month ORDER BY source_month;

-- @Q03 Branch names not in the official list -----------------------------------------
-- Why: an unknown name would silently drop out of every branch total. Note 'Kandal ' with a space.
SELECT source_month, file, '"' || branch || '"' AS branch_as_received, COUNT(*) AS rows
FROM (SELECT source_month, 'sales' AS file, branch FROM stg_sales
      UNION ALL SELECT source_month, 'expenses', branch FROM stg_expenses
      UNION ALL SELECT source_month, 'targets', branch FROM stg_targets
      UNION ALL SELECT source_month, 'headcount', branch FROM stg_headcount)
WHERE branch NOT IN (SELECT branch FROM official)
GROUP BY 1, 2, 3 ORDER BY 1, 2;

-- @Q04 Dates in another format ----------------------------------------------------------
SELECT source_month, COUNT(*) AS rows, MIN(invoice_date) AS example
FROM stg_sales WHERE invoice_date NOT GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
GROUP BY source_month;

-- @Q05 Rows outside the file's month ------------------------------------------------------
-- Why: these rows would be counted in the wrong month, and maybe twice.
SELECT source_month, invoice_date, COUNT(*) AS rows, ROUND(SUM(net_sales_usd), 2) AS net_sales_usd
FROM sales_dedup WHERE substr(invoice_date, 1, 7) <> source_month
GROUP BY 1, 2;

-- @Q06 Repeated rows ---------------------------------------------------------------------------
-- Why: compare whole rows, not only the invoice number. Here every repeat is an exact copy.
WITH copies AS (
    SELECT source_month, invoice_no, net_sales_usd, COUNT(*) - 1 AS extra
    FROM sales_typed
    GROUP BY source_month, invoice_no, invoice_date, branch, product_group, customer_type, quantity, net_sales_usd, cost_usd
    HAVING COUNT(*) > 1)
SELECT source_month, SUM(extra) AS extra_rows, ROUND(SUM(extra * net_sales_usd), 2) AS double_counted_usd
FROM copies GROUP BY source_month;

-- @Q07 Date range of each sales file ------------------------------------------------------------
-- Why: a file that ends days before the month end is incomplete, even if nothing looks wrong.
SELECT source_month, source_file, COUNT(*) AS rows, MIN(invoice_date) AS first_date, MAX(invoice_date) AS last_date,
       CAST(julianday(date(source_month || '-01', '+1 month', '-1 day')) - julianday(MAX(invoice_date)) AS INTEGER) AS days_before_month_end
FROM sales_typed
GROUP BY 1, 2
HAVING days_before_month_end > 4 OR source_file <> 'sales.csv' OR source_month IN (SELECT source_month FROM stg_sales WHERE source_file <> 'sales.csv')
ORDER BY 1, 2;

-- @Q08 Numbers stored with a thousands separator -------------------------------------------------
SELECT source_month, COUNT(*) AS rows, MIN(amount) AS example
FROM stg_expenses WHERE amount LIKE '%,%' GROUP BY source_month;

-- @Q09 Largest expenses compared with their usual amount ---------------------------------------------
-- Why: compare like with like (same branch, type and currency). A large salary is normal; a large utility bill is not.
WITH e AS (
    SELECT source_month, COALESCE(m.official, TRIM(x.branch)) AS branch, expense_type, currency,
           CAST(REPLACE(amount, ',', '') AS REAL) AS amount
    FROM stg_expenses x LEFT JOIN branch_map m ON m.variant = TRIM(x.branch))
SELECT source_month, branch, expense_type, currency, amount,
       ROUND(amount / AVG(amount) OVER (PARTITION BY branch, expense_type, currency), 1) AS times_average
FROM e ORDER BY times_average DESC LIMIT 5;

-- @Q10 Missing targets ------------------------------------------------------------------------------
SELECT m.month, o.branch
FROM months m CROSS JOIN official o
WHERE NOT EXISTS (SELECT 1 FROM stg_targets t
                  WHERE t.source_month = m.month AND COALESCE((SELECT official FROM branch_map WHERE variant = TRIM(t.branch)), TRIM(t.branch)) = o.branch);

-- @Q11 Headcount checks --------------------------------------------------------------------------------
-- Why: the numbers must add up within a month and connect between months.
WITH h AS (
    SELECT source_month, TRIM(branch) AS branch, CAST(headcount_start AS INTEGER) AS s, CAST(hires AS INTEGER) AS hi,
           CAST(leavers AS INTEGER) AS l, CAST(headcount_end AS INTEGER) AS e
    FROM stg_headcount),
checks AS (
    SELECT source_month, branch, s + hi - l <> e AS does_not_add_up,
           s <> LAG(e) OVER (PARTITION BY branch ORDER BY source_month) AS start_differs_from_last_end,
           LAG(source_month) OVER (PARTITION BY branch ORDER BY source_month) AS previous_file
    FROM h)
SELECT source_month, branch, does_not_add_up, start_differs_from_last_end, previous_file
FROM checks WHERE does_not_add_up OR start_differs_from_last_end;

-- @Q12 Monthly reconciliation -----------------------------------------------------------------------------
-- Why: every row must be accounted for: raw = repeats + outside the month + clean.
WITH raw AS (SELECT source_month, COUNT(*) AS raw_rows FROM sales_typed GROUP BY 1),
     dedup AS (SELECT source_month, COUNT(*) AS n FROM sales_dedup GROUP BY 1),
     clean AS (SELECT source_month, COUNT(*) AS clean_rows, ROUND(SUM(net_sales_usd), 2) AS clean_net_sales FROM sales_clean GROUP BY 1)
SELECT r.source_month, r.raw_rows, r.raw_rows - d.n AS repeats_removed, d.n - c.clean_rows AS outside_month_removed,
       c.clean_rows, c.clean_net_sales
FROM raw r JOIN dedup d USING (source_month) JOIN clean c USING (source_month)
ORDER BY r.source_month;
