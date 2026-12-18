-- AMFI's raw daily report rows (sampled days only). This is where the source's dirty
-- values live: NAV text like "N.A." or "#DIV/0!", and broken ISINs. Cleaned columns sit
-- next to the originals so every repair can be audited.
select
    snapshot_date,
    scheme_code,
    nullif(trim(scheme_name), '')                       as scheme_name,
    nullif(trim(plan), '')                              as plan,
    nullif(trim(option), '')                            as option,
    {{ clean_isin('isin_growth_payout') }}              as isin_growth_payout,
    {{ clean_isin('isin_reinvest') }}                   as isin_reinvest,
    isin_growth_payout                                  as isin_growth_payout_raw,
    isin_reinvest                                       as isin_reinvest_raw,
    {{ clean_nav_text('nav') }}                         as nav,
    nav                                                 as nav_raw,
    try_strptime(trim(nav_date), '%d-%b-%Y')::date      as nav_date,
    nullif(trim(amc), '')                               as amc_name,
    nullif(trim(structure), '')                         as structure,
    trim(section)                                       as section,
    line_no
from {{ source('amfi_daily', 'snapshots') }}
