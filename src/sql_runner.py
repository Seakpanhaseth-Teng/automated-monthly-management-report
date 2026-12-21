"""Run analysis.sql and return each answer as a DataFrame, keyed by question."""
import re
import sqlite3
from pathlib import Path

import pandas as pd

PROJECT = Path(__file__).resolve().parents[1]


def connect():
    """Open the database and create the temporary views and tables from the @setup block."""
    path = PROJECT / "data" / "staging.db"
    if not path.exists():
        raise SystemExit("Database not found. Run generate_data.py first.")
    con = sqlite3.connect(path)
    con.executescript(blocks()["setup"])
    return con


def blocks():
    text = (PROJECT / "sql" / "analysis.sql").read_text(encoding="utf-8")
    parts = re.split(r"^-- @(\w+)(.*)$", text, flags=re.M)
    return {parts[i]: parts[i + 2] for i in range(1, len(parts), 3)}


def titles():
    text = (PROJECT / "sql" / "analysis.sql").read_text(encoding="utf-8")
    return {k: t.strip(" -") for k, t in re.findall(r"^-- @(Q\w+)(.*)$", text, flags=re.M)}


def run_all(con):
    return {k: pd.read_sql(sql, con) for k, sql in blocks().items() if k != "setup"}
