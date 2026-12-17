# Perfil `data-engineering` (Data Science y Data Engineering)

Manifiesto del perfil de Ciencia de Datos e Ingeniería de Datos de Zankouria Linux,
conforme al contrato común de perfiles `schema_version: "1.0"` de Agente 1
(`profiles/README.md`, `profiles/schema/profile.schema.json`,
`profiles/validate_profiles.py`). El perfil es **opcional** (`default_enabled: false`),
**CPU-first**, **FOSS-first** y no depende de servicios cloud de pago. Stack principal:
JupyterLab, NumPy, Pandas, Polars, DuckDB, PyArrow/Arrow, SQLAlchemy, SQLite, Dask y uv;
los módulos pesados o upstream (Spark, dbt, Kafka, DBeaver, observabilidad) están separados.

## Archivos

| Archivo | Contenido |
|---|---|
| `profile.yaml` | Manifiesto plano consumible por el contrato central 1.0 (paquetes verificados en el catálogo central). |
| `catalog.yaml` | Catálogo propio de evidencia: paquetes oficiales Arch, propuestas AUR revisadas, herramientas upstream (PyPI), exclusiones comerciales y entradas no verificadas/incompatibles. Fecha de comprobación: **2026-12-17**. |
| `subprofiles.yaml` | Propuesta modular de subperfiles/grupos (Data Science, Data Engineering, SQL and Analytics, Distributed Processing, Streaming, Data Observability y JVM 17 compartido). Todos `default_enabled: false`. |
| `COMPATIBILITY.md` | Compatibilidad Python/nativa, ABI, Arrow/Parquet, Java/Spark/Kafka, arquitecturas y coexistencia con AI/ML y Base. |
| `LICENSES.md` | Clasificación de licencias, redistribución, clientes libres vs comerciales y exclusiones. |

## Estado del contrato y modularidad

El schema central 1.0 (`additionalProperties: false`) solo admite un `profile.yaml` plano
por perfil; no tiene un campo de grupos/subperfiles. Por eso:

- `profile.yaml` incluye únicamente el núcleo contract-valid del perfil, usando paquetes
  oficiales `core`/`extra` que están en el catálogo verificado central de Agente 1.
- `subprofiles.yaml` define los grupos modulares como **presets documentados** para una
  futura extensión del schema/instalador. Cada grupo tiene `default_enabled: false`,
  `depends_on`, `conflicts_with`, `packages`, `hardware_requirements`, `warnings` y
  `documentation`. No se instala nada automáticamente.
- Las herramientas pesadas o no oficiales (Spark, dbt, DBeaver, PostgreSQL/MariaDB
  servidores, Kafka, Prometheus/Grafana, clientes Python upstream) están separadas en
  subperfiles y/o en `catalog.yaml`, no metidas en un único grupo pesado.
- Si falta un paquete oficial real en el catálogo verificado central (por ejemplo
  `python-polars-runtime-64`, `jre17-openjdk-headless`, `sqlfluff`, `pgcli`,
  `python-alembic`, `python-pymysql`, `dbeaver`), queda registrado como
  `central_catalog_status: pending_request` en `catalog.yaml` y en el informe de
  evidencia; no se inventa disponibilidad ni se modifica el catálogo de Agente 1.

## Inventario real (2026-12-17)

Fuentes: API oficial de Arch Linux (`https://archlinux.org/packages/search/json/` y
`/packages/<repo>/<arch>/<pkg>/json/`), RPC v5/PKGBUILD de AUR, JSON API de PyPI,
documentación oficial de Apache Spark y LICENSE de upstream. Evidencia cruda en
`agent-06-evidence/arch/`, `aur/`, `pypi/` y `upstream/`.

### Núcleo Data Science / Data Engineering (oficial Arch, FOSS)

