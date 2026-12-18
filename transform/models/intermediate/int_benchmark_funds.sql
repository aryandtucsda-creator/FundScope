-- Index funds that can stand in for each market index in the index_catalog seed, ranked.
-- benchmark_rank 1 is the one findings use: live first, then the longest history (launch
-- year of the fund, counting its regular plan, which predates Jan 2013 for old funds), then
-- the lowest current direct TER, then the most NAVs. Only direct
-- growth share classes qualify; regular_code is that fund's regular twin, for comparisons
-- of regular plans and for windows before direct plans existed (Jan 2013).
with catalog as (
    select * from {{ ref('index_catalog') }}
),

index_funds as (
    select *
    from {{ ref('dim_scheme') }}
    where vehicle = 'index' and plan = 'direct' and option = 'growth' and n_navs > 0
),

latest_ter as (
    select scheme_code, arg_max(ter_total, month_start) as direct_ter_latest
    from {{ ref('int_ter_matched') }}
    group by scheme_code
),

matches as (
    select
        c.index_name,
        f.scheme_code                                   as direct_code,
        f.fund_name,
        f.amc_name,
        f.status,
        f.first_nav_date,
        f.last_nav_date,
        f.n_navs,
        t.direct_ter_latest
    from catalog as c
    join index_funds as f
        on  regexp_matches(f.fund_key, c.include_pattern)
        and not regexp_matches(f.fund_key, coalesce(c.exclude_pattern, '^$'))
    left join latest_ter as t using (scheme_code)
)

select
    m.*,
    p.regular_code,
    r.first_nav_date                                    as regular_first_nav_date,
    row_number() over (
        partition by m.index_name
        order by (m.status = 'live') desc,
                 year(least(m.first_nav_date, coalesce(r.first_nav_date, m.first_nav_date))),
                 m.direct_ter_latest nulls last,
                 m.n_navs desc, m.direct_code
    )                                                   as benchmark_rank
from matches as m
left join {{ ref('int_twin_pairs') }} as p on p.direct_code = m.direct_code
left join {{ ref('dim_scheme') }} as r on r.scheme_code = p.regular_code
