# GPU-specific gaming

Consulta de disponibilidad: **2026-12-17 (UTC)**, API Arch (`core`/`extra`/
`multilib`) y catálogo central de Agent 1 (`verified-packages.yaml`).
Ningún driver se instala automáticamente: todos los paquetes GPU del perfil
son `optional` y el contrato reserva los nombres `nvidia*`/`lib32-nvidia*`
(y stacks de cómputo) a perfiles `kind: gpu-compute`.

En `subprofiles.yaml` los add-ons GPU son `gpu-amd`, `gpu-intel` y
`gpu-nvidia`: alternativas mutuamente excluyentes (`conflicts_with`), sin
detección automática de hardware ni selección por defecto. Cada uno incluye
`mesa` (y `lib32-mesa` para 32 bits, que requiere `[multilib]`); elegir solo la
parte 64-bit no requiere multilib.

## Matriz por vendor

| Vendor / stack | Subperfil / paquetes del perfil (`optional`) y fuente (versión 2026-12-17) | Licencia → clase | Cuándo aplica |
|---|---|---|---|
| AMD FOSS | `gpu-amd`: `mesa` (extra 1:26.3.2-1), `vulkan-radeon` (extra 1:26.3.2-1); 32 bits con multilib: `lib32-mesa`, `lib32-vulkan-radeon` | MIT AND BSD-3-Clause AND SGI-B-2.0 → FOSS | GPU AMD con RADV/Mesa; provee `vulkan-driver`/`lib32-vulkan-driver` |
| Intel FOSS | `gpu-intel`: `mesa`, `vulkan-intel` (extra 1:26.3.2-1); 32 bits con multilib: `lib32-mesa`, `lib32-vulkan-intel` | MIT AND BSD-3-Clause AND SGI-B-2.0 → FOSS | GPU Intel con ANV/Mesa; provee `vulkan-driver`/`lib32-vulkan-driver` |
| NVIDIA Nouveau FOSS | `gpu-nvidia`: `mesa`, `vulkan-nouveau` (extra 26.3.2-1), `lib32-mesa` (32 bits, requiere multilib) | MIT AND BSD-3-Clause AND SGI-B-2.0 → FOSS | GPU NVIDIA con NVK/Nouveau; FOSS puro; rendimiento inferior al propietario y no probado aquí; `lib32-vulkan-nouveau` pendiente de catálogo central |
| NVIDIA abierto + usuarios propietarios | `nvidia-utils` (extra 620.85.02-1) + módulo `nvidia-open` (extra 620.85.02-4, `linux`), `nvidia-open-lts` (620.85.02-4, `linux-lts`) o `nvidia-open-dkms` (620.85.02-1, kernel propio); 32 bits `lib32-nvidia-utils` (multilib 620.85.02-1) | `nvidia-utils` = `LicenseRef-NVIDIA-Driver-License-Agreement` → **Proprietary**; `lib32-nvidia-utils` = `custom` → **Proprietary**; `nvidia-open*` propia MIT AND GPL-2.0-only pero **Mixed** en el catálogo central por dependencia obligatoria de `nvidia-utils` propietario | GPU Turing o posterior; stack mixto con usuarios propietarios; requiere consentimiento explícito; **fuera de `profile.yaml`** por la regla 8 del contrato |
| NVIDIA extras | `nvidia-settings` (extra 620.85.02-1, GPL-2.0-only → **Mixed** en catálogo central por depender de `nvidia-utils`); `nvidia-prime` (extra 1.0-6, 0BSD, depende de `nvidia-utils`; verificado local, pendiente de catálogo); `libva-nvidia-driver` (extra 0.0.19-1, MIT, decodificación VA-API/NVDEC; verificado local, pendiente); `egl-wayland` (extra 4:1.1.24-1, MIT, dependencia de `nvidia-utils`) | Mezcla/cierre según dependencia del stack propietario | Solo con el stack NVIDIA elegido explícitamente; no incluidos en `profile.yaml` |

