-- Net cost by day, provider, team and charge category ("net cost" = sum of
-- EffectiveCost over all charge categories: usage, credits, adjustments).
select
    x_usage_date      as cost_date,
    charge_month      as month,
    ProviderName      as provider_name,
    team,
    ChargeCategory    as charge_category,
    sum(EffectiveCost) as net_cost
from {{ ref('fct_cost_allocated') }}
group by 1, 2, 3, 4, 5
