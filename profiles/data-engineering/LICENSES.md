# Licencias y procedencia - perfil `data-engineering`

Comprobado el **2026-12-17** contra metadatos de Arch Linux oficial, AUR RPC/PKGBUILD,
PyPI JSON y archivos LICENSE upstream. El perfil activo (`profile.yaml`) solo usa
paquetes **FOSS** de repos oficiales Arch; no contiene `Unknown` ni paquetes propietarios.
No se aceptan binarios propietarios en el repositorio.

## Workflows, scripts y fixtures

Los archivos bajo `workflows/` (scripts Python/bash, proyecto dbt y fixtures CSV) son
material propio del perfil para el proyecto Zankouria. Los fixtures son datos sinteticos
de 24 ventas, 5 clientes y 5 filas sucias, sin datos personales ni descargas externas; no
se redistribuye ningun dataset de terceros. Las dependencias que se instalan en venv
aislado para ejecutarlos (`duckdb`, `polars`, `pyarrow`, `pandas`, `dbt-core`,
`dbt-duckdb`, `pyspark`/Spark) conservan sus licencias FOSS respectivas (MIT,
Apache-2.0, BSD-3-Clause) y no se copian al repositorio. `requirements-local.txt` solo
fija versiones observadas en la validacion local; no empaqueta wheels.

## Criterio de clasificación

- **FOSS**: licencias libres/permitidas o copyleft reconocidas (MIT, BSD, Apache-2.0,
  GPL/LGPL/AGPL, PostgreSQL, dominio público, `LicenseRef-Java`, `LicenseRef-JupyterLab`,
  `LicenseRef-Sqlite`, `custom` de NumPy con componentes FOSS).
- **Mixed**: combinación de componente FOSS y licencia/EULA propietaria (p. ej.
  `beekeeper-studio`: `GPL-3.0-only AND LicenseRef-BeekeeperStudioApplicationEULA`).
- **Proprietary**: software o servicio de pago/cerrado (TablePlus, DataGrip, Navicat,
  DBeaver Enterprise, Metabase Pro/Cloud, Snowflake, BigQuery, Databricks, dbt Cloud,
  Confluent Cloud, Grafana Cloud, etc.).
- **Unknown**: prohibido en perfil activo y catálogo verificado. Las entradas dudosas se
  dejan fuera o en `unverified_or_pending` (p. ej. discrepancia AUR MIT vs PyPI
  Apache-2.0 de `deltalake`; no se usa en perfil activo).

## Licencias verificadas (entradas principales)

| Entrada | Licencia raw | Clase | Redistribución / notas |
|---|---|---|---|
| `jupyterlab` | `LicenseRef-JupyterLab` | FOSS | Upstream LICENSE BSD-3-Clause; activos npm empaquetados pueden requerir avisos adicionales; conservar NOTICE/licencias. |
| `python-numpy` | `custom` | FOSS | Upstream BSD-3-Clause con licencias de componentes incluidos; conservar avisos. |
| `python-pandas` | `BSD-3-Clause` | FOSS | Conservar copyright/aviso BSD. |
| `python-polars`, `python-polars-runtime-*` | `MIT` | FOSS | Conservar aviso MIT. |
| `python-duckdb`, `duckdb` | `MIT` | FOSS | Copyright DuckDB Foundation; conservar aviso MIT. |
| `arrow`, `python-pyarrow`, `python-arrow-adbc` | `Apache-2.0` | FOSS | Conservar LICENSE y NOTICE; incluye dependencias Apache/BSD/MIT. |
| `python-sqlalchemy`, `python-alembic`, `sqlfluff`, `uv` | `MIT` / `Apache-2.0`+`MIT` | FOSS | `uv` dual Apache-2.0/MIT; conservar avisos. |
| `python-matplotlib` | `Bitstream-Vera`, `CC0-1.0`, `LicenseRef-Public-Domain`, `MIT`, `OFL-1.1`, `PSF-2.0` | FOSS | Múltiples licencias FOSS; conservar avisos y fuentes de fuentes. |
| `python-scipy`, `python-scikit-learn`, `python-seaborn`, `python-dask`, `python-distributed`, `pgcli` | `BSD-3-Clause` | FOSS | Conservar aviso BSD. |
| `python-psycopg`, `python-psycopg2` | `LGPL-3.0-only` / `LGPL-3.0-or-later` | FOSS | Enlace dinámico; conservar aviso y ofrecer fuentes si se redistribuye. |
| `python-pymysql`, `python-openpyxl`, `python-plotly` | `MIT` | FOSS | Conservar aviso MIT. |
| `sqlite` | `LicenseRef-Sqlite` | FOSS | Dominio público. |
| `sqlitebrowser` | `GPL-3.0-only` | FOSS | Copyleft; redistribución con fuentes. |
| `postgresql` | `PostgreSQL` | FOSS | Licencia PostgreSQL permisiva; conservar aviso. |
| `mariadb`, `mariadb-clients` | `GPL-2.0-only` | FOSS | Copyleft; redistribución con fuentes. |
| `mysql-workbench` | `GPL-2.0-or-later` | FOSS | Copyleft; pesado, catalog-only. |
| `dbeaver` | `Apache-2.0` | FOSS | CE; Enterprise propietario excluido. |
| `kafka` | `Apache-2.0` | FOSS | Conservar LICENSE/NOTICE; broker local. |
| `jre17-openjdk-headless`, `jre21-openjdk-headless`, `jre25-openjdk-headless`, `jdk17-openjdk` | `LicenseRef-Java` | FOSS | OpenJDK GPL-2.0-with-Classpath-exception; conservar avisos; binarios oficiales Arch. |
| `prometheus`, `prometheus-node-exporter` | `Apache-2.0` | FOSS | Conservar LICENSE/NOTICE. |
| `grafana` | `AGPL`, `Apache` | FOSS | Copyleft AGPL para servidor; componentes Apache; pesado, catalog-only. |
| `loki` | `AGPL-3.0-only`, `Apache-2.0` | FOSS | Copyleft AGPL; catalog-only. |
| `grafana-alloy` | `Apache-2.0` | FOSS | Conservar avisos; catalog-only. |
| `python-ipykernel`, `jupyter-notebook`, `python-ipywidgets`, `python-streamlit` | BSD-3-Clause / Apache-2.0 | FOSS | Conservar avisos; `streamlit` catalog-only. |

