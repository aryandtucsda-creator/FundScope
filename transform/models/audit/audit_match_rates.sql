-- P5 match rates and P6 return coverage in one table; `fundscope build` prints it after
-- the row counts.
-- share = matched / eligible. Each line says what "eligible" means.
with dim as (
    select * from {{ ref('dim_scheme') }}
),

twins as (
    select * from {{ ref('int_twin_pairs') }}
),

direct as (
    select d.status, d.vehicle, t.direct_code is not null as matched,
           coalesce(t.nav_confirmed, false) as confirmed
    from dim as d
    left join twins as t on t.direct_code = d.scheme_code
    where d.plan = 'direct' and d.n_navs > 0 and d.vehicle <> 'etf'
),

regular_since_2013 as (
    select d.status, t.regular_code is not null as matched
    from dim as d
    left join twins as t on t.regular_code = d.scheme_code
    where d.plan = 'regular' and d.n_navs > 0 and d.vehicle <> 'etf'
      and d.last_nav_date >= date '2013-01-01'
),

ter_rows as (
    select f.month_start >= date '2026-01-01' as recent, l.fund_key is not null as matched
    from {{ ref('fact_ter_monthly') }} as f
    left join {{ ref('int_ter_fund_links') }} as l on l.ter_fund_key = f.fund_key
),

bench as (
    select * from {{ ref('int_benchmark_map') }}
),

legacy as (
    select * from {{ ref('int_scheme_enriched') }} where amfi_category = 'Equity - Legacy Growth'
),

basis as (
    select * from {{ ref('dim_return_basis') }}
),

steps as (
    select anomaly from {{ ref('fact_return_daily') }} where log_return is not null or not in_series
)

select 'twins' as area, 'direct plans, live (non-ETF)' as measure,
       count(*) filter (where matched) as matched, count(*) as eligible
from direct where status = 'live'
union all
select 'twins', 'direct plans, closed', count(*) filter (where matched), count(*)
from direct where status = 'closed'
union all
select 'twins', 'direct plans with a NAV-confirmed twin, all',
       count(*) filter (where confirmed), count(*)
from direct
union all
select 'twins', 'regular plans alive after 2013 with a direct twin, live',
       count(*) filter (where matched), count(*)
from regular_since_2013 where status = 'live'
union all
select 'ter', 'TER fund-months matched to a fund, 2023-25', count(*) filter (where matched),
       count(*)
from ter_rows where not recent
union all
select 'ter', 'TER fund-months matched to a fund, 2026', count(*) filter (where matched),
       count(*)
from ter_rows where recent
union all
select 'benchmark', 'active equity share classes with a benchmark',
       count(*) filter (where is_covered), count(*)
from bench
union all
select 'benchmark', '... of which by category or sector index (not the Nifty 500 fallback)',
       count(*) filter (where basis in ('category', 'theme')), count(*) filter (where is_covered)
from bench
union all
select 'category', 'legacy "Growth" equity funds given a category from their name',
       count(*) filter (where category_source = 'inferred_from_name'), count(*)
from legacy
union all
select 'returns', 'growth-like share classes whose returns are a total return',
       count(*) filter (where is_total_return), count(*)
from basis
union all
select 'returns', 'unknown-option classes checked against a growth sibling',
       count(*) filter (where sibling_code is not null), count(*) filter (where option_group = 'unknown')
from basis
union all
select 'returns', 'NAV steps fixed by screening (dropped, rebased or zeroed)',
       count(*) filter (where anomaly in ('bad_nav', 'rebase', 'equity_outlier')), count(*)
from steps
