# Licencias y redistribución

Clasificación usada por el contrato (`license_class`): **FOSS**, **Mixed**,
**Proprietary**, **Unknown**. `Unknown` se rechaza siempre y no aparece en
`profile.yaml` ni en el catálogo verificado. El cierre Mixed/Proprietary
sigue la política de Agent 1: una dependencia obligatoria no libre convierte
el conjunto en Mixed (p. ej. `nvidia-open` depende de `nvidia-utils`).

## Resumen del perfil (`profile.yaml`, 25 paquetes)

`subprofiles.yaml` reutiliza exactamente estos 25 paquetes del catálogo
central (no añade licencias ni paquetes nuevos): `gaming-base` y `tools` son
FOSS 64-bit; `compat-64` FOSS 64-bit; `compat-32` FOSS `multilib`;
`gpu-amd`/`gpu-intel`/`gpu-nvidia` FOSS Mesa/Vulkan; `steam` es el único
Proprietary (`LicenseRef-steam-subscriber-agreement`) y exige consentimiento
explícito. Las propuestas oficiales pendientes y AUR revisado están en
`PENDING_CATALOG.md` y no forman parte del perfil activo.

- **FOSS** (24 paquetes):
  - Vulkan: `vulkan-icd-loader`, `vulkan-tools` (Apache-2.0).
  - Overlays/optimización: `mangohud` (MIT), `gamemode` (BSD-3-Clause),
    `goverlay` (GPL-3.0-or-later).
  - Compositor/lanzador: `gamescope` (BSD-2-Clause, BSD-3-Clause,
    `LicenseRef-Reshade`; el compilador de efectos ReShade incluido en su
    `LICENSE` tiene términos BSD-3), `lutris` (GPL-3.0-only).
  - Compatibilidad: `wine`, `wine-staging`, `winetricks`, `vkd3d`,
    `lib32-vkd3d` (LGPL-2.1-or-later); `wine-mono` (GPL-2.0-or-later,
    LGPL-2.1-only, MPL-1.1); `wine-gecko` (MPL-2.0).
  - Mesa/GPU FOSS: `mesa`, `lib32-mesa`, `vulkan-radeon`,
    `lib32-vulkan-radeon`, `vulkan-intel`, `lib32-vulkan-intel`,
    `vulkan-nouveau` (MIT AND BSD-3-Clause AND SGI-B-2.0).
- **Proprietary** en el manifiesto activo: solo `steam`
  (`LicenseRef-steam-subscriber-agreement`, términos de Valve). Requiere
  consentimiento explícito, es `optional` y no se redistribuye.
- **Mixed** en el manifiesto activo: ninguno.

## Clasificación de paquetes verificados fuera de `profile.yaml`

- **FOSS** (oficiales verificados localmente, pendientes de catálogo central
  o dependencias): `steam-devices` (MIT), `vulkan-mesa-layers` /
  `lib32-vulkan-mesa-layers` (MIT/BSD/SGI), `umu-launcher` (GPL-3.0-only),
  `antimicrox` (GPL-3.0-only), `sc-controller` (GPL-2.0-only),
  `intel-media-driver` (BSD-3-Clause/MIT), `libva-intel-driver` (MIT),
  `lib32-vulkan-nouveau` (MIT/BSD/SGI), `libva-nvidia-driver` (MIT, uso con
  stack NVIDIA), `xf86-video-amdgpu`/`xf86-video-intel`/
  `xf86-video-nouveau` (MIT), `ntsync-autoload` (0BSD), `egl-wayland` (MIT).
  `nvidia-prime` (0BSD) es FOSS propia pero depende de `nvidia-utils`
  propietario; no se declara.
- **Mixed** (catálogo central): `nvidia-open`, `nvidia-open-dkms`,
  `nvidia-open-lts` (licencia propia MIT AND GPL-2.0-only; cierre Mixed por
  dependencia obligatoria `nvidia-utils` propietario) y `nvidia-settings`
  (GPL-2.0-only; cierre Mixed por `nvidia-utils`).
- **Proprietary**: `nvidia-utils` (`LicenseRef-NVIDIA-Driver-License-Agreement`),
  `lib32-nvidia-utils` (`custom`, oficial verificado localmente, ausente del
  catálogo central).
