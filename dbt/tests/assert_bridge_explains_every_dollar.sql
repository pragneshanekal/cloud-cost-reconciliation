-- The reconciliation bridge must explain every dollar: naive sum + named steps =
-- FOCUS platform total (computed separately), and platform = invoice.
-- Fails when: a bridge step is derived wrongly (e.g. the repeated credit lines keyed on
-- usage month: month-end late usage puts some of them in the next invoice month), or
-- FOCUS drops or duplicates rows the bridge does not, or platform <> invoice.
{{ config(tags=['month_close']) }}
select *
from {{ ref('rpt_reconciliation_bridge') }}
where step_kind = 'residual' and amount <> 0
