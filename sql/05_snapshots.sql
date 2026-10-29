-- One row per employee active on each 1 April snapshot (2022-2025): features as of that date
-- (ASOF joins pick the latest record on or before the snapshot), and whether they left
-- voluntarily in the next 12 months. Point-in-time, so no feature peeks past the snapshot.
with snaps as (
    select unnest([date '2022-04-01', date '2023-04-01', date '2024-04-01', date '2025-04-01']) as snap
),
pop as (
    select s.snap, e.*
    from snaps s
    join employees e on e.hire_date < s.snap
    left join exits x using (employee_id)
    where x.exit_date is null or x.exit_date >= s.snap
),
job as (
    select p.snap, p.employee_id, j.level, j.salary_lakh, j.manager_id, j.effective_date
    from pop p asof join job_history j on p.employee_id = j.employee_id and j.effective_date <= p.snap
),
band as (   -- band midpoint proxy: median pay for that level x department at the snapshot
    select j.snap, j.level, p.department, median(j.salary_lakh) as band_mid
    from job j join pop p using (snap, employee_id)
    group by 1, 2, 3
),
promo as (  -- last level change on or before the snapshot
    select p.snap, p.employee_id, max(jh.effective_date) filter (where jh.level <> jh.prev_level) as last_promo
    from pop p
    join (select *, lag(level) over (partition by employee_id order by effective_date) as prev_level from job_history) jh
      on jh.employee_id = p.employee_id and jh.effective_date <= p.snap
    group by 1, 2
),
mgr as (    -- last manager change on or before the snapshot
    select p.snap, p.employee_id, max(jh.effective_date) filter (where jh.manager_id <> jh.prev_mgr) as last_mgr_change
    from pop p
    join (select *, lag(manager_id) over (partition by employee_id order by effective_date) as prev_mgr from job_history) jh
      on jh.employee_id = p.employee_id and jh.effective_date <= p.snap
    group by 1, 2
),
eng as (
    select p.snap, p.employee_id, g.score as engagement
    from pop p asof join (select *, make_date(survey_year, 5, 1) as d from engagement) g
      on p.employee_id = g.employee_id and g.d <= p.snap
),
rev as (
    select p.snap, p.employee_id, r.rating
    from pop p asof join (select *, make_date(cycle, 4, 1) as d from reviews) r
      on p.employee_id = r.employee_id and r.d <= p.snap
)
select
    p.snap, p.employee_id, p.gender, p.department, p.location,
    date_diff('month', p.hire_date, p.snap)                                   as tenure_months,
    j.level,
    j.salary_lakh / b.band_mid                                                as compa_ratio,
    date_diff('month', coalesce(pr.last_promo, p.hire_date), p.snap)          as months_since_promo,
    coalesce(date_diff('month', m.last_mgr_change, p.snap) <= 6, false)       as recent_manager_change,
    j.manager_id,
    e.engagement,
    r.rating                                                                  as last_rating,
    coalesce(x.exit_type = 'voluntary' and x.exit_date < p.snap + interval 12 month, false) as left_within_12m
from pop p
join job j using (snap, employee_id)
join band b on b.snap = p.snap and b.level = j.level and b.department = p.department
left join promo pr using (snap, employee_id)
left join mgr m using (snap, employee_id)
left join eng e using (snap, employee_id)
left join rev r using (snap, employee_id)
left join exits x on x.employee_id = p.employee_id;
