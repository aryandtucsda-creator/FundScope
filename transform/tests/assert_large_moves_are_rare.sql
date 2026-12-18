-- A handful of big jumps is normal (mergers, NAV resets: ~2,700 of 37.5 M rows).
-- If they exceed `large_move_max_share` of all rows, the release itself is probably broken.
select n_large, n_rows
from (
    select
        count(*) filter (where is_large_move) as n_large,
        count(*)                              as n_rows
    from {{ ref('fact_nav_daily') }}
)
where n_large > {{ var('large_move_max_share') }} * n_rows
