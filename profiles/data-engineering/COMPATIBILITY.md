# Compatibilidad — perfil `data-engineering`

Comprobado el **2026-12-17** contra Arch Linux oficial (API de paquetes), PyPI JSON y
documentación upstream. Entorno local de referencia: CachyOS/Arch rolling, Python
**3.14.10**, `x86_64`; el perfil declara `architectures: ["x86_64"]` porque los paquetes
nativos de Arch usados (`python-numpy`, `python-pandas`, `python-polars`,
`python-polars-runtime-*`, `python-duckdb`, `arrow`, `python-pyarrow`, `python-scipy`,
`python-scikit-learn`, `sqlitebrowser`, `dbeaver`, JRE, Kafka) son `x86_64` o `any`; no
se asume soporte `aarch64` en este perfil.

## Python del sistema vs entornos aislados

- Arch instala los paquetes Python oficiales contra el intérprete del sistema
  (`python` 3.14.x) y sus ABI nativas. **No mezclar** paquetes `pacman` con wheels PyPI
  en el mismo `site-packages`; el perfil prohíbe `pip install` global.
- Herramientas solo-PyPI (dbt, adaptadores, Great Expectations, Pandera, OpenLineage,
  MLflow, Airflow/Dagster/Prefect, SQLMesh, Ray, PyIceberg, Delta Lake, clientes Kafka,
  Superset) se instalan en **venv aislado con `uv`** (recomendado) o `python -m venv`.
  El instalador 0.1 no las instala automáticamente.
- `uv` 0.13.17 (extra, Apache-2.0/MIT) y `python-virtualenv` 21.14.7 (extra, MIT) son
  alternativas oficiales para crear entornos; el subperfil usa `uv` para evitar duplicidad.
- Wheels PyPI verificadas para Python 3.14 (`cp314` manylinux x86_64): `numpy 2.5.5`,
  `pandas 3.1.2`, `pyarrow 26.0.1`, `scipy 1.18.1`, `scikit-learn 1.10.0`. `duckdb 2.0.1`
  publica wheel `cp312-abi3` (compatible con 3.14 por stable ABI). `polars 2.2.0` PyPI es
  `py3-none-any` y descarga runtimes nativos (`polars-runtime-*`); en Arch se usan
  `python-polars` + `python-polars-runtime-{32,64,compat}` 2.1.0.
- `ydata-profiling 4.18.4` declara `requires_python >=3.10,<3.14`: **incompatible** con
  Python 3.14.10 actual; excluido del perfil activo.
- `dbt-core` PyPI 1.12.8 requiere Python >=3.10; `dbt-duckdb` 1.12.0 >=3.11;
  `dbt-postgres` 1.11.0 >=3.10; `great-expectations` 1.25.0 >=3.10,<3.15; `pandera` 0.37.0
  >=3.10; `mlflow` 3.18.2 >=3.10; `openlineage-python` 1.56.0 >=3.10; `apache-airflow`
  3.4.1 >=3.11,!=3.15.*; `dagster` 1.13.34 >=3.11,<3.15; `prefect` 3.9.8 >=3.11,<3.16;
  `ray` 2.61.0 >=3.10; `pyiceberg` 0.12.0 >=3.10,<4; `deltalake` 1.7.0 >=3.11. Todas
  son compatibles con 3.14 **en venv aislado** salvo `ydata-profiling`.
- AUR `dbt-core` 2.0.15-1 es una reescritura Rust (dbt Fusion) en estado alpha (1 voto),
  sin adaptadores empaquetados; no admisible en perfil activo. El README upstream de dbt
  v2.0 indica que el código fuente es Apache-2.0 pero la distribución dbt/Fusion tiene
  una licencia de producto aparte; por eso se usa dbt OSS 1.12.x de PyPI en venv.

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
  grandes), `python-polars-runtime-32` (índice estándar) o `python-polars-runtime-compat`
  (CPU antiguas). Las tres ocupan ~178 MB instalados. No están aún en el catálogo central
  de Agente 1 (pendiente de solicitud); sin runtime seleccionado, pacman pedirá proveedor.
- Formatos de tabla opcionales: `pyiceberg` 0.12.0 y `deltalake` 1.7.0 son solo PyPI
  (venv); `deltalake` tiene discrepancia de licencia AUR (MIT) vs PyPI (Apache-2.0), por
  eso queda catalog-only hasta aclarar.

## Java, Spark y Kafka

- **Apache Spark 4.3.0** (upstream, Apache-2.0): documentación oficial soporta
  **Java 17/21/25**, Scala 2.13 y **Python 3.11+**. El tarball oficial
  `spark-4.3.0-bin-hadoop3.tgz` mide **561.204.042 bytes (~535 MiB)**; el paquete AUR
  `apache-spark` 4.3.0-1 (57 votos, sin OOD) declara
  `depends=('inetutils' 'java-runtime-headless<=17')`, es decir, **fija Java <=17**;
  además AUR no es admisible en perfil activo según el contrato. Se usa JRE 17 oficial
  (`jre17-openjdk-headless` 17.0.21.1.u2-1, ~131 MB instalados) para alinear con Spark
  y Kafka. `jdk17-openjdk` (~445 MB) solo es necesario para compilar, no para ejecutar.
