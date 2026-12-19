#!/usr/bin/env python3
"""Crea con la CLI de Metabase (`mb`) el tablero «Maven Fuzzy Factory · Ventas y canales».

    python3 metabase/crear_tablero.py

Solo CREA: si la colección ya existe no toca nada (los tableros en vivo se retocan a mano;
para cambiarlos usar `mb dashboard update-dashcard` / `mb card update`, no volver a generar).
Requiere `mb` autenticado (perfil default) y la base «Maven Fuzzy Factory» en Metabase.
Línea gráfica: Manual de identidad ML DATA v1.2 (azul señal = dato; amarillo una vez = dato clave).
"""
import json
import os
import subprocess
import sys

DB = int(os.environ.get("MB_DB_ID", "4"))  # «Maven Fuzzy Factory» (md:maven_fuzzy_factory)
COLECCION = "ML DATA — Maven Fuzzy Factory"
TABLERO = "Maven Fuzzy Factory · Ventas y canales"
BRAND_URL = os.environ.get("BRAND_URL", "/brand")
AZUL, AMARILLO = "#3d6bff", "#ffb020"
# columnas de fecha para el filtro «Fecha» (ids de campo de Metabase)
F_DIA, F_PEDIDO, F_MES_SESION = 1092, 1118, 1081
SCRATCH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".scratch")


def mb(*args, body=None):
    cmd = ["mb", *args, "--json"]
    if body is not None:
        os.makedirs(SCRATCH, exist_ok=True)
        ruta = os.path.join(SCRATCH, "body.json")
        with open(ruta, "w") as f:
            json.dump(body, f, ensure_ascii=False)
        cmd += ["--file", ruta]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"mb {' '.join(args)} falló:\n{r.stdout}\n{r.stderr}")
    return json.loads(r.stdout)


def consulta(sql, campo_fecha=None):
    etapa = {"lib/type": "mbql.stage/native", "native": sql}
    if campo_fecha:
        etapa["template-tags"] = {"fecha": {
            "id": "fecha", "name": "fecha", "display-name": "Fecha", "type": "dimension",
            "dimension": ["field", {}, campo_fecha], "widget-type": "date/all-options"}}
    return {"lib/type": "mbql/query", "database": DB, "stages": [etapa]}


def col(nombre, **fmt):
    return {json.dumps(["name", nombre], ensure_ascii=False): fmt}


USD = {"number_style": "currency", "currency": "USD", "currency_style": "symbol", "decimals": 0}
PCT = {"suffix": " %", "decimals": 1}

# ---------------------------------------------------------------- preguntas
VENTAS = "main_marts.fct_daily_sales"
PEDIDOS = "main_marts.obt_orders_enriched"
CANALES = "main_marts.fct_channel_performance"
PRODUCTOS = "main_marts.fct_product_performance"

