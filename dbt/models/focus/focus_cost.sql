-- FOCUS (FinOps Open Cost & Usage Specification) unified cost rows, AWS + GCP.
-- Grain: one charge. GCP nested credits become their own Credit rows (as in
-- Google's own FOCUS export); GCP credit_mirror lines are excluded because they
-- repeat those credits. EffectiveCost = BilledCost here: commitment amortization
-- is out of scope. Non-FOCUS columns are prefixed x_.
with aws as (
    select
        'aws|' || line_id                                as x_line_id,
        'AWS'                                            as ProviderName,
        'AWS'                                            as PublisherName,
        'AWS'                                            as InvoiceIssuerName,
        billing_account_id                               as BillingAccountId,
        sub_account_id                                   as SubAccountId,
        invoice_id                                       as InvoiceId,
        billing_period_start                             as BillingPeriodStart,
        billing_period_end                               as BillingPeriodEnd,
        charge_period_start                              as ChargePeriodStart,
        charge_period_end                                as ChargePeriodEnd,
        case line_item_type
            when 'Usage'  then 'Usage'
            when 'Credit' then 'Credit'
            when 'Refund' then 'Adjustment'
        end                                              as ChargeCategory,
        line_item_description                            as ChargeDescription,
        product_code                                     as ServiceName,
        usage_type                                       as SkuId,
        resource_id                                      as ResourceId,
        'us-east-1'                                      as RegionId,
        usage_amount                                     as ConsumedQuantity,
        pricing_unit                                     as ConsumedUnit,
        unblended_cost                                   as BilledCost,
        net_unblended_cost                               as EffectiveCost,
        currency                                         as BillingCurrency,
        tags_json                                        as Tags,
        tag_team                                         as x_tag_team,
        tag_team_variant                                 as x_tag_team_variant,
        tag_owner                                        as x_tag_owner,
        tag_service                                      as x_tag_service,
        tag_env                                          as x_tag_env,
        line_item_type                                   as x_source_line_type,
        cast(null as varchar)                            as x_credit_id,
        usage_date                                       as x_usage_date
    from {{ ref('stg_aws_cur') }}
),
gcp_rows as (
    select * from {{ ref('int_gcp_lines_classified') }}
    where line_class in ('usage', 'adjustment', 'unmapped')
),
gcp_base as (
    select
        'gcp|' || line_id                                as x_line_id,
        'Google Cloud'                                   as ProviderName,
        'Google Cloud'                                   as PublisherName,
        'Google Cloud'                                   as InvoiceIssuerName,
        billing_account_id                               as BillingAccountId,
        project_id                                       as SubAccountId,
        cast(null as varchar)                            as InvoiceId,
        invoice_month                                    as BillingPeriodStart,
        {{ dbt.dateadd('month', 1, 'invoice_month') }}   as BillingPeriodEnd,
        charge_period_start                              as ChargePeriodStart,
        charge_period_end                                as ChargePeriodEnd,
        case line_class when 'usage' then 'Usage' when 'adjustment' then 'Adjustment' end
                                                         as ChargeCategory,
        coalesce(adjustment_description, sku_description) as ChargeDescription,
        service_name                                     as ServiceName,
        sku_id                                           as SkuId,
        resource_name                                    as ResourceId,
        region                                           as RegionId,
        usage_amount                                     as ConsumedQuantity,
        usage_unit                                       as ConsumedUnit,
        cost                                             as BilledCost,
        cost                                             as EffectiveCost,
        currency                                         as BillingCurrency,
        tags_json                                        as Tags,
        tag_team                                         as x_tag_team,
        tag_team_variant                                 as x_tag_team_variant,
        tag_owner                                        as x_tag_owner,
        tag_service                                      as x_tag_service,
        tag_env                                          as x_tag_env,
        cost_type                                        as x_source_line_type,
        adjustment_id                                    as x_credit_id,
        usage_date                                       as x_usage_date
    from gcp_rows
),
gcp_nested_credits as (
    select
        p.x_line_id || '|credit|' || c.credit_id         as x_line_id,
        p.ProviderName, p.PublisherName, p.InvoiceIssuerName,
        p.BillingAccountId, p.SubAccountId, p.InvoiceId,
        p.BillingPeriodStart, p.BillingPeriodEnd,
        p.ChargePeriodStart, p.ChargePeriodEnd,
        'Credit'                                         as ChargeCategory,
        c.credit_name                                    as ChargeDescription,
        p.ServiceName, p.SkuId, p.ResourceId, p.RegionId,
        cast(null as double)                             as ConsumedQuantity,
        cast(null as varchar)                            as ConsumedUnit,
        c.amount                                         as BilledCost,
        c.amount                                         as EffectiveCost,
        p.BillingCurrency, p.Tags,
        p.x_tag_team, p.x_tag_team_variant, p.x_tag_owner, p.x_tag_service, p.x_tag_env,
        'nested_credit:' || c.credit_type                as x_source_line_type,
        c.credit_id                                      as x_credit_id,
        p.x_usage_date
    from {{ ref('stg_gcp_billing_credits') }} as c
    join gcp_base as p on p.x_line_id = 'gcp|' || c.parent_line_id
)
select * from aws
union all
select * from gcp_base
union all
select * from gcp_nested_credits
