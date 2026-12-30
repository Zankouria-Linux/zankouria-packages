# Compatibilidad AI/ML, Python y GPU Computing

Fecha de consulta: **2026-12-17 (UTC)**. No se verifico empiricamente en
hardware GPU la ejecucion de frameworks (PyTorch/TensorFlow/CuPy); esta ficha se
basa en metadatos de paquetes, fuentes oficiales, documentacion upstream y una
sonda **read-only** de ROCm en el host de pruebas (ver seccion). Evidencia en
`agent-05-evidence/`.

## Fuentes consultadas

- Bases oficiales Arch Linux `core`, `extra`, `multilib`:
  `https://geo.mirror.pkgbuild.com/{core,extra,multilib}/os/x86_64/{repo}.db`
  descargadas el 2026-12-17. SHA-256:
  - `core.db`: `aa1b5bc5f6cb277757af50f1b3c8d50c67d1b8171b4606507c6e53c16e27e900`
  - `extra.db`: `b70878ffa060439d5657aa2e9e1d0f3a2f6f49d30935aefc72fa790bbe4911f7`
  - `multilib.db`: `3a30de417c4015d7944eb16fe7f89ed79438fca0187a40a016db3d60f0424f23`
- API de paquetes Arch (`https://archlinux.org/packages/search/json/?name=...`):
  consultada pero sujeta a reinicios de conexion tras consultas masivas; el
  inventario final se fijo contra las bases oficiales del mirror con hashes.
- AUR RPC v5 (`https://aur.archlinux.org/rpc/v5/search/...` e `info?arg[]=...`):
  consultado el 2026-12-17; resultados en `aur-searches.json` y
  `aur-info-selected.json`.
- Documentacion upstream:
  - NVIDIA open GPU kernel modules README y README del driver 620.85.02
    (`kernel_open.html`): modulos abiertos MIT/GPL-2.0, GPU Turing o posteriores;
    Blackwell y posteriores solo con modulos abiertos.
  - ROCm compatibility matrix y system requirements (ROCm 10.2.0).
  - Intel compute-runtime README (plataformas soportadas y legado).
  - JAX installation docs (CPU, `jax[cuda13]`, `jax[rocm7-local]`, Intel oneAPI).
  - PyPI JSON API (`https://pypi.org/pypi/{torch,tensorflow,...}/json`) e indice
    CPU oficial de PyTorch (`https://download.pytorch.org/whl/cpu/`) consultados el
    2026-12-17; metadatos guardados en `agent-05-evidence/python-pypi-metadata.json`.
  - LICENSES upstream de NumPy, PyTorch, TensorFlow y JupyterLab.

## Python base y aislamiento de entornos

- Python Arch en el snapshot: `python 3.14.10-1` (`core`, PSF-2.0).
- Los paquetes oficiales `python-*` de Arch se compilan contra el Python del
  sistema y su ABI; instalarlos con `pacman` es seguro para `pacman`. No se debe
  ejecutar `pip install` como root ni sobre el Python del sistema fuera de un
  entorno aislado.
- Flujos recomendados para proyectos (implementados y probados en
  `profiles/ai-ml/workflows/`, ver su `README.md`):
  - `python -m venv .venv` (stdlib, por defecto) o `uv venv .venv` (opt-in) para
    proyectos con wheels PyPI; no mezclar paquetes pip con paquetes `pacman` en
    el mismo entorno salvo `--system-site-packages` de forma deliberada.
  - `pixi` (oficial, BSD-3-Clause) o contenedores para reproducibilidad y
    toolchains conda/conda-forge.
  - `uv` (oficial, MIT/Apache-2.0) para resolver/instalar entornos rapido.
  - Contenedores (Docker/Podman) para CUDA/ROCm con versiones fijadas.
- `micromamba`, `conda`, `miniconda3` y `anaconda` no estan en repos oficiales
  Arch en el snapshot; se evaluaron en AUR (`micromamba`/`micromamba-bin`
  BSD-3-Clause, `python-conda` BSD-3-Clause, `miniconda3` OOD, `anaconda`
  licencia `custom` no verificable como FOSS). No estan activos en el perfil.

## Frameworks de aprendizaje automatico

