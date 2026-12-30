# Perfil `data-engineering` (Data Science y Data Engineering)

Manifiesto del perfil de Ciencia de Datos e Ingenieria de Datos de Zankouria Linux,
conforme al contrato comun de perfiles `schema_version: "1.0"` de Agente 1
(`profiles/README.md`, `profiles/schema/profile.schema.json`,
`profiles/validate_profiles.py`). El perfil es **opcional** (`default_enabled: false`),
**CPU-first**, **FOSS-first** y no depende de servicios cloud de pago. Stack principal:
JupyterLab, NumPy, Pandas, Polars, DuckDB, PyArrow/Arrow, SQLAlchemy, SQLite, Dask y uv;
los modulos pesados o upstream (Spark, dbt, Kafka, DBeaver, calidad/observabilidad) estan
separados en subperfiles y `upstream_components`.

## Archivos

| Archivo | Contenido |
|---|---|
| `profile.yaml` | Manifiesto plano consumible por el contrato central 1.0; **solo** paquetes verificados en el catalogo central. |
| `catalog.yaml` | Catalogo propio de evidencia: paquetes oficiales Arch, propuestas AUR revisadas, herramientas upstream (PyPI), exclusiones comerciales y entradas no verificadas/incompatibles. Fecha de comprobacion: **2026-12-17**. |
| `subprofiles.yaml` | Propuesta modular con 7 subperfiles (Data Science, Data Engineering, SQL and Analytics, Local Processing, Distributed Processing, Streaming, Data Quality) y `upstream_components` opcionales no activos. Todos `default_enabled: false`, sin paquetes duplicados. |
| `PENDING_CATALOG.md` | Propuesta de paquetes oficiales Arch pendientes en el catalogo central y componentes upstream opcionales; no modifica el catalogo central. |
| `workflows/` | Ejemplos reproducibles locales con fixtures pequenos: lectura Parquet, consulta DuckDB, transformacion Polars, pipeline local, calidad de datos, proyecto dbt con fixture y Spark local mode (upstream opcional). |
| `COMPATIBILITY.md` | Compatibilidad Python 3.14/nativa, ABI, Arrow/Parquet, Java/Spark/Kafka, arquitecturas, coexistencia con AI/ML y resultados de ejecucion real. |
| `LICENSES.md` | Clasificacion de licencias, redistribucion, clientes libres vs comerciales, fixtures y exclusiones. |

## Estado del contrato y modularidad

El schema central 1.0 (`additionalProperties: false`) solo admite un `profile.yaml` plano
por perfil; no tiene un campo de grupos/subperfiles. Por eso:

- `profile.yaml` incluye solo el nucleo contract-valid del perfil (19 paquetes),
  usando paquetes oficiales `core`/`extra` que estan en el catalogo verificado central
  con `source` y `license_class` coincidentes.
- `subprofiles.yaml` define 7 grupos modulares como **presets documentados** para una
  futura extension del schema/instalador. Cada grupo tiene `default_enabled: false`,
  `depends_on`, `conflicts_with`, `packages`, `hardware_requirements`, `warnings` y
  `documentation`. No se instala nada automaticamente ni hay paquetes duplicados entre
  subperfiles.
- Los componentes upstream (Spark, dbt, clientes Kafka, Great Expectations/Pandera,
  OpenLineage/MLflow, orquestadores) estan en la seccion separada
  `upstream_components` con `role: optional`: **no** son `required` ni activos si no
  estan en el catalogo verificado central.
- Los paquetes oficiales Arch que aun no estan en el catalogo central
  (`python-polars-runtime-*`, `python-alembic`, `sqlfluff`, `pgcli`, `python-pymysql`,
  `mariadb-clients`, `dbeaver`, `jre17/21-openjdk-headless`, `python-plotly`,
  `python-ipywidgets`) quedan como `pending_request` en `catalog.yaml` y propuestos en
  `PENDING_CATALOG.md`; no se modifica el catalogo central ni se inventa disponibilidad.

