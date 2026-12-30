# Compatibilidad, clientes y componentes

Inventario y disponibilidad verificados el **2026-12-17 (UTC)** contra la API
de Arch Linux (`core`/`extra`/`multilib`), AUR RPC v5 y fuentes upstream.
Evidencia cruda en `agent-08-evidence/`.

## Arquitectura y requisitos base

- Arquitectura soportada por este perfil: **x86_64** (paquetes oficiales de
  Arch, `steam` y `gamescope` son x86_64; `[multilib]` de Arch es x86_64).
- No se declara soporte aarch64/ARM/Steam Deck ni a consolas; aunque
  `proton-ge-custom-bin` AUR declare aarch64, no está admitido en el perfil.
- GPU con Vulkan para Steam Play/Proton, DXVK/VKD3D y Gamescope; sin driver
  Vulkan el perfil base instala cargador y herramientas, pero no renderiza.
- Multilib requerido para Steam y cualquier paquete `lib32-*`/`umu-launcher`
  (ver `MULTILIB.md`).
- No se incluyen juegos comerciales, ROMs, shaders de terceros ni contenido
  de terceros. Clientes y launchers se entregan vacíos de contenido.

## Composición 64-bit, 32-bit y multilib

`subprofiles.yaml` separa la composición en `gaming-base`, `compat-64`,
`compat-32`, `steam`, `tools` y los add-ons GPU `gpu-amd`/`gpu-intel`/
`gpu-nvidia` (alternativas mutuamente excluyentes):

- **Sin `[multilib]`**: `gaming-base` (Vulkan loader/tools, MangoHud,
  GameMode), `compat-64` (Wine/Wine Staging, Winetricks, Wine Mono/Gecko,
  VKD3D), `tools` (Gamescope, Goverlay, Lutris) y la parte 64-bit de los
  add-ons GPU (`mesa`, `vulkan-radeon`, `vulkan-intel`, `vulkan-nouveau`)
  usan solo `extra` y siguen operativos; el plan no se bloquea y excluye los
  opcionales `multilib` como `multilib_disabled`.
- **Con `[multilib]` explícito**: `compat-32` (cargador Vulkan 32, VKD3D 32,
  MangoHud/GameMode 32), `steam` y las variantes 32-bit de los add-ons GPU
  (`lib32-mesa`, `lib32-vulkan-radeon`, `lib32-vulkan-intel`; el
  `lib32-vulkan-nouveau` está pendiente de catálogo central). La activación
  efectiva con el contrato 1.0 es `--include-optional PKG`; si se pide un
  paquete multilib sin `[multilib]`, el plan falla cerrado con
  `MULTILIB_DISABLED` sin editar `pacman.conf`.
- **Steam**: `optional`, Propietario, depende de `compat-32` y de un
  proveedor `vulkan-driver` + `lib32-vulkan-driver` del add-on GPU elegido;
  requiere consentimiento explícito (`--accept-proprietary` o prompt).
- **Wine 64-bit vs 32-bit**: `wine`/`wine-staging` son paquetes 64-bit
  `extra`; las aplicaciones Windows de 32 bits pueden necesitar
  `lib32-vulkan-icd-loader`/`lib32-vkd3d` y el proveedor GPU 32-bit de
  `compat-32`/add-on GPU, siempre con `[multilib]` habilitado manualmente.

## Steam (cliente propietario)

- Paquete oficial: `steam` (`multilib`) 1.0.0.87-3, `extra`/`multilib`.
- Licencia: `LicenseRef-steam-subscriber-agreement` → **Proprietary**.
  El paquete instala el texto `steam_subscriber_agreement.txt`; su uso está
  sujeto al acuerdo de Valve. **No es redistribuible** por Zankouria; este
  repositorio solo declara el nombre del paquete oficial y no versiona
  binarios de Steam.
- Dependencias clave: `steam-devices` (MIT, reglas udev), `vulkan-driver`,
  `lib32-vulkan-driver`, `vulkan-icd-loader`, `lib32-vulkan-icd-loader` y
  múltiples `lib32-*`. Los proveedores virtuales Vulkan deben venir de un
  grupo GPU o de la ruta NVIDIA explícita.
- Fuentes del paquete Arch: tarballs de `repo.steampowered.com` con firmas
  GPG verificadas en el PKGBUILD oficial; el cliente descarga después
  componentes y juegos bajo los términos de Valve.
- Rol en el perfil: `optional`, consentimiento explícito requerido.

