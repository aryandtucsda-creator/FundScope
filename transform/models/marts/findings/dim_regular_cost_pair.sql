-- Finding 2 (P7): the direct-regular twin pairs whose SIPs are compared, one row per pair.
--
-- A pair qualifies when the twins are NAV-confirmed (int_twin_pairs: one portfolio, two
-- share classes) and both classes' returns are a total return (dim_return_basis). That
-- leaves out IDCW pairs, whose NAVs drop on every payout.
--
-- Check over the whole shared life, on the screened index (adj_nav): the direct plan
-- costs less, so it must grow faster. A pair where direct trails regular by more than
-- `regular_cost_max_direct_lag` a year is a wrong pair, a payout class labelled growth, or
-- a fund whose two plans were treated differently in a wind-up: excluded, with the reason
-- kept here. Over less than `regular_cost_min_check_days` of shared life the test is noise
-- (2-decimal NAVs), so it is not applied - such pairs cannot fill a 12-month SIP anyway.
--
-- TER check: the gap between the two NAVs should equal the gap between the two expense
-- ratios, since TER is the only difference between twins. Over the months after
-- `ter_check_from` up to `ter_check_to` (Apr 2023 - Mar 2026: all of TER layout v1, which
-- must not be mixed with v2), nav_gap_v1 is the annualised log growth of direct minus
-- regular between the two month-end prices, and ter_gap_v1 the average regular-minus-direct
-- TER, both in % a year. Filled only when every month has both TERs.
with pairs as (
    select
        p.direct_code,
        p.regular_code,
        p.fund_name,
        p.amc_name,
        p.confidence,
        s.asset_class,
        s.vehicle,
        e.effective_category,
        greatest(d.first_date, r.first_date)              as common_start,
        least(d.last_date, r.last_date)                   as common_end
    from {{ ref('int_twin_pairs') }} as p
    join {{ ref('dim_return_basis') }} as d on d.scheme_code = p.direct_code
    join {{ ref('dim_return_basis') }} as r on r.scheme_code = p.regular_code
    join {{ ref('dim_scheme') }} as s on s.scheme_code = p.direct_code
    join {{ ref('int_scheme_enriched') }} as e on e.scheme_code = p.direct_code
    where p.nav_confirmed and d.is_total_return and r.is_total_return
      and least(d.last_date, r.last_date) > greatest(d.first_date, r.first_date)
),

daily as (
    select scheme_code, nav_date, adj_nav
    from {{ ref('fact_return_daily') }}
    where in_series
),

-- the four prices the life drift needs: the last NAV on or before each date. A banded
-- equi-join (same class, the 31 days up to the date) then arg_max, instead of as-of joins:
-- DuckDB planned the as-of join here as a ~100 s scan of the 16 M-row table.
ends as (
    select direct_code, direct_code as scheme_code, 'd0' as point, common_start as at_date
    from pairs
    union all select direct_code, direct_code,  'd1', common_end   from pairs
    union all select direct_code, regular_code, 'r0', common_start from pairs
    union all select direct_code, regular_code, 'r1', common_end   from pairs
),

end_prices as (
    select e.direct_code, e.point, arg_max(d.adj_nav, d.nav_date) as adj_nav
    from ends as e
    join daily as d
      on d.scheme_code = e.scheme_code
     and d.nav_date between e.at_date - interval 31 day and e.at_date
    group by e.direct_code, e.point
),

life as (
    select
        p.direct_code,
        (ln(max(x.adj_nav) filter (where x.point = 'd1')
            / max(x.adj_nav) filter (where x.point = 'd0'))
         - ln(max(x.adj_nav) filter (where x.point = 'r1')
            / max(x.adj_nav) filter (where x.point = 'r0')))
            * {{ var('days_per_year') }}
            / greatest(date_diff('day', p.common_start, p.common_end), 1) as life_drift
    from pairs as p
    join end_prices as x using (direct_code)
    group by p.direct_code, p.common_start, p.common_end
),

monthly as (
    select scheme_code, month_start, price_date, month_end_adj_nav
    from {{ ref('fact_nav_monthly') }}
    where has_month_end_price
),

v1_nav as (
    select
        p.direct_code,
        (ln(d1.month_end_adj_nav / d0.month_end_adj_nav)
            - ln(r1.month_end_adj_nav / r0.month_end_adj_nav))
            * {{ var('days_per_year') }} / date_diff('day', d0.price_date, d1.price_date)
                                                                    as log_gap_per_year
    from pairs as p
    join monthly as d0
      on d0.scheme_code = p.direct_code  and d0.month_start = date '{{ var("ter_check_from") }}'
    join monthly as d1
      on d1.scheme_code = p.direct_code  and d1.month_start = date '{{ var("ter_check_to") }}'
    join monthly as r0
      on r0.scheme_code = p.regular_code and r0.month_start = date '{{ var("ter_check_from") }}'
    join monthly as r1
      on r1.scheme_code = p.regular_code and r1.month_start = date '{{ var("ter_check_to") }}'
),

v1_ter as (
    select
        p.direct_code,
        count(*)                                                    as ter_months,
        avg(rg.ter_total - dr.ter_total)                            as ter_gap
    from pairs as p
    join {{ ref('int_ter_matched') }} as dr
      on dr.scheme_code = p.direct_code and dr.layout = 'v1'
     and dr.month_start >  date '{{ var("ter_check_from") }}'
     and dr.month_start <= date '{{ var("ter_check_to") }}'
    join {{ ref('int_ter_matched') }} as rg
      on rg.scheme_code = p.regular_code and rg.layout = 'v1' and rg.month_start = dr.month_start
    group by p.direct_code
),

checked as (
    select
        p.*,
        date_diff('day', p.common_start, p.common_end)             as life_days,
        l.life_drift,
        case when l.life_drift is null then 'no_price_at_ends'
             when date_diff('day', p.common_start, p.common_end)
                  >= {{ var('regular_cost_min_check_days') }}
              and l.life_drift < -{{ var('regular_cost_max_direct_lag') }}
             then 'direct_trails_regular' end                      as excluded_reason
    from pairs as p
    left join life as l using (direct_code)
)

select
    p.*,
    p.excluded_reason is null                                      as is_included,
    case when t.ter_months = date_diff('month', date '{{ var("ter_check_from") }}',
                                       date '{{ var("ter_check_to") }}')
         then 100 * v.log_gap_per_year end                         as nav_gap_v1,
    case when t.ter_months = date_diff('month', date '{{ var("ter_check_from") }}',
                                       date '{{ var("ter_check_to") }}')
          and v.log_gap_per_year is not null
         then t.ter_gap end                                        as ter_gap_v1
from checked as p
left join v1_nav as v using (direct_code)
left join v1_ter as t using (direct_code)
