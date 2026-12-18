# Compatibilidad - perfil `data-engineering`

Comprobado el **2026-12-17** contra Arch Linux oficial (API de paquetes), PyPI JSON,
documentacion upstream y ejecuciones reales en venv temporales aislados. Entorno local
de referencia: Arch rolling, Python **3.14.10**, `x86_64`; el perfil declara
`architectures: ["x86_64"]` porque los paquetes nativos de Arch usados (`python-numpy`,
`python-pandas`, `python-polars`, `python-polars-runtime-*`, `python-duckdb`, `arrow`,
`python-pyarrow`, `python-scipy`, `python-scikit-learn`, `sqlitebrowser`, `dbeaver`, JRE,
Kafka) son `x86_64` o `any`; no se asume soporte `aarch64` en este perfil.

## Python del sistema vs entornos aislados

- Arch instala los paquetes Python oficiales contra el interprete del sistema
  (`python` 3.14.x) y sus ABI nativas. **No mezclar** paquetes `pacman` con wheels PyPI
  en el mismo `site-packages`; el perfil prohibe `pip install` global.
- Herramientas solo-PyPI (dbt, adaptadores, Great Expectations, Pandera, OpenLineage,
  MLflow, Airflow/Dagster/Prefect, SQLMesh, Ray, PyIceberg, Delta Lake, clientes Kafka,
  Superset) se instalan en **venv aislado con `uv`** (recomendado) o `python -m venv`.
  El instalador 0.1 no las instala automaticamente.
- `uv` 0.13.17 (extra, Apache-2.0/MIT) y `python-virtualenv` 21.14.7 (extra, MIT) son
  alternativas oficiales para crear entornos; el subperfil usa `uv` para evitar
  duplicidad.
- Wheels PyPI verificadas para Python 3.14 (`cp314` o stable ABI) en ejecucion real:
  `numpy 2.5.5` (`cp314`), `pandas 3.1.2` (`cp314`), `pyarrow 26.0.1` (`cp314`),
  `duckdb 2.0.1` (`cp312-abi3`), `polars 2.2.0` (`py3-none-any`) con
  `polars-runtime-32 2.2.0` (`cp311-abi3`) descargado por PyPI. En Arch se usan
  `python-polars` + `python-polars-runtime-{32,64,compat}` 2.1.0; no mezclar ambas
  variantes en un mismo interprete. `scipy 1.18.1` y `scikit-learn 1.10.0` tienen
  wheels `cp314` segun PyPI.
- `ydata-profiling 4.18.4` declara `requires_python >=3.10,<3.14`: **incompatible** con
  Python 3.14.10 actual; excluido del perfil activo.
- `dbt-core` PyPI 1.12.8 requiere Python >=3.10; `dbt-duckdb` 1.12.0 >=3.11;
  `dbt-postgres` 1.11.0 >=3.10; `great-expectations` 1.25.0 >=3.10,<3.15; `pandera` 0.37.0
  >=3.10; `mlflow` 3.18.2 >=3.10; `openlineage-python` 1.56.0 >=3.10; `apache-airflow`
  3.4.1 >=3.11,!=3.15.*; `dagster` 1.13.34 >=3.11,<3.15; `prefect` 3.9.8 >=3.11,<3.16;
  `ray` 2.61.0 >=3.10; `pyiceberg` 0.12.0 >=3.10,<4; `deltalake` 1.7.0 >=3.11. Todas
  son compatibles con 3.14 **en venv aislado** salvo `ydata-profiling`.
- **Ejecucion real dbt (Python 3.14.10, venv temporal)**: `dbt-core 1.12.8` +
  `dbt-duckdb 1.12.0` se instalaron desde PyPI y ejecutaron el proyecto de
  `workflows/dbt_project/` con exito: 2 seeds, 3 modelos y 9 tests `PASS` en DuckDB
  local (12 filas, ingreso `828.83`). La instalacion construyo
  `dbt-core-experimental-parser 2.0.15` desde sdist, por lo que requiere toolchain de
  compilacion disponible en el entorno de instalacion; no es paquete Arch y no esta
  cubierto por el instalador 0.1. AUR `dbt-core` 2.0.15-1 es Rust/Fusion alpha y no
  admisible.
