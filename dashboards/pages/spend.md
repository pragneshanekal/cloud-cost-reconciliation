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
order by month, team
```

```sql months
select distinct strftime(month, '%Y-%m') as m from warehouse.budget_variance order by 1
```

<Dropdown name=month data={months} value=m defaultValue="2026-12" title=Month />

```sql variance_month
select * from ${variance} where strftime(month, '%Y-%m') = '${inputs.month.value}'
order by actual_net_cost desc
```

<BarChart data={variance_month} x=team y={['budget','actual_net_cost']} type=grouped yFmt='$#,##0' title="Budget vs actual" swapXY=true />

<DataTable data={variance_month} rows=all>
  <Column id=team />
  <Column id=budget fmt='$#,##0' />
  <Column id=actual_net_cost title=Actual fmt='$#,##0' />
  <Column id=variance fmt='$#,##0' contentType=delta downIsGood=true />
  <Column id=variance_pct title="Variance %" fmt='0.0%' contentType=delta downIsGood=true />
  <Column id=forecast_on_15th title="Run-rate forecast on the 15th" fmt='$#,##0' />
</DataTable>

```sql run_rate
select cost_date, team, run_rate_forecast, budget
from warehouse.run_rate_daily
where strftime(month, '%Y-%m') = '${inputs.month.value}' and team <> 'Unallocated'
order by cost_date
```

<LineChart data={run_rate} x=cost_date y=run_rate_forecast series=team yFmt='$#,##0' title="Run-rate forecast of month-end cost (MTD ÷ days elapsed × days in month)" />