## Herramientas upstream (PyPI, no empaquetadas en Arch)

| Entrada | Versión verificada | Licencia | Clase | Notas de redistribución |
|---|---|---|---|---|
| `apache-spark` | 4.3.0 | `Apache-2.0` | FOSS | Tarball upstream; conservar LICENSE/NOTICE; AUR `apache-spark` 4.3.0-1 Apache-2.0 no admisible; no se redistribuye en el repo; opcional no activo en `upstream_components`, no ejecutado. |
| `dbt-core` | 1.12.8 (PyPI) / 2.0.15-1 (AUR) | `Apache-2.0` | FOSS | Codigo OSS Apache-2.0; la distribucion comercial dbt Fusion/Cloud tiene licencia de producto aparte y se excluye; usar PyPI en venv (probado con fixture); opcional no activo. |
| `dbt-duckdb` | 1.12.0 | `Apache-2.0` | FOSS | PyPI; conservar aviso; adaptador local. |
| `dbt-postgres` | 1.11.0 | `Apache-2.0` | FOSS | Clasificador PyPI Apache Software License; conservar aviso. |
| `dbt-trino` | 1.12.0 | `Apache-2.0` | FOSS | Clasificador PyPI Apache; requiere servidor Trino local/no incluido. |
| `great-expectations` | 1.25.0 | `Apache-2.0` | FOSS | LICENSE upstream Apache-2.0; GX Cloud excluido. |
| `pandera` | 0.37.0 | `MIT` | FOSS | Conservar aviso MIT; AUR VCS no admisible. |
| `openlineage-python` | 1.56.0 | `Apache-2.0` | FOSS | Conservar aviso; backend local. |
| `mlflow` | 3.18.2 | `Apache-2.0` | FOSS | Clasificador PyPI Apache; Databricks managed excluido; AUR OOD. |
| `apache-airflow` | 3.4.1 | `Apache-2.0` | FOSS | Conservar aviso; Astronomer/cloud excluido. |
| `dagster` | 1.13.34 | `Apache-2.0` | FOSS | Conservar aviso; Dagster Cloud excluido. |
| `prefect` | 3.9.8 | `Apache-2.0` | FOSS | Conservar aviso; Prefect Cloud excluido. |
| `sqlmesh` | 0.237.0 | `Apache-2.0` | FOSS | Clasificador PyPI Apache; SQLMesh Cloud excluido. |
| `ray` | 2.61.0 | `Apache-2.0` | FOSS | PyPI; Anyscale/Ray Cloud excluido; AUR 0 votos. |
| `pyiceberg` | 0.12.0 | `Apache-2.0` | FOSS | PyPI; catálogos cloud de pago excluidos. |
| `deltalake` | 1.7.0 | `Apache-2.0` (PyPI) / `MIT` (AUR) | FOSS | **Discrepancia de licencia** AUR vs PyPI; no usar en perfil activo hasta aclarar; catalog-only. |
| `kafka-python` | 3.0.13 | `Apache-2.0` | FOSS | PyPI; AUR OOD. |
| `confluent-kafka` | 2.16.2 | `Apache-2.0` | FOSS | Cliente libre; Confluent Cloud excluido. |
| `apache-superset` | 6.1.0 | `Apache-2.0` | FOSS | PyPI; Superset Cloud/presidio excluido; catalog-only. |
| `ydata-profiling` | 4.18.4 | `MIT` | FOSS | Incompatible Python <3.14; excluido del perfil activo. |

