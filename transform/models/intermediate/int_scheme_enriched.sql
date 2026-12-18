-- One row per scheme: the category to use in findings, and why a closed scheme closed.
--
-- effective_category: AMFI's last known category, except for the 1,381 equity funds that
--   closed before SEBI's 2018 recategorisation and only carry the legacy "Growth" label.
--   For those, the first matching rule in the legacy_category_rules seed (Bluechip / Top 100
--   -> Large Cap, Tax -> ELSS, ...) gives the category; no match leaves it null, and those
--   funds stay out of category-level findings (category_source = 'unknown_legacy').
--
-- closure_type:
--   live                 still publishing NAVs
--   no_nav               listed by AMFI, never published a NAV
--   matured              closed-ended or interval scheme (FMPs, fixed-term plans) that ran
--                        to maturity
--   segregated_portfolio side pocket created after a credit event, wound down on recovery
--   share_class_closed   this plan/option stopped but the fund carries on (SEBI's 2018
--                        rule of one plan per fund merged retail/institutional classes)
--   merged_or_wound_up   an open-ended fund that stopped entirely. The data cannot tell a
--                        merger from a wind-up (no AUM or merger records); most are mergers
--                        after the 2017-18 recategorisation. Both stay in survivorship counts.
--
-- fund_label: fund_key without the fund house's name, so name rules see "flexi cap fund"
--   rather than "bank of india flexi cap fund" (which would look like a banking fund).
with scheme as (
    select
        *,
        trim(replace(fund_key,
            lower(regexp_replace(amc_name, '\s*mutual fund$', '', 'i')), '')) as fund_label
    from {{ ref('dim_scheme') }}
),

rules as (
    select * from {{ ref('legacy_category_rules') }}
),

legacy_guess as (
    select
        s.scheme_code,
        arg_min_null(r.category, r.priority) as inferred_category,
        min(r.priority)                 as rule_priority
    from scheme as s
    join rules as r on regexp_matches(s.fund_label, r.pattern)
    where s.category = 'Equity - Legacy Growth'
    group by s.scheme_code
),

live_funds as (
    select distinct amc_name, fund_key
    from scheme
    where status = 'live'
)

select
    s.scheme_code,
    s.fund_label,
    s.category                                                      as amfi_category,
    case
        when s.category = 'Equity - Legacy Growth' then g.inferred_category
        else s.category
    end                                                             as effective_category,
    case
        when s.category <> 'Equity - Legacy Growth' then 'amfi'
        when g.inferred_category is not null then 'inferred_from_name'
        else 'unknown_legacy'
    end                                                             as category_source,
    g.rule_priority                                                 as legacy_rule_priority,
    case
        when s.status in ('live', 'no_nav') then s.status
        when s.structure in ('Close', 'Interval')
            or regexp_matches(s.fund_key,
                '\bfmp\b|fixed maturity|fixed term|fixed horizon|\bftp\b|capital protection|interval')
            then 'matured'
        when regexp_matches(s.fund_key, 'segregat') then 'segregated_portfolio'
        when lf.fund_key is not null then 'share_class_closed'
        else 'merged_or_wound_up'
    end                                                             as closure_type
from scheme as s
left join legacy_guess as g using (scheme_code)
left join live_funds as lf
    on lf.amc_name = s.amc_name and lf.fund_key = s.fund_key
