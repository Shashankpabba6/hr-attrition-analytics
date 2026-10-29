-- Month-end headcount, hires, exits, and trailing-12-month attrition (exits / average headcount)
with months as (
    select unnest(range(date '2021-01-01', date '2026-07-01', interval 1 month))::date as month
),
spells as (
    select e.employee_id, e.hire_date, x.exit_date, x.exit_type
    from employees e left join exits x using (employee_id)
),
monthly as (
    select
        m.month,
        count(*) filter (where s.hire_date < m.month + interval 1 month
                           and (s.exit_date is null or s.exit_date >= m.month + interval 1 month))        as headcount_eom,
        count(*) filter (where date_trunc('month', s.hire_date) = m.month)                                as hires,
        count(*) filter (where date_trunc('month', s.exit_date) = m.month and s.exit_type = 'voluntary')  as voluntary_exits,
        count(*) filter (where date_trunc('month', s.exit_date) = m.month and s.exit_type = 'involuntary') as involuntary_exits
    from months m cross join spells s
    group by 1
)
select
    *,
    round(sum(voluntary_exits) over w / avg(headcount_eom) over w, 4)                        as voluntary_attrition_12m,
    round(sum(voluntary_exits + involuntary_exits) over w / avg(headcount_eom) over w, 4)    as total_attrition_12m
from monthly
window w as (order by month rows between 11 preceding and current row)
order by month;
