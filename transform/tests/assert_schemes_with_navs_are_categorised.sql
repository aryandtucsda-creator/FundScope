-- P3's promise: every scheme that has NAVs has an AMC, a category and a plan.
select scheme_code, scheme_name, amc_name, category, plan
from {{ ref('dim_scheme') }}
where n_navs > 0
  and (amc_name is null or category is null or plan is null)
