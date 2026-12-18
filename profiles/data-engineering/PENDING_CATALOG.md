# Propuestas pendientes de catalogo central — perfil `data-engineering`

Fecha de verificacion: **2026-12-17**. Este documento es una propuesta del perfil; no modifica
`profiles/catalog/verified-packages.yaml`, `profiles/schema/**` ni
`profiles/validate_profiles.py` (propiedad de Agent 1/3). `profile.yaml` activo solo usa
paquetes ya presentes en el catalogo central con `source` y `license_class` identicos.

Los subperfiles de `subprofiles.yaml` referencian paquetes oficiales Arch que existen en
`catalog.yaml` pero aun no estan en el catalogo verificado central. Hasta que Agent 1/10
los incorporen, no son instalables mediante el resolutor central y quedan como propuesta
documentada (`central_catalog_status: pending_request`).

## Paquetes oficiales Arch pendientes de catalogo central

| Paquete | Repo | Version verificada | Licencia raw | Subperfil propuesto |
|---|---|---|---|---|
| `python-polars-runtime-64` | extra | 2.1.0-1 | MIT | local-processing (required, proveedor virtual) |
| `python-polars-runtime-32` | extra | 2.1.0-1 | MIT | alternativa de proveedor virtual |
| `python-polars-runtime-compat` | extra | 2.1.0-1 | MIT | alternativa para CPU antiguas |
| `python-alembic` | extra | 1.20.1-1 | MIT | data-engineering (optional) |
| `sqlfluff` | extra | 4.6.0-1 | MIT | data-quality (required) |
| `pgcli` | extra | 4.7.1-1 | BSD-3-Clause | sql-analytics (optional) |
| `python-pymysql` | extra | 1.2.4-1 | MIT | sql-analytics (optional) |
| `mariadb-clients` | extra | 13.1.2-1 | GPL-2.0-only | sql-analytics (optional) |
| `dbeaver` | extra | 26.3.0-1 | Apache-2.0 | sql-analytics (optional, GUI) |
| `jre21-openjdk-headless` | extra | 21.0.13.1.u2-1 | LicenseRef-Java | sql-analytics (optional, DBeaver) |
| `jre17-openjdk-headless` | extra | 17.0.21.1.u2-1 | LicenseRef-Java | streaming (recommended; compartible con Spark upstream) |
| `python-plotly` | extra | 7.2.0-1 | MIT | data-science (optional) |
| `python-ipywidgets` | extra | 8.1.9-1 | BSD-3-Clause | data-science (optional) |

Entradas adicionales oficiales catalogadas fuera de subperfiles activos por peso o
especificidad: `mysql-workbench` 8.0.47-6 (GPL-2.0-or-later), `python-streamlit`
1.68.0-1 (Apache-2.0), `prometheus-node-exporter` 1.13.1-1 (Apache-2.0), `loki`
3.6.6-1 (AGPL-3.0-only, Apache-2.0), `grafana-alloy` 1.22.1-1 (Apache-2.0). No se
proponen para el perfil activo.

## Componentes upstream opcionales (no empaquetados, no activos)

Estos componentes no estan en el catalogo central ni en `profile.yaml`; se documentan en
`subprofiles.yaml` bajo `upstream_components` con `role: optional` (nunca `required`).
Se instalan solo manualmente en un venv aislado con `uv`/`venv` cuando el usuario lo
decida. Todas las licencias son FOSS; servicios cloud gestionados de pago excluidos.

| Componente | Version verificada | Licencia | Uso opcional |
|---|---|---|---|
| `apache-spark` | 4.3.0 upstream | Apache-2.0 | Spark local mode; tarball 561204042 B (~535 MiB) + JRE 17/21/25; AUR `apache-spark` no admisible; AUR `spark` no es Spark |
| `dbt-core` | 1.12.8 PyPI | Apache-2.0 | Transformacion SQL local en venv; AUR `dbt-core` 2.0.15 alpha no admisible; dbt Cloud/Fusion excluidos |
| `dbt-duckdb` | 1.12.0 PyPI | Apache-2.0 | Adaptador local DuckDB; probado con fixture en venv temporal |
| `dbt-postgres` | 1.11.0 PyPI | Apache-2.0 | Adaptador PostgreSQL local/self-hosted |
| `dbt-trino` | 1.12.0 PyPI | Apache-2.0 | Requiere servidor Trino local no incluido |
| `kafka-python` | 3.0.13 PyPI | Apache-2.0 | Cliente Kafka Python puro en venv; AUR `python-kafka` OOD |
| `confluent-kafka` | 2.16.2 PyPI | Apache-2.0 | Cliente con librdkafka en venv; sin Confluent Cloud |
| `great-expectations` | 1.25.0 PyPI | Apache-2.0 | Validacion de datos en venv; GX Cloud excluido |
| `pandera` | 0.37.0 PyPI | MIT | Validacion pandas/polars en venv; AUR VCS no admisible |
| `openlineage-python` | 1.56.0 PyPI | Apache-2.0 | Linaje local; backend no incluido |
| `mlflow` | 3.18.2 PyPI | Apache-2.0 | Tracking local sqlite/filesystem; Databricks managed excluido; AUR OOD |
| `ray` | 2.61.0 PyPI | Apache-2.0 | Alternativa distribuida; Anyscale/Ray Cloud excluidos; AUR 0 votos |
| `pyiceberg` | 0.12.0 PyPI | Apache-2.0 | Formato de tabla local; catalogos cloud de pago excluidos |
| `apache-airflow` | 3.4.1 PyPI | Apache-2.0 | Orquestacion pesada; Astronomer/cloud excluido |
| `dagster` | 1.13.34 PyPI | Apache-2.0 | Orquestacion; Dagster Cloud excluido |
| `prefect` | 3.9.8 PyPI | Apache-2.0 | Orquestacion; Prefect Cloud excluido |
| `sqlmesh` | 0.237.0 PyPI | Apache-2.0 | Alternativa dbt-compatible; SQLMesh Cloud excluido; AUR no admisible |

## Excluidos / incompatibles

- `ydata-profiling` 4.18.4: `requires_python >=3.10,<3.14`; incompatible con Python
  3.14.10 de Arch/Zankouria actual. Excluido del perfil activo.
- `deltalake` 1.7.0: discrepancia de licencia AUR (MIT) vs PyPI (Apache-2.0) sin
  aclarar; queda solo en `catalog.yaml` y no se propone como componente activo.
- `beekeeper-studio`: Mixed GPL-3.0-only AND EULA propietaria; excluido.
- Servicios y clientes propietarios/cloud de pago (Snowflake, BigQuery, Databricks,
  dbt Cloud, Confluent Cloud, Grafana Cloud, GX Cloud, Prefect/Dagster/Airflow
  gestionados, Ray/Anyscale Cloud, ClickHouse Cloud, Trino Cloud, Superset Cloud,
  TablePlus, DataGrip, Navicat, DBeaver Enterprise, Metabase Pro/Cloud): excluidos.
- AUR no es fuente admisible en perfiles activos (`apache-spark`, `dbt-core`,
  `clickhouse`, `hadoop`, `apache-flink`, clientes Python Kafka, etc. permanecen
  documentados como no admisibles en `catalog.yaml`).
