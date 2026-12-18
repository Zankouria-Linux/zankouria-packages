# Paquetes pendientes de catálogo central (`ai-ml`)

Fecha de consulta: **2026-12-17 (UTC)**. Este archivo registra paquetes oficiales Arch,
upstream/AUR evaluados y exclusiones que **no** están en `profiles/catalog/verified-packages.yaml`
(catálogo central congelado, propiedad de Agent 1/Agent 3). Ninguno se añade a
`profiles/ai-ml/profile.yaml` ni a listas activas; los subperfiles GPU los listan como
`pending_catalog_packages` solo como propuesta. El detalle de cierre/licencias viene de
la evidencia del ciclo previo en `distribution-features-2026-12-17/agent-05-evidence/`
(`license-closure-analysis.json`, `arch-selected-packages.json`) y el resumen actual
en `product-maturity-2026-12-17/agent-05-evidence/profile-packages-audit.json`.

## Criterios de estado

- `pending_request`: paquete oficial Arch (`extra`, FOSS o Mixed) verificado por nombre/versión;
  requiere incorporación al catálogo central por Agent 1/Agent 3 y, si aplica, auditoría de cierre
  (Agent 10) antes de poder activarse.
- `not_admissible_unknown`: metapaquete con `LicenseRef-None` u otro estado no verificable; no
  admisible hasta resolver licencia/cierre real.
- `not_admissible_aur`: solo disponible en AUR revisado, OOD o no auditado; fuera de perfiles activos.
- `not_admissible_license`: licencia propietaria/custom no admitida o términos de canal no FOSS.
- `requires_hardware_validation`: framework GPU pendiente de prueba real en hardware; no se afirma
  funcionamiento en GPU.

## Propuestas por área

### Cientifico y entornos

| Paquete | Fuente/repo | Versión Arch | Licencia raw | Clase | Estado | Notas |
|---|---|---|---|---|---|---|
| `python-joblib` | extra | 1.6.0-2 | `BSD-3-Clause` | FOSS | `pending_request` |  |
| `python-threadpoolctl` | extra | 3.7.0-1 | `BSD-3-Clause` | FOSS | `pending_request` |  |
| `python-onnx` | extra | 1:1.23.2-3 | `MIT` | FOSS | `pending_request` |  |
| `python-datasets` | extra | 5.2.0-1 | `Apache-2.0` | FOSS | `pending_request` |  |
| `python-xarray` | extra | 2026.09.0-1 | `Apache-2.0` | FOSS | `pending_request` |  |
| `python-scikit-image` | extra | 0.26.0-2 | `BSD-3-Clause, BSD-2-Clause, MIT` | FOSS | `pending_request` |  |
| `python-plotly` | extra (por confirmar) | — | — | — | `pending_request` | Pendiente de metadata oficial Arch en el siguiente ciclo. |
| `python-numexpr` | extra | 2.14.2-1 | `MIT` | FOSS | `pending_request` |  |
| `python-pipx` | extra | 1.18.4-2 | `MIT` | FOSS | `pending_request` |  |
| `python-scikit-build` | extra | 0.19.1-1 | `MIT` | FOSS | `pending_request` |  |
| `python-scikit-build-core` | extra | 1.1.1-1 | `Apache-2.0` | FOSS | `pending_request` |  |
| `python-installer` | extra | 1.1.0-1 | `MIT` | FOSS | `pending_request` |  |
| `pixi` | extra | 0.87.0-1 | `BSD-3-Clause` | FOSS | `pending_request` |  |
| `python-poetry` | extra | 2.5.1-2 | `MIT` | FOSS | `pending_request` |  |
| `blas-openblas` | extra | 0.3.34-1 | `BSD-3-Clause` | FOSS | `pending_request` |  |
| `lapack` | extra | 3.12.1-2 | `custom` | FOSS | `pending_request` |  |

### Frameworks, vision y herramientas

