#!/usr/bin/env bash
# Run local workflow scripts (1-4 + data quality) with an isolated Python environment.
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "usage: $0 <work-dir> [python-bin]" >&2
  exit 2
fi
work_dir="$1"
python_bin="${2:-${PYTHON:-python3}}"
workflow_dir="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$work_dir"

if ! "$python_bin" -c 'import sys; raise SystemExit(0 if sys.prefix != sys.base_prefix else 1)'; then
  echo "Refusing to run outside an isolated venv/uv environment: $python_bin" >&2
  exit 3
fi

run_step() {
  local name="$1"
  shift
  echo "== $name"
  "$@"
}

run_step "01-read-parquet" "$python_bin" "$workflow_dir/read_parquet.py" --out-dir "$work_dir/parquet"
run_step "02-duckdb-query" "$python_bin" "$workflow_dir/duckdb_query.py" --out-dir "$work_dir/duckdb"
run_step "03-polars-transform" "$python_bin" "$workflow_dir/polars_transform.py" --out-dir "$work_dir/polars"
run_step "04-local-pipeline" "$python_bin" "$workflow_dir/local_pipeline.py" --out-dir "$work_dir/pipeline"
run_step "05-data-quality-clean" "$python_bin" "$workflow_dir/data_quality_checks.py" \
  --sales "$workflow_dir/fixtures/sales.csv" --report "$work_dir/quality-clean.json"
set +e
"$python_bin" "$workflow_dir/data_quality_checks.py" \
  --sales "$workflow_dir/fixtures/sales_dirty.csv" --report "$work_dir/quality-dirty.json" \
  > "$work_dir/quality-dirty.stdout" 2>&1
dirty_rc=$?
set -e
if [[ $dirty_rc -ne 1 ]]; then
  echo "expected dirty fixture to fail with rc=1, got rc=$dirty_rc" >&2
  exit 1
fi
echo "== 06-data-quality-dirty (expected failure rc=$dirty_rc)"
cat "$work_dir/quality-dirty.stdout"
echo "== local workflows OK"
