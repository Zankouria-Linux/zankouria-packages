# Zankouria Linux — Hardware base: compatibilidad, microcódigo, firmware y servicios

Estado: documentación técnica del paquete `zankouria-base`, revisada en diciembre de 2026.
Fuentes primarias: API oficial de paquetes de Arch Linux (`https://archlinux.org/packages/.../json/`),
paquetes oficiales de `archive.archlinux.org` (WHENCE y licencias), ArchWiki
(`Microcode`, `NetworkManager`, `Bluetooth`) y código de Archinstall 4.5. Las versiones,
tamaños y licencias de las tablas son una referencia fechada en diciembre de 2026, no un
snapshot vivo: deben contrastarse con la API de Arch antes de usarse como verdad actual.
Los datos históricos de verificación no se versionan en este repositorio.

> Alcance honesto: esta matriz documenta **qué firmware y paquetes oficiales existen** y qué
> stack se instala por defecto. No es una garantía de que todo adaptador funcione: el soporte
> real depende del modelo exacto, del módulo del kernel, de la revisión de hardware y del
> firmware cargado. No se afirma compatibilidad universal ni se incluyen drivers GPU propietarios.

## 1. Paquetes y decisión de arquitectura

`zankouria-base` es un paquete `arch=('any')` (solo metadatos, documentación y helpers; sin
binarios propios) que representa la identidad de Zankouria Linux y declara como dependencias
los componentes esenciales de hardware base para una instalación de escritorio KDE Plasma:

| Dependencia directa | Repo / arch | Versión de referencia (dic-2026) | Licencia Arch | Tamaño instalado | Rol |
|---|---|---|---:|---:|---|
| `networkmanager` | extra / x86_64 | 1.58.1-3 | GPL-2.0-or-later, LGPL-2.1-or-later | 18,973,568 B | Gestor de red de escritorio; depende de `wpa_supplicant` |
| `wpa_supplicant` | core / x86_64 | 2:2.12-2 | BSD-3-Clause | 8,673,937 B | Backend Wi-Fi WPA/WPA2/WPA3 usado por NetworkManager |
| `bluez` | extra / x86_64 | 5.88-1 | GPL-2.0-only | 1,896,804 B | Stack Bluetooth y `bluetooth.service` |
| `bluez-utils` | extra / x86_64 | 5.88-1 | GPL-2.0-only | 3,970,846 B | Utilidades (`bluetoothctl`, `btmgmt`, `btmon`, ...); `provides=('bluez-plugins')` |
| `plasma-nm` | extra / x86_64 | 6.8.4-1 | GPL-2.0-or-later | 14,936,691 B | Applet KDE Plasma para NetworkManager |
| `bluedevil` | extra / x86_64 | 1:6.8.4-1 | GPL-2.0-or-later | 2,849,607 B | Integración Bluetooth de KDE Plasma |
| `linux-firmware` | core / any | 20261124-1 | CC0-1.0 (meta) | 0 B | Meta del conjunto por defecto de firmware (ver §3) |

Opcionales declarados en `optdepends` (no se instalan automáticamente): `zankouria-cli`
(diagnóstico), `bluez-obex` (transferencia de archivos OBEX; requiere habilitar `obex.service`
de usuario aparte), `modemmanager` (módems móviles; requiere `ModemManager.service`),
`linux-firmware-qcom`, `linux-firmware-marvell`, `linux-firmware-liquidio`,
`linux-firmware-mellanox`, `linux-firmware-nfp` y `linux-firmware-qlogic` (firmware fuera del
set por defecto). `linux-firmware` es un meta paquete `arch=any`; el precedente Arch
`plasma-meta` también es `arch=any` con dependencias `x86_64`.

Decisiones explícitas:

- **No se instala `iwd`**: el backend Wi-Fi es `wpa_supplicant` (el que NetworkManager usa por
  defecto). Instalar `iwd` sin configurarlo no aporta y configurar dos backends a la vez es un
  error. `iwd.service` no se habilita.
