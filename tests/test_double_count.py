"""The GCP double-count trap, proven on raw data, and a naive model that falls into it.

The check `assert_ties_to_invoices` compares monthly totals produced by a model with
the provider invoices (an independent artifact: computed by the generator from its
own line items, not by SQL). The naive model sums every export line plus every
nested credit and must FAIL the check; the platform (FOCUS) model must pass.
"""

from decimal import Decimal

import pytest

NAIVE_MONTHLY = """
-- naive: SUM(cost) over every export row + every nested credit, by invoice month
with lines as (
    select 'AWS' as provider, cast(substr(bill_billing_period_start_date, 1, 7) as varchar) as m,
           sum(cast(line_item_unblended_cost as decimal(38,6))) as t
    from raw.aws_cur group by 1, 2
    union all
    select 'GCP', substr(invoice.month, 1, 4) || '-' || substr(invoice.month, 5, 2),
           sum(cast(cost as decimal(38,6)))
    from raw.gcp_billing group by 1, 2
    union all
    select 'GCP', substr(g.invoice.month, 1, 4) || '-' || substr(g.invoice.month, 5, 2),
           sum(cast(c.amount as decimal(38,6)))
    from raw.gcp_billing as g, unnest(g.credits) as u(c) group by 1, 2
)
select provider, m, sum(t) as total from lines group by 1, 2
"""

PLATFORM_MONTHLY = """
select case ProviderName when 'Google Cloud' then 'GCP' else ProviderName end,
       strftime(BillingPeriodStart, '%Y-%m'), sum(BilledCost)
from focus.focus_cost group by 1, 2
"""


def assert_ties_to_invoices(con, monthly_sql: str) -> None:
    totals = {(p, m): Decimal(t) for p, m, t in con.execute(monthly_sql).fetchall()}
    invoices = con.execute("select provider, invoice_month, amount_usd from raw.invoices").fetchall()
    assert invoices, "no invoices loaded"
    bad = []
    for provider, month, amount in invoices:
        got = totals.get((provider, month))
        if got is None or got.quantize(Decimal("0.01")) != amount:
            bad.append(f"{provider} {month}: model {got} vs invoice {amount}")
    assert not bad, "does not tie to invoices:\n" + "\n".join(bad)


def test_raw_gcp_export_contains_duplicated_credits(con):
    # Fails if the trap is not in the raw data: no separate credit line repeats a nested
    # credit, so there would be nothing for the platform to de-duplicate.
    nested, mirrored = con.execute("""
        with ids as (select distinct c.id from raw.gcp_billing, unnest(credits) as u(c))
        select
          (select sum(cast(c.amount as decimal(38,6))) from raw.gcp_billing, unnest(credits) as u(c)),
          (select sum(cast(cost as decimal(38,6))) from raw.gcp_billing
            where cost_type = 'adjustment' and adjustment_info.id in (select id from ids))
    """).fetchone()
    assert nested < 0
    assert mirrored == nested  # every nested credit dollar appears a second time


def test_naive_model_fails_the_double_count_check(con):
    # The naive model counts each GCP credit twice; the check must catch it. If this
    # test fails, the check is not able to detect the double count.
    with pytest.raises(AssertionError, match="GCP"):
        assert_ties_to_invoices(con, NAIVE_MONTHLY)


def test_platform_model_ties_to_invoices(con):
    # Fails if FOCUS keeps the duplicated credit lines, drops nested credits, or
    # groups GCP by usage month instead of invoice month.
    assert_ties_to_invoices(con, PLATFORM_MONTHLY)


def test_reported_double_count_matches_raw(con):
    # The dashboards report the naive error from marts.rpt_invoice_reconciliation. It
    # must equal the duplicated GCP credit total in the raw export, month by month,
    # and be zero for AWS. Fails if the mart's naive number is computed differently
    # (e.g. grouped by usage month, so month-end timing leaks in) or the mart is stale.
    mart = {(p, m): d for p, m, d in con.execute("""
        select provider_name, strftime(invoice_month, '%Y-%m'), naive_double_count
        from marts.rpt_invoice_reconciliation where invoice_amount is not null
    """).fetchall()}
    raw_dup = dict(con.execute("""
        with ids as (select distinct c.id from raw.gcp_billing, unnest(credits) as u(c))
        select substr(invoice.month,1,4)||'-'||substr(invoice.month,5,2),
               round(sum(cast(cost as decimal(38,6))), 2)
        from raw.gcp_billing
        where cost_type = 'adjustment' and adjustment_info.id in (select id from ids)
        group by 1
    """).fetchall())
    # every invoiced month must have its duplicated credits (raw also holds lines for the
    # not-yet-invoiced 2027-01, from late-arriving Dec 31 usage)
    assert {m for (_, m) in mart} <= set(raw_dup)
    for (provider, m), diff in mart.items():
        expected = raw_dup[m] if provider == "Google Cloud" else 0
        assert diff == expected, f"{provider} {m}: mart naive error {diff} vs raw {expected}"
