# Perfil `local-llm`: inferencia LLM local en Zankouria Linux

Perfil opcional y **desactivado por defecto** (`default_enabled: false`). Su
instalacion solo declara metadatos y recetas de paquetes oficiales de Arch
Linux para `x86_64`; no instala nada por si sola, no habilita servicios, no
descarga modelos, no incluye pesos y no instala drivers GPU.

## Alcance y fecha de inventario

Inventario verificado el **2026-12-17 (UTC)** contra la API de paquetes
oficiales de Arch Linux (`https://archlinux.org/packages/search/json/`), la
API de archivos de paquetes y AUR RPC v5. Arch es *rolling release*: versiones
y disponibilidad pueden cambiar. Las fuentes y evidencias se listan en
[`../sources.yaml`](../sources.yaml).

- Paquetes activos del perfil: solo repositorios oficiales `core`/`extra`
  (`x86_64`). No hay paquetes `multilib` ni AUR en el catalogo activo.
- AUR se evalua por separado en [`aur-evaluated.md`](aur-evaluated.md) y **no**
  forma parte de ningun subgrupo activo.
- No se incluyen pesos de modelos, binarios propietarios ni drivers GPU.
- No se asume compatibilidad universal con todas las GPU, CPU, arquitecturas o
  versiones de modelo; ver [`compatibility.md`](compatibility.md).

## Subgrupos

Los identificadores exactos y el contrato de manifiesto viven en
[`../profile.yaml`](../profile.yaml), [`../subgroups.yaml`](../subgroups.yaml)
y [`../catalog.yaml`](../catalog.yaml).

| Capacidad | Subgrupo | Paquetes oficiales | Notas |
|---|---|---|---|
| Inferencia CPU con llama.cpp | `cpu-llama-cpp` | `llama-cpp` | Servidor HTTP, CLI, cuantizacion, benchmark y evaluacion incluidos en el paquete. |
| Inferencia CPU con Ollama | `cpu-ollama` | `ollama` | Gestion de modelos y API local integradas. |
| GPU NVIDIA (CUDA) | `gpu-nvidia-cuda` | `ggml-cuda`, `ollama-cuda` | Requiere `cuda` (licencia NVIDIA) y driver NVIDIA instalado aparte; tamano alto. |
| GPU AMD (ROCm/HIP) | `gpu-amd-rocm` | `ggml-hip`, `ollama-rocm` | Requiere stack ROCm y GPU AMD soportada por la version empaquetada; no cubre todas las AMD. |
| GPU Vulkan (generico) | `gpu-vulkan` | `ggml-vulkan`, `ollama-vulkan` | Requiere un ICD Vulkan instalado aparte; sirve como alternativa a CUDA/ROCm con rendimiento variable. |
| GPU Intel (SYCL) | `gpu-intel-sycl` | `ggml-sycl` | Opcional y muy pesado: depende de `intel-oneapi-toolkit` (EULA Intel, ~9,7 GB instalado). |
| Cuantizacion y evaluacion | `quantization-eval-tools` | herramientas de `llama-cpp` | No hay paquete separado: `llama-quantize`, `llama-imatrix`, `llama-gguf*`, `llama-bench`, `llama-perplexity` vienen en `llama-cpp`. |
| Gestion de modelos | `model-management` | `ollama`, `llama-gguf*` | Capacidades integradas en los runtimes; sin descarga automatica. |
| API local | `local-api` | `llama-server` (en `llama-cpp`) y `ollama serve` | Escuchar solo en `127.0.0.1`; ver [`security.md`](security.md). |
| Web UI | `web-ui` | ninguno oficial | Open WebUI solo existe en AUR (licencia mixta/custom); evaluado y no incluido. |

