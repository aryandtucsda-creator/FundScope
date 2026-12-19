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
    ('4 interm',  'int_scheme_enriched',    ref('int_scheme_enriched'),           'scheme_code'),
    ('4 interm',  'int_twin_candidates',    ref('int_twin_candidates'),           'direct_code'),
    ('4 interm',  'int_twin_pairs',         ref('int_twin_pairs'),                'direct_code'),
    ('4 interm',  'int_ter_fund_links',     ref('int_ter_fund_links'),            'null'),
    ('4 interm',  'int_ter_matched',        ref('int_ter_matched'),               'scheme_code'),
    ('4 interm',  'int_benchmark_funds',    ref('int_benchmark_funds'),           'direct_code'),
    ('4 interm',  'int_benchmark_map',      ref('int_benchmark_map'),             'scheme_code'),
    ('4 interm',  'int_proxy_assets',       ref('int_proxy_assets'),              'scheme_code'),
    ('5 returns', 'fact_return_daily',      ref('fact_return_daily'),             'scheme_code'),
    ('5 returns', 'dim_return_basis',       ref('dim_return_basis'),              'scheme_code'),
    ('5 returns', 'fact_nav_monthly',       ref('fact_nav_monthly'),              'scheme_code'),
    ('5 returns', 'mart_rolling_returns',   ref('mart_rolling_returns'),          'scheme_code'),
    ('5 returns', 'fact_sip_cashflows',     ref('fact_sip_cashflows'),            'scheme_code'),
    ('5 returns', 'mart_sip_returns',       ref('mart_sip_returns'),              'scheme_code'),
    ('6 findings', 'fact_active_vs_passive', ref('fact_active_vs_passive'),       'scheme_code'),
    ('6 findings', 'mart_active_vs_passive', ref('mart_active_vs_passive'),       'null'),
    ('6 findings', 'dim_regular_cost_pair',  ref('dim_regular_cost_pair'),        'direct_code'),
    ('6 findings', 'fact_regular_cost_cashflows', ref('fact_regular_cost_cashflows'), 'direct_code'),
    ('6 findings', 'mart_regular_cost',      ref('mart_regular_cost'),            'direct_code'),
    ('6 findings', 'mart_regular_cost_by_category', ref('mart_regular_cost_by_category'), 'null'),
    ('6 findings', 'fact_ter_vs_returns',    ref('fact_ter_vs_returns'),          'scheme_code'),
    ('6 findings', 'mart_ter_vs_returns',    ref('mart_ter_vs_returns'),          'null'),
    ('6 findings', 'mart_headlines',         ref('mart_headlines'),               'null'),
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
