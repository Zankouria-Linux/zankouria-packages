# Workflows Python y plantillas AI/ML

Plantillas y scripts propios de `profiles/ai-ml/` para crear proyectos reales
con **entornos virtuales aislados por proyecto**. Ningún script instala paquetes
con `pip` sobre el Python del sistema Arch ni usa `sudo`/`pacman`; los paquetes
del perfil se instalan con pacman y las dependencias Python de proyecto se
instalan solo dentro de `.venv`.

## Plantillas disponibles

| Plantilla | Directorio | Contenido | Dependencias que instala `--install` |
|---|---|---|---|
| Proyecto Python | `python-project/` | `pyproject.toml`, `src/example_project/`, `tests/`, `requirements*.txt` | `pytest==9.2.0` y proyecto editable |
| Notebook Jupyter | `jupyter-notebook/` | `notebook.ipynb` determinista, `requirements*.txt` | `numpy==2.5.5`, `ipykernel==7.4.0`, `nbclient==0.11.0`, `nbformat==5.11.1` |
| Experimento ML | `ml-experiment/` | `configs/experiment.json`, `src/ml_experiment/`, `tests/` | `numpy==2.5.5`, `pytest==9.2.0` y proyecto editable |
| Proyecto PyTorch | `pytorch-project/` | `src/pytorch_project/model.py`, `tests/test_smoke.py`, `requirements-torch-cpu.txt` opcional | `pytest==9.2.0` y proyecto editable; **no** instala PyTorch |
| Proyecto Scikit-learn | `sklearn-project/` | `src/sklearn_project/`, `tests/` | `numpy==2.5.5`, `scikit-learn==1.10.0`, `pytest==9.2.0` y proyecto editable |

Cada `create.sh TARGET_DIR` copia la plantilla y crea `TARGET_DIR/.venv`. Por
defecto **no usa red** (`--install` es explícito). Opciones comunes:

```bash
./create.sh /ruta/proyecto                     # venv aislado, sin red
./create.sh /ruta/proyecto --install           # + instala requirements en .venv
./create.sh /ruta/proyecto --manager uv        # crea .venv con uv (si esta instalado)
./create.sh /ruta/proyecto --python /usr/bin/python3
./create.sh /ruta/proyecto --system-site-packages  # solo caso deliberado (p. ej. torch de pacman)
```

Nunca se sobrescribe un directorio no vacío ni se ejecuta como root (salvo
`AI_ML_ALLOW_ROOT=1` en contenedor/CI desechable).

## Activación, aislamiento y reproducibilidad

```bash
cd /ruta/proyecto
source .venv/bin/activate
python -m pytest -q          # tras --install
deactivate
```

- El venv se crea con `python -m venv .venv` (stdlib `venv`, incluido en el
  paquete `python` del perfil) o con `uv venv .venv` si se elige `--manager uv`.
- `common.sh` verifica tras crear el entorno que `sys.prefix` es el `.venv` del
  proyecto, que `sys.base_prefix` es distinto y que no se ven los site-packages
  del sistema ni el user site (salvo `--system-site-packages` explícito).
- Los `requirements*.txt` fijan versiones exactas (`==`) probadas en Python
  3.14.10 x86_64 del snapshot 2026-12-17. Para reproducir un proyecto, conserva
  los pines y genera un lock: `.venv/bin/python -m pip freeze > requirements.lock.txt`
  (o `uv lock` / `uv sync` si usas uv).
- No se incluyen datasets grandes, pesos de modelos ni checkpoints; los ejemplos
  usan datos sintéticos con semilla fija.
- Jupyter: usa JupyterLab del subperfil `jupyter-research` (pacman) o instala
  JupyterLab dentro de `.venv`; registra el kernel del proyecto con
  `python -m ipykernel install --user --name <proyecto>` y no expongas el
  servidor fuera de localhost sin TLS/autenticación.

## Evaluación `uv` vs `venv`

