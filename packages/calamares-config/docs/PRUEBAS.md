# Pruebas y validación — zankouria-calamares-config

## Validación local (host, sin root, no destructiva)

```bash
cd zankouria-packages
python3 -m unittest tests.ci.test_calamares_config -v
bash -n packages/calamares-config/files/usr/lib/zankouria/calamares/install-microcode.sh
bash -n packages/calamares-config/files/usr/lib/zankouria/calamares/write-profile-selection.sh
bash -n packages/calamares-config/files/usr/lib/zankouria/calamares/install-kernel.sh
bash -n packages/calamares-config/files/usr/lib/zankouria/calamares/finalize-target.sh
make validate
python3 -m unittest discover -s tests/ci -v
```

Los tests validan YAML/claves de cada módulo, secuencia de `settings.conf`,
configuración de particionado/confirmación, usuarios/servicios/display
manager, bootloader/initramfs, contrato de selección vacía de perfiles,
saneo de pacman, lógica de microcódigo con fixtures de CPU/VM, empaquetado
(`makepkg --printsrcinfo`, `.SRCINFO`, tarball determinista y checksums) y
ausencia de `TrustAll`, `--skipinteg`, credenciales universales, `iwd` o
drivers GPU propietarios automáticos.

No se ejecuta particionado, `pacman`, `chroot`, `sudo` ni operaciones
destructivas en el host.

## Prueba real en QEMU con disco desechable

Nunca usar discos físicos ni particionar el host. Crear una VM desechable
(BIOS y otra UEFI) con un disco virtual qcow2 exclusivo y arrancar la ISO
experimental de Zankouria:

```bash
qemu-img create -f qcow2 /tmp/zankouria-calamares-bios.qcow2 30G
qemu-system-x86_64 -enable-kvm -m 4096 -smp 2 \
  -drive file=/tmp/zankouria-calamares-bios.qcow2,if=virtio \
  -cdrom /ruta/a/zankouria-linux-0.1.0-x86_64.iso \
  -boot d -serial mon:stdio
```

> Estado de la ISO: la ISO histórica experimental conservada es
> `zankouria-linux-0.1.0-x86_64.iso` (SHA-256 `0c1f272493c7e33fca4d78383727c2bcb7392da3a85407954304679a0197c122`,
> rollback histórico, no release). En el ciclo post-fusión no se generó ISO nueva
> (build bloqueado fail-closed INC-04-01..04) y esta prueba QEMU post-fusión no se
> ejecutó (BLOCKED); la evidencia QEMU experimental 4/4 existente pertenece al
> ciclo previo sobre una ISO no pública.

Para UEFI usar firmware OVMF (`-bios /usr/share/ovmf/OVMF.fd` o equivalente
del host) y un qcow2 nuevo. No reutilizar discos con datos.

En la sesión live KDE:

1. Abrir `Install Zankouria` (Calamares) o ejecutar `calamares -d` como root
   para obtener log de depuración en vivo; no usar `--automated` ni
   `autoProceed`.
2. Verificar branding Zankouria, idioma/locale (`en_US.UTF-8`), teclado (`us`)
   y timezone (`Etc/GMT`/UTC) editables.
3. En particionado comprobar que se muestran todos los discos, que no hay
   opción destructiva preseleccionada y que el resumen + diálogo de
   confirmación (`prompt-install: true`) muestran el disco y layout a
   destruir. Confirmar solo el disco virtual desechable.
4. Elegir usuario/contraseña propios (no reutilizar credenciales), root
   propio; confirmar que no hay autologin.
5. Completar instalación; reiniciar desde el disco virtual.

Tras el primer arranque, comprobar en el sistema instalado:

