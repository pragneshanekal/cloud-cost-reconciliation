select cast(date as date) as bet_date, bets_placed
from {{ source('raw', 'bets_daily') }}
