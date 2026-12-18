-- Grain: one row per scheme per NAV date (valid NAVs only).
-- Also carries the previous NAV date and the day-on-day change, so large jumps (mergers,
-- NAV resets, data errors) are flagged once here and every later model can skip them.
-- Returns themselves are computed in P6.
with nav as (
    select scheme_code, nav_date, nav
    from {{ ref('stg_nav') }}
    where is_valid
)

select
    scheme_code,
    nav_date,
    nav,
    lag(nav_date) over w                                        as prev_nav_date,
    date_diff('day', lag(nav_date) over w, nav_date)            as gap_days,
    nav / lag(nav) over w - 1                                   as nav_change,
    coalesce(abs(nav / lag(nav) over w - 1) > {{ var('large_move_threshold') }}, false)
                                                                as is_large_move
from nav
window w as (partition by scheme_code order by nav_date)
