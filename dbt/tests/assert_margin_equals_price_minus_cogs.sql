-- Test singular: el margen de cada pedido debe ser exactamente precio - costo.
select
    order_id,
    price_usd,
    cogs_usd,
    margin_usd
from {{ ref('stg_orders') }}
where abs(margin_usd - (price_usd - cogs_usd)) > 0.001