## Inventario real (2026-12-17)

Fuentes: API oficial de Arch Linux (`https://archlinux.org/packages/search/json/` y
`/packages/<repo>/<arch>/<pkg>/json/`), RPC v5/PKGBUILD de AUR, JSON API de PyPI,
documentacion oficial de Apache Spark y LICENSE de upstream. Evidencia cruda y de
ejecucion en `agent-06-evidence/` del ciclo de revision.

### Nucleo Data Science / Data Engineering (oficial Arch, FOSS)

| Paquete | Fuente | Version Arch | Licencia (raw Arch) | Clase | Instalado aprox. | Rol | Notas |
|---|---|---|---|---|---|---|---|
| `jupyterlab` | extra | 4.7.0-1 | `LicenseRef-JupyterLab` | FOSS | 38,1 MB | required (Data Science) | Upstream BSD-3-Clause; activos npm con avisos FOSS; servidor local. |
| `python-numpy` | extra | 2.5.5-1 | `custom` | FOSS | 52,0 MB | required | Upstream BSD-3-Clause; binario x86_64 contra BLAS/LAPACK y Python del sistema. |
| `python-pandas` | extra | 2.3.3-7 | `BSD-3-Clause` | FOSS | 115,7 MB | required | Depende de numpy; PyPI upstream 3.1.2 vs Arch 2.3.3 (no mezclar). |
| `python-polars` | extra | 2.1.0-1 | `MIT` | FOSS | 14,0 MB | required (Local Processing) | Depende del proveedor virtual `python-polars-runtime`. |
| `python-polars-runtime-{32,64,compat}` | extra | 2.1.0-1 | `MIT` | FOSS | ~178 MB cada uno | required (elegir uno) | `64` recomendado para datasets grandes; `compat` para CPU antiguas; `32` estandar; pendiente catalogo central. |
| `python-duckdb` | extra | 2.0.1-1 | `MIT` | FOSS | 74,6 MB | required | Motor embebido; soporte Parquet/Arrow opcional; ABI Python sistema. |
| `duckdb` | extra | 2.0.1-1 | `MIT` | FOSS | 139,1 MB | required | CLI local; sin servidor ni Java. |
| `arrow` | extra | 26.0.1-5 | `Apache-2.0` | FOSS | 46,1 MB | dependencia nativa | C++ Arrow/Parquet; 24 deps nativas (aws-sdk-cpp, grpc, protobuf...); no requiere servicios cloud. |
| `python-pyarrow` | extra | 26.0.1-1 | `Apache-2.0` | FOSS | 20,5 MB | required | Enlazado a `arrow` 26.0.1 y Python sistema; Parquet/Feather/IPC. |
| `python-sqlalchemy` | extra | 2.0.54-1 | `MIT` | FOSS | 29,0 MB | recommended | Drivers PostgreSQL/MySQL separados. |
| `python-alembic` | extra | 1.20.1-1 | `MIT` | FOSS | 3,6 MB | optional | Migraciones locales; pendiente catalogo central. |
| `sqlfluff` | extra | 4.6.0-1 | `MIT` | FOSS | 36,7 MB | required (Data Quality) | Linter/formatter SQL local; pendiente catalogo central. |
| `uv` | extra | 0.13.17-1 | `Apache-2.0`, `MIT` | FOSS | 51,1 MB | recommended | Crea venvs aislados para dbt/calidad/clientes upstream. |
| `python-arrow-adbc` | extra | 25-1 | `Apache-2.0` | FOSS | 2,3 MB | optional | Conectividad ADBC/Arrow local. |

### SQL, clientes y servidores

