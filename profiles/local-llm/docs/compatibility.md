# Compatibilidad, requisitos y limitaciones

Datos de paquetes consultados el **2026-12-17 (UTC)** en la API oficial de
Arch Linux. Los tamanos son `installed_size` informados por Arch para el
paquete indicado; no incluyen dependencias transitivas, drivers, modelos,
caches ni datos de usuario. Arch es rolling release.

## Matriz de backends y paquetes

| Backend / runtime | Paquetes oficiales (`extra`, `x86_64`) | Dependencias GPU clave | Licencia y clase | Tamano instalado del paquete | Notas |
|---|---|---|---:|---:|---|
| CPU llama.cpp | `llama-cpp` 1.1.1-1, `ggml` 1.2.0-3 | Ninguna GPU; `ggml` provee variantes CPU | MIT / FOSS | 24,2 MB + 19,6 MB (`ggml`) | Incluye `llama-server`, `llama-cli`, `llama-quantize`, `llama-bench`, `llama-perplexity`, `llama-gguf*`. Marcados fuera de fecha en Arch el 2026-12-16. |
| CPU Ollama | `ollama` 0.40.23-1 | Ninguna GPU | MIT / FOSS | 85,4 MB | Incluye `ollama serve`, gestion de modelos y cliente; unidad systemd `ollama.service` incluida pero no habilitada por este perfil. |
| NVIDIA CUDA para llama.cpp | `ggml-cuda` 1.2.0-3 | `cuda` 13.5.1-1, `nccl` 2.32.7-1 | MIT propio + dependencia `cuda` propietaria / **Mixed** | 233,9 MB + `cuda` 6,39 GB + `nccl` 277 MB | El paquete `cuda` declara `LicenseRef-NVIDIA-CUDA`; el driver NVIDIA (`nvidia-utils`) es un optdepend/prerrequisito externo que no se instala. |
| NVIDIA CUDA para Ollama | `ollama-cuda` 0.40.23-1 | `cuda` 13.5.1-1, `ollama` | MIT propio + `cuda` propietaria / **Mixed** | 689,9 MB + `cuda` 6,39 GB | No incluye driver NVIDIA; instalar driver compatible por separado. |
| AMD ROCm/HIP para llama.cpp | `ggml-hip` 1.2.0-3 | `hip-runtime-amd`, `hipblas`, `rocblas`, `rocm-hip-runtime` | MIT propio + componentes ROCm con varias licencias / **Mixed** | 1,68 GB | Requiere GPU AMD soportada por la version empaquetada de ROCm; no cubre todas las GPU AMD. `rocm-hip-runtime` declara `LicenseRef-None` en Arch, pendiente de revision legal. |
| AMD ROCm/HIP para Ollama | `ollama-rocm` 0.40.23-1 | `hipblas`, `ollama` (arrastra stack ROCm) | MIT propio + ROCm / **Mixed** | 1,09 GB | Requiere driver amdgpu/firmware y GPU soportada; verificar con `rocminfo` antes de asumir funcionamiento. |
| Vulkan generico para llama.cpp | `ggml-vulkan` 1.2.0-3 | `vulkan-icd-loader` 1.4.370.0-1 | MIT + Apache-2.0 / FOSS | 44,3 MB | Necesita un ICD Vulkan instalado manualmente (`vulkan-radeon`, `vulkan-intel`, `vulkan-nouveau` o `nvidia-utils`). No instala drivers. |
| Vulkan generico para Ollama | `ollama-vulkan` 0.40.23-1 | `ollama`, `vulkan-icd-loader` | MIT + Apache-2.0 / FOSS | 12,8 MB | Mismas condiciones de ICD Vulkan externo. |
| Intel SYCL para llama.cpp | `ggml-sycl` 1.2.0-3 | `intel-oneapi-toolkit`, `level-zero-loader`, `onetbb` | MIT propio + Intel oneAPI EULA / **Mixed** | 115,8 MB + `intel-oneapi-toolkit` 9,72 GB | Muy pesado; `ggml-sycl` entra en conflicto con `ggml` y lo provee como alternativa. Solo para GPU Intel compatibles con oneAPI/Level Zero; no asumir iGPU o todas las generaciones. |

### Drivers y prerequisitos no instalados por el perfil

El perfil no instala drivers ni componentes del kernel. Consultar siempre la
documentacion oficial de Arch/Zankouria y el hardware concreto antes de
instalar:

| Componente | Paquete oficial Arch | Licencia | Papel |
|---|---|---|---|
| Driver NVIDIA propietario | `nvidia-utils` 620.85.02-1 | `LicenseRef-NVIDIA-Driver-License-Agreement` / **Proprietary** | Prerrequisito de CUDA/Vulkan NVIDIA; marcado fuera de fecha en Arch el 2026-12-05. Instalacion manual. |
| ICD Vulkan AMD (Mesa) | `vulkan-radeon` 26.3.2-1 | MIT/BSD-3-Clause/SGI-B-2.0 / FOSS | Alternativa FOSS para Vulkan en AMD. |
| ICD Vulkan Intel (Mesa) | `vulkan-intel` 26.3.2-1 | MIT/BSD-3-Clause/SGI-B-2.0 / FOSS | Alternativa FOSS para Vulkan en Intel. |
| ICD Vulkan NVIDIA libre (Mesa) | `vulkan-nouveau` 26.3.2-1 | MIT/BSD-3-Clause/SGI-B-2.0 / FOSS | Alternativa FOSS con limitaciones de rendimiento/soporte; no equivale al driver propietario. |
| Loader Vulkan | `vulkan-icd-loader` 1.4.370.0-1 | Apache-2.0 / FOSS | Dependencia de `ggml-vulkan`/`ollama-vulkan`; provee loader, no driver. |

