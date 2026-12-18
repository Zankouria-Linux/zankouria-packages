# Propuestas pendientes de catálogo — Gaming

Fecha de consulta: **2026-12-17 (UTC)**. Fuente de true para el perfil activo:
`profiles/catalog/verified-packages.yaml` (catálogo central verificado). Este
archivo recoge propuestas para seguimiento; **ningún paquete de aquí está
declarado en `profiles/gaming/profile.yaml`** hasta que Agent 1/3 lo incorpore
al catálogo central con su licencia y procedencia verificadas.

## 1. Paquetes oficiales verificados localmente, ausentes del catálogo central

Verificados contra la API de Arch Linux (`core`/`extra`/`multilib`) el
2026-12-17. Son candidatos oficiales (no AUR), pero no se usan en el perfil
activo porque no tienen entrada en el catálogo central.

| Paquete | Repo / versión | Licencia raw → clase | Dependencias relevantes | Rol propuesto (gaming) | Notas / razón |
|---|---|---|---|---|---|
| `steam-devices` | `multilib` 1.0.0.87-3 | MIT → FOSS | arrastrado por `steam`; reglas udev | Dependencia de Steam (mandos) | Steam ya lo arrastra como dependencia; hoy no se declara como entrada separada. Requiere `[multilib]`. |
| `vulkan-mesa-layers` | `extra` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → FOSS | requiere cargador/stack Vulkan Mesa | optional (tools/compat 64-bit) | Capas Vulkan Mesa explícitas; no imprescindible. |
| `lib32-vulkan-mesa-layers` | `multilib` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → FOSS | `lib32-vulkan-icd-loader`/Mesa 32 | optional (compat-32) | Requiere `[multilib]`; no bloquea base/tools. |
| `umu-launcher` | `multilib` 1.4.4-1 | GPL-3.0-only → FOSS | proveedores Vulkan 32/64; opcional Lutris | optional (compat-32/steam) | Alternativa Lutris+Proton; requiere `[multilib]`. |
| `antimicrox` | `extra` 3.6.2-1 | GPL-3.0-only → FOSS | entorno gráfico/Qt; sin multilib | optional (tools, entrada) | Mapper de mandos; 64-bit. |
| `sc-controller` | `extra` 1.1.0-1 | GPL-2.0-only → FOSS | GUI GTK; `python`; sin multilib | optional (tools, entrada) | Mapper de mandos en espacio de usuario; 64-bit. |
| `intel-media-driver` | `extra` 26.3.5-1 | BSD-3-Clause, MIT → FOSS | stack VA-API/libva; GPU Intel Broadwell+ | optional (gpu-intel) | VA-API Intel; no es driver Vulkan. |
| `libva-intel-driver` | `extra` 2.4.5-1 | MIT → FOSS | stack VA-API/libva; GPU Intel G45–Haswell | optional (gpu-intel legado) | VA-API Intel legado. |
| `lib32-vulkan-nouveau` | `multilib` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → FOSS | `lib32-vulkan-icd-loader`, stack Nouveau 64 | optional (gpu-nvidia/compat-32) | NVK/Nouveau 32-bit; sin él Steam+NVIDIA no tiene proveedor `lib32-vulkan-driver` FOSS en catálogo. |
| `ntsync-autoload` | `extra` 1-1 | 0BSD → FOSS | módulo NTSync del kernel | dependencia transitiva de wine/wine-staging | Oficial; hoy declarado solo como dependencia informativa de Wine. |
| `libva-nvidia-driver` | `extra` 0.0.19-1 | MIT → FOSS | stack propietario `nvidia-utils` | solo con stack NVIDIA explícito | Decodificación VA-API/NVDEC; depende del stack propietario fuera de este perfil. |
| `nvidia-prime` | `extra` 1.0-6 | 0BSD → FOSS propia | `nvidia-utils` propietario | solo con stack NVIDIA explícito | No apto para perfil FOSS base. |
| `egl-wayland` | `extra` 4:1.1.24-1 | MIT → FOSS | `nvidia-utils` propietario | dependencia de `nvidia-utils` | No seleccionable por separado. |
| `xf86-video-amdgpu`, `xf86-video-intel`, `xf86-video-nouveau` | `extra` | MIT → FOSS | Xorg DDX legado | no incluidos | Con Wayland/modesetting no son necesarios. |

