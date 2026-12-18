# Matriz de compatibilidad y evidencia — hardware-probe

Fecha: 2026-12-17. Herramienta: `packages/tools/hardware-probe/hardware_probe.py`
(`hardware-probe --json`). Evidencia cruda: `agent-11-evidence/` del ciclo
`product-maturity-2026-12-17`.

> Alcance honesto: la sonda es solo lectura. **Detectado no es validado funcionalmente.**
> Un dispositivo con driver vinculado y firmware visible sigue teniendo pendiente la prueba
> funcional (asociación Wi-Fi, emparejamiento/A2DP Bluetooth, render/cómputo GPU,
> actualización efectiva de microcódigo). Los fixtures y QEMU validan el parser/lógica de la
> herramienta, no hardware físico. El host de evidencia es CachyOS bare metal (no una ISO
> Zankouria instalada); las versiones de paquetes del host pueden diferir de las de Arch
> upstream/Zankouria.

## Leyenda de estados

| Estado | Significado |
|---|---|
| `detectado` | Dispositivo/interfaz/atributo observado en sysfs/proc/lspci/lsusb; no implica funcionamiento |
| `validado (observación)` | Una comprobación de solo lectura concreta tuvo éxito (p. ej. revisión de microcódigo legible, enumeración Vulkan, servicio systemd activo, `Powered: yes`); no es validación funcional completa |
| `pendiente` | Falta prueba funcional, driver, servicio o comparación; también bloqueo rfkill |
| `no disponible` | Ausente, no legible o comando no disponible |
| `validado en fixture/QEMU` | Lógica de la sonda probada con fixture/QEMU; **no** es hardware físico |

## 1. Hardware físico del host (CachyOS, bare metal, solo lectura)

Host: CachyOS Linux, kernel `7.3.8-1-cachyos` x86_64, ASUS ROG STRIX B550-F GAMING
(WI-FI), BIOS AMI, `systemd-detect-virt = none` (bare metal). Ejecución sin root
(`uid=1000`). Evidencia: `agent-11-evidence/host-hardware-probe.json`,
`host-hardware-probe.txt` y logs crudos.

