-- Net cost of each GCP row the platform keeps (usage + genuine adjustments):
-- row cost + its nested credits, with its usage month and its invoice month.
with credits as (
    select parent_line_id, sum(amount) as nested_credits
    from {{ ref('stg_gcp_billing_credits') }}
    group by 1
)
select
    g.line_id,
    g.line_class,
    date_trunc('month', g.usage_date)            as usage_month,
    g.invoice_month,
    g.cost + coalesce(c.nested_credits, 0)       as net_cost
from {{ ref('int_gcp_lines_classified') }} as g
left join credits as c on c.parent_line_id = g.line_id
where g.line_class in ('usage', 'adjustment')
