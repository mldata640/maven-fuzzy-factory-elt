-- Test singular: el total de pedidos de fct_daily_sales debe coincidir con stg_orders.
with diario as (select sum(total_orders) as n from {{ ref('fct_daily_sales') }}),
     base as (select count(*) as n from {{ ref('stg_orders') }})
select diario.n as pedidos_diarios, base.n as pedidos_base
from diario, base
where diario.n <> base.n
