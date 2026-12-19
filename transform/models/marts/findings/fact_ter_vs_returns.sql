-- TER vs returns (BRIEF core question 4, P7): does a costlier fund earn more? Grain: one
-- row per active equity fund x plan x start month x window.
--
-- The expense ratio a fund showed in the start month (int_ter_matched, layout v1 only -
-- SEBI changed what "Total TER" means in Apr 2026) against the CAGR it then earned over
-- the next 1 or 3 years (mart_rolling_returns, `ter_window_months`). TER history starts in
-- April 2023, so start months run Apr 2023 - Nov 2025 for 1-year windows and Apr - Nov
-- 2023 for 3-year windows.
--
-- Funds are compared only with peers: same plan, same category, same start month - a
-- small-cap fund's return says nothing about a large-cap fund's fee. Sectoral/Thematic
-- funds (different themes) and legacy funds without a category are left out. One class
-- per fund and plan, chosen as in fact_active_vs_passive. A peer group needs at least
-- `ter_min_peers` funds with both a TER and a return; funds that closed mid-window have no
-- return and are left out (survivors only: under 3 % of fund-windows in 2023-26, see
-- DATA_PROFILE.md P7).
--   ter_quintile   1 = cheapest fifth of the peer group ... 5 = costliest (ntile, ties
--                  broken by scheme code so every build agrees)
--   rel_cagr       CAGR minus the peer-group average CAGR
--   rel_ter        TER minus the peer-group average TER (percentage points). Centring both
--                  on the group mean makes the pooled slope in mart_ter_vs_returns the
--                  within-group ("fixed effects") slope.
--   ter_rank, cagr_rank  ranks within the peer group (ties averaged), for Spearman's rho
--   return_percentile    where the fund's CAGR ranks among its peers: 0 = worst, 1 = best
{% set windows = var('ter_window_months') %}

with universe as (
    select
        s.scheme_code, s.fund_key, s.amc_name, s.plan, s.option_group, s.legacy_class,
        b.effective_category, r.last_date
    from {{ ref('int_benchmark_map') }} as b
    join {{ ref('dim_scheme') }} as s using (scheme_code)
    join {{ ref('dim_return_basis') }} as r using (scheme_code)
    where s.structure = 'Open' and r.is_total_return
      and b.effective_category is not null and b.effective_category <> 'Sectoral/Thematic'
),

ter as (
    select scheme_code, month_start, ter_total
    from {{ ref('int_ter_matched') }}
    where layout = 'v1'
),

windows as (
    {% for m in windows %}
    select {{ m }} as window_months{% if not loop.last %} union all{% endif %}
    {% endfor %}
),

candidates as (
    select u.*, t.month_start as start_month, t.ter_total, w.window_months,
           rr.cagr
    from universe as u
    join ter as t using (scheme_code)
    cross join windows as w
    left join {{ ref('mart_rolling_returns') }} as rr
      on rr.scheme_code = u.scheme_code
     and rr.window_months = w.window_months
     and rr.start_month = t.month_start
    where t.month_start + to_months(w.window_months)
          <= (select max(month_start) from {{ ref('fact_nav_monthly') }} where has_month_end_price)
    qualify row_number() over (
        partition by u.fund_key, u.amc_name, u.plan, t.month_start, w.window_months
        order by (u.option_group = 'growth') desc, u.last_date desc,
                 (u.legacy_class is null) desc, u.scheme_code
    ) = 1
),

peers as (
    select *, count(*) over g as n_peers
    from candidates
    where cagr is not null
    window g as (partition by plan, effective_category, start_month, window_months)
)

select
    scheme_code,
    fund_key,
    amc_name,
    plan,
    effective_category,
    start_month,
    window_months,
    ter_total,
    cagr,
    n_peers,
    ntile(5) over (partition by plan, effective_category, start_month, window_months
                   order by ter_total, scheme_code)                         as ter_quintile,
    ter_total - avg(ter_total) over g                                       as rel_ter,
    cagr - avg(cagr) over g                                                 as rel_cagr,
    rank() over (partition by plan, effective_category, start_month, window_months
                 order by ter_total)
        + (count(*) over (partition by plan, effective_category, start_month,
                          window_months, ter_total) - 1) / 2.0             as ter_rank,
    rank() over (partition by plan, effective_category, start_month, window_months
                 order by cagr)
        + (count(*) over (partition by plan, effective_category, start_month,
                          window_months, cagr) - 1) / 2.0                  as cagr_rank,
    (rank() over (partition by plan, effective_category, start_month, window_months
                  order by cagr)
        + (count(*) over (partition by plan, effective_category, start_month,
                          window_months, cagr) - 1) / 2.0 - 1)
        / nullif(n_peers - 1, 0)                                            as return_percentile
from peers
where n_peers >= {{ var('ter_min_peers') }}
window g as (partition by plan, effective_category, start_month, window_months)