| Paquete | Fuente | Versión Arch | Licencia (raw Arch) | Clase | Instalado aprox. | Rol | Notas |
|---|---|---|---|---|---|---|---|
| `jupyterlab` | extra | 4.7.0-1 | `LicenseRef-JupyterLab` | FOSS | 38,1 MB | required (Data Science) | Upstream BSD-3-Clause; activos npm con avisos FOSS; servidor local. |
| `python-numpy` | extra | 2.5.5-1 | `custom` | FOSS | 52,0 MB | required | Upstream BSD-3-Clause; binario x86_64 contra BLAS/LAPACK y Python del sistema. |
| `python-pandas` | extra | 2.3.3-7 | `BSD-3-Clause` | FOSS | 115,7 MB | required | Depende de numpy; PyPI upstream 3.1.2 vs Arch 2.3.3 (no mezclar). |
| `python-polars` | extra | 2.1.0-1 | `MIT` | FOSS | 14,0 MB | required | Depende del proveedor virtual `python-polars-runtime`. |
| `python-polars-runtime-{32,64,compat}` | extra | 2.1.0-1 | `MIT` | FOSS | ~178 MB cada uno | required (elegir uno) | `64` recomendado para datasets grandes; `compat` para CPU antiguas; `32` estándar. |
| `python-duckdb` | extra | 2.0.1-1 | `MIT` | FOSS | 74,6 MB | required | Motor embebido; soporte Parquet/Arrow opcional; ABI Python sistema. |
| `duckdb` | extra | 2.0.1-1 | `MIT` | FOSS | 139,1 MB | required | CLI local; sin servidor ni Java. |
| `arrow` | extra | 26.0.1-5 | `Apache-2.0` | FOSS | 46,1 MB | dependencia nativa | C++ Arrow/Parquet; 24 deps nativas (aws-sdk-cpp, grpc, protobuf…); no requiere servicios cloud. |
| `python-pyarrow` | extra | 26.0.1-1 | `Apache-2.0` | FOSS | 20,5 MB | required | Enlazado a `arrow` 26.0.1 y Python sistema; Parquet/Feather/IPC. |
| `python-sqlalchemy` | extra | 2.0.54-1 | `MIT` | FOSS | 29,0 MB | recommended | Drivers PostgreSQL/MySQL separados. |
| `python-alembic` | extra | 1.20.1-1 | `MIT` | FOSS | 3,6 MB | optional | Migraciones locales; pendiente catálogo central. |
| `sqlfluff` | extra | 4.6.0-1 | `MIT` | FOSS | 36,7 MB | optional | Linter/formatter SQL local; pendiente catálogo central. |
| `uv` | extra | 0.13.17-1 | `Apache-2.0`, `MIT` | FOSS | 51,1 MB | recommended | Crea venvs aislados para dbt/calidad/clientes upstream. |
| `python-arrow-adbc` | extra | 25-1 | `Apache-2.0` | FOSS | 2,3 MB | optional | Conectividad ADBC/Arrow local. |

### SQL, clientes y servidores

| Paquete | Fuente | Versión | Licencia | Clase | Instalado | Rol | Notas |
|---|---|---|---|---|---|---|---|
| `sqlite` | core | 3.55.0-1 | `LicenseRef-Sqlite` | FOSS | 16,5 MB | required (SQL) | Dominio público; CLI y librería. |
| `sqlitebrowser` | extra | 3.13.1-3 | `GPL-3.0-only` | FOSS | 5,3 MB | recommended | GUI Qt5; requiere entorno gráfico. |
| `pgcli` | extra | 4.7.1-1 | `BSD-3-Clause` | FOSS | 0,97 MB | optional | Cliente PostgreSQL CLI; pendiente catálogo central. |
| `python-psycopg` | extra | 3.3.10-1 | `LGPL-3.0-only` | FOSS | 4,6 MB | optional | Driver psycopg3; no instala servidor. |
| `python-psycopg2` | extra | 2.9.13-1 | `LGPL-3.0-or-later` | FOSS | 0,73 MB | catalog-only | Driver legacy; preferir psycopg3. |
| `python-pymysql` | extra | 1.2.4-1 | `MIT` | FOSS | 0,55 MB | optional | Cliente MySQL/MariaDB puro Python; pendiente catálogo central. |
| `postgresql` | extra | 18.7-1 | `PostgreSQL` | FOSS | 75,2 MB | optional | Servidor local pesado; no necesario para clientes. |
| `mariadb` | extra | 13.1.2-1 | `GPL-2.0-only` | FOSS | 224,6 MB | optional | Servidor local muy pesado. |
| `mariadb-clients` | extra | 13.1.2-1 | `GPL-2.0-only` | FOSS | 37,9 MB | optional | CLI MySQL/MariaDB; pendiente catálogo central. |
| `dbeaver` | extra | 26.3.0-1 | `Apache-2.0` | FOSS | 143,3 MB | optional | CE; requiere `java-runtime>=21` (JRE21 +154 MB) y GUI; pendiente catálogo central. |
| `mysql-workbench` | extra | 8.0.47-6 | `GPL-2.0-or-later` | FOSS | 76,7 MB | catalog-only | 62 dependencias; específico MySQL; pesado. |

