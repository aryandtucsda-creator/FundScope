-- One row per scheme (every share class: direct/regular x growth/IDCW...), with its LAST
-- KNOWN name, AMC and category (SCD Type 1). AMFI rewrites old reports with current names,
-- so there is no reliable history to keep as Type 2 (see DECISIONS, 17 Dec 2026).
--
-- status: live   = NAV within `live_within_days` of the newest NAV in the data
--         closed = NAVs stopped earlier (matured, wound up or merged; P5 tells these apart)
--         no_nav = listed by AMFI but never published a NAV
with meta as (
    select * from {{ ref('stg_scheme_meta') }}
),

latest as (
    select max(last_nav_date) as newest_nav_date from meta
)

select
    m.scheme_code,
    m.scheme_name,
    m.fund_name,
    m.fund_key,
    m.amc_name,
    m.category,
    m.asset_class,
    m.vehicle,
    m.plan,
    m.option,
    m.option_group,
    m.idcw_frequency,
    m.structure,
    m.legacy_class,
    m.isin_growth_payout,
    m.isin_reinvest,
    m.first_nav_date,
    m.last_nav_date,
    m.n_navs,
    m.n_share_classes,
    round(date_diff('day', m.first_nav_date, m.last_nav_date) / 365.25, 2) as years_of_navs,
    case
        when m.n_navs = 0 then 'no_nav'
        when m.last_nav_date >= l.newest_nav_date - {{ var('live_within_days') }} then 'live'
        else 'closed'
    end                                                                     as status,
    m.amfi_section,
    m.label_era,
    m.n_labels,
    m.plan_source,
    m.option_source,
    m.first_seen_in_amfi,
    m.last_seen_in_amfi
from meta as m
cross join latest as l
