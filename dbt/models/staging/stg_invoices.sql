select
    case provider when 'GCP' then 'Google Cloud' else provider end as provider_name,
    billing_account_id,
    invoice_id,
    cast(invoice_month || '-01' as date)                          as invoice_month,
    currency,
    cast(amount_usd as decimal(38, 2))                            as invoice_amount
from {{ source('raw', 'invoices') }}
