-- Platform vs legacy tool, team x month. Each difference is assigned to a named
-- cause, computed from platform data by re-applying the legacy tool's documented
-- behaviour:
--   credits_and_refunds  legacy reports pre-credit cost
--   tag_rules            legacy matches only the exact `team` key and value; the rest
--                        goes to its own Untagged bucket (our Unallocated row)
--   timing               legacy books the last day of a month into the next month
--   rounding             legacy reports cents per team-month
-- `unexplained` = legacy export - expected legacy. It must be $0.00.
-- Months in progress (not every usage day loaded yet) are left out.
with teams as (
    -- our teams, Unallocated, and any team only the legacy tool knows (so its cost
    -- shows up as unexplained instead of silently falling out of the comparison)
    select team from {{ ref('teams') }}
    union
    select 'Unallocated'
    union
    select distinct team from {{ ref('stg_legacy_cost_by_team') }}
),
-- Only months the warehouse holds completely (every usage day loaded). A month in
-- progress cannot match a legacy number that already covers the full month.
loaded_days as (
    select distinct x_usage_date as d from {{ ref('fct_cost_allocated') }}
),
complete_months as (
    select date_trunc('month', d) as month
    from loaded_days
    group by 1
    having count(*) = max(extract(day from last_day(d)))
),
months as (
    select distinct l.month
    from {{ ref('stg_legacy_cost_by_team') }} as l
    join complete_months as c on c.month = l.month
),
grid as (
    select t.team, m.month from teams as t cross join months as m
),
rows_ as (
    select
        a.team,
        a.charge_month,
        a.ChargeCategory,
        a.EffectiveCost,
        case when a.x_tag_team in (select team from {{ ref('teams') }})
             then a.x_tag_team else 'Unallocated' end                       as legacy_team,
        case when a.x_usage_date = last_day(a.x_usage_date)
             then {{ dbt.dateadd('month', 1, 'a.charge_month') }}
             else a.charge_month end                                         as legacy_month
    from {{ ref('fct_cost_allocated') }} as a
),
platform_net as (
    select team, charge_month as month, sum(EffectiveCost) as amt from rows_ group by 1, 2
),
gross_ours as (
    select team, charge_month as month, sum(EffectiveCost) as amt
    from rows_ where ChargeCategory = 'Usage' group by 1, 2
),
gross_legacy_team as (
    select legacy_team as team, charge_month as month, sum(EffectiveCost) as amt
    from rows_ where ChargeCategory = 'Usage' group by 1, 2
),
expected_legacy as (
    select legacy_team as team, legacy_month as month, sum(EffectiveCost) as amt
    from rows_ where ChargeCategory = 'Usage' group by 1, 2
),
legacy as (
    select team, month, legacy_cost from {{ ref('stg_legacy_cost_by_team') }}
)
select
    g.team,
    g.month,
    coalesce(p.amt, 0)                                     as platform_net_cost,
    coalesce(go.amt, 0) - coalesce(p.amt, 0)               as credits_and_refunds,
    coalesce(gl.amt, 0) - coalesce(go.amt, 0)              as tag_rules,
    coalesce(e.amt, 0) - coalesce(gl.amt, 0)               as timing,
    round(coalesce(e.amt, 0), 2) - coalesce(e.amt, 0)      as rounding,
    round(coalesce(e.amt, 0), 2)                           as expected_legacy_cost,
    coalesce(l.legacy_cost, 0)                             as legacy_cost,
    coalesce(l.legacy_cost, 0) - round(coalesce(e.amt, 0), 2) as unexplained,
    coalesce(l.legacy_cost, 0) - coalesce(p.amt, 0)        as total_difference
from grid as g
left join platform_net      as p  on p.team = g.team  and p.month = g.month
left join gross_ours        as go on go.team = g.team and go.month = g.month
left join gross_legacy_team as gl on gl.team = g.team and gl.month = g.month
left join expected_legacy   as e  on e.team = g.team  and e.month = g.month
left join legacy            as l  on l.team = g.team  and l.month = g.month
