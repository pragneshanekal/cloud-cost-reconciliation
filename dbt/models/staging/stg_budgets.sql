select team, cast(month || '-01' as date) as month, cast(budget_usd as decimal(38, 2)) as budget
from {{ source('raw', 'budgets') }}