- **AUR revisado (propuestas no admitidas)**: `heroic-games-launcher-bin`
  GPL-3.0-only; `protonup-qt` GPL-3.0-or-later; `proton-ge-custom-bin`
  BSD/LGPL/zlib/MIT/MPL/custom → **Mixed**; `dxvk-bin` zlib/libpng;
  `vkbasalt` zlib; `input-remapper` GPL-3.0-or-later; `xpadneo-dkms`
  GPL-2.0-only AND GPL-3.0-or-later; `xone-dkms` GPL-2.0-or-later pero
  depende de `xone-dongle-firmware` `LicenseRef-Microsoft` →
  **Mixed/Proprietary**; `dualsensectl` GPL-2.0-only; `game-devices-udev`
  MIT; `jstest-gtk-git` GPL-3.0-or-later; `python-inputs` BSD-3-Clause;
  `python-steam` MIT; `xone-dongle-firmware` `LicenseRef-Microsoft` →
  **Proprietary**.

## Evidencias de licencia primaria

- `steam`: API Arch `licenses: [LicenseRef-steam-subscriber-agreement]`;
  PKGBUILD oficial copia `steam_subscriber_agreement.txt`; upstream
  `repo.steampowered.com` con firmas GPG en el PKGBUILD.
- `gamescope`: API `BSD-2-Clause, BSD-3-Clause, LicenseRef-Reshade`;
  `LICENSE` upstream contiene BSD-2-Clause, OpenColorIO BSD-3-Clause y
  compilador de efectos ReShade con términos BSD-3.
- `mangohud`: MIT; `gamemode`: BSD-3-Clause; `lutris`: GPL-3.0-only;
  `goverlay`: GPL-3.0-or-later.
- `wine`/`wine-staging`/`winetricks`/`vkd3d`/`lib32-vkd3d`:
  LGPL-2.1-or-later; `wine-mono`: GPL-2.0-or-later, LGPL-2.1-only, MPL-1.1;
  `wine-gecko`: MPL-2.0.
- `vulkan-icd-loader`/`lib32-vulkan-icd-loader`/`vulkan-tools`: Apache-2.0.
- Mesa y drivers FOSS (`mesa`, `lib32-mesa`, `vulkan-radeon`,
  `lib32-vulkan-radeon`, `vulkan-intel`, `lib32-vulkan-intel`,
  `vulkan-nouveau`, `lib32-vulkan-nouveau`, `vulkan-mesa-layers`,
  `lib32-vulkan-mesa-layers`): MIT AND BSD-3-Clause AND SGI-B-2.0.
- `intel-media-driver`: BSD-3-Clause, MIT; `libva-intel-driver`: MIT.
- NVIDIA: `nvidia-utils` LicenseRef-NVIDIA-Driver-License-Agreement;
  `lib32-nvidia-utils` custom; `nvidia-open*` MIT AND GPL-2.0-only (propia);
  `nvidia-settings` GPL-2.0-only; `nvidia-prime` 0BSD;
  `libva-nvidia-driver` MIT; `egl-wayland` MIT.
- Upstream Proton: `LICENSE` y `LICENSE.proton` en
  `ValveSoftware/Proton` (BSD-3-Clause para el nivel superior y licencias
  FOSS por componente: Wine LGPL-2.1-or-later, DXVK zlib/libpng, VKD3D
  LGPL-2.1-or-later, etc.); su entrega mediante el cliente Steam sigue sujeta
  al Steam Subscriber Agreement.

## Redistribución y contenido de terceros

- Este repositorio solo contiene manifiestos y documentación; **no versiona
  binarios** de Steam, Proton, drivers NVIDIA, juegos ni contenido de
  terceros. Los paquetes se instalan desde los repositorios oficiales de
  Arch Linux bajo sus licencias y términos.
- Steam es propietario y no redistribuible; Proton/GE-Proton se descargan
  desde sus fuentes/Steam bajo sus términos. No se empaquetan juegos, ROMs,
  shaders de ReShade/vkBasalt ni redistribuibles de Microsoft.
- Winetricks, Lutris, Heroic, ProtonUp-Qt y umu-launcher pueden descargar
  componentes de terceros al ejecutarse; esos componentes quedan fuera del
  perfil y de este repositorio.
- Cualquier paquete `Mixed`/`Proprietary` futuro requiere justificación,
  warning y consentimiento explícito; `Unknown` se rechaza (fail-closed).
