-- Legacy tool's own untagged bucket ("Untagged") is mapped onto our Unallocated row
-- so the two can be compared team by team.
select
    cast(month || '-01' as date)                                  as month,
    case when team = 'Untagged' then 'Unallocated' else team end  as team,
    team                                                          as legacy_team_label,
    cast(cost_usd as decimal(38, 2))                              as legacy_cost
from {{ source('raw', 'legacy_cost_by_team') }}