| Paquete | Fuente | Version | Licencia | Clase | Instalado | Rol | Notas |
|---|---|---|---|---|---|---|---|
| `sqlite` | core | 3.55.0-1 | `LicenseRef-Sqlite` | FOSS | 16,5 MB | required (SQL) | Dominio publico; CLI y libreria. |
| `sqlitebrowser` | extra | 3.13.1-3 | `GPL-3.0-only` | FOSS | 5,3 MB | recommended | GUI Qt5; requiere entorno grafico. |
| `pgcli` | extra | 4.7.1-1 | `BSD-3-Clause` | FOSS | 0,97 MB | optional | Cliente PostgreSQL CLI; pendiente catalogo central. |
| `python-psycopg` | extra | 3.3.10-1 | `LGPL-3.0-only` | FOSS | 4,6 MB | optional | Driver psycopg3; no instala servidor. |
| `python-psycopg2` | extra | 2.9.13-1 | `LGPL-3.0-or-later` | FOSS | 0,73 MB | catalog-only | Driver legacy; preferir psycopg3. |
| `python-pymysql` | extra | 1.2.4-1 | `MIT` | FOSS | 0,55 MB | optional | Cliente MySQL/MariaDB puro Python; pendiente catalogo central. |
| `postgresql` | extra | 18.7-1 | `PostgreSQL` | FOSS | 75,2 MB | optional | Servidor local pesado; no necesario para clientes. |
| `mariadb` | extra | 13.1.2-1 | `GPL-2.0-only` | FOSS | 224,6 MB | optional | Servidor local muy pesado. |
| `mariadb-clients` | extra | 13.1.2-1 | `GPL-2.0-only` | FOSS | 37,9 MB | optional | CLI MySQL/MariaDB; pendiente catalogo central. |
| `dbeaver` | extra | 26.3.0-1 | `Apache-2.0` | FOSS | 143,3 MB | optional | CE; requiere `java-runtime>=21` (JRE21 +154 MB) y GUI; pendiente catalogo central. |
| `mysql-workbench` | extra | 8.0.47-6 | `GPL-2.0-or-later` | FOSS | 76,7 MB | catalog-only | 62 dependencias; especifico MySQL; pesado. |

Clientes comerciales/propietarios **excluidos**: TablePlus, DataGrip, Navicat, DBeaver
Enterprise, Metabase Pro/Cloud. No se incluyen binarios propietarios.

### Procesamiento distribuido, streaming y Java

| Entrada | Fuente | Version | Licencia | Clase | Tamano | Rol | Notas |
|---|---|---|---|---|---|---|---|
| `python-dask` | extra | 2026.11.0-1 | `BSD-3-Clause` | FOSS | 23,6 MB | required (Distributed) | Paralelismo local/distribuido sin JVM. |
| `python-distributed` | extra | 2026.11.0-1 | `BSD-3-Clause` | FOSS | 9,7 MB | required (Distributed) | Scheduler Dask local/red. |
| `jre17-openjdk-headless` | extra | 17.0.21.1.u2-1 | `LicenseRef-Java` | FOSS | 131,4 MB | recommended (Streaming) | Provee `java-runtime-headless=17`; pendiente catalogo central; compartible con Spark upstream. |
| `jdk17-openjdk` | extra | 17.0.21.1.u2-1 | `LicenseRef-Java` | FOSS | 444,9 MB | catalog-only | JDK completo; solo compilacion; no necesario para ejecutar Spark. |
| `apache-spark` | upstream (tarball Apache 4.3.0) | 4.3.0 | `Apache-2.0` | FOSS | tarball 561.204.042 B (~535 MiB) + `/opt` | optional upstream no activo | **No oficial Arch**; AUR `apache-spark` 4.3.0-1 (57 votos) fija `java-runtime-headless<=17` y no es admisible en perfil activo; Spark 4.3 soporta Java 17/21/25, Scala 2.13, Python 3.11+; instalar manual/venv. Ojo: AUR `spark` es un cliente de mensajeria, no Spark. |
| `kafka` | extra | 4.4.0-1 | `Apache-2.0` | FOSS | 140,5 MB | required (Streaming) | Depende de `java-runtime>=11`; usar JRE17 recomendada; sin Confluent Cloud. |
| `kafka-python` | upstream PyPI | 3.0.13 | `Apache-2.0` | FOSS | null | optional upstream no activo | Cliente Python local en venv; AUR `python-kafka` OOD. |
| `confluent-kafka` | upstream PyPI | 2.16.2 | `Apache-2.0` | FOSS | null | optional upstream no activo | Cliente libre con librdkafka en venv; no requiere Confluent Cloud. |
| `ray` | upstream PyPI | 2.61.0 | `Apache-2.0` | FOSS | null | catalog-only | AUR `python-ray` 0 votos; no incluido en subperfil activo. |
| `apache-flink` / `hadoop` | AUR revisado | 2.1.0_2.12-1 / 3.5.0-1 | `Apache` | FOSS | null | no admisible | Propuestas AUR (Flink OOD); no incluidas. |

