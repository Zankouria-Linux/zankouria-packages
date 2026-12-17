# Perfil AI/ML y GPU Computing (`ai-ml`)

Perfil opcional de `zankouria-packages` para ciencia de datos, aprendizaje
automatico y computo cientifico en CPU. `default_enabled: false`: no se instala
al elegir el perfil base. El contrato v1.0 usa un unico `profile.yaml` por
perfil; los grupos funcionales de abajo se reflejan en los roles `required`,
`recommended` y `optional` y en la justificacion de cada paquete, sin un unico
grupo gigante obligatorio. Los complementos GPU son add-ons separados de
`kind: gpu-compute` (no se incluyen en este perfil) y requieren seleccion
explicita.

## Alcance y principios

- FOSS-first: los subperfiles de trabajo diario usan paquetes de los repositorios
  oficiales Arch (`core`, `extra`, `multilib`) con licencia FOSS verificada.
- Los paquetes `Mixed` o `Proprietary` solo aparecen en subperfiles/add-ons
  opt-in con advertencia y consentimiento explicito; nunca se instalan solos.
- No se incluyen pesos de modelos, datasets ni checkpoints. El perfil solo
  contiene metadatos de paquetes; los modelos y datos tienen licencias propias.
- Los complementos GPU son independientes del perfil AI/ML. Instalar el perfil
  AI/ML no instala ningun driver, firmware GPU ni libreria propietaria.
- No se incluyen paquetes con licencia `Unknown` en listas activas.
- Se prefieren paquetes de repos oficiales. La evaluacion AUR se documenta en
  `COMPATIBILITY.md`/`LICENSES.md` y la evidencia, fuera de listas activas.
- No se modifican paquetes del Python del sistema con `pip` fuera de un entorno
  aislado; los paquetes oficiales se gestionan con `pacman`.

## Subperfiles

| Subperfil | Contenido | Licencia predominante |
|---|---|---|
| `ai-base-cpu` | Python, entornos aislados, NumPy, SciPy, Pandas, Scikit-learn y utilidades base | FOSS |
| `ml-frameworks` | Interoperabilidad y datos ML: ONNX Runtime CPU, Safetensors, Hugging Face Hub, SentencePiece, PyArrow, Polars, NetworkX | FOSS |
| `deep-learning` | PyTorch, TensorFlow y TensorBoard (opt-in) | Mixed (dependencias Intel oneAPI obligatorias) |
| `ai-research-tools` | JupyterLab, IPython kernel, Dask, Matplotlib/Seaborn, OpenCV y profiling/depuracion | FOSS |
| `ai-dev-toolchain` | Compilacion nativa (gcc/clang/cmake/ninja), empaquetado Python (build/wheel/setuptools) y linters (ruff) | FOSS |

`deep-learning` es un subperfil separado y explicito porque los paquetes
oficiales Arch de PyTorch y TensorFlow declaran licencia FOSS pero dependen
obligatoriamente de componentes `intel-oneapi-*` con licencia propietaria
(`LicenseRef-Intel-Simplified` / `LicenseRef-Intel-EULA-Developer-Tools`).
Keras y TorchVision heredan esa clasificacion `Mixed` por dependencia cuando
se incorporen al catalogo verificado; en este manifiesto solo estan activos
`python-pytorch` y `python-tensorflow` (ver `COMPATIBILITY.md`).

## Complementos GPU (separados)

| Add-on | Hardware | Paquetes base | Notas |
|---|---|---|---|
| `amd-gpu-compute` | AMD con arquitectura soportada por ROCm | ROCm 10.2 (MIT/NCSA/BSD/Apache) | `python-pytorch-rocm` y variantes son Mixed por `intel-oneapi-mkl`; requiere verificar `gfx` soportado |
| `nvidia-gpu-compute` | NVIDIA Turing o posterior con modulos abiertos | CUDA Toolkit, cuDNN, NCCL, bindings | CUDA/cuDNN/driver son propietarios o Mixed; consentimiento obligatorio; el driver no se instala |
| `intel-gpu-compute` | Intel Gen12+/Arc segun lista upstream de compute-runtime | NEO `intel-compute-runtime`, Level Zero, IGC | PyTorch XPU oficial es Mixed por oneAPI propietario; no hay paquete oficial Arch de JAX/TensorFlow Intel GPU |

