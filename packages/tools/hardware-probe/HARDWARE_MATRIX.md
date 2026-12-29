# Matriz de compatibilidad — hardware-probe

Documentación técnica de la sonda de solo lectura `hardware-probe --json` (PR #31 fusionada
en packages main `deec668d…`). Los datos de host concretos no se versionan como verdad actual:
para conocer el estado de una máquina hay que ejecutar la sonda en ese sistema y sanitizar la
salida antes de compartirla. Los fixtures reproducibles están en
`tests/ci/fixtures/hardware-probe/` y las pruebas en `tests/ci/test_hardware_probe.py`.

> Alcance honesto: la sonda es solo lectura. **Detectado no es validado funcionalmente.**
> Un dispositivo con driver vinculado y firmware visible sigue teniendo pendiente la prueba
> funcional (asociación Wi-Fi, emparejamiento/A2DP Bluetooth, render/cómputo GPU,
> actualización efectiva de microcódigo). Los fixtures y QEMU validan el parser/lógica de la
> herramienta, no hardware físico. Una ejecución en un host CachyOS/Linux real no es una ISO
> Zankouria instalada y no certifica la ISO ni cada perfil.

Estado de validación del producto: en el ciclo post-fusión no se generó ISO nueva (build
bloqueado fail-closed INC-04-01..04) ni se ejecutó QEMU post-fusión (BLOCKED); la evidencia
QEMU 4/4 experimental existente pertenece al ciclo previo sobre una ISO no pública. La
validación funcional en hardware físico es acotada y no está acreditada por esta matriz.

## Leyenda de estados

| Estado | Significado |
|---|---|
| `detectado` | Dispositivo/interfaz/atributo observado en sysfs/proc/lspci/lsusb; no implica funcionamiento |
| `validado (observación)` | Una comprobación de solo lectura concreta tuvo éxito (p. ej. revisión de microcódigo legible, enumeración Vulkan, servicio systemd activo, `Powered: yes`); no es validación funcional completa |
| `pendiente` | Falta prueba funcional, driver, servicio o comparación; también bloqueo rfkill |
| `no disponible` | Ausente, no legible o comando no disponible |
| `validado en fixture/QEMU` | Lógica de la sonda probada con fixture/QEMU; **no** es hardware físico |

## Matriz por familia/fabricante (lógica, fixtures y pendiente físico)

### CPU y microcódigo

| Identificador / familia | Fabricante | Driver/paquete esperado | Firmware | Estado | Prueba | Limitación |
|---|---|---|---|---|---|---|
| `GenuineIntel` (fixture Intel i7-1165G7, family 6 model 140, microcode `0xb4`) | Intel | `intel-ucode`, dir `/usr/lib/firmware/intel-ucode`, `/boot/intel-ucode.img` | Presente en fixture | `validado en fixture/QEMU` (detección y campos) | `test_intel_laptop...` | Hardware Intel físico no disponible en el fixture; no validación de aplicación de microcódigo |
| `AuthenticAMD` (fixture AMD + observación histórica de host) | AMD | `amd-ucode`, dir `/usr/lib/firmware/amd-ucode`, `/boot/amd-ucode.img` | Presente en fixture | Fixture `validado`; observación histórica no se toma como estado actual | `test_amd...`; `hardware-probe --json` | Actualización efectiva vs última versión/BIOS pendiente; la matriz no fija revisión de microcódigo de un host concreto |
| CPU desconocida `CentaurHauls` | Otro | Ninguno (no asumir Intel/AMD) | N/A | `validado en fixture` (no asume paquete) | `test_unknown_cpu...` | Sin hardware real; no se instala microcódigo |
| Invitado QEMU/KVM (`hypervisor` flag, DMI QEMU) | Genérico | Ninguno en invitado | Microcódigo del host | `validado en QEMU/fixture` (`microcode_applicable=false`) | `test_qemu_guest...` | QEMU no prueba microcódigo del host ni hardware físico; no se ejecutó ISO QEMU para esta matriz |

### GPU / Vulkan

