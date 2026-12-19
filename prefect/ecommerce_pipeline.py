"""
Pipeline ELT para Maven Fuzzy Factory
MySQL -> Airbyte -> MotherDuck -> dbt
"""

import os
import time
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv
import httpx
from prefect import flow, task, get_run_logger
from prefect_dbt.cli.commands import DbtCoreOperation

# Cargar variables de entorno
load_dotenv()

# Configuración
AIRBYTE_HOST = os.getenv("AIRBYTE_HOST", "localhost")
AIRBYTE_PORT = int(os.getenv("AIRBYTE_PORT", 8000))
AIRBYTE_CONNECTION_ID = os.getenv("AIRBYTE_CONNECTION_ID")
AIRBYTE_USERNAME = os.getenv("AIRBYTE_USERNAME", "airbyte")
AIRBYTE_PASSWORD = os.getenv("AIRBYTE_PASSWORD", "password")
# Airbyte con abctl (1.x) no acepta usuario/contraseña en la API: se usa el token de aplicación
# (Client-Id / Client-Secret de `abctl local credentials`). Si no están, se usa la autenticación básica.
AIRBYTE_CLIENT_ID = os.getenv("AIRBYTE_CLIENT_ID")
AIRBYTE_CLIENT_SECRET = os.getenv("AIRBYTE_CLIENT_SECRET")
DBT_PROJECT_DIR = Path(__file__).parent.parent / "dbt"
DBT_PROFILES_DIR = (
    DBT_PROJECT_DIR
    if (DBT_PROJECT_DIR / "profiles.yml").exists()
    else Path.home() / ".dbt"
)


class AirbyteTokenAuth(httpx.Auth):
    """Token de aplicación de Airbyte; dura 15 min, se renueva cada 10 (los syncs largos lo superan)."""

    def __init__(self, base_url: str):
        self.base_url = base_url
        self.token = None
        self.obtained = 0.0

    def auth_flow(self, request):
        if self.token is None or time.time() - self.obtained > 600:
            response = httpx.post(
                f"{self.base_url}/applications/token",
                json={"client_id": AIRBYTE_CLIENT_ID, "client_secret": AIRBYTE_CLIENT_SECRET},
                timeout=30,
            )
            response.raise_for_status()
            self.token = response.json()["access_token"]
            self.obtained = time.time()
        request.headers["Authorization"] = f"Bearer {self.token}"
        yield request


@task(name="Extract and Load with Airbyte", retries=2, retry_delay_seconds=60)
def extract_and_load():
    """Extrae datos de MySQL y carga en MotherDuck via Airbyte"""
    logger = get_run_logger()
    base_url = f"http://{AIRBYTE_HOST}:{AIRBYTE_PORT}/api/v1"

    logger.info(f"Iniciando sync de Airbyte para connection {AIRBYTE_CONNECTION_ID}")

    if AIRBYTE_CLIENT_ID and AIRBYTE_CLIENT_SECRET:
        auth = AirbyteTokenAuth(base_url)
    else:
        auth = (AIRBYTE_USERNAME, AIRBYTE_PASSWORD)

    with httpx.Client(timeout=30, auth=auth) as client:
        response = client.post(
            f"{base_url}/connections/sync", json={"connectionId": AIRBYTE_CONNECTION_ID}
        )
        if response.status_code == 409:
            logger.warning("Ya hay un sync en curso, esperando que termine...")
            # Obtener el job activo
            jobs_response = client.post(
                f"{base_url}/jobs/list",
                json={
                    "configTypes": ["sync"],
                    "configId": AIRBYTE_CONNECTION_ID,
                    "pagination": {"pageSize": 1},
                },
            )
            jobs_response.raise_for_status()
            job_id = jobs_response.json()["jobs"][0]["job"]["id"]
            logger.info(f"Job activo encontrado: {job_id}")
        else:
            response.raise_for_status()
            response_data = response.json()
            logger.info(f"Sync response: {response_data}")
            job_id = response_data["job"]["id"]
            logger.info(f"Job {job_id} iniciado")

        # Esperar a que el job termine
        while True:
            status_response = client.post(f"{base_url}/jobs/get", json={"id": job_id})
            status_response.raise_for_status()
            status = status_response.json()["job"]["status"]
            logger.info(f"Job {job_id} status: {status}")

            if status == "succeeded":
                logger.info("Sync completado exitosamente")
                return job_id
            elif status in ("failed", "cancelled"):
                raise RuntimeError(f"Airbyte job {job_id} terminó con status: {status}")

            time.sleep(10)


