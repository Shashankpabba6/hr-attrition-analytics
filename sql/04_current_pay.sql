-- Everyone employed on 2026-06-30 with their current job record (pay-equity analysis input)
select
    e.employee_id, e.gender, e.department, e.location, e.birth_year,
    date_diff('day', e.hire_date, date '2026-06-30') / 365.25        as tenure_years,
    j.level, j.salary_lakh, j.manager_id,
    r.rating                                                         as last_rating
from employees e
join (select employee_id, arg_max(level, effective_date) as level, arg_max(salary_lakh, effective_date) as salary_lakh,
             arg_max(manager_id, effective_date) as manager_id
      from job_history where effective_date <= date '2026-06-30' group by 1) j using (employee_id)
left join (select employee_id, arg_max(rating, cycle) as rating from reviews group by 1) r using (employee_id)
where e.hire_date <= date '2026-06-30'
  and employee_id not in (select employee_id from exits where exit_date <= date '2026-06-30');