Verificados localmente pero aún **no** en el catálogo central (no declarados
en `profile.yaml`, seguimiento pendiente en `PENDING_CATALOG.md`):
`intel-media-driver` (extra 26.3.5-1, BSD-3-Clause/MIT, VA-API Intel
Broadwell+), `libva-intel-driver` (extra 2.4.5-1, MIT, VA-API Intel legado
G45–Haswell) y `lib32-vulkan-nouveau` (multilib 26.3.2-1, FOSS, 32 bits
Nouveau).

## Hechos verificados sobre NVIDIA (2026-12-17)

- `nvidia-open*` README upstream 620.85.02: módulos de kernel abiertos
  (licencia dual MIT/GPLv2) para **Turing o posterior**. El módulo abierto
  requiere firmware GSP y los componentes de usuario `nvidia-utils` de la
  misma versión (`620.85.02`); `nvidia-open`, `nvidia-open-lts` y
  `nvidia-open-dkms` compiten por `NVIDIA-MODULE`/`nvidia-open` y no deben
  instalarse a la vez.
- En los repositorios oficiales consultados **no constan** `nvidia` ni
  `nvidia-dkms` (módulos de kernel propietarios históricos); solo
  `nvidia-open*` y el stack FOSS Nouveau (`vulkan-nouveau`,
  `lib32-vulkan-nouveau`, `xf86-video-nouveau`). No se inventa ni recomienda
  un paquete AUR de drivers para GPUs antiguas.
- Las GPU anteriores a Turing quedan, en lo verificado oficial, solo con la
  alternativa FOSS Nouveau/NVK; no se promete rendimiento ni compatibilidad
  de juegos.
- `nvidia-utils` provee `vulkan-driver` y `lib32-nvidia-utils` provee
  `lib32-vulkan-driver`; son necesarios junto a Steam si se usa esa ruta.
- `lib32-nvidia-utils` no está en el catálogo central actual; aunque el
  paquete oficial existe, no se declara en ningún perfil activo.

## Por qué `profile.yaml` no lleva paquetes NVIDIA

El contrato v1.0 (`profile-contract-handoff.md`, regla 8) rechaza nombres
`nvidia*`/`lib32-nvidia*` fuera de perfiles `kind: gpu-compute`
(`GPU_PACKAGE_OUTSIDE_ADDON`). Para NVIDIA la ruta prevista es un add-on
`gpu-compute` explícito (`profiles/addons/{amd,intel,nvidia}-gpu-compute`,
con `driver_auto_install: false` y `requires_explicit_consent` según
licencias) o una decisión manual del usuario con consentimiento; nunca forma
parte de la instalación base del perfil gaming. AMD/Intel/Nouveau usan Mesa
FOSS y sí están declarados como `optional`.

## Condiciones y límites

- El perfil no hace detección automática de GPU ni selecciona proveedor
  Vulkan; el usuario elige explícitamente el grupo correspondiente.
- No se mezclan drivers de distintos vendors por accidente; en portátiles
  híbridos (iGPU + dGPU NVIDIA) el usuario decide la combinación con
  conocimiento del stack propietario.
- Los DDX Xorg legados (`xf86-video-amdgpu`, `xf86-video-intel`,
  `xf86-video-nouveau`) existen en `extra` con licencia MIT/FOSS, pero no se
  incluyen: con Xorg modesetting o Wayland no son necesarios.
- Sonda real de solo lectura en host físico con AMD Radeon RX 9070 XT
  (driver `amdgpu`, RADV/Mesa 26.3.2): `vulkaninfo --summary` rc=0 lista
  `PHYSICAL_DEVICE_TYPE_DISCRETE_GPU`; evidencia en
  `agent-08-evidence/hardware/vulkaninfo-summary.txt`. No se probaron juegos,
  Steam/Proton, rendimiento ni GPUs NVIDIA/Intel físicas; no se instalaron
  paquetes ni se cambió configuración durante la prueba.
