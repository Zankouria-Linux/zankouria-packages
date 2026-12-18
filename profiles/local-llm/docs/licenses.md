# Licencias, procedencia y redistribucion

Consultado el **2026-12-17 (UTC)**. Las licencias de las herramientas y las
licencias de los pesos de los modelos son **independientes**: una herramienta
MIT puede ejecutar un modelo con licencia restrictiva y viceversa. El perfil no
incluye ni redistribuye pesos, binarios ni imagenes.

## Paquetes inventariados: runtimes activos y complementos GPU

| Paquete | Version Arch | Fuente | Licencia directa (Arch) | Clase | Redistribucion / observaciones |
|---|---|---|---|---|---|
| `llama-cpp` | 1.1.1-1 | `extra` | MIT | FOSS | Activo en `profile.yaml`. Ver `https://raw.githubusercontent.com/ggml-org/llama.cpp/v1.1.1/LICENSE`. Incluye utilidades de cuantizacion/evaluacion. |
| `ggml` | 1.2.0-3 | `extra` | MIT | FOSS | Biblioteca base CPU; dependencia de `llama-cpp`. |
| `ollama` | 0.40.23-1 | `extra` | MIT | FOSS | Activo en `profile.yaml`. Ver `https://raw.githubusercontent.com/ollama/ollama/v0.40.23/LICENSE`. |
| `ggml-vulkan` | 1.2.0-3 | `extra` | MIT | FOSS | Complemento GPU separado, no activo en `profile.yaml`; depende de `vulkan-icd-loader` (Apache-2.0, FOSS). |
| `ollama-vulkan` | 0.40.23-1 | `extra` | MIT | FOSS | Complemento GPU separado, no activo en `profile.yaml`; depende de `vulkan-icd-loader` (Apache-2.0, FOSS). |
| `ggml-cuda` | 1.2.0-3 | `extra` | MIT propio; dependencia `cuda` con `LicenseRef-NVIDIA-CUDA` | **Mixed** | Complemento GPU separado, no activo en `profile.yaml`; incluye enlace con toolkit CUDA propietario; revisar EULA NVIDIA antes de instalar. |
| `ollama-cuda` | 0.40.23-1 | `extra` | MIT propio; dependencia `cuda` con `LicenseRef-NVIDIA-CUDA` | **Mixed** | Complemento GPU separado, no activo en `profile.yaml`; mismo aviso de EULA NVIDIA. |
| `ggml-hip` | 1.2.0-3 | `extra` | MIT propio; stack ROCm con varias licencias (MIT/NCSA/BSD y `LicenseRef-None` en metapaquete) | **Mixed** | Complemento GPU separado, no activo en `profile.yaml`; revision legal completa pendiente; no tratar como FOSS puro. |
| `ollama-rocm` | 0.40.23-1 | `extra` | MIT propio; stack ROCm mixto | **Mixed** | Complemento GPU separado, no activo en `profile.yaml`; mismo aviso ROCm. |
| `ggml-sycl` | 1.2.0-3 | `extra` | MIT propio; dependencia `intel-oneapi-toolkit` con `LicenseRef-Intel-EULA-Developer-Tools AND LicenseRef-Intel-Simplified` | **Mixed** | Complemento GPU separado, no activo en `profile.yaml`; dependencia oneAPI de ~9,7 GB con EULA de Intel; no instalar por defecto. |
| `cuda` | 13.5.1-1 | `extra` | `LicenseRef-NVIDIA-CUDA` | **Proprietary** | Solo como dependencia de subgrupos CUDA; no se instala automaticamente. |
| `nvidia-utils` | 620.85.02-1 | `extra` | `LicenseRef-NVIDIA-Driver-License-Agreement` | **Proprietary** | Driver/prerrequisito manual, fuera de subgrupos. |
| `intel-oneapi-toolkit` | 2026.0.1.27...-3 | `extra` | `LicenseRef-Intel-EULA-Developer-Tools AND LicenseRef-Intel-Simplified` | **Proprietary/Mixed** | Prerrequisito manual de SYCL; EULA Intel. |
| `rocm-hip-runtime` | 10.2-1 | `extra` | `LicenseRef-None` | **Mixed/Unknown pendiente** | Metapaquete de componentes ROCm; no clasificado FOSS puro. |
| `vulkan-radeon`, `vulkan-intel`, `vulkan-nouveau` | 26.3.2-1 | `extra` | MIT AND BSD-3-Clause AND SGI-B-2.0 | FOSS | Drivers Vulkan Mesa; instalacion manual y separada. |
| `vulkan-icd-loader` | 1.4.370.0-1 | `extra` | Apache-2.0 | FOSS | Dependencia de backends Vulkan. |
| `llm-manager` | 1.2.1-1 | `extra` | BSD-3-Clause | FOSS | Evaluado y excluido del perfil: ultima actualizacion Arch 2024-10-19, depende de `ollama` y `python`; Ollama ya ofrece gestion de modelos. |

## AUR evaluado (no incluido)

Los candidatos AUR se documentan en [`aur-evaluated.md`](aur-evaluated.md).
Resumen de licencias declaradas por AUR RPC v5:

- `open-webui` 0.14.0-1: `BSD-3-Clause`, `custom:Open-WebUI`, `MIT` (mixta; la
  licencia Open WebUI prohibe alterar la marca en despliegues >50 usuarios).
- `python-vllm`, `python-vllm-cuda`, `python-vllm-rocm`: Apache-2.0 (FOSS).
- `koboldcpp` 1.126.2-1 y `sillytavern` 1.19.1-1: AGPL-3.0-only (FOSS).
- `lmstudio-bin` 0.4.31-1: EULA propietaria; `lmstudio-beta` 0.4.14-1:
  `LicenseRef-EULA`. Solo empaquetado AUR no oficial; no incluido.

## Reglas de redistribucion y uso

1. Este repositorio solo versiona metadatos/documentacion del perfil; no
   incluye paquetes binarios ni pesos de modelos.
2. No se incluyen paquetes propietarios en el catalogo activo. Las
   dependencias propietarias (`cuda`, `nvidia-utils`, `intel-oneapi-toolkit`)
   son decisiones explicitas del usuario y quedan sujetas a sus EULAs; el
   perfil no las instala automaticamente.
3. Si en el futuro se distribuyeran imagenes o paquetes, deberan conservar
   avisos de licencia y `NOTICE` de cada componente y no mezclar componentes
   propietarios sin autorizacion.
4. La licencia de cada modelo descargado debe revisarse antes de descargarlo;
   `redistribution_allowed` y `acceptance_required` se registran en
   [`../models/model-metadata.schema.json`](../models/model-metadata.schema.json).
5. No se usan scripts remotos no auditados ni descargas silenciosas.
6. El fixture [`../models/example-metadata.json`](../models/example-metadata.json)
   solo contiene metadatos (`available: false`), no pesos ni licencia de uso de
   un modelo; no se descarga. El gestor [`../tools/model-manager.py`](../tools/model-manager.py)
   rechaza licencias `Unknown`/ausentes y no incluye fuentes ficticias.
