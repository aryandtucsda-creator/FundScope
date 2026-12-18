-- Review list for the returns screening (P6): every NAV step fact_return_daily dropped,
-- rebased, zeroed or labelled, with the fund, the move and the market's move that span.
select
    r.anomaly,
    s.scheme_code,
    s.scheme_name,
    s.category,
    s.vehicle,
    r.prev_nav_date,
    r.nav_date,
    r.gap_days,
    r.nav,
    exp(r.log_return) - 1                as nav_change,
    exp(r.adj_log_return) - 1            as change_kept,
    exp(r.market_log_return) - 1         as market_change
from {{ ref('fact_return_daily') }} as r
join {{ ref('dim_scheme') }} as s using (scheme_code)
where r.anomaly is not null
order by r.anomaly, r.nav_date, s.scheme_code
