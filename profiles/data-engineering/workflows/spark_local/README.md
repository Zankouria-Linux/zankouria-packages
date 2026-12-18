# Spark local mode (upstream optional)

Ejemplo de Apache Spark en modo local (`local[2]`) sobre el fixture de ventas.
**No empaquetado y no activo**: Apache Spark 4.3.0 no esta en los repos oficiales
Arch ni en el catalogo verificado central; el tarball oficial mide 561.204.042 bytes
(~535 MiB) y requiere Java 17/21/25 separado del entorno Python (por ejemplo
`jre17-openjdk-headless`, ~131 MB instalados).

Requisitos adicionales antes de ejecutar:

1. Instalar JRE 17/21/25 (no se instala automaticamente desde este perfil).
2. Descargar manualmente el tarball oficial de Spark 4.3.0 y descomprimirlo, o instalar
   `pyspark` en un venv aislado (no en el Python del sistema).
3. Exportar `PYTHONPATH=/opt/apache-spark/python` y `JAVA_HOME` si corresponde.
4. Ejecutar con el Python aislado:

```bash
PYTHON=/tmp/zk-spark-venv/bin/python \
  profiles/data-engineering/workflows/spark_local/run_spark_local.sh --out-dir /tmp/zk-spark-out
```

Clasificacion honesta: pendiente de recursos adicionales (descarga ~535 MiB + JRE),
no ejecutado en la validacion local base; no se afirma disponibilidad empaquetada.
El paquete AUR `spark` NO es Apache Spark (es un cliente de mensajeria).