| Paquete | Fuente/repo | Versión Arch | Licencia raw | Clase | Estado | Notas |
|---|---|---|---|---|---|---|
| `python-torchvision` | extra | 0.29.2-1 | `BSD-3-Clause` | Mixed | `pending_request` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-keras` | extra | 3.16.0-1 | `Apache-2.0` | Mixed | `pending_request` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-psutil` | extra | 7.2.2-1 | `BSD-3-Clause` | FOSS | `pending_request` |  |
| `python-tqdm` | extra | 4.70.2-1 | `MIT, MPL-2.0` | FOSS | `pending_request` |  |
| `python-ipywidgets` | extra | 8.1.9-1 | `BSD-3-Clause` | FOSS | `pending_request` |  |
| `python-papermill` | extra | 2.7.0-1 | `BSD-3-Clause` | FOSS | `pending_request` |  |
| `python-pytest-benchmark` | extra | 5.3.1-1 | `BSD-2-Clause` | FOSS | `pending_request` |  |
| `python-pytest-xdist` | extra | 3.9.0-1 | `MIT` | FOSS | `pending_request` |  |
| `python-pyelftools` | extra | 0.33-1 | `Unlicense` | FOSS | `pending_request` |  |
| `perf` | extra | 7.3.9-1 | `GPL-2.0-only` | FOSS | `pending_request` |  |
| `python-black` | extra | 26.12.0-1 | `MIT` | FOSS | `pending_request` |  |
| `cython` | extra | 3.3.2-1 | `Apache-2.0` | FOSS | `pending_request` |  |
| `pybind11` | extra | 3.1.0-1 | `BSD-3-Clause` | FOSS | `pending_request` |  |
| `gcc-fortran` | core | 16.2.1+r23+gd564253eb6c8-1 | `GPL-3.0-or-later WITH GCC-exception-3.1, GFDL-1.3-or-later` | FOSS | `pending_request` |  |
| `ocl-icd` | extra | 2.3.5-1 | `BSD-2-Clause` | FOSS | `pending_request` |  |
| `opencl-headers` | extra | 2:2026.05.29-1 | `Apache-2.0` | FOSS | `pending_request` |  |
| `pocl` | extra | 7.2-2 | `MIT` | FOSS | `pending_request` |  |
| `python-pyopencl` | extra | 1:2026.1.4-1 | `Apache-2.0, BSD-3-Clause, MIT, MIT` | FOSS | `pending_request` |  |

### GPU AMD (ROCm)

| Paquete | Fuente/repo | Versión Arch | Licencia raw | Clase | Estado | Notas |
|---|---|---|---|---|---|---|
| `python-pytorch-rocm` | extra | 2.15.0-5 | `BSD-3-Clause-Modification` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-pytorch-opt-rocm` | extra | 2.15.0-5 | `BSD-3-Clause-Modification` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-onnxruntime-rocm` | extra | 1.32.0-1 | `MIT` | FOSS | `pending_request`; `requires_hardware_validation` |  |
| `python-cupy-rocm-gfx9` | extra | 14.2.0-3 | `MIT` | FOSS | `pending_request`; `requires_hardware_validation` | CuPy ROCm para objetivo gfx9; pendiente de catálogo central y validación en hardware. |
| `python-cupy-rocm-gfx10` | extra | 14.2.0-3 | `MIT` | FOSS | `pending_request`; `requires_hardware_validation` | CuPy ROCm para objetivo gfx10; pendiente de catálogo central y validación en hardware. |
| `python-cupy-rocm-gfx11` | extra | 14.2.0-3 | `MIT` | FOSS | `pending_request`; `requires_hardware_validation` | CuPy ROCm para objetivo gfx11; pendiente de catálogo central y validación en hardware. |
| `python-cupy-rocm-gfx12` | extra | 14.2.0-3 | `MIT` | FOSS | `pending_request`; `requires_hardware_validation` | CuPy ROCm para objetivo gfx12; pendiente de catálogo central y validación en hardware. |
| `python-aotriton` | extra | 0.15b-2 | `MIT` | FOSS | `pending_request`; `requires_hardware_validation` |  |
| `rocm-hip-sdk` | extra | 10.2-1 | `LicenseRef-None` | Unknown | `not_admissible_unknown` | Metapaquete vacío: componentes FOSS pero declara LicenseRef-None (no verificable); el add-on GPU lo excluye y el catálogo central lo rechaza. Revisar licencia/cierre real antes de proponer. |
| `rocm-ml-sdk` | extra | 10.2-1 | `LicenseRef-None` | Unknown | `not_admissible_unknown` | Metapaquete vacío: componentes FOSS pero declara LicenseRef-None (no verificable); el add-on GPU lo excluye y el catálogo central lo rechaza. Revisar licencia/cierre real antes de proponer. |
| `rocm-hip-runtime` | extra | 10.2-1 | `LicenseRef-None` | Unknown | `not_admissible_unknown` | Metapaquete vacío: componentes FOSS pero declara LicenseRef-None (no verificable); el add-on GPU lo excluye y el catálogo central lo rechaza. Revisar licencia/cierre real antes de proponer. |
| `rocm-hip-libraries` | extra | 10.2-1 | `LicenseRef-None` | Unknown | `not_admissible_unknown` | Metapaquete vacío: componentes FOSS pero declara LicenseRef-None (no verificable); el add-on GPU lo excluye y el catálogo central lo rechaza. Revisar licencia/cierre real antes de proponer. |
| `rocm-language-runtime` | extra | 10.2-1 | `LicenseRef-None` | Unknown | `not_admissible_unknown` | Metapaquete vacío: componentes FOSS pero declara LicenseRef-None (no verificable); el add-on GPU lo excluye y el catálogo central lo rechaza. Revisar licencia/cierre real antes de proponer. |
| `rocm-opencl-sdk` | extra | 10.2-1 | `LicenseRef-None` | Unknown | `not_admissible_unknown` | Metapaquete vacío: componentes FOSS pero declara LicenseRef-None (no verificable); el add-on GPU lo excluye y el catálogo central lo rechaza. Revisar licencia/cierre real antes de proponer. |