Las dependencias listadas son las documentadas en `CATALOG.md`/revisión local;
antes de incorporar cualquiera al catálogo central debe verificarse su cierre
completo y licencias transitivas contra la API oficial/upstream.

Propuestas que requieren consentimiento/decisión explícita (no FOSS puro o
fuera de la política de drivers automáticos):

- `nvidia-utils` (`extra`, `LicenseRef-NVIDIA-Driver-License-Agreement` →
  Proprietary), `nvidia-open*` (`extra`, Mixed por dependencia obligatoria de
  `nvidia-utils`) y `nvidia-settings` (Mixed por `nvidia-utils`) ya están en el
  catálogo central, pero el contrato los rechaza fuera de perfiles
  `kind: gpu-compute` (`GPU_PACKAGE_OUTSIDE_ADDON`). No se declaran en gaming;
  ruta documentada en `GPU.md` mediante add-on GPU o decisión manual con
  consentimiento.
- `lib32-nvidia-utils` (`multilib`, `custom` → Proprietary) no está en el
  catálogo central; propuesta futura solo con consentimiento propietario y
  `[multilib]` explícito, fuera del perfil activo.

## 2. AUR revisado — propuestas NO admitidas

El contrato v1.0 rechaza `source: AUR revisado` en perfiles activos
(`SOURCE_NOT_ADMISSIBLE`). Se documentan para evaluación manual; no se
instalan automáticamente ni se añaden a `subprofiles.yaml`.

| Paquete AUR | Licencia → clase | Propuesta | Motivo de exclusión |
|---|---|---|---|
| `heroic-games-launcher-bin` | GPL-3.0-only → FOSS | lanzador opt-in | Solo AUR; conecta tiendas/servicios de terceros propietarios. |
| `proton-ge-custom-bin` | BSD/LGPL/zlib/MIT/MPL/custom → Mixed | opt-in con consentimiento | Solo AUR; reempaqueta Proton GE; requiere aviso Mixed. |
| `protonup-qt` | GPL-3.0-or-later → FOSS | gestor opt-in | Solo AUR + dependencias AUR (`python-inputs`, `python-steam`); descarga componentes externos. |
| `dxvk-bin` | zlib/libpng → FOSS | opt-in Wine | Solo AUR; Proton ya incluye DXVK; versión AUR desactualizada. |
| `vkbasalt` | zlib → FOSS | opt-in overlay | Solo AUR; shaders de terceros fuera del perfil. |
| `input-remapper` | GPL-3.0-or-later → FOSS | opt-in mandos | Solo AUR. |
| `xpadneo-dkms` | GPL-2.0-only AND GPL-3.0-or-later → FOSS | opt-in DKMS | Solo AUR; recompilación por kernel/headers. |
| `xone-dkms` | GPL-2.0-or-later → Mixed | opt-in con consentimiento | Depende de `xone-dongle-firmware` (`LicenseRef-Microsoft`, propietario). |
| `dualsensectl` | GPL-2.0-only → FOSS | opt-in mandos | Solo AUR. |
| `game-devices-udev` | MIT → FOSS | opt-in udev | Solo AUR. |
| `jstest-gtk-git` | GPL-3.0-or-later → FOSS | diagnóstico mandos | Solo AUR; `sha256sums=SKIP`. |
| `python-inputs`, `python-steam` | BSD-3-Clause / MIT → FOSS | solo dependencias AUR | Solo AUR. |
| `xone-dongle-firmware` | `LicenseRef-Microsoft` → Proprietary | no incluido | Firmware propietario de Microsoft; bloquea uso automático de `xone-dkms`. |

## 3. Sin paquete oficial disponible (2026-12-17)

- `proton` / GE-Proton: Proton de Valve llega con Steam (no es paquete Arch
  independiente); GE-Proton solo AUR.
- `steam-native-runtime`: sin resultados en la API oficial.
- `nvidia` / `nvidia-dkms` (módulos propietarios históricos): sin resultados
  en repos oficiales a la fecha; no se inventa ni se propone AUR para GPUs
  anteriores a Turing (solo Nouveau/NVK FOSS verificado).
- Juegos comerciales, ROMs, shaders y contenido de terceros: fuera de alcance
  del perfil.