| Identificador | Fabricante | Driver | Firmware | Paquetes (host) | Estado | Prueba | Limitación |
|---|---|---|---|---|---|---|---|
| CPU AMD Ryzen 9 5950X, `AuthenticAMD`, family 25 model 33, stepping 2 | AMD | N/A (CPU) | Microcódigo revisión `0xa201213` visible en `/proc/cpuinfo` y `/sys/devices/system/cpu/cpu0/microcode/version`; `/usr/lib/firmware/amd-ucode` y `/boot/amd-ucode.img` presentes | `amd-ucode 1:20261124-1` | `detectado`; revisión `validado (observación)`; actualización efectiva `pendiente` | `hardware-probe --json`; `/proc/cpuinfo`; sysfs microcode; `pacman -Q` | No se compara con última versión del paquete/BIOS ni se valida que el microcódigo cargado sea el más reciente; no se reinició ni se cambió nada |
| GPU AMD Navi 48 `1002:7550` (Radeon RX 9070 XT), PCI `0000:0a:00.0` | AMD | `amdgpu` (módulo `amdgpu`) | Directorio `/usr/lib/firmware/amdgpu` presente; firmware cargado no visible sin root (`dmesg` denegado, debugfs no legible) | `linux-firmware-amdgpu 1:20261124-1`, `mesa 3:26.3.2-2`, `vulkan-radeon 3:26.3.2-2`, `vulkan-tools 1.4.370.0-1` | `detectado`; enumeración Vulkan `validado (observación)`; render/cómputo `pendiente` | `hardware-probe --json`; `vulkaninfo --summary`: GPU0 `AMD Radeon RX 9070 XT (RADV GFX1201)`, Mesa 26.3.2-arch3.2, RADV, API 1.4.363, instancia 1.4.370, emparejada a `0000:0a:00.0` | No se probó render, juego ni cómputo ROCm/CUDA; no se afirma ROCm; firmware GPU no verificable por versión sin root |
| Wi-Fi Intel AX200 `8086:2723`, PCI `0000:06:00.0` | Intel | `iwlwifi` (módulo `iwlwifi`) | Firmware cargado visible vía `ethtool -i wlan0`: `77.563a6e92.0 cc-a0-77.ucode`; dir `/usr/lib/firmware/intel/iwlwifi` presente | `linux-firmware-intel 1:20261124-1`, `networkmanager 1.58.1-3`, `wpa_supplicant 2:2.12-2.1` | `detectado`; driver+firmware visible `validado (observación)`; asociación `pendiente` (rfkill soft blocked) | `hardware-probe --json`; `ethtool -i wlan0`; `/sys/class/rfkill/rfkill1` (soft=1, hard=0); `wlan0` `operstate=down`; `nmcli` `wlan0:wifi:unavailable` | `rfkill` suave bloquea Wi-Fi; no se desbloqueó, no se escaneó ni asoció red; no se afirma Wi-Fi funcional |
| Bluetooth Intel AX200 USB `8087:0029`, bus 1 dev 2, interfaz `1-5:1.0` | Intel | `btusb` + `btintel` (módulo `btusb`) | Dir `/usr/lib/firmware/intel` presente (familias `ibt-*`); versión de firmware BT no visible sin `dmesg`/root | `bluez 5.88-1.1`, `bluez-utils 5.88-1.1`, `bluedevil 1:6.8.4-1.1`, `linux-firmware-intel 1:20261124-1` | `detectado`; servicio+BlueZ `validado (observación)`; emparejamiento/A2DP `pendiente` | `hardware-probe --json`; `bluetoothctl --version` 5.88; `bluetoothctl show` Powered=yes, PowerState=on, Pairable=yes; `systemctl is-active bluetooth.service`=active, enabled; rfkill hci0 soft=0 hard=0 | No se emparejó ningún dispositivo ni se probó audio/OBEX; no se afirma firmware BT cargado por versión; no se cambió power |
| Ethernet Intel I225-V `8086:15f3`, PCI `0000:07:00.0` | Intel | `igc` | No aplica/visible | `networkmanager 1.58.1-3` | `detectado` | `hardware-probe --json`; `lspci -Dnnk` | Solo observación; fuera del alcance funcional de la sonda |
| NVMe Samsung `144d:a808` (controladores PCI `0000:01:00.0` y `0000:05:00.0`) | Samsung | `nvme` | No aplica/visible | `linux-cachyos` (kernel host) | `detectado` | `lspci -Dnnk`; `/sys/bus/pci/devices` | Almacenamiento observado; no se probaron discos/salud |
| Placa ASUS ROG STRIX B550-F GAMING (WI-FI), BIOS AMI | ASUS | N/A | N/A | N/A | `detectado` (DMI) | `/sys/class/dmi/id/*` | Identificación DMI; no validación de firmware UEFI |

Servicios observados en host (solo lectura):

| Servicio | active | enabled | Evidencia | Lectura |
|---|---|---|---|---|
| `NetworkManager.service` | active | enabled | `systemctl is-active/is-enabled` | Gestor de red activo; coherente con base |
| `bluetooth.service` | active | enabled | `systemctl` + `bluetoothctl show` Powered=yes | Stack activo; emparejamiento no probado |
| `wpa_supplicant.service` | inactive | disabled | `systemctl` | Coherente con NetworkManager gestionando backend por D-Bus; no se modificó |
| `iwd.service` | inactive | disabled | `systemctl`; paquete `iwd 3.12-2.1` presente en host CachyOS | No se usa como backend; paquete presente en host no implica uso ni debe interpretarse como configuración Zankouria |

Limitaciones de la evidencia del host:

- Sin root: `dmesg` falla con `Operation not permitted`; `/sys/kernel/debug/dri/0/amdgpu_firmware_info`
  no disponible. Por eso `firmware.loaded_visible` se acredita con `ethtool -i wlan0` y no se
  afirma firmware GPU/BT cargado.
- `fwupdmgr get-devices --json` es legible sin root, pero es inventario de actualización de
  firmware (incluye monitores/placa), no prueba de firmware cargado; no se usa como evidencia
  de funcionamiento.
- No se ejecutaron pruebas destructivas ni cambios de red/Bluetooth/drivers/servicios; no se
  instaló nada; no se usó red.
- El host es CachyOS, no la ISO Zankouria; la matriz de host valida la herramienta sobre
  hardware real y documenta lo observado, no certifica la ISO ni cada perfil.

## 2. Matriz por familia/fabricante (lógica + fixtures/QEMU + pendiente físico)

Filas de hardware físico no presentes en el host se marcan explícitamente como
`validado en fixture/QEMU` (parser/lógica) y `pendiente` en hardware real.

### CPU y microcódigo

