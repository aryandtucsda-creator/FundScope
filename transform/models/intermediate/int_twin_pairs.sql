-- Each direct plan matched to at most one regular twin, and each regular to at most one
-- direct (BLUEPRINT §7). Choice order for a direct: NAV-confirmed first, exact name before
-- fuzzy, then the start NAV ratio closest to 1, then the closest daily tracking.
--
-- Two rounds keep it one-to-one: round 1 keeps mutual first choices; round 2 repeats the
-- ranking among the share classes round 1 left unmatched (e.g. a direct whose favourite
-- regular was taken by a better-fitting direct).
--
-- confidence: high   - NAV-confirmed, exact name, the only candidate or a mutual first choice
--             medium - NAV-confirmed but fuzzy name or round 2; or exact name, single
--                      candidate, too little shared history to confirm (closed early)
--             low    - name evidence only, with competing candidates or a fuzzy name
-- direct_lags_regular flags confirmed pairs where direct fell behind regular by more than
-- 0.5 % a year: impossible for true twins over long windows, so worth a look (review list).
with candidates as (
    select * from {{ ref('int_twin_candidates') }} where not nav_rejected
),

ranked_1 as (
    select
        *,
        row_number() over (
            partition by direct_code
            order by nav_confirmed desc, match_method, abs(start_log_ratio) nulls last,
                     share_tracking desc nulls last, regular_code
        ) as rank_for_direct,
        row_number() over (
            partition by regular_code
            order by nav_confirmed desc, match_method, abs(start_log_ratio) nulls last,
                     share_tracking desc nulls last, direct_code
        ) as rank_for_regular
    from candidates
),

round_1 as (
    select *, 1 as match_round
    from ranked_1
    where rank_for_direct = 1 and rank_for_regular = 1
),

ranked_2 as (
    select
        *,
        row_number() over (
            partition by direct_code
            order by nav_confirmed desc, match_method, abs(start_log_ratio) nulls last,
                     share_tracking desc nulls last, regular_code
        ) as rank_for_direct,
        row_number() over (
            partition by regular_code
            order by nav_confirmed desc, match_method, abs(start_log_ratio) nulls last,
                     share_tracking desc nulls last, direct_code
        ) as rank_for_regular
    from candidates
    where direct_code not in (select direct_code from round_1)
      and regular_code not in (select regular_code from round_1)
),

round_2 as (
    select *, 2 as match_round
    from ranked_2
    where rank_for_direct = 1 and rank_for_regular = 1
),

pairs as (
    select * exclude (rank_for_direct, rank_for_regular) from round_1
    union all by name
    select * exclude (rank_for_direct, rank_for_regular) from round_2
)

select
    p.direct_code,
    p.regular_code,
    d.fund_name,
    d.amc_name,
    d.category,
    d.option                                                    as direct_option,
    r.option                                                    as regular_option,
    p.match_method,
    p.match_round,
    p.n_candidates,
    p.nav_confirmed,
    p.n_common_days,
    p.share_tracking,
    p.start_log_ratio,
    p.drift_per_year,
    case
        when p.nav_confirmed and p.match_method = 'exact_name' and p.match_round = 1
            then 'high'
        when p.nav_confirmed then 'medium'
        when p.match_method = 'exact_name' and p.n_candidates = 1 then 'medium'
        else 'low'
    end                                                         as confidence,
    coalesce(p.nav_confirmed and p.n_common_days >= 200 and p.drift_per_year < -0.005, false)
                                                                as direct_lags_regular,
    greatest(d.first_nav_date, r.first_nav_date)                as twin_start,
    least(d.last_nav_date, r.last_nav_date)                     as twin_end
from pairs as p
join {{ ref('dim_scheme') }} as d on d.scheme_code = p.direct_code
join {{ ref('dim_scheme') }} as r on r.scheme_code = p.regular_code