### dbt y orquestacion (upstream, venv aislado)

| Entrada | Fuente | Version | Licencia | Clase | Notas |
|---|---|---|---|---|---|
| `dbt-core` | upstream PyPI (1.12.8) / AUR (2.0.15-1) | 1.12.8 / 2.0.15-1 | `Apache-2.0` | FOSS | AUR v2 es Rust/Fusion alpha (1 voto) y no admisible; distribucion comercial dbt Fusion/Cloud con licencia de producto aparte excluida. Usar PyPI 1.12.x en venv `uv` con adaptadores. |
| `dbt-duckdb` | upstream PyPI | 1.12.0 | `Apache-2.0` | FOSS | Python >=3.11; local DuckDB; venv aislado; probado con fixture. |
| `dbt-postgres` | upstream PyPI | 1.11.0 | `Apache-2.0` | FOSS | Python >=3.10; PostgreSQL local; venv aislado. |
| `dbt-trino` | upstream PyPI | 1.12.0 | `Apache-2.0` | FOSS | Requiere servidor Trino (no incluido); opcional. |
| `sqlmesh` | upstream PyPI | 0.237.0 | `Apache-2.0` | FOSS | AUR `python-sqlmesh` 0.209.0-4 no admisible; alternativa dbt-compatible; catalog-only. |
| `apache-airflow` / `dagster` / `prefect` | upstream PyPI | 3.4.1 / 1.13.34 / 3.9.8 | `Apache-2.0` | FOSS | Orquestacion pesada; solo catalogada, no en subperfiles activos; Python 3.14 compatible segun metadata PyPI. |

### Formatos de tabla y clientes de catalogo (upstream)

`pyiceberg` 0.12.0 (Apache-2.0), `deltalake` 1.7.0 (Apache-2.0 segun PyPI; AUR declara MIT,
discrepancia documentada) y `python-arrow-adbc` (oficial extra) cubren formatos de tabla
locales; catalogos cloud de pago (Iceberg/Delta gestionados) quedan excluidos. `ydata-profiling`
4.18.4 (MIT) exige Python `<3.14` y es **incompatible** con el Python 3.14.10 actual; se
excluye del perfil activo.

### Calidad de datos, linaje y observabilidad

