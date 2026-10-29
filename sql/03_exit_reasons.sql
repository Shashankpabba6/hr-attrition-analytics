select
    stated_reason,
    count(*)                                              as exits,
    round(count(*) / sum(count(*)) over (), 4)            as share,
    round(median(date_diff('month', e.hire_date, x.exit_date)), 0) as median_tenure_months
from exits x join employees e using (employee_id)
where exit_type = 'voluntary'
group by 1
order by exits desc;
