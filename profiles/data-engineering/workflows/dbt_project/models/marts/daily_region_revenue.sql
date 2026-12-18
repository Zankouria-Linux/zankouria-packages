select
    s.order_date,
    s.region,
    c.segment,
    sum(s.quantity) as units,
    cast(sum(s.revenue) as decimal(12, 2)) as revenue
from {{ ref('stg_sales') }} as s
inner join {{ ref('stg_customers') }} as c
    on s.customer_id = c.customer_id
group by s.order_date, s.region, c.segment