Clientes comerciales/propietarios **excluidos**: TablePlus, DataGrip, Navicat, DBeaver
Enterprise, Metabase Pro/Cloud. No se incluyen binarios propietarios.

### Procesamiento distribuido, streaming y Java

| Entrada | Fuente | Versión | Licencia | Clase | Tamaño | Rol | Notas |
|---|---|---|---|---|---|---|---|
| `python-dask` | extra | 2026.11.0-1 | `BSD-3-Clause` | FOSS | 23,6 MB | required (Distributed) | Paralelismo local/distribuido sin JVM. |
| `python-distributed` | extra | 2026.11.0-1 | `BSD-3-Clause` | FOSS | 9,7 MB | required (Distributed) | Scheduler Dask local/red. |
| `jre17-openjdk-headless` | extra | 17.0.21.1.u2-1 | `LicenseRef-Java` | FOSS | 131,4 MB | required (JVM 17) | Provee `java-runtime-headless=17`; pendiente catálogo central. |
| `jdk17-openjdk` | extra | 17.0.21.1.u2-1 | `LicenseRef-Java` | FOSS | 444,9 MB | catalog-only | JDK completo; solo compilación; no necesario para ejecutar Spark. |
| `apache-spark` | upstream (tarball Apache 4.3.0) | 4.3.0 | `Apache-2.0` | FOSS | tarball 561.204.042 B (~535 MiB) + `/opt` | optional (Distributed) | **No oficial Arch**; AUR `apache-spark` 4.3.0-1 (57 votos) fija `java-runtime-headless<=17` y no es admisible en perfil activo; Spark 4.3 soporta Java 17/21/25, Scala 2.13, Python 3.11+; instalar manual/venv. Ojo: AUR `spark` es un cliente de mensajería, no Spark. |
| `kafka` | extra | 4.4.0-1 | `Apache-2.0` | FOSS | 140,5 MB | required (Streaming) | Depende de `java-runtime>=11`; usar JRE17 compartida; sin Confluent Cloud. |
| `kafka-python` | upstream PyPI | 3.0.13 | `Apache-2.0` | FOSS | null | optional | Cliente Python local en venv; AUR `python-kafka` OOD. |
| `confluent-kafka` | upstream PyPI | 2.16.2 | `Apache-2.0` | FOSS | null | optional | Cliente libre con librdkafka en venv; no requiere Confluent Cloud. |
| `ray` | upstream PyPI | 2.61.0 | `Apache-2.0` | FOSS | null | catalog-only | AUR `python-ray` 0 votos; no incluido en subperfil activo. |
| `apache-flink` / `hadoop` | AUR revisado | 2.1.0_2.12-1 / 3.5.0-1 | `Apache` | FOSS | null | no admisible | Propuestas AUR (Flink OOD); no incluidas. |

### dbt y orquestación (upstream, venv aislado)

