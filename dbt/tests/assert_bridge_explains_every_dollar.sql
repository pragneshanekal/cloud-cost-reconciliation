-- The reconciliation bridge must explain every dollar: naive sum + named steps =
-- FOCUS platform total (computed separately), and platform = invoice.
-- Fails when: a bridge step is derived wrongly (e.g. credit lines keyed on another
-- month), FOCUS drops or duplicates rows the bridge does not, or a new kind of line
-- appears in the export that no step accounts for.
{{ config(tags=['month_close']) }}
select *
from {{ ref('rpt_reconciliation_bridge') }}
where step_kind = 'residual' and amount <> 0
