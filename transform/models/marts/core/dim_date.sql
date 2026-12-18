-- Every calendar day from the first NAV to the latest one, with calendar, Indian
-- financial-year and trading-day attributes.
--
-- Trading day: there is no holiday calendar in our sources, so we read it off the data.
-- Liquid and overnight funds publish a NAV every calendar day, but open-ended equity
-- funds only publish on days the stock market was open. A day is a trading day when at
-- least `trading_day_min_share` of the peak number of equity NAVs in the surrounding
-- month were published. This finds 241-250 trading days in every full year. Strictly it
-- marks the days equity funds struck a NAV: the one non-market day it includes is the
-- financial-year-end NAV of Sunday 31 Mar 2024. That is the right calendar for returns.
with nav_days as (
    select
        n.nav_date,
        count(*)                                                        as n_navs,
        count(*) filter (where m.asset_class = 'Equity' and m.structure = 'Open') as n_equity_navs
    from {{ ref('stg_nav') }} as n
    left join {{ ref('stg_scheme_meta') }} as m using (scheme_code)
    where n.is_valid
    group by n.nav_date
),

bounds as (
    select min(nav_date) as first_day, max(nav_date) as last_day from nav_days
),

calendar as (
    select cast(d as date) as date_day
    from bounds, generate_series(first_day, last_day, interval 1 day) as t(d)
),

with_counts as (
    select
        c.date_day,
        coalesce(n.n_navs, 0)        as n_navs,
        coalesce(n.n_equity_navs, 0) as n_equity_navs
    from calendar as c
    left join nav_days as n on n.nav_date = c.date_day
),

flagged as (
    select
        *,
        n_equity_navs > 0
        and n_equity_navs >= {{ var('trading_day_min_share') }} * max(n_equity_navs) over (
            order by date_day
            range between interval 15 day preceding and interval 15 day following
        ) as is_trading_day
    from with_counts
),

fy as (
    select
        *,
        case when month(date_day) >= 4 then year(date_day) else year(date_day) - 1 end as fy_start_year
    from flagged
)

select
    date_day,
    year(date_day)                                          as year,
    quarter(date_day)                                       as quarter,
    month(date_day)                                         as month,
    strftime(date_day, '%b')                                as month_name,
    date_trunc('month', date_day)::date                     as month_start,
    day(date_day)                                           as day_of_month,
    isodow(date_day)                                        as day_of_week,      -- 1 = Monday
    strftime(date_day, '%a')                                as day_name,
    isodow(date_day) in (6, 7)                              as is_weekend,
    date_day = last_day(date_day)                           as is_month_end,
    fy_start_year,
    'FY' || fy_start_year || '-' || right(cast(fy_start_year + 1 as varchar), 2) as financial_year,
    ((month(date_day) + 8) % 12) // 3 + 1                   as fy_quarter,       -- Q1 = Apr-Jun
    is_trading_day,
    is_trading_day and date_day = max(case when is_trading_day then date_day end)
        over (partition by date_trunc('month', date_day))   as is_last_trading_day_of_month,
    is_trading_day and date_day = min(case when is_trading_day then date_day end)
        over (partition by date_trunc('month', date_day))   as is_first_trading_day_of_month,
    n_navs,
    n_equity_navs
from fy
