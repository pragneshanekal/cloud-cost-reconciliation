-- Business rule: the spend reported against budgets must be the same net cost the
-- invoices reconcile, i.e. the team-month totals add up to the FOCUS total for usage
-- dates Oct-Dec. Fails when: the budget mart filters a team (e.g. Unallocated, which has
-- no budget) out with an inner join, or uses a different cost definition.
with b as (select sum(actual_net_cost) as total from {{ ref('rpt_budget_variance') }}),
f as (select sum(EffectiveCost) as total from {{ ref('focus_cost') }})
select b.total as budget_mart_total, f.total as focus_total
from b cross join f
where b.total <> f.total