## Proton y Steam Play (componente del cliente, no paquete Arch)

- **No existe paquete Arch `proton`** en `core`/`extra`/`multilib` (consulta
  2026-12-17: 0 resultados). Proton es una herramienta de compatibilidad de
  Steam Play que el cliente Steam descarga y gestiona; no se instala con
  `pacman` por separado.
- Upstream Valve: `https://github.com/ValveSoftware/Proton`, última release
  observada `proton-11.0-3` (2026-11-24). Su árbol tiene licencias **mixtas
  FOSS**: `LICENSE.proton` superior BSD-3-Clause (Valve) y componentes con
  licencias propias (Wine LGPL-2.1-or-later, DXVK zlib/libpng, VKD3D
  LGPL-2.1-or-later, etc.). La entrega a través del cliente Steam sigue
  sujeta al Steam Subscriber Agreement; no confundir componentes libres con
  el cliente/servicio propietario.
- Alternativa comunitaria **GE-Proton** (`GloriousEggroll/proton-ge-custom`):
  última release observada `GE-Proton11-19` (2026-12-14). Empaquetado solo
  en AUR (`proton-ge-custom-bin` 1:GE_Proton11_19-1, licencias
  BSD/LGPL/zlib/MIT/MPL/custom → **Mixed**, `provides: proton`, conflicto
  con `proton-ge-custom`/`proton-ge-bin`). **No admitido** en `profile.yaml`
  por el contrato (`source: AUR revisado` se rechaza en perfiles activos);
  solo propuesta manual revisada en `CATALOG.md`.

## Herramientas de compatibilidad

| Herramienta | Disponibilidad oficial | Licencia / clase | Notas |
|---|---|---|---|
| `wine` | `extra` 11.23-1 | LGPL-2.1-or-later / FOSS | Depende de `ntsync-autoload` (0BSD); ejecuta apps Windows, no trae runtime de Microsoft ni juegos. |
| `wine-staging` | `extra` 11.23-1 | LGPL-2.1-or-later / FOSS | `provides/conflicts wine`; alternativa excluyente, no instalar ambas. |
| `winetricks` | `extra` 20260125-2 | LGPL-2.1-or-later / FOSS | Descarga redistribuibles de terceros al ejecutarse; no se versionan aquí. |
| `wine-mono` / `wine-gecko` | `extra` 11.3.0-1 / 2.47.4-2 | GPL/LGPL/MPL y MPL-2.0 / FOSS | Runtime opcional para prefijos Wine que usen .NET o Gecko. |
| `vkd3d` / `lib32-vkd3d` | `extra` 2.1-1 / `multilib` 2.0-1 | LGPL-2.1-or-later / FOSS | Traducción D3D12→Vulkan para Wine; `lib32` requiere multilib. Proton trae sus propios componentes. |
| `umu-launcher` | `multilib` 1.4.4-1 | GPL-3.0-only / FOSS | Dependencia opcional de Lutris; requiere multilib, `vulkan-driver` y `lib32-vulkan-driver`; no incluye juegos; verificado localmente, pendiente de catálogo central (no declarado). |
| `vulkan-mesa-layers` / `lib32-vulkan-mesa-layers` | `extra` / `multilib` 1:26.3.2-1 | MIT/BSD/SGI / FOSS | Capas Vulkan explícitas opcionales; verificadas localmente, pendientes de catálogo central (no declaradas). |
| `vkbasalt` | solo AUR 0.3.2.10-1 | zlib / FOSS | Post-procesado Vulkan; shaders de terceros no incluidos; no admitido en perfil activo. |
| `dxvk-bin` | solo AUR 3.2.0-1 | zlib/libpng / FOSS | Upstream v3.2.1 (2026-12-08), AUR una versión atrás; solo útil para Wine fuera de Proton (Proton ya incluye DXVK); no admitido. |
| `protonup-qt` | solo AUR 2.16.0-1 | GPL-3.0-or-later / FOSS | Gestiona GE-Proton/Luxtorpeda descargándolos al ejecutarse; depende también de AUR `python-inputs` y `python-steam`; no admitido. |

## Lanzadores y overlays

- **Lutris** `extra` 0.5.23-2, GPL-3.0-only / FOSS, rol `optional`: lanzador
  sin juegos ni runners incluidos; optdepends `wine`, `winetricks`, `vkd3d`,
  `lib32-vkd3d`, `umu-launcher`, `gamemode`, `lib32-gamemode`, Vulkan y
  `lib32-vulkan-icd-loader`. Puede descargar runners/instaladores de
  terceros bajo sus propios términos al usarse; no se instala solo.
