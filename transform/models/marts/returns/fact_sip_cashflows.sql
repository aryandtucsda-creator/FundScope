-- Cash flows of a trailing monthly SIP for every growth-like share class (P6), the input
-- to the XIRR model mart_sip_returns.
--
-- For each window of N months (var sip_window_months), the SIP ends in the class's last
-- month with a fresh month-end price: N instalments of `sip_amount`, one per month, at
-- the SIP price (first NAV on or after the 1st), then the units are valued at that last
-- month-end price. A window is kept only if every one of its N months had a SIP price.
-- Rows: one per instalment (flow_type 'buy', negative amount) plus one 'value' row.
{% set windows = var('sip_window_months') %}

with monthly as (
    select * from {{ ref('fact_nav_monthly') }}
),

ends as (
    select scheme_code, max(month_start) as end_month
    from monthly
    where has_month_end_price
    group by scheme_code
),

windows as (
    {% for m in windows %}
    select {{ m }} as window_months{% if not loop.last %} union all{% endif %}
    {% endfor %}
),

buys as (
    select
        e.scheme_code,
        w.window_months,
        e.end_month,
        m.month_start,
        m.sip_nav_date                         as flow_date,
        m.sip_adj_nav                          as price,
        {{ var('sip_amount') }} / m.sip_adj_nav as units
    from ends as e
    cross join windows as w
    join monthly as m
      on m.scheme_code = e.scheme_code
     and m.month_start >  e.end_month - to_months(w.window_months)
     and m.month_start <= e.end_month
     and m.has_sip_price
),

complete as (
    select scheme_code, window_months
    from buys
    group by all
    having count(*) = any_value(window_months)
),

valuation as (
    select
        b.scheme_code, b.window_months, b.end_month,
        m.price_date                           as flow_date,
        m.month_end_adj_nav                    as price,
        sum(b.units)                           as units
    from buys as b
    join complete using (scheme_code, window_months)
    join monthly as m on m.scheme_code = b.scheme_code and m.month_start = b.end_month
    group by all
)

select
    b.scheme_code, b.window_months, b.end_month, 'buy' as flow_type, b.flow_date,
    b.price, b.units, -{{ var('sip_amount') }}::double as amount
from buys as b
join complete using (scheme_code, window_months)
union all
select
    scheme_code, window_months, end_month, 'value', flow_date,
    price, units, units * price
from valuation
