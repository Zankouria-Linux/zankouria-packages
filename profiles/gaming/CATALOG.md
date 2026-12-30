# Catálogo Gaming — inventario real verificado

Fecha de consulta: **2026-12-17 (UTC)**. Fuentes: API de paquetes oficiales de Arch Linux (`https://archlinux.org/packages/search/json/`, repos `core`/`extra`/`multilib`), RPC v5 de AUR (`https://aur.archlinux.org/rpc/`), PKGBUILDs oficiales/AUR y fuentes upstream. Evidencia de inventario/resolvedor del ciclo de madurez en `product-maturity-2026-12-17/agent-08-evidence/`; la evidencia funcional acotada de host más reciente (2026-12-29, host CachyOS, no ISO Zankouria) está en `14-hardware-functional-validation.md` y `agent-14-evidence/` del ciclo `post-merge-validation-2026-12-18`. El catálogo central verificado (`profiles/catalog/verified-packages.yaml`) es la fuente de verdad para `profile.yaml`; los paquetes oficiales verificados localmente que aún no están en ese catálogo se listan abajo y en `PENDING_CATALOG.md` como pendientes y **no** se declaran.

Clasificación: **FOSS** (licencia libre), **Mixed** (componentes o dependencia obligatoria no libre, o licencia custom), **Proprietary** (términos privativos), **Unknown** (no admitida; ausente del perfil). El cierre Mixed/Proprietary sigue la política de FOSS_POLICY/PLATFORM_MATRIX de Agent 1 (una dependencia obligatoria propietaria convierte el conjunto en Mixed).

## 1. Paquetes declarados en `profile.yaml` (25, todos en catálogo verificado)

Roles: `required` = Gaming base FOSS mínima (`gaming-base` en `subprofiles.yaml`); `optional` = opt-in explícito (nada de esto se instala por defecto). Dependencias: directas relevantes declaradas en `profile.yaml`; el mapeo por subperfiles (`compat-64`, `compat-32`, `steam`, `tools`, `gpu-amd`, `gpu-intel`, `gpu-nvidia`) está en `subprofiles.yaml`/`SUBPROFILES.md`.

