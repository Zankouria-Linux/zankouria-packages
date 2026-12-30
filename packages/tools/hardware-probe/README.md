# hardware-probe

Herramienta de diagnóstico de hardware **solo lectura** para Zankouria Linux. Recopila
CPU/microcódigo, PCI IDs, USB IDs, módulos/drivers kernel, firmware visible, Wi-Fi,
rfkill, Bluetooth/BlueZ, GPU/Vulkan, servicios systemd y paquetes relevantes sin root,
sin red y sin modificar configuración, servicios, drivers ni firmware.

> `detected`/`pending` describen observación de hardware y atributos. **No** prueban
> funcionamiento: la sonda no asocia Wi-Fi, no empareja Bluetooth, no renderiza ni ejecuta
> cómputo GPU y no valida que una actualización de microcódigo se haya aplicado. Un paquete
> `linux-firmware*` o un directorio de firmware instalado **no** se interpreta como firmware
> cargado ni como dispositivo funcional.

## Uso

```text
hardware-probe [--json] [--root DIR] [--no-commands]
```

- `--json`: salida JSON con `schema_version: 1`, `hardware_origin` (`physical`/`virtual`/`unknown`)
  y secciones `system`, `cpu`, `pci`, `usb`, `kernel_modules`, `firmware`, `wifi`, `bluetooth`,
  `rfkill`, `gpu`, `services`, `packages`, `commands`, `limitations`. Cada ítem de hardware
  (CPU, PCI, USB, GPU/Vulkan, Wi-Fi, Bluetooth) incluye el contrato común `id`, `vendor`,
  `device`, `driver`, `firmware`, `packages`, `status`, `evidence`, `limitations`, además de
  los campos específicos de su sección.
- `--root DIR`: raíz alternativa para fixtures/auditoría offline (por defecto `/`).
- `--no-commands`: no ejecuta binarios externos; usa solo `/proc`, `/sys`, `/etc`,
  `/usr/lib/firmware`, `/boot`. Útil en entornos mínimos y tests deterministas.

El código de salida es `0` aunque falten comandos o dispositivos (es un diagnóstico, no un
validador que falle). Las ausencias se reflejan en `unavailable`/`pending`, en `commands` y
en `limitations`.

Ejemplos:

```sh
hardware-probe
hardware-probe --json > hardware.json
hardware-probe --no-commands --json
```

## Comandos externos permitidos (allowlist)

Todos son de lectura, se ejecutan sin `shell=True`, con `LC_ALL=C`, timeout y sin `sudo`:

| Comando | Uso |
|---|---|
| `lspci -Dnnk` | Enriquecer PCI IDs/descripciones/driver/módulos |
| `lsusb` | Descripciones USB |
| `systemctl is-active\|is-enabled <servicio>` | Estado de `NetworkManager.service`, `bluetooth.service`, `wpa_supplicant.service`, `iwd.service` |
| `bluetoothctl --version`, `bluetoothctl show` | Versión BlueZ y estado del controlador (sin cambiar `power`) |
| `nmcli --version`, `nmcli -t general status`, `nmcli -t device status` | Versión y estado de NetworkManager |
| `ethtool -i <iface>` | Driver/versión/firmware reportado para interfaces Wi-Fi |
| `vulkaninfo --summary` | Dispositivos Vulkan enumerados |
| `dmesg` | Líneas de carga/error de firmware si el kernel lo permite (a menudo requiere root) |
| `pacman -Q` | Presencia/versión de paquetes relevantes (solo consulta local) |
| `systemd-detect-virt` | Detección de invitado virtualizado |

Si un binario no existe o falla, se registra en `commands` y se continúa con sysfs/proc.
No se ejecutan `rfkill`, `modprobe`, `ip`, `iw`, `nmcli connect`, `bluetoothctl power`,
`pacman -S/-R/-U`, `systemctl start/enable`, etc. La matriz de estados rfkill se lee de
`/sys/class/rfkill`.

## Qué se recopila y de dónde

- **CPU/microcódigo**: `/proc/cpuinfo` (vendor_id, family, model, model name, microcode,
  flag `hypervisor`), `/sys/devices/system/cpu/cpu0/microcode/version`, presencia de
  `intel-ucode`/`amd-ucode` y `/usr/lib/firmware/{intel,amd}-ucode`,
  `/boot/{intel,amd}-ucode.img`.
