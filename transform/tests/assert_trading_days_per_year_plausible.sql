-- NSE is open about 245-250 days a year. For every complete calendar year in dim_date,
-- the inferred trading days must fall in a sane range, or the trading-day rule is wrong.
with years as (
    select
        year,
        count(*)                                   as n_days,
        count(*) filter (where is_trading_day)     as n_trading_days
    from {{ ref('dim_date') }}
    group by year
)

select *
from years
where n_days >= 365
  and n_trading_days not between 225 and 260
