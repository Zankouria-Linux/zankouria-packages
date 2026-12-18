#!/usr/bin/env bash
# Scaffold a PyTorch project without silently downloading PyTorch.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/common.sh
source "$SCRIPT_DIR/../lib/common.sh"

usage() {
  cat <<'EOF'
Uso: create.sh TARGET_DIR [--manager venv|uv] [--python PYTHON] [--install] [--system-site-packages]

Crea un proyecto PyTorch (modelo de ejemplo, test con skip si torch no esta instalado) y .venv.
NO instala PyTorch automaticamente: es grande y Mixed (dependencias Intel oneAPI) y
requiere consentimiento explicito y eleccion de fuente (Arch pacman o wheel CPU oficial).
--install solo instala pytest y el proyecto editable; sin --install no usa red.
--system-site-packages permite usar deliberadamente python-pytorch instalado por pacman.
EOF
}

target=""
manager="${AI_ML_VENV_MANAGER:-venv}"
python_req="${AI_ML_PYTHON:-python3}"
do_install=0
system_site=0

while [ $# -gt 0 ]; do
  case "$1" in
    --manager) [ $# -ge 2 ] || ai_ml_die "falta valor para --manager"; manager="$2"; shift 2 ;;
    --manager=*) manager="${1#*=}"; shift ;;
    --python) [ $# -ge 2 ] || ai_ml_die "falta valor para --python"; python_req="$2"; shift 2 ;;
    --python=*) python_req="${1#*=}"; shift ;;
    --install) do_install=1; shift ;;
    --system-site-packages) system_site=1; shift ;;
    -h|--help) usage; exit 0 ;;
    --*) ai_ml_die "opcion desconocida: $1" ;;
    *) [ -z "$target" ] || ai_ml_die "un solo directorio destino"; target="$1"; shift ;;
  esac
done
[ -n "$target" ] || { usage >&2; exit 2; }
if [ -e "$target" ] && [ -n "$(find "$target" -mindepth 1 -maxdepth 1 -print -quit 2>/dev/null)" ]; then
  ai_ml_die "el destino existe y no esta vacio: $target"
fi
python_bin="$(ai_ml_resolve_python "$python_req")"
mkdir -p "$target"
cp -a "$SCRIPT_DIR/template/." "$target/"
ai_ml_create_venv "$target" "$manager" "$python_bin" "$system_site"
if [ "$do_install" = "1" ]; then
  ai_ml_install_requirements "$target" "$manager" requirements.txt requirements-dev.txt
  ai_ml_install_project_editable "$target" "$manager"
fi
ai_ml_print_next_steps "$(cd "$target" && pwd)"
cat <<'EOF'
PyTorch NO se instala automaticamente (Mixed / consentimiento / wheel grande).
Opciones explicitas documentadas en README.md:
  A) Paquete oficial Arch (subperfil deep-learning, requires consentimiento):
     instalar python-pytorch con pacman y crear/ver .venv --system-site-packages.
  B) Wheel CPU oficial en venv aislado (requiere red):
     .venv/bin/python -m pip install -r requirements-torch-cpu.txt
No afirmar funcionamiento en GPU sin pruebas en hardware; GPU va en add-ons separados.
EOF