| Identificador / familia | Fabricante | Driver | Firmware | Paquetes esperados | Estado | Prueba | Limitación |
|---|---|---|---|---|---|---|---|
| AMD genérica / RDNA4 (fixtures y docs) | AMD | `amdgpu`/`radeon` | `linux-firmware-amdgpu`/`-radeon` | Mesa RADV/radeonsi; ROCm no incluido por defecto | Fixture `validado`; observación física depende de la máquina | Fixture AMD; docs `GPU_SUPPORT.md` | Render/juego/ROCm/CUDA y cargas reales pendientes; no inferir por paquete; firmware GPU puede no ser visible sin root |
| Intel Iris Xe `8086:9a49` (fixture) | Intel | `i915` (familia `xe` también contemplada) | Dir `i915`; `linux-firmware-intel` | `mesa`, `vulkan-intel` | `validado en fixture` (detección/Vulkan ANV); hardware Intel físico `pendiente` | `test_intel_laptop...` | oneAPI/XPU no validado; hardware físico no disponible en el fixture |
| NVIDIA RTX 4090 `10de:2684` con driver `nvidia` (fixture) | NVIDIA | `nvidia` (propietario) | Dir `nvidia`; `linux-firmware-nvidia` (GSP para nouveau; no driver propietario) | `nvidia-utils`, `nvidia`, `vulkan-tools`; requieren consentimiento explícito | `validado en fixture` (detección driver/Vulkan); hardware NVIDIA físico `pendiente` | `test_nvidia_desktop...` | No se instalan drivers propietarios automáticamente; sin prueba física NVIDIA ni CUDA |
| NVIDIA `10de:2684` sin driver (fixture `nvidia_pending`) | NVIDIA | Ninguno | `linux-firmware` instalado no se toma como carga | N/A | `validado en fixture`: GPU `pending`, Vulkan no disponible, `loaded_visible=false` | `test_nvidia_pending...` | Demuestra que firmware instalado no implica carga/función |
| Virtio GPU `1af4:1050` (QEMU) | Red Hat (virtio) | `virtio-pci`/`virtio_gpu` | No aplica | N/A | `validado en QEMU/fixture` | `test_qemu_guest...` | GPU virtual; no valida GPU física ni render de hardware |

### Wi-Fi, rfkill y NetworkManager

| Identificador / familia | Fabricante | Driver | Firmware | Paquetes | Estado | Prueba | Limitación |
|---|---|---|---|---|---|---|---|
| Intel AX201 `8086:a0f0` (fixture) | Intel | `iwlwifi` | `intel/iwlwifi`; firmware vía ethtool | `linux-firmware-intel`, NetworkManager activo | `validado en fixture` (interfaz `connected`, rfkill libre) | `test_intel_laptop...` | Hardware físico no disponible en el fixture |
| Realtek RTL8852BE `10ec:b852` (fixture) | Realtek | `rtw89_8852be` | Dir `rtw89`; `linux-firmware-realtek` | `linux-firmware-realtek` | `validado en fixture` | `test_realtek_mediatek_broadcom...` | Hardware físico no disponible; modelos antiguos/`rtl8xxxu` pueden variar |
| MediaTek MT7922 `14c3:7922` (fixture) | MediaTek | `mt7921e` | Dir `mediatek`; `linux-firmware-mediatek` | `linux-firmware-mediatek` | `validado en fixture` | `test_realtek_mediatek_broadcom...` | Hardware físico no disponible; modelos muy recientes pueden requerir kernel/firmware más nuevo |
| Broadcom BCM4360 `14e4:43a0` (fixture) | Broadcom | `brcmfmac` | Dir `brcm`; `linux-firmware-broadcom` | `linux-firmware-broadcom` | `validado en fixture` | `test_realtek_mediatek_broadcom...` | Algunos Broadcom antiguos solo con `broadcom-wl` (no incluido; no automático); no validado físicamente |
| Qualcomm/Atheros (`ath10k`/`ath11k`/`ath12k`/`ath9k_htc`) | Qualcomm/Atheros | Prefijo `ath*` | `linux-firmware-atheros` | `linux-firmware-atheros` | Lógica de hint `validado` por tabla; sin fixture dedicado de dispositivo | Código `FIRMWARE_HINTS`/`FIRMWARE_PREFIX_HINTS`; docs base | Hardware físico no disponible; Wi-Fi 6/7 puede necesitar firmware/kernel reciente |
| Sin Wi-Fi (QEMU/minimal/NVIDIA fixtures) | — | — | — | — | `no disponible` | `test_qemu_guest...`, `test_nvidia_desktop...`, `test_minimal_absent...` | Ausencia esperada en VM/minimal; no es fallo de instalación |

### Bluetooth / BlueZ