Los paquetes de backend (`ggml-cuda`, `ggml-vulkan`, `ggml-hip`, `ggml-sycl`)
complementan a `llama-cpp`/`ggml`; los paquetes `ollama-*` dependen de
`ollama`. Para no arrastrar pilas GPU completas, cada complemento GPU es un
subgrupo independiente y nunca se instala automaticamente al elegir un runtime
CPU. En el contrato comun v1.0, `profile.yaml` solo declara los paquetes CPU
activos (`llama-cpp`, `ollama`): los complementos GPU se especifican en
[`../subgroups.yaml`](../subgroups.yaml), no estan todavia en el catalogo
verificado central al 2026-12-17 y requieren seleccion explicita junto con el
add-on `gpu-compute` correspondiente y drivers manuales.

## Flujo de instalacion y ejecucion

1. El usuario revisa [`compatibility.md`](compatibility.md), licencias en
   [`licenses.md`](licenses.md) y seguridad en [`security.md`](security.md).
2. Instala manualmente solo el subgrupo deseado con `pacman` (por ejemplo,
   `llama-cpp` para CPU). El perfil no ejecuta `pacman`, no habilita unidades
   systemd y no instala drivers.
3. Si usa GPU, instala por separado el driver/ICD y el complemento de backend
   compatible; no se asume que el driver este presente.
4. Arranca el runtime manualmente en primer plano y con bind loopback
   (`--host 127.0.0.1` o `OLLAMA_HOST=127.0.0.1:11434`). Ver
   [`execution.md`](execution.md).
5. Antes de descargar un modelo, revisa los metadatos con
   [`../tools/model-manager.py`](../tools/model-manager.py) (`list`/`show` no
   usan red) segun [`models.md`](models.md) y
   [`../models/model-metadata.schema.json`](../models/model-metadata.schema.json).
   Un modelo sin fuente oficial verificada se muestra como **NO DISPONIBLE** y
   no se puede descargar; la descarga de un modelo disponible exige
   confirmacion explicita (`download`), valida licencia/URL/hash SHA-256 y no
   se ejecuta al instalar el perfil. Guia en
   [`model-manager.md`](model-manager.md).
6. Las plantillas de entorno loopback estan en [`../config/`](../config/README.md);
   comprobar el endpoint manualmente con
   [`../tools/local-api-check.py`](../tools/local-api-check.py). No se habilitan
   servicios systemd ni se abren puertos de firewall.

## Documentos

- [`compatibility.md`](compatibility.md): hardware, backends, espacio y casos no
  soportados.
- [`licenses.md`](licenses.md): licencias directas y transitivas, redistribucion.
- [`security.md`](security.md): loopback, puertos, autenticacion, servicios y
  modelos.
- [`execution.md`](execution.md): ejecucion manual, cuantizacion y evaluacion.
- [`models.md`](models.md): metadatos previos de modelos, sin pesos ni descargas
  silenciosas.
- [`model-manager.md`](model-manager.md): gestor verificable de metadatos,
  disponibilidad, confirmacion explicita y SHA-256.
- [`../config/README.md`](../config/README.md): plantillas loopback manuales.
- [`../PENDING_CATALOG.md`](../PENDING_CATALOG.md): propuesta de backends GPU
  ausentes del catalogo central (no activos en `profile.yaml`).
- [`aur-evaluated.md`](aur-evaluated.md): AUR evaluado y excluido.

## Pruebas y limitaciones de este ciclo

- Pruebas del contrato, del gestor de modelos (metadatos incompletos, licencia
  `Unknown`, hash/URL invalidos, no disponibilidad, confirmacion y rechazo) y de
  integracion con backend simulado en `127.0.0.1` (fixture de texto).
- **Inferencia real en CPU pendiente**: no se incluyen pesos ni se descargo un
  modelo fixture redistribuible (no hay fuente oficial verificada en el
  perfil); no se afirman resultados de inferencia real.
- **GPU real pendiente**: no se probo hardware GPU; la compatibilidad CUDA,
  ROCm, Vulkan y SYCL es documental segun paquetes oficiales de Arch.
