#!/usr/bin/env python3
"""Agrega el filtro «Canal» al tablero 38 (Maven Fuzzy Factory · Ventas y canales), en el lugar.

    python3 metabase/filtro_canal.py <carpeta_de_respaldo>

Usa el respaldo (`mb card get --full`, `mb dashboard get --full`) como base. Las tarjetas de ventas,
pedidos y margen pasan a `obt_orders_enriched` y las de conversión a `fct_channel_performance`
(las dos tienen `utm_source`); sin filtro dan los mismos totales que antes.
Productos y Reembolsos no tienen canal y quedan fuera del filtro.
"""
import json, os, subprocess, sys

B = sys.argv[1]
OBT, CANALES = "main_marts.obt_orders_enriched", "main_marts.fct_channel_performance"
F_PEDIDO, F_MES_SESION = 1118, 1081
C = "[[and utm_source = {{canal}}]]"
SQL = {
    277: (f'select sum(net_revenue) as "Ventas netas" from {OBT} where {{{{fecha}}}} {C}', F_PEDIDO),
    278: (f'select count(*) as "Pedidos" from {OBT} where {{{{fecha}}}} {C}', F_PEDIDO),
    279: (f'select round(sum(orders) * 100.0 / nullif(sum(sessions), 0), 1) as "Conversión" '
          f'from {CANALES} where {{{{fecha}}}} {C}', F_MES_SESION),
    280: (f'select round(sum(margin_usd) * 100.0 / nullif(sum(price_usd), 0), 1) as "Margen" '
          f'from {OBT} where {{{{fecha}}}} {C}', F_PEDIDO),
    281: (f'select date_trunc(\'month\', order_date) as "Mes", sum(net_revenue) as "Ventas netas" '
          f'from {OBT} where {{{{fecha}}}} {C} group by 1 order by 1', F_PEDIDO),
    282: (f'select session_month as "Mes", round(sum(orders) * 100.0 / nullif(sum(sessions), 0), 2) as "Conversión" '
          f'from {CANALES} where {{{{fecha}}}} {C} group by 1 order by 1', F_MES_SESION),
}
AGREGAR = (283, 284, 285)  # ya leen tablas con utm_source: solo se suma la condición
CANAL_TAG = {"id": "canal", "name": "canal", "display-name": "Canal", "type": "text"}


def mb(*args, body=None):
    cmd = ["mb", *args, "--json"]
    if body is not None:
        ruta = os.path.join(B, "_body.json")
        json.dump(body, open(ruta, "w"), ensure_ascii=False)
        cmd += ["--file", ruta]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"mb {' '.join(args)} falló:\n{r.stdout}\n{r.stderr}")
    return r.stdout


for cid in (*SQL, *AGREGAR):
    card = json.load(open(f"{B}/card_{cid}.json"))
    q = card["dataset_query"]
    etapa = q["stages"][0]
    tags = [t for t in etapa["template-tags"] if t["name"] != "canal"]
    if cid in SQL:
        etapa["native"], campo = SQL[cid]
        for t in tags:
            if t["name"] == "fecha":
                t["dimension"] = ["field", {}, campo]
    elif "{{canal}}" not in etapa["native"]:
        sql = etapa["native"]
        i = sql.index("{{fecha}}") + len("{{fecha}}")
        etapa["native"] = f"{sql[:i]} {C}{sql[i:]}"
    for t in tags:
        if t["name"] == "fecha":
            t["dimension"][1].pop("lib/uuid", None)
    etapa["template-tags"] = tags + [CANAL_TAG]
    mb("card", "update", str(cid), body={"dataset_query": q})
    print("tarjeta", cid, "ok")

d = json.load(open(f"{B}/dashboard_38.json"))
params = [p for p in d["parameters"] if p["id"] != "canal"] + [{
    "id": "canal", "name": "Canal", "slug": "canal", "type": "string/=", "sectionId": "string",
    "values_query_type": "list", "values_source_type": "static-list",
    "values_source_config": {"values": [["gsearch", "Google"], ["bsearch", "Bing"],
                                        ["socialbook", "Redes sociales"], ["direct", "Directo"]]}}]
INTRO = ("**Cómo usar este tablero.** Elegí un período en **Fecha** y, si querés, un origen de las visitas en **Canal** "
         "(Google, Bing, redes sociales o directo): los números se recalculan. Canal no cambia los cuadros de productos y "
         "reembolsos. Sin filtros ves la historia completa, de marzo de 2012 a marzo de 2015. "
         "En **azul** está cada dato; en **amarillo**, el que más conviene mirar: la conversión.")
dcs = []
for dc in d["dashcards"]:
    m = [x for x in dc["parameter_mappings"] if x["parameter_id"] != "canal"]
    if dc["card_id"] in (*SQL, *AGREGAR):
        m.append({"parameter_id": "canal", "card_id": dc["card_id"], "target": ["variable", ["template-tag", "canal"]]})
    vs = dc["visualization_settings"]
    if dc["id"] == 468:
        vs = {**vs, "text": INTRO}
    dcs.append({k: dc[k] for k in ("id", "card_id", "dashboard_tab_id", "row", "col", "size_x", "size_y")}
               | {"parameter_mappings": m, "visualization_settings": vs})
mb("dashboard", "update", "38", body={"parameters": params, "dashcards": dcs})
print("tablero 38 ok")
