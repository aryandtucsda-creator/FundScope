-- [RL] Funds that stand in for other asset classes in the Risk Lab (DECISIONS 17 Dec:
-- mutual funds only, so gold, gilts, sectors and foreign markets are represented by
-- funds that hold them). One row per tagged scheme; the first matching rule in the
-- proxy_rules seed (by priority) decides the group. Rules match the fund's name without
-- its fund house, within the asset classes the rule lists.
--
-- is_representative marks one live growth share class per group, the series the Risk Lab
-- will use by default: the longest NAV history wins (ETFs count: a gold ETF from 2007
-- beats a gold FoF from 2011), then the most NAVs.
with schemes as (
    select s.*, e.fund_label
    from {{ ref('dim_scheme') }} as s
    join {{ ref('int_scheme_enriched') }} as e using (scheme_code)
    where s.n_navs > 0
),

rules as (
    select * from {{ ref('proxy_rules') }}
),

tagged as (
    select
        s.scheme_code,
        arg_min(r.proxy_group, r.priority)              as proxy_group,
        arg_min(r.asset_type, r.priority)               as asset_type
    from schemes as s
    join rules as r
        on  list_contains(string_split(r.asset_classes, '|'), s.asset_class)
        and regexp_matches(s.fund_label, r.pattern)
        and not regexp_matches(s.fund_label, coalesce(r.exclude_pattern, '^$'))
    group by s.scheme_code
)

select
    t.proxy_group,
    t.asset_type,
    s.scheme_code,
    s.fund_name,
    s.amc_name,
    s.category,
    s.vehicle,
    s.plan,
    s.option,
    s.status,
    s.first_nav_date,
    s.last_nav_date,
    coalesce(
        row_number() over (
            partition by t.proxy_group,
                (s.status = 'live' and (s.option in ('growth', 'unknown') or s.vehicle = 'etf'))
            order by s.first_nav_date, s.n_navs desc, s.scheme_code
        ) = 1
        and s.status = 'live' and (s.option in ('growth', 'unknown') or s.vehicle = 'etf'),
        false
    )                                                   as is_representative
from tagged as t
join schemes as s using (scheme_code)
