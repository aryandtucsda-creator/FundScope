-- The headline numbers of the findings, one row each: printed by `fundscope build` and
-- read by the website's home page (P10). Every value is computed from the summary marts
-- on each build, so the numbers refresh with the data. A headline whose inputs are
-- missing (e.g. on the tiny CI fixture data) simply has no row.
--   finding   F1 active vs passive, F2 regular-plan cost, TER expense ratio vs returns
--   position  print order
--   unit      share (0-1), rupees, rate (a yearly rate, 0.01 = 1 % a year), points (TER
--             percentage points)
with f1 as (
    select * from {{ ref('mart_active_vs_passive') }}
),

f2 as (
    select * from {{ ref('mart_regular_cost_by_category') }}
    where asset_class = 'Equity' and vehicle = 'active' and effective_category = 'All'
),

ter as (
    select plan, window_months,
           max(mean_rel_cagr) filter (where ter_quintile = 5)
             - max(mean_rel_cagr) filter (where ter_quintile = 1)        as spread,
           any_value(slope_cagr_per_ter)                                 as slope,
           any_value(avg_spearman)                                       as rho
    from {{ ref('mart_ter_vs_returns') }}
    group by all
),

checks as (
    select median(abs(nav_gap_v1 - ter_gap_v1)) as mad, count(*) as n
    from {{ ref('dim_regular_cost_pair') }}
    where asset_class = 'Equity' and vehicle = 'active' and ter_gap_v1 is not null
),

rows as (
    select 'F1' as finding, 1 as position, 'f1_large_cap_10y_regular' as key,
           'Large-cap regular plans beating the Nifty 50 index fund over 10 years' as label,
           share_beating as value, 'share' as unit,
           'survivorship-corrected, average of ' || n_windows || ' rolling windows starting '
             || strftime(first_start, '%b %Y') || ' - ' || strftime(last_start, '%b %Y')
             as detail
    from f1 where plan = 'regular' and peer_group = 'Large Cap' and window_months = 120
    union all
    select 'F1', 2, 'f1_large_cap_10y_regular_survivors',
           '... the same, counting survivors only (the biased number)',
           share_beating_survivors_only, 'share',
           round(100 * (1 - survival_rate))::int || ' % of funds closed within 10 years'
    from f1 where plan = 'regular' and peer_group = 'Large Cap' and window_months = 120
    union all
    select 'F1', 3, 'f1_large_cap_10y_direct',
           'Large-cap direct plans beating the Nifty 50 index fund over 10 years',
           share_beating, 'share',
           'survivorship-corrected, ' || n_windows || ' rolling windows'
    from f1 where plan = 'direct' and peer_group = 'Large Cap' and window_months = 120
    union all
    select 'F1', 4, 'f1_mid_cap_3y_direct',
           'Mid-cap direct plans beating the Midcap 150 index fund over 3 years',
           share_beating, 'share',
           'survivorship-corrected, ' || n_windows || ' rolling windows from '
             || strftime(first_start, '%b %Y')
    from f1 where plan = 'direct' and peer_group = 'Mid Cap' and window_months = 36
    union all
    select 'F1', 5, 'f1_all_equity_3y_direct_latest',
           'Active equity direct plans beating their index fund, latest 3 years',
           latest_share_beating, 'share',
           latest_n_funds || ' funds, window starting ' || strftime(last_start, '%b %Y')
    from f1 where plan = 'direct' and peer_group = 'All covered equity' and window_months = 36
    union all
    select 'F2', 6, 'f2_equity_10y_gap_rupees',
           'Rs 10,000 a month for 10 years: how far the regular plan ends behind direct',
           median_gap_rupees, 'rupees',
           'median of ' || n_pairs || ' active equity funds, Rs ' || round(invested / 1e5, 1)
             || ' lakh invested; ' || round(100 * median_gap_share, 1)
             || ' % of the direct plan''s value'
    from f2 where sip_window = '120'
    union all
    select 'F2', 7, 'f2_equity_10y_xirr_gap',
           '... which is a yearly return lost of',
           median_xirr_gap, 'rate',
           'direct XIRR minus regular XIRR, median of ' || n_pairs || ' funds'
    from f2 where sip_window = '120'
    union all
    select 'F2', 8, 'f2_equity_since_2013_gap_rupees',
           'The same SIP every month since direct plans began (Jan 2013)',
           median_gap_rupees, 'rupees',
           n_pairs || ' funds, ' || instalments::int || ' instalments, Rs '
             || round(invested / 1e5, 1) || ' lakh invested; '
             || round(100 * median_gap_share, 1) || ' % of the direct plan''s value'
    from f2 where sip_window = 'since_2013'
    union all
    select 'F2', 9, 'f2_ter_check',
           'Check: NAV gap between twins minus their TER gap (median, Apr 2023 - Mar 2026)',
           mad, 'points',
           n || ' active equity pairs: the whole return gap is the fee gap'
    from checks where n > 0
    union all
    select 'TER', 10, 'ter_direct_1y_spread',
           'Costliest fifth of direct plans vs cheapest fifth: next-year return vs peers',
           spread, 'rate',
           'Spearman rho ' || round(rho, 2) || '; slope ' || round(100 * slope, 2)
             || ' % a year per extra point of TER'
    from ter where plan = 'direct' and window_months = 12
)

select * from rows