| Entrada | Fuente | Version | Licencia | Clase | Tamano | Notas |
|---|---|---|---|---|---|---|
| `sqlfluff` | extra | 4.6.0-1 | `MIT` | FOSS | 36,7 MB | Linter/formatter SQL local; pendiente catalogo central. |
| `great-expectations` | upstream PyPI | 1.25.0 | `Apache-2.0` | FOSS | null | Calidad de datos; Python >=3.10,<3.15 (3.14 OK); venv; GX Cloud excluido. |
| `pandera` | upstream PyPI | 0.37.0 | `MIT` | FOSS | null | Validacion pandas/polars; venv; AUR VCS no admisible. |
| `openlineage-python` | upstream PyPI | 1.56.0 | `Apache-2.0` | FOSS | null | Linaje; requiere backend local (Marquez no incluido). |
| `mlflow` | upstream PyPI | 3.18.2 | `Apache-2.0` | FOSS | null | Tracking local; AUR OOD no admisible; Databricks managed excluido. |
| `prometheus` | extra | 3.17.0-1 | `Apache-2.0` | FOSS | 211,7 MB | Metricas locales; catalog-only (no incluido en subperfil activo). |
| `prometheus-node-exporter` | extra | 1.13.1-1 | `Apache-2.0` | FOSS | 19,3 MB | Exporter local; pendiente catalogo central; no incluido en subperfil activo. |
| `grafana` | extra | 13.4.0-1 | `AGPL`, `Apache` | FOSS | 723,1 MB | Muy pesado; catalog-only; Grafana Cloud excluido. |
| `loki` | extra | 3.6.6-1 | `AGPL-3.0-only`, `Apache-2.0` | FOSS | 223,8 MB | Logs locales pesados; catalog-only. |
| `grafana-alloy` | extra | 1.22.1-1 | `Apache-2.0` | FOSS | 415,2 MB | Colector OTel pesado; catalog-only; usar extra estable, no extra-testing. |

## Subperfiles modulares propuestos (`subprofiles.yaml`)

Todos con `default_enabled: false`; no se seleccionan automaticamente. `profile.yaml` no
puede expresar grupos con el schema 1.0 actual. Los paquetes de `packages` son oficiales
Arch (los marcados *pendiente central* aun no estan en el catalogo verificado central y
se proponen en `PENDING_CATALOG.md`). Los componentes upstream no activos viven en
`upstream_components` con `role: optional`.

| Subperfil | Proposito | Paquetes principales | Impacto / avisos |
|---|---|---|---|
| `data-science` | Data Science | `jupyterlab`, `python-numpy`, `python-pandas`, `python-scipy`, `python-matplotlib`, `python-seaborn`, `python-scikit-learn`, `python-openpyxl`, `python-plotly`*, `python-ipywidgets`* | Notebooks y estadistica local; sin GPU; `plotly`/`ipywidgets` pendientes de catalogo central. |
| `data-engineering` | Data Engineering | `uv`, `python-sqlalchemy`, `python-alembic`*, `python-arrow-adbc` | Entorno aislado y SQL local; dbt/orquestadores solo como upstream opcional documentado. |
| `local-processing` | Local Processing | `python-duckdb`, `duckdb`, `python-pyarrow`, `arrow`, `python-polars`, `python-polars-runtime-64`* | Motores columnar locales sin servidor; elegir un unico runtime Polars; sin cloud. |
| `sql-analytics` | SQL and Analytics | `sqlite`, `sqlitebrowser`, `python-psycopg`, `pgcli`*, `python-pymysql`*, `postgresql`, `mariadb`, `mariadb-clients`*, `dbeaver`*, `jre21-openjdk-headless`* | Clientes y servidores locales opcionales pesados; DBeaver CE + JRE21 ~297 MB; sin cloud. |
| `distributed-processing` | Distributed Processing | `python-dask`, `python-distributed` | ~33 MB sin JVM; Spark upstream ~535 MiB + JRE solo como componente opcional documentado no activo. |
| `streaming` | Streaming | `kafka`, `jre17-openjdk-headless`* | Kafka local KRaft ~140 MB + JRE17 ~131 MB; clientes Python upstream en venv separado; sin Confluent Cloud. |
| `data-quality` | Data Quality | `sqlfluff`* | Lint SQL local; checks reproducibles en `workflows/data_quality_checks.py`; Great Expectations/Pandera/OpenLineage/MLflow solo upstream opcional en venv. |

`*` = paquete oficial Arch pendiente de incorporacion al catalogo verificado central
(ver `PENDING_CATALOG.md`); no instalable aun mediante el resolutor central.

