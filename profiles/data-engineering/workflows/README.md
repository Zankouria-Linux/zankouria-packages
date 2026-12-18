# Workflows reproducibles — `data-engineering`

Ejemplos pequenos y deterministas para validar el entorno de datos sin servicios cloud
de pago y sin descargar datasets grandes. Todos usan el fixture local de 24 filas
(`fixtures/sales.csv`), 5 clientes (`fixtures/customers.csv`) y un fixture sucio
(`fixtures/sales_dirty.csv`).

## Entorno Python aislado

No instalar librerias con `pip` en el Python del sistema Arch (paquetes pacman y wheels
PyPI pueden chocar en ABI). Crear un venv temporal o con `uv`:

```bash
python3 -m venv /tmp/zk-de-venv
/tmp/zk-de-venv/bin/pip install --no-cache-dir -r profiles/data-engineering/workflows/requirements-local.txt
# o, si uv esta instalado en el sistema (paquete recomendado del perfil):
uv venv /tmp/zk-de-venv
uv pip install --python /tmp/zk-de-venv/bin/python -r profiles/data-engineering/workflows/requirements-local.txt
```

Versiones PyPI observadas en la ejecucion real con Python 3.14.10: `duckdb 2.0.1`
(wheel `cp312-abi3`), `polars 2.2.0` + `polars-runtime-32 2.2.0`, `pyarrow 26.0.1`
(`cp314`), `pandas 3.1.2` (`cp314`), `numpy 2.5.5`. Son independientes de las versiones
Arch (`python-duckdb 2.0.1`, `python-polars 2.1.0` + runtime Arch 2.1.0, etc.) y no deben
mezclarse en el mismo interprete.

## Ejecucion local (sin red tras instalar el venv)

```bash
profiles/data-engineering/workflows/run_workflows.sh /tmp/zk-de-run /tmp/zk-de-venv/bin/python
```

`run_workflows.sh` rechaza ejecutarse fuera de un entorno aislado (venv/uv) y ejecuta:

| Paso | Script | Requisitos | Resultado esperado |
|---|---|---|---|
| 1 | `read_parquet.py` | pyarrow (Polars/Pandas opcionales) | Escribe `sales.parquet`, lo relee con PyArrow y, si existen, Polars/Pandas; 24 filas, ingreso total `828.83`. |
| 2 | `duckdb_query.py` | duckdb | Consulta SQL local sin servidor; 24 filas, total `828.83`, 9 filas diarias por region en `daily_region_revenue.parquet`. |
| 3 | `polars_transform.py` | polars | Join con clientes, validacion `m:1`, agregacion por segmento/producto (12 grupos), Parquet de salida, total `828.83`. |
| 4 | `local_pipeline.py` | pyarrow + duckdb | Validacion de calidad, Parquet raw, marts DuckDB (`daily_region_revenue.parquet`, `customer_revenue.parquet`) y `report.json`; total `828.83`. |
| 5 | `data_quality_checks.py` | solo stdlib | Fixture limpio: `ok=true`, 0 errores, rc=0. Fixture sucio: rc=1 con duplicado, cliente desconocido, cantidad negativa, fecha invalida y precio vacio. |
| 6 | `dbt_project/` | dbt-core + dbt-duckdb en **otro** venv aislado (upstream opcional) | `dbt seed` (2 seeds), `dbt run` (3 modelos) y `dbt test` (9 tests) con DuckDB local. |
| 7 | `spark_local/` | PySpark/Spark 4.3.0 upstream + JRE 17/21/25 separado | Modo `local[2]`; **no ejecutado** en validacion base porque requiere tarball ~535 MiB y JRE; pendiente de recursos adicionales. |

## dbt (upstream opcional, no empaquetado)

`dbt_project/` es un proyecto dbt minimo con seeds `sales.csv` y `customers.csv`,
modelos `stg_sales`, `stg_customers`, `daily_region_revenue` y pruebas de esquema.
`dbt-core`/`dbt-duckdb` no estan en el catalogo verificado central ni en el perfil
activo; se instalan solo en venv aislado (ver `dbt_project/README.md`). Sin dbt Cloud ni
conectores de pago. En la ejecucion real con Python 3.14.10 se instalo `dbt-core 1.12.8`
+ `dbt-duckdb 1.12.0` (construyo `dbt-core-experimental-parser` desde fuente) y los 2
seeds, 3 modelos y 9 tests pasaron; la base DuckDB resultante tuvo 12 filas y `828.83`
de ingreso total.

## Spark local mode (upstream opcional, no empaquetado, no ejecutado)

`spark_local/` contiene un script PySpark `local[2]` con el mismo fixture. Apache Spark
4.3.0 no esta en Arch oficial ni en el catalogo central; el tarball mide 561204042 bytes
(~535 MiB) y requiere Java 17/21/25 instalado aparte del entorno Python (no se instala
automaticamente; el host de validacion tenia Java 27, fuera de la matriz documentada de
Spark). `run_spark_local.sh` no descarga nada y falla con mensaje claro si falta Java o
PySpark. Clasificacion: requiere recursos adicionales; no se afirma ejecucion ni
disponibilidad empaquetada.

## Datos y salidas

- Los fixtures son sinteticos y pequenos; no hay datos personales ni descargas externas.
- Las salidas (`output/` por defecto o el directorio de trabajo que se indique) no se
  versionan en el repositorio; se recrean con los scripts.
- No se ejecutan benchmarks; las cifras son conteos y sumas de control del fixture.
