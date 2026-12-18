-- Review list: every day-on-day NAV move above the threshold, biggest first.
-- Usually a merger, a NAV reset (face value change), an IDCW payout on a small NAV, or a
-- typo in the source. P6 decides per case; nothing is deleted here.
select
    f.scheme_code,
    s.scheme_name,
    s.category,
    s.option_group,
    f.prev_nav_date,
    f.nav_date,
    f.gap_days,
    f.nav / (1 + f.nav_change)  as prev_nav,
    f.nav,
    f.nav_change
from {{ ref('fact_nav_daily') }} as f
join {{ ref('dim_scheme') }} as s using (scheme_code)
where f.is_large_move
order by abs(f.nav_change) desc
