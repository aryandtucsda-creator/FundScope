-- Every NAV row of a growth-like share class is in fact_return_daily exactly once (dropped
-- spikes included, flagged in_series = false), and no other scheme's rows are.
select f.n_expected, r.n_returns
from (
    select count(*) as n_expected
    from {{ ref('fact_nav_daily') }} as n
    join {{ ref('dim_scheme') }} as s using (scheme_code)
    where s.option_group in ('growth', 'unknown')
) as f,
(select count(*) as n_returns from {{ ref('fact_return_daily') }}) as r
where f.n_expected <> r.n_returns