| Identificador / familia | Fabricante | Driver/paquete esperado | Firmware | Estado | Prueba | Limitación |
|---|---|---|---|---|---|---|
| `GenuineIntel` (fixture Intel i7-1165G7, family 6 model 140, microcode `0xb4`) | Intel | `intel-ucode`, dir `/usr/lib/firmware/intel-ucode`, `/boot/intel-ucode.img` | Presente en fixture | `validado en fixture/QEMU` (detección y campos) | `test_intel_laptop...` | Hardware Intel físico no disponible en host; no validación de aplicación de microcódigo |
| `AuthenticAMD` (host Ryzen 5950X + fixture) | AMD | `amd-ucode`, dir `/usr/lib/firmware/amd-ucode`, `/boot/amd-ucode.img` | Presente host/fixture; revisión `0xa201213` | Host `detectado` + revisión `validado (observación)`; fixture `validado` | `hardware-probe --json`; test AMD | Actualización efectiva vs última versión/BIOS pendiente |
| CPU desconocida `CentaurHauls` | Otro | Ninguno (no asumir Intel/AMD) | N/A | `validado en fixture` (no asume paquete) | `test_unknown_cpu...` | Sin hardware real; no se instala microcódigo |
| Invitado QEMU/KVM (`hypervisor` flag, DMI QEMU) | Genérico | Ninguno en invitado | Microcódigo del host | `validado en QEMU/fixture` (`microcode_applicable=false`) | `test_qemu_guest...` | QEMU no prueba microcódigo del host ni hardware físico; no se ejecutó ISO QEMU en este agente |

### GPU / Vulkan

| Identificador / familia | Fabricante | Driver | Firmware | Paquetes esperados | Estado | Prueba | Limitación |
|---|---|---|---|---|---|---|---|
| Navi 48 `1002:7550` (host) | AMD | `amdgpu` | Dir `amdgpu`; `linux-firmware-amdgpu`; versión no visible sin root | `mesa`, `vulkan-radeon`, `vulkan-tools` | Host `detectado` + Vulkan `validado (observación)`; render/cómputo `pendiente` | `hardware-probe --json`; `vulkaninfo --summary` RADV | Sin render/juego/ROCm; sin firmware GPU versionado |
| AMD genérica / RDNA4 (fixtures y docs) | AMD | `amdgpu`/`radeon` | `linux-firmware-amdgpu`/`-radeon` | Mesa RADV/radeonsi; ROCm no incluido por defecto | Fixture `validado`; hardware físico AMD validado solo enumeración en host | Fixture AMD; docs `GPU_SUPPORT.md` | ROCm/CUDA y cargas reales pendientes; no inferir por paquete |
| Intel Iris Xe `8086:9a49` (fixture) | Intel | `i915` (familia `xe` también contemplada) | Dir `i915`; `linux-firmware-intel` | `mesa`, `vulkan-intel` | `validado en fixture` (detección/Vulkan ANV); hardware Intel físico `pendiente` | `test_intel_laptop...` | Sin hardware Intel en host; oneAPI/XPU no validado |
| NVIDIA RTX 4090 `10de:2684` con driver `nvidia` (fixture) | NVIDIA | `nvidia` (propietario) | Dir `nvidia`; `linux-firmware-nvidia` (GSP para nouveau; no driver propietario) | `nvidia-utils`, `nvidia`, `vulkan-tools`; requieren consentimiento explícito | `validado en fixture` (detección driver/Vulkan); hardware NVIDIA físico `pendiente` | `test_nvidia_desktop...` | No se instalan drivers propietarios automáticamente; sin prueba física NVIDIA ni CUDA |
| NVIDIA `10de:2684` sin driver (fixture `nvidia_pending`) | NVIDIA | Ninguno | `linux-firmware` instalado no se toma como carga | N/A | `validado en fixture`: GPU `pending`, Vulkan no disponible, `loaded_visible=false` | `test_nvidia_pending...` | Demuestra que firmware instalado no implica carga/función |
| Virtio GPU `1af4:1050` (QEMU) | Red Hat (virtio) | `virtio-pci`/`virtio_gpu` | No aplica | N/A | `validado en QEMU/fixture` | `test_qemu_guest...` | GPU virtual; no valida GPU física ni render de hardware |

### Wi-Fi, rfkill y NetworkManager

