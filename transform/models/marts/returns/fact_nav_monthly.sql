-- Grain: one row per growth-like share class per calendar month with at least one NAV.
--
-- Two prices per month, both from the screened total-return index (adj_nav):
--   month-end price  the last NAV on or before the month end - used by rolling returns
--                    and to value SIPs. Usable only if at most `return_max_stale_days`
--                    old (has_month_end_price), so a fund that stopped publishing on the
--                    10th does not get a 31st price.
--   SIP price        the first NAV on or after the 1st - the NAV an AMC uses for a SIP
--                    dated the 1st (next business day if markets were shut). Usable only if
--                    at most `return_max_stale_days` late (has_sip_price), so a fund that
--                    launched on the 20th does not get a SIP that month.
-- The P7 regular-vs-direct SIP and every rolling window read this table, not the 16 M
-- daily rows.
with daily as (
    select scheme_code, nav_date, adj_nav
    from {{ ref('fact_return_daily') }}
    where in_series
),

months as (
    select
        scheme_code,
        date_trunc('month', nav_date)::date                  as month_start,
        min(nav_date)                                        as first_nav_date,
        arg_min(adj_nav, nav_date)                           as first_adj_nav,
        max(nav_date)                                        as last_nav_date,
        arg_max(adj_nav, nav_date)                           as last_adj_nav,
        count(*)                                             as n_navs
    from daily
    group by all
)

select
    scheme_code,
    month_start,
    last_day(month_start)                                                   as month_end,
    first_nav_date                                                          as sip_nav_date,
    first_adj_nav                                                           as sip_adj_nav,
    date_diff('day', month_start, first_nav_date) <= {{ var('return_max_stale_days') }}
                                                                            as has_sip_price,
    last_nav_date                                                           as price_date,
    last_adj_nav                                                            as month_end_adj_nav,
    date_diff('day', last_nav_date, last_day(month_start)) <= {{ var('return_max_stale_days') }}
                                                                            as has_month_end_price,
    n_navs
from months
