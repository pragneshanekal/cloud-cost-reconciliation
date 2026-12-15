-- FOCUS total = source total, per provider and billing period, recomputed straight
-- from the raw landing tables (not from staging), plus usage row counts.
-- Fails when: a join in staging/FOCUS fans out (e.g. credits joined to a duplicated
-- parent row), a charge type is dropped in the CASE mapping (AWS Refund), nested
-- credits are lost or doubled, or mirror lines leak into FOCUS.
with aws_src as (
    select 'AWS' as provider_name,
           cast(substr(bill_billing_period_start_date, 1, 10) as date) as period,
           sum(cast(line_item_unblended_cost as decimal(38, 6))) as total,
           sum(case when line_item_line_item_type = 'Usage' then 1 else 0 end) as usage_rows
    from {{ source('raw', 'aws_cur') }}
    group by 1, 2
),
gcp_nested_ids as (
    select distinct {{ elem_field('c', 'id', 'varchar') }} as id
    from {{ source('raw', 'gcp_billing') }} as g
    {{ unnest_from('g', 'credits', 'c') }}
),
gcp_lines as (
    select cast(substr(invoice.month, 1, 4) || '-' || substr(invoice.month, 5, 2) || '-01' as date) as period,
           sum(cast(cost as decimal(38, 6))) as total,
           sum(case when cost_type = 'regular' then 1 else 0 end) as usage_rows
    from {{ source('raw', 'gcp_billing') }}
    where not (cost_type = 'adjustment'
               and coalesce(adjustment_info.id, '') in (select id from gcp_nested_ids))
    group by 1
),
gcp_nested as (
    select cast(substr(g.invoice.month, 1, 4) || '-' || substr(g.invoice.month, 5, 2) || '-01' as date) as period,
           sum(cast({{ elem_field('c', 'amount', 'double') }} as decimal(38, 6))) as total
    from {{ source('raw', 'gcp_billing') }} as g
    {{ unnest_from('g', 'credits', 'c') }}
    group by 1
),
src as (
    select * from aws_src
    union all
    select 'Google Cloud', l.period, l.total + coalesce(n.total, 0), l.usage_rows
    from gcp_lines as l left join gcp_nested as n on n.period = l.period
),
focus as (
    select ProviderName as provider_name, BillingPeriodStart as period,
           sum(BilledCost) as total,
           sum(case when ChargeCategory = 'Usage' then 1 else 0 end) as usage_rows
    from {{ ref('focus_cost') }}
    group by 1, 2
)
select coalesce(s.provider_name, f.provider_name) as provider_name,
       coalesce(s.period, f.period) as period,
       s.total as source_total, f.total as focus_total,
       s.usage_rows as source_usage_rows, f.usage_rows as focus_usage_rows
from src as s
full outer join focus as f on f.provider_name = s.provider_name and f.period = s.period
where s.total is null or f.total is null
   or s.total <> f.total or s.usage_rows <> f.usage_rows
