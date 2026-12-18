#!/usr/bin/env bash
# Optional upstream Spark local-mode demo. Does not download Spark or install Java.
set -euo pipefail

script_dir="$(cd "$(dirname "$0")" && pwd)"
python_bin="${PYTHON:-python3}"

if ! command -v java >/dev/null 2>&1; then
  echo "Java not found. Install jre17-openjdk-headless (or a supported JRE 17/21/25) separately." >&2
  exit 127
fi
if ! "$python_bin" -c 'import pyspark' >/dev/null 2>&1; then
  echo "pyspark not found. Use upstream Spark 4.3.0 tarball with PYTHONPATH=/opt/apache-spark/python in an isolated venv." >&2
  exit 127
fi

exec "$python_bin" "$script_dir/spark_local.py" "$@"
