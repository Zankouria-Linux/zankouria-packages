# Subperfiles y grupos del perfil Gaming

El contrato v1.0 de `profiles/` define un único `profile.yaml` por perfil con
roles `required`, `recommended` y `optional`; no existe un campo de
subperfiles. Los grupos siguientes son la separación funcional del perfil y
se expresan mediante el rol de cada paquete, su justificación y esta
documentación. Nada se instala al seleccionar o descubrir el perfil
(`default_enabled: false`).

| Grupo | Contenido | Rol en `profile.yaml` | Instalación |
|---|---|---|---|
| Gaming base | Carga Vulkan genérica, diagnóstico y overlays/optimizadores FOSS sin cliente ni driver de GPU | `required` | Base mínima del perfil si el usuario lo selecciona explícitamente |
| Steam | Cliente Steam y reglas udev de mandos | `optional` | Solo con opt-in explícito; Propietario y requiere multilib |
| Gaming tools | Gamescope, Goverlay, Lutris, utilidades de mando y librerías de 32 bits | `optional` | Opt-in por paquete/grupo; Lutris y utilidades de mando no se instalan solas |
| Compatibility layers | Wine, Winetricks, VKD3D, utilidades de prefijos y Proton/GE-Proton documentados | `optional` | Opt-in explícito; AUR revisado (GE-Proton, DXVK, ProtonUp-Qt, vkBasalt) queda fuera del manifiesto activo |
| GPU-specific gaming | Mesa/Vulkan FOSS por AMD/Intel/Nouveau; NVIDIA documentado fuera de este perfil | `optional` | Opt-in explícito según hardware; nunca driver automático |

## Gaming base

Paquetes `required` (todos FOSS, `extra`):

- `vulkan-icd-loader`: cargador Vulkan de 64 bits.
- `vulkan-tools`: `vulkaninfo`/`vkcube` para diagnóstico.
- `mangohud`: overlay de FPS, temperaturas y carga.
- `gamemode`: optimizaciones temporales a petición del juego.

No incluye driver Vulkan, cliente Steam, Wine, juegos ni paquetes de 32 bits.

## Steam

- `steam` (`multilib`, Propietario, `optional`, consentimiento explícito):
  cliente de Valve; depende de `steam-devices` (MIT, FOSS, reglas udev),
  `vulkan-driver` y `lib32-vulkan-driver` (los provee el grupo GPU elegido).
- `steam-devices` no se declara como entrada separada porque falta en el
  catálogo central; Steam ya lo arrastra como dependencia.
- Steam Play/Proton no es un paquete independiente de Arch: lo entrega el
  cliente Steam. Ver `COMPATIBILITY.md`.
- SteamVR, juegos comerciales y contenido de terceros no se incluyen.

## Gaming tools

- `gamescope` (FOSS, `optional`): compositor de sesión con Vulkan.
- `goverlay` (FOSS, `optional`): GUI para MangoHud/vkBasalt; arrastra Qt6.
- `lutris` (FOSS, `optional`): lanzador de juegos; no se instala
  automáticamente ni trae juegos/runners.
- `mangohud`/`gamemode` de 32 bits (`lib32-mangohud`, `lib32-gamemode`,
  `multilib`, `optional`): solo con multilib habilitado explícitamente.
- Mandos: no hay herramientas de mandos adicionales en `profile.yaml`
  porque el catálogo central todavía no incorpora `antimicrox` ni
  `sc-controller` (oficiales verificados localmente, seguimiento pendiente);
  `steam` arrastra `steam-devices` (MIT). Alternativas AUR revisadas
  (`input-remapper`, `xpadneo-dkms`, `xone-dkms`, `dualsensectl`,
  `game-devices-udev`, `jstest-gtk-git`) solo se documentan en `CATALOG.md`,
  no se declaran (el contrato rechaza AUR activo).
- Heroic Games Launcher solo existe revisado en AUR (no oficial) y queda
  documentado como propuesta no admitida; no se instala automáticamente.

## Compatibility layers

- `wine` y `wine-staging` (FOSS LGPL, `optional`, mutuamente excluyentes por
  `wine-staging provides/conflicts wine`; no declarar ambos instalados).
- `winetricks` (FOSS, `optional`), `wine-mono` y `wine-gecko` (`optional`,
  componentes runtime para prefijos Wine).
- `vkd3d` y `lib32-vkd3d` (FOSS LGPL, `optional`; el 32 bits requiere
  multilib).
- Verificado localmente pero pendiente de catálogo central (no declarado):
  `umu-launcher` (FOSS, `multilib`, para Lutris+Proton), `vulkan-mesa-layers`
  y `lib32-vulkan-mesa-layers` (capas Vulkan Mesa opcionales).
- Propuestas AUR revisadas fuera del manifiesto: `proton-ge-custom-bin`
  (Mixed), `dxvk-bin` (FOSS), `protonup-qt` (FOSS), `vkbasalt` (FOSS).
- Proton de Valve no es paquete Arch; ver `COMPATIBILITY.md`.

## GPU-specific gaming

Paquetes `optional`; el usuario elige según su GPU y nunca se instalan por
detección automática:

- AMD (FOSS): `mesa`, `vulkan-radeon`; 32 bits opcional con multilib:
  `lib32-mesa`, `lib32-vulkan-radeon`.
- Intel (FOSS): `mesa`, `vulkan-intel`; 32 bits opcional con multilib:
  `lib32-mesa`, `lib32-vulkan-intel`. `intel-media-driver` y
  `libva-intel-driver` están verificados localmente pero faltan en el
  catálogo central (no declarados).
- NVIDIA Nouveau (FOSS): `mesa`, `vulkan-nouveau`; 32 bits opcional
  `lib32-vulkan-nouveau` verificado localmente, pendiente de catálogo
  central (no declarado).
- NVIDIA propietario/abierto: paquetes `nvidia*`/`lib32-nvidia*` están
  reservados por el contrato a perfiles `kind: gpu-compute`; no se declaran
  aquí. Ruta y consentimiento documentados en `GPU.md`.
- `mesa` es compartido por AMD, Intel y Nouveau; se declara una sola vez.