## AUR revisado (no admisible en perfil activo)

| Paquete AUR | Versión | Licencia | Clase | Estado |
|---|---|---|---|---|
| `apache-spark` | 4.3.0-1 | `Apache-2.0` | FOSS | Propuesta no admisible; pin Java <=17; usar upstream. |
| `dbt-core` | 2.0.15-1 | `Apache-2.0` | FOSS | Propuesta no admisible; v2 Rust alpha, 1 voto. |
| `clickhouse` | 26.8.2.7-1 | `Apache` | FOSS | Propuesta no admisible; 24 votos; ClickHouse Cloud excluido. |
| `apache-flink` | 2.1.0_2.12-1 | `Apache` | FOSS | OOD; no admisible. |
| `hadoop` | 3.5.0-1 | `Apache` | FOSS | 84 votos; pesado; no admisible. |
| `datasette` | 0.65.6-1 | `Apache-2.0` | FOSS | 3 votos; no admisible. |
| `litecli` | 1.17.1-2 | `BSD` | FOSS | 11 votos; no admisible. |
| `usql` | 0.21.6-1 | `MIT` | FOSS | 12 votos; no admisible. |
| `harlequin` | 2.18.0-1 | `MIT` | FOSS | 2 votos; no admisible. |
| `adminer` | 6.3.2-1 | `Apache-2.0`, `GPL-2.0-only` | FOSS | 90 votos; requiere PHP; no admisible. |
| `pgadmin4` | 9.14-1 | `PostgreSQL` | FOSS | 4 votos; no admisible. |
| `metabase` | 0.66.1-1 | `AGPL` | FOSS | 2 votos; Metabase Pro/Cloud excluido; no admisible. |
| `beekeeper-studio` | 1:6.1.2-1 | `GPL-3.0-only AND LicenseRef-BeekeeperStudioApplicationEULA` | **Mixed** | Excluido por Mixed + AUR. |
| `python-ray` | 2.61.0-1 | `Apache-2.0` | FOSS | 0 votos; no admisible. |
| `python-kafka` | 3.0.4-1 | `Apache-2.0` | FOSS | OOD; no admisible. |
| `python-confluent-kafka` | 2.13.2-1 | `Apache-2.0` | FOSS | OOD; no admisible. |
| `python-deltalake` | 1.7.0-1 | `MIT` (AUR) | FOSS | Discrepancia con PyPI Apache-2.0; no admisible. |
| `python-mlflow` | 3.6.0-2 | `Apache-2.0` | FOSS | OOD; no admisible. |
| `python-sqlmesh` | 0.209.0-4 | `Apache-2.0` | FOSS | 1 voto; no admisible. |
| `python-pandera-git` | VCS | `MIT` | FOSS | VCS; no admisible. |
| `superset-venv` | 6.1.0-1 | `Apache-2.0` | FOSS | 1 voto; no admisible. |
| `minio` | 2025.10.15-1 | `AGPL-3.0-or-later` | FOSS | 3 votos, sin maintainer/OOD; MinIO comercial/cloud excluido. |

## Exclusiones comerciales/propietarias

- Clientes/IDE propietarios: **TablePlus**, **DataGrip**, **Navicat**, **DBeaver
  Enterprise**, **Metabase Pro/Cloud**.
- Servicios cloud de pago: **Snowflake**, **BigQuery**, **Databricks**, **dbt Cloud**,
  **Confluent Cloud**, **Grafana Cloud**, **GX Cloud**, **Prefect Cloud**, **Dagster
  Cloud**, **Astronomer/Airflow gestionado**, **Ray/Anyscale Cloud**, **ClickHouse
  Cloud**, **Trino Cloud**, **Superset Cloud**. También se excluyen los adaptadores dbt
  cloud (`dbt-snowflake`, `dbt-bigquery`) y drivers/plugins propietarios de DBeaver.
- No se incluye ningún paquete con `license_class: Unknown` ni se presenta como
  disponible nada no verificado en las fuentes del 2026-12-17.
- `spark` (AUR) no es Apache Spark: es un cliente de mensajería Ignite Realtime; se
  documenta como trampa de nombre y no se usa.