- **Virtualización**: `systemd-detect-virt`; fallback a flag `hypervisor` y DMI.
- **PCI/USB**: `/sys/bus/pci/devices`, `/sys/bus/usb/devices` con driver/módulo vía
  symlinks; `lspci`/`lsusb` opcionales para nombres.
- **Módulos**: `/proc/modules` (conteo y módulos relevantes), versiones en
  `/sys/module/<mod>/{version,srcversion}`, drivers vinculados.
- **Firmware visible**: `dmesg` (si legible), `ethtool -i` en Wi-Fi, lectura opcional de
  `/sys/kernel/debug/dri/0/amdgpu_firmware_info`. `firmware.loaded_visible` solo es `true`
  si alguna de esas fuentes reporta evidencia; los paquetes/directorios no cuentan.
- **Wi-Fi**: interfaces en `/sys/class/net/*/wireless` o `phy80211`, PCI class `0280`,
  driver/módulo, `phy`, `operstate`, rfkill asociado por `phy`, estado `nmcli`, versión
  `ethtool`; servicio NetworkManager, wpa_supplicant e iwd.
- **Bluetooth**: controladores `/sys/class/bluetooth/hci*`, interfaz USB/driver/módulo,
  dispositivos USB clase `e0/01/01` o descripción Bluetooth, rfkill, servicio
  `bluetooth.service`, versión `bluetoothctl`, campos seleccionados de `bluetoothctl show`
  (sin MAC; `Name`/`Alias` se redactan como `<redacted>`).
- **GPU/Vulkan**: PCI class `0300/0302/0380`, vendor/device/driver/módulo, directorio de
  firmware y paquetes por driver; `vulkaninfo --summary` parseado y emparejado por
  vendor/device.
- **Servicios/paquetes**: `systemctl is-active/is-enabled` y `pacman -Q` filtrado a
  paquetes de hardware/red/Bluetooth/GPU/microcódigo.

## Estados y evidencia

- `detected`: hardware/interfaz/atributo observado (con driver o firmware visible cuando
  aplica).
- `pending`: dispositivo presente sin driver/servicio/evidencia suficiente, o bloqueo
  rfkill.
- `unavailable`: ausente, no legible o sin comando.
- `firmware.loaded_visible`/`loaded_verified`: solo indican que se leyó evidencia de carga
  (p. ej. versión de firmware vía `ethtool` o línea de `dmesg`); no validan operación.
  `firmware.loaded_visible` es un agregado y puede ser `true` por una fuente (p. ej. Wi-Fi)
  aunque GPU o Bluetooth sigan en `null`/`false`: revisar el firmware de cada dispositivo y
  `limitations` antes de concluir.
- `gpu.vulkan.available`: `vulkaninfo` enumeró al menos un dispositivo; no valida render ni
  cómputo.
- Las MAC se redactan en textos libres (`redaction`); `bluetooth.bluez.controller_show`
  (`Name`/`Alias`) y `system.hostname` se redactan como `<redacted>`, por lo que la salida no
  expone el hostname ni el alias local del adaptador. Revisar el resto de campos antes de
  compartir el JSON fuera del equipo.

## Integración con doctor/CLI

`hardware-probe` es un paquete/herramienta independiente: no modifica
`packages/tools/zankouria-cli/zankourialib/{doctor,system,gpu}.py`. El doctor puede
consumir `hardware-probe --json` o importar `collect()` y usar los campos de la sonda sin
duplicar reglas. No mostrar OK funcional basándose en `firmware_dir_present` ni en paquetes
instalados: usar `status`, `firmware.loaded_visible`, `wifi.interfaces[*].rfkill_*`,
`services` y `limitations`.

## Tests

```sh
python3 -m unittest tests/ci/test_hardware_probe.py -v
```

Cubren fixtures para AMD/Intel/NVIDIA/virtio/Realtek/MediaTek/Broadcom, CPU desconocida,
ausencias totales, comandos faltantes, `--no-commands`, redacción de MAC, allowlist de solo
lectura y contrato PKGBUILD/.SRCINFO. Ver `HARDWARE_MATRIX.md` para la matriz de
compatibilidad y evidencia del host.
