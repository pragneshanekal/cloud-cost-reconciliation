-- Business rule: the actuals reported against budgets are the net cost the platform
-- reconciles, per team and per usage month. Compared with fct_cost_allocated grouped
-- independently (team x month of usage date), not with the marts it feeds.
-- Fails when: the budget mart drops a team (e.g. Unallocated, which has no budget,
-- lost in an inner join), buckets cost by another month (e.g. invoice month instead of
-- usage month), or uses another cost definition (e.g. usage only, without credits).
with expected as (
    select team, date_trunc('month', x_usage_date) as month, sum(EffectiveCost) as amt
    from {{ ref('fct_cost_allocated') }}
    group by 1, 2
),
actual as (
    select team, month, actual_net_cost as amt from {{ ref('rpt_budget_variance') }}
)
select coalesce(e.team, a.team) as team, coalesce(e.month, a.month) as month,
       e.amt as expected, a.amt as reported
from expected as e
full outer join actual as a on a.team = e.team and a.month = e.month
where e.amt is null or a.amt is null or e.amt <> a.amt
