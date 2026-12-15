-- The "naive" number: add up every cost line in each export plus every nested
-- credit, by usage month. This is what a first-pass SUM() over the exports gives.
-- It is kept only to show how wrong it is (rpt_invoice_reconciliation, bridge).
with aws as (
    select 'AWS' as provider_name, date_trunc('month', usage_date) as usage_month,
           sum(unblended_cost) as naive_total
    from {{ ref('stg_aws_cur') }}
    group by 1, 2
),
gcp_lines as (
    select date_trunc('month', usage_date) as usage_month, sum(cost) as amt
    from {{ ref('stg_gcp_billing') }}
    group by 1
),
gcp_nested as (
    select date_trunc('month', g.usage_date) as usage_month, sum(c.amount) as amt
    from {{ ref('stg_gcp_billing_credits') }} as c
    join {{ ref('stg_gcp_billing') }} as g on g.line_id = c.parent_line_id
    group by 1
),
gcp as (
    select 'Google Cloud' as provider_name, l.usage_month,
           l.amt + coalesce(n.amt, 0) as naive_total
    from gcp_lines as l
    left join gcp_nested as n on n.usage_month = l.usage_month
)
select * from aws
union all
select * from gcp
