-- Links each fund name in the TER history to a fund in dim_scheme (AMC + fund_key).
--
-- The TER source has no AMFI scheme code and keeps a fund's name *as it was that month*,
-- while dim_scheme holds each fund's *last known* name. So a fund renamed in 2025 appears
-- under its old name in 2023-25 TER rows. We rebuild each fund's chain of names first:
--   nsdl_code     - from Apr 2026 the source carries NSDL's scheme code: names sharing a
--                   code are one fund (this catches SEBI's July 2026 wave of renames)
--   name_and_ter  - an old name stops and a new one starts within the window
--                   [old last month - 3, old last month + 1], same first word (fund house),
--                   name similarity >= ter_rename_min_similarity, TERs within
--                   ter_rename_max_ter_change points, and the old name matches no
--                   dim_scheme fund on its own. One-to-one, best similarity first.
-- then match the name, or failing that the newest name in its chain, to dim_scheme:
--   exact (same fund_key) > renamed (chain's newest key) > loose (loose_key, unique) >
--   renamed_loose. Unmatched names stay, with fund_key null, so the match rate is visible.
with ter as (
    select
        month_start,
        fund_key,
        fund_name,
        {{ loose_key('fund_name') }}                     as loose_key,
        nsdl_scheme_code,
        regular_total_ter,
        direct_total_ter
    from {{ ref('fact_ter_monthly') }}
),

span as (
    select
        fund_key,
        arg_max(fund_name, month_start)                 as ter_fund_name,
        arg_max(loose_key, month_start)                 as loose_key,
        min(month_start)                                as first_month,
        max(month_start)                                as last_month,
        arg_max(regular_total_ter, month_start)         as last_regular_ter,
        arg_max(direct_total_ter, month_start)          as last_direct_ter,
        arg_min(regular_total_ter, month_start)         as first_regular_ter,
        arg_min(direct_total_ter, month_start)          as first_direct_ter,
        bool_or(nsdl_scheme_code is not null)           as has_nsdl_code
    from ter
    group by fund_key
),

dim_funds as (
    select
        amc_name,
        fund_key,
        any_value({{ loose_key('fund_name') }})         as loose_key
    from {{ ref('dim_scheme') }}
    where n_navs > 0
    group by amc_name, fund_key
),

loose_unique as (
    select loose_key, any_value(amc_name) as amc_name, any_value(fund_key) as fund_key
    from dim_funds
    where loose_key is not null
    group by loose_key
    having count(*) = 1
),

nsdl_latest as (
    select nsdl_scheme_code, arg_max(fund_key, month_start) as newest_key
    from ter
    where nsdl_scheme_code is not null
    group by nsdl_scheme_code
),

nsdl_links as (
    select distinct t.fund_key as old_key, n.newest_key as new_key, 'nsdl_code' as how
    from ter as t
    join nsdl_latest as n using (nsdl_scheme_code)
    where t.fund_key <> n.newest_key
      and split_part(t.fund_key, ' ', 1) = split_part(n.newest_key, ' ', 1)
),

name_links as (
    select old_key, new_key, 'name_and_ter' as how
    from (
        select
            o.fund_key as old_key,
            n.fund_key as new_key,
            row_number() over (
                partition by o.fund_key
                order by jaro_winkler_similarity(o.loose_key, n.loose_key) desc, n.fund_key
            ) as rank_old,
            row_number() over (
                partition by n.fund_key
                order by jaro_winkler_similarity(o.loose_key, n.loose_key) desc, o.fund_key
            ) as rank_new
        from span as o
        join span as n
            on  n.last_month > o.last_month
            and n.first_month between o.last_month - interval 3 month
                                  and o.last_month + interval 1 month
            and split_part(o.loose_key, ' ', 1) = split_part(n.loose_key, ' ', 1)
            and abs(o.last_regular_ter - n.first_regular_ter) <= {{ var('ter_rename_max_ter_change') }}
            and abs(o.last_direct_ter - n.first_direct_ter) <= {{ var('ter_rename_max_ter_change') }}
        where jaro_winkler_similarity(o.loose_key, n.loose_key) >= {{ var('ter_rename_min_similarity') }}
          and not o.has_nsdl_code
          and not exists (select 1 from dim_funds as f where f.fund_key = o.fund_key)
          and not exists (select 1 from loose_unique as u where u.loose_key = o.loose_key)
    )
    where rank_old = 1 and rank_new = 1
),

links as (
    select * from nsdl_links
    union all
    select * from name_links where old_key not in (select old_key from nsdl_links)
),

-- follow each name to the newest name in its chain (renames can repeat)
chain as (
    with recursive walk(fund_key, current_key, how, depth) as (
        select fund_key, fund_key, null::varchar, 0 from span
        union all
        select w.fund_key, l.new_key, coalesce(w.how, l.how), w.depth + 1
        from walk as w
        join links as l on l.old_key = w.current_key
        where w.depth < 10
    )
    select
        fund_key,
        arg_max(current_key, depth)                     as newest_ter_key,
        max(depth)                                      as n_renames,
        arg_max(how, depth)                             as rename_method
    from walk
    group by fund_key
)

select
    s.fund_key                                          as ter_fund_key,
    s.ter_fund_name,
    s.first_month,
    s.last_month,
    c.newest_ter_key,
    c.n_renames,
    c.rename_method,
    coalesce(e1.amc_name, e2.amc_name, l1.amc_name, l2.amc_name)    as amc_name,
    coalesce(e1.fund_key, e2.fund_key, l1.fund_key, l2.fund_key)    as fund_key,
    case
        when e1.fund_key is not null then 'exact'
        when e2.fund_key is not null then 'renamed'
        when l1.fund_key is not null then 'loose'
        when l2.fund_key is not null then 'renamed_loose'
    end                                                 as match_method
from span as s
join chain as c using (fund_key)
left join (select fund_key, any_value(amc_name) as amc_name from dim_funds group by fund_key
           having count(*) = 1) as e1
    on e1.fund_key = s.fund_key
left join (select fund_key, any_value(amc_name) as amc_name from dim_funds group by fund_key
           having count(*) = 1) as e2
    on e2.fund_key = c.newest_ter_key and c.n_renames > 0
left join loose_unique as l1 on l1.loose_key = s.loose_key
left join span as newest on newest.fund_key = c.newest_ter_key
left join loose_unique as l2 on l2.loose_key = newest.loose_key and c.n_renames > 0
