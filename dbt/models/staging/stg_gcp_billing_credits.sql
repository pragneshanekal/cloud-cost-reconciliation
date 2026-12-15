-- Nested credits exploded: one row per element of a usage row's `credits` array.
select
    substr(g.usage_start_time, 1, 10)
        || '|' || g.project.id || '|' || g.sku.id
        || '|' || coalesce(g.resource.name, '')
        || '|' || g.invoice.month                             as parent_line_id,
    {{ elem_field('c', 'id', 'varchar') }}                     as credit_id,
    {{ elem_field('c', 'name', 'varchar') }}                   as credit_name,
    {{ elem_field('c', 'type', 'varchar') }}                   as credit_type,
    {{ money(elem_field('c', 'amount', 'double')) }}           as amount
from {{ source('raw', 'gcp_billing') }} as g
{{ unnest_from('g', 'credits', 'c') }}
