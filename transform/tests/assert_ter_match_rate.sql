-- TER rows that cannot be tied to a scheme are lost from Finding 4. Fail if more than
-- 10 % of fund-months are unmatched (P5 reached ~3.4 % for 2023-25 and ~0.7 % for 2026).
-- On data without TER rows (none in CI) there is nothing to check.
with rows as (
    select l.fund_key is not null as matched
    from {{ ref('fact_ter_monthly') }} as f
    left join {{ ref('int_ter_fund_links') }} as l on l.ter_fund_key = f.fund_key
)
select count(*) filter (where not matched) as unmatched, count(*) as total
from rows
having count(*) > 0 and count(*) filter (where not matched) > 0.10 * count(*)
