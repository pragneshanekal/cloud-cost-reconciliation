-- Bridge from the naive sum to the invoice, per provider per invoice month. Every
-- step is computed from staging data; the platform subtotal comes from FOCUS
-- independently, so a non-zero "unexplained" line means the bridge is wrong or
-- FOCUS dropped/duplicated rows.
with months as (
    select provider_name, invoice_month, invoice_amount from {{ ref('stg_invoices') }}
),
naive as (
    select provider_name, invoice_month, naive_total from {{ ref('int_naive_cost_by_month') }}
),
mirrors as (
    select invoice_month, sum(cost) as mirror_total
    from {{ ref('int_gcp_lines_classified') }}
    where line_class = 'credit_mirror'
    group by 1
),
platform as (
    select ProviderName as provider_name, BillingPeriodStart as invoice_month, sum(BilledCost) as amt
    from {{ ref('focus_cost') }}
    group by 1, 2
),
c as (
    select
        m.provider_name,
        m.invoice_month,
        coalesce(n.naive_total, 0)                                         as naive_total,
        case when m.provider_name = 'Google Cloud' then -coalesce(mi.mirror_total, 0) else 0 end
                                                                           as remove_mirrors,
        coalesce(p.amt, 0)                                                 as platform_cost,
        m.invoice_amount
    from months as m
    left join naive    as n  on n.provider_name = m.provider_name and n.invoice_month = m.invoice_month
    left join mirrors  as mi on mi.invoice_month = m.invoice_month
    left join platform as p  on p.provider_name = m.provider_name and p.invoice_month = m.invoice_month
),
steps as (
    select provider_name, invoice_month, 1 as step_order, 'start' as step_kind,
           'Naive sum: every line + every nested credit' as step, naive_total as amount from c
    union all
    select provider_name, invoice_month, 2, 'adjust',
           'Remove credit lines that repeat nested credits (double count)', remove_mirrors from c
    union all
    select provider_name, invoice_month, 3, 'subtotal',
           'Platform billed cost (FOCUS)', platform_cost from c
    union all
    select provider_name, invoice_month, 4, 'residual',
           'Unexplained: FOCUS vs bridge steps',
           platform_cost - (naive_total + remove_mirrors) from c
    union all
    select provider_name, invoice_month, 5, 'end',
           'Provider invoice', invoice_amount from c
    union all
    select provider_name, invoice_month, 6, 'residual',
           'Difference: platform vs invoice', round(platform_cost, 2) - invoice_amount from c
)
select *, round(amount, 2) as amount_usd from steps
