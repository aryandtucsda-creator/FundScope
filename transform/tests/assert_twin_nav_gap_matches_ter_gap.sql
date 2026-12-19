-- Twins share one portfolio, so the only thing between their NAVs is the expense ratio:
-- over Apr 2023 - Mar 2026 the yearly NAV gap of active equity twins must match their
-- average TER gap (median difference 0.004 points on the Dec 2026 data). A median above
-- 0.05 points means twins or TERs are matched to the wrong schemes. Checked only when at
-- least 20 pairs have both numbers (not on the CI fixtures).
select median(abs(nav_gap_v1 - ter_gap_v1)) as median_abs_diff, count(*) as n_pairs
from {{ ref('dim_regular_cost_pair') }}
where asset_class = 'Equity' and vehicle = 'active' and ter_gap_v1 is not null
having count(*) >= 20 and median(abs(nav_gap_v1 - ter_gap_v1)) > 0.05
