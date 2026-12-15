"""Load landing files from data/raw into the warehouse (DuckDB stands in for Snowflake).

Billing exports are loaded one usage day at a time. Loading a day is re-run safe:
inside one transaction it deletes that day's partition and inserts it again, so
re-running a day (or a backfill) replaces rows instead of appending them.

Reference files (invoices, legacy export, bets, budgets) are small and are
replaced wholesale.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "warehouse.duckdb"
DEFAULT_RAW = ROOT / "data" / "raw"

# Explicit schema for the GCP JSONL so empty arrays / nulls never change inferred types.
GCP_COLUMNS = {
    "billing_account_id": "VARCHAR",
    "service": "STRUCT(id VARCHAR, description VARCHAR)",
    "sku": "STRUCT(id VARCHAR, description VARCHAR)",
    "usage_start_time": "VARCHAR",
    "usage_end_time": "VARCHAR",
    "project": "STRUCT(id VARCHAR, name VARCHAR)",
    "labels": "STRUCT(key VARCHAR, value VARCHAR)[]",
    "location": "STRUCT(region VARCHAR)",
    "resource": "STRUCT(name VARCHAR, global_name VARCHAR)",
    "cost": "DOUBLE",
    "currency": "VARCHAR",
    "usage": "STRUCT(amount DOUBLE, unit VARCHAR)",
    "credits": "STRUCT(name VARCHAR, amount DOUBLE, full_name VARCHAR, id VARCHAR, type VARCHAR)[]",
    "invoice": "STRUCT(month VARCHAR)",
    "cost_type": "VARCHAR",
    "adjustment_info": "STRUCT(id VARCHAR, description VARCHAR, mode VARCHAR, type VARCHAR)",
}

REFERENCE = {
    "invoices": ("invoices/invoices.csv",
                 "{'provider':'VARCHAR','billing_account_id':'VARCHAR','invoice_id':'VARCHAR',"
                 "'invoice_month':'VARCHAR','currency':'VARCHAR','amount_usd':'DECIMAL(18,2)'}"),
    "legacy_cost_by_team": ("legacy/cloudzero_cost_by_team.csv",
                            "{'month':'VARCHAR','team':'VARCHAR','cost_usd':'DECIMAL(18,2)'}"),
    "bets_daily": ("bets/bets_daily.csv", "{'date':'DATE','bets_placed':'BIGINT'}"),
    "budgets": ("budgets/budgets.csv",
                "{'team':'VARCHAR','month':'VARCHAR','budget_usd':'DECIMAL(18,2)'}"),
}


def connect(db: Path | str = DEFAULT_DB) -> duckdb.DuckDBPyConnection:
    Path(db).parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db))
    con.execute("create schema if not exists raw")
    return con


def _gcp_reader(path: Path) -> str:
    cols = ", ".join(f"'{k}': '{v}'" for k, v in GCP_COLUMNS.items())
    return f"read_json('{path}', format='newline_delimited', columns={{{cols}}})"


def _sources(raw: Path, day: date) -> dict[str, str]:
    d = day.isoformat()
    return {
        "aws_cur": f"read_parquet('{raw / 'aws_cur' / f'usage_date={d}' / 'part-0.parquet'}', hive_partitioning=false)",
        "gcp_billing": _gcp_reader(raw / "gcp_billing" / f"usage_date={d}" / "part-0.jsonl"),
    }


def _ensure_tables(con, raw: Path, day: date) -> None:
    for table, reader in _sources(raw, day).items():
        con.execute(
            f"create table if not exists raw.{table} as "
            f"select *, cast(null as date) as _partition_date, cast(null as varchar) as _loaded_from "
            f"from {reader} limit 0"
        )


def load_day(con, day: date, raw: Path = DEFAULT_RAW) -> dict[str, int]:
    """Replace the given usage day's partition in every billing table. Returns row counts."""
    _ensure_tables(con, raw, day)
    counts = {}
    con.execute("begin transaction")
    try:
        for table, reader in _sources(raw, day).items():
            con.execute(f"delete from raw.{table} where _partition_date = ?", [day])
            con.execute(
                f"insert into raw.{table} select *, cast(? as date), ? from {reader}",
                [day, reader.split("'")[1]],
            )
            counts[table] = con.execute(
                f"select count(*) from raw.{table} where _partition_date = ?", [day]
            ).fetchone()[0]
        con.execute("commit")
    except Exception:
        con.execute("rollback")
        raise
    return counts


def load_reference(con, raw: Path = DEFAULT_RAW) -> None:
    for table, (rel, cols) in REFERENCE.items():
        con.execute(
            f"create or replace table raw.{table} as select * from "
            f"read_csv('{raw / rel}', header=true, columns={cols})"
        )


def available_days(raw: Path = DEFAULT_RAW) -> list[date]:
    """Every usage day that has a landing partition for either provider."""
    days = set()
    for src in ("aws_cur", "gcp_billing"):
        days |= {date.fromisoformat(p.name.split("=")[1]) for p in (raw / src).glob("usage_date=*")}
    return sorted(days)


def days_for_invoice_month(raw: Path, month: date) -> list[date]:
    """Usage days to reload when closing `month`: every day of the month, plus any
    earlier day whose GCP landing file carries rows invoiced in this month
    (late-arriving month-end usage). Found by scanning the landing files, not assumed."""
    month = month.replace(day=1)
    in_month = [d for d in available_days(raw) if d.replace(day=1) == month]
    pattern = raw / "gcp_billing" / "usage_date=*" / "part-0.jsonl"
    con = duckdb.connect()
    try:
        late = con.execute(
            f"select distinct cast(substr(usage_start_time, 1, 10) as date) "
            f"from {_gcp_reader(pattern)} where invoice.month = ?",
            [month.strftime("%Y%m")],
        ).fetchall()
    finally:
        con.close()
    return sorted(set(in_month) | {d for (d,) in late})


def load_all(con, raw: Path = DEFAULT_RAW) -> None:
    load_reference(con, raw)
    for d in available_days(raw):
        load_day(con, d, raw)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--raw", default=str(DEFAULT_RAW), type=Path)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--day", type=date.fromisoformat)
    g.add_argument("--all", action="store_true")
    g.add_argument("--reference", action="store_true")
    a = ap.parse_args()
    con = connect(a.db)
    if a.all:
        load_all(con, a.raw)
    elif a.reference:
        load_reference(con, a.raw)
    else:
        print(load_day(con, a.day, a.raw))
    con.close()


if __name__ == "__main__":
    main()
