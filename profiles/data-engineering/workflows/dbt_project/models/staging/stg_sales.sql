select
    order_id,
    cast(order_date as date) as order_date,
    customer_id,
    product,
    region,
    cast(quantity as integer) as quantity,
    cast(unit_price as decimal(12, 2)) as unit_price,
    cast(quantity * unit_price as decimal(12, 2)) as revenue
from {{ ref('sales') }}
