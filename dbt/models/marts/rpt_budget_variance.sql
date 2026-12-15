-- Budget vs actual net cost per team per month, plus the run-rate forecast as it
-- stood on the 15th, to show how early an overrun was visible.
with actual as (
    select team, month, sum(net_cost) as actual_net_cost
    from {{ ref('rpt_spend_daily') }} group by 1, 2
),
mid as (
    select team, month, run_rate_forecast as forecast_on_15th
    from {{ ref('rpt_run_rate_daily') }} where days_elapsed = 15
)
select
    a.team,
    a.month,
    b.budget,
    a.actual_net_cost,
    a.actual_net_cost - b.budget                        as variance,
    (a.actual_net_cost - b.budget) / b.budget           as variance_pct,
    m.forecast_on_15th,
    m.forecast_on_15th - b.budget                       as forecast_variance_on_15th
from actual as a
left join {{ ref('stg_budgets') }} as b on b.team = a.team and b.month = a.month
left join mid as m on m.team = a.team and m.month = a.month
