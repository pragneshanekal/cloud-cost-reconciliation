---
title: Reconciliation bridge
---

_From the naive sum to the invoice. Every line is computed from the exports; the
platform total comes from the FOCUS model separately, so "unexplained" would show
any gap._

```sql options
select distinct provider_name, strftime(invoice_month, '%Y-%m') as m
from warehouse.reconciliation_bridge order by 1, 2
```

<Dropdown name=provider data={options} value=provider_name defaultValue="Google Cloud" title=Provider />
<Dropdown name=month data={options} value=m defaultValue="2026-11" title="Invoice month" />

```sql steps
select step_order, step, step_kind, amount_usd
from warehouse.reconciliation_bridge
where provider_name = '${inputs.provider.value}'
  and strftime(invoice_month, '%Y-%m') = '${inputs.month.value}'
order by step_order
```

<DataTable data={steps} rows=all>
  <Column id=step />
  <Column id=amount_usd title=Amount fmt='$#,##0.00' />
</DataTable>

```sql all_steps
select provider_name, strftime(invoice_month, '%Y-%m') as month, step, amount_usd
from warehouse.reconciliation_bridge
where step_kind = 'adjust'
order by provider_name, month
```

<BarChart data={all_steps} x=month y=amount_usd series=step yFmt='$#,##0' title="Double count removed, by month (Google Cloud; AWS has none)" />
