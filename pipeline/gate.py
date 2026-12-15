"""Month-close reconciliation gate.

Publishing a month is allowed only if, for every provider invoice of that month,
the platform billed cost equals the invoice to the cent and the reconciliation
bridge has no unexplained residual. Anything else raises ReconciliationGateError.
"""

from __future__ import annotations

from datetime import date


# Every month must be reconciled for every provider we are billed by. A provider
# with neither data nor an invoice is a missing feed, not a pass.
EXPECTED_PROVIDERS = ("AWS", "Google Cloud")


class ReconciliationGateError(RuntimeError):
    """The month does not tie out to the provider invoices. Not retryable."""


def check_month_close(con, month: date) -> dict:
    month = month.replace(day=1)
    rows = con.execute(
        """
        select provider_name, invoice_amount, platform_billed_cost, difference, status
        from marts.rpt_invoice_reconciliation
        where invoice_month = ?
        order by provider_name
        """,
        [month],
    ).fetchall()
    problems = []
    if not rows:
        problems.append(f"no invoices found for {month:%Y-%m}")
    present = {r[0] for r in rows}
    for provider in EXPECTED_PROVIDERS:
        if provider not in present:
            problems.append(f"{provider}: no invoice and no billing data for {month:%Y-%m}")
    for provider, invoice, platform, diff, status in rows:
        if invoice is None:
            problems.append(f"{provider}: platform has cost but no invoice was loaded")
        elif status != "tied":
            problems.append(
                f"{provider}: invoice {invoice} vs platform {platform} (difference {diff}, {status})"
            )
    residuals = con.execute(
        """
        select provider_name, step, amount
        from marts.rpt_reconciliation_bridge
        where invoice_month = ? and step_kind = 'residual' and amount <> 0
        """,
        [month],
    ).fetchall()
    for provider, step, amount in residuals:
        problems.append(f"{provider}: bridge residual '{step}' = {amount}")
    if problems:
        raise ReconciliationGateError(
            f"Month close {month:%Y-%m} blocked:\n  - " + "\n  - ".join(problems)
        )
    return {
        "month": f"{month:%Y-%m}",
        "providers": [
            {"provider": p, "invoice": str(i), "platform": str(pl)} for p, i, pl, _, _ in rows
        ],
    }