- **Aislamiento de ABI**: los workflows locales se ejecutaron en un venv temporal en
  `/tmp` (sin instalar nada en el Python del host ni usar sudo). Los paquetes Arch y las
  wheels PyPI quedan en interpretes distintos. El runner `run_workflows.sh` rechaza
  ejecutarse si `sys.prefix == sys.base_prefix` (Python no aislado).

## Arrow / Parquet / DuckDB / Polars (nativo)

- `arrow` 26.0.1-5 (extra, C++/Parquet) provee `parquet-cpp`; arrastra 24 dependencias
  nativas (aws-sdk-cpp, grpc, protobuf, thrift, re2, simdjson, snappy, lz4, zstd, etc.).
  Aunque incluye SDKs cloud, el uso local de Parquet/Arrow no requiere credenciales ni
  servicios de pago.
- `python-pyarrow` 26.0.1-1 depende exactamente de `arrow` 26.0.1 y del Python del
  sistema; una wheel PyPI de pyarrow en un venv es independiente y no debe cargar el
  `libarrow` del sistema si hay mezcla de versiones.
- `python-duckdb` 2.0.1-1 enlaza `libstdc++`/`glibc` y Python 3.14; `duckdb` CLI 2.0.1-1
  es independiente de Python. DuckDB lee/escribe Parquet nativamente y opcionalmente
  integra `python-pyarrow`/`python-pandas`.
- `python-polars` 2.1.0 depende del proveedor virtual `python-polars-runtime`; instalar
  **exactamente una** variante: `python-polars-runtime-64` (recomendada para datasets
  grandes), `python-polars-runtime-32` (indice estandar) o `python-polars-runtime-compat`
  (CPU antiguas). Las tres ocupan ~178 MB instalados. No estan aun en el catalogo central
  de Agente 1 (pendiente de solicitud); sin runtime seleccionado, pacman pedira proveedor.
- Formatos de tabla opcionales: `pyiceberg` 0.12.0 y `deltalake` 1.7.0 son solo PyPI
  (venv); `deltalake` tiene discrepancia de licencia AUR (MIT) vs PyPI (Apache-2.0), por
  eso queda catalog-only hasta aclarar.
- **Ejecucion real Parquet/DuckDB/Polars (Python 3.14.10, venv temporal)**: se genero
  Parquet desde el fixture CSV y se releio con PyArrow 26.0.1, Polars 2.2.0 y Pandas
  3.1.2; DuckDB 2.0.1 ejecuto SQL local y escribio 9 filas diarias por region en Parquet;
  Polars 2.2.0 hizo join `m:1`, agregacion y Parquet (12 grupos). Todos los controles de
  filas/importes (`828.83`) pasaron; no son benchmarks.

## Java, Spark y Kafka

- **Apache Spark 4.3.0** (upstream, Apache-2.0): documentacion oficial soporta
  **Java 17/21/25**, Scala 2.13 y **Python 3.11+**. El tarball oficial
  `spark-4.3.0-bin-hadoop3.tgz` mide **561.204.042 bytes (~535 MiB)**; el paquete AUR
  `apache-spark` 4.3.0-1 (57 votos, sin OOD) declara
  `depends=('inetutils' 'java-runtime-headless<=17')`, es decir, **fija Java <=17**;
  ademas AUR no es admisible en perfil activo segun el contrato. Se documenta JRE 17
  oficial (`jre17-openjdk-headless` 17.0.21.1.u2-1, ~131 MB instalados) para alinear con
  Spark y Kafka. `jdk17-openjdk` (~445 MB) solo es necesario para compilar, no para
  ejecutar. Spark **no esta en el catalogo central**: queda en `upstream_components`
  como `optional` no activo.
- Spark no esta en repos oficiales Arch; su instalacion upstream manual (tarball +
  `/opt` o venv) no esta cubierta por el instalador 0.1. PySpark se usa desde
  `/opt/apache-spark/python` con `PYTHONPATH` o venv aislado; requiere `pandas`,
  `pyarrow` y `numpy` compatibles. Prever **>=3 GB disco** (tarball + extraccion) y
  **>=8 GB RAM** recomendados para uso local; no requiere GPU. El paquete AUR `spark`
  3.0.2-3 es un cliente de mensajeria Ignite Realtime, **no** Apache Spark.
- **Spark no ejecutado**: el script `workflows/spark_local/spark_local.py` compilo y el
  runner fallo de forma controlada (`pyspark not available`, rc=2/127) sin descargar el
  tarball de ~535 MiB. El host de validacion tenia OpenJDK 27, fuera de la matriz
  documentada de Spark (17/21/25); Java debe instalarse por separado del entorno Python.
  Clasificado como componente que requiere recursos adicionales.
