-- Month-close rule: for every provider invoice, platform billed cost = invoice to the cent.
-- Fails when: GCP credit lines that repeat nested credits are kept (-$77k to -$105k per
-- month), nested credits are dropped, cost is grouped by usage month instead of
-- invoice month (late-arriving GCP usage, ~$10k/month), or a month is missing.
-- Tagged month_close: daily runs skip it (a month in progress is not expected to tie);
-- the Airflow month-close gate enforces it.
{{ config(tags=['month_close']) }}
select *
from {{ ref('rpt_invoice_reconciliation') }}
where invoice_amount is not null
  and (platform_billed_cost is null or difference <> 0)