### GPU NVIDIA (CUDA)

| Paquete | Fuente/repo | Versión Arch | Licencia raw | Clase | Estado | Notas |
|---|---|---|---|---|---|---|
| `python-pytorch-cuda` | extra | 2.15.0-5 | `BSD-3-Clause-Modification` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-torchvision-cuda` | extra | 0.29.2-1 | `BSD-3-Clause` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-tensorflow-cuda` | extra | 2.22.0-4 | `Apache-2.0` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-onnxruntime-cuda` | extra | 1.32.0-1 | `MIT` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-cupy` | extra | 14.2.0-3 | `MIT` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-pycuda` | extra | 2026.1-4 | `Apache-2.0, MIT` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-numba-cuda` | extra | 0.30.4-2 | `BSD-2-Clause` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `nsight-compute` | extra | 2026.4.1.3-1 | `LicenseRef-NVIDIA-SLA` | Proprietary | `pending_request`; `requires_hardware_validation` |  |
| `nsight-systems` | extra | 2026.5.2.448-1 | `LicenseRef-NVIDIA-SLA` | Proprietary | `pending_request`; `requires_hardware_validation` |  |
| `cccl` | extra | 3.5.0-1 | `Apache-2.0` | FOSS | `pending_request` |  |
| `linux-firmware-nvidia` | extra (archivo firmware) | — | licencias vendor/WHENCE | Mixed | `pending_request` | Firmware GPU redistribuible con blobs vendor; prerrequisito manual de hardware, no instalado automáticamente; no verificado en catálogo central. |
| `python-pytorch-opt-cuda` | extra | 2.15.0-5 | `BSD-3-Clause-Modification` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-tensorflow-opt-cuda` | extra | 2.22.0-4 | `Apache-2.0` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |

### GPU Intel (oneAPI/Level Zero)

| Paquete | Fuente/repo | Versión Arch | Licencia raw | Clase | Estado | Notas |
|---|---|---|---|---|---|---|
| `python-pytorch-xpu` | extra | 2.15.0-5 | `BSD-3-Clause-Modification` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `python-pytorch-opt-xpu` | extra | 2.15.0-5 | `BSD-3-Clause-Modification` | Mixed | `pending_request`; `requires_hardware_validation` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |
| `intel-oneapi-toolkit` | extra | 2026.0.1.27+c9c3d3e3_ddb4_490e_bb41_6e9041ba32a7-3 | `LicenseRef-Intel-EULA-Developer-Tools AND LicenseRef-Intel-Simplified` | Proprietary | `pending_request` |  |
| `intel-graphics-compiler` | extra | 1:2.43.9-1 | `MIT, Apache-2.0 WITH LLVM-exception` | FOSS | `pending_request` |  |
| `intel-gmmlib` | extra | 22.10.2-1 | `MIT` | FOSS | `pending_request` |  |
| `igsc` | extra | 1.3.3-1 | `Apache-2.0` | FOSS | `pending_request` |  |
| `intel-media-driver` | extra | 26.3.5-1 | `BSD-3-Clause, MIT` | FOSS | `pending_request` |  |
| `vpl-gpu-rt` | extra | 26.3.5-1 | `MIT` | FOSS | `pending_request` |  |
| `linux-firmware-intel` | extra (archivo firmware) | — | licencias vendor/WHENCE/Apache/GPL | Mixed | `pending_request` | Firmware GPU/SoC con blobs vendor; prerrequisito manual de hardware, no instalado automáticamente; no verificado en catálogo central. |
| `intel-oneapi-tbb` | extra | 2023.3.0_376-1 | `Apache-2.0 AND LicenseRef-Intel-EULA-Developer-Tools AND LicenseRef-Intel-Simplified` | Mixed | `pending_request` | Mixed por dependencias propietarias (oneAPI/CUDA/NVIDIA); requeriría warnings/consentimiento. |

## Ya verificados en catalogo central (no pendientes)

- Activos en `profile.yaml`: `python-numpy`, `python-scikit-learn`, etc.; `intel-oneapi-mkl` es dependencia propietaria declarada de `python-pytorch` (Mixed) y no se instala por si sola.
- Verificados en catalogo central pero no activos en `profile.yaml`: `openblas` (alternativa BLAS), `python-llvmlite` (dependencia de `python-numba`), `python-triton` (compilador GPU FOSS, requiere stack GPU no validado), `intel-oneapi-dpcpp-cpp` (propietario EULA Intel), `cudnn`, `cuda`, `nvidia-utils`, etc. (add-ons GPU/otros perfiles). No son propuestas pendientes.

## AUR y upstream evaluados (no admisibles en perfil activo)

| Entrada | Fuente | Licencia declarada | Motivo |
|---|---|---|---|
| `python-jax`, `python-jaxlib`, `python-jaxlib-cuda`, `python-jax-rocm`, `python-flax`, `python-optax` | AUR revisado | Apache-2.0 | AUR no auditado/build no probado; JAX no está en repos oficiales Arch del snapshot. Alternativa: wheels en venv aislado/contenedor si el usuario acepta su licencia. |
| `python-transformers`, `python-accelerate` | AUR revisado | Apache-2.0 | AUR no auditado; usar PyPI en venv aislado si se necesita, nunca en profile.yaml. |
| `python-optuna`, `python-mlflow`, `python-wandb`, `py-spy`, `python-scalene` | AUR revisado | MIT/BSD/Apache según RPC | AUR no auditado; `wandb` es servicio/agente cloud propietario, excluido; tracking local puede evaluarse upstream en venv. |
| `python-tensorflow-rocm`, `python-tensorflow-opt-rocm` | AUR revisado (OOD 2026-07-04) | Apache-2.0 | OOD; no hay paquete oficial Arch ROCm de TensorFlow. |
| `micromamba`, `micromamba-bin`, `python-conda` | AUR revisado | BSD-3-Clause | AUR no auditado; `pixi` oficial Arch queda pendiente de catálogo si se necesita Conda-forge. |
| `miniconda3` | AUR revisado (OOD) | BSD-3-Clause | OOD y canales/defaults con términos de Anaconda; no admitido. |
| `anaconda` | AUR revisado | custom | Licencia `custom` no verificable como FOSS; rechazado. |

## Variantes y notas de compatibilidad

- `python-pytorch-opt`, `python-pytorch-opt-cuda`, `python-pytorch-opt-rocm`, `python-pytorch-opt-xpu`,
  `python-tensorflow-opt`, `python-tensorflow-opt-cuda`: alternativas AVX2/opt con la misma clase y
  conflictos que sus variantes base; no se activan en `profile.yaml` y se documentan en `COMPATIBILITY.md`.
- `python-tensorflow-rocm` no existe en repos oficiales Arch; no prometer aceleración TensorFlow en AMD.
- `rocm-hip-sdk`, `rocm-ml-sdk`, `rocm-hip-runtime`, `rocm-hip-libraries`, `rocm-language-runtime` y
  `rocm-opencl-sdk` se excluyen por `LicenseRef-None` en Arch; el add-on `amd-gpu-compute` usa componentes
  ROCm verificados (`hip-runtime-amd`, `hipblas`, `rocminfo`, etc.).
- Firmware/driver (`nvidia-utils`, `nvidia-open-dkms`, `linux-firmware-*`, `amdgpu`, `i915`/`xe`) no
  se instala automáticamente por AI/ML ni por los subperfiles; es prerrequisito manual y no está
  activo en `profiles/ai-ml/profile.yaml`.

