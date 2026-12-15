-- Classify every GCP export row.
--   usage          regular usage rows (their credits are nested in `credits`)
--   credit_mirror  separate credit lines that repeat a nested credit: identified by
--                  adjustment_info.id matching a nested credit id. Counting these AND
--                  the nested credits is the double count.
--   adjustment     genuine standalone adjustments (SLA credits, billing corrections)
--   unmapped       any other cost_type (e.g. tax, rounding error: out of scope). It is
--                  kept with a NULL ChargeCategory so the focus_cost tests fail loudly.
with nested_credit_ids as (
    select distinct credit_id from {{ ref('stg_gcp_billing_credits') }}
)
select
    g.*,
    case
        when g.cost_type = 'regular' then 'usage'
        when g.cost_type = 'adjustment'
         and g.adjustment_id in (select credit_id from nested_credit_ids) then 'credit_mirror'
        when g.cost_type = 'adjustment' then 'adjustment'
        else 'unmapped'
    end as line_class
from {{ ref('stg_gcp_billing') }} as g
