---
title: Legacy tool parity
---

_Platform vs the legacy cost tool, team by team, for every fully loaded month. Each
difference is assigned to a named cause; "unexplained" must be $0.00 before cutover._

```sql parity
select team, month, platform_net_cost, legacy_cost, credits_and_refunds,
       tag_rules, timing, round(rounding, 2) + 0 as rounding,
       round(unexplained, 2) + 0 as unexplained, total_difference
from warehouse.legacy_parity
order by month, team
```

```sql totals
select sum(abs(unexplained)) as unexplained, sum(abs(total_difference)) as gross_difference
from ${parity}
```

<BigValue data={totals} value=gross_difference title="Platform vs legacy, gross" fmt='$#,##0' />
<BigValue data={totals} value=unexplained title="Unexplained" fmt='$#,##0.00' />

```sql causes
select team,
       case when step like 'Tag rules%' then 'Tag rules'
            when step like 'Credits%' then 'Credits & refunds'
            when step like 'Timing%' then 'Timing'
            when step like 'Rounding%' then 'Rounding'
            else step end as step,
       sum(amount) as amount
from warehouse.legacy_parity_bridge
where step_order between 2 and 5
group by 1, 2
```

<BarChart data={causes} x=team y=amount series=step swapXY=true yFmt='$#,##0' title="Legacy − platform by cause, all months" />

<DataTable data={parity} rows=all>
  <Column id=team title=Team />
  <Column id=month title=Month fmt='mmm yy' />
  <Column id=platform_net_cost title=Platform fmt='$#,##0' />
  <Column id=legacy_cost title=Legacy fmt='$#,##0' />
  <Column id=credits_and_refunds title=Credits fmt='$#,##0' />
  <Column id=tag_rules title=Tags fmt='$#,##0' />
  <Column id=timing title=Timing fmt='$#,##0' />
  <Column id=rounding title=Rounding fmt='$#,##0.00' />
  <Column id=unexplained title=Unexplained fmt='$#,##0.00' />
</DataTable>

- **Credits & refunds:** the legacy tool reports pre-credit cost (this cause also
  carries standalone billing corrections, which the legacy tool ignores too).
- **Tag rules:** it only matches the exact `team` key and value; `Team`, `owner`,
  aliases and stray spaces go to its own *Untagged* bucket (our Unallocated row).
- **Timing:** it books the last day of each month into the next month.
