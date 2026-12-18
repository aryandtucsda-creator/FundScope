-- The total-return index is the published NAV itself until the first screened artefact:
-- for share classes with no dropped spike, rebase or outlier, adj_nav must equal nav.
with fixed as (
    select distinct scheme_code
    from {{ ref('fact_return_daily') }}
    where anomaly in ('bad_nav', 'rebase', 'equity_outlier')
)

select scheme_code, nav_date, nav, adj_nav
from {{ ref('fact_return_daily') }}
where scheme_code not in (select scheme_code from fixed)
  and abs(adj_nav / nav - 1) > 1e-9
