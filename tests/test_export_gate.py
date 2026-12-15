"""The dashboards are built from an export of the marts; it must refuse to publish a
month that does not tie out."""

import duckdb
import pytest

from pipeline.export_marts import export
from pipeline.gate import ReconciliationGateError
from tests.conftest import run_dbt


def test_export_refuses_when_an_invoice_does_not_tie(warehouse_copy, tmp_path):
    # Fails if the export (and so the dashboard build) publishes marts for a month the
    # gate would block: here the GCP November invoice is one cent off.
    with duckdb.connect(str(warehouse_copy)) as c:
        c.execute("""update raw.invoices set amount_usd = amount_usd + 0.01
                     where provider = 'GCP' and invoice_month = '2026-11'""")
    run_dbt(warehouse_copy, "run")
    out = tmp_path / "export"
    with pytest.raises(ReconciliationGateError, match="2026-11"):
        export(warehouse_copy, out)
    assert not list(out.glob("*.parquet")) if out.exists() else True


def test_export_writes_every_mart_when_all_months_tie(con, tmp_path):
    # Fails if a tied warehouse is refused or a mart is missing from the export.
    from tests.conftest import WAREHOUSE

    tables = export(WAREHOUSE, tmp_path / "export")
    assert "rpt_invoice_reconciliation" in tables
    assert len(list((tmp_path / "export").glob("*.parquet"))) == len(tables)
