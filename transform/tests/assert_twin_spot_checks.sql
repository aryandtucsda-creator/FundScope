-- Every hand-checked pair in the twin_spot_checks seed must come out of matching exactly.
-- Pairs whose direct plan is not in the warehouse (e.g. the CI fixture data) are skipped.
select
    s.direct_code,
    s.regular_code                                  as expected_regular_code,
    p.regular_code                                  as matched_regular_code,
    s.fund_name
from {{ ref('twin_spot_checks') }} as s
join {{ ref('dim_scheme') }} as d on d.scheme_code = s.direct_code
left join {{ ref('int_twin_pairs') }} as p on p.direct_code = s.direct_code
where p.regular_code is distinct from s.regular_code