| Criterio | `venv` (stdlib + pip) | `uv` (paquete oficial `uv` en `extra`) |
|---|---|---|
| Disponibilidad | Incluido en `python` (Arch 3.14.10) | Paquete separado `uv 0.13.17` (MIT/Apache-2.0) o binario upstream; no está instalado en el host de pruebas |
| Dependencias extra | Ninguna; `ensurepip` crea pip en el venv | Requiere instalar `uv`; crea venv sin pip (usa `uv pip`) |
| Velocidad resolución/instalación | Correcta para proyectos pequeños/medianos | Muy superior en resolución e instalación |
| Reproducibilidad/lock | `pip freeze` o `requirements.lock.txt` | `uv lock`/`uv sync` con lockfile reproducible |
| Aislamiento | `venv` por proyecto; sin site-packages del sistema | `uv venv` por proyecto; mismas garantías de aislamiento |
| Decisión Zankouria | **Por defecto** en `create.sh` por disponibilidad universal y cero descargas ocultas | **Opt-in** con `--manager uv`; recomendado cuando ya está instalado por el perfil |

Conclusión: los scripts usan `venv` por defecto para funcionar solo con el
paquete `python` del perfil y sin red; `uv` se soporta explícitamente y se
recomienda para equipos que lo tengan instalado desde el repo oficial, pero el
script no lo descarga ni ejecuta instaladores remotos (`curl | sh` prohibido).

## Verificación

- `verify_workflows.py` crea entornos temporales reales para las 5 plantillas,
  comprueba aislamiento y ejecuta pruebas offline (sin red) de sintaxis/import:
  ```bash
  python3 profiles/ai-ml/workflows/verify_workflows.py
  ```
- Con `--install` (red explícita, paquetes pequeños, sin datasets/modelos ni
  PyTorch) instala dependencias en los venv temporales y ejecuta pytest, el
  experimento ML, el proyecto scikit-learn y el notebook con `nbclient`:
  ```bash
  python3 profiles/ai-ml/workflows/verify_workflows.py --install
  ```
- Con uv en `PATH` (instalado desde el repo oficial o en un venv temporal):
  ```bash
  python3 profiles/ai-ml/workflows/verify_workflows.py --manager uv --install
  ```
- `tests/ci/test_profile_ai_ml.py` ejecuta la verificación offline (sin red) y
  valida estructura, pines y contrato de las plantillas.
- Nota de mantenimiento: el `.gitignore` raíz ignora `src/`; los archivos de
  `template/src/` están versionados explícitamente (añadidos con `git add -f`).
  Al añadir nuevos archivos bajo `template/src/`, versionarlos explícitamente y
  ejecutar `tests/ci/test_profile_ai_ml.py`, que exige que todas las plantillas
  esperadas existan y estén trackeadas en git.

## PyTorch/TensorFlow: licencias y límites

- `python-pytorch` y `python-tensorflow` oficiales Arch son **Mixed** porque
  dependen obligatoriamente de `intel-oneapi-mkl`/`intel-oneapi-openmp`/
  `intel-oneapi-compiler-shared-runtime-libs` propietarios; solo se instalan
  desde el subperfil `deep-learning` con consentimiento explícito.
- La plantilla PyTorch **no** instala `torch` automáticamente. Opciones
  explícitas (paquete Arch con `--system-site-packages`, o wheel CPU del índice
  oficial de PyTorch en venv aislado) documentadas en
  `pytorch-project/template/README.md`. El wheel PyPI por defecto de `torch`
  2.16.0 arrastra CUDA/NVIDIA propietario en Linux; no usarlo en CPU-only.
- No se afirma que PyTorch/TensorFlow funcionen en GPU: no hay pruebas de
  ejecución en GPU en este proyecto; los add-ons GPU son separados y los
  drivers nunca se instalan automáticamente. Ver `../COMPATIBILITY.md`.