- **No se instalan drivers GPU propietarios** (`nvidia-utils`, `nvidia-open*`, `catalyst`,
  stacks ROCm/CUDA) ni perfiles GPU. `linux-firmware-nvidia`/`linux-firmware-amdgpu` son solo
  firmware para los drivers libres del kernel (`nouveau`, `amdgpu`), no drivers propietarios.
- **No se instalan ambos microcódigos**: `intel-ucode` y `amd-ucode` no son dependencias
  estáticas; se elige uno según CPU y se omite en invitados virtualizados (§2).
- **No se envían configuraciones que pisen defaults** de NetworkManager, wpa_supplicant,
  BlueZ o mkinitcpio; no hay `backup=()` nuevo ni scripts que habiliten servicios.
- El `install` script sigue encargándose solo de `/etc/os-release` (no usa `systemctl`).

## 2. Microcódigo Intel / AMD

Paquetes oficiales (referencia dic-2026):

| Paquete | Repo / arch | Versión | Licencia Arch | Tamaño instalado | Uso |
|---|---|---|---:|---:|---|
| `intel-ucode` | extra / any | 20261110-1 | `custom` (LICENSE propietaria Intel) | 35,992,205 B | CPUs Intel (`GenuineIntel`) en hardware real |
| `amd-ucode` | core / any | 20261124-1 | `LicenseRef-amd-ucode` | 617,403 B | CPUs AMD (`AuthenticAMD`) en hardware real |

Contenido: `intel-ucode` aporta `/usr/lib/firmware/intel-ucode/06-XX-YY` y
`/boot/intel-ucode.img`; `amd-ucode` aporta `/usr/lib/firmware/amd-ucode/microcode_amd*.bin` y
`/boot/amd-ucode.img` (ambos con su archivo de licencia en `/usr/share/licenses/`).

Regla de selección (implementada en `/usr/lib/zankouria/hardware/ucode-select`):

| Entorno detectado | Salida | Paquete a instalar |
|---|---|---|
| Bare metal, `vendor_id = GenuineIntel` | `intel-ucode` | `intel-ucode` |
| Bare metal, `vendor_id = AuthenticAMD` | `amd-ucode` | `amd-ucode` |
| Invitado virtualizado (QEMU/KVM, VirtualBox, VMware, Xen, Hyper-V, ...; también contenedor) | `none` | ninguno |
| CPU no Intel/AMD o `vendor_id` desconocido | `none` | ninguno |
| `/proc/cpuinfo` ilegible | error exit 2 | no continuar ni instalar ambos |

Detección:
- CPU: `vendor_id` en `/proc/cpuinfo` (equivalente a `lscpu`/`CPU vendor ID`; no se usa
  `uname -m`).
- Virtualización: `systemd-detect-virt` (salida distinta de `none` ⇒ invitado); si no está
  disponible o no devuelve valor, se revisa el flag `hypervisor` en `/proc/cpuinfo` y luego
  DMI (`/sys/class/dmi/id/{sys_vendor,product_name,bios_vendor,board_name}` o
  `/sys/devices/virtual/dmi/id/`). **En un invitado el microcódigo corresponde al host, no al
  guest**: no se instala ninguno de los dos paquetes en el destino.
- Instaladores (Archinstall 4.5 y Calamares): deben instalar como máximo el paquete devuelto
  por el helper/lógica equivalente. Archinstall 4.5 ya omite microcódigo si
  `SysInfo.is_vm()` y usa `vendor.get_ucode().stem`; no añadir ambos a listas fijas.
  En QEMU lo esperado es ausencia de `intel-ucode`/`amd-ucode` en el invitado.

### initramfs y bootloader con mkinitcpio 42.2-1 (referencia dic-2026)

- El paquete oficial `mkinitcpio 42.2-1` incluye el hook `microcode`
  (`/usr/lib/initcpio/install/microcode`). Su `/etc/mkinitcpio.conf` por defecto trae
  `HOOKS=(base systemd autodetect microcode modconf kms keyboard sd-vconsole block filesystems fsck)`.
