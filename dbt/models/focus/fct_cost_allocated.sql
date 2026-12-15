-- Allocation: tag rules -> team. Untagged cost is NOT spread; it stays visible as
-- 'Unallocated'. Rules, first match wins (values are trimmed + lower-cased and
-- looked up in seeds/team_lookup.csv, which holds canonical names and aliases):
--   1. team tag            (AWS user_team, GCP label team)
--   2. variant team key    (AWS user_Team, GCP label team_name)
--   3. owner tag           (AWS user_owner, GCP label owner)
with f as (
    select
        *,
        lower(trim(x_tag_team))         as k_team,
        lower(trim(x_tag_team_variant)) as k_variant,
        lower(trim(x_tag_owner))        as k_owner
    from {{ ref('focus_cost') }}
),
lookup as (
    select lookup_value, team, rule from {{ ref('team_lookup') }}
)
select
    f.* exclude (k_team, k_variant, k_owner),
    coalesce(l1.team, l2.team, l3.team, 'Unallocated') as team,
    case
        when l1.team is not null and l1.rule = 'canonical' and f.x_tag_team = l1.team then 'team tag'
        when l1.team is not null then 'team tag (normalized value)'
        when l2.team is not null then 'variant team key'
        when l3.team is not null then 'owner tag'
        else 'untagged'
    end                                                as allocation_rule,
    date_trunc('month', f.x_usage_date)                as charge_month
from f
left join lookup as l1 on l1.lookup_value = f.k_team
left join lookup as l2 on l2.lookup_value = f.k_variant
left join lookup as l3 on l3.lookup_value = f.k_owner