| Entrada | Fuente | Versión | Licencia | Clase | Notas |
|---|---|---|---|---|---|
| `dbt-core` | upstream PyPI (1.12.8) / AUR (2.0.15-1) | 1.12.8 / 2.0.15-1 | `Apache-2.0` | FOSS | AUR v2 es Rust/Fusion alpha (1 voto) y no admisible; distribución comercial dbt Fusion/Cloud con licencia de producto aparte excluida. Usar PyPI 1.12.x en venv `uv` con adaptadores. |
| `dbt-duckdb` | upstream PyPI | 1.12.0 | `Apache-2.0` | FOSS | Python >=3.11; local DuckDB; venv aislado. |
| `dbt-postgres` | upstream PyPI | 1.11.0 | `Apache-2.0` | FOSS | Python >=3.10; PostgreSQL local; venv aislado. |
| `dbt-trino` | upstream PyPI | 1.12.0 | `Apache-2.0` | FOSS | Requiere servidor Trino (no incluido); opcional. |
| `sqlmesh` | upstream PyPI | 0.237.0 | `Apache-2.0` | FOSS | AUR `python-sqlmesh` 0.209.0-4 no admisible; alternativa dbt-compatible; catalog-only. |
| `apache-airflow` / `dagster` / `prefect` | upstream PyPI | 3.4.1 / 1.13.34 / 3.9.8 | `Apache-2.0` | FOSS | Orquestación pesada; solo catalogada, no en subperfiles activos; Python 3.14 compatible según metadata PyPI. |

### Formatos de tabla y clientes de catálogo (upstream)

`pyiceberg` 0.12.0 (Apache-2.0), `deltalake` 1.7.0 (Apache-2.0 según PyPI; AUR declara MIT,
discrepancia documentada) y `python-arrow-adbc` (oficial extra) cubren formatos de tabla
locales; catálogos cloud de pago (Iceberg/Delta gestionados) quedan excluidos. `ydata-profiling`
4.18.4 (MIT) exige Python `<3.14` y es **incompatible** con el Python 3.14.10 actual; se
excluye del perfil activo.

### Observabilidad de datos

| Entrada | Fuente | Versión | Licencia | Clase | Tamaño | Notas |
|---|---|---|---|---|---|---|
| `prometheus` | extra | 3.17.0-1 | `Apache-2.0` | FOSS | 211,7 MB | Métricas locales; opcional. |
| `prometheus-node-exporter` | extra | 1.13.1-1 | `Apache-2.0` | FOSS | 19,3 MB | Exporter local; pendiente catálogo central. |
| `grafana` | extra | 13.4.0-1 | `AGPL`, `Apache` | FOSS | 723,1 MB | Muy pesado; catalog-only; Grafana Cloud excluido. |
| `loki` | extra | 3.6.6-1 | `AGPL-3.0-only`, `Apache-2.0` | FOSS | 223,8 MB | Logs locales pesados; catalog-only. |
| `grafana-alloy` | extra | 1.22.1-1 | `Apache-2.0` | FOSS | 415,2 MB | Colector OTel pesado; catalog-only; usar extra estable, no extra-testing. |
| `great-expectations` | upstream PyPI | 1.25.0 | `Apache-2.0` | FOSS | null | Calidad de datos; Python >=3.10,<3.15 (3.14 OK); venv; GX Cloud excluido. |
| `pandera` | upstream PyPI | 0.37.0 | `MIT` | FOSS | null | Validación pandas/polars; venv; AUR VCS no admisible. |
| `openlineage-python` | upstream PyPI | 1.56.0 | `Apache-2.0` | FOSS | null | Linaje; requiere backend local (Marquez no incluido). |
| `mlflow` | upstream PyPI | 3.18.2 | `Apache-2.0` | FOSS | null | Tracking local; AUR OOD no admisible; Databricks managed excluido. |

## Subperfiles modulares propuestos (`subprofiles.yaml`)

Todos con `default_enabled: false`; no se seleccionan automáticamente. `profile.yaml` no
puede expresar grupos con el schema 1.0 actual.