| Framework | Disponibilidad oficial Arch (2026-12-17) | Licencia / clase | Compatibilidad observada |
|---|---|---|---|
| NumPy | `python-numpy 2.5.5-1` extra | FOSS (Arch `custom`; upstream BSD-3-Clause) | Python 3.14; depende `cblas` y `lapack`; `blas-openblas` acelera |
| SciPy / Pandas / Scikit-learn | `python-scipy 1.18.1-1`, `python-pandas 2.3.3-7`, `python-scikit-learn 1.10.0-1` extra | FOSS BSD-3-Clause | Python 3.14; CPU |
| PyTorch | `python-pytorch 2.15.0-5`, `python-pytorch-opt`, `-cuda`, `-opt-cuda`, `-rocm`, `-opt-rocm`, `-xpu`, `-opt-xpu` extra | Mixed (paquete BSD-3-Clause-Modification; dependencias obligatorias `intel-oneapi-mkl`/`intel-oneapi-openmp` propietarias; variantes CUDA anaden `cuda`/`cudnn`) | Paquetes oficiales recompilados para Python 3.14. PyPI `torch 2.16.0` (`requires_python >=3.11`) publica wheels `cp314`, pero el wheel Linux por defecto declara `cuda-toolkit[cudart,...]`/`nvidia-*` (propietarios, multi-GiB); el indice CPU oficial ofrece `2.16.0+cpu`. ROCm valida PyTorch 2.15.0 con Python 3.14/3.13/3.12/3.11; CUDA 13.5 en Arch |
| TorchVision | `python-torchvision 0.29.2-1`, `python-torchvision-cuda 0.29.2-1` extra | Mixed (BSD-3-Clause; arrastra PyTorch/MKL) | Misma version/ABI que PyTorch; conflictua variantes entre si |
| TensorFlow | `python-tensorflow 2.22.0-4`, `python-tensorflow-opt`, `-cuda`, `-opt-cuda` extra | Mixed (Apache-2.0; dependencias `intel-oneapi-openmp` y runtime/compilador con EULA propietaria; variante CUDA anade CUDA/cuDNN via `python-pycuda`) | Paquete Arch reconstruido para Python 3.14.10. PyPI `tensorflow 2.22.0` (`requires_python >=3.10`) publica wheel Linux `cp314`; las dependencias CUDA/NVIDIA (`and-cuda`) son extra opcional (`nvidia-*-cu12`), no del wheel base CPU |
| Keras | `python-keras 3.16.0-1` extra | Mixed (Apache-2.0; depende `python-tensorflow`, por tanto oneAPI) | Depende de TensorFlow; `python-pytorch` como optdep |
| JAX | No existe paquete oficial Arch en el snapshot | AUR `python-jax 0.12.1-1`, `python-jaxlib 0.12.1-1`, `python-jaxlib-cuda 0.12.1-1`, `python-jax-rocm 0.10.2-1`, `python-flax 0.12.12-1`, `python-optax 0.2.9-1` (Apache-2.0, AUR no auditado/build no probado) | Upstream recomienda wheels `pip install jax` (CPU), `jax[cuda13]` o `jax[rocm7-local]`/`jax[rocm10]`; no incluido en subperfiles activos; pendiente de revision/AUR o uso en venv/contenedor |
| ONNX / ONNX Runtime | `python-onnx 1:1.23.2-3`, `python-onnxruntime-cpu 1.32.0-1`, `-cuda`, `-rocm`, `-opt-cuda`, `-opt-rocm` extra | FOSS MIT salvo variante `-cuda` Mixed (depende CUDA/cuDNN) | CPU y ROCm FOSS; variantes CUDA con consentimiento; conflictuan entre variantes |
| Hugging Face / datos | `python-safetensors 0.8.0-1`, `python-huggingface-hub 1:2.7.0-1`, `python-datasets 5.2.0-1`, `python-sentencepiece 0.2.3-3` extra | FOSS (Apache-2.0) | No incluyen pesos ni datasets; `transformers`/`accelerate` solo AUR evaluado (no activo) |
| Triton | `python-triton 3.9.0-1` extra | FOSS MIT | Compilador GPU; `python-pytorch-rocm` lo arrastra; para NVIDIA/AMD requiere stack GPU compatible |
| CuPy | `python-cupy 14.2.0-3` (CUDA), `python-cupy-rocm-gfx9/10/11/12 14.2.0-3` (ROCm) extra | FOSS MIT en ROCm; CUDA Mixed por `cuda` | Paquetes ROCm separados por objetivo `gfx`; elegir el que corresponda a la GPU |
| pycuda / numba-cuda | `python-pycuda 2026.1-4`, `python-numba-cuda 0.30.4-2` extra | Mixed (dependen `cuda`/`nvidia-utils`) | Solo complemento NVIDIA con consentimiento |
| TensorBoard | `tensorboard 2.22.0-1` extra | FOSS Apache-2.0 | Opcional en `deep-learning` |
| Profiling oficial | `perf 7.3.9-1`, `python-pytest-benchmark 5.3.1-1`, `python-pyelftools 0.33-1`, `gdb 18.1-3`, `valgrind 3.25.1-9` | FOSS | `perf` requiere permisos/paranoid segun sistema |
| Profiling no oficial | `py-spy`, `python-scalene`, `python-optuna`, `python-mlflow`, `python-wandb`, `python-transformers`, `python-accelerate` en AUR | FOSS declarado en RPC (MIT/BSD/Apache) pero AUR no auditado; algunos OOD | Fuera de subperfiles activos; evaluar antes de adoptar |
| `line_profiler`, `memory_profiler` | Sin paquete oficial ni resultado AUR por nombre en la busqueda consultada | no incluido | Pendiente; usar `perf`/`cProfile`/benchmarks oficiales o evaluar upstream en venv |

