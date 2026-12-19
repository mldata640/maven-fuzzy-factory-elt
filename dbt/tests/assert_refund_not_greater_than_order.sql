-- Test singular: lo reembolsado en un pedido nunca puede superar lo que se pagó.
select
    order_id,
    price_usd,
    refund_amount
from {{ ref('obt_orders_enriched') }}
where refund_amount > price_usd + 0.001
