{#- Fails for every row where the expression is not true (null counts as a failure).
    Use dbt's built-in `config: where:` to test only some rows. -#}
{% test expression_is_true(model, expression, column_name=none) %}
select *
from {{ model }}
where not coalesce(({{ expression }}), false)
{% endtest %}
