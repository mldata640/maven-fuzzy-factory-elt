# Maven Fuzzy Factory ELT Pipeline

Pipeline de datos para el ecommerce Maven Fuzzy Factory.

## Arquitectura

```
MySQL (Source) → Airbyte → MotherDuck (DWH) → dbt (Transform) → Metabase (BI)
```

## Adaptación local (2026-12-05)

- Base de MotherDuck: **`maven_fuzzy_factory`** (esquema crudo `main`, cargado por Airbyte). Se cambió en
  `dbt/profiles.yml` y `dbt/models/staging/_sources.yml` (antes `airbyte_curso`).
- Salida: vistas en `maven_fuzzy_factory.main_staging` y tablas en `maven_fuzzy_factory.main_marts`.
- dbt corre con la imagen Docker `dbt-multi:1.9` de `../dbt` (no hace falta venv):

      ./dbt.sh debug
      ./dbt.sh deps
      ./dbt.sh build            # modelos + tests
      ./dbt.sh run --select marts

- `package-lock.yml` regenerado para dbt 1.9 (`dbt_date` 0.15.0; el original pedía 0.17.1, que exige dbt más nuevo).
- `.env` (chmod 600) toma `MOTHERDUCK_TOKEN` de `../dbt/.env`.

### Prefect (orquestación)

