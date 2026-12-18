-- Expense ratio per scheme code and month: each fund-level TER row (int_ter_fund_links)
-- spread to the share classes of that fund that had NAVs in the month. Direct plans get
-- the Direct column, regular plans the Regular column. Grain: month x scheme.
-- If two TER names land on one fund in a month (old and new name listed side by side
-- during a rename), the row under the fund's current name wins.
-- Compare ter_total only within one layout (v1 to Mar 2026, v2 from Apr 2026).
with ter as (
    select * from {{ ref('fact_ter_monthly') }}
),

links as (
    select * from {{ ref('int_ter_fund_links') }} where fund_key is not null
),

scheme as (
    select * from {{ ref('dim_scheme') }} where n_navs > 0
)

select
    t.month_start,
    s.scheme_code,
    s.plan,
    s.amc_name,
    s.fund_key,
    t.layout,
    case s.plan when 'direct' then t.direct_total_ter else t.regular_total_ter end
                                                            as ter_total,
    case s.plan when 'direct' then t.direct_base_ter else t.regular_base_ter end
                                                            as ter_base,
    t.regular_minus_direct_ter,
    t.is_out_of_range,
    t.fund_key                                              as ter_fund_key,
    l.match_method
from ter as t
join links as l on l.ter_fund_key = t.fund_key
join scheme as s
    on  s.amc_name = l.amc_name
    and s.fund_key = l.fund_key
    and s.first_nav_date <= last_day(t.month_start)
    and s.last_nav_date >= t.month_start
qualify row_number() over (
    partition by t.month_start, s.scheme_code
    order by (t.fund_key = s.fund_key) desc, l.match_method, t.fund_key
) = 1
