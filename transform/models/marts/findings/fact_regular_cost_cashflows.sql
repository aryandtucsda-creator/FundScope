-- Finding 2 (P7): the same monthly SIP in both plans of a fund, for every included twin
-- pair (dim_regular_cost_pair). Input to the XIRR model mart_regular_cost.
--
-- Both legs buy `sip_amount` in the same months, at each plan's SIP price (first NAV on or
-- after the 1st), and are valued at the same end month - the last month in which both
-- plans have a fresh month-end price. A month counts only if both plans had a SIP price,
-- so the two legs always hold the same instalments.
-- Windows: every length in `regular_cost_window_months` that fits, plus the full run
-- (is_full): the longest unbroken run of months ending at the end month - for most funds
-- alive since 2013, every month since direct plans began in January 2013.
-- Rows: one per leg per instalment ('buy', negative amount) plus one 'value' row per leg.
{% set windows = var('regular_cost_window_months') %}

with pairs as (
    select direct_code, regular_code
    from {{ ref('dim_regular_cost_pair') }}
    where is_included
),

monthly as (
    select * from {{ ref('fact_nav_monthly') }}
),

both_plans as (
    select
        p.direct_code,
        p.regular_code,
        d.month_start,
        d.has_sip_price and r.has_sip_price                     as both_sip,
        d.has_month_end_price and r.has_month_end_price         as both_priced,
        d.sip_nav_date      as d_sip_date,  d.sip_adj_nav       as d_sip,
        r.sip_nav_date      as r_sip_date,  r.sip_adj_nav       as r_sip,
        d.price_date        as d_end_date,  d.month_end_adj_nav as d_end,
        r.price_date        as r_end_date,  r.month_end_adj_nav as r_end
    from pairs as p
    join monthly as d on d.scheme_code = p.direct_code
    join monthly as r on r.scheme_code = p.regular_code and r.month_start = d.month_start
),

ends as (
    select direct_code, max(month_start) as end_month
    from both_plans
    where both_priced
    group by direct_code
),

-- gaps and islands: months in an unbroken run share (month number - row number)
sip_months as (
    select
        b.direct_code,
        e.end_month,
        b.month_start,
        year(b.month_start) * 12 + month(b.month_start)
            - row_number() over (partition by b.direct_code order by b.month_start) as island
    from both_plans as b
    join ends as e using (direct_code)
    where b.both_sip and b.month_start <= e.end_month
),

runs as (
    select direct_code, end_month, island, count(*) as run_months, max(month_start) as run_end
    from sip_months
    group by all
),

full_run as (
    select direct_code, end_month, run_months
    from runs
    where run_end = end_month
),

lengths as (
    {% for m in windows %}
    select {{ m }} as window_months{% if not loop.last %} union all{% endif %}
    {% endfor %}
),

windows as (
    select f.direct_code, f.end_month, l.window_months, false as is_full
    from full_run as f
    join lengths as l on l.window_months <= f.run_months
    union all
    select direct_code, end_month, run_months, true
    from full_run
    where run_months >= {{ var('regular_cost_min_full_months') }}
),

buys as (
    select
        w.direct_code, w.window_months, w.is_full, w.end_month, leg.leg,
        case when leg.leg = 'direct' then b.d_sip_date else b.r_sip_date end   as flow_date,
        case when leg.leg = 'direct' then b.d_sip else b.r_sip end             as price
    from windows as w
    join both_plans as b
      on b.direct_code = w.direct_code
     and b.month_start >  w.end_month - to_months(w.window_months)
     and b.month_start <= w.end_month
    cross join (select 'direct' as leg union all select 'regular') as leg
),

valuation as (
    select
        w.direct_code, w.window_months, w.is_full, w.end_month, leg.leg,
        case when leg.leg = 'direct' then b.d_end_date else b.r_end_date end   as flow_date,
        case when leg.leg = 'direct' then b.d_end else b.r_end end             as price
    from windows as w
    join both_plans as b on b.direct_code = w.direct_code and b.month_start = w.end_month
    cross join (select 'direct' as leg union all select 'regular') as leg
),

units as (
    select direct_code, window_months, is_full, leg,
           sum({{ var('sip_amount') }} / price)                         as units
    from buys
    group by all
)

select
    direct_code, window_months, is_full, end_month, leg, 'buy' as flow_type, flow_date,
    price, {{ var('sip_amount') }} / price as units, -{{ var('sip_amount') }}::double as amount
from buys
union all
select
    v.direct_code, v.window_months, v.is_full, v.end_month, v.leg, 'value', v.flow_date,
    v.price, u.units, u.units * v.price
from valuation as v
join units as u using (direct_code, window_months, is_full, leg)
