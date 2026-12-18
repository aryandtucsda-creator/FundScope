-- One row per fund house (asset management company), with its last known name.
with schemes as (
    select * from {{ ref('dim_scheme') }}
)

select
    amc_name,
    count(*)                                        as n_schemes,
    count(*) filter (where status = 'live')         as n_live_schemes,
    min(first_nav_date)                             as first_nav_date,
    max(last_nav_date)                              as last_nav_date,
    bool_or(status = 'live')                        as is_live
from schemes
group by amc_name
