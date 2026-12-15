-- The platform drops GCP separate credit lines because they repeat nested credits.
-- That is only safe if each one really is a copy: for every day, invoice month, project,
-- service and credit id, separate-line total = nested total. This checks two independently
-- produced parts of the raw export against each other.
-- Fails when: the feed emits a separate credit line with no nested counterpart, or a
-- different amount (dropping it would then lose real money), or the nested credits of
-- some rows go missing.
with mirrors as (
    select usage_date, invoice_month, project_id, service_name, adjustment_id as credit_id,
           sum(cost) as amt
    from {{ ref('int_gcp_lines_classified') }}
    where line_class = 'credit_mirror'
    group by 1, 2, 3, 4, 5
),
nested as (
    select g.usage_date, g.invoice_month, g.project_id, g.service_name, c.credit_id,
           sum(c.amount) as amt
    from {{ ref('stg_gcp_billing_credits') }} as c
    join {{ ref('stg_gcp_billing') }} as g on g.line_id = c.parent_line_id
    group by 1, 2, 3, 4, 5
)
select m.*, n.amt as nested_amt
from mirrors as m
full outer join nested as n
  on n.usage_date = m.usage_date and n.invoice_month = m.invoice_month
 and n.project_id = m.project_id
 and n.service_name = m.service_name and n.credit_id = m.credit_id
where m.amt is null or n.amt is null or m.amt <> n.amt
