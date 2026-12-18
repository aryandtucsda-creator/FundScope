-- Grain: one row per share class x window x start month (BLUEPRINT §5, P6).
--
-- A window starts at a month-end price and ends at the month-end price `window_months`
-- later; both must be fresh (fact_nav_monthly.has_month_end_price). CAGR is annualised
-- over the actual days between the two NAV dates with a 365-day year:
--     cagr = (end / start) ^ (365 / days) - 1
-- Every growth-like class is here; filter on is_total_return for findings. Closed funds
-- keep every complete window they lived through; windows a fund did not finish are not
-- rows here (P7 handles them for survivorship).
{% set windows = var('rolling_window_months') %}

with prices as (
    select scheme_code, month_start, price_date, month_end_adj_nav
    from {{ ref('fact_nav_monthly') }}
    where has_month_end_price
),

windows as (
    {% for m in windows %}
    select {{ m }} as window_months{% if not loop.last %} union all{% endif %}
    {% endfor %}
),

paired as (
    select
        s.scheme_code,
        w.window_months,
        s.month_start                     as start_month,
        e.month_start                     as end_month,
        s.price_date                      as start_date,
        e.price_date                      as end_date,
        s.month_end_adj_nav               as start_adj_nav,
        e.month_end_adj_nav               as end_adj_nav
    from prices as s
    cross join windows as w
    join prices as e
      on e.scheme_code = s.scheme_code
     and e.month_start = s.month_start + to_months(w.window_months)
)

select
    p.scheme_code,
    p.window_months,
    round(p.window_months / 12.0, 2)                                       as window_years,
    p.start_month,
    p.end_month,
    p.start_date,
    p.end_date,
    date_diff('day', p.start_date, p.end_date)                             as days,
    p.end_adj_nav / p.start_adj_nav - 1                                    as total_return,
    exp(ln(p.end_adj_nav / p.start_adj_nav) * {{ var('days_per_year') }}
        / date_diff('day', p.start_date, p.end_date)) - 1                  as cagr,
    b.return_basis,
    b.is_total_return
from paired as p
join {{ ref('dim_return_basis') }} as b using (scheme_code)
