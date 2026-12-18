-- Warn (not fail) if the release contains NAVs we had to drop. P2 found none; a future
-- release with some should be noticed, not silently filtered.
{{ config(severity = 'warn') }}
select scheme_code, nav_date, nav, nav_raw
from {{ ref('stg_nav') }}
where not is_valid