- Con `autodetect` antes de `microcode`, el hook añade al CPIO temprano solo el microcódigo de
  la CPU local (`/kernel/x86/microcode/GenuineIntel.bin` o `AuthenticAMD.bin`), leyendo
  `/usr/lib/firmware/{intel,amd}-ucode/` y usando `/boot/*-ucode.img` solo como fallback.
  Se antepone al initramfs combinado `initramfs-linux.img`/fallback.
- Por eso, con initramfs combinado **no hace falta** una entrada `initrd /boot/intel-ucode.img`
  o `/boot/amd-ucode.img` en systemd-boot/GRUB/EFISTUB/UKI; el bootloader solo carga el
  initramfs combinado. Las opciones `--microcode`, `ALL_microcode` y `microcode:` de presets
  están deprecadas en mkinitcpio 42.2 (emiten warning).
- Contrato para instaladores: preservar el hook `microcode` en `HOOKS` (después de
  `autodetect` si existe) sin sobrescribir otros hooks; ejecutar `mkinitcpio -P` dentro del
  chroot destino después de instalar kernel y microcódigo (Archinstall ya lo hace; Calamares
  debe hacerlo con su módulo de initramfs o script). Verificación:
  `lsinitcpio --early /boot/initramfs-linux.img | grep kernel/x86/microcode/` o
  `/usr/lib/zankouria/hardware/mkinitcpio-check /etc/mkinitcpio.conf`.
- Verificación real de actualización en hardware: `dmesg | grep -i microcode` y
  `/sys/devices/system/cpu/cpu0/microcode/version` (comparar con versión de la BIOS/paquete);
  en QEMU no aplica porque el guest no carga microcódigo.

## 3. Firmware: paquetes oficiales, fabricantes y límites

`linux-firmware 20261124-1` (core/any) es un meta paquete sin archivos propios; depende del
conjunto por defecto: `linux-firmware-amd`, `-amdgpu`, `-atheros`, `-broadcom`, `-cirrus`,
`-intel`, `-mediatek`, `-nvidia`, `-other`, `-radeon`, `-realtek`, `-ti` (todos dependen de
`linux-firmware-whence`). Suma de tamaños instalados del set por defecto: **453,575,796 B
(~432.6 MiB)** según API. Los splits opcionales **no** entran por defecto (son `optdepends` de
`linux-firmware`): `linux-firmware-qcom` (210.8 MiB), `-marvell` (79.8 MiB), `-mellanox`
(101.6 MiB), `-nfp` (5.4 MiB), `-qlogic` (11.7 MiB), `-liquidio` (1.6 MiB).

