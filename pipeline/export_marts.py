"""Export the reporting marts to Parquet for the dashboards.

The Evidence site reads these files, not the live warehouse: the published site
is a snapshot of reconciled marts (and Parquet is readable across DuckDB versions).
Nothing is exported unless every invoiced month passes the month-close gate.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb

from pipeline.gate import ReconciliationGateError, check_month_close

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "dashboards" / "sources" / "warehouse" / "data"


def export(db: Path, out: Path) -> list[str]:
    con = duckdb.connect(str(db), read_only=True)
    try:
        months = [m for (m,) in con.execute(
            "select distinct invoice_month from marts.rpt_invoice_reconciliation "
            "where invoice_amount is not null order by 1"
        ).fetchall()]
        if not months:
            raise ReconciliationGateError("no invoiced months to publish")
        for m in months:
            check_month_close(con, m)  # raises: nothing gets exported
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("*.parquet"):
            old.unlink()
        tables = [t for (t,) in con.execute(
            "select table_name from information_schema.tables where table_schema = 'marts' order by 1"
        ).fetchall()]
        for t in tables:
            con.execute(f"copy (select * from marts.{t}) to '{out / (t + '.parquet')}' (format parquet)")
    finally:
        con.close()
    return tables


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "data" / "warehouse.duckdb"))
    ap.add_argument("--out", default=str(DEFAULT_OUT), type=Path)
    a = ap.parse_args()
    print("exported:", ", ".join(export(Path(a.db), a.out)))