| Identificador / familia | Fabricante | Driver | Firmware | Paquetes | Estado | Prueba | Limitación |
|---|---|---|---|---|---|---|---|
| Intel AX200 `8086:2723` (host) | Intel | `iwlwifi` | Cargado visible `77.563a6e92.0 cc-a0-77.ucode`; dir `intel/iwlwifi` | `linux-firmware-intel`, `networkmanager`, `wpa_supplicant` | `detectado`; driver/firmware `validado (observación)`; asociación `pendiente` por rfkill soft=1 | `hardware-probe --json`; `ethtool -i wlan0`; rfkill; nmcli | No se desbloquea rfkill ni se asocia red |
| Intel AX201 `8086:a0f0` (fixture) | Intel | `iwlwifi` | `intel/iwlwifi`; firmware vía ethtool | `linux-firmware-intel`, NetworkManager activo | `validado en fixture` (interfaz `connected`, rfkill libre) | `test_intel_laptop...` | Hardware físico no disponible |
| Realtek RTL8852BE `10ec:b852` (fixture) | Realtek | `rtw89_8852be` | Dir `rtw89`; `linux-firmware-realtek` | `linux-firmware-realtek` | `validado en fixture` | `test_realtek_mediatek_broadcom...` | Hardware físico no disponible; modelos antiguos/`rtl8xxxu` pueden variar |
| MediaTek MT7922 `14c3:7922` (fixture) | MediaTek | `mt7921e` | Dir `mediatek`; `linux-firmware-mediatek` | `linux-firmware-mediatek` | `validado en fixture` | `test_realtek_mediatek_broadcom...` | Hardware físico no disponible; modelos muy recientes pueden requerir kernel/firmware más nuevo |
| Broadcom BCM4360 `14e4:43a0` (fixture) | Broadcom | `brcmfmac` | Dir `brcm`; `linux-firmware-broadcom` | `linux-firmware-broadcom` | `validado en fixture` | `test_realtek_mediatek_broadcom...` | Algunos Broadcom antiguos solo con `broadcom-wl` (no incluido; no automático); no validado físicamente |
| Qualcomm/Atheros (`ath10k`/`ath11k`/`ath12k`/`ath9k_htc`) | Qualcomm/Atheros | Prefijo `ath*` | `linux-firmware-atheros` | `linux-firmware-atheros` | Lógica de hint `validado` por tabla; sin fixture dedicado de dispositivo | Código `FIRMWARE_HINTS`/`FIRMWARE_PREFIX_HINTS`; docs base | Hardware físico no disponible; Wi-Fi 6/7 puede necesitar firmware/kernel reciente |
| Sin Wi-Fi (QEMU/minimal/NVIDIA fixtures) | — | — | — | — | `no disponible` | `test_qemu_guest...`, `test_nvidia_desktop...`, `test_minimal_absent...` | Ausencia esperada en VM/minimal; no es fallo de instalación |

### Bluetooth / BlueZ

| Identificador / familia | Fabricante | Driver | Firmware | Paquetes | Estado | Prueba | Limitación |
|---|---|---|---|---|---|---|---|
| Intel AX200 USB `8087:0029` (host) | Intel | `btusb`/`btintel` | Dir `intel` presente; versión cargada no visible sin root | `bluez`, `bluez-utils`, `bluedevil` | `detectado`; servicio activo + `Powered: yes` `validado (observación)`; emparejamiento/A2DP `pendiente` | `hardware-probe --json`; `bluetoothctl show`; systemctl | Sin emparejamiento/audio; no se afirma carga de firmware por versión |
| Intel AX201 USB `8087:0026` (fixture con `bluetooth.service` inactivo) | Intel | `btusb` | Dir `intel` | `bluez`, `bluez-utils` | `validado en fixture`: controlador `pending` por servicio inactivo; `bluetoothctl show` falla | `test_intel_laptop...` | Fixture demuestra que servicio inactivo no se inicia automáticamente |
| Realtek `0bda:8771` (fixture) | Realtek | `btusb` | Dir `rtl_bt`; `linux-firmware-realtek` | `linux-firmware-realtek` | `validado en fixture` (USB BT detectado; sin controlador HCI -> `pending`) | `test_realtek_mediatek_broadcom...` | Hardware físico no disponible |
| MediaTek `0e8d:0608` (fixture) | MediaTek | `btusb` | Dir `mediatek`; `linux-firmware-mediatek` | `linux-firmware-mediatek` | `validado en fixture` | `test_realtek_mediatek_broadcom...` | Hardware físico no disponible |
| Broadcom `0a5c:21e8` (fixture) | Broadcom | `btusb` | Dir `brcm`; `linux-firmware-broadcom` | `linux-firmware-broadcom` | `validado en fixture` | `test_realtek_mediatek_broadcom...` | Hardware físico no disponible |
| Sin Bluetooth (QEMU/minimal/NVIDIA fixtures) | — | — | — | — | `no disponible` | `test_qemu_guest...`, `test_minimal_absent...` | En VM `bluetooth.service` puede quedar inactivo por `ConditionPathIsDirectory=/sys/class/bluetooth`; normal |