### Variantes AVX2/opt

Arch publica variantes `python-pytorch-opt`, `python-pytorch-opt-cuda`,
`python-pytorch-opt-rocm`, `python-pytorch-opt-xpu` y `python-tensorflow-opt`,
`python-tensorflow-opt-cuda`. Comparten licencia/clasificacion y conflictuan con
las variantes no `opt`; no se instalan juntas. El perfil solo referencia las
variantes base; las `opt` se documentan como alternativas manuales para CPU con
AVX2.


## PyTorch/TensorFlow: verificacion actual de compatibilidad (2026-12-17)

- **Arch oficial (catalogo central):** `python-pytorch 2.15.0-5` y
  `python-tensorflow 2.22.0-4` estan construidos contra Python 3.14.10; ambos son
  `Mixed` por dependencias obligatorias propietarias de Intel oneAPI (MKL/OpenMP/
  runtime), por lo que siguen siendo `optional` en `profile.yaml`, se agrupan en
  el subperfil `deep-learning` y exigen consentimiento explicito. No se
  instalaron en el host de pruebas para no modificar el sistema ni descargar
  varios GiB sin consentimiento.
- **PyPI (consulta 2026-12-17):** `torch 2.16.0` requiere Python >=3.11 y ofrece
  wheels `cp314`; en Linux el wheel por defecto declara `cuda-toolkit[...]
  ==13.2.2`, `nvidia-cublas==13.4.3.11`, `nvidia-cudnn-cu13`,
  `nvidia-nccl-cu13`, `nvidia-nvshmem-cu13` y `triton~=3.9.0` (propietarios/
  Mixed, varios GiB). Para CPU-only usar el indice oficial
  `https://download.pytorch.org/whl/cpu` (listado observado: `2.16.0+cpu` para
  `cp314`) o el paquete Arch. `tensorflow 2.22.0` requiere Python >=3.10 y ofrece
  wheel `cp314`; su wheel base CPU depende de NumPy/Keras/protobuf/etc. y las
  dependencias NVIDIA CUDA 12 (`nvidia-*-cu12`) estan en el extra `and-cuda`.
- **Prueba real CPU en venv temporal (2026-12-17):** se instalo explicitamente
  `torch 2.16.0+cpu` desde `requirements-torch-cpu.txt` en un `.venv` temporal
  del proyecto PyTorch: `import torch` OK, `torch.cuda.is_available() == False`
  (wheel CPU, sin CUDA), `TinyMLP` forward shape `(2, 3)`, `train_one_step`
  loss `1.1085`, y `pytest -q` de la plantilla `2 passed`. No se probo
  ejecucion en GPU ni TensorFlow; evidencia en
  `agent-05-evidence/pytorch-cpu-temp-venv-test.log`.
- **Consecuencia practica:** la plantilla `profiles/ai-ml/workflows/pytorch-project/`
  no instala `torch` automaticamente; documenta ambas rutas explicitas y mantiene
  el test de forward en skip si torch no esta instalado. Cualquier uso de
  TensorFlow/PyTorch con GPU (CUDA/ROCm/XPU) requiere add-on GPU separado,
  hardware/driver compatible, consentimiento y **no** se afirma funcionamiento
  sin prueba real en GPU.

## Sonda read-only de GPU en el host de pruebas (2026-12-17)