PREGUNTAS = {
    "kpi_ventas": dict(
        name="Ventas netas", display="scalar",
        description="Lo que entró por ventas, ya descontados los reembolsos (USD).",
        dataset_query=consulta(f'select sum(net_revenue) as "Ventas netas" from {VENTAS} where {{{{fecha}}}}', F_DIA),
        visualization_settings={"column_settings": col("Ventas netas", **USD)}),
    "kpi_pedidos": dict(
        name="Pedidos", display="scalar",
        description="Cantidad de compras realizadas.",
        dataset_query=consulta(f'select sum(total_orders) as "Pedidos" from {VENTAS} where {{{{fecha}}}}', F_DIA),
        visualization_settings={}),
    "kpi_conversion": dict(
        name="Conversión", display="scalar",
        description="De cada 100 visitas a la tienda, cuántas terminaron en compra.",
        dataset_query=consulta(
            f'select round(sum(total_orders) * 100.0 / nullif(sum(total_sessions), 0), 1) as "Conversión" '
            f'from {VENTAS} where {{{{fecha}}}}', F_DIA),
        visualization_settings={"column_settings": col("Conversión", **PCT)}),
    "kpi_margen": dict(
        name="Margen", display="scalar",
        description="Qué parte de cada venta queda después de pagar el costo del producto.",
        dataset_query=consulta(
            f'select round(sum(margin) * 100.0 / nullif(sum(revenue), 0), 1) as "Margen" from {VENTAS} where {{{{fecha}}}}', F_DIA),
        visualization_settings={"column_settings": col("Margen", **PCT)}),
    "ventas_mes": dict(
        name="Ventas netas por mes", display="bar",
        description="Ventas netas (USD) de cada mes.",
        dataset_query=consulta(
            f'select date_trunc(\'month\', date) as "Mes", sum(net_revenue) as "Ventas netas" '
            f'from {VENTAS} where {{{{fecha}}}} group by 1 order by 1', F_DIA),
        visualization_settings={"graph.dimensions": ["Mes"], "graph.metrics": ["Ventas netas"],
                                "series_settings": {"Ventas netas": {"color": AZUL}},
                                "graph.x_axis.title_text": "Mes", "graph.y_axis.title_text": "USD",
                                "column_settings": col("Ventas netas", **USD)}),
    "conversion_mes": dict(
        name="Conversión por mes", display="line",
        description="De cada 100 visitas de ese mes, cuántas compraron. Es el dato clave del tablero.",
        dataset_query=consulta(
            f'select date_trunc(\'month\', date) as "Mes", '
            f'round(sum(total_orders) * 100.0 / nullif(sum(total_sessions), 0), 2) as "Conversión" '
            f'from {VENTAS} where {{{{fecha}}}} group by 1 order by 1', F_DIA),
        visualization_settings={"graph.dimensions": ["Mes"], "graph.metrics": ["Conversión"],
                                "series_settings": {"Conversión": {"color": AMARILLO}},
                                "graph.x_axis.title_text": "Mes", "graph.y_axis.title_text": "% de visitas que compran",
                                "column_settings": col("Conversión", **PCT)}),
    "ventas_canal": dict(
        name="Ventas netas por canal", display="row",
        description="De dónde llegó la gente que compró: buscadores, redes o entrando directo.",
        dataset_query=consulta(
            f'select case channel_group when \'Google Search\' then \'Google\' when \'Bing Search\' then \'Bing\' '
            f'when \'Direct\' then \'Directo\' when \'Social Media\' then \'Redes sociales\' else channel_group end as "Canal", '
            f'sum(net_revenue) as "Ventas netas" from {PEDIDOS} where {{{{fecha}}}} group by 1 order by 2 desc', F_PEDIDO),
        visualization_settings={"graph.dimensions": ["Canal"], "graph.metrics": ["Ventas netas"],
                                "series_settings": {"Ventas netas": {"color": AZUL}},
                                "column_settings": col("Ventas netas", **USD)}),
    "conversion_dispositivo": dict(
        name="Conversión por dispositivo", display="bar",
        description="De cada 100 visitas, cuántas compraron, según si entraron desde computadora o celular.",
        dataset_query=consulta(
            f'select case device_type when \'desktop\' then \'Computadora\' when \'mobile\' then \'Celular\' else device_type end as "Dispositivo", '
            f'round(sum(orders) * 100.0 / nullif(sum(sessions), 0), 2) as "Conversión", sum(sessions) as "Visitas" '
            f'from {CANALES} where {{{{fecha}}}} group by 1 order by 2 desc', F_MES_SESION),
        visualization_settings={"graph.dimensions": ["Dispositivo"], "graph.metrics": ["Conversión"],
                                "series_settings": {"Conversión": {"color": AZUL}},
                                "graph.show_values": True, "graph.y_axis.title_text": "% de visitas que compran",
                                "column_settings": col("Conversión", **PCT)}),
    "campanas": dict(
        name="Campañas: cuáles rinden", display="table",
        description="Visitas, compras y ventas de cada origen y campaña.",
        dataset_query=consulta(
            f'select case utm_source when \'gsearch\' then \'Google\' when \'bsearch\' then \'Bing\' '
            f'when \'socialbook\' then \'Red social (socialbook)\' when \'direct\' then \'Directo\' else coalesce(utm_source, \'—\') end as "Origen", '
            f'case utm_campaign when \'nonbrand\' then \'Búsqueda genérica\' when \'brand\' then \'Búsqueda de la marca\' '
            f'when \'desktop_targeted\' then \'Dirigida a computadora\' when \'pilot\' then \'Piloto\' '
            f'when \'none\' then \'Sin campaña\' else coalesce(utm_campaign, \'—\') end as "Campaña", '
            f'sum(sessions) as "Visitas", sum(orders) as "Pedidos", '
            f'round(sum(orders) * 100.0 / nullif(sum(sessions), 0), 2) as "Conversión", '
            f'sum(revenue) as "Ventas", round(sum(revenue) / nullif(sum(sessions), 0), 2) as "Venta por visita" '
            f'from {CANALES} where {{{{fecha}}}} group by 1, 2 order by "Ventas" desc', F_MES_SESION),
        visualization_settings={
            "column_settings": {**col("Conversión", **PCT, show_mini_bar=True), **col("Ventas", **USD),
                                **col("Venta por visita", **{**USD, "decimals": 2})}}),
    "productos": dict(
        name="Productos: ventas, margen y reembolsos", display="table",
        description="Todo el período (2012–2015): este cuadro no cambia con el filtro de fecha.",
        dataset_query=consulta(
            f'select product_name as "Producto", units_sold as "Unidades", revenue as "Ventas", '
            f'margin_pct as "Margen", times_as_cross_sell as "Vendido como agregado", refund_rate as "Reembolsos" '
            f'from {PRODUCTOS} order by revenue desc'),
        visualization_settings={
            "column_settings": {**col("Ventas", **USD), **col("Margen", **PCT), **col("Reembolsos", **PCT)}}),
    "reembolsos_mes": dict(
        name="Reembolsos por mes", display="line",
        description="De cada 100 pedidos del mes, cuántos se devolvieron.",
        dataset_query=consulta(
            f'select date_trunc(\'month\', date) as "Mes", '
            f'round(sum(total_refunds) * 100.0 / nullif(sum(total_orders), 0), 2) as "Reembolsos" '
            f'from {VENTAS} where {{{{fecha}}}} group by 1 order by 1', F_DIA),
        visualization_settings={"graph.dimensions": ["Mes"], "graph.metrics": ["Reembolsos"],
                                "series_settings": {"Reembolsos": {"color": AZUL}},
                                "graph.y_axis.title_text": "% de pedidos devueltos",
                                "column_settings": col("Reembolsos", **PCT)}),
}

