#!/usr/bin/env bash
# Scaffold a Jupyter notebook project with an isolated .venv kernel environment.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/common.sh
source "$SCRIPT_DIR/../lib/common.sh"

usage() {
  cat <<'EOF'
Uso: create.sh TARGET_DIR [--manager venv|uv] [--python PYTHON] [--install] [--system-site-packages]

Crea un proyecto de notebooks con notebook.ipynb, requirements y .venv aislado.
Sin --install no usa red. Con --install instala numpy, ipykernel y herramientas de ejecucion
(nbclient/nbformat) dentro del .venv del proyecto.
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
fi
ai_ml_print_next_steps "$(cd "$target" && pwd)"
cat <<'EOF'
Uso como kernel de JupyterLab del sistema (subperfil jupyter-research):
  source .venv/bin/activate
  python -m ipykernel install --user --name <proyecto> --display-name "Python (<proyecto>)"
  jupyter lab            # abrir notebook.ipynb y elegir el kernel del proyecto
Ejecucion headless (requiere nbclient/nbformat de requirements-dev.txt):
  .venv/bin/python -c "import nbformat; from nbclient import NotebookClient; nb=nbformat.read('notebook.ipynb', as_version=4); NotebookClient(nb, timeout=120, kernel_name='python3', resources={'metadata': {'path': '.'}}).execute(); print('notebook ok')"
EOF
