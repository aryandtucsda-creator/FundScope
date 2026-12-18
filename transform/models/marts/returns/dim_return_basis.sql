-- One row per growth-like share class in fact_return_daily: can its returns be read as
-- what an investor earned (a total return)?
--
-- return_basis:
--   growth            option is growth: total return
--   growth_like       option unknown, and it keeps pace with a growth class of the same
--                     fund (within `return_payout_drift` a year): total return
--   assumed_growth    option unknown and no growth sibling to check against (mostly ETFs
--                     and closed-ended plans, which rarely pay out): treated as total return
--   payout_suspected  option unknown, but it trails a growth sibling by more than
--                     `return_payout_drift` a year - it is paying out: price return only
-- Findings use is_total_return (every basis except payout_suspected).
with scope as (
    select
        s.scheme_code, s.fund_key, s.amc_name, s.plan, s.option_group,
        min(r.nav_date) as first_date,
        max(r.nav_date) as last_date,
        count(*) filter (where r.in_series)                       as n_navs,
        count(*) filter (where r.anomaly = 'bad_nav')             as n_bad_navs,
        count(*) filter (where r.anomaly = 'rebase')              as n_rebases,
        count(*) filter (where r.anomaly = 'equity_outlier')      as n_outliers,
        count(*) filter (where r.anomaly = 'after_gap')           as n_after_gap
    from {{ ref('fact_return_daily') }} as r
    join {{ ref('dim_scheme') }} as s using (scheme_code)
    group by all
),

prices as (
    select scheme_code, nav_date, adj_nav
    from {{ ref('fact_return_daily') }}
    where in_series
),

-- unknown-option classes and every growth class of the same fund and fund house
siblings as (
    select
        u.scheme_code,
        g.scheme_code                              as sibling_code,
        g.plan = u.plan                            as same_plan,
        greatest(u.first_date, g.first_date)       as common_start,
        least(u.last_date, g.last_date)            as common_end
    from scope as u
    join scope as g
      on g.fund_key = u.fund_key and g.amc_name = u.amc_name
     and g.option_group = 'growth' and g.scheme_code <> u.scheme_code
    where u.option_group = 'unknown'
      and date_diff('day', greatest(u.first_date, g.first_date), least(u.last_date, g.last_date))
          >= {{ var('return_sibling_min_days') }}
),

-- how much faster (+) or slower (-) the class grew than its sibling, per year
drift as (
    select
        s.scheme_code, s.sibling_code, s.same_plan, s.common_start, s.common_end,
        (ln(u1.adj_nav / u0.adj_nav) - ln(g1.adj_nav / g0.adj_nav))
            * {{ var('days_per_year') }} / date_diff('day', s.common_start, s.common_end)
            as drift_per_year
    from siblings as s
    asof join prices as u0 on u0.scheme_code = s.scheme_code and s.common_start >= u0.nav_date
    asof join prices as u1 on u1.scheme_code = s.scheme_code and s.common_end >= u1.nav_date
    asof join prices as g0 on g0.scheme_code = s.sibling_code and s.common_start >= g0.nav_date
    asof join prices as g1 on g1.scheme_code = s.sibling_code and s.common_end >= g1.nav_date
),

-- one sibling speaks for the class: the longest overlap, then the same plan (a regular
-- class against a regular one: same costs), then the lowest code - a fixed order, so
-- every build picks the same sibling
best as (
    select scheme_code, sibling_code, drift_per_year as sibling_drift
    from drift
    qualify row_number() over (
        partition by scheme_code
        order by date_diff('day', common_start, common_end) desc, same_plan desc, sibling_code
    ) = 1
),

based as (
    select
        sc.*,
        b.sibling_code,
        b.sibling_drift,
        case
            when sc.option_group = 'growth' then 'growth'
            when b.sibling_drift is null then 'assumed_growth'
            when b.sibling_drift < -{{ var('return_payout_drift') }} then 'payout_suspected'
            else 'growth_like'
        end as return_basis
    from scope as sc
    left join best as b using (scheme_code)
)

select
    scheme_code,
    option_group,
    return_basis,
    return_basis <> 'payout_suspected'                         as is_total_return,
    sibling_code,
    sibling_drift,
    first_date,
    last_date,
    round(date_diff('day', first_date, last_date) / 365.25, 2) as years,
    n_navs,
    n_bad_navs,
    n_rebases,
    n_outliers,
    n_after_gap
from based