- **Kafka 4.4.0-1** (extra, Apache-2.0, ~140 MB instalados) depende de
  `java-runtime>=11` segun Arch; upstream recomienda Java 17/21. Con
  `jre17-openjdk-headless` (~131 MB, pendiente de catalogo central) se cubre sin instalar
  JDK completo. Kafka no incluye cliente Python: `kafka-python` 3.0.13 y
  `confluent-kafka` 2.16.2 son PyPI en venv separado y quedan como upstream opcional no
  activo.
- **DBeaver CE 26.3.0-1** (extra, Apache-2.0) declara `java-runtime>=21` y ~143 MB
  instalados; requiere `jre21-openjdk-headless` (~154 MB, pendiente de catalogo central)
  y GUI; ~297 MB con JRE.
- **JRE 21** (`jre21-openjdk-headless` 21.0.13.1.u2-1) y **JRE 25**
  (`jre25-openjdk-headless` 25.0.5.1.u2-1, ~184 MB) existen en extra; solo se usa JRE21
  para DBeaver. **JRE 27** (`jre-openjdk-headless` 27.0.1.1.u4-1, ~184 MB) existe pero
  no se selecciona para Spark/Kafka por no ser la version alineada/documentada.

## Coexistencia con Base y AI/ML

- `profile.yaml` declara `depends_on: ["base"]` y `conflicts_with: []`; no se ha asumido
  conflicto con `ai-ml` ni con otros perfiles. La deduplicacion entre perfiles es por
  nombre y rol mas fuerte; si AI/ML y Data Engineering comparten `python-numpy`,
  `python-scipy`, `python-pandas` o `python-scikit-learn`, deben tener el mismo `source`
  y `license_class` en el catalogo central (ambos `extra`/`FOSS`), y el resolutor los
  deduplica.
- Este perfil **no incluye** drivers ni stacks GPU (`cuda`, `rocm-*`, `nvidia-*`,
  `intel-oneapi-*`, etc.); los add-ons GPU son independientes y de seleccion explicita.
  `requires_gpu: false`, `gpu_vendors: []`.
- No se asume que AI/ML instale las mismas versiones de Python/paquetes; si se combinan,
  el resolutor debe verificar el catalogo comun. La instalacion de paquetes Python en el
  sistema es responsabilidad de pacman; las herramientas upstream van en venv separado
  por proyecto para evitar colisiones con AI/ML.
- Base: el perfil no modifica `pacman.conf`, no instala firmware/drivers, no requiere
  `[multilib]`, no usa paquetes `zankouria` nuevos ni cambia el instalador/CLI.

## Arquitecturas, hardware y sistema

- Arquitectura declarada: `x86_64`. RAM minima del manifiesto: 4 GB; disco minimo:
  10 GB para el nucleo. Los subperfiles/paquetes opcionales elevan el impacto: Polars
  runtime ~178 MB, `arrow`+`pyarrow` ~67 MB mas deps, DBeaver+JRE21 ~297 MB, Kafka+JRE17
  ~271 MB, Spark upstream ~535 MiB de tarball + extraccion + JRE, Prometheus ~212 MB,
  Grafana ~723 MB, Loki ~224 MB, Alloy ~415 MB, PostgreSQL ~75 MB, MariaDB ~225 MB.
- Sin GPU: todo el perfil es CPU; no hay dependencias CUDA/ROCm/oneAPI.
- Sin servicios cloud de pago: se excluyen Snowflake, BigQuery, Databricks, dbt Cloud,
  Confluent Cloud, Grafana Cloud, GX Cloud, Prefect/Dagster/Airflow gestionados, Ray/
  Anyscale Cloud, ClickHouse/Trino/Superset Cloud y adaptadores dbt cloud. Los componentes
  OSS locales (DuckDB, Polars, PyArrow, Spark local, Kafka local, Prometheus local) no
  requieren cuenta ni pago.
- No se probo instalacion completa con pacman ni build de paquetes en hardware real; las
  cifras son tamanos de paquetes Arch (`installed_size_bytes`) y del tarball Spark
  verificado por HEAD. Las pruebas reales de workflows son funcionales sobre fixtures
  pequenos en venv aislado.
