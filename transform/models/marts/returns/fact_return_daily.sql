-- Grain: one row per growth-like share class per NAV date (P6, the returns engine).
--
-- Growth-like = option_group growth or unknown. IDCW and bonus classes are left out: their
-- NAV falls on every payout, so NAV-to-NAV is a price return, not what an investor earned.
-- Findings use growth classes (DECISIONS, 18 Dec 2026); `int_return_basis` flags the
-- unknown-option classes that look like they pay out.
--
-- Large NAV moves (fact_nav_daily.is_large_move) are mostly REAL: the 30 Jan 2026 silver
-- crash, the May 2009 election rally, DHFL write-downs, segregated-portfolio recoveries.
-- They stay in returns. Three kinds are artefacts and are screened out, in this order:
--   bad_nav        a one-day spike that reverses at the next NAV (25 -> 73 -> 25): the
--                  spiked NAV is dropped (in_series = false); the next return spans it
--   rebase         NAV multiplied or divided by a power of ten (16 -> 1,600 for a liquid
--                  fund's face-value change; an ETF's 1:10 unit split): the power of ten
--                  is taken out and the rest of that day's move is kept
--   equity_outlier an Indian equity or hybrid fund that moved over 20 % AND more than
--                  `return_outlier_excess` (sector funds and ETFs: `..._sector`) away from
--                  the equity market over the same span (UTI Large & Mid Cap halving on
--                  5 Jun 2009; institutional plans reset to 10.0000 on 1 Apr 2010): that
--                  step's return is set to 0. A fund that stays still while the market
--                  jumps (arbitrage funds on 18 May 2009) is not an outlier.
-- `after_gap` (previous NAV over 30 days earlier, move above 20 %) is only a label: the
-- return is real, it just covers a long stretch.
--
-- The market is a chained index of the daily median return of open-ended active equity
-- growth classes, so a fund's move over any span (a weekend, a 7-day gap) is compared with
-- the market's move over exactly that span.
--
-- adj_nav: a total-return index that starts at the first NAV and compounds the screened
-- log returns. It equals the published NAV until the first rebase or outlier; every later
-- model (month-end prices, rolling CAGR, SIPs) uses it.
{{ config(materialized='table') }}

{% set spike_min = var('large_move_threshold') %}

with scope as (
    select
        s.scheme_code, s.asset_class, s.vehicle, s.structure, s.option_group,
        -- the outlier rule only applies where the Indian equity market is the yardstick:
        -- not overseas or commodity funds, FoFs, or side pockets holding one bond
        -- (the scheme's own asset class: AMFI files many equity ETFs under "ETF - Other")
        s.asset_class in ('Equity', 'Hybrid', 'Solution Oriented')
            and s.vehicle <> 'fof'
            and s.category <> 'ETF - Overseas'
            and not regexp_matches(s.fund_key, 'segregat')       as is_market_linked,
        -- a sector fund can genuinely leave the market far behind for a day (PSU banks
        -- +27 % on 25 Oct 2017, the recapitalisation): it gets a wider allowance
        s.category = 'Sectoral/Thematic' or s.vehicle in ('etf', 'index')  as is_sector_like
    from {{ ref('dim_scheme') }} as s
    where s.option_group in ('growth', 'unknown')
),

nav as (
    select f.scheme_code, f.nav_date, f.nav, s.asset_class, s.vehicle, s.structure,
           s.option_group, s.is_market_linked, s.is_sector_like
    from {{ ref('fact_nav_daily') }} as f
    join scope as s using (scheme_code)
),

-- 1. one-day spikes: a large move whose next move undoes it
first_pass as (
    select
        *,
        ln(nav / lag(nav) over w)         as lr,
        ln(lead(nav) over w / nav)        as next_lr
    from nav
    window w as (partition by scheme_code order by nav_date)
),

spikes as (
    select
        *,
        coalesce(
            abs(lr) > ln(1 + {{ spike_min }})
            and abs(next_lr) > ln(1 + {{ var('return_spike_reversal_min') }})
            and sign(lr) <> sign(next_lr)
            and abs(lr + next_lr) < {{ var('return_spike_tolerance') }},
            false
        ) as is_bad_nav
    from first_pass
),

-- 2. returns over the clean chain (spiked NAVs skipped)
chain as (
    select
        scheme_code, nav_date, nav, asset_class, vehicle, structure, option_group,
        is_market_linked, is_sector_like,
        lag(nav_date) over w                               as prev_nav_date,
        date_diff('day', lag(nav_date) over w, nav_date)   as gap_days,
        ln(nav / lag(nav) over w)                          as log_return
    from spikes
    where not is_bad_nav
    window w as (partition by scheme_code order by nav_date)
),

-- 3. the equity market: median daily return of open-ended active equity growth classes
--    (gaps up to 4 days: weekends and holidays), chained into an index
market_days as (
    select nav_date, median(log_return) as market_day_return
    from chain
    where asset_class = 'Equity' and vehicle = 'active' and structure = 'Open'
      and option_group = 'growth' and gap_days <= 4
    group by nav_date
    having count(*) >= {{ var('return_market_min_funds') }}
),

market_index as (
    select nav_date, sum(market_day_return) over (order by nav_date) as market_level
    from market_days
),

-- the market's move over each fund's own step: level at this NAV minus level at the last
-- one (as-of joins: a Sunday NAV takes Friday's level)
with_market as (
    select
        c.*,
        m1.market_level - m0.market_level as market_log_return
    from chain as c
    asof left join market_index as m1 on c.nav_date >= m1.nav_date
    asof left join market_index as m0 on c.prev_nav_date >= m0.nav_date
),

classified as (
    select
        *,
        round(log_return / ln(10))                          as rebase_power,
        case
            when log_return is null then null
            when abs(log_return) > ln(1 + {{ spike_min }})
                 and round(log_return / ln(10)) <> 0
                 and abs(log_return - round(log_return / ln(10)) * ln(10))
                     < {{ var('return_rebase_tolerance') }}
                then 'rebase'
            when is_market_linked
                 and gap_days <= 7
                 and market_log_return is not null
                 and abs(log_return) > ln(1 + {{ spike_min }})
                 and abs(log_return - market_log_return) > ln(1 + case
                         when is_sector_like then {{ var('return_outlier_excess_sector') }}
                         else {{ var('return_outlier_excess') }} end)
                then 'equity_outlier'
            when abs(log_return) > ln(1 + {{ spike_min }}) and gap_days > 30
                then 'after_gap'
        end as anomaly
    from with_market
),

screened as (
    select
        *,
        case
            when log_return is null then 0
            when anomaly = 'rebase' then log_return - rebase_power * ln(10)
            when anomaly = 'equity_outlier' then 0
            else log_return
        end as adj_log_return
    from classified
),

indexed as (
    select
        scheme_code, nav_date, nav, prev_nav_date, gap_days, log_return, adj_log_return,
        anomaly, market_log_return,
        first_value(nav) over w * exp(sum(adj_log_return) over w) as adj_nav,
        true as in_series
    from screened
    window w as (partition by scheme_code order by nav_date rows unbounded preceding)
)

select * from indexed
union all
-- the dropped spikes stay visible (every NAV row of the scope is accounted for)
select
    scheme_code, nav_date, nav, null, null, null, null,
    'bad_nav', null, null, false
from spikes
where is_bad_nav