El host de trabajo del ciclo es CachyOS Linux (base Arch, `python 3.14.10-4`,
CPU AMD Ryzen 9 5950X) con una GPU **AMD Radeon RX 9070 XT** (PCI `1002:7550`,
`gfx1201`) y nodos `/dev/kfd` y `/dev/dri/renderD128`. Se ejecutaron solo
comandos de lectura, sin instalar drivers/firmware/paquetes ni ejecutar
frameworks GPU:

- `rocminfo` (ROCm runtime 10.2 del host, `rocm-core`/`hip-runtime-amd`/
  `rocminfo 10.2`): modulo `ROCk` cargado, agente CPU Ryzen 9 5950X y agente GPU
  AMD.
- `rocm-smi --showproductname --showid`: `AMD Radeon RX 9070 XT`, Device ID
  `0x7550`, `GFX Version: gfx1201` (la propia herramienta avisa que rocm-smi
  esta deprecado en ROCm 10.1+ a favor de amdsmi).
- Limitacion: esto solo demuestra visibilidad del runtime ROCm/GPU en el host;
  **no** valida `import torch`, CUDA, ROCm PyTorch, CuPy, TensorFlow ni ningun
  add-on GPU. No habia GPU NVIDIA/Intel en el host para sondear. Evidencia:
  `agent-05-evidence/gpu-readonly-probe.log`.
- Evidencia funcional acotada posterior del ciclo `post-merge-validation-2026-12-18`
  (host CachyOS 2026-12-29, informe `14-hardware-functional-validation.md`):
  render Vulkan basico (`vkcube`, 2 frames, RADV GFX1201) y kernel HIP `vecadd`
  (`bad_results=0`) PASS acotado en AMD RX 9070 XT; PyTorch no estaba instalado
  (`torch_spec=False`) y entrenamiento/inferencia PyTorch/ROCm/TensorFlow siguen
  **no verificados**. Es evidencia de host de pruebas, no de la ISO Zankouria ni
  de una instalacion Zankouria.

## GPU Computing

### NVIDIA (`nvidia-gpu-compute`)

- Paquetes oficiales Arch observados: `nvidia-utils 620.85.02-1` y
  `opencl-nvidia 620.85.02-1` (propietarios, `LicenseRef-NVIDIA-Driver-License-Agreement`);
  `nvidia-open 620.85.02-4`, `nvidia-open-dkms 620.85.02-1`,
  `nvidia-open-lts 1:620.85.02-4` (mitad kernel MIT/GPL-2.0-only, pero
  dependen de `nvidia-utils` propietario: clase `Mixed`); `cuda 13.5.1-1`
  (`LicenseRef-NVIDIA-CUDA`, 2.58 GiB descarga / 5.95 GiB instalado),
  `cudnn 9.29.0.40-1` (`LicenseRef-NVIDIA-cuDNN`), `nccl 2.32.7-1` (FOSS
  BSD-3-Clause), `cccl 3.5.0-1` (FOSS Apache-2.0),
  `python-pytorch-cuda`, `python-torchvision-cuda`, `python-tensorflow-cuda`,
  `python-onnxruntime-cuda`, `python-cupy`, `python-pycuda`,
  `python-numba-cuda` (todos Mixed), `nsight-compute`/`nsight-systems`
  (propietarios, EULA NVIDIA SLA).
- No se observo `nvidia-dkms` ni `nvidia` propietario en los repos oficiales
  del snapshot; `nvidia-open-dkms` provee `nvidia-dkms` y `nvidia-open`.
- Compatibilidad de modulos abiertos segun NVIDIA: Turing o posteriores;
  el README del driver 620.85.02 indica que la variante propietaria soporta
  Turing, Ampere, Ada y Hopper, mientras Blackwell y posteriores solo usan
  modulos abiertos. GPU anteriores a Turing no tienen soporte de modulos
  abiertos en este stack oficial; no se incluye driver legacy en el perfil.
- Elegir modulo segun kernel: `nvidia-open` para `linux`, `nvidia-open-lts`
  para `linux-lts`, `nvidia-open-dkms` para otros kernels/custom. No asumir que
  un unico paquete sirve para todos los kernels/GPU.
- El driver (`nvidia-utils` + modulo kernel) y firmware (`linux-firmware-nvidia`,
  binario redistribuible con licencias vendor) **no se instalan automaticamente**
  por instalar AI/ML ni por activar el add-on; son prerrequisito manual y
  requieren consentimiento explicito de licencias propietarias/Mixed.
