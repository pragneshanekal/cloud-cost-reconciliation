---
title: Spend, budget, forecast, variance
---

_Net cost = usage + credits + refunds/adjustments (FOCUS EffectiveCost), by usage date.
Unallocated is untagged cost; it is never spread across teams._

```sql daily
select cost_date, provider_name, sum(net_cost) as net_cost
from warehouse.spend_daily group by 1, 2 order by 1
```

<AreaChart data={daily} x=cost_date y=net_cost series=provider_name yFmt='$#,##0' title="Daily net cost" />

```sql variance
select team, month, budget, actual_net_cost, variance, variance_pct, forecast_on_15th
from warehouse.budget_variance
where team <> 'Unallocated'
order by month, team
```

```sql latest
select * from ${variance}
where month = (select max(month) from ${variance})
order by actual_net_cost desc
```

<BarChart data={latest} x=team y={['budget','actual_net_cost']} type=grouped yFmt='$#,##0' title="Budget vs actual, December 2026" swapXY=true />

<DataTable data={variance} rows=all>
  <Column id=team />
  <Column id=month fmt='mmm yyyy' />
  <Column id=budget fmt='$#,##0' />
  <Column id=actual_net_cost title=Actual fmt='$#,##0' />
  <Column id=variance fmt='$#,##0' contentType=delta downIsGood=true />
  <Column id=variance_pct title="Variance %" fmt='0.0%' contentType=delta downIsGood=true />
  <Column id=forecast_on_15th title="Run-rate forecast on the 15th" fmt='$#,##0' />
</DataTable>

```sql unallocated
select month, actual_net_cost from warehouse.budget_variance
where team = 'Unallocated' order by month
```

Unallocated (untagged) cost has no budget owner:

<DataTable data={unallocated}>
  <Column id=month fmt='mmm yyyy' />
  <Column id=actual_net_cost title="Unallocated net cost" fmt='$#,##0' />
</DataTable>

```sql run_rate
select cost_date, team, run_rate_forecast
from warehouse.run_rate_daily
where month = (select max(month) from warehouse.run_rate_daily) and team <> 'Unallocated'
order by cost_date
```

<LineChart data={run_rate} x=cost_date y=run_rate_forecast series=team yFmt='$#,##0' title="December run-rate forecast of month-end cost (MTD ÷ days elapsed × days in month)" />
