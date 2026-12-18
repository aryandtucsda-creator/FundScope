-- One row per canonical category (Large Cap, Gilt, Index Fund - Equity...), built from the
-- category_map seed. asset_class is 'Mixed' where a category spans several (index funds,
-- FoFs, "Other ETFs"); each scheme's own asset class is on dim_scheme.
with labels as (
    select
        category,
        max(asset_class)                                    as asset_class,
        max(vehicle)                                        as vehicle,
        count(*)                                            as n_amfi_labels,
        list(distinct era order by era)                     as label_eras
    from {{ ref('category_map') }}
    group by category
),

schemes as (
    select
        category,
        count(*)                                    as n_schemes,
        count(*) filter (where status = 'live')     as n_live_schemes
    from {{ ref('dim_scheme') }}
    group by category
)

select
    l.category,
    coalesce(l.asset_class, 'Mixed')                as asset_class,
    l.vehicle,
    l.vehicle = 'active'                            as is_active,
    l.n_amfi_labels,
    l.label_eras,
    coalesce(s.n_schemes, 0)                        as n_schemes,
    coalesce(s.n_live_schemes, 0)                   as n_live_schemes
from labels as l
left join schemes as s using (category)