- `cuda` 13.5.1 requiere un driver NVIDIA compatible (comprobar matriz de
  compatibilidad CUDA/driver antes de actualizar); no se afirma una version
  minima no verificada en hardware.

### AMD (`amd-gpu-compute`)

- ROCm Arch 10.2 en `extra`: `rocm-core`, `hip-runtime-amd`, `rocm-hip-sdk`,
  `rocm-hip-runtime`, `rocm-hip-libraries`, `rocm-ml-sdk`, `rocminfo`,
  `rocblas`, `hipblas`, `hipblaslt`, `rocfft`, `miopen-hip`, `rccl`,
  `rocm-opencl-runtime`, `amdsmi`, `roctracer`, `rocprofiler-sdk`, etc.
  Licencias MIT/NCSA/BSD-3-Clause/Apache-2.0 (FOSS). Los metapaquetes
  `rocm-hip-*` tienen `LicenseRef-None` en metadatos Arch por ser paquetes
  vacios sin archivos; sus componentes son FOSS. `rocm-hip-sdk` no contiene
  binarios propios pero instala un arbol grande (ver README).
- Paquetes de framework AMD: `python-pytorch-rocm 2.15.0-5` (Mixed: arrastra
  `intel-oneapi-mkl` propietario) y `python-onnxruntime-rocm 1.32.0-1` (FOSS);
  `python-cupy-rocm-gfx9`, `gfx10`, `gfx11`, `gfx12` (FOSS) para el objetivo
  `gfx` concreto. `python-tensorflow` ROCm no esta en repos oficiales; AUR
  `python-tensorflow-rocm 2.20.0-2` esta OOD (2026-07-04) y no se activa.
- ROCm 10.2.0 matriz oficial: soporta Instinct MI355X/MI350X (`gfx950`),
  MI325X/MI300X/MI300A (`gfx942`), MI250X/MI250/MI210 (`gfx90a`), MI100
  (`gfx908`); Radeon RX 9070/9060 (`gfx1201`/`gfx1200`), RX 7900/7800/7700
  (`gfx1100`/`gfx1101`/`gfx1102`), Radeon PRO W7900/W7800/W7700/W6800 y
  Radeon AI PRO R9700/R9600D. La tabla de requisitos marca explicitamente como
  no soportados MI50/MI25 y Radeon VII (`gfx906`/`gfx900`); GPU no listadas no
  tienen soporte oficial (posible comunidad TheRock, no cubierto).
- ROCm matriz de frameworks validados: PyTorch 2.15.0 con Python 3.14/3.13/3.12/3.11;
  JAX 0.11.2/0.10.2; TensorFlow 2.21/2.20 con Python 3.12 (limitado); ONNX
  Runtime 1.29.0 con Python 3.12. No confundir matriz AMD con paquetes Arch.
- El driver `amdgpu` es del kernel Linux y el firmware (`linux-firmware-amdgpu`,
  licencias vendor/WHENCE/MIT) es prerrequisito de hardware; el perfil no
  instala firmware ni drivers automaticamente. `amdgpu-dkms` no existe en repos
  oficiales Arch del snapshot.
- `rocm-opencl-runtime` y utilidades de imagen pueden resolver `mesa`/OpenGL;
  no requieren paquetes NVIDIA.

### Intel (`intel-gpu-compute`)

- Runtime FOSS oficial: `intel-compute-runtime 26.44.40734.8-1` (MIT),
  `intel-graphics-compiler 1:2.43.9-1` (MIT/LLVM), `intel-gmmlib 22.10.2-1`
  (MIT), `level-zero-loader 1.34.0-1` y `level-zero-headers 1.34.0-1` (MIT),
  `igsc 1.3.3-1` (Apache-2.0), `vulkan-intel 1:26.3.2-1` (MIT/BSD/SGI),
  `intel-gpu-tools 2.6-1`, `intel-media-driver 26.3.5-1` (BSD/MIT),
  `vpl-gpu-rt 26.3.5-1` (MIT).
- README upstream de compute-runtime: calidad produccion en discretas DG1,
  Alchemist (Arc A) y Battlemage (Arc B); integradas Tiger/Rocket/Alder/Raptor
  Lake, Meteor/Arrow/Lunar Lake y Panther/Wildcat Lake; plataformas legacy
  Gen8/Gen9/Gen11 via paquetes con sufijo `legacy1` (no verificados en Arch;
  no asumir que `intel-compute-runtime` cubra Gen8/9/11).
