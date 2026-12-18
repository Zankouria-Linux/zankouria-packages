# PENDING_CATALOG — propuesta de paquetes fuera del catalogo central

Fecha: 2026-12-17. Este archivo es una propuesta documental del perfil
`local-llm`; no modifica `profiles/catalog/verified-packages.yaml` ni
`profile.yaml`. Los
paquetes siguientes existen en `extra` segun el inventario local
[`catalog.yaml`](catalog.yaml) (consultado el 2026-12-17) pero **no estan en el
catalogo verificado central**, por lo que no se declaran en el perfil activo ni
se instalan automaticamente.

| Paquete propuesto | Version Arch | Repo | Licencia directa | Clase efectiva | Subgrupo | Observaciones |
|---|---|---|---|---|---|---|
| `ggml-cuda` | 1.2.0-3 | extra | MIT | Mixed (depende de `cuda` propietario) | `gpu-nvidia-cuda` | Backend CUDA para llama.cpp; `cuda` ~6,4 GB + driver NVIDIA manual. |
| `ollama-cuda` | 0.40.23-1 | extra | MIT | Mixed (depende de `cuda` propietario) | `gpu-nvidia-cuda` | Backend CUDA para Ollama; driver NVIDIA manual. |
| `ggml-hip` | 1.2.0-3 | extra | MIT | Mixed (stack ROCm) | `gpu-amd-rocm` | Backend ROCm/HIP; `rocm-hip-runtime` declara `LicenseRef-None`. |
| `ollama-rocm` | 0.40.23-1 | extra | MIT | Mixed (stack ROCm) | `gpu-amd-rocm` | Backend ROCm para Ollama; driver amdgpu/firmware manual. |
| `ggml-vulkan` | 1.2.0-3 | extra | MIT | FOSS | `gpu-vulkan` | Backend Vulkan; requiere ICD Vulkan manual (`vulkan-radeon`/`vulkan-intel`/`vulkan-nouveau` o `nvidia-utils`). |
| `ollama-vulkan` | 0.40.23-1 | extra | MIT | FOSS | `gpu-vulkan` | Backend Vulkan para Ollama; mismo requisito de ICD. |
| `ggml-sycl` | 1.2.0-3 | extra | MIT | Mixed (depende de `intel-oneapi-toolkit` propietario) | `gpu-intel-sycl` | Muy pesado (~9,7 GB con oneAPI); requiere Level Zero y GPU Intel compatible. |

Prerequisitos manuales propuestos (tampoco activos en `profile.yaml`):
`vulkan-icd-loader`, `vulkan-radeon`, `vulkan-intel`, `vulkan-nouveau`,
`hip-runtime-amd`, `hipblas`, `rocblas`, `rocm-hip-runtime`,
`intel-oneapi-toolkit`, `level-zero-loader`, `cuda`, `nvidia-utils`, `nccl`.
Licencias y tamanos detallados en [`catalog.yaml`](catalog.yaml) y
[`docs/licenses.md`](docs/licenses.md).

## Requisitos antes de incorporarlos al catalogo central

1. Revision del contrato central de perfiles y auditoria de licencias,
   especialmente `cuda`, `nvidia-utils`, `intel-oneapi-toolkit` y
   `rocm-hip-runtime` (`LicenseRef-None`).
2. Consentimiento explicito de licencias Mixed/Proprietary y add-on GPU del
   vendor correspondiente; nunca instalacion automatica de drivers.
3. Verificacion en hardware real de cada vendor; actualmente no validado.
4. Si se incorporan, mantener subgrupos separados y nunca incluirlos en el
   perfil CPU base.