| Split | Versión | Licencias Arch (API) | Installed size | Contenido principal verificado en lista de archivos | Estado |
|---|---|---|---:|---|---|
| `linux-firmware-intel` | 20261124-1 | Apache-2.0, GPL-2.0-only, LicenseRef-WHENCE, LicenseRef-intel | 157,755,591 B | `intel/iwlwifi/*` (420; Wi-Fi), `intel/ibt-*` (125; Bluetooth), `i915/*` (130), `xe/*` (14), audio AVS/SST, IPU cámara, ISH, VSC | Incluido (default) |
| `linux-firmware-amd` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-amd | 1,068,025 B | `amd/*` (SEV/PMF/audio), `amdnpu/*` (NPU), `amdtee/*` | Incluido |
| `linux-firmware-amdgpu` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-amdgpu, MIT | 30,935,364 B | `amdgpu/*` (743 archivos de GPU AMD libres) | Incluido |
| `linux-firmware-radeon` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-radeon | 2,411,545 B | `radeon/*` (247; GPU AMD antiguas) | Incluido |
| `linux-firmware-atheros` | 20261124-1 | GPL-2.0-only, LicenseRef-WHENCE, LicenseRef-atheros | 58,272,714 B | `ath10k` (51), `ath11k` (95), `ath12k` (19) Wi-Fi Qualcomm/Atheros; `ar3k` (35) Bluetooth; `qca` (188); `ath9k_htc` (2) | Incluido |
| `linux-firmware-broadcom` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-broadcom | 13,549,522 B | `brcm/brcmfmac*` (116 Wi-Fi), `brcm/*.hcd` (Bluetooth), `bnx2`/`bnx2x` (wired), `cypress/cyfmac*` (21) | Incluido |
| `linux-firmware-realtek` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-realtek | 9,089,067 B | `rtl_bt/*` (47; Bluetooth), `rtlwifi/*` (42), `rtw88/*` (12), `rtw89/*` (22) Wi-Fi, `rtl_nic/*` (42; Ethernet), `realtek/*` | Incluido |
| `linux-firmware-mediatek` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-mediatek | 38,791,694 B | `mediatek/mt76*` (Wi-Fi), `MT79xx` Wi-Fi/`BT_RAM_CODE` (MediaTek Wi-Fi 6/7 + BT), SoC `mt8*` | Incluido |
| `linux-firmware-nvidia` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-nvidia | 109,074,480 B | `nvidia/*` (GSP/GPU para `nouveau`, 507 archivos); **no** es driver propietario | Incluido |
| `linux-firmware-ti` | 20261124-1 | GPL-2.0-or-later, LicenseRef-WHENCE, LicenseRef-ti | 6,053,345 B | `ti*` (Texas Instruments; audio/connectividad) | Incluido |
| `linux-firmware-other` | 20261124-1 | LicenseRef-WHENCE | 22,503,211 B | Otros fabricantes (3com, Lontium, etc.) | Incluido |
| `linux-firmware-cirrus` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-cirrus | 3,528,950 B | `cirrus/*` (audio) | Incluido |
| `linux-firmware-whence` | 20261124-1 | LicenseRef-WHENCE | 542,288 B | `WHENCE` con origen/licencias | Incluido (dependencia) |
| `linux-firmware-qcom` | 20261124-1 | BSD-3-Clause, LicenseRef-WHENCE, LicenseRef-qcom | 220,992,864 B | `qcom/*` (SoCs Qualcomm; muchos son ARM/portátiles) | **Opcional**, no instalado |
| `linux-firmware-marvell` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-marvell | 83,695,132 B | `libertas/*`, etc. | **Opcional** |
| `linux-firmware-liquidio` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-liquidio | 1,660,105 B | `liquidio/*` (servidores Cavium) | **Opcional** |
| `linux-firmware-mellanox` | 20261124-1 | LicenseRef-WHENCE | 106,558,158 B | `mellanox/*` (switches/adaptadores) | **Opcional** |
| `linux-firmware-nfp` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-netronome | 5,685,073 B | `netronome/*` | **Opcional** |
| `linux-firmware-qlogic` | 20261124-1 | LicenseRef-WHENCE, LicenseRef-qlogic | 12,271,905 B | QLogic | **Opcional** |

Matriz por fabricante de conectividad (basada en nombres reales de las listas de archivos; no
implica que cada modelo concreto tenga soporte de kernel o de firmware):

| Fabricante | Wi-Fi (kernel en árbol) | Bluetooth | Otros | Paquete |
|---|---|---|---|---|
| Intel | `iwlwifi` (muchas generaciones) | `btintel`/`btusb` con `ibt-*` | GPU `i915`/`xe`, audio, cámara IPU, ISH, VSC | `linux-firmware-intel` |
| AMD | — (sin Wi-Fi propio en firmware) | — | GPU `amdgpu`/`radeon`, NPU, SEV/PMF, audio | `linux-firmware-amd`, `-amdgpu`, `-radeon` |
| Qualcomm / Atheros | `ath10k`, `ath11k`, `ath12k`, `ath9k_htc` | `ar3k` (Atheros), Qualcomm SoCs | `qca/*` | `linux-firmware-atheros`; SoCs en `-qcom` opcional |
| Broadcom / Cypress | `brcmfmac`, `cyfmac` | `brcm/*.hcd` (algunos adaptadores) | `bnx2`/`bnx2x` Ethernet | `linux-firmware-broadcom` |
| Realtek | `rtlwifi`, `rtw88`, `rtw89` | `rtl_bt` | `rtl_nic` Ethernet | `linux-firmware-realtek` |
| MediaTek / Ralink | `mt76`, `mt79xx` | `BT_RAM_CODE_MT79xx` | SoCs `mt8*` | `linux-firmware-mediatek` |
| NVIDIA | — | — | Firmware GPU para `nouveau` (GSP) | `linux-firmware-nvidia` |
| Texas Instruments | — | — | audio/otros | `linux-firmware-ti` |

