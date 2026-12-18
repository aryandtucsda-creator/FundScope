-- No valid NAV may be lost between staging and the fact table (and none invented).
select v.n_valid, f.n_fact
from (select count(*) as n_valid from {{ ref('stg_nav') }} where is_valid) as v,
     (select count(*) as n_fact from {{ ref('fact_nav_daily') }}) as f
where v.n_valid <> f.n_fact