| Nombre | Fuente repo / versión | Licencia (raw → clase) | Rol | Dependencias directas relevantes | Condiciones hardware | Justificación |
|---|---|---|---|---|---|---|
| `vulkan-icd-loader` | `extra` 1.4.370.0-1 | Apache-2.0 → **FOSS** | `required` | — | Ninguna adicional; sin driver Vulkan no hay render Vulkan | Cargador ICD Vulkan 64 bits base para juegos, overlays y herramientas. |
| `vulkan-tools` | `extra` 1.4.370.0-1 | Apache-2.0 → **FOSS** | `required` | `vulkan-icd-loader` | Ninguna adicional | Diagnostico (vulkaninfo, vkcube) para comprobar driver/ICD antes de jugar. |
| `mangohud` | `extra` 0.8.4-1 | MIT → **FOSS** | `required` | `vulkan-icd-loader` | GPU con Vulkan; estadisticas NVIDIA XNVCtrl requieren optdep libxnvctrl | Overlay FOSS de FPS, temperaturas y carga; no instala drivers. |
| `gamemode` | `extra` 1.8.2-3 | BSD-3-Clause → **FOSS** | `required` | `dbus`, `polkit` | Ninguna adicional | Optimizaciones temporales a peticion del juego via daemon D-Bus; sin configuracion automatica. |
| `steam` | `multilib` 1.0.0.87-3 | LicenseRef-steam-subscriber-agreement → **Proprietary** | `optional` | `steam-devices`, `vulkan-driver`, `lib32-vulkan-driver`, `vulkan-icd-loader`, `lib32-vulkan-icd-loader` | x86_64; requiere [multilib] y proveedores vulkan-driver + lib32-vulkan-driver; GPU Vulkan para Proton | Cliente oficial de Valve, propietario y sujeto a Steam Subscriber Agreement; no incluye juegos. |
| `gamescope` | `extra` 3.17.1-1 | BSD-2-Clause, BSD-3-Clause, LicenseRef-Reshade → **FOSS** | `optional` | `vulkan-icd-loader`, `wayland`, `xorg-server-xwayland` | GPU con Vulkan; sesion Wayland/Xwayland; NVIDIA propietario no validado aqui | Compositor de sesion FOSS para juegos; no necesario en escritorio normal. |
| `goverlay` | `extra` 2.1.1-1 | GPL-3.0-or-later → **FOSS** | `optional` | `mangohud`, `qt6pas`, `sdl2-compat`, `wget` | GPU Vulkan/OpenGL para vista previa; GUI Qt6 | GUI FOSS para configurar MangoHud/vkBasalt; pesa ~40 MB instalados por Qt6. |
| `lutris` | `extra` 0.5.23-2 | GPL-3.0-only → **FOSS** | `optional` | `python`, `gtk3`, `mesa-utils`, `xdg-desktop-portal-impl` | GPU/driver segun juego; runners Wine/Proton externos | Lanzador FOSS de juegos; no trae juegos, runners ni servicios de terceros. |
| `lib32-mangohud` | `multilib` 0.8.4-1 | MIT → **FOSS** | `optional` | `lib32-vulkan-icd-loader`, `lib32-libx11`, `lib32-wayland` | Requiere [multilib]; juegos de 32 bits con Vulkan | Overlay MangoHud para juegos de 32 bits; opt-in explicito de multilib. |
| `lib32-gamemode` | `multilib` 1.8.2-1 | BSD-3-Clause → **FOSS** | `optional` | `lib32-dbus`, `lib32-systemd` | Requiere [multilib]; juegos de 32 bits | GameMode para juegos de 32 bits; opt-in explicito de multilib. |
| `lib32-vulkan-icd-loader` | `multilib` 1.4.370.0-1 | Apache-2.0 → **FOSS** | `optional` | — | Requiere [multilib]; juegos/aplicaciones 32 bits | Cargador ICD Vulkan 32 bits; lo necesitan Steam/Wine/UMU de 32 bits. |
| `wine` | `extra` 11.23-1 | LGPL-2.1-or-later → **FOSS** | `optional` | `ntsync-autoload` | x86_64; requisitos graficos segun aplicacion Windows | Capa de compatibilidad Windows FOSS (LGPL); no incluye juegos ni runtime de Microsoft. |
| `wine-staging` | `extra` 11.23-1 | LGPL-2.1-or-later → **FOSS** | `optional` | `ntsync-autoload` | Igual que wine; provides/conflicts wine | Variante Staging de Wine; alternativa a wine, no instalar ambas a la vez. |
| `winetricks` | `extra` 20260125-2 | LGPL-2.1-or-later → **FOSS** | `optional` | `wine` | Requiere Wine; descarga redistribuibles de terceros en ejecucion | Script FOSS para instalar librerias runtime en prefijos; no redistribuye binarios de terceros. |
| `wine-mono` | `extra` 11.3.0-1 | GPL-2.0-or-later, LGPL-2.1-only, MPL-1.1 → **FOSS** | `optional` | `wine` | Solo prefijos Wine que requieran .NET | Implementacion FOSS de .NET para Wine; dependencia opcional de Wine, no de todo juego. |
| `wine-gecko` | `extra` 2.47.4-2 | MPL-2.0 → **FOSS** | `optional` | `wine` | Solo prefijos Wine que requieran motor Gecko/HTML | Componente FOSS Gecko para Wine; dependencia opcional de Wine. |
| `vkd3d` | `extra` 2.1-1 | LGPL-2.1-or-later → **FOSS** | `optional` | `spirv-tools` | GPU con Vulkan | Traduccion Direct3D 12 a Vulkan FOSS para Wine; Proton ya incluye la suya. |
| `lib32-vkd3d` | `multilib` 2.0-1 | LGPL-2.1-or-later → **FOSS** | `optional` | `lib32-vulkan-icd-loader` | Requiere [multilib] y GPU Vulkan | VKD3D 32 bits para aplicaciones Direct3D 12 de 32 bits. |
| `mesa` | `extra` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → **FOSS** | `optional` | `libglvnd`, `wayland`, `llvm-libs` | GPU AMD, Intel o Nouveau soportada por Mesa; no cubre NVIDIA propietario | Stack OpenGL/VA-API FOSS de Mesa; provee libva-driver/opengl-driver; compartido por varios grupos GPU. |
| `lib32-mesa` | `multilib` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → **FOSS** | `optional` | `lib32-libglvnd`, `lib32-llvm-libs`, `mesa` | Requiere [multilib]; GPU Mesa de 32 bits | Mesa 32 bits (OpenGL/VA-API) para juegos de 32 bits; compartido por grupos GPU. |
| `vulkan-radeon` | `extra` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → **FOSS** | `optional` | `vulkan-icd-loader` | GPU AMD soportada por RADV/Mesa; provee vulkan-driver | Driver Vulkan RADV FOSS para AMD; no instalar con otros proveedores de Vulkan salvo hibridos. |
| `lib32-vulkan-radeon` | `multilib` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → **FOSS** | `optional` | `lib32-vulkan-icd-loader`, `vulkan-radeon` | Requiere [multilib]; GPU AMD 32 bits | RADV 32 bits para juegos AMD de 32 bits. |
| `vulkan-intel` | `extra` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → **FOSS** | `optional` | `vulkan-icd-loader` | GPU Intel soportada por ANV/Mesa; provee vulkan-driver | Driver Vulkan ANV FOSS para Intel. |
| `lib32-vulkan-intel` | `multilib` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → **FOSS** | `optional` | `lib32-vulkan-icd-loader`, `vulkan-intel` | Requiere [multilib]; GPU Intel 32 bits | ANV 32 bits para juegos Intel de 32 bits. |
| `vulkan-nouveau` | `extra` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → **FOSS** | `optional` | `vulkan-icd-loader` | GPU NVIDIA con Nouveau/NVK; FOSS; rendimiento inferior al propietario | Driver Vulkan FOSS Nouveau; provee vulkan-driver; alternativa FOSS sin usuarios propietarios. |