@task(name="Transform with dbt")
def transform(select: str = None):
    """Ejecuta transformaciones dbt"""
    logger = get_run_logger()

    commands = ["dbt deps"]

    if select:
        commands.append(f"dbt run --select {select}")
    else:
        commands.append("dbt run")

    logger.info(f"Ejecutando dbt en {DBT_PROJECT_DIR}")

    result = DbtCoreOperation(
        commands=commands,
        project_dir=str(DBT_PROJECT_DIR),
        profiles_dir=str(DBT_PROFILES_DIR),
    ).run()

    return result


@task(name="Test with dbt")
def test_data(select: str = None):
    """Ejecuta tests de dbt"""
    logger = get_run_logger()

    if select:
        command = f"dbt test --select {select}"
    else:
        command = "dbt test"

    logger.info(f"Ejecutando tests dbt")

    result = DbtCoreOperation(
        commands=[command],
        project_dir=str(DBT_PROJECT_DIR),
        profiles_dir=str(DBT_PROFILES_DIR),
    ).run()

    return result


@task(name="Generate dbt docs")
def generate_docs():
    """Genera documentación de dbt"""
    result = DbtCoreOperation(
        commands=["dbt docs generate"],
        project_dir=str(DBT_PROJECT_DIR),
        profiles_dir=str(DBT_PROFILES_DIR),
    ).run()

    return result


@flow(name="Ecommerce ELT Pipeline")
def ecommerce_pipeline(
    run_extract: bool = True,
    run_transform: bool = True,
    run_tests: bool = True,
    run_docs: bool = False,
    dbt_select: Optional[str] = None,
):
    """
    Pipeline completo de ELT para Maven Fuzzy Factory

    Args:
        run_extract: Si ejecutar extracción de Airbyte
        run_transform: Si ejecutar transformaciones dbt
        run_tests: Si ejecutar tests de dbt
        run_docs: Si generar documentación
        dbt_select: Selector de modelos dbt (ej: "staging", "marts")
    """
    logger = get_run_logger()
    logger.info("Iniciando pipeline ELT de Maven Fuzzy Factory")

    records_synced = 0

    # 1. Extract & Load
    if run_extract:
        records_synced = extract_and_load()

    # 2. Transform
    if run_transform:
        transform(select=dbt_select)

    # 3. Test
    if run_tests:
        test_data(select=dbt_select)

    # 4. Documentation
    if run_docs:
        generate_docs()

    logger.info("Pipeline completado exitosamente!")

    return {"records_synced": records_synced, "status": "success"}


@flow(name="dbt Only Pipeline")
def dbt_only_pipeline(select: Optional[str] = None, run_tests: bool = True):
    """Pipeline que solo ejecuta dbt (sin Airbyte)"""
    transform(select=select)
    if run_tests:
        test_data(select=select)


if __name__ == "__main__":
    # Opción 1: Ejecutar una vez
    # ecommerce_pipeline()

    # Opción 2: Ejecutar solo dbt
    # dbt_only_pipeline()

    # Opción 3: Servir con schedule
    ecommerce_pipeline.serve(
        name="ecommerce-daily",
        cron="0 6 * * *",  # Diario a las 6am
        parameters={
            "run_extract": True,
            "run_transform": True,
            "run_tests": True,
            "run_docs": False,
        },
    )
