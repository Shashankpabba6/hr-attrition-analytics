-- Annualised voluntary attrition per segment, using exposure (person-years at risk) as the
-- denominator. Dividing exits by end-of-period headcount would overstate attrition in
-- fast-growing teams and understate it in shrinking ones.
with spells as (
    select
        e.employee_id, e.department, e.location, e.gender, e.hire_date,
        coalesce(x.exit_date, date '2026-07-01')                    as end_date,
        coalesce(x.exit_type = 'voluntary', false)                  as left_voluntarily
    from employees e left join exits x using (employee_id)
),
latest_level as (
    select employee_id, arg_max(level, effective_date) as level from job_history group by 1
)
select
    '{dim}'                                                            as dimension,
    {expr}                                                             as segment,
    count(*)                                                           as employees,
    round(sum(date_diff('day', hire_date, end_date)) / 365.25, 1)      as person_years,
    sum(left_voluntarily::int)                                         as voluntary_exits,
    round(sum(left_voluntarily::int) / (sum(date_diff('day', hire_date, end_date)) / 365.25), 4) as annual_vol_attrition
from spells s left join latest_level l using (employee_id)
group by 1, 2
order by annual_vol_attrition desc;