Notas de dependencias relevantes fuera de la tabla: `steam` también depende de `lib32-*` (alsa-plugins, fontconfig, gcc-libs, glibc, libgl, libgpg-error, libnm, libva, libx11, libxcrypt, libxcrypt-compat, libxinerama, libxss, nss, pipewire, systemd), `steam-devices`, `vulkan-driver`, `lib32-vulkan-driver` y `vulkan-icd-loader`; `goverlay` arrastra `mangohud`, `qt6pas`, `sdl2-compat`; `lib32-mesa` depende de `mesa`; los `lib32-vulkan-*` dependen de su variante 64 bits y `lib32-vulkan-icd-loader`.

## 2. Otros paquetes oficiales verificados localmente (no declarados en `profile.yaml`)

Verificados con la misma API el 2026-12-17. Los que faltan en el catálogo central quedan como **seguimiento pendiente** (no se inventan entradas ni se edita el catálogo ajeno); propuesta detallada en `PENDING_CATALOG.md`.

| Nombre | Fuente repo / versión | Licencia (raw → clase) | Motivo / estado |
|---|---|---|---|
| `steam-devices` | `multilib` 1.0.0.87-3 | MIT → **FOSS** | Oficial verificado localmente (multilib MIT); no está en el catálogo central de Agent 1, por eso no se declara. Steam ya lo arrastra como dependencia. |
| `vulkan-mesa-layers` | `extra` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → **FOSS** | Oficial verificado localmente (extra); no está en el catálogo central; capa explícita opcional, no imprescindible. |
| `lib32-vulkan-mesa-layers` | `multilib` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → **FOSS** | Oficial verificado localmente (multilib); no está en el catálogo central; requiere multilib. |
| `umu-launcher` | `multilib` 1.4.4-1 | GPL-3.0-only → **FOSS** | Oficial verificado localmente (multilib GPL-3.0-only); no está en el catálogo central; alternativa para Lutris+Proton; requiere multilib y proveedores Vulkan. |
| `antimicrox` | `extra` 3.6.2-1 | GPL-3.0-only → **FOSS** | Oficial verificado localmente (extra GPL-3.0-only); herramienta de mandos; no está en el catálogo central. |
| `sc-controller` | `extra` 1.1.0-1 | GPL-2.0-only → **FOSS** | Oficial verificado localmente (extra GPL-2.0-only); mapper de mandos en espacio de usuario; no está en el catálogo central. |
| `intel-media-driver` | `extra` 26.3.5-1 | BSD-3-Clause, MIT → **FOSS** | Oficial verificado localmente (extra BSD-3-Clause/MIT); VA-API Intel Broadwell+; no está en el catálogo central. |
| `libva-intel-driver` | `extra` 2.4.5-1 | MIT → **FOSS** | Oficial verificado localmente (extra MIT); VA-API Intel legado G45–Haswell; no está en el catálogo central. |
| `lib32-vulkan-nouveau` | `multilib` 1:26.3.2-1 | MIT AND BSD-3-Clause AND SGI-B-2.0 → **FOSS** | Oficial verificado localmente (multilib); NVK/Nouveau 32-bit; no está en el catálogo central. |
| `nvidia-prime` | `extra` 1.0-6 | 0BSD → **FOSS** | Oficial verificado localmente (extra 0BSD); propia FOSS pero depende de nvidia-utils propietario; no está en el catálogo central y no se declara. |
| `libva-nvidia-driver` | `extra` 0.0.19-1 | MIT → **FOSS** | Oficial verificado localmente (extra MIT); decodificación VA-API con stack NVIDIA propietario; no está en el catálogo central. |
| `xf86-video-amdgpu` | `extra` 25.0.0-1 | MIT → **FOSS** | Oficial verificado localmente (extra MIT); DDX Xorg legado, no necesario con modesetting/Wayland. |
| `xf86-video-intel` | `extra` 1:2.99.917+939+g4a64400e-1 | MIT → **FOSS** | Oficial verificado localmente (extra MIT); DDX Xorg legado, no recomendado en Intel modernos. |
| `xf86-video-nouveau` | `extra` 1.0.18-1 | MIT → **FOSS** | Oficial verificado localmente (extra MIT); DDX Xorg legado para Nouveau. |
| `ntsync-autoload` | `extra` 1-1 | 0BSD → **FOSS** | Oficial verificado localmente (extra 0BSD); dependencia transitiva de wine/optdep de Steam. |
| `nvidia-utils` | `extra` 620.85.02-1 | LicenseRef-NVIDIA-Driver-License-Agreement → **Proprietary** | Usuarios propietario NVIDIA; paquete `nvidia*` prohibido fuera de `kind: gpu-compute` (regla 8); en catálogo central como Proprietary. |
| `nvidia-open` | `extra` 620.85.02-4 | MIT AND GPL-2.0-only → **Mixed** (catálogo central: cierre por dependencia obligatoria `nvidia-utils` propietario) | Módulos de kernel abiertos para `linux`, GPU Turing+; prohibido fuera de `gpu-compute`. |
| `nvidia-open-dkms` | `extra` 620.85.02-1 | MIT AND GPL-2.0-only → **Mixed** (igual cierre) | Variante DKMS para kernel propio, Turing+; prohibido fuera de `gpu-compute`. |
| `nvidia-open-lts` | `extra` 620.85.02-4 | MIT AND GPL-2.0-only → **Mixed** (igual cierre) | Variante para `linux-lts`, Turing+; prohibido fuera de `gpu-compute`. |
| `nvidia-settings` | `extra` 620.85.02-1 | GPL-2.0-only → **Mixed** (catálogo central: depende de `nvidia-utils` propietario) | GUI de configuración NVIDIA; prohibido fuera de `gpu-compute`. |
| `lib32-nvidia-utils` | `multilib` 620.85.02-1 | `custom` → **Proprietary** | Usuarios NVIDIA 32-bit; requiere `[multilib]` y `nvidia-utils=620.85.02`; fuera del perfil; ausente del catálogo central. |
| `egl-wayland` | `extra` 4:1.1.24-1 | MIT → **FOSS** | Dependencia transitiva de `nvidia-utils`; no seleccionable por separado. |

