---
title: Unit economics
---

_Cost per 1K bets = net cost of the day ÷ bets placed × 1,000. NFL Sundays triple the
bet volume; the fixed part of the platform is spread over more bets._

```sql ue
select bet_date, weekday, bets_placed, net_cost, cost_per_1k_bets,
       case when is_sunday then 'Sunday' else 'Other days' end as day_type
from warehouse.unit_economics_daily order by bet_date
```

```sql by_type
-- same metric definition as the mart: sum of net cost / sum of bets x 1,000
select day_type, sum(net_cost) / sum(bets_placed) * 1000 as avg_cost_per_1k,
       avg(bets_placed) as avg_bets
from ${ue} group by 1
```

<BigValue data={by_type} value=avg_cost_per_1k comparisonTitle="" title="Cost / 1K bets" fmt='$#,##0.00' />

<DataTable data={by_type}>
  <Column id=day_type title="" />
  <Column id=avg_bets title="Avg bets / day" fmt='#,##0' />
  <Column id=avg_cost_per_1k title="Cost / 1K bets" fmt='$#,##0.00' />
</DataTable>

<LineChart data={ue} x=bet_date y=cost_per_1k_bets yFmt='$#,##0.00' title="Cost per 1K bets" />

<BarChart data={ue} x=bet_date y=bets_placed series=day_type yFmt='#,##0' title="Bets placed per day" />
