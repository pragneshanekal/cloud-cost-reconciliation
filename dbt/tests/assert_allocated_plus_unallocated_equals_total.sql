-- Allocated + Unallocated = total, and allocation keeps the FOCUS grain.
-- Fails when: the team lookup join fans out (an alias listed twice in
-- seeds/team_lookup.csv duplicates rows), untagged rows are dropped by an inner
-- join or a filter, or untagged cost is spread instead of kept as Unallocated
-- (spreading changes row counts via extra rows or leaves no Unallocated cost).
with f as (
    select count(*) as n, sum(BilledCost) as total from {{ ref('focus_cost') }}
),
a as (
    select count(*) as n,
           sum(case when team <> 'Unallocated' then BilledCost else 0 end) as allocated,
           sum(case when team =  'Unallocated' then BilledCost else 0 end) as unallocated
    from {{ ref('fct_cost_allocated') }}
)
select f.n as focus_rows, a.n as allocated_rows, f.total, a.allocated, a.unallocated
from f cross join a
where f.n <> a.n
   or f.total <> a.allocated + a.unallocated
   or a.unallocated = 0
