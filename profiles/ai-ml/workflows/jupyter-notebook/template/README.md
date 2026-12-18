# Notebook Jupyter aislado (plantilla AI/ML)

Proyecto de notebooks con su propio `.venv`. El kernel del proyecto se registra
en JupyterLab del sistema sin instalar paquetes en el Python del sistema.

## Activación y kernel de proyecto

```bash
source .venv/bin/activate
python -m ipykernel install --user --name mi-proyecto --display-name "Python (mi-proyecto)"
jupyter lab notebook.ipynb
deactivate
```

El kernel `mi-proyecto` apunta a `.venv/bin/python`. Para retirarlo:
`jupyter kernelspec remove mi-proyecto`.

## Ejecución headless (sin interfaz)

Con `requirements-dev.txt` instalado (`nbclient`, `nbformat`):

```bash
.venv/bin/python - <<'PY'
import nbformat
from nbclient import NotebookClient
nb = nbformat.read("notebook.ipynb", as_version=4)
NotebookClient(nb, timeout=120, kernel_name="python3", resources={"metadata": {"path": "."}}).execute()
print("notebook ok")
PY
```

## Aislamiento y reproducibilidad

- `requirements.txt` fija `numpy==2.5.5` e `ipykernel==7.4.0` (probados en Python
  3.14 del snapshot). `requirements-dev.txt` fija `nbclient==0.11.0` y
  `nbformat==5.11.1`.
- No requiere descargar datasets ni modelos; el cuaderno genera datos sinteticos
  con semilla fija.
- JupyterLab puede venir del subperfil `jupyter-research` (paquete pacman) o
  instalarse dentro de `.venv` si se prefiere; no exponer el servidor fuera de
  localhost sin TLS y autenticacion.
- Con `uv`, `uv venv .venv` crea el entorno y `uv pip install --python .venv/bin/python -r requirements.txt` instala; usa `uv lock` si gestionas un proyecto completo.
