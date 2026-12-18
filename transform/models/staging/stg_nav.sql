-- One row per scheme per NAV date, typed and cleaned. Bad rows are kept and flagged
-- (is_valid = false), so the row count still matches the source; fact_nav_daily drops them.
with source as (
    select * from {{ source('nav_archive', 'nav') }}
)

select
    scheme_code,
    try_cast(date as date)                              as nav_date,
    coalesce(nav, {{ clean_nav_text('nav_raw') }})      as nav,
    nav_raw,
    coalesce(
        coalesce(nav, {{ clean_nav_text('nav_raw') }}) > 0
        and try_cast(date as date) is not null
        and scheme_code is not null,
        false
    )                                                   as is_valid
from source