- Spark no está en repos oficiales Arch; su instalación upstream manual (tarball + `/opt`
  o venv) no está cubierta por el instalador 0.1. PySpark se usa desde
  `/opt/apache-spark/python` con `PYTHONPATH` o venv aislado; requiere `pandas`,
  `pyarrow` y `numpy` compatibles. Prever **>=3 GB disco** (tarball + extracción) y
  **>=8 GB RAM** recomendados para uso local; no requiere GPU. El paquete AUR `spark`
  3.0.2-3 es un cliente de mensajería Ignite Realtime, **no** Apache Spark.
- **Kafka 4.4.0-1** (extra, Apache-2.0, ~140 MB instalados) depende de
  `java-runtime>=11` según Arch; upstream recomienda Java 17/21. Con `jre17-openjdk-headless`
  (~131 MB) se cubre sin instalar JDK completo; el subperfil `jvm-runtime` evita duplicar
  Java entre Distributed Processing y Streaming. Kafka no incluye cliente Python:
  `kafka-python` 3.0.13 y `confluent-kafka` 2.16.2 son PyPI en venv.
- **DBeaver CE 26.3.0-1** (extra, Apache-2.0) declara `java-runtime>=21` y ~143 MB
  instalados; requiere `jre21-openjdk-headless` (~154 MB) y GUI; ~297 MB con JRE.
- **JRE 21** (`jre21-openjdk-headless` 21.0.13.1.u2-1) y **JRE 25**
  (`jre25-openjdk-headless` 25.0.5.1.u2-1, ~184 MB) existen en extra; solo se usa JRE21
  para DBeaver. **JRE 27** (`jre-openjdk-headless` 27.0.1.1.u4-1, ~184 MB) existe pero
  no se selecciona para Spark/Kafka por no ser la versión alineada/documentada.

## Coexistencia con Base y AI/ML

- `profile.yaml` declara `depends_on: ["base"]` y `conflicts_with: []`; no se ha asumido
  conflicto con `ai-ml` ni con otros perfiles. La deduplicación entre perfiles es por
  nombre y rol más fuerte; si AI/ML y Data Engineering comparten `python-numpy`,
  `python-scipy`, `python-pandas` o `python-scikit-learn`, deben tener el mismo `source`
  y `license_class` en el catálogo central (ambos `extra`/`FOSS`), y el resolutor los
  deduplica.
- Este perfil **no incluye** drivers ni stacks GPU (`cuda`, `rocm-*`, `nvidia-*`,
  `intel-oneapi-*`, etc.); los add-ons GPU son independientes y de selección explícita.
  `requires_gpu: false`, `gpu_vendors: []`.
- No se asume que AI/ML instale las mismas versiones de Python/paquetes; si se combinan,
  el resolutor debe verificar el catálogo común. La instalación de paquetes Python en el
  sistema es responsabilidad de pacman; las herramientas upstream van en venv separado
  por proyecto para evitar colisiones con AI/ML.
- Base: el perfil no modifica `pacman.conf`, no instala firmware/drivers, no requiere
  `[multilib]`, no usa paquetes `zankouria` nuevos ni cambia el instalador/CLI.

## Arquitecturas, hardware y sistema

- Arquitectura declarada: `x86_64`. RAM mínima del manifiesto: 4 GB; disco mínimo: 8 GB
  para el núcleo. Los subperfiles/paquetes opcionales elevan el impacto: Polars runtime
  ~178 MB, `arrow`+`pyarrow` ~67 MB más deps, DBeaver+JRE21 ~297 MB, Kafka+JRE17 ~271 MB,
  Spark upstream ~535 MiB de tarball + extracción + JRE17, Prometheus ~212 MB,
  Grafana ~723 MB, Loki ~224 MB, Alloy ~415 MB, PostgreSQL ~75 MB, MariaDB ~225 MB.
- Sin GPU: todo el perfil es CPU; no hay dependencias CUDA/ROCm/oneAPI.
- Sin servicios cloud de pago: se excluyen Snowflake, BigQuery, Databricks, dbt Cloud,
  Confluent Cloud, Grafana Cloud, GX Cloud, Prefect/Dagster/Airflow gestionados, Ray/
  Anyscale Cloud, ClickHouse/Trino/Superset Cloud y adaptadores dbt cloud. Los componentes
  OSS locales (DuckDB, Polars, PyArrow, Spark local, Kafka local, Prometheus local) no
  requieren cuenta ni pago.
- No se probó instalación completa ni build en hardware físico; las cifras son tamaños
  de paquetes Arch (`installed_size_bytes`) y del tarball Spark verificado por HEAD.