Limitaciones y notas:
- Tener el firmware no basta: el adaptador debe tener driver en el kernel (`iwlwifi`,
  `ath11k`, `ath12k`, `brcmfmac`, `rtw89`, `mt76`, `btusb`, etc.), firmware compatible y el
  dispositivo presente. Algunos Broadcom antiguos solo funcionan con el driver propietario
  `broadcom-wl` (no incluido; no se instala automáticamente); algunos MediaTek/Realtek muy
  recientes pueden no estar soportados todavía o necesitar opciones de módulo. No hay garantía
  universal.
- `linux-firmware-qcom` cubre SoCs Qualcomm (a menudo ARM); en x86_64 no es esencial por
  defecto. Splits de servidores (`liquidio`, `mellanox`, `nfp`, `qlogic`) y `marvell` quedan
  opcionales.
- QEMU usa dispositivos virtuales (virtio-net/e1000, etc.) que no requieren firmware Wi-Fi ni
  Bluetooth físico; QEMU no prueba adaptadores reales ni carga de firmware de terceros.

## 4. Licencias y redistribución

- **Componentes de red/Bluetooth/KDE**: FOSS. `networkmanager` GPL-2.0-or-later/LGPL-2.1-or-later;
  `wpa_supplicant` BSD-3-Clause; `bluez`/`bluez-utils` GPL-2.0-only; `plasma-nm`/`bluedevil`
  GPL-2.0-or-later; `mkinitcpio` GPL-2.0-only.
- **Microcódigos**: NO son FOSS. `intel-ucode` usa licencia `custom` (LICENSE propio: permiso de
  redistribución en forma binaria sin modificar, conservar copyright/aviso, sin ingeniería
  inversa ni endoso); `amd-ucode` usa `LicenseRef-amd-ucode` (aviso AMD 2010-2025: permitido
  instalar/copiar/distribuir microcódigo binario conservando copyright y licencia; sin ingeniería
  inversa; restricciones de exportación EAR y de promoción/endoso). Se distribuyen como
  dependencias desde repos oficiales Arch, no dentro de este repo.
- **Firmware**: el meta `linux-firmware` tiene licencia de metadatos `CC0-1.0`, pero los paquetes
  de firmware son **Mixed/Propietarios** con licencias por fabricante: los campos Arch
  `LicenseRef-WHENCE`, `LicenseRef-intel`, `LicenseRef-amd`, `LicenseRef-atheros`,
  `LicenseRef-broadcom`, `LicenseRef-mediatek`, `LicenseRef-realtek`, `LicenseRef-nvidia`, etc.
  `WHENCE` contiene 237 entradas `Licence:` y 262 menciones `Redistributable`; también hay
  entradas GPL/dual (p. ej. `ath9k_htc` GPL, `brcmfmac` GPLv2/cypress). Los textos completos
  están en `/usr/share/licenses/linux-firmware-*/` y `/usr/share/licenses/linux-firmware-whence/WHENCE`
  (incluidos los splits instalados). Condiciones típicas: redistribución binaria permitida solo
  con aviso de copyright/licencia y sin modificación; algunas licencias de firmware restringen
  ingeniería inversa o uso promocional. Un redistribuidor debe conservar `WHENCE` y los
  archivos de licencia del fabricante; no debe presentarse todo el firmware como FOSS.
- **Clasificación de licencia para catálogo/perfiles**: los paquetes de firmware/microcódigo no
  son FOSS; requerirían clasificación `Mixed`/`Proprietary` (según su campo real) y
  consentimiento explícito si se ofrecieran como instalación opcional. `zankouria-base` no
  incluye logos/arte de terceros ni binarios propietarios en este repositorio.

## 5. Wi-Fi / Bluetooth y servicios