### Firmware, servicios y sistema

| Elemento | Estado | Evidencia/Prueba | Limitación |
|---|---|---|---|
| `linux-firmware` meta y splits por fabricante | `detectado` por paquetes/directorios; carga solo si `firmware.loaded_visible=true` | `hardware-probe --json`; `test_firmware_package_present...` | Paquete/dir no prueba carga ni función; splits opcionales `qcom/marvell/liquidio/mellanox/nfp/qlogic` no entran por defecto |
| Firmware cargado/versiones | Host: Wi-Fi visible por `ethtool`; GPU/BT no visible sin root | `hardware-probe --json`; `firmware.ethtool`; `dmesg` error registrado | `dmesg`/debugfs pueden requerir root; sin evidencia se informa `loaded_visible=false` |
| NetworkManager / wpa_supplicant / iwd | Host: NM active/enabled; wpa_supplicant inactive/disabled; iwd inactive/disabled | `hardware-probe --json`; systemctl | No se modifican servicios ni configuración; `iwd` presente en host CachyOS es observación ambiental |
| BlueZ / `bluetooth.service` | Host: 5.88, active/enabled, controller Powered=yes | `hardware-probe --json`; bluetoothctl | Emparejamiento/A2DP/OBEX no probados; `obex.service` no habilitado |
| rfkill | Host: wlan `phy0` soft=1 hard=0; BT `hci0` soft=0 hard=0 | `/sys/class/rfkill`; `hardware-probe --json` | Bloqueo Wi-Fi no se toca; se reporta como limitación/estado pendiente |
| Virtualización | Host: none (systemd-detect-virt); QEMU fixture: kvm | `hardware-probe --json`; `test_qemu_guest...` | En invitado no se validan hardware/firmware/microcódigo del host |
| Ausencias/comandos faltantes | `minimal_absent` y `realtek...` sin systemctl/dmesg/ethtool/vulkaninfo/bluetoothctl | `test_minimal_absent...`; `test_realtek...`; CLI `--no-commands` | La herramienta tolera todo ausente y devuelve exit 0 con `unavailable`/limitaciones |

## 3. Recomendaciones para hardware real y compatibilidad GPU

1. **No inferir soporte por paquetes.** `linux-firmware*`, `intel-ucode`/`amd-ucode`, `mesa`
   o `vulkan-*` instalados no demuestran carga de firmware ni funcionamiento. Exigir en
   diagnósticos: dispositivo presente, driver vinculado, firmware cargado visible (cuando la
   fuente lo permita) y prueba funcional autorizada.
2. **Microcódigo**: en bare metal instalar solo el paquete correspondiente (`intel-ucode` o
   `amd-ucode`) según CPU, nunca ambos por defecto; en invitados virtualizados no instalar
   (el microcódigo pertenece al host). Verificar tras reinicio en hardware real con
   `/sys/devices/system/cpu/cpu0/microcode/version` y `dmesg | grep -i microcode`, comparando
   con BIOS/paquete; la sonda solo reporta la revisión visible.
3. **AMD GPU**: `amdgpu` + Mesa (`radeonsi`/RADV) es el stack FOSS base. En host RDNA4
   `gfx1201` se validó únicamente enumeración Vulkan (RADV, Mesa 26.3.2); render/juego y
   ROCm/HIP quedan pendientes de prueba real. No instalar ROCm/CUDA automáticamente ni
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
   backend `wpa_supplicant`. El host tiene Wi-Fi Intel AX200 con driver+firmware visibles
   pero `rfkill` soft bloqueado; no se desbloquea ni se asocia en diagnóstico. Broadcom
   antiguos pueden requerir `broadcom-wl` (no automático); MediaTek/Realtek recientes pueden
   necesitar kernel/firmware actualizado. Probar asociación WPA2/WPA3 solo con red y
   hardware autorizados.
