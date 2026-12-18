-- dim_scheme must hold exactly one row for every scheme in the P3 metadata.
select m.n_meta, d.n_dim
from (select count(*) as n_meta from {{ ref('stg_scheme_meta') }}) as m,
     (select count(*) as n_dim from {{ ref('dim_scheme') }}) as d
where m.n_meta <> d.n_dim
