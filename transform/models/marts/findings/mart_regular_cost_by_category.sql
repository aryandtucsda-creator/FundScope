-- Finding 2 summary: the typical rupee cost of the regular plan, by asset class, vehicle
-- and category, for SIPs that run up to the last month with prices (live pairs), so every
-- row in a window covers the same calendar months and the same amount invested.
--   sip_window  '36' / '60' / '120' months (regular_cost_window_months), or 'since_2013':
--               every month since direct plans began (`direct_plans_start`), for pairs
--               whose full run starts then.
-- Medians, because a few funds with extreme returns would pull a mean around. gap_share
-- is the gap as a share of the direct plan's value; xirr_gap is the yearly return lost.
-- category 'All' pools the categories of an asset class and vehicle.
with last_month as (
    select max(month_start) as month_start
    from {{ ref('fact_nav_monthly') }}
    where has_month_end_price
),

live as (
    select
        c.*,
        case when not c.is_full then c.window_months::varchar
             when c.first_buy_date < date '{{ var("direct_plans_start") }}' + interval 1 month
             then 'since_2013' end                                        as sip_window
    from {{ ref('mart_regular_cost') }} as c
    where c.end_month = (select month_start from last_month)
),

tagged as (
    select asset_class, vehicle, effective_category, sip_window, instalments, invested,
           gap_rupees, gap_share, xirr_gap
    from live
    where sip_window is not null
    union all
    select asset_class, vehicle, 'All', sip_window, instalments, invested, gap_rupees,
           gap_share, xirr_gap
    from live
    where sip_window is not null
)

select
    asset_class,
    vehicle,
    coalesce(effective_category, 'Unknown')                    as effective_category,
    sip_window,
    count(*)                                                   as n_pairs,
    median(instalments)                                        as instalments,
    median(invested)                                           as invested,
    median(gap_rupees)                                         as median_gap_rupees,
    quantile_cont(gap_rupees, 0.25)                            as p25_gap_rupees,
    quantile_cont(gap_rupees, 0.75)                            as p75_gap_rupees,
    median(gap_share)                                          as median_gap_share,
    median(xirr_gap)                                           as median_xirr_gap,
    count(*) filter (where gap_rupees > 0) / count(*)          as share_direct_ahead
from tagged
group by all
