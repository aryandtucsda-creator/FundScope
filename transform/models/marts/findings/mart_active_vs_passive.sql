-- Finding 1 summary: the share of active funds that beat their category's index fund,
-- per plan x peer group x window, over every rolling window (start month) available.
--
--   share_beating                 survivorship-corrected (the headline): funds that
--                                 survived AND beat / funds alive at the start
--   share_beating_survivors_only  the biased number a survivors-only study would report
--   survival_rate                 funds still publishing at the end / funds at the start
--   closed_behind_at_exit         of the funds that closed mid-window, the share that
--                                 were behind the benchmark at their last NAV
-- Shares are averaged over start months, each start month weighted equally (each is one
-- "investor who picked a fund that month"). Start months with fewer than
-- `findings_min_funds` funds are left out: a share of 1 or 2 funds says little.
-- `latest_*` is the single most recent window (it ends in the last month with prices),
-- the number a SPIVA-style scorecard prints. 'All covered equity' pools every fund against
-- its own benchmark, so its mix of categories changes over time (Large Cap only before
-- Sep 2019, when the other index funds start).
with tagged as (
    -- every fund-window twice: in its own peer group and in the pooled group
    select plan, peer_group, window_months, start_month, status, beat, behind_at_exit,
           excess_cagr
    from {{ ref('fact_active_vs_passive') }}
    union all
    select plan, 'All covered equity', window_months, start_month, status, beat,
           behind_at_exit, excess_cagr
    from {{ ref('fact_active_vs_passive') }}
),

by_start as (
    select
        plan, peer_group, window_months, start_month,
        count(*) filter (where status <> 'gap')                        as n_funds,
        count(*) filter (where status = 'survived')                    as n_survived,
        count(*) filter (where beat)                                   as n_beat,
        count(*) filter (where status = 'closed')                      as n_closed,
        count(*) filter (where behind_at_exit)                         as n_closed_behind,
        count(*) filter (where status = 'gap')                         as n_gap
    from tagged
    group by all
),

kept as (
    select * from by_start where n_funds >= {{ var('findings_min_funds') }}
),

-- fund-window level, over the kept start months: the typical gap to the benchmark
pooled as (
    select t.plan, t.peer_group, t.window_months,
           median(t.excess_cagr) filter (where t.status = 'survived')  as median_excess_cagr
    from tagged as t
    join kept as k using (plan, peer_group, window_months, start_month)
    group by all
)

select
    k.plan,
    k.peer_group,
    k.window_months,
    count(*)                                                          as n_windows,
    min(k.start_month)                                                as first_start,
    max(k.start_month)                                                as last_start,
    round(avg(k.n_funds), 1)                                          as avg_funds,
    sum(k.n_funds)                                                    as fund_windows,
    avg(k.n_beat / k.n_funds)                                         as share_beating,
    avg(k.n_beat / nullif(k.n_survived, 0))                           as share_beating_survivors_only,
    avg(k.n_survived / k.n_funds)                                     as survival_rate,
    sum(k.n_closed)                                                   as closed_fund_windows,
    sum(k.n_closed_behind) / nullif(sum(k.n_closed), 0)               as closed_behind_at_exit,
    any_value(p.median_excess_cagr)                                   as median_excess_cagr,
    arg_max(k.n_beat / k.n_funds, k.start_month)                      as latest_share_beating,
    arg_max(k.n_funds, k.start_month)                                 as latest_n_funds,
    sum(k.n_gap)                                                      as gap_rows_left_out
from kept as k
left join pooled as p using (plan, peer_group, window_months)
group by k.plan, k.peer_group, k.window_months
