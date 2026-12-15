"""Export the reporting marts to Parquet for the dashboards.

The Evidence site reads these files, not the live warehouse: the published site
is a snapshot of reconciled marts (and Parquet is readable across DuckDB versions).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "dashboards" / "sources" / "warehouse" / "data"


def export(db: Path, out: Path) -> list[str]:
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.parquet"):
        old.unlink()
    con = duckdb.connect(str(db), read_only=True)
    try:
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