## 3. AUR revisado (propuestas, NO admitidas en `profile.yaml`)

El contrato v1.0 rechaza `source: AUR revisado` en perfiles activos (`SOURCE_NOT_ADMISSIBLE`). Se documentan como propuestas con PKGBUILD/upstream revisado el 2026-12-17; no se instalan automáticamente ni se declaran en el manifiesto.

| Nombre AUR | Versión AUR / upstream | Licencia (raw → clase) | Dependencias / notas | Propuesta de rol |
|---|---|---|---|---|
| `heroic-games-launcher-bin` | 2.22.4-1 | GPL-3.0-only → **FOSS** | GPL-3.0-only; app FOSS (Electron). Conecta con tiendas/servicios de terceros propietarios (GOG/Epic/Amazon) y no incluye juegos. Upstream v2.22.4 (2026-10-15); PKGBUILD descarga release `.pacman` con sha256 `a5a798ee...`; deps `which gtk3 nss alsa-lib libcups nspr at-spi2-core python libgcc glibc zlib`; optdep `gamemode gamescope mangohud rsync`; provides/conflicts `heroic-games-launcher`. Existe también `heroic-games-launcher` (fuente, AUR 2.22.4-1), no admitido. | optional (lanzador, nunca automático) |
| `protonup-qt` | 2.16.0-1 | GPL-3.0-or-later → **FOSS** | GPL-3.0-or-later; upstream v2.16.0 (2026-10-11); PKGBUILD compila tarball GitHub con sha256 `e09435bd...`; deps `pyside6 python-inputs(AUR) python-pyxdg python-requests python-steam(AUR) python-vdf python-yaml python-zstandard qt6-tools which`; optdep dosbox/git/inotify-tools/scummvm/timidity++/unzip/wget/xdotool/xorg-xprop/xorg-xrandr/xorg-xwininfo/xxd/yad. Descarga componentes externos al ejecutarse. | optional (gestor de Proton/GE) |
| `proton-ge-custom-bin` | 1:GE_Proton11_19-1 | BSD, custom, LGPL, MIT, MPL, zlib → **Mixed** | Licencias BSD/LGPL/zlib/MIT/MPL/custom; upstream GE-Proton11-19 (2026-12-14); AUR 1:GE_Proton11_19-1; deps `python ntsync-autoload`; optdep `vulkan-icd-loader lib32-vulkan-icd-loader kdialog zenity python-kivy steam vulkan-driver winetricks wine xboxdrv lapack lib32-lapack`; provides `proton`, `proton-ge-custom=11.19`; conflicts `proton-ge-custom`, `proton-ge-bin`; reempaqueta binarios upstream. | optional (solo opt-in y consentimiento) |
| `dxvk-bin` | 3.2.0-1 | zlib/libpng → **FOSS** | zlib/libpng; upstream v3.2.1 (2026-12-08), paquete AUR 3.2.0-1 (desactualizado); descarga tarball GitHub v3.2 con sha256 `17449ed2...` + script; deps `vulkan-icd-loader`; optdep `lib32-vulkan-icd-loader`; provides/conflicts `dxvk`; Proton ya trae su DXVK. | optional (Wine fuera de Proton) |
| `vkbasalt` | 0.3.2.10-1 | zlib → **FOSS** | zlib; upstream v0.3.2.10 (2023-07-03); tarball con sha256 `eb196ff4...`; deps `gcc-libs glslang libx11`; optdep `reshade-shaders-git` (shaders de terceros no incluidos). | optional (post-procesado) |
| `input-remapper` | 2.2.1-1 | GPL-3.0-or-later → **FOSS** | GPL-3.0-or-later; tarball GitHub tag 2.2.1 con sha256 `6ad3d588...`; deps `gtk3 gtksourceview4 python-cairo python-evdev python-gobject python-packaging python-psutil python-pydantic python-dasbus python-pydbus`; optdep `xorg-xmodmap`; conflicts `input-remapper-bin`, `input-remapper-git`, `key-mapper`. | optional (mandos) |
| `xpadneo-dkms` | 0.10.5-1 | GPL-2.0-only AND GPL-3.0-or-later → **FOSS** | GPL-2.0-only AND GPL-3.0-or-later; módulo DKMS Xbox One/Series inalámbrico; deps AUR `dkms bluez bluez-utils`; checkdepends `dkms fakeroot LINUX-HEADERS`; requiere headers del kernel en uso y se recompila en cada actualización; AUR 0.10.5-1. | optional (mando Xbox, DKMS) |
| `xone-dkms` | 0.5.8-2 | GPL-2.0-or-later → **Mixed** | Paquete propio GPL-2.0-or-later pero depende de `xone-dongle-firmware` AUR 2.0.0-1 con licencia `LicenseRef-Microsoft` (firmware propietario de Microsoft); deps `dkms xone-dongle-firmware`; DKMS. | optional con consentimiento explícito si se propone |
| `dualsensectl` | 0.7-3 | GPL-2.0-only → **FOSS** | GPL-2.0-only; DualSense; tarball GitHub v0.7 sha256 `a6153045...`; deps `dbus hidapi libusb`; AUR 0.7-3. | optional (mando PS5) |
| `game-devices-udev` | 1.1-1 | MIT → **FOSS** | MIT; reglas udev; deps `udev`; fuente Codeberg tag 1.1 firmado (`b2sums` en PKGBUILD); AUR 1.1-1. | optional (permisos mandos) |
| `jstest-gtk-git` | 0.1.0.r163.gd910b1c-2 | GPL-3.0-or-later → **FOSS** | GPL-3.0-or-later; tester GTK3; fuente git dinámica (`sha256sums=SKIP`); deps `atkmm cairomm glibc glibmm gtkmm3 hicolor-icon-theme libgcc libsigc++ libstdc++ systemd-libs`; AUR 0.1.0.r163.gd910b1c-2. | optional (diagnóstico de mandos) |
| `python-inputs` (dep. AUR) | 0.5-4 | BSD-3-Clause → **FOSS** | Dependencia de `protonup-qt`; AUR; `python`. | solo como dependencia de propuesta AUR |
| `python-steam` (dep. AUR) | 2.0.0.alpha1-3 | MIT → **FOSS** | Dependencia de `protonup-qt`; AUR; deps Python. | solo como dependencia de propuesta AUR |
| `xone-dongle-firmware` (dep. AUR) | 2.0.0-1 | LicenseRef-Microsoft → **Proprietary** | Firmware Xbox Wireless Adapter extraído de catálogos de Microsoft; no libre. | bloquea uso automático de `xone-dkms` |

