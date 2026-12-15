-- The "naive" number, one definition everywhere: add up every cost line in each
-- export plus every nested credit, grouped by invoice month (AWS billing period,
-- GCP invoice.month). It is grouped the same way as the invoice on purpose, so its
-- gap to the invoice is purely the double count (GCP credits counted twice).
-- Kept only to show how wrong it is (rpt_invoice_reconciliation, bridge, dashboards).
with aws as (
    select 'AWS' as provider_name, billing_period_start as invoice_month,
           sum(unblended_cost) as naive_total
    from {{ ref('stg_aws_cur') }}
    group by 1, 2
),
gcp_lines as (
    select invoice_month, sum(cost) as amt
    from {{ ref('stg_gcp_billing') }}
    group by 1
),
gcp_nested as (
    select g.invoice_month, sum(c.amount) as amt
    from {{ ref('stg_gcp_billing_credits') }} as c
    join {{ ref('stg_gcp_billing') }} as g on g.line_id = c.parent_line_id
    group by 1
),
gcp as (
    select 'Google Cloud' as provider_name, l.invoice_month,
           l.amt + coalesce(n.amt, 0) as naive_total
    from gcp_lines as l
    left join gcp_nested as n on n.invoice_month = l.invoice_month
)
select * from aws
union all
select * from gcp
