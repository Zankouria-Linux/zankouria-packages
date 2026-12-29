# Perfil AI/ML y GPU Computing (`ai-ml`)

Perfil opcional de `zankouria-packages` para ciencia de datos, aprendizaje
automatico, computo cientifico y workflows Python en CPU. `default_enabled: false`:
no se instala al elegir el perfil base. El contrato central v1.0 usa un unico
`profile.yaml` plano para el perfil activo (42 paquetes verificados del catalogo
central); los grupos funcionales, subperfiles y workflows viven en archivos
propios dentro de `profiles/ai-ml/` sin romper el schema. Los complementos GPU son
add-ons separados de `kind: gpu-compute` (no se incluyen en este perfil) y
requieren seleccion/consentimiento explicitos.

## Archivos del perfil

| Archivo | Contenido |
|---|---|
| `profile.yaml` | Manifiesto activo conforme al contrato v1.0; 42 paquetes verificados del catalogo central, CPU-only. |
| `subprofiles.yaml` | Propuesta modular de 8 subperfiles (5 CPU + 3 GPU como referencia a add-ons); `default_enabled: false`. |
| `workflows/` | Plantillas y scripts de entornos virtuales por proyecto: Proyecto Python, Notebook Jupyter, Experimento ML, Proyecto PyTorch y Proyecto Scikit-learn; `verify_workflows.py`. |
| `PENDING_CATALOG.md` | Paquetes oficiales Arch/upstream/AUR evaluados fuera del catalogo central (propuesta para Agent 1/3/10; nunca activos). |
| `COMPATIBILITY.md` | Compatibilidad Python/frameworks, PyTorch/TensorFlow 2026-12-17, ROCm/CUDA/oneAPI y limites de validacion. |
| `LICENSES.md` | Clasificacion FOSS/Mixed/Proprietary/Unknown, dependencias propietarias y redistribucion. |

## Alcance y principios

- FOSS-first: los subperfiles CPU usan solo paquetes de repos oficiales Arch
  (`core`, `extra`) ya verificado en `profiles/catalog/verified-packages.yaml`.
- Los paquetes `Mixed`/`Proprietary` solo aparecen en subperfiles opt-in con
  advertencia y consentimiento explicito; nunca se instalan solos.
- No se incluyen pesos de modelos, datasets ni checkpoints; los workflows usan
  datos sinteticos con semilla fija y no descargan modelos/datasets.
- Los complementos GPU son independientes del perfil AI/ML. Instalar AI/ML no
  instala drivers, firmware GPU ni librerias propietarias.
- No se incluyen paquetes con licencia `Unknown` ni paquetes AUR/upstream en el
  perfil activo. Las propuestas se documentan en `PENDING_CATALOG.md`.
- No se modifica el Python del sistema con `pip`: los paquetes oficiales se
  gestionan con `pacman` y las dependencias de proyecto se instalan en `.venv`
  con los workflows.

## Subperfiles propuestos (`subprofiles.yaml`)

El schema central 1.0 de `profile.yaml` no admite subgrupos; `subprofiles.yaml`
es la separacion modular documentada y validada por `tests/ci/test_profile_ai_ml.py`
(no consumida aun por el instalador central). Todos tienen `default_enabled: false`.

| Subperfil | Nombre | Depende de | Contenido principal | Licencia |
|---|---|---|---|---|
| `ai-base-cpu` | AI/ML CPU Base | — | Python, pip, virtualenv, uv, pytest, build/wheel/setuptools, ruff, cmake/ninja, gcc/clang/gdb/valgrind | FOSS |
| `scientific-python` | Scientific Python | `ai-base-cpu` | NumPy, SciPy, Pandas, statsmodels, sympy, numba, matplotlib, seaborn, pillow, pyarrow, polars, networkx, dask, distributed, opencv | FOSS |
| `traditional-ml` | Traditional ML | `scientific-python` | scikit-learn, onnxruntime-cpu | FOSS |
| `deep-learning` | Deep Learning (CPU opt-in) | `scientific-python` | PyTorch, TensorFlow, TensorBoard, safetensors, huggingface-hub, sentencepiece | Mixed (Intel oneAPI obligatorio) |
| `jupyter-research` | Jupyter/Research | `scientific-python` | JupyterLab, Notebook, ipykernel, nbconvert | FOSS |
| `gpu-amd` | GPU AMD (ROCm add-on) | — | Referencia a `amd-gpu-compute`; frameworks ROCm pendientes de catalogo/validacion | add-on separado |
| `gpu-nvidia` | GPU NVIDIA (CUDA add-on) | — | Referencia a `nvidia-gpu-compute`; Mixed/Proprietario, consentimiento y driver manual | add-on separado |
| `gpu-intel` | GPU Intel (oneAPI add-on) | — | Referencia a `intel-gpu-compute`; XPU/oneAPI pendientes de catalogo/validacion | add-on separado |

