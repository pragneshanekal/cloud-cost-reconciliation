-- Month-to-date net cost and run-rate forecast (MTD / days elapsed * days in
-- month) per team per day, with the month's budget.
with daily as (
    select cost_date, month, team, sum(net_cost) as net_cost
    from {{ ref('rpt_spend_daily') }}
    group by 1, 2, 3
),
mtd as (
    select
        *,
        sum(net_cost) over (partition by team, month order by cost_date
                            rows between unbounded preceding and current row) as mtd_net_cost,
        extract(day from cost_date)                                           as days_elapsed,
        extract(day from last_day(cost_date))                                 as days_in_month
    from daily
)
select
    m.cost_date, m.month, m.team, m.net_cost, m.mtd_net_cost, m.days_elapsed, m.days_in_month,
    m.mtd_net_cost / m.days_elapsed * m.days_in_month   as run_rate_forecast,
    b.budget
from mtd as m
left join {{ ref('stg_budgets') }} as b on b.team = m.team and b.month = m.month
