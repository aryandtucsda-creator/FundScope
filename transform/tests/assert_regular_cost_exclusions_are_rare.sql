-- Finding 2 drops twin pairs whose direct plan trails the regular plan over their whole
-- shared life (dim_regular_cost_pair.excluded_reason). That must stay rare - 13 of 5,497
-- pairs on the Dec 2026 data. Many more would mean the twin matching broke.
select count(*) filter (where not is_included) as n_excluded, count(*) as n_pairs
from {{ ref('dim_regular_cost_pair') }}
having count(*) filter (where not is_included) > 0.01 * count(*)