- **Red**: `NetworkManager.service` + backend `wpa_supplicant` (D-Bus). `plasma-nm` es la UI
  KDE. No instalar ni habilitar `iwd`; no habilitar `wpa_supplicant.service` (NetworkManager
  lo gestiona por D-Bus), `systemd-networkd.service` ni `dhcpcd.service` para no tener dos
  gestores de red. `NetworkManager.service` trae en su `[Install]` upstream
  `Also=NetworkManager-dispatcher.service` y `Also=NetworkManager-wait-online.service`; al
  ejecutar `systemctl enable NetworkManager.service` systemd puede crear también esos enlaces
  (comportamiento upstream, no un conflicto). La unidad `NetworkManager-wait-online.service`
  tiene `WantedBy=network-online.target`, por lo que no se activa salvo que ese target se
  solicite.
- **Bluetooth**: `bluez` provee `/usr/lib/systemd/system/bluetooth.service`; `bluez-utils`
  provee `bluetoothctl`, `btmgmt`, `btmon`, etc.; `bluedevil` es la UI KDE. No habilitar
  `obex.service`/`bluetooth.target`/`mpris-proxy` manualmente; `bluez-obex` es opcional.
- **Habilitación en destino**: solo `enable` (nunca `start`) dentro del chroot destino, sin
  asumir systemd corriendo en el live:
  ```sh
  arch-chroot /mnt systemctl enable NetworkManager.service bluetooth.service
  # verificación offline:
  arch-chroot /mnt systemctl is-enabled NetworkManager.service bluetooth.service
  # esperado: enabled / enabled
  ```
  Alternativa desde live si se soporta: `systemctl --root=/mnt enable ...`. Archinstall:
  añadir `NetworkManager.service` y `bluetooth.service` a la lista `services` del preset/config
  (junto a `NetworkManager.service` que ya configura para red). Calamares: módulo de servicios
  o script chroot. El paquete `zankouria-base` no crea symlinks de enable ni llama a
  `systemctl`; así no rompe chroots ni sobrescribe decisiones del instalador.
- En VM (QEMU) `NetworkManager.service` y `bluetooth.service` pueden habilitarse igualmente;
  `bluetooth.service` tiene `ConditionPathIsDirectory=/sys/class/bluetooth` y puede quedar
  inactivo sin adaptador, lo cual es normal. No es fallo de instalación.

## 6. Validación: qué está cubierto y qué no

Cubierto por metadatos y pruebas automatizadas del paquete:
- Metadatos de Arch API (versiones, licencias, tamaños, dependencias, arch) consultados como
  referencia histórica en diciembre de 2026 para los paquetes citados; deben revalidarse contra
  la API actual antes de tomar versiones como vigentes.
- Resolución de dependencias con `pacman` en contenedor Arch desechable (`-Sp`/consulta) y
  `makepkg --printsrcinfo` / build del paquete en entorno limpio; `sha256sums` verificados.
- Helpers `ucode-select` (fixtures Intel/AMD bare metal, QEMU/KVM, DMI/hypervisor, cpuinfo
  ilegible) y `mkinitcpio-check` (HOOKS con/sin microcode) con tests automatizados.
- Contrato de initramfs contrastado con el contenido de `mkinitcpio 42.2-1` y Archinstall 4.5;
  contenido de unidades systemd de `networkmanager`, `wpa_supplicant` y `bluez`.
- Pruebas de contrato del PKGBUILD/.SRCINFO y documentación.

No validado aquí (requiere hardware real y prueba funcional autorizada):
- Carga real de firmware Wi-Fi/Bluetooth, asociación WPA2/WPA3, emparejamiento/A2DP en
  adaptadores concretos Intel/AMD/Realtek/Broadcom/Qualcomm/MediaTek.
- Aplicación efectiva de microcódigo en bare metal (`dmesg`/`/sys/.../microcode/version`) y
  arranque con initramfs combinado en hardware real; QEMU no prueba microcódigo de host.
- Validación end-to-end de instaladores en QEMU/BIOS/UEFI y en hardware físico: este paquete
  solo aporta contrato, dependencias y helpers; no acredita una instalación completa.
- GPU propietarias/NVIDIA/ROCm/CUDA y perfiles especializados: fuera de alcance, no se instalan.