## 4. Búsquedas sin paquete oficial y aclaraciones de disponibilidad

- `proton` / `proton-ge-custom`: **no existen** como paquete en `core`/`extra`/`multilib` a la fecha. Proton de Valve se entrega con el cliente Steam (ver `COMPATIBILITY.md`); GE-Proton solo como propuesta AUR `proton-ge-custom-bin`.
- `protonup-qt`, `heroic-games-launcher-bin`/`heroic-games-launcher`, `dxvk-bin`, `vkbasalt`, `input-remapper`, `xpadneo-dkms`, `xone-dkms`, `dualsensectl`, `game-devices-udev`, `jstest-gtk-git`: **solo AUR** (revisados arriba); no están en repos oficiales.
- `steam-native-runtime`: sin resultados en la API oficial (0).
- `libva-mesa-driver` / `lib32-libva-mesa-driver`: no hay paquete separado; `mesa` y `lib32-mesa` los proveen (`provides`).
- `nvidia`/`nvidia-dkms` (módulos de kernel propietarios históricos): sin resultados en repos oficiales el 2026-12-17; solo constan `nvidia-open`, `nvidia-open-dkms`, `nvidia-open-lts`, `nvidia-utils` y el stack FOSS Nouveau (`vulkan-nouveau`, `lib32-vulkan-nouveau`, `xf86-video-nouveau`).
- `steam` depende de `steam-devices`, `vulkan-driver` y `lib32-vulkan-driver`: los proveedores virtuales Vulkan deben venir de un grupo GPU del perfil o de un add-on/manual NVIDIA compatible.
- No se incluyen juegos comerciales, ROMs, shaders de terceros ni contenido de terceros; Lutris/Heroic/Proton son clientes o herramientas vacías de contenido.