- Corre en el servidor Prefect 3.9.6 de `../prefect` (Docker, UI http://localhost:4200), pool `local-pool`.
  El worker usa la imagen `prefect-worker:3.9.6` (`../prefect/Dockerfile.worker`: Prefect + dbt 1.9 + prefect-dbt)
  y monta este proyecto en `/opt/maven`. No hace falta venv.
- Despliegues en `prefect.yaml`:
  - `Ecommerce ELT Pipeline/ecommerce-daily`: sync Airbyte + `dbt run` + `dbt test`, **todos los días 06:00 (Buenos Aires)**.
  - `dbt Only Pipeline/dbt-only`: solo dbt, manual.
- Conexión Airbyte: **MySQL → MotherDuck** (`AIRBYTE_CONNECTION_ID` en `.env`; 6 streams incremental + dedup,
  así que repetir el sync no duplica).
- Cambio en `prefect/ecommerce_pipeline.py`: Airbyte con abctl ya no acepta usuario/contraseña en la API (401);
  se usa el token de aplicación (`AIRBYTE_CLIENT_ID` / `AIRBYTE_CLIENT_SECRET` de `abctl local credentials`),
  renovado cada 10 min. Sin esas variables vuelve a la autenticación básica original.
- Comandos (desde `../prefect`):

      docker compose exec -w /opt/maven worker prefect --no-prompt deploy --all     # registrar cambios
      docker compose exec worker prefect deployment run 'Ecommerce ELT Pipeline/ecommerce-daily'
      docker compose exec worker prefect deployment run 'dbt Only Pipeline/dbt-only'

### Metabase (tablero)

- Base en Metabase: **«Maven Fuzzy Factory»** (id 4, DuckDB `md:maven_fuzzy_factory`; el token llega por la variable
  de entorno del contenedor de Metabase).
- Colección **«ML DATA — Maven Fuzzy Factory»** con el tablero **«Maven Fuzzy Factory · Ventas y canales»**
  (http://localhost:3000/dashboard/38): 4 indicadores, ventas y conversión por mes, canales, dispositivos, campañas
  y productos, con filtros **Fecha** y **Canal**. Lee solo `main_marts`.
- Filtro **Canal** (2026-12-18, `metabase/filtro_canal.py`, respaldo previo en `metabase/backup/20261218_1756/`): lista fija
  Google/Bing/Redes sociales/Directo sobre `utm_source`. Ventas, pedidos y margen pasaron a `obt_orders_enriched` y la
  conversión a `fct_channel_performance`; productos y reembolsos no tienen canal y no cambian con ese filtro.
- Creado con la CLI de Metabase (`mb`) por `metabase/crear_tablero.py`, que solo crea (si la colección existe, no
  hace nada). Para cambiarlo: `mb card update <id>` / `mb dashboard update-dashcard 38 <dashcard>`.
- Cabecera: `../dbt/metabase/brand/img/mf01.png` (`make_banners.py mf`), servida por el servicio `brand` de `../dbt`.

## Setup

### 1. Instalar dependencias

```bash
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configurar variables de entorno

```bash
cp .env.example .env
# Editar .env con tus credenciales
```

### 3. Configurar dbt profile

Crear/editar `~/.dbt/profiles.yml`:

```yaml
maven_fuzzy_factory:
  outputs:
    dev:
      type: duckdb
      path: "md:maven_fuzzy_factory"
      motherduck_token: "{{ env_var('MOTHERDUCK_TOKEN') }}"
  target: dev
```

### 4. Verificar conexión dbt

```bash
cd dbt
dbt debug
```

### 5. Instalar paquetes dbt

```bash
dbt deps
```

## Uso

### Ejecutar dbt manualmente

```bash
cd dbt

# Ejecutar todos los modelos
dbt run

# Ejecutar solo staging
dbt run --select staging

# Ejecutar solo marts
dbt run --select marts

# Ejecutar tests
dbt test

# Generar documentación
dbt docs generate
dbt docs serve
```

### Ejecutar pipeline completo con Prefect

```bash
cd prefect
python ecommerce_pipeline.py
```

### Programar ejecución automática

El pipeline está configurado para ejecutarse diariamente a las 6am.

Para iniciar el servidor de Prefect:

```bash
prefect server start
```

## Modelos dbt

### Staging (views)

| Modelo | Descripción |
|--------|-------------|
| `stg_sessions` | Sesiones web limpias (~450K registros) |
| `stg_pageviews` | Pageviews (~1.1M registros) |
| `stg_orders` | Órdenes con margen calculado (~32K registros) |
| `stg_order_items` | Items con nombre de producto (~54K registros) |
| `stg_refunds` | Reembolsos (~800 registros) |

### Marts (tables)

| Modelo | Descripción |
|--------|-------------|
| `fct_daily_sales` | Métricas diarias (sessions, orders, revenue, conversion) |
| `fct_channel_performance` | Performance por canal/campaña |
| `fct_product_performance` | Performance por producto |
| `obt_orders_enriched` | One Big Table con todo el contexto de cada orden |

## Métricas de Negocio

- **Conversion Rate**: `orders / sessions * 100`
- **Margin**: `price_usd - cogs_usd`
- **AOV (Average Order Value)**: `revenue / orders`
- **Revenue per Session**: `revenue / sessions`
- **Refund Rate**: `refunds / units_sold * 100`

## Calidad de datos y documentación (dbt)

`./dbt.sh build` ejecuta los 9 modelos y 36 tests: **PASS=45, ERROR=0** (salida completa en `docs/dbt_build.txt`).

- **dbt-expectations** instalado en `dbt/packages.yml` (`metaplane/dbt_expectations` 0.10.x) con `./dbt.sh deps`.
- **Tests genéricos** (`unique`, `not_null`, `accepted_values`, `relationships`): claves primarias de todos los modelos,
  `device_type` y `channel_group` con valores permitidos, y relaciones pedido → sesión y artículo → pedido.
- **Tests de dbt-expectations** (6):
  - `stg_sessions`: `expect_table_row_count_to_be_between` (≥ 400.000 filas) y `expect_column_values_to_be_in_set` en `utm_source`.
  - `stg_orders`: `expect_column_values_to_be_between` en `price_usd` (> 0) y en `items_purchased` (1 a 2).
  - `stg_pageviews`: `expect_column_values_to_match_regex` en `pageview_url` (empieza con `/`).
  - `fct_daily_sales`: `expect_column_values_to_be_between` en `conversion_rate` (0 a 100).
- **Tests singulares** (`dbt/tests/`):
  - `assert_positive_revenue`: ningún pedido con importe negativo.
  - `assert_margin_equals_price_minus_cogs`: el margen es exactamente precio − costo.
  - `assert_refund_not_greater_than_order`: lo reembolsado no supera lo pagado.
  - `assert_daily_orders_match_stg_orders`: el total de pedidos diarios coincide con `stg_orders`.
- **Documentación**: descripción de los 9 modelos y de sus columnas clave en `_stg__models.yml` y `_marts__models.yml`.
  Se genera con `./dbt.sh docs generate --static` (abre `dbt/target/static_index.html`).

### DAG (dbt docs)

![DAG del proyecto](docs/dbt_dag.png)

![Documentación de stg_orders](docs/dbt_docs_modelo.png)
