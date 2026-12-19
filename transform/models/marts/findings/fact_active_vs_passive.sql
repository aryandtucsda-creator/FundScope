-- Finding 1 (BLUEPRINT §9, P7): does an active equity fund beat an index fund of its own
-- category? Grain: one row per fund x plan x window x start month.
--
-- Universe, SPIVA-style: open-ended active equity share classes with a benchmark
-- (int_benchmark_map.is_covered) whose returns are a total return (dim_return_basis).
-- Closed-ended funds are left out: they cannot be bought for most of their life and they
-- end by design, not by failing. One share class per fund and plan, as SPIVA counts one
-- class per fund: at each start month, the growth class first, then the class that lived
-- longest, then the retail class, then the lowest code.
--
-- Like for like on costs: a direct plan is compared with the benchmark fund's direct plan,
-- a regular plan with its regular plan - what an investor in that plan could have bought
-- instead (DECISIONS, 16 Dec 2026).
--
-- A fund enters a window when it and its benchmark both have a fresh month-end price at
-- the start. Its status at the end:
--   survived  fresh price at the end month; beat = fund CAGR > benchmark CAGR
--   closed    stopped publishing before the end (merged, wound up, share class closed):
--             stays in the denominator and does not count as beating - SPIVA's
--             survivorship correction. Its return to its last NAV sits beside the
--             benchmark's over the same days (behind_at_exit), to show what was closed.
--   gap       published again after the end month but had no fresh price at it (a data
--             gap): left out of that window, counted in the summary.
{% set windows = var('rolling_window_months') %}

with universe as (
    select
        s.scheme_code,
        s.fund_key,
        s.amc_name,
        s.plan,
        s.option_group,
        s.legacy_class,
        b.effective_category,
        b.index_name,
        b.basis,
        b.effective_category
            || case when b.effective_category = 'Sectoral/Thematic'
                    then ' (' || b.index_name || ')' else '' end      as peer_group,
        case when s.plan = 'direct' then b.benchmark_direct_code
             else b.benchmark_regular_code end                       as benchmark_code,
        r.last_date
    from {{ ref('int_benchmark_map') }} as b
    join {{ ref('dim_scheme') }} as s using (scheme_code)
    join {{ ref('dim_return_basis') }} as r using (scheme_code)
    where b.is_covered and s.structure = 'Open' and r.is_total_return
),

prices as (
    select scheme_code, month_start, price_date, month_end_adj_nav
    from {{ ref('fact_nav_monthly') }}
    where has_month_end_price
),

last_month as (
    select max(month_start) as month_start from prices
),

-- one share class per fund and plan at each start month
starts as (
    select u.*, p.month_start as start_month, p.price_date as start_date,
           p.month_end_adj_nav as start_adj_nav
    from universe as u
    join prices as p using (scheme_code)
    where u.benchmark_code is not null
    qualify row_number() over (
        partition by u.fund_key, u.amc_name, u.plan, p.month_start
        order by (u.option_group = 'growth') desc, u.last_date desc,
                 (u.legacy_class is null) desc, u.scheme_code
    ) = 1
),

windows as (
    {% for m in windows %}
    select {{ m }} as window_months{% if not loop.last %} union all{% endif %}
    {% endfor %}
),

framed as (
    select st.*, w.window_months, st.start_month + to_months(w.window_months) as end_month
    from starts as st
    cross join windows as w
    where st.start_month + to_months(w.window_months) <= (select month_start from last_month)
),

-- the benchmark must be priced at both ends of the window
compared as (
    select
        f.*,
        bm.cagr                                         as benchmark_cagr,
        bp.month_end_adj_nav                            as benchmark_start_adj_nav,
        fr.cagr                                         as fund_cagr,
        case when fr.cagr is not null then 'survived'
             when f.last_date > last_day(f.end_month) then 'gap'
             else 'closed' end                          as status
    from framed as f
    join {{ ref('mart_rolling_returns') }} as bm
      on bm.scheme_code = f.benchmark_code
     and bm.window_months = f.window_months
     and bm.start_month = f.start_month
    join prices as bp
      on bp.scheme_code = f.benchmark_code and bp.month_start = f.start_month
    left join {{ ref('mart_rolling_returns') }} as fr
      on fr.scheme_code = f.scheme_code
     and fr.window_months = f.window_months
     and fr.start_month = f.start_month
),

daily as (
    select scheme_code, nav_date, adj_nav
    from {{ ref('fact_return_daily') }}
    where in_series
),

-- closed funds: the return from the window's start to the last NAV, and the benchmark's
-- over the same days (as-of joins: the latest NAV on or before the date)
exits as (
    select
        c.scheme_code, c.window_months, c.start_month,
        fx.nav_date                                     as exit_date,
        fx.adj_nav / c.start_adj_nav - 1                as fund_return_to_exit,
        bx.adj_nav / c.benchmark_start_adj_nav - 1      as benchmark_return_to_exit
    from compared as c
    asof join daily as fx on fx.scheme_code = c.scheme_code and c.last_date >= fx.nav_date
    asof join daily as bx on bx.scheme_code = c.benchmark_code and fx.nav_date >= bx.nav_date
    where c.status = 'closed'
)

select
    c.scheme_code,
    c.fund_key,
    c.amc_name,
    c.plan,
    c.peer_group,
    c.effective_category,
    c.index_name,
    c.basis,
    c.benchmark_code,
    c.window_months,
    c.start_month,
    c.end_month,
    c.status,
    c.fund_cagr,
    c.benchmark_cagr,
    c.fund_cagr - c.benchmark_cagr                      as excess_cagr,
    coalesce(c.status = 'survived' and c.fund_cagr > c.benchmark_cagr, false) as beat,
    x.exit_date,
    x.fund_return_to_exit,
    x.benchmark_return_to_exit,
    x.fund_return_to_exit < x.benchmark_return_to_exit  as behind_at_exit
from compared as c
left join exits as x using (scheme_code, window_months, start_month)
