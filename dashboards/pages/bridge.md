---
title: Reconciliation bridge
---

_From the naive sum to the invoice, per invoice month. Every line is computed from
the exports; the platform total comes from the FOCUS model separately, so
"unexplained" would show any gap. Rounding is shown, not hidden._

```sql gcp
select step_order, step,
  sum(case when strftime(invoice_month, '%Y-%m') = '2026-10' then amount_usd end) as oct,
  sum(case when strftime(invoice_month, '%Y-%m') = '2026-11' then amount_usd end) as nov,
  sum(case when strftime(invoice_month, '%Y-%m') = '2026-12' then amount_usd end) as dec
from warehouse.reconciliation_bridge
where provider_name = 'Google Cloud'
group by 1, 2 order by 1
```

### Google Cloud

<DataTable data={gcp} rows=all>
  <Column id=step />
  <Column id=oct title="Oct 2026" fmt='$#,##0.00' />
  <Column id=nov title="Nov 2026" fmt='$#,##0.00' />
  <Column id=dec title="Dec 2026" fmt='$#,##0.00' />
</DataTable>

```sql aws
select step_order, step,
  sum(case when strftime(invoice_month, '%Y-%m') = '2026-10' then amount_usd end) as oct,
  sum(case when strftime(invoice_month, '%Y-%m') = '2026-11' then amount_usd end) as nov,
  sum(case when strftime(invoice_month, '%Y-%m') = '2026-12' then amount_usd end) as dec
from warehouse.reconciliation_bridge
where provider_name = 'AWS'
group by 1, 2 order by 1
```

### AWS

AWS has no nested credits, so its naive sum already equals the invoice.

<DataTable data={aws} rows=all>
  <Column id=step />
  <Column id=oct title="Oct 2026" fmt='$#,##0.00' />
  <Column id=nov title="Nov 2026" fmt='$#,##0.00' />
  <Column id=dec title="Dec 2026" fmt='$#,##0.00' />
</DataTable>
