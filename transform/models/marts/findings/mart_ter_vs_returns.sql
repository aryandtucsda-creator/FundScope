-- TER vs returns summary, per plan x window x TER quintile (1 = cheapest fifth of each
-- peer group, 5 = costliest), pooled over categories and start months.
--   mean_rel_cagr         CAGR minus the peer-group average, averaged over the fifth
--                         (points of return a year; the five fifths balance to about 0)
--   avg_return_percentile where funds of this fifth ranked among peers (0 = worst, 1 =
--                         best, 0.5 = the middle): robust to a few extreme returns
--   share_above_median    funds that beat the middle fund of their peer group
--   avg_spearman          Spearman's rho between TER and CAGR, averaged over peer groups
--                         (category x start month); below 0 = costlier funds did worse
--   slope_cagr_per_ter    pooled OLS of rel_cagr on rel_ter: return per extra percentage
--                         point of TER (-0.01 = each extra 1 % of fees came with 1 % a
--                         year less return)
-- Peer groups overlap in time (a 1-year window starts every month), so these are
-- descriptive; P8 adds significance tests.
with base as (
    select * from {{ ref('fact_ter_vs_returns') }}
),

groups as (
    select plan, window_months, effective_category, start_month,
           corr(ter_rank, cagr_rank) as spearman
    from base
    group by all
),

overall as (
    select
        b.plan, b.window_months,
        count(distinct (b.effective_category, b.start_month))           as n_peer_groups,
        min(b.start_month)                                              as first_start,
        max(b.start_month)                                              as last_start,
        regr_slope(b.rel_cagr, b.rel_ter)                               as slope_cagr_per_ter
    from base as b
    group by all
),

rho as (
    select plan, window_months,
           avg(spearman)                                                as avg_spearman,
           count(*) filter (where spearman < 0) / count(*)              as share_groups_negative
    from groups
    where spearman is not null
    group by all
)

select
    b.plan,
    b.window_months,
    b.ter_quintile,
    count(*)                                                            as n_fund_windows,
    avg(b.ter_total)                                                    as avg_ter,
    median(b.cagr)                                                      as median_cagr,
    avg(b.rel_cagr)                                                     as mean_rel_cagr,
    avg(b.return_percentile)                                            as avg_return_percentile,
    count(*) filter (where b.return_percentile > 0.5) / count(*)        as share_above_median,
    any_value(o.n_peer_groups)                                          as n_peer_groups,
    any_value(o.first_start)                                            as first_start,
    any_value(o.last_start)                                             as last_start,
    any_value(r.avg_spearman)                                           as avg_spearman,
    any_value(r.share_groups_negative)                                  as share_groups_negative,
    any_value(o.slope_cagr_per_ter)                                     as slope_cagr_per_ter
from base as b
join overall as o using (plan, window_months)
left join rho as r using (plan, window_months)
group by b.plan, b.window_months, b.ter_quintile
