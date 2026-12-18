-- Guards against a broken release or a matching regression: at least 90 % of live,
-- non-ETF direct plans must have a regular twin (P5: 97.5 %). Skipped below 50 such plans
-- (the CI fixtures).
with direct as (
    select d.scheme_code, p.direct_code is not null as matched
    from {{ ref('dim_scheme') }} as d
    left join {{ ref('int_twin_pairs') }} as p on p.direct_code = d.scheme_code
    where d.plan = 'direct' and d.status = 'live' and d.vehicle <> 'etf'
)
select count(*) filter (where matched) as matched, count(*) as live_direct
from direct
having count(*) >= 50 and count(*) filter (where matched) < 0.9 * count(*)