Cada paquete activo de `profile.yaml` aparece exactamente en un subperfil CPU (sin
duplicados). Los subperfiles GPU no declaran paquetes activos en `packages`:
referencian `profiles/addons/<vendor>-gpu-compute/profile.yaml` con
`driver_auto_install: false`, `explicit_selection_required: true` y
`requires_explicit_consent` segun vendor. `python-pytorch`/`python-tensorflow`
siguen siendo `optional` y `Mixed` en `profile.yaml`, separados de la base CPU.

## Workflows Python reales (`workflows/`)

Plantillas con scripts `create.sh` que crean un `.venv` por proyecto (por defecto
`venv` sin red; `--manager uv` opt-in; `--install` explicito para instalar
dependencias dentro del venv) y nunca instalan sobre el Python del sistema:

- `workflows/python-project/`: Proyecto Python (`pyproject.toml`, `src/`, `tests/`, `requirements*.txt`).
- `workflows/jupyter-notebook/`: Notebook Jupyter (kernel de proyecto con `ipykernel`, cuaderno ejecutable con `nbclient`).
- `workflows/ml-experiment/`: Experimento ML reproducible (config JSON, semilla fija, metricas JSON, NumPy).
- `workflows/pytorch-project/`: Proyecto PyTorch (modelo de ejemplo; **no** instala torch automaticamente; Mixed/consentimiento y opciones explicitas).
- `workflows/sklearn-project/`: Proyecto Scikit-learn (pipeline CPU, datos sinteticos, tests).

Evaluacion `uv` vs `venv` resumida (detalle y uso en `workflows/README.md`):
`venv` es stdlib de Python (incluido en `python` del perfil), cero descargas y
por defecto; `uv` (`uv 0.13.17` en el catalogo, FOSS MIT/Apache-2.0) es opt-in,
mas rapido y con lockfile `uv lock`/`uv sync`, pero requiere instalarlo desde el
repo oficial y el script no lo descarga. Verificacion:

```bash
python3 profiles/ai-ml/workflows/verify_workflows.py            # offline: venvs reales + checks
python3 profiles/ai-ml/workflows/verify_workflows.py --install  # red explicita: paquetes pequenos
python3 -m unittest tests/ci/test_profile_ai_ml.py -v
python3 profiles/validate_profiles.py validate
python3 profiles/validate_profiles.py resolve --profile ai-ml --json
```

## Deep Learning: compatibilidad actual y consentimiento

- Arch oficial: `python-pytorch 2.15.0-5` y `python-tensorflow 2.22.0-4`
  reconstruidos para Python 3.14.10; clase **Mixed** por dependencias
  obligatorias `intel-oneapi-mkl`, `intel-oneapi-openmp` y
  `intel-oneapi-compiler-shared-runtime-libs` propietarias
  (`LicenseRef-Intel-Simplified`/`LicenseRef-Intel-EULA-Developer-Tools`).
  Requieren consentimiento explicito y no se instalan en la base CPU.
- PyPI consultado el 2026-12-17: `torch 2.16.0` y `tensorflow 2.22.0` publican
  wheels `cp314`; el wheel PyPI por defecto de `torch` en Linux declara
  `cuda-toolkit`/`nvidia-*` propietarios y multi-GiB (para CPU usar el indice
  oficial CPU de PyTorch, donde se observo `2.16.0+cpu`), mientras `tensorflow`
  deja CUDA en el extra `and-cuda`. No se incluyen pesos ni modelos.
- JAX no esta en repos oficiales Arch; AUR evaluado no activo (ver `PENDING_CATALOG.md`).
- **Prueba real CPU acotada (2026-12-17):** en un venv temporal se verifico
  `torch 2.16.0+cpu` desde el indice CPU oficial (`import torch`,
  `torch.cuda.is_available() == False`, `TinyMLP` forward y `pytest -q` 2 passed).
  TensorFlow no se instalo (paquete grande/Mixed); **GPU no validada para
  frameworks**: no se ejecutaron PyTorch/TensorFlow en GPU; los add-ons GPU no
  instalan drivers automaticamente ni garantizan compatibilidad de versiones.
  Ver `COMPATIBILITY.md`.

