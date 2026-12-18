#!/usr/bin/env bash
# Shared helpers for the Zankouria AI/ML project workflows.
# Creates project-local virtual environments only; never installs into system Python.
set -euo pipefail

ai_ml_die() { echo "error: $*" >&2; exit 1; }
ai_ml_log() { echo "[ai-ml] $*"; }

ai_ml_check_not_root() {
  if [ "${AI_ML_ALLOW_ROOT:-0}" != "1" ] && [ "$(id -u)" -eq 0 ]; then
    ai_ml_die "no ejecutar como root; crear el entorno como usuario normal (AI_ML_ALLOW_ROOT=1 solo en contenedor/CI desechable)"
  fi
}

ai_ml_resolve_python() {
  local requested="${1:-python3}"
  local resolved
  resolved="$(command -v "$requested" 2>/dev/null || true)"
  [ -n "$resolved" ] || ai_ml_die "python no encontrado: $requested"
  "$resolved" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' \
    || ai_ml_die "se requiere Python >= 3.10 en $resolved"
  printf '%s\n' "$resolved"
}

ai_ml_create_venv() {
  # Usage: ai_ml_create_venv PROJECT_DIR MANAGER PYTHON_BIN SYSTEM_SITE_PACKAGES(0|1)
  local project_dir="$1" manager="$2" python_bin="$3" system_site="${4:-0}"
  ai_ml_check_not_root
  cd "$project_dir"

  [ ! -e .venv ] || ai_ml_die ".venv ya existe en $project_dir; no se sobrescribe"
  case "$manager" in
    venv)
      if [ "$system_site" = "1" ]; then
        "$python_bin" -m venv --system-site-packages .venv
      else
        "$python_bin" -m venv .venv
      fi
      ;;
    uv)
      command -v uv >/dev/null 2>&1 || ai_ml_die "uv no encontrado en PATH; instalar el paquete oficial 'uv' o usar --manager venv"
      if [ "$system_site" = "1" ]; then
        uv venv --python "$python_bin" --system-site-packages .venv
      else
        uv venv --python "$python_bin" .venv
      fi
      ;;
    *)
      ai_ml_die "gestor de entorno invalido: $manager (usar venv o uv)"
      ;;
  esac

  [ -x .venv/bin/python ] || ai_ml_die "no se creo .venv/bin/python"
  .venv/bin/python - "$project_dir" "$system_site" "$manager" <<'PY'
import pathlib
import site
import sys

project = pathlib.Path(sys.argv[1]).resolve()
expected_prefix = (project / ".venv").resolve()
prefix = pathlib.Path(sys.prefix).resolve()
if prefix != expected_prefix:
    raise SystemExit(f"aislamiento roto: sys.prefix={prefix} != {expected_prefix}")
if pathlib.Path(sys.base_prefix).resolve() == prefix:
    raise SystemExit("aislamiento roto: sys.base_prefix == sys.prefix")
if site.ENABLE_USER_SITE:
    raise SystemExit("aislamiento roto: user site-packages habilitado")
if sys.argv[2] == "0":
    base = pathlib.Path(sys.base_prefix).resolve()
    pyver = f"python{sys.version_info.major}.{sys.version_info.minor}"
    system_dirs = {
        (base / "lib" / pyver / "site-packages").resolve(),
        (base / "lib64" / pyver / "site-packages").resolve(),
        (base / "local" / "lib" / pyver / "site-packages").resolve(),
    }
    leaked = [
        p for p in sys.path
        if p and pathlib.Path(p).resolve() in system_dirs
    ]
    if leaked:
        raise SystemExit(f"aislamiento roto: site-packages del sistema visible: {leaked}")
print(f"venv verificado: {prefix} (gestor={sys.argv[3]}, system_site={sys.argv[2]})")
PY
}

ai_ml_install_requirements() {
  # Usage: ai_ml_install_requirements PROJECT_DIR MANAGER FILE...
  local project_dir="$1" manager="$2"
  shift 2
  cd "$project_dir"
  export PYTHONNOUSERSITE=1
  local file
  for file in "$@"; do
    [ -f "$file" ] || continue
    if ! grep -Eq '^[[:space:]]*[^#[:space:]]' "$file"; then
      ai_ml_log "sin dependencias activas en $file; se omite"
      continue
    fi
    ai_ml_log "instalando $file en .venv ($manager)"
    case "$manager" in
      venv)
        .venv/bin/python -m pip install --no-user --disable-pip-version-check \
          --upgrade-strategy only-if-needed -r "$file" >/dev/null
        ;;
      uv)
        uv pip install --python .venv/bin/python -r "$file" >/dev/null
        ;;
    esac
  done
}

ai_ml_install_project_editable() {
  local project_dir="$1" manager="$2"
  cd "$project_dir"
  [ -f pyproject.toml ] || return 0
  export PYTHONNOUSERSITE=1
  ai_ml_log "instalando proyecto editable en .venv ($manager)"
  case "$manager" in
    venv)
      .venv/bin/python -m pip install --no-user --disable-pip-version-check \
        --no-deps -e . >/dev/null
      ;;
    uv)
      uv pip install --python .venv/bin/python --no-deps -e . >/dev/null
      ;;
  esac
}

ai_ml_print_next_steps() {
  local project_dir="$1"
  cat <<EOF
Entorno aislado listo: $project_dir/.venv
Activar:   cd "$project_dir" && source .venv/bin/activate
Desactivar: deactivate
Python del venv: "$project_dir/.venv/bin/python"
No instalar paquetes con pip sobre el Python del sistema; usar solo este .venv.
EOF
}
