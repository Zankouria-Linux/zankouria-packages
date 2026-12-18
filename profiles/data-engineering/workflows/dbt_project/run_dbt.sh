#!/usr/bin/env bash
# Run the optional dbt demo inside an isolated environment; dbt is upstream PyPI, not packaged.
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "usage: $0 <work-dir> [path-to-dbt]" >&2
  exit 2
fi
work_dir="$1"
dbt_bin="${2:-${DBT_BIN:-dbt}}"
project_dir="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$work_dir"

if ! command -v "$dbt_bin" >/dev/null 2>&1; then
  echo "dbt not found: $dbt_bin (install dbt-core + dbt-duckdb in an isolated venv)" >&2
  exit 127
fi

export DBT_DUCKDB_PATH="$work_dir/zk_de_demo.duckdb"
export DBT_PROFILES_DIR="$project_dir"
export DBT_LOG_PATH="$work_dir/dbt-logs"
export DBT_TARGET_PATH="$work_dir/dbt-target"

"$dbt_bin" seed --project-dir "$project_dir" --profiles-dir "$project_dir" --log-path "$work_dir/dbt-logs" --target-path "$work_dir/dbt-target"
"$dbt_bin" run --project-dir "$project_dir" --profiles-dir "$project_dir" --log-path "$work_dir/dbt-logs" --target-path "$work_dir/dbt-target"
"$dbt_bin" test --project-dir "$project_dir" --profiles-dir "$project_dir" --log-path "$work_dir/dbt-logs" --target-path "$work_dir/dbt-target"
