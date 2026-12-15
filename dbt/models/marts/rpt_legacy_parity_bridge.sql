-- Long form of rpt_legacy_parity for charts: platform -> named causes -> legacy.
with p as (select * from {{ ref('rpt_legacy_parity') }})
select team, month, 1 as step_order, 'Platform net cost' as step, platform_net_cost as amount from p
union all select team, month, 2, 'Credits & refunds (legacy is pre-credit)', credits_and_refunds from p
union all select team, month, 3, 'Tag rules (legacy strict match → Untagged)', tag_rules from p
union all select team, month, 4, 'Timing (legacy books month-end day to next month)', timing from p
union all select team, month, 5, 'Rounding (legacy reports cents)', rounding from p
union all select team, month, 6, 'Unexplained', unexplained from p
union all select team, month, 7, 'Legacy tool', legacy_cost from p
