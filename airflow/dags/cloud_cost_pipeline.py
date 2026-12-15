"""Cloud cost pipeline DAGs.

cloud_cost_daily        ingest the usage day that just ended (replaces its partition) -> dbt build
cloud_cost_month_close  reload the month -> dbt build -> reconciliation gate -> publish

Re-run safety: ingest deletes and re-inserts the day's partition in one transaction,
and every dbt model is rebuilt in full, so clearing and re-running any task or day
gives the same result.

Failure handling: transient steps (ingest, dbt) retry; the gate raises
AirflowFailException, which is never retried (a mismatch with an invoice does not
fix itself), and publish runs only if the gate succeeded. Every task failure calls
`alert`, which logs and appends a JSON line to data/alerts.log.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from airflow.sdk import DAG, Param
from airflow.providers.standard.operators.python import PythonOperator
from airflow.timetables.interval import CronDataIntervalTimetable

try:
    from airflow.sdk.exceptions import AirflowFailException
except ImportError:  # Airflow 2.x
    from airflow.exceptions import AirflowFailException

REPO = Path(os.environ.get("CLOUD_COST_REPO", Path(__file__).resolve().parents[2]))
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

log = logging.getLogger("cloud_cost")


def warehouse_path() -> Path:
    return Path(os.environ.get("WAREHOUSE_PATH", REPO / "data" / "warehouse.duckdb"))


def raw_path() -> Path:
    return Path(os.environ.get("RAW_PATH", REPO / "data" / "raw"))


def alert(context) -> None:
    """on_failure_callback: log loudly and append to an alerts file (stand-in for Slack/PagerDuty)."""
    ti = context.get("task_instance")
    record = {
        "at": datetime.now(timezone.utc).isoformat(),
        "dag_id": getattr(ti, "dag_id", None),
        "task_id": getattr(ti, "task_id", None),
        "run_id": context.get("run_id"),
        "try_number": getattr(ti, "try_number", None),
        "error": str(context.get("exception")),
    }
    log.error("ALERT cloud-cost task failed: %s", json.dumps(record))
    alerts = Path(os.environ.get("ALERTS_PATH", REPO / "data" / "alerts.log"))
    alerts.parent.mkdir(parents=True, exist_ok=True)
    with alerts.open("a") as f:
        f.write(json.dumps(record) + "\n")


def _connect():
    from pipeline import ingest

    return ingest.connect(warehouse_path())


def ingest_day(data_interval_start, **_) -> dict:
    """Load the usage day that just ended: the run's data interval [D, D+1) fires at D+1 00:00."""
    from pipeline import ingest

    day = data_interval_start.date()
    con = _connect()
    try:
        counts = ingest.load_day(con, day, raw_path())
    finally:
        con.close()
    log.info("loaded %s: %s", day, counts)
    return counts


def dbt_build(**_) -> None:
    dbt = os.environ.get("DBT_BIN") or shutil.which("dbt") or str(REPO / ".venv" / "bin" / "dbt")
    # month_close-tagged tests (invoice tie-out) are enforced by the gate, not daily.
    cmd = [dbt, "build", "--profiles-dir", ".", "--exclude", "tag:month_close"]
    env = {**os.environ, "WAREHOUSE_PATH": str(warehouse_path())}
    r = subprocess.run(cmd, cwd=REPO / "dbt", env=env, capture_output=True, text=True)
    log.info(r.stdout[-5000:])
    if r.returncode != 0:
        raise RuntimeError(f"dbt build failed (exit {r.returncode}):\n{r.stdout[-3000:]}{r.stderr[-2000:]}")


def month_to_close(params: dict, logical_date) -> date:
    """The month before the run's logical date, unless params.month (YYYY-MM) is given."""
    if params.get("month"):
        return date.fromisoformat(params["month"] + "-01")
    first = logical_date.date().replace(day=1)
    return (first - timedelta(days=1)).replace(day=1)


def reload_month(params: dict, logical_date, **_) -> int:
    from pipeline import ingest

    month = month_to_close(params, logical_date)
    con = _connect()
    try:
        ingest.load_reference(con, raw_path())  # invoices may have been (re)issued
        # the month's days + earlier days holding late rows invoiced in this month
        days = ingest.days_for_invoice_month(raw_path(), month)
        for d in days:
            ingest.load_day(con, d, raw_path())
    finally:
        con.close()
    if not days:
        raise AirflowFailException(f"no landing files for {month:%Y-%m}")
    log.info("reloaded %d days for invoice month %s (%s..%s)", len(days), f"{month:%Y-%m}", days[0], days[-1])
    return len(days)


def reconciliation_gate(params: dict, logical_date, **_) -> dict:
    import duckdb

    from pipeline.gate import ReconciliationGateError, check_month_close

    month = month_to_close(params, logical_date)
    con = duckdb.connect(str(warehouse_path()), read_only=True)
    try:
        summary = check_month_close(con, month)
    except ReconciliationGateError as e:
        # Permanent: fail now, skip retries, block publish.
        raise AirflowFailException(str(e)) from e
    finally:
        con.close()
    log.info("month close %s tied out: %s", summary["month"], summary)
    return summary


def publish(params: dict, logical_date, ti, **_) -> str:
    import duckdb

    from pipeline.publish import publish_month

    month = month_to_close(params, logical_date)
    summary = ti.xcom_pull(task_ids="reconciliation_gate")
    if not summary:
        raise AirflowFailException("gate summary missing; refusing to publish")
    con = duckdb.connect(str(warehouse_path()), read_only=True)
    try:
        out = Path(os.environ.get("PUBLISHED_PATH", REPO / "data" / "published"))
        target = publish_month(con, month, summary, out)
    finally:
        con.close()
    log.info("published %s", target)
    return str(target)


DEFAULT_ARGS = {
    "owner": "finops-data",
    "retries": 2,
    "retry_delay": timedelta(seconds=20),
    "on_failure_callback": alert,
}

with DAG(
    dag_id="cloud_cost_daily",
    description="Ingest one usage day of AWS + GCP billing (replace partition), rebuild models",
    start_date=datetime(2026, 10, 1, tzinfo=timezone.utc),
    end_date=datetime(2026, 12, 31, tzinfo=timezone.utc),
    # Data-interval timetable: the run that fires at D+1 00:00 covers usage day D.
    # (Airflow 3's "@daily" is a trigger timetable whose logical date is the firing
    # time, which would point ingest at a day that has only just started.)
    schedule=CronDataIntervalTimetable("0 0 * * *", timezone="UTC"),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["cloud-cost"],
) as daily:
    t_ingest = PythonOperator(task_id="ingest_day", python_callable=ingest_day)
    t_build = PythonOperator(task_id="dbt_build", python_callable=dbt_build)
    t_ingest >> t_build

with DAG(
    dag_id="cloud_cost_month_close",
    description="Reload the month, rebuild, gate on invoice tie-out, then publish",
    start_date=datetime(2026, 11, 1, tzinfo=timezone.utc),
    schedule="0 6 3 * *",  # 3rd of each month: invoices are final by then
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    params={"month": Param("", type="string", description="YYYY-MM to close; default: previous month")},
    tags=["cloud-cost"],
) as month_close:
    m_reload = PythonOperator(task_id="reload_month", python_callable=reload_month)
    m_build = PythonOperator(task_id="dbt_build", python_callable=dbt_build)
    m_gate = PythonOperator(task_id="reconciliation_gate", python_callable=reconciliation_gate, retries=0)
    m_publish = PythonOperator(task_id="publish", python_callable=publish)
    m_reload >> m_build >> m_gate >> m_publish
