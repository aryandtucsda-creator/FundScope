-- Every plausible (direct, regular) pair, with the NAV evidence used to pick twins.
-- int_twin_pairs chooses one regular per direct from these rows.
--
-- A pair is a candidate when both share classes have NAVs, belong to the same AMC and
-- have compatible options (growth with growth, IDCW with IDCW of the same or an unknown
-- frequency; payout/reinvest must agree unless one side is plain "idcw"):
--   exact_name  - same fund_key (P3's normalised fund name)
--   fuzzy_name  - only for directs with no exact candidate: same category, Jaro-Winkler
--                 name similarity >= twin_fuzzy_min_similarity, AMFI scheme codes at
--                 most twin_fuzzy_max_code_gap apart (twins are registered together), and
--                 the same series tokens (every number and Roman numeral in the name), so
--                 "FMP Series XXI-XI" never pairs with "Series XXI-XII" - their debt NAVs
--                 move too little for the NAV test alone to tell them apart
--
-- NAV evidence, over the first `twin_window_days` days both share classes published:
--   share_tracking  - share of days the two daily log returns differ by less than
--                     twin_tracking_tolerance (one portfolio => ~1.0; different => low)
--   start_log_ratio - ln(direct NAV / regular NAV) on the first shared day. Near 0 when
--                     the direct plan launched at the regular plan's NAV (Jan 2013).
--   drift_per_year  - how fast direct pulls ahead of regular: roughly the TER gap
-- nav_confirmed: enough shared days, and they track. nav_rejected: at least 5 shared days
-- and fewer than half track - the NAVs contradict the name, so the pair is never chosen.
with scheme as (
    select *
    from {{ ref('dim_scheme') }}
    where n_navs > 0 and vehicle <> 'etf'      -- an ETF is a single share class
),

direct as (select * from scheme where plan = 'direct'),
regular as (select * from scheme where plan = 'regular'),

compatible as (
    select
        d.scheme_code                                           as direct_code,
        r.scheme_code                                           as regular_code,
        d.fund_key = r.fund_key                                 as same_key,
        jaro_winkler_similarity(d.fund_key, r.fund_key)         as name_similarity,
        abs(d.scheme_code - r.scheme_code)                      as code_gap,
        d.category = r.category                                 as same_category,
        list_sort(regexp_extract_all(d.fund_key, '\b([0-9]+|[ivxlc]+)\b'))
            = list_sort(regexp_extract_all(r.fund_key, '\b([0-9]+|[ivxlc]+)\b'))
                                                                as same_series_tokens,
        greatest(d.first_nav_date, r.first_nav_date)            as overlap_start,
        least(d.last_nav_date, r.last_nav_date)                 as overlap_end
    from direct as d
    join regular as r
        on  d.amc_name = r.amc_name
        and d.option_group = r.option_group
        and (d.option = r.option or d.option = 'idcw' or r.option = 'idcw')
        and (d.idcw_frequency is null or r.idcw_frequency is null
             or d.idcw_frequency = r.idcw_frequency)
),

has_exact as (
    select distinct direct_code from compatible where same_key
),

candidates as (
    select *, 'exact_name' as match_method
    from compatible
    where same_key
    union all
    select *, 'fuzzy_name'
    from compatible
    where not same_key
      and direct_code not in (select direct_code from has_exact)
      and same_category
      and same_series_tokens
      and name_similarity >= {{ var('twin_fuzzy_min_similarity') }}
      and code_gap <= {{ var('twin_fuzzy_max_code_gap') }}
),

paired_navs as (
    select
        c.direct_code,
        c.regular_code,
        dn.nav_date,
        ln(dn.nav) - ln(rn.nav)                                 as log_ratio,
        ln(dn.nav) - lag(ln(dn.nav)) over w
            - (ln(rn.nav) - lag(ln(rn.nav)) over w)             as return_gap
    from candidates as c
    join {{ ref('fact_nav_daily') }} as dn
        on  dn.scheme_code = c.direct_code
        and dn.nav_date between c.overlap_start
            and least(c.overlap_end, c.overlap_start + {{ var('twin_window_days') }})
    join {{ ref('fact_nav_daily') }} as rn
        on rn.scheme_code = c.regular_code and rn.nav_date = dn.nav_date
    where c.overlap_end >= c.overlap_start
    window w as (partition by c.direct_code, c.regular_code order by dn.nav_date)
),

evidence as (
    select
        direct_code,
        regular_code,
        count(*)                                                as n_common_days,
        arg_min(log_ratio, nav_date)                            as start_log_ratio,
        avg((abs(return_gap) < {{ var('twin_tracking_tolerance') }})::int)
            filter (where return_gap is not null)               as share_tracking,
        (arg_max(log_ratio, nav_date) - arg_min(log_ratio, nav_date))
            / nullif(date_diff('day', min(nav_date), max(nav_date)) / 365.25, 0)
                                                                as drift_per_year
    from paired_navs
    group by direct_code, regular_code
)

select
    c.direct_code,
    c.regular_code,
    c.match_method,
    round(c.name_similarity, 4)                                 as name_similarity,
    c.code_gap,
    c.overlap_start,
    c.overlap_end,
    coalesce(e.n_common_days, 0)                                as n_common_days,
    e.start_log_ratio,
    e.share_tracking,
    e.drift_per_year,
    coalesce(
        e.n_common_days >= {{ var('twin_min_common_days') }}
        and e.share_tracking >= {{ var('twin_min_tracking_share') }},
        false
    )                                                           as nav_confirmed,
    coalesce(e.n_common_days >= 5 and e.share_tracking < 0.5, false)
                                                                as nav_rejected,
    count(*) over (partition by c.direct_code)                  as n_candidates
from candidates as c
left join evidence as e using (direct_code, regular_code)
