-- Scheme list as the NAV archive has it (626 of these never report a NAV).
select
    scheme_code,
    nullif(trim(scheme_name), '') as scheme_name
from {{ source('nav_archive', 'schemes') }}