Ningun add-on instala automaticamente el driver del kernel ni firmware
(`gpu_addon.driver_auto_install: false` en el contrato). Las
condiciones de hardware, drivers y arquitecturas estan en
[`COMPATIBILITY.md`](COMPATIBILITY.md). El driver NVIDIA y el firmware GPU son
prerrequisitos manuales documentados; los paquetes de driver/firmware quedan
fuera de `profiles/ai-ml/` y corresponden a los add-ons GPU separados
(`driver_auto_install: false`), sin seleccion por defecto.

## Advertencias de espacio y recursos

Los tamanos son los del paquete directo en el snapshot Arch consultado
(2026-12-17); el cierre completo de dependencias puede ser mucho mayor:

| Paquete o grupo | Descarga aprox. | Instalado aprox. |
|---|---:|---:|
| `python-pytorch` | 86.6 MiB | 499.8 MiB |
| `python-pytorch-cuda` | 750.8 MiB | 1.36 GiB |
| `python-pytorch-rocm` | 417.7 MiB | 926.3 MiB |
| `python-pytorch-xpu` | 733.0 MiB | 1.29 GiB |
| `cuda` | 2.58 GiB | 5.95 GiB |
| `cudnn` | 414.7 MiB | 823.3 MiB |
| `rocm-hip-sdk` (metapaquete) | ~2 KiB | 0 B (arrastra `hipblaslt`, `miopen-hip`, `rocblas`, `rocfft`, etc.) |
| `miopen-hip` | 2.20 GiB | 8.27 GiB |
| `hipblaslt` | 2.17 GiB | 2.91 GiB |
| `intel-oneapi-toolkit` | 2.06 GiB | 9.05 GiB |
| `jupyterlab` | 4.7 MiB | 36.4 MiB |

El cierre de dependencias de `python-pytorch-rocm` (incluyendo base compartida)
ronda 8.9 GiB de descarga y 28.7 GiB instalados; el de `python-pytorch-cuda`
ronda 4.6 GiB de descarga y 11.8 GiB instalados. Evitar instalar varios
frameworks GPU en la misma maquina sin planificar espacio. Las GPUs consumen
ademas VRAM y requieren modelos/datasets externos no incluidos.

## Gestion de Python y entornos

- Arch en el snapshot consultado usa Python `3.14.10-1`; los paquetes
  oficiales `python-*` estan construidos contra ese ABI.
- Para proyectos con dependencias pip/wheels usar `venv`, `uv`, `pixi` o
  contenedores; no ejecutar `pip install` sobre el Python del sistema fuera de
  un entorno aislado (riesgo de conflicto con `pacman`).
- Los wheels upstream de TensorFlow declaran Python 3.9-3.12; para usar esos
  wheels con Python mas nuevo o versiones CUDA/ROCm concretas, usar contenedor
  o entorno aislado con la version de Python soportada.
- JAX no esta en repos oficiales Arch en el snapshot; las opciones AUR
  evaluadas (`python-jax`, `python-jaxlib`, `python-flax`, `python-optax`) no
  estan activas ni verificadas en build. Ver `COMPATIBILITY.md`.

## Documentacion relacionada

- [`COMPATIBILITY.md`](COMPATIBILITY.md): compatibilidad Python, frameworks,
  ROCm/CUDA/Intel, matrices de GPU, fuentes y fecha de consulta.
- [`LICENSES.md`](LICENSES.md): clasificacion de licencias, dependencias
  propietarias y notas de redistribucion/patentes.
- El manifiesto del perfil es `profiles/ai-ml/profile.yaml`, conforme al
  contrato comun v1.0; el catalogo verificado central es
  `profiles/catalog/verified-packages.yaml` (propiedad de Agente 1).
