-- Benchmark for every active equity scheme (each share class), BLUEPRINT §5.
-- The benchmark is an index fund an investor could have bought instead (DECISIONS,
-- 16 Dec 2026): rank-1 fund of the chosen index in int_benchmark_funds.
--
-- Rules come from the benchmark_rules seed, matched on effective_category (so legacy
-- "Growth" funds use their inferred category) and, for Sectoral/Thematic funds, a theme
-- pattern on the fund's name without its fund house. The lowest priority wins among rules
-- whose index has a fund. basis:
--   category              - the category's own index (Large Cap -> Nifty 50 ...)
--   theme                 - a sector index (banking -> Nifty Financial Services ...)
--   broad_market_fallback - a theme with no sector index fund: Nifty 500
--   not_covered           - international funds (no Indian index fits), equity categories
--                           with no rule, and legacy funds whose size could not be inferred
-- benchmark_start is the first day the benchmark has a NAV: comparisons before it are
-- impossible, which matters because most index funds only launched from 2019.
with schemes as (
    select s.scheme_code, s.plan, s.category, e.effective_category, e.category_source,
           e.fund_label
    from {{ ref('dim_scheme') }} as s
    join {{ ref('int_scheme_enriched') }} as e using (scheme_code)
    where s.vehicle = 'active' and s.asset_class = 'Equity' and s.n_navs > 0
),

primary_fund as (
    select * from {{ ref('int_benchmark_funds') }} where benchmark_rank = 1
),

rules as (
    select r.*, f.direct_code, f.regular_code, f.first_nav_date, f.regular_first_nav_date
    from {{ ref('benchmark_rules') }} as r
    left join primary_fund as f using (index_name)
    where r.index_name is null or f.direct_code is not null
),

chosen as (
    select
        s.scheme_code,
        arg_min_null(r.index_name, r.priority)               as index_name,
        arg_min_null(r.theme, r.priority)                    as theme,
        min(r.priority)                                 as rule_priority
    from schemes as s
    join rules as r
        on  r.category = s.effective_category
        and (r.theme_pattern is null or regexp_matches(s.fund_label, r.theme_pattern))
    group by s.scheme_code
)

select
    s.scheme_code,
    s.plan,
    s.effective_category,
    s.category_source,
    c.theme,
    c.index_name,
    f.direct_code                                       as benchmark_direct_code,
    f.regular_code                                      as benchmark_regular_code,
    f.fund_name                                         as benchmark_fund_name,
    f.first_nav_date                                    as benchmark_start,
    f.regular_first_nav_date                            as benchmark_regular_start,
    case
        when c.index_name is null then 'not_covered'
        when s.effective_category = 'Sectoral/Thematic' and c.rule_priority = 9
            then 'broad_market_fallback'
        when s.effective_category = 'Sectoral/Thematic' then 'theme'
        else 'category'
    end                                                 as basis,
    c.index_name is not null                            as is_covered
from schemes as s
left join chosen as c using (scheme_code)
left join primary_fund as f using (index_name)
