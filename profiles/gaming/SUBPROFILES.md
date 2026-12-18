# Subperfiles y composición del perfil Gaming

El contrato central v1.0 (`profiles/schema/profile.schema.json`) solo admite
un `profile.yaml` plano por perfil con roles `required`/`recommended`/`optional`
y `additionalProperties: false`; no tiene un campo de subperfiles consumible
por `profiles/validate_profiles.py`. Por eso la composición se declara en
`profiles/gaming/subprofiles.yaml` como **presets documentados y validados por
tests** (mismo patrón que `data-engineering`), y `profile.yaml` sigue siendo la
única fuente activa de paquetes que valida el resolvedor central.

Nada se instala automáticamente: `gaming` es `default_enabled: false` y con el
contrato 1.0 actual la activación de opcionales es paquete a paquete con
`--include-optional PKG` (repetible). `gaming-base` equivale a los paquetes
`required` del perfil activo; el resto de subperfiles son `optional` opt-in.
Todos los subperfiles declaran `default_enabled: false` y solo usan paquetes
presentes en `profile.yaml` y en el catálogo central verificado (sin AUR,
`upstream` ni `Unknown`).

## Mapa de subperfiles

| Subperfil (`id`) | Grupo funcional | Paquetes | ¿Requiere `[multilib]`? | Rol en `profile.yaml` | Dependencias / conflictos |
|---|---|---|---|---|---|
| `gaming-base` | Gaming base | `vulkan-icd-loader`, `vulkan-tools`, `mangohud`, `gamemode` | No | `required` | — |
| `compat-64` | Compatibility layers (64-bit) | `wine`, `wine-staging`, `winetricks`, `wine-mono`, `wine-gecko`, `vkd3d` | No | `optional` | — |
| `compat-32` | Compatibility layers (32-bit) | `lib32-mangohud`, `lib32-gamemode`, `lib32-vulkan-icd-loader`, `lib32-vkd3d` | Sí, explícito | `optional` | — |
| `steam` | Steam | `steam` | Sí, explícito | `optional` (Proprietary) | depende de `compat-32` |
| `tools` | Gaming tools | `gamescope`, `goverlay`, `lutris` | No | `optional` | depende de `gaming-base` |
| `gpu-amd` | GPU-specific gaming (AMD FOSS) | `mesa`, `vulkan-radeon`, `lib32-mesa`, `lib32-vulkan-radeon` | Solo la parte 32-bit | `optional` | conflicta con `gpu-intel`, `gpu-nvidia` |
| `gpu-intel` | GPU-specific gaming (Intel FOSS) | `mesa`, `vulkan-intel`, `lib32-mesa`, `lib32-vulkan-intel` | Solo la parte 32-bit | `optional` | conflicta con `gpu-amd`, `gpu-nvidia` |
| `gpu-nvidia` | GPU-specific gaming (NVIDIA FOSS/Nouveau) | `mesa`, `vulkan-nouveau`, `lib32-mesa` | Solo `lib32-mesa` (32-bit) | `optional` | conflicta con `gpu-amd`, `gpu-intel` |

`mesa` y `lib32-mesa` aparecen en los tres add-ons GPU porque cada uno debe
ser autocontenido al elegirse; los tres add-ons son alternativas mutuamente
excluyentes (`conflicts_with`) y no se seleccionan a la vez. El contrato
central deduplica por nombre si se compusiera con perfiles reales.

## Gaming base (`gaming-base`)

Paquetes `required` (todos FOSS, `extra`, 64-bit; sin multilib):

- `vulkan-icd-loader`: cargador Vulkan de 64 bits.
- `vulkan-tools`: `vulkaninfo`/`vkcube` para diagnóstico.
- `mangohud`: overlay de FPS, temperaturas y carga.
- `gamemode`: optimizaciones temporales a petición del juego.

No incluye driver Vulkan, cliente Steam, Wine, juegos ni paquetes de 32 bits.
Es la base mínima que funciona aunque `[multilib]` esté deshabilitado.

## Compatibility layers: 64-bit (`compat-64`) y 32-bit (`compat-32`)

- **64-bit (`compat-64`, sin multilib; `optional`)**:
  - `wine` y `wine-staging` (FOSS LGPL, mutuamente excluyentes:
    `wine-staging` declara `provides/conflicts wine`; no instalar ambas a la
    vez).
  - `winetricks` (FOSS), `wine-mono` y `wine-gecko` (runtime opcional para
    prefijos Wine).
  - `vkd3d` (FOSS LGPL; traducción D3D12→Vulkan para Wine).
- **32-bit (`compat-32`, requiere `[multilib]`; `optional`)**:
  - `lib32-vulkan-icd-loader`, `lib32-vkd3d`, `lib32-mangohud`,
    `lib32-gamemode`.
  - Ningún paquete de este grupo se instala ni bloquea el plan si `[multilib]`
    no está habilitado; el resolvedor los excluye como opcionales no
    seleccionados (`multilib_disabled`). Si se piden explícitamente sin
    multilib, el plan falla cerrado con `MULTILIB_DISABLED`.
