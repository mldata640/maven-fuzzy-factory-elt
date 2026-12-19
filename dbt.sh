#!/usr/bin/env bash
# Ejecuta dbt del proyecto Maven Fuzzy Factory con la imagen dbt-multi:1.9 (../dbt/Dockerfile).
# Uso: ./dbt.sh debug | deps | build | run --select marts | test ...
cd "$(dirname "$0")"
exec docker run --rm -u 1000:1000 --env-file .env \
  -e DBT_PROFILES_DIR=/usr/app/dbt -e DBT_SEND_ANONYMOUS_USAGE_STATS=False \
  -v "$PWD/dbt":/usr/app/dbt -w /usr/app/dbt dbt-multi:1.9 "$@"
