-- Finding 2 and the P6 SIP mart are two independent builds of the same SIP: where a pair's
-- window has the same months as each plan's own trailing SIP in mart_sip_returns, both
-- legs must agree on value and XIRR. Returns the rows that disagree.
with legs as (
    select c.direct_code as scheme_code, c.window_months, c.end_month, c.first_buy_date,
           c.value_direct as value, c.xirr_direct as xirr
    from {{ ref('mart_regular_cost') }} as c
    where not c.is_full
    union all
    select c.regular_code, c.window_months, c.end_month, c.first_buy_date,
           c.value_regular, c.xirr_regular
    from {{ ref('mart_regular_cost') }} as c
    where not c.is_full
)

select l.*, s.value as sip_value, s.xirr as sip_xirr
from legs as l
join {{ ref('mart_sip_returns') }} as s
  on s.scheme_code = l.scheme_code
 and s.window_months = l.window_months
 and s.end_month::date = l.end_month::date
 and s.first_buy_date = l.first_buy_date
where abs(l.value / s.value - 1) > 1e-9 or abs(l.xirr - s.xirr) > 1e-7
