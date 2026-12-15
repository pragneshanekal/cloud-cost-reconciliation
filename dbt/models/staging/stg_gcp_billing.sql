-- One row per GCP billing export row: usage rows (with nested credits) AND the
-- separate credit / adjustment lines. Nested credits are exploded in
-- stg_gcp_billing_credits; deciding which separate lines are duplicates happens
-- in int_gcp_lines_classified.
select
    substr(usage_start_time, 1, 10)
        || '|' || project.id || '|' || sku.id
        || '|' || coalesce(resource.name, '')
        || '|' || invoice.month                               as line_id,
    billing_account_id,
    project.id                                                 as project_id,
    service.id                                                 as service_id,
    service.description                                        as service_name,
    sku.id                                                     as sku_id,
    sku.description                                            as sku_description,
    resource.name                                              as resource_name,
    location.region                                            as region,
    {{ iso_ts('usage_start_time') }}                           as charge_period_start,
    {{ iso_ts('usage_end_time') }}                             as charge_period_end,
    cast(substr(usage_start_time, 1, 10) as date)              as usage_date,
    cast(substr(invoice.month, 1, 4) || '-' || substr(invoice.month, 5, 2) || '-01' as date)
                                                               as invoice_month,
    cost_type,
    adjustment_info.id                                         as adjustment_id,
    adjustment_info.type                                       as adjustment_type,
    adjustment_info.description                                as adjustment_description,
    {{ money('cost') }}                                        as cost,
    currency,
    usage.amount                                               as usage_amount,
    usage.unit                                                 as usage_unit,
    {{ label_value('labels', 'team') }}                        as tag_team,
    {{ label_value('labels', 'team_name') }}                   as tag_team_variant,
    {{ label_value('labels', 'owner') }}                       as tag_owner,
    {{ label_value('labels', 'service') }}                     as tag_service,
    {{ label_value('labels', 'env') }}                         as tag_env,
    {{ labels_to_json('labels') }}                             as tags_json,
    _partition_date
from {{ source('raw', 'gcp_billing') }}