7. **Bluetooth**: verificar `bluetooth.service` activo/habilitado, `hci*`/driver `btusb`,
   BlueZ (`bluetoothctl --version`) y `Powered`; el host está activo y Powered=yes, pero
   emparejamiento/A2DP/OBEX no se probaron. No habilitar `obex.service` ni iniciar servicios
   automáticamente; en VM sin adaptador el servicio puede quedar inactivo por condición de
   systemd (normal).
8. **Servicios de red**: mantener un solo gestor (NetworkManager) y backend
   (`wpa_supplicant`); no habilitar `iwd.service` ni `wpa_supplicant.service` en paralelo.
   El host tiene `iwd` instalado pero inactivo/deshabilitado (entorno CachyOS); no confundir
   presencia de paquete con uso.
9. **Firmware/licencias**: `linux-firmware` meta y splits son Mixed/Propietarios según
   fabricante (ver `HARDWARE_COMPATIBILITY.md`); redistribuir solo desde Arch, conservar
   `WHENCE`/licencias; microcódigos no son FOSS. No presentar el set como FOSS-only.
10. **Diagnóstico integrado**: usar `hardware-probe --json` como fuente de verdad de
    observaciones y estados; el doctor/CLI (Agent 3) no debe convertir `firmware_dir_present`
    ni paquetes en OK funcional.

## 4. Auditoría documental (sin editar archivos ajenos)

Revisado como lectura: `packages/core/zankouria-base/HARDWARE_COMPATIBILITY.md`,
`zankouria-linux/docs/GPU_SUPPORT.md`, `zankouria-linux/docs/FOSS_POLICY.md`.
Hallazgos para Agent 1/4/3:

- `zankouria-linux/docs/GPU_SUPPORT.md` afirma que `zankouria doctor` compara el `gfx` de
  `rocminfo` con `torch.cuda.get_arch_list()`; en `packages/tools/zankouria-cli/zankourialib/doctor.py`
  (main `5ea69455`) no existe esa comprobación ni referencias a `rocminfo`/`torch`. Inconsistencia
  documentación-código a corregir por Agent 3/4.
- `zankouria-linux/docs/GPU_SUPPORT.md` menciona `zankouria report --hardware` como prueba de
  nivel; la CLI en main `5ea69455` no tiene subcomando `report` (comandos `info`, `system`,
  `doctor`, `gpu`, `repo`, `welcome`, `profile`). Inconsistencia a corregir por Agent 4 o
  implementar por Agent 3.
- `HARDWARE_COMPATIBILITY.md` §6 referencia "Agentes 4, 9 y 11" (lenguaje de ciclo de
  trabajo, no de producto); revisar si Agent 4 quiere desacoplarlo.
- `HARDWARE_COMPATIBILITY.md` tablas de versiones sin epoch (`20261124-1`) frente a paquetes
  instalados en host CachyOS con epoch (`1:20261124-1`); verificar contra API Arch antes de
  tocar (no se asume error). El host CachyOS tiene versiones `-1.1` de varios paquetes
  (p. ej. `networkmanager 1.58.1-3`, `bluez 5.88-1.1`, `wpa_supplicant 2:2.12-2.1`); no es
  contradicción directa con Arch upstream, solo diferencia de repo/actualización.
- `HARDWARE_COMPATIBILITY.md` §1/§2 describen `mkinitcpio` con hook `microcode` y
  `initramfs` combinado; coherente con `mkinitcpio 42.2` documentado. En host CachyOS los
  `HOOKS` reales incluyen `plymouth` y orden distinto (`kms modconf`), esperado en CachyOS;
  no es inconsistencia de la doc Arch/Zankouria.
- `HARDWARE_COMPATIBILITY.md` §6 dice que `bluetooth.service` puede quedar inactivo en VM por
  `ConditionPathIsDirectory=/sys/class/bluetooth`; verificado en la unidad del host
  (`ConditionPathIsDirectory=/sys/class/bluetooth`), coherente.

## 5. Reproducción y evidencias

```sh
# Sonda en host (solo lectura, sin root)
python3 packages/tools/hardware-probe/hardware_probe.py --json
python3 packages/tools/hardware-probe/hardware_probe.py --no-commands --json

# Tests de fixtures/ausencias/comandos faltantes/allowlist/PKGBUILD
python3 -m unittest tests/ci/test_hardware_probe.py -v
```

Evidencias en `~/.local/share/zankouria/reviews/product-maturity-2026-12-17/agent-11-evidence/`:
`host-hardware-probe.json`, `host-hardware-probe.txt`, `host-raw-*.txt`,
`tests-hardware-probe.log`, `interface-handoff.md`, `SHA256SUMS`.
