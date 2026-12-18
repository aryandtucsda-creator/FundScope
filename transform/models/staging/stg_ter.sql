-- Monthly TER per fund (not per scheme code: Regular and Direct sit side by side).
-- The tracker sometimes lists a fund twice in one month (388 rows, nearly always
-- identical); we keep one row per month and fund name and record how many there were.
with source as (
    select
        *,
        {{ name_key('scheme_name') }} as fund_key
    from {{ source('ter', 'ter_monthly') }}
)

select
    strptime(month, '%Y-%m')::date              as month_start,
    month,
    layout,
    trim(scheme_name)                           as fund_name,
    fund_key,
    nullif(trim(nsdl_scheme_code), '')          as nsdl_scheme_code,
    regular_base                                as regular_base_ter,
    regular_total                               as regular_total_ter,
    direct_base                                 as direct_base_ter,
    direct_total                                as direct_total_ter,
    as_of,
    "commit"                                    as source_commit,
    count(*) over (partition by month, fund_key) as n_source_rows
from source
where fund_key is not null
qualify row_number() over (
    partition by month, fund_key
    order by regular_total desc nulls last, direct_total desc nulls last, nsdl_scheme_code
) = 1
