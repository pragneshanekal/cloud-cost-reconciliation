-- Classify every GCP export row.
--   usage          regular usage rows (their credits are nested in `credits`)
--   credit_mirror  separate credit lines that repeat a nested credit: identified by
--                  adjustment_info.id matching a nested credit id. Counting these AND
--                  the nested credits is the double count.
--   adjustment     genuine standalone adjustments (SLA credits, billing corrections)
with nested_credit_ids as (
    select distinct credit_id from {{ ref('stg_gcp_billing_credits') }}
)
select
    g.*,
    case
        when g.cost_type = 'regular' then 'usage'
        when g.adjustment_id in (select credit_id from nested_credit_ids) then 'credit_mirror'
        else 'adjustment'
    end as line_class
from {{ ref('stg_gcp_billing') }} as g