| Subperfil | `depends_on` | Paquetes principales | Impacto / avisos |
|---|---|---|---|
| `data-science` | — | `jupyterlab`, `python-numpy`, `python-pandas`, `python-polars`, `python-polars-runtime-64`, `python-matplotlib`, `python-scipy`, `python-scikit-learn`, `python-seaborn`, `python-plotly`, `python-ipywidgets`, `python-openpyxl` | ~8 GB disco; runtime Polars añade ~178 MB; sin GPU. |
| `data-engineering-core` | — | `python-duckdb`, `duckdb`, `python-pyarrow`, `python-sqlalchemy`, `python-alembic`, `sqlfluff`, `uv`, `python-arrow-adbc`, `dbt-core`, `dbt-duckdb`, `dbt-postgres` | dbt/adaptadores upstream en venv `uv`; Arrow nativo ~67 MB; sin cloud. |
| `sql-analytics` | — | `sqlite`, `sqlitebrowser`, `pgcli`, `python-psycopg`, `python-pymysql`, `postgresql`, `mariadb`, `mariadb-clients`, `dbeaver`, `jre21-openjdk-headless` | DBeaver CE + JRE21 ~297 MB; servidores locales opcionales pesados. |
| `jvm-runtime` | — | `jre17-openjdk-headless` | ~131 MB; compartido por Distributed y Streaming para no duplicar Java. |
| `distributed-processing` | `jvm-runtime` | `python-dask`, `python-distributed`, `apache-spark` (upstream opcional) | Spark tarball ~535 MiB + `/opt` + JRE17; requiere >=8 GB RAM recomendados; instalación manual no cubierta. |
| `streaming` | `jvm-runtime` | `kafka`, `kafka-python` (opcional), `confluent-kafka` (opcional) | Kafka ~140 MB + JRE17 ~131 MB; clientes en venv; sin Confluent Cloud. |
| `data-observability` | — | `prometheus`, `prometheus-node-exporter`, `great-expectations`, `pandera`, `openlineage-python`, `mlflow` | Upstream en venv; Prometheus opcional ~212 MB; Grafana/Loki/Alloy pesados fuera del subperfil. |

`profile.yaml` incluye solo el núcleo contract-valid de Data Science/Data Engineering/SQL
ligero; los paquetes pendientes de catálogo central o pesados se activan mediante los
subperfiles cuando el contrato/instalador los soporte. La deduplicación entre perfiles y
subperfiles es por nombre; `jvm-runtime` evita duplicar Java 17.

## Uso previsto

```bash
# Validación central (cuando el contrato de Agente 1 esté integrado en el repo)
python3 profiles/validate_profiles.py validate
python3 profiles/validate_profiles.py resolve --profile data-engineering --json
# Pruebas de este perfil (autocontenidas)
python3 -m unittest tests/ci/test_profile_data_engineering.py -v
```

- No instalar paquetes Python upstream con `pip` en el Python del sistema Arch: usar
  `uv venv` / `uv pip install` o `python -m venv` en un entorno aislado.
- No instalar drivers GPU ni stacks CUDA/ROCm/oneAPI desde este perfil; los add-ons GPU
  se seleccionan explícitamente y no forman parte de Data Science/Data Engineering.
- Spark/dbt/clientes upstream no están cubiertos por el instalador 0.1; son rutas
  manuales/venv documentadas.

## Limitaciones honestas

- `profile.yaml` es un manifiesto de contrato, no una promesa de instalación probada en
  hardware real; no se ha ejecutado instalación completa ni build de paquetes.
- El catálogo central de Agente 1 (`profiles/catalog/verified-packages.yaml`, 252 paquetes,
  `checked_at: 2026-12-17`) se consultó al cerrar este perfil: los 19 paquetes de
  `profile.yaml` están incluidos con `source` y `license_class` coincidentes (validado con
  `validate_profile_document` y `load_catalog` de Agente 1). Las entradas oficiales
  ausentes del catálogo central (`python-polars-runtime-{32,64,compat}`,
  `jre17-openjdk-headless`, `jre21-openjdk-headless`, `sqlfluff`, `pgcli`,
  `python-alembic`, `python-pymysql`, `dbeaver`, `mariadb-clients`, `mysql-workbench`,
  `prometheus-node-exporter`, `loki`, `grafana-alloy`, `python-plotly`,
  `python-ipywidgets`, `python-streamlit`) quedan como `pending_request` en
  `catalog.yaml` y se piden en seguimiento; no se modificó el catálogo común ni se
  inventó disponibilidad.
- No se asume compatibilidad binaria de wheels PyPI con el `arrow`/Python del sistema:
  se separan por entorno. `ydata-profiling` es incompatible con Python 3.14 actual.
- Apache Spark no está empaquetado en Arch oficial; el AUR `apache-spark` no es admisible
  en perfil activo y su pin `<=17` obliga a JRE 17 si se usara esa vía. La ruta upstream
  manual es la documentada.
- Licencias y versiones son las observadas en las fuentes el **2026-12-17**; Arch es
  rolling y pueden cambiar.
