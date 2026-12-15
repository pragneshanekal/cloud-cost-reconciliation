---
title: Cloud cost reconciliation
---

```sql months
select provider_name, invoice_month, invoice_amount, platform_billed_cost, difference,
       naive_total, naive_difference, abs(naive_double_count) as credits_counted_twice, status
from warehouse.invoice_reconciliation
where invoice_amount is not null
order by invoice_month, provider_name
```

```sql headline
select
  sum(invoice_amount)                         as invoiced,
  sum(abs(difference))                        as abs_difference,
  sum(credits_counted_twice)                  as naive_error,
  sum(case when status = 'tied' then 1 else 0 end) || ' of ' || count(*) as tied
from ${months}
```

AWS and GCP billing exports, unified into one FOCUS cost model and reconciled to the
provider invoices, Oct–Dec 2026.

<BigValue data={headline} value=abs_difference title="Platform vs invoices" fmt='$#,##0.00' />
<BigValue data={headline} value=naive_error title="Naive sum double counts" fmt='$#,##0' />
<BigValue data={headline} value=invoiced title="Invoiced" fmt='$#,##0.0,,"M"' />
<BigValue data={headline} value=tied title="Invoice-months tied" />

**Why the naive sum is wrong:** GCP puts credits inside each usage row *and* the feed
repeats them as separate credit lines. Adding everything up counts every GCP credit
twice. The platform drops the repeated lines (matched by credit id) and groups GCP by
invoice month, because late-arriving month-end usage is invoiced the next month.

<DataTable data={months} rows=all>
  <Column id=provider_name title=Provider />
  <Column id=invoice_month title=Month fmt='mmm yyyy' />
  <Column id=invoice_amount title=Invoice fmt='$#,##0.00' />
  <Column id=platform_billed_cost title=Platform fmt='$#,##0.00' />
  <Column id=difference title=Difference fmt='$#,##0.00' contentType=colorscale />
  <Column id=credits_counted_twice title="Credits counted twice (naive)" fmt='$#,##0.00' />
  <Column id=status title=Status />
</DataTable>

[Spend & budget](/spend) · [Reconciliation bridge](/bridge) · [Legacy parity](/parity) · [Unit economics](/unit-economics) · [What review caught](/review)