## Complementos GPU (separados)

| Add-on | Hardware | Paquetes base del add-on | Notas |
|---|---|---|---|
| `amd-gpu-compute` | AMD con `gfx` soportado por ROCm 10.2 | `hip-runtime-amd`, `rocminfo`, `hipblas`, `rocm-opencl-runtime`, `amdsmi`, `rocm-smi-lib` | ROCm FOSS; driver `amdgpu` del kernel y firmware son prerrequisito manual. Frameworks ROCm pendientes de catalogo/validacion. |
| `nvidia-gpu-compute` | NVIDIA Turing o posterior con modulos abiertos | `linux-headers`, `nvidia-open-dkms`, `nvidia-utils`, `cuda`, `cudnn`, `nccl`, `nvidia-settings`, `nvidia-container-toolkit` | Mixed/Proprietary con consentimiento explicito; driver/firmware manuales. |
| `intel-gpu-compute` | Intel Gen12+/Arc segun compute-runtime | `intel-compute-runtime`, `level-zero-loader`, `level-zero-headers`, `intel-gpu-tools` | FOSS; kernel i915/xe y firmware manuales; sin paquete Arch verificado de TensorFlow/JAX GPU Intel. |

Ningun add-on instala automaticamente el driver del kernel ni firmware
(`gpu_addon.driver_auto_install: false`). En el host de pruebas del ciclo se
hizo una sonda **read-only** con `rocminfo`/`rocm-smi` (AMD RX 9070 XT,
`gfx1201`); la evidencia funcional acotada posterior (host CachyOS 2026-12-29,
`14-hardware-functional-validation.md`) prueba render Vulkan basico (`vkcube`)
y kernel HIP `vecadd`, pero **no** frameworks PyTorch/ROCm/TensorFlow ni ISO
Zankouria. Ver [`COMPATIBILITY.md`](COMPATIBILITY.md) y
[`PENDING_CATALOG.md`](PENDING_CATALOG.md).

## Advertencias de espacio y recursos

Los tamanos son del paquete directo en el snapshot Arch consultado (2026-12-17);
el cierre completo de dependencias puede ser mucho mayor:

| Paquete o grupo | Descarga aprox. | Instalado aprox. |
|---|---:|---:|
| `python-pytorch` | 86.6 MiB | 499.8 MiB |
| `python-pytorch-cuda` | 750.8 MiB | 1.36 GiB |
| `python-pytorch-rocm` | 417.7 MiB | 926.3 MiB |
| `python-pytorch-xpu` | 733.0 MiB | 1.29 GiB |
| `cuda` | 2.58 GiB | 5.95 GiB |
| `cudnn` | 414.7 MiB | 823.3 MiB |
| `rocm-hip-sdk` (metapaquete, excluido por LicenseRef-None) | ~2 KiB | 0 B (arrastra `hipblaslt`, `miopen-hip`, `rocblas`, `rocfft`, etc.) |
| `miopen-hip` | 2.20 GiB | 8.27 GiB |
| `hipblaslt` | 2.17 GiB | 2.91 GiB |
| `intel-oneapi-toolkit` | 2.06 GiB | 9.05 GiB |
| `jupyterlab` | 4.7 MiB | 36.4 MiB |

Evitar instalar varios frameworks GPU en la misma maquina sin planificar espacio.
Las GPUs consumen ademas VRAM y requieren modelos/datasets externos no incluidos.

## Documentacion relacionada

- [`COMPATIBILITY.md`](COMPATIBILITY.md): compatibilidad Python, frameworks,
  ROCm/CUDA/Intel, matrices de GPU, fuentes y fecha de consulta.
- [`LICENSES.md`](LICENSES.md): clasificacion de licencias, dependencias
  propietarias y notas de redistribucion/patentes.
- [`subprofiles.yaml`](subprofiles.yaml): presets modulares CPU/GPU.
- [`PENDING_CATALOG.md`](PENDING_CATALOG.md): propuestas fuera del catalogo central.
- [`workflows/README.md`](workflows/README.md): plantillas Python y entornos virtuales.
- El manifiesto activo es `profiles/ai-ml/profile.yaml` (contrato v1.0); el catalogo
  verificado central es `profiles/catalog/verified-packages.yaml` (propiedad de Agent 1).