# ---------------------------------------------------------------- textos (voseo, sin exclamaciones)
INTRO = (
    "**Cómo usar este tablero.** Elegí un período en el filtro **Fecha** (arriba) y todos los números se recalculan; "
    "sin filtro ves la historia completa, de marzo de 2012 a marzo de 2015. "
    "En **azul** está cada dato; en **amarillo**, el que más conviene mirar: la conversión."
)
TXT_TIEMPO = (
    "**QUÉ MIDE** · Cuánto vende la tienda cada mes y qué parte de las visitas termina en compra.  \n"
    "**CÓMO LEERLO** · Si las ventas suben pero la conversión no, crecieron las visitas, no la capacidad de vender. "
    "Si suben las dos, la tienda vende mejor: en todo el período la conversión pasó de alrededor de 3 % a más de 8 %.  \n"
    "**QUÉ HACER** · Cuando la conversión baja dos meses seguidos, revisá qué cambió en la página o en las campañas de ese momento."
)
TXT_CANALES = (
    "**QUÉ MIDE** · De dónde llega la gente que compra y cuánto rinde cada campaña.  \n"
    "**CÓMO LEERLO** · Google trae dos de cada tres pedidos. Desde la computadora compra más de 8 de cada 100 visitas; "
    "desde el celular, unas 3. «Venta por visita» dice cuánto deja, en promedio, cada visita de esa campaña.  \n"
    "**QUÉ HACER** · Poné más presupuesto en las campañas con mejor venta por visita y revisá la tienda en celular: "
    "es donde más compras se pierden."
)
TXT_PRODUCTOS = (
    "**QUÉ MIDE** · Qué productos venden más, cuánto dejan y cuántos se devuelven.  \n"
    "**CÓMO LEERLO** · «Margen» es la parte de la venta que queda después del costo. "
    "«Vendido como agregado» cuenta las veces que se sumó a un pedido de otro producto. "
    "The Original Mr. Fuzzy hace más de la mitad de las ventas.  \n"
    "**QUÉ HACER** · Si un producto tiene reembolsos altos (The Birthday Sugar Panda, cerca de 6 de cada 100), "
    "revisá su calidad o su descripción antes de promocionarlo."
)
PIE = (
    "**Fuente y criterio** · Base `maven_fuzzy_factory` (MotherDuck), cargada por Airbyte desde MySQL y transformada con dbt "
    "(`main_marts`); se actualiza todos los días a las 06:00 (Buenos Aires) con Prefect. Montos en dólares. "
    "Ventas netas = ventas − reembolsos. Conversión = pedidos ÷ visitas. Canal y dispositivo según la visita que terminó en compra."
)


