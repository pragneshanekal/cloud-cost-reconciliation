{#
  The few constructs that differ between DuckDB (local stand-in) and Snowflake.
  Everything else in the models is plain ANSI SQL that runs on both.
  Only the DuckDB branch is exercised in this repo; the Snowflake branch is the
  documented equivalent.
#}

{# value of one key in a map/object column (AWS CUR 2.0 resource_tags) #}
{% macro map_get(col, key) -%}{{ return(adapter.dispatch('map_get')(col, key)) }}{%- endmacro %}
{% macro default__map_get(col, key) -%}{{ col }}['{{ key }}']{%- endmacro %}
{% macro snowflake__map_get(col, key) -%}{{ col }}['{{ key }}']::varchar{%- endmacro %}

{# value of one key in an ARRAY<STRUCT<key,value>> column (GCP labels) #}
{% macro label_value(col, key) -%}{{ return(adapter.dispatch('label_value')(col, key)) }}{%- endmacro %}
{% macro default__label_value(col, key) -%}
list_extract(list_filter({{ col }}, lambda x: x.key = '{{ key }}'), 1).value
{%- endmacro %}
{% macro snowflake__label_value(col, key) -%}
filter({{ col }}, x -> x:key::varchar = '{{ key }}')[0]:value::varchar
{%- endmacro %}

{# serialise a tag map / label array to a JSON object string (FOCUS Tags) #}
{% macro map_to_json(col) -%}{{ return(adapter.dispatch('map_to_json')(col)) }}{%- endmacro %}
{% macro default__map_to_json(col) -%}cast(to_json({{ col }}) as varchar){%- endmacro %}
{% macro snowflake__map_to_json(col) -%}to_json({{ col }}){%- endmacro %}

{% macro labels_to_json(col) -%}{{ return(adapter.dispatch('labels_to_json')(col)) }}{%- endmacro %}
{% macro default__labels_to_json(col) -%}
case when len({{ col }}) = 0 then '{}' else cast(to_json(map_from_entries({{ col }})) as varchar) end
{%- endmacro %}
{% macro snowflake__labels_to_json(col) -%}
to_json(reduce({{ col }}, {}, (acc, x) -> object_insert(acc, x:key::varchar, x:value)))
{%- endmacro %}

{# FROM-clause fragment that explodes an array column into one row per element #}
{% macro unnest_from(table_alias, col, elem) -%}{{ return(adapter.dispatch('unnest_from')(table_alias, col, elem)) }}{%- endmacro %}
{% macro default__unnest_from(table_alias, col, elem) -%}
cross join unnest({{ table_alias }}.{{ col }}) as u({{ elem }})
{%- endmacro %}
{% macro snowflake__unnest_from(table_alias, col, elem) -%}
cross join lateral flatten(input => {{ table_alias }}.{{ col }}) as {{ elem }}
{%- endmacro %}

{# field of an exploded struct element #}
{% macro elem_field(elem, field, type) -%}{{ return(adapter.dispatch('elem_field')(elem, field, type)) }}{%- endmacro %}
{% macro default__elem_field(elem, field, type) -%}cast({{ elem }}.{{ field }} as {{ type }}){%- endmacro %}
{% macro snowflake__elem_field(elem, field, type) -%}cast({{ elem }}.value:{{ field }} as {{ type }}){%- endmacro %}

{# ISO-8601 'YYYY-MM-DDTHH:MM:SSZ' string -> timestamp #}
{% macro iso_ts(col) -%}cast(replace(replace({{ col }}, 'T', ' '), 'Z', '') as timestamp){%- endmacro %}

{# money: every cost column is carried as exact decimal #}
{% macro money(col) -%}cast({{ col }} as decimal(38, 6)){%- endmacro %}
