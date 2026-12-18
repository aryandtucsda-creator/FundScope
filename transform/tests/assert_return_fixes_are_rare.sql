-- Screening should touch a few hundred NAV steps out of ~16 M (bad_nav, rebase,
-- equity_outlier). Many more means a rule misfires or the release is broken.
select n_fixed, n_rows
from (
    select
        count(*) filter (where anomaly in ('bad_nav', 'rebase', 'equity_outlier')) as n_fixed,
        count(*)                                                                    as n_rows
    from {{ ref('fact_return_daily') }}
)
where n_fixed > {{ var('large_move_max_share') }} * n_rows
