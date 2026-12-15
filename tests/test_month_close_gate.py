"""The month-close gate must block publishing when an invoice does not tie out."""

from datetime import date

import duckdb
import pytest

from pipeline.gate import ReconciliationGateError, check_month_close
from tests.conftest import run_dbt

MONTH = date(2026, 11, 1)


def test_gate_passes_for_a_month_that_ties(con):
    # Fails if the platform no longer ties to the November invoices.
    summary = check_month_close(con, MONTH)
    assert {p["provider"] for p in summary["providers"]} == {"AWS", "Google Cloud"}


def test_broken_invoice_fails_the_gate(warehouse_copy):
    # A provider re-issues November's GCP invoice $0.01 higher. After the normal
    # refresh (dbt build) the gate must raise. Fails if the gate compares with a
    # tolerance, ignores a provider, or reads stale data.
    with duckdb.connect(str(warehouse_copy)) as c:
        c.execute("""update raw.invoices set amount_usd = amount_usd + 0.01
                     where provider = 'GCP' and invoice_month = '2026-11'""")
    r = run_dbt(warehouse_copy, "build", "--exclude", "tag:month_close")
    assert r.returncode == 0, r.stdout[-3000:]
    with duckdb.connect(str(warehouse_copy), read_only=True) as c:
        with pytest.raises(ReconciliationGateError, match="Google Cloud"):
            check_month_close(c, MONTH)
        # other months are unaffected
        check_month_close(c, date(2026, 10, 1))


def test_missing_invoice_fails_the_gate(warehouse_copy):
    # The AWS invoice for the month never arrived. Fails if the gate only checks the
    # invoices it happens to find.
    with duckdb.connect(str(warehouse_copy)) as c:
        c.execute("delete from raw.invoices where provider = 'AWS' and invoice_month = '2026-11'")
    r = run_dbt(warehouse_copy, "build", "--exclude", "tag:month_close")
    assert r.returncode == 0, r.stdout[-3000:]
    with duckdb.connect(str(warehouse_copy), read_only=True) as c:
        with pytest.raises(ReconciliationGateError, match="AWS"):
            check_month_close(c, MONTH)


def test_provider_missing_entirely_fails_the_gate(warehouse_copy):
    # Neither the GCP export nor the GCP invoice arrived for November. Fails if the gate
    # only checks the providers it happens to find (it would publish an AWS-only month).
    with duckdb.connect(str(warehouse_copy)) as c:
        c.execute("delete from raw.gcp_billing where invoice.month = '202611'")
        c.execute("delete from raw.invoices where provider = 'GCP' and invoice_month = '2026-11'")
    # models only: other data tests (legacy parity) rightly fail with a feed missing
    r = run_dbt(warehouse_copy, "run", "--select", "+rpt_invoice_reconciliation", "+rpt_reconciliation_bridge")
    assert r.returncode == 0, r.stdout[-3000:]
    with duckdb.connect(str(warehouse_copy), read_only=True) as c:
        with pytest.raises(ReconciliationGateError, match="Google Cloud: no invoice and no billing data"):
            check_month_close(c, MONTH)
