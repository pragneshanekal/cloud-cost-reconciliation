-- Cost per 1K bets by day. Uses the one "net cost" definition (rpt_spend_daily).
with cost as (
    select cost_date, sum(net_cost) as net_cost from {{ ref('rpt_spend_daily') }} group by 1
)
select
    b.bet_date,
    b.bets_placed,
    c.net_cost,
    c.net_cost / b.bets_placed * 1000                       as cost_per_1k_bets,
    extract(dow from b.bet_date) = 0                         as is_sunday,
    case extract(dow from b.bet_date)
        when 0 then 'Sun' when 1 then 'Mon' when 2 then 'Tue' when 3 then 'Wed'
        when 4 then 'Thu' when 5 then 'Fri' else 'Sat' end   as weekday
from {{ ref('stg_bets_daily') }} as b
join cost as c on c.cost_date = b.bet_date