```bash
cat /etc/zankouria/profile-selection.json
zankouria profile installed
cat /etc/pacman.conf
cat /etc/pacman.d/mirrorlist
systemctl get-default
systemctl is-enabled NetworkManager.service bluetooth.service sddm.service
test ! -e /etc/calamares/settings.conf && echo sin-calamares-en-destino
test ! -e /usr/share/zankouria/keys/zankouria-dev.gpg && echo sin-clave-dev
grep -R "file:///opt/zankouria\|TrustAll" /etc/pacman.conf /etc/pacman.d/mirrorlist && echo FALLO || true
pacman -Q intel-ucode amd-ucode 2>&1 || true   # solo el de la CPU; ninguno en VM
pacman -Q firefox && test -f /usr/share/applications/firefox.desktop
grep -E '^(text/html|application/xhtml\+xml|x-scheme-handler/https?)=firefox\.desktop$' \
  /etc/xdg/mimeapps.list /etc/skel/.config/mimeapps.list
grep -E '^BrowserApplication=firefox\.desktop$' /etc/xdg/kdeglobals
ls -l /boot/vmlinuz-linux /boot/initramfs-linux.img
ls /var/log/Calamares.log
```

En el log de Calamares debe aparecer la copia del kernel por
`shellprocess@zankouria-kernel` antes de `initcpiocfg`/`initcpio` y
`mkinitcpio -p linux` sin el error `Invalid option -k -- '/boot/vmlinuz-linux'
must be readable`.

Verificar en BIOS que arranca GRUB y en UEFI systemd-boot; en VM no debe
haber `intel-ucode` ni `amd-ucode` instalados en destino. Revisar
`/var/log/Calamares.log` y el log de `calamares -d` en live.

## Criterios de fallo cerrado

- Cualquier `SigLevel` con `TrustAll`/`Never`/`Optional` standalone,
  `LocalFileSigLevel`/`RemoteFileSigLevel` distinto de `Required`,
  `file:///opt/zankouria` o `[zankouria]` remanente en destino: la instalación
  falla en `finalize-target.sh`.
- Mirrorlist sin `Server = https://...`, ausencia del helper
  `zankouria-sanitize-installed-pacman` o `repo-status.txt` vacío: fallo.
- Vendor de CPU desconocido en bare metal o falta de paquete/firma de
  microcódigo: fallo.
- Ausencia de paquetes Base/Zankouria o de `firefox`, o presencia de
  Calamares/clave dev en destino: fallo.
- Ausencia de `/usr/share/applications/firefox.desktop`, de las asociaciones
  HTTP/HTTPS/text/html con `firefox.desktop` en `/etc/xdg/mimeapps.list` y
  `/etc/skel/.config/mimeapps.list`, o de `BrowserApplication=firefox.desktop`
  en `/etc/xdg/kdeglobals`: fallo en `verify_target` (fail-closed).
- Máscara systemd live (`-> /dev/null`) remanente en destino o drop-in
  `autologin.conf` live: fallo en `verify_target`; los archivos/symlinks de
  unidad legítimos (no `/dev/null`) se conservan sin tocar.
- Lanzador live `zankouria-install-calamares.desktop`/`zankouria-archinstall.desktop`
  remanente en `/etc/skel/Desktop` o en `/home/*/Desktop`: fallo en
  `verify_target`; otros archivos del usuario no se tocan.
- Cualquier fallo de `pacman`, `pacman-key` o `systemctl` en la finalización:
  fallo (no se continúa).
- Kernel live ausente/inválido/symlink, kernel destino/symlink o `$ROOT/boot`
  symlink: `shellprocess@zankouria-kernel` falla cerrado antes de
  `initcpiocfg`/`initcpio`; no se continúa ni se genera initramfs sin kernel.
- En UEFI el ESP debe quedar montado en `/boot` (`partition.conf`:
  `efi.mountPoint: /boot`); el kernel copiado a `$ROOT/boot/vmlinuz-linux` y el
  initramfs se escriben en ese ESP. En BIOS `/boot` es el directorio de la
  raíz ext4.

## Evidencia a recoger

- Logs `calamares -d` y `/var/log/Calamares.log` del destino.
- `profile-selection.json` y salida de `zankouria profile installed`.
- `pacman.conf`, `mirrorlist`, `repo-status.txt`, `systemctl is-enabled`,
  `systemctl get-default`, microcódigo instalado.
- Capturas de branding, particionado (disco/layout) y confirmación explícita.
- Comparativa de paquetes Base frente a la instalación Archinstall.