- Verificados localmente pero pendientes de catálogo central (no declarados):
  `umu-launcher`, `vulkan-mesa-layers`, `lib32-vulkan-mesa-layers`,
  `ntsync-autoload` (ver `PENDING_CATALOG.md`).
- Propuestas AUR revisadas fuera del manifiesto: `proton-ge-custom-bin`
  (Mixed), `dxvk-bin` (FOSS), `protonup-qt` (FOSS), `vkbasalt` (FOSS).
- Proton de Valve no es paquete Arch; lo entrega Steam. Ver
  `COMPATIBILITY.md`.

## Steam (`steam`)

- `steam` (`multilib`, Propietario `LicenseRef-steam-subscriber-agreement`,
  `optional`, consentimiento explícito): cliente de Valve; depende de
  `steam-devices` (MIT, FOSS, reglas udev; pendiente de catálogo central),
  `vulkan-driver` y `lib32-vulkan-driver` (los provee el add-on GPU elegido o
  una decisión manual explícita).
- Depende funcionalmente de `compat-32`; requiere `[multilib]` habilitado
  explícitamente y consentimiento Propietario (`--accept-proprietary` o
  prompt interactivo en `profile install`). El plan sin multilib no falla por
  Steam opcional; si se pide Steam sin multilib falla cerrado.
- Steam Play/Proton no es un paquete independiente de Arch: lo entrega el
  cliente Steam. SteamVR, juegos comerciales y contenido de terceros no se
  incluyen.

## Gaming tools (`tools`)

- `gamescope` (FOSS, `optional`): compositor de sesión con Vulkan; 64-bit.
- `goverlay` (FOSS, `optional`): GUI para MangoHud/vkBasalt; arrastra Qt6.
- `lutris` (FOSS, `optional`): lanzador de juegos; no se instala
  automáticamente ni trae juegos/runners.
- `mangohud`/`gamemode` de 32 bits (`lib32-mangohud`, `lib32-gamemode`) están
  en `compat-32`, no en este grupo; `tools` no requiere multilib.
- Heroic Games Launcher solo existe revisado en AUR
  (`heroic-games-launcher-bin`) y queda documentado como propuesta no admitida
  en `PENDING_CATALOG.md`; no se instala automáticamente.
- Mandos: no hay herramientas de mandos adicionales en `profile.yaml` porque
  el catálogo central todavía no incorpora `antimicrox` ni `sc-controller`
  (oficiales verificados localmente, seguimiento pendiente); `steam` arrastra
  `steam-devices` (MIT). Alternativas AUR revisadas (`input-remapper`,
  `xpadneo-dkms`, `xone-dkms`, `dualsensectl`, `game-devices-udev`,
  `jstest-gtk-git`) solo se documentan, no se declaran.

## GPU-specific gaming (`gpu-amd`, `gpu-intel`, `gpu-nvidia`)

Add-ons GPU alternativos, todos `optional`; el usuario elige uno según su GPU
y nunca se instalan por detección automática:

- AMD FOSS (`gpu-amd`): `mesa`, `vulkan-radeon`; 32 bits opcional con
  multilib: `lib32-mesa`, `lib32-vulkan-radeon`.
- Intel FOSS (`gpu-intel`): `mesa`, `vulkan-intel`; 32 bits opcional con
  multilib: `lib32-mesa`, `lib32-vulkan-intel`. `intel-media-driver` y
  `libva-intel-driver` están verificados localmente pero faltan en el catálogo
  central (no declarados; ver `PENDING_CATALOG.md`).
- NVIDIA FOSS/Nouveau (`gpu-nvidia`): `mesa`, `vulkan-nouveau`; `lib32-mesa`
  para OpenGL/VA-API 32-bit. `lib32-vulkan-nouveau` está verificado localmente
  pero pendiente de catálogo central; sin él Steam+NVIDIA no tiene proveedor
  `lib32-vulkan-driver` FOSS en el catálogo.
- NVIDIA propietario/abierto (`nvidia-utils`, `nvidia-open*`,
  `nvidia-settings`, `lib32-nvidia-utils`): fuera de `profile.yaml`; el
  contrato reserva `nvidia*`/`lib32-nvidia*` a perfiles `kind: gpu-compute` o
  decisión manual explícita con consentimiento. Ver `GPU.md`.

## Composición sin multilib (comportamiento verificado por el resolvedor)

- `gaming` por defecto instala solo `gaming-base` (4 paquetes `extra` FOSS)
  aunque `repo_data` no incluya `[multilib]`; no aparece `MULTILIB_DISABLED`
  y Steam/lib32 quedan en `excluded_optional`/`excluded_unavailable`
  (`multilib_disabled`).
- Seleccionar opcionales 64-bit con `--include-optional` (`wine`, `vkd3d`,
  `winetricks`, `wine-mono`, `wine-gecko`, `gamescope`, `goverlay`, `lutris`,
  `mesa`, `vulkan-radeon`, `vulkan-intel`, `vulkan-nouveau`) sigue siendo
  válido sin `[multilib]`.
- Seleccionar `steam`, `lib32-*` o el lado 32-bit de un add-on GPU sin
  `[multilib]` devuelve plan `ok: false` con `MULTILIB_DISABLED` y no instala
  esos paquetes; nunca modifica `pacman.conf`.