| Identificador / familia | Fabricante | Driver | Firmware | Paquetes | Estado | Prueba | Limitación |
|---|---|---|---|---|---|---|---|
| Intel AX201 USB `8087:0026` (fixture con `bluetooth.service` inactivo) | Intel | `btusb` | Dir `intel` | `bluez`, `bluez-utils` | `validado en fixture`: controlador `pending` por servicio inactivo; `bluetoothctl show` falla | `test_intel_laptop...` | Fixture demuestra que servicio inactivo no se inicia automáticamente |
| Realtek `0bda:8771` (fixture) | Realtek | `btusb` | Dir `rtl_bt`; `linux-firmware-realtek` | `linux-firmware-realtek` | `validado en fixture` (USB BT detectado; sin controlador HCI -> `pending`) | `test_realtek_mediatek_broadcom...` | Hardware físico no disponible |
| MediaTek `0e8d:0608` (fixture) | MediaTek | `btusb` | Dir `mediatek`; `linux-firmware-mediatek` | `linux-firmware-mediatek` | `validado en fixture` | `test_realtek_mediatek_broadcom...` | Hardware físico no disponible |
| Broadcom `0a5c:21e8` (fixture) | Broadcom | `btusb` | Dir `brcm`; `linux-firmware-broadcom` | `linux-firmware-broadcom` | `validado en fixture` | `test_realtek_mediatek_broadcom...` | Hardware físico no disponible |
| Sin Bluetooth (QEMU/minimal/NVIDIA fixtures) | — | — | — | — | `no disponible` | `test_qemu_guest...`, `test_minimal_absent...` | En VM `bluetooth.service` puede quedar inactivo por `ConditionPathIsDirectory=/sys/class/bluetooth`; normal |

### Firmware, servicios y sistema

| Elemento | Estado | Evidencia/Prueba | Limitación |
|---|---|---|---|
| `linux-firmware` meta y splits por fabricante | `detectado` por paquetes/directorios; carga solo si `firmware.loaded_visible=true` | `hardware-probe --json`; `test_firmware_package_present...` | Paquete/dir no prueba carga ni función; splits opcionales `qcom/marvell/liquidio/mellanox/nfp/qlogic` no entran por defecto |
| Firmware cargado/versiones | Depende de fuentes legibles (`ethtool`, `dmesg`, debugfs); puede no ser visible sin root | `hardware-probe --json`; `firmware.ethtool`; `dmesg` | `dmesg`/debugfs pueden requerir root; sin evidencia se informa `loaded_visible=false` |
| NetworkManager / wpa_supplicant / iwd | Se observa el estado real de la máquina; no se modifica | `hardware-probe --json`; systemctl | No se modifican servicios ni configuración; la presencia de `iwd` no implica uso |
| BlueZ / `bluetooth.service` | Se observa versión/servicio/controlador; no se cambia `power` | `hardware-probe --json`; bluetoothctl | Emparejamiento/A2DP/OBEX no probados; `obex.service` no habilitado |
| rfkill | Se lee `/sys/class/rfkill`; no se desbloquea | `/sys/class/rfkill`; `hardware-probe --json` | Bloqueo Wi-Fi se reporta como limitación/estado pendiente |
| Virtualización | `systemd-detect-virt` / flag hypervisor / DMI | `hardware-probe --json`; `test_qemu_guest...` | En invitado no se validan hardware/firmware/microcódigo del host |
| Ausencias/comandos faltantes | `minimal_absent` y `realtek...` sin systemctl/dmesg/ethtool/vulkaninfo/bluetoothctl | `test_minimal_absent...`; `test_realtek...`; CLI `--no-commands` | La herramienta tolera todo ausente y devuelve exit 0 con `unavailable`/limitaciones |

## Privacidad y semántica de la salida

- La sonda redacta direcciones MAC en textos libres (`redaction`), pero **no** redacta todos
  los identificadores potencialmente sensibles: `bluetooth.bluez.controller_show.Name` y
  `.Alias` pueden contener el hostname o un alias local, y `system.hostname` puede estar
  presente. Sanitizar esos campos antes de compartir un JSON fuera del equipo.
- `firmware.loaded_visible` es un agregado: puede ser `true` si alguna fuente (p. ej. Wi-Fi
  vía `ethtool`) reporta evidencia de carga aunque GPU o Bluetooth tengan `loaded_visible` en
  `null`/`false`. Para conclusiones por dispositivo, revisar el campo de firmware de cada
  dispositivo y `limitations`, no solo el agregado.
- `firmware.loaded_visible`/`loaded_verified` solo acreditan que se leyó evidencia de carga;
  no validan funcionamiento. `gpu.vulkan.available` solo indica enumeración de dispositivos.
- No se ejecutan cambios de configuración, servicios, drivers, rfkill, `pacman` ni red; la
  salida es un diagnóstico de solo lectura.

## Recomendaciones para hardware real y compatibilidad GPU

1. **No inferir soporte por paquetes.** `linux-firmware*`, `intel-ucode`/`amd-ucode`, `mesa`
   o `vulkan-*` instalados no demuestran carga de firmware ni funcionamiento. Exigir en
   diagnósticos: dispositivo presente, driver vinculado, firmware cargado visible (cuando la
   fuente lo permita) y prueba funcional autorizada.
2. **Microcódigo**: en bare metal instalar solo el paquete correspondiente (`intel-ucode` o
   `amd-ucode`) según CPU, nunca ambos por defecto; en invitados virtualizados no instalar
   (el microcódigo pertenece al host). Verificar tras reinicio en hardware real con
   `/sys/devices/system/cpu/cpu0/microcode/version` y `dmesg | grep -i microcode`, comparando
   con BIOS/paquete; la sonda solo reporta la revisión visible.
