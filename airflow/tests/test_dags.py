"""Airflow DAG tests. Run with the Airflow virtualenv: `make test-airflow`.

They drive the real DAGs with `airflow dags test` against a private copy of the
warehouse, so they need `make data build` first.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
AIRFLOW = str(Path(sys.executable).parent / "airflow")


@pytest.fixture
def sandbox(tmp_path):
    """Private warehouse + landing folder (symlinked) + Airflow home."""
    raw = tmp_path / "raw"
    raw.mkdir()
    for d in ("aws_cur", "gcp_billing", "legacy", "bets", "budgets"):
        (raw / d).symlink_to(ROOT / "data" / "raw" / d)
    (raw / "invoices").mkdir()
    shutil.copy(ROOT / "data" / "raw" / "invoices" / "invoices.csv", raw / "invoices" / "invoices.csv")
    shutil.copy(ROOT / "data" / "warehouse.duckdb", tmp_path / "w.duckdb")
    env = {
        **os.environ,
        "AIRFLOW_HOME": str(tmp_path / "airflow_home"),
        "AIRFLOW__CORE__DAGS_FOLDER": str(ROOT / "airflow" / "dags"),
        "AIRFLOW__CORE__LOAD_EXAMPLES": "False",
        "WAREHOUSE_PATH": str(tmp_path / "w.duckdb"),
        "RAW_PATH": str(raw),
        "PUBLISHED_PATH": str(tmp_path / "published"),
        "ALERTS_PATH": str(tmp_path / "alerts.log"),
    }
    env.setdefault("DBT_BIN", shutil.which("dbt") or str(ROOT / ".venv" / "bin" / "dbt"))
    subprocess.run([AIRFLOW, "db", "migrate"], env=env, check=True, capture_output=True)
    return tmp_path, env


def dags_test(env, dag_id, date):
    return subprocess.run([AIRFLOW, "dags", "test", dag_id, date], env=env,
                          capture_output=True, text=True, timeout=600)


def test_dags_import_cleanly(sandbox):
    # Fails on any import/parse error in the DAG file (it would silently vanish from the scheduler).
    _, env = sandbox
    r = subprocess.run([AIRFLOW, "dags", "list-import-errors"], env=env, capture_output=True, text=True)
    assert "cloud_cost_pipeline.py" not in r.stdout, r.stdout


def test_month_close_publishes_when_invoices_tie(sandbox):
    # Fails if the gate blocks a month that ties, or publish does not run after it.
    tmp, env = sandbox
    r = dags_test(env, "cloud_cost_month_close", "2026-12-03")  # closes 2026-11
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
    assert (tmp / "published" / "2026-11" / "_CLOSED.json").exists()


def test_month_close_on_the_3rd_with_the_next_month_in_progress(sandbox):
    # Realistic close: on 2026-12-03 the warehouse holds usage through 2026-12-02 only,
    # while reference files (legacy export, invoices) may already cover December.
    # Fails if any check compares a month in progress with full-month numbers (the
    # dbt build would fail and November would never publish).
    import sys as _sys
    from datetime import date

    tmp, env = sandbox
    _sys.path.insert(0, str(ROOT))
    from pipeline import ingest

    (tmp / "w.duckdb").unlink()
    con = ingest.connect(tmp / "w.duckdb")
    ingest.load_reference(con, tmp / "raw")
    for d in ingest.available_days(tmp / "raw"):
        if d <= date(2026, 12, 2):
            ingest.load_day(con, d, tmp / "raw")
    con.close()
    r = dags_test(env, "cloud_cost_month_close", "2026-12-03")
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
    assert (tmp / "published" / "2026-11" / "_CLOSED.json").exists()


def test_month_close_reloads_late_rows_from_previous_month(sandbox):
    # 2026-10-31 GCP usage partly carries invoice.month 202611. If the warehouse has a
    # stale copy of that partition, closing November must reload it from landing and
    # publish. Fails if the close only reloads usage days inside the month.
    import duckdb

    tmp, env = sandbox
    with duckdb.connect(str(tmp / "w.duckdb")) as c:
        n = c.execute("""delete from raw.gcp_billing
                         where _partition_date = '2026-10-31' and invoice.month = '202611'""").fetchone()[0]
    assert n > 0, "fixture: expected late-arriving rows on 2026-10-31"
    r = dags_test(env, "cloud_cost_month_close", "2026-12-03")
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
    assert (tmp / "published" / "2026-11" / "_CLOSED.json").exists()


def test_broken_invoice_fails_gate_and_blocks_publish(sandbox):
    # The GCP November invoice lands one cent higher than the platform. The gate task
    # must fail (without retries), publish must not run, and an alert must be raised.
    # Fails if the gate swallows the mismatch, retries it, or publish runs anyway.
    tmp, env = sandbox
    inv = tmp / "raw" / "invoices" / "invoices.csv"
    lines = inv.read_text().splitlines()
    lines = [l.replace(",2026-11,USD,781321.76", ",2026-11,USD,781321.77") for l in lines]
    assert any(l.endswith("781321.77") for l in lines), "fixture invoice changed; update test"
    inv.write_text("\n".join(lines) + "\n")

    r = dags_test(env, "cloud_cost_month_close", "2026-12-03")
    out = r.stdout + r.stderr
    assert r.returncode != 0
    assert "Month close 2026-11 blocked" in out
    assert not (tmp / "published" / "2026-11").exists()
    alerts = (tmp / "alerts.log").read_text()
    assert '"task_id": "reconciliation_gate"' in alerts
    assert '"try_number": 1' in alerts and '"try_number": 2' not in alerts


def test_scheduled_daily_run_loads_the_day_that_ended(sandbox):
    # The run that fires at 2026-10-02 00:00 must load usage day 2026-10-01, the only
    # day whose files exist in this landing folder. Fails if ingest is keyed on the
    # firing time (it would look for 2026-10-02 and fail after retries).
    import duckdb

    tmp, env = sandbox
    for src in ("aws_cur", "gcp_billing"):
        link = tmp / "raw" / src
        link.unlink()
        link.mkdir()
        (link / "usage_date=2026-10-01").symlink_to(ROOT / "data" / "raw" / src / "usage_date=2026-10-01")
    with duckdb.connect(str(tmp / "w.duckdb")) as c:
        c.execute("delete from raw.aws_cur where _partition_date = '2026-10-01'")
    r = dags_test(env, "cloud_cost_daily", "2026-10-02")
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
    with duckdb.connect(str(tmp / "w.duckdb"), read_only=True) as c:
        n = c.execute("select count(*) from raw.aws_cur where _partition_date = '2026-10-01'").fetchone()[0]
    assert n > 0


def test_daily_ingest_rerun_is_idempotent(sandbox):
    # Running the same day twice must leave the warehouse unchanged.
    # Fails if ingest appends to the day's partition instead of replacing it.
    import duckdb

    tmp, env = sandbox
    q = "select count(*), sum(BilledCost) from focus.focus_cost"
    with duckdb.connect(str(tmp / "w.duckdb"), read_only=True) as c:
        before = c.execute(q).fetchone()
    for _ in range(2):
        r = dags_test(env, "cloud_cost_daily", "2026-11-01")  # loads 2026-10-31
        assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
    with duckdb.connect(str(tmp / "w.duckdb"), read_only=True) as c:
        assert c.execute(q).fetchone() == before
