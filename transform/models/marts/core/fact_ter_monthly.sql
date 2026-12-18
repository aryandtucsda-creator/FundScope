-- Grain: one row per fund per month (TER is published per fund, Regular and Direct side
-- by side). P5 links fund_key to scheme codes. Compare totals only within one layout:
-- from Apr 2026 (layout v2) "total" includes costs that v1 left out.
select
    month_start,
    month,
    layout,
    fund_name,
    fund_key,
    nsdl_scheme_code,
    regular_base_ter,
    regular_total_ter,
    direct_base_ter,
    direct_total_ter,
    regular_total_ter - direct_total_ter                        as regular_minus_direct_ter,
    -- SEBI's cap applies to the total in v1 but only to the base expense ratio in v2
    -- (v2's total adds brokerage, transaction costs and levies, which can spike for small
    -- or new funds). Outside 0-3 % on the capped figure means a data error.
    case layout
        when 'v1' then not (regular_total_ter between 0 and 3 and direct_total_ter between 0 and 3)
        else not (regular_base_ter between 0 and 3 and direct_base_ter between 0 and 3)
    end                                                         as is_out_of_range,
    n_source_rows,
    as_of,
    source_commit
from {{ ref('stg_ter') }}
