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

```sql overall
-- the metric for the whole period: sum of net cost / sum of bets x 1,000 (one row)
select sum(net_cost) / sum(bets_placed) * 1000 as cost_per_1k_bets,
       sum(bets_placed) as bets
from ${ue}
```

```sql by_type
select day_type, sum(net_cost) / sum(bets_placed) * 1000 as cost_per_1k_bets,
       avg(bets_placed) as avg_bets
from ${ue} group by 1 order by 1 desc
```

<BigValue data={overall} value=cost_per_1k_bets title="Cost / 1K bets, Oct–Dec" fmt='$#,##0.00' />
<BigValue data={overall} value=bets title="Bets placed" fmt='#,##0.0,,"M"' />

<DataTable data={by_type}>
  <Column id=day_type title="" />
  <Column id=avg_bets title="Avg bets / day" fmt='#,##0' />
  <Column id=cost_per_1k_bets title="Cost / 1K bets" fmt='$#,##0.00' />
</DataTable>

<LineChart data={ue} x=bet_date y=cost_per_1k_bets yFmt='$#,##0.00' title="Cost per 1K bets" />

<BarChart data={ue} x=bet_date y=bets_placed series=day_type yFmt='#,##0' title="Bets placed per day" />