- **Heroic Games Launcher**: solo AUR revisado
  `heroic-games-launcher-bin` 2.22.4-1 (upstream v2.22.4, 2026-10-15),
  GPL-3.0-only / FOSS como aplicación, pero las tiendas GOG/Epic/Amazon y
  los juegos que descarga son servicios/contenido de terceros propietarios no
  incluidos. El PKGBUILD descarga el `.pacman` upstream con sha256 fijado.
  No admitido en el perfil activo (AUR); no se instala automáticamente.
- **ProtonUp-Qt** solo AUR 2.16.0-1, GPL-3.0-or-later / FOSS; no admitido.
- **Gamescope** `extra` 3.17.1-1, BSD-2-Clause/BSD-3-Clause/LicenseRef-Reshade
  / FOSS (el compilador de efectos ReShade incluido tiene términos estilo
  BSD-3; Arch conserva el identificador custom), rol `optional`; requiere
  Vulkan y Wayland/Xwayland; no validado con NVIDIA propietario.
- **MangoHud** `extra` 0.8.4-1 y `lib32-mangohud` `multilib` 0.8.4-1, MIT /
  FOSS; overlay FPS/temperaturas. `lib32-` requiere multilib.
- **GameMode** `extra` 1.8.2-3 y `lib32-gamemode` `multilib` 1.8.2-1,
  BSD-3-Clause / FOSS; optimizaciones a petición; sin auto-configuración.
- **Goverlay** `extra` 2.1.1-1, GPL-3.0-or-later / FOSS; GUI que arrastra
  `mangohud` y Qt6; no instala drivers.
- **Vulkan layers/UMU**: `vulkan-mesa-layers`, `lib32-vulkan-mesa-layers` y
  `umu-launcher` están verificados localmente pero no en el catálogo central;
  quedan fuera de `profile.yaml` (seguimiento pendiente).

## Mandos

- `steam-devices` (`multilib` 1.0.0.87-3, MIT / FOSS): reglas udev de
  Steam/SteamVR; Steam ya lo depende. Verificado localmente, pendiente de
  catálogo central (no se declara como entrada separada).
- `antimicrox` `extra` 3.6.2-1 (GPL-3.0-only / FOSS): mapeo teclado/ratón a
  gamepad. Verificado localmente, pendiente de catálogo central.
- `sc-controller` `extra` 1.1.0-1 (GPL-2.0-only / FOSS): driver/mapper en
  espacio de usuario (no módulo de kernel) con GUI GTK4. Verificado
  localmente, pendiente de catálogo central.
- Propuestas AUR revisadas no admitidas: `input-remapper` 2.2.1-1
  (GPL-3.0-or-later), `xpadneo-dkms` 0.10.5-1 (GPL-2.0-only AND
  GPL-3.0-or-later; DKMS requiere headers del kernel), `xone-dkms` 0.5.8-2
  (GPL-2.0-or-later pero depende de `xone-dongle-firmware` AUR con
  `LicenseRef-Microsoft` propietario → stack **Mixed**), `dualsensectl`
  0.7-3 (GPL-2.0-only), `game-devices-udev` 1.1-1 (MIT), `jstest-gtk-git`
  0.1.0.r163.gd910b1c-2 (GPL-3.0-or-later).

## Límites de compatibilidad

- Anti-cheat de kernel y DRM de terceros pueden impedir juegos concretos;
  este perfil no garantiza compatibilidad de títulos ni rendimiento.
- Las pruebas de contrato/resolvedor son estáticas e incluyen simulación de
  `pacman.conf` sin `[multilib]`. La evidencia funcional acotada del ciclo
  (host CachyOS 2026-12-29, `14-hardware-functional-validation.md`) registra
  render Vulkan básico con `vkcube` (2 frames, RADV GFX1201) y cómputo HIP
  `vecadd` en AMD RX 9070 XT; es evidencia de host de pruebas, no de la ISO
  Zankouria ni de una instalación Zankouria. No se probaron Steam, Proton,
  juegos reales, GPUs NVIDIA/Intel físicas ni anti-cheat.
- NTSync (`ntsync-autoload`) depende de que el kernel exponga el módulo;
  no se asume disponible en todo kernel.
- Las versiones son una foto del 2026-12-17; Arch es rolling y pueden cambiar
  antes de cualquier instalación real.
