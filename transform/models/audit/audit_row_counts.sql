-- Row counts at every layer, so a drop anywhere is visible (BLUEPRINT §7).
-- `fundscope build` prints this table at the end of every run.
{% set layers = [
    ('1 source',  'nav_archive.nav',        source('nav_archive', 'nav'),         'scheme_code'),
    ('1 source',  'nav_archive.schemes',    source('nav_archive', 'schemes'),     'scheme_code'),
    ('1 source',  'nav_archive.securities', source('nav_archive', 'securities'),  'scheme_code'),
    ('1 source',  'amfi_daily.snapshots',   source('amfi_daily', 'snapshots'),    'scheme_code'),
    ('1 source',  'ter.ter_monthly',        source('ter', 'ter_monthly'),         'null'),
    ('1 source',  'interim.scheme_meta',    source('interim', 'scheme_meta'),     'scheme_code'),
    ('2 staging', 'stg_nav',                ref('stg_nav'),                       'scheme_code'),
    ('2 staging', 'stg_amfi_daily',         ref('stg_amfi_daily'),                'scheme_code'),
    ('2 staging', 'stg_ter',                ref('stg_ter'),                       'null'),
    ('2 staging', 'stg_scheme_meta',        ref('stg_scheme_meta'),               'scheme_code'),
    ('3 core',    'dim_date',               ref('dim_date'),                      'null'),
    ('3 core',    'dim_amc',                ref('dim_amc'),                       'null'),
    ('3 core',    'dim_category',           ref('dim_category'),                  'null'),
    ('3 core',    'dim_scheme',             ref('dim_scheme'),                    'scheme_code'),
    ('3 core',    'fact_nav_daily',         ref('fact_nav_daily'),                'scheme_code'),
    ('3 core',    'fact_ter_monthly',       ref('fact_ter_monthly'),              'null'),
] %}

{% for layer, name, relation, scheme_col in layers %}
select
    '{{ layer }}'                                   as layer,
    '{{ name }}'                                    as model,
    count(*)                                        as n_rows,
    count(distinct {{ scheme_col }})                as n_schemes,
    current_timestamp                               as counted_at
from {{ relation }}
{% if not loop.last %}union all{% endif %}
{% endfor %}
order by layer, model
