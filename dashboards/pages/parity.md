---
title: Legacy tool parity
---

_Platform vs the legacy cost tool, team by team. Each difference is assigned to a
named cause; "unexplained" must be $0.00 before cutover._

```sql parity
select team, strftime(month, '%Y-%m') as month, platform_net_cost, credits_and_refunds,
       tag_rules, timing, rounding, unexplained, legacy_cost, total_difference
from warehouse.legacy_parity
order by month, team
```

```sql totals
select sum(abs(unexplained)) as unexplained, sum(abs(total_difference)) as gross_difference
from ${parity}
```

<BigValue data={totals} value=gross_difference title="Platform vs legacy, gross" fmt='$#,##0' />
<BigValue data={totals} value=unexplained title="Unexplained" fmt='$#,##0.00' />

```sql months
select distinct month from ${parity} order by 1
```

<Dropdown name=month data={months} value=month defaultValue="2026-11" title=Month />

```sql causes
select team, step, amount
from warehouse.legacy_parity_bridge
where strftime(month, '%Y-%m') = '${inputs.month.value}' and step_order between 2 and 5
```

<BarChart data={causes} x=team y=amount series=step swapXY=true yFmt='$#,##0' title="Legacy − platform, by cause" />

<DataTable data={parity} rows=all search=true>
  <Column id=team />
  <Column id=month />
  <Column id=platform_net_cost title=Platform fmt='$#,##0.00' />
  <Column id=credits_and_refunds title="Credits & refunds" fmt='$#,##0.00' />
  <Column id=tag_rules title="Tag rules" fmt='$#,##0.00' />
  <Column id=timing title=Timing fmt='$#,##0.00' />
  <Column id=rounding title=Rounding fmt='$#,##0.00' />
  <Column id=unexplained title=Unexplained fmt='$#,##0.00' />
  <Column id=legacy_cost title=Legacy fmt='$#,##0.00' />
</DataTable>

- **Credits & refunds:** the legacy tool reports pre-credit cost.
- **Tag rules:** it only matches the exact `team` key and value; `Team`, `owner`,
  aliases and stray spaces go to its own *Untagged* bucket (our Unallocated row).
- **Timing:** it books the last day of each month into the next month.
