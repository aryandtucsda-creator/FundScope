{#- Cleaning rules shared by staging models. Each macro returns one SQL expression. -#}

{#- NAV text -> number. Handles "1,099.1165"; anything else (N.A., #N/A, #DIV/0!, B.C., -)
    becomes null, and the staging model keeps the original text next to it. -#}
{% macro clean_nav_text(col) -%}
    try_cast(nullif(replace(trim({{ col }}), ',', ''), '') as double)
{%- endmacro %}

{#- ISIN repair, then a shape check (2 letters + 9 letters/digits + 1 check digit).
    Seen in AMFI's files: lowercase, "IINF..." (doubled I), "NF..." (lost I), "-", "NA".
    Anything that still fails the shape check becomes null. -#}
{% macro clean_isin(col) -%}
    {%- set fixed -%}
    case
        when upper(trim({{ col }})) like 'IINF%' and length(trim({{ col }})) = 13
            then substr(upper(trim({{ col }})), 2)
        when upper(trim({{ col }})) like 'NF%' and length(trim({{ col }})) = 11
            then 'I' || upper(trim({{ col }}))
        else upper(trim({{ col }}))
    end
    {%- endset -%}
    case when regexp_full_match({{ fixed }}, '[A-Z]{2}[A-Z0-9]{9}[0-9]') then {{ fixed }} end
{%- endmacro %}

{#- Fund name -> matching key: lower case, single spaces, no trailing " -." -#}
{% macro name_key(col) -%}
    nullif(trim(regexp_replace(lower({{ col }}), '\s+', ' ', 'g'), ' -.'), '')
{%- endmacro %}

{#- Looser key for names that drift between sources: drops "(formerly ...)" notes,
    "S&P BSE" -> "BSE" (2024 rebrand), "&" -> "and", punctuation, and filler words
    (fund, the, scheme, mf, mutual). Used only as a fallback after an exact name_key match. -#}
{% macro loose_key(col) -%}
    nullif(trim(regexp_replace(regexp_replace(regexp_replace(regexp_replace(regexp_replace(
        lower({{ col }}),
        '\((formerly|erstwhile)[^)]*\)?', '', 'g'),
        's\s*&\s*p\s+bse', 'bse', 'g'),
        '&', ' and ', 'g'),
        '[^a-z0-9]+', ' ', 'g'),
        '\b(fund|the|scheme|mf|mutual)\b', ' ', 'g')), '')
{%- endmacro %}
