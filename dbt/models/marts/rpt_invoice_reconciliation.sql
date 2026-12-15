-- Invoice vs platform per provider per invoice month. The platform number is the
-- FOCUS BilledCost total for the billing period; it must equal the invoice to the
-- cent. The naive number (every line + every nested credit, by invoice month) is
-- shown alongside; its gap to the invoice is the double count.
with platform as (
    select ProviderName as provider_name, BillingPeriodStart as invoice_month,
           sum(BilledCost) as platform_cost
    from {{ ref('focus_cost') }}
    group by 1, 2
),
inv as (
    select * from {{ ref('stg_invoices') }}
),
naive as (
    select provider_name, invoice_month, naive_total from {{ ref('int_naive_cost_by_month') }}
),
joined as (
    select
        coalesce(inv.provider_name, platform.provider_name) as provider_name,
        coalesce(inv.invoice_month, platform.invoice_month) as invoice_month,
        inv.invoice_id,
        inv.invoice_amount,
        round(platform.platform_cost, 2)                    as platform_billed_cost,
        platform.platform_cost                              as platform_cost_exact
    from inv
    full outer join platform
      on platform.provider_name = inv.provider_name
     and platform.invoice_month = inv.invoice_month
)
select
    j.provider_name,
    j.invoice_month,
    j.invoice_id,
    j.invoice_amount,
    j.platform_billed_cost,
    j.platform_billed_cost - j.invoice_amount              as difference,
    round(n.naive_total, 2)                                as naive_total,
    round(n.naive_total, 2) - j.invoice_amount             as naive_difference,
    -- the double count itself: naive minus platform before any rounding
    round(n.naive_total - j.platform_cost_exact, 2)        as naive_double_count,
    case
        when j.invoice_amount is null then 'not yet invoiced'
        when j.platform_billed_cost is null then 'no platform data'
        when j.platform_billed_cost = j.invoice_amount then 'tied'
        else 'mismatch'
    end                                                    as status
from joined as j
left join naive as n
  on n.provider_name = j.provider_name and n.invoice_month = j.invoice_month
