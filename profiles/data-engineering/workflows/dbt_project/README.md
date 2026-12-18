# dbt demo project (upstream optional)

Proyecto dbt minimo con seeds CSV pequenos y adaptador DuckDB local. **No es un
componente empaquetado**: `dbt-core` y `dbt-duckdb` son PyPI upstream (Apache-2.0),
no estan en el catalogo verificado central y no se instalan desde `profile.yaml` ni
desde los subperfiles activos.

Crear un entorno aislado y ejecutar (sin tocar el Python del sistema):

```bash
python3 -m venv /tmp/zk-dbt-venv
/tmp/zk-dbt-venv/bin/pip install dbt-core==1.12.8 dbt-duckdb==1.12.0
profiles/data-engineering/workflows/dbt_project/run_dbt.sh /tmp/zk-dbt-run /tmp/zk-dbt-venv/bin/dbt
```

- Seeds: `seeds/sales.csv` y `seeds/customers.csv` (fixtures de 24 y 5 filas).
- Modelos: `stg_sales`, `stg_customers`, `daily_region_revenue`; pruebas `unique`,
  `not_null`, `relationships` y `accepted_values`.
- Sin dbt Cloud/Fusion ni conectores de pago; DuckDB se crea dentro del directorio
  de trabajo indicado (`DBT_DUCKDB_PATH`).
- Clasificacion: requiere instalar paquetes PyPI en venv aislado; si la red o las
  wheels para Python 3.14 no estan disponibles, queda pendiente de entorno adicional.
