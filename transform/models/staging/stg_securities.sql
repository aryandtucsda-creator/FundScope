-- ISIN -> scheme code, with ISINs repaired and shape-checked.
select
    {{ clean_isin('isin') }}                    as isin,
    isin                                        as isin_raw,
    scheme_code,
    case type
        when 0 then 'growth_or_payout'
        when 1 then 'idcw_reinvest'
    end                                         as isin_role,
    {{ clean_isin('isin') }} is not null        as is_valid_isin
from {{ source('nav_archive', 'securities') }}