## Workflows reproducibles (`workflows/`)

Validados en entorno temporal aislado (Python 3.14.10, venv en `/tmp`, sin instalar en
el host ni usar sudo):

- `read_parquet.py`, `duckdb_query.py`, `polars_transform.py`, `local_pipeline.py` y
  `data_quality_checks.py`: ejecutados con fixtures de 24 ventas / 5 clientes; todos los
  controles pasaron (total `828.83`; fixture sucio detectado con rc=1).
- `dbt_project/`: ejecutado como upstream opcional en venv aislado con `dbt-core 1.12.8`
  + `dbt-duckdb 1.12.0`; 2 seeds, 3 modelos y 9 tests pasaron (DuckDB local, 12 filas,
  total `828.83`).
- `spark_local/`: script y runner preparados y compilados sintacticamente; **no
  ejecutado** porque Apache Spark upstream requiere tarball ~535 MiB y JRE 17/21/25
  separado (el host tenia Java 27, fuera de la matriz documentada). Clasificado como
  componente con recursos adicionales; no se afirma disponibilidad empaquetada.

Ver `workflows/README.md` para comandos y detalles.

## Uso previsto

```bash
# Validacion central
python3 profiles/validate_profiles.py validate
python3 profiles/validate_profiles.py resolve --profile data-engineering --json
# Pruebas de este perfil (autocontenidas)
python3 -m unittest tests/ci/test_profile_data_engineering.py -v
# Workflows locales en venv aislado temporal
python3 -m venv /tmp/zk-de-venv
/tmp/zk-de-venv/bin/pip install --no-cache-dir -r profiles/data-engineering/workflows/requirements-local.txt
profiles/data-engineering/workflows/run_workflows.sh /tmp/zk-de-run /tmp/zk-de-venv/bin/python
```

- No instalar paquetes Python upstream con `pip` en el Python del sistema Arch: usar
  `uv venv` / `uv pip install` o `python -m venv` en un entorno aislado.
- No instalar drivers GPU ni stacks CUDA/ROCm/oneAPI desde este perfil; los add-ons GPU
  se seleccionan explicitamente y no forman parte de Data Science/Data Engineering.
- Spark/dbt/clientes upstream no estan cubiertos por el instalador 0.1; son rutas
  manuales/venv documentadas.

## Limitaciones honestas

- `profile.yaml` es un manifiesto de contrato, no una promesa de instalacion probada en
  hardware real; no se ha ejecutado instalacion completa con pacman ni build de paquetes.
- El catalogo central (`profiles/catalog/verified-packages.yaml`, 261 paquetes:
  260 tras M-11 + `firefox`, `checked_at: 2026-12-30`) se consulto al cerrar este perfil: los 19 paquetes de
  `profile.yaml` estan incluidos con `source` y `license_class` coincidentes. Las
  entradas oficiales ausentes del catalogo central quedan como `pending_request` en
  `catalog.yaml` y se proponen en `PENDING_CATALOG.md`; no se modifico el catalogo
  comun ni se invento disponibilidad.
- Los subperfiles son propuestas documentadas no consumidas por el instalador central;
  los paquetes oficiales pendientes de catalogo central no se instalan via resolutor.
- No se asume compatibilidad binaria de wheels PyPI con el `arrow`/Python del sistema:
  se separan por entorno. `ydata-profiling` es incompatible con Python 3.14 actual.
- Apache Spark no esta empaquetado en Arch oficial; el AUR `apache-spark` no es admisible
  en perfil activo; la ruta upstream manual es la documentada y no se ejecuto en esta
  validacion (recursos adicionales).
- Las ejecuciones reales usaron venv temporales con red para instalar wheels PyPI; los
  resultados no son benchmarks ni prueba de rendimiento, solo control funcional de
  fixtures pequenos.
- Licencias y versiones son las observadas en las fuentes el **2026-12-17**; Arch es
  rolling y pueden cambiar.