`rocm-hip-runtime` 10.2-1 es un metapaquete con licencia declarada
`LicenseRef-None`; sus componentes ROCm tienen licencias MIT/NCSA/BSD
mayoritarias, pero la revision legal completa queda pendiente. No se presenta
como FOSS puro.

## Requisitos de memoria, VRAM y espacio

No existe un minimo universal de VRAM o RAM: depende del modelo, cuantizacion,
longitud de contexto, lote, cache KV, backend y margen del driver. Reglas
practicas de planificacion (no son garantias de rendimiento):

- **Espacio en disco**: suma el tamano de los paquetes de la tabla (por ejemplo
  ~0,1 GB para CPU llama.cpp/Ollama, ~6,9 GB para CUDA con `cuda`, ~1,7 GB para
  ROCm, ~9,9 GB para SYCL con oneAPI) mas el tamano del archivo del modelo y
  caches. Verificar espacio libre con `df -h` antes de instalar o descargar.
- **CPU**: el archivo del modelo debe caber en RAM junto con el contexto/KV y
  el sistema operativo. Evitar swap para inferencia interactiva; medir con
  `llama-bench` y `llama-perplexity`. `ggml` incluye variantes CPU para
  distintas microarquitecturas x86_64, pero no se garantiza rendimiento en
  CPUs muy antiguas.
- **GPU**: para descarga completa de capas en GPU, la VRAM debe superar el
  tamano de los pesos descargados mas cache KV, buffers de computo y overhead
  del driver; reservar margen adicional (orientativamente >=20-30 %) y medir
  con el modelo real. La descarga parcial de capas (`-ngl`) reduce VRAM a costa
  de rendimiento.
- **Aumentos**: contexto mayor, lotes/paralelismo y modelos multimodales
  incrementan RAM/VRAM. Un modelo que funciona con contexto corto puede fallar
  con contexto largo.
- **APUs/iGPU**: comparten memoria del sistema; no hay VRAM dedicada garantizada
  ni soporte asumido por Vulkan/ROCm/SYCL.
- **Multi-GPU**: no se valida ni garantiza reparto entre varias GPU.

## Formatos y casos no soportados o no garantizados

- `llama.cpp` y Ollama estan orientados a **GGUF**. No todos los modelos o
  cuantizaciones son compatibles con una version concreta del runtime;
  comprobar la version y el formato antes de descargar.
- **vLLM** no tiene paquete oficial en `core`/`extra` y no se incluye; sus
  candidatos AUR son Apache-2.0 pero requieren pilas Python/GPU muy grandes.
  No asumir soporte GGUF ni compatibilidad con todas las GPU en vLLM.
- **Open WebUI** no tiene paquete oficial; la AUR usa una licencia custom con
  restricciones de marca para despliegues de mas de 50 usuarios. No se incluye.
- GPUs sin driver/ICD Vulkan funcional, GPUs AMD fuera de la matriz ROCm,
  NVIDIA sin driver/CUDA compatible, Intel sin oneAPI/Level Zero compatible, o
  hardware ARM/otras arquitecturas: **no garantizados**; los repositorios
  oficiales consultados son `x86_64`.
- Por generacion/vendor: el add-on `nvidia-gpu-compute` 0.1 usa
  `nvidia-open-dkms` (GPU NVIDIA Turing o posterior con GSP); Maxwell, Pascal
  y Volta no quedan cubiertos por el modulo abierto 0.1 (no se incluye la rama
  propietaria 580 de AUR). En AMD, ROCm solo soporta un subconjunto de GPU y
  targets `gfx` empaquetados; verificar con `rocminfo`. En Intel, SYCL/oneAPI
  no debe asumirse para iGPU o generaciones no compatibles con Level Zero.
- Virtualizacion/GPU passthrough, contenedores, WSL y sistemas no Arch no se
  validan en este perfil. En contenedores, la visibilidad de GPU y drivers es
  responsabilidad del usuario.
- `llama-cpp` 1.1.1-1 y los paquetes `ggml*` 1.2.0-3 figuraban marcados como
  fuera de fecha (*flagged out-of-date*) en la API de Arch el 2026-12-16;
  revisar actualizaciones antes de fijar una version en un despliegue.
- **No se probo en GPU real ni con modelos reales** en este ciclo: la
  verificacion fue de metadatos de paquetes y documentacion oficial. La prueba
  de integracion disponible usa un backend simulado en `127.0.0.1` que devuelve
  texto fixture; la inferencia real en CPU con un modelo redistribuible queda
  pendiente porque no hay pesos incluidos ni fuente oficial verificada en el
  perfil.
- Los paquetes de backend GPU (`ggml-cuda`, `ollama-cuda`, `ggml-hip`,
  `ollama-rocm`, `ggml-vulkan`, `ollama-vulkan`, `ggml-sycl`) existen en
  `extra` pero no estan en el catalogo verificado central al 2026-12-17; se
  proponen en [`../PENDING_CATALOG.md`](../PENDING_CATALOG.md) y no se activan
  en `profile.yaml`.