3. **AMD GPU**: `amdgpu` + Mesa (`radeonsi`/RADV) es el stack FOSS base. La enumeración
   Vulkan no demuestra render/juego ni ROCm/HIP; no instalar ROCm/CUDA automáticamente ni
   declarar compatibilidad de frameworks por paquete.
4. **NVIDIA GPU**: `nouveau` es FOSS; `nvidia`/`nvidia-open`/`nvidia-utils` son
   Mixed/Proprietary y requieren consentimiento explícito y add-on separado. El fixture con
   driver `nvidia` solo valida detección/enumeración Vulkan del parser; hardware NVIDIA
   físico y CUDA quedan pendientes. `linux-firmware-nvidia` es firmware GSP para `nouveau`,
   no un driver propietario.
5. **Intel GPU**: `i915`/`xe` + Mesa (`iris`/`anv`) FOSS; `linux-firmware-intel`. Fixture
   Intel valida detección y Vulkan ANV; hardware físico Intel y oneAPI/SYCL/XPU pendientes.
   GPUs híbridas: no asumir selección automática; documentar PRIME/offload y probar en
   hardware real.
6. **Wi-Fi**: verificar `rfkill` (soft/hard), driver (`iwlwifi`, `ath*`, `brcmfmac`,
   `rtw88/89`, `mt76`), firmware cargado visible (`ethtool -i`) y NetworkManager activo con
   backend `wpa_supplicant`. No desbloquear rfkill ni asociar red en diagnóstico. Broadcom
   antiguos pueden requerir `broadcom-wl` (no automático); MediaTek/Realtek recientes pueden
   necesitar kernel/firmware actualizado. Probar asociación WPA2/WPA3 solo con red y
   hardware autorizados.
7. **Bluetooth**: verificar `bluetooth.service` activo/habilitado, `hci*`/driver `btusb`,
   BlueZ (`bluetoothctl --version`) y `Powered`; emparejamiento/A2DP/OBEX requieren prueba
   funcional autorizada. No habilitar `obex.service` ni iniciar servicios automáticamente; en
   VM sin adaptador el servicio puede quedar inactivo por condición de systemd (normal).
8. **Servicios de red**: mantener un solo gestor (NetworkManager) y backend
   (`wpa_supplicant`); no habilitar `iwd.service` ni `wpa_supplicant.service` en paralelo.
   No confundir presencia del paquete `iwd` con su uso.
9. **Firmware/licencias**: `linux-firmware` meta y splits son Mixed/Propietarios según
   fabricante (ver `HARDWARE_COMPATIBILITY.md`); redistribuir solo desde Arch, conservar
   `WHENCE`/licencias; microcódigos no son FOSS. No presentar el set como FOSS-only.
10. **Diagnóstico integrado**: usar `hardware-probe --json` como fuente de verdad de
    observaciones y estados; el doctor/CLI no debe convertir `firmware_dir_present`
    ni paquetes en OK funcional.

## Integración y límites documentales

- `hardware-probe` es una herramienta independiente: no modifica el doctor/CLI de
  `zankouria-cli` ni el catálogo de perfiles. Su salida JSON (`schema_version: 1`) y sus
  estados (`detected`, `pending`, `unavailable`) no implican validación funcional.
- La documentación de producto de linux (`GPU_SUPPORT.md`, `FOSS_POLICY.md`) y de
  `zankouria-base` (`HARDWARE_COMPATIBILITY.md`) describe la detección disponible y las
  limitaciones de firmware/microcódigo; cualquier afirmación de soporte funcional exige
  prueba real en hardware autorizado.
- `bluetooth.service` puede quedar inactivo en VM por
  `ConditionPathIsDirectory=/sys/class/bluetooth`, comportamiento normal de systemd.
- Esta matriz no acredita soporte de un dispositivo concreto ni sustituye la prueba funcional
  en hardware físico (Wi-Fi asociado, Bluetooth emparejado, render/cómputo GPU, microcódigo
  aplicado); esa validación queda pendiente.

## Reproducción y tests

```sh
# Sonda en host (solo lectura, sin root)
hardware-probe --json
hardware-probe --no-commands --json

# Tests de fixtures/ausencias/comandos faltantes/allowlist/PKGBUILD
python3 -m unittest tests/ci/test_hardware_probe.py -v
```

La sonda se ejecuta sin root, sin red y sin cambios de configuración. Los fixtures y pruebas
reproducibles están en `tests/ci/fixtures/hardware-probe/` y `tests/ci/test_hardware_probe.py`.
Los resultados de ejecuciones concretas en un host no se versionan como estado actual.
