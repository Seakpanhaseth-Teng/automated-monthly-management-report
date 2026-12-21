-- PostgreSQL version. Staging tables. Every monthly file is loaded exactly as it arrived, so all file
-- columns are TEXT. Cleaning happens later, in queries you can read and check.
-- source_month and source_file say where each row came from.

CREATE TABLE stg_sales (
    source_month  TEXT NOT NULL,
    source_file   TEXT NOT NULL,
    invoice_no    TEXT,
    invoice_date  TEXT,
    branch        TEXT,
    product_group TEXT,
    customer_type TEXT,
    quantity      TEXT,
    net_sales_usd TEXT,
    sales_amount  TEXT,
    cost_usd      TEXT
);

CREATE TABLE stg_expenses (
    source_month TEXT NOT NULL,
    source_file  TEXT NOT NULL,
    expense_date TEXT,
    branch       TEXT,
    expense_type TEXT,
    amount       TEXT,
    currency     TEXT
);

CREATE TABLE stg_targets (
    source_month            TEXT NOT NULL,
    source_file             TEXT NOT NULL,
    branch                  TEXT,
    sales_target_usd        TEXT,
    gross_margin_target_pct TEXT,
    expense_budget_usd      TEXT
);

CREATE TABLE stg_headcount (
    source_month    TEXT NOT NULL,
    source_file     TEXT NOT NULL,
    branch          TEXT,
    headcount_start TEXT,
    hires           TEXT,
    leavers         TEXT,
    headcount_end   TEXT
);

CREATE TABLE exchange_rates (
    month       TEXT PRIMARY KEY,
    khr_per_usd NUMERIC(10,2) NOT NULL
);

-- The monthly files have different columns, so load them with Python (pandas to_sql) or
-- export the staging tables from SQLite first. A plain \copy of each file would fail when
-- the column order or a column name changes.