- PyTorch XPU oficial Arch: `python-pytorch-xpu 2.15.0-5` y `-opt-xpu`
  (Mixed: empaqueta/arrastra `intel-oneapi-dpcpp-cpp`, `intel-oneapi-mkl`,
  `intel-oneapi-openmp`, runtimes con `LicenseRef-Intel-EULA-Developer-Tools` /
  `LicenseRef-Intel-Simplified`, ~8.3 GiB con dependencias base). Requiere
  consentimiento explicito; no se instala por defecto.
- No se observo paquete oficial Arch de JAX ni TensorFlow para GPU Intel
  (JAX upstream menciona instalacion Intel oneAPI, no verificada aqui).
- Driver de kernel `i915`/`xe` y firmware (`linux-firmware-intel`, licencias
  vendor/WHENCE/Apache/GPL) son prerrequisitos manuales; no se instalan
  automaticamente. `intel-oneapi-toolkit` (propietario, 2.06 GiB descarga /
  9.05 GiB instalado) no se incluye en subperfiles activos.

## Matriz de hardware y limitaciones

- No se ejecutaron frameworks (`import torch`, CUDA, ROCm PyTorch, TensorFlow,
  CuPy) en GPU ni se midio rendimiento; solo hubo sonda read-only de ROCm en el
  host (gfx1201) y revision de disponibilidad, licencias y documentacion.
- La presencia de un paquete no garantiza compatibilidad con una GPU concreta:
  verificar generacion/arquitectura (`gfx` AMD, compute capability NVIDIA,
  plataforma Intel) y version de driver antes de activar un add-on.
- Los add-ons GPU son `kind` hardware/gpu-compute segun contrato y no se
  acoplan automaticamente a `ai-ml`; su activacion es explicita.
- Entornos multi-GPU AMD pueden requerir `iommu=pt` segun nota de ROCm; no se
  configura automaticamente.

## Cobertura del catalogo verificado central (ampliado 2026-12-30)

El catalogo verificado central (`profiles/catalog/verified-packages.yaml`,
261 paquetes: 260 tras M-11 + `firefox`, `checked_at: 2026-12-30`) contiene los 42 paquetes activos de
`profiles/ai-ml/profile.yaml` con la misma fuente y clase de licencia
(40 `FOSS`, 2 `Mixed`: `python-pytorch` y `python-tensorflow`).

Existen en los repos oficiales Arch del snapshot, pero **no estaban en el
catalogo verificado** al 2026-12-17 y por ello no se activan en el perfil. El
detalle de versiones/licencias/estado (incluidos AUR no admisibles y metapaquetes
LicenseRef-None) esta en `profiles/ai-ml/PENDING_CATALOG.md`, con propuesta de
incorporacion en seguimiento:

- Cientifico/entornos: `python-joblib`, `python-threadpoolctl`, `python-onnx`,
  `python-datasets`, `python-xarray`, `python-scikit-image`, `python-plotly`,
  `python-numexpr`, `python-pipx`, `python-scikit-build`,
  `python-scikit-build-core`, `python-installer`, `pixi`, `python-poetry`,
  `blas-openblas`, `lapack`, `blas`.
- Frameworks/vision oficiales: `python-torchvision`, `python-keras`.
- Herramientas: `python-psutil`, `python-tqdm`, `python-ipywidgets`,
  `python-papermill`, `python-pytest-benchmark`, `python-pytest-xdist`,
  `python-pyelftools`, `perf`, `python-black`, `gcc-fortran`, `cython`,
  `pybind11`, `ocl-icd`, `opencl-headers`, `pocl`, `python-pyopencl`.
- GPU (add-ons de Agente 1): `python-pytorch-cuda`, `python-pytorch-rocm`,
  `python-pytorch-xpu`, `python-torchvision-cuda`, `python-tensorflow-cuda`,
  `python-onnxruntime-cuda`, `python-onnxruntime-rocm`, `python-cupy`,
  `python-cupy-rocm-gfx9/10/11/12`, `python-pycuda`, `python-numba-cuda`,
  `python-aotriton`, `cccl`, `rocm-hip-sdk`, `rocm-ml-sdk`, `miopen-hip`,
  `nsight-compute`, `nsight-systems`, `python-nvtx`, `intel-graphics-compiler`,
  `intel-gmmlib`, `igsc`, `intel-media-driver`, `vpl-gpu-rt`,
  `linux-firmware-amdgpu`, `linux-firmware-nvidia`, `linux-firmware-intel`.