def texto(i, fila, alto, md, ancho=24, col_=0, display="text"):
    return {"id": i, "card_id": None, "row": fila, "col": col_, "size_x": ancho, "size_y": alto, "parameter_mappings": [],
            "visualization_settings": {"virtual_card": {"name": None, "display": display, "visualization_settings": {},
                                                        "dataset_query": {}, "archived": False}, "text": md}}


def main():
    existente = mb("search", COLECCION, "--models", "collection")
    if any(x.get("name") == COLECCION for x in existente.get("data", [])):
        sys.exit(f"La colección «{COLECCION}» ya existe: no se crea nada (ampliar en el lugar).")

    coleccion = mb("collection", "create", body={
        "name": COLECCION, "description": "Tienda Maven Fuzzy Factory (2012–2015): ventas, canales y productos."})
    cid = coleccion.get("id") or coleccion["data"]["id"]

    ids = {}
    for clave, p in PREGUNTAS.items():
        r = mb("card", "create", body={**p, "type": "question", "collection_id": cid})
        ids[clave] = r.get("id") or r["data"]["id"]
        print(f"pregunta {ids[clave]}: {p['name']}")

    def carta(i, clave, fila, col_, ancho, alto, filtrada=True):
        tags = PREGUNTAS[clave]["dataset_query"]["stages"][0].get("template-tags", {})
        mapeo = [{"parameter_id": "fecha", "card_id": ids[clave],
                  "target": ["dimension", ["template-tag", "fecha"]]}] if filtrada and "fecha" in tags else []
        return {"id": i, "card_id": ids[clave], "row": fila, "col": col_, "size_x": ancho, "size_y": alto,
                "parameter_mappings": mapeo, "visualization_settings": {}}

    tarjetas = [
        texto(-1, 0, 6, f"![ML DATA · {TABLERO}]({BRAND_URL}/mf01.png)"),
        texto(-2, 6, 2, INTRO),
        carta(-3, "kpi_ventas", 8, 0, 6, 3), carta(-4, "kpi_pedidos", 8, 6, 6, 3),
        carta(-5, "kpi_conversion", 8, 12, 6, 3), carta(-6, "kpi_margen", 8, 18, 6, 3),
        texto(-7, 11, 1, "Ventas en el tiempo", display="heading"),
        carta(-8, "ventas_mes", 12, 0, 12, 6), carta(-9, "conversion_mes", 12, 12, 12, 6),
        texto(-10, 18, 3, TXT_TIEMPO),
        texto(-11, 21, 1, "Canales y dispositivos", display="heading"),
        carta(-12, "ventas_canal", 22, 0, 12, 6), carta(-13, "conversion_dispositivo", 22, 12, 12, 6),
        carta(-14, "campanas", 28, 0, 24, 8),
        texto(-15, 36, 3, TXT_CANALES),
        texto(-16, 39, 1, "Productos", display="heading"),
        carta(-17, "productos", 40, 0, 16, 6), carta(-18, "reembolsos_mes", 40, 16, 8, 6),
        texto(-19, 46, 3, TXT_PRODUCTOS),
        texto(-20, 49, 2, PIE),
    ]
    tablero = mb("dashboard", "create", body={
        "name": TABLERO, "collection_id": cid,
        "description": "Ventas, conversión, canales y productos de la tienda Maven Fuzzy Factory (2012–2015).",
        "parameters": [{"id": "fecha", "name": "Fecha", "slug": "fecha", "type": "date/all-options"}],
        "dashcards": tarjetas})
    did = tablero.get("id") or tablero["data"]["id"]
    print(f"colección {cid} · tablero {did}: http://localhost:3000/dashboard/{did}")


if __name__ == "__main__":
    main()
