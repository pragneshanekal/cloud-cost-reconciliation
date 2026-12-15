"""Re-running a day must replace its partition, never append to it."""

from datetime import date

import duckdb

from pipeline import ingest
from tests.conftest import RAW, run_dbt

DAY = date(2026, 11, 30)  # month-end: has late-arriving GCP rows and credit lines


def snapshot(con):
    return con.execute("""
        select
          (select count(*) from raw.aws_cur),
          (select sum(cast(line_item_unblended_cost as decimal(38,6))) from raw.aws_cur),
          (select count(*) from raw.gcp_billing),
          (select sum(cast(cost as decimal(38,6))) from raw.gcp_billing)
    """).fetchone()


def test_reloading_a_day_leaves_rows_and_totals_unchanged(tmp_path):
    # Fails if load_day appends (INSERT without the DELETE of the day's partition):
    # the second load would double the day's rows and cost.
    con = duckdb.connect(str(tmp_path / "w.duckdb"))
    con.execute("create schema raw")
    ingest.load_day(con, date(2026, 11, 29), RAW)
    ingest.load_day(con, DAY, RAW)
    first = snapshot(con)
    ingest.load_day(con, DAY, RAW)
    ingest.load_day(con, DAY, RAW)
    assert snapshot(con) == first
    # and the other day's partition was not touched
    n = con.execute("select count(*) from raw.aws_cur where _partition_date = '2026-11-29'").fetchone()[0]
    assert n > 0


def test_rerunning_a_day_end_to_end_leaves_marts_unchanged(warehouse_copy):
    # Re-run the daily pipeline (ingest the day + dbt build) on the full warehouse.
    # Fails if any layer appends instead of replacing: FOCUS row count or the
    # reconciliation would change.
    q = """select (select count(*) from focus.focus_cost),
                  (select sum(BilledCost) from focus.focus_cost),
                  (select list(platform_billed_cost order by provider_name, invoice_month)
                     from marts.rpt_invoice_reconciliation)"""
    with duckdb.connect(str(warehouse_copy)) as con:
        before = con.execute(q).fetchone()
        ingest.load_day(con, DAY, RAW)
    r = run_dbt(warehouse_copy, "build", "--exclude", "tag:month_close")
    assert r.returncode == 0, r.stdout[-3000:]
    with duckdb.connect(str(warehouse_copy), read_only=True) as con:
        assert con.execute(q).fetchone() == before
