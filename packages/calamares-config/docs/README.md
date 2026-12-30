# zankouria-calamares-config

Configuración propia de Calamares para Zankouria Linux 0.1 (instalador gráfico
Base). Se instala en `/etc/calamares` y usa módulos oficiales de Calamares
3.4.x; no modifica archivos ni el paquete upstream `zankouria-calamares` y no
duplica el branding de `zankouria-branding`.

## Archivos instalados

| Ruta | Uso |
|---|---|
| `/etc/calamares/settings.conf` | Secuencia, branding `zankouria`, confirmación (`prompt-install: true`) |
| `/etc/calamares/modules/welcome.conf` | Bienvenida, requisitos de disco/RAM/root, sin URLs externas |
| `/etc/calamares/modules/locale.conf` | Locale y timezone (módulo oficial `locale`); por defecto `Etc/GMT` (UTC sin DST), `en_US.UTF-8` desde el live, editable en UI; GeoIP desactivado |
| `/etc/calamares/modules/keyboard.conf` | Teclado X11/vconsole; layout inicial `us` heredado del live/`guessLayout`, editable en UI |
| `/etc/calamares/modules/partition.conf` | Particionado oficial sin preselección destructiva; ESP `/boot` 1 GiB; ext4/btrfs; LUKS/LVM habilitados |
| `/etc/calamares/modules/mount.conf` | Montajes extra, subvolúmenes btrfs y opciones de montaje |
| `/etc/calamares/modules/unpackfs.conf` | Copia el `airootfs.sfs` live de Zankouria al destino (excluye repo local live y caché pacman) |
| `/etc/calamares/modules/machineid.conf` | `/etc/machine-id`, enlace D-Bus y semillas de entropía |
| `/etc/calamares/modules/fstab.conf` | `/etc/fstab` y `/etc/crypttab` |
| `/etc/calamares/modules/users.conf` | Usuario con `sudo` (`wheel`), contraseñas propias fuertes, sin autologin; prohíbe `root`, `zankouria` y `live` como usuario nuevo |
| `/etc/calamares/modules/displaymanager.conf` | SDDM y sesión KDE Plasma (`plasma`) |
| `/etc/calamares/modules/services-systemd.conf` | Habilita `NetworkManager.service`, `bluetooth.service`, `sddm.service` y `systemd-timesyncd.service` (sin `iwd`) |
| `/etc/calamares/modules/packages.conf` | Backend `pacman` offline (`update_db: false`, `operations: []`); los paquetes Base (incluido Firefox) y las asociaciones por defecto vienen del airootfs live |
| `/etc/calamares/modules/grubcfg.conf` | `/etc/default/grub` para BIOS/GRUB |
| `/etc/calamares/modules/bootloader.conf` | systemd-boot en UEFI; en BIOS el módulo oficial instala GRUB (`i386-pc`) |
| `/etc/calamares/modules/initcpiocfg.conf` | Hooks de `/etc/mkinitcpio.conf` (incluye `microcode`) |
| `/etc/calamares/modules/initcpio.conf` | `mkinitcpio` para el kernel `linux` |
| `/etc/calamares/modules/removeuser.conf` | Elimina el usuario live `zankouria` del destino |
| `/etc/calamares/modules/preservefiles.conf` | Guarda solo `/var/log/Calamares.log` en destino (0600) |
| `/etc/calamares/modules/umount.conf` | Desmontaje de emergencia |
| `/etc/calamares/modules/finished.conf` | Página final con reinicio manual |
| `/etc/calamares/modules/shellprocess-microcode.conf` | Instancia `shellprocess@zankouria-microcode` |
| `/etc/calamares/modules/shellprocess-profiles.conf` | Instancia `shellprocess@zankouria-profiles` |
| `/etc/calamares/modules/shellprocess-kernel.conf` | Instancia `shellprocess@zankouria-kernel` |
| `/etc/calamares/modules/shellprocess-finalize.conf` | Instancia `shellprocess@zankouria-finalize` |
| `/usr/lib/zankouria/calamares/install-microcode.sh` | Selección de microcódigo por CPU/VM (bare metal: uno solo; VM: ninguno) |
| `/usr/lib/zankouria/calamares/write-profile-selection.sh` | Escribe `/etc/zankouria/profile-selection.json` vacío (contrato de selección de perfiles) |
| `/usr/lib/zankouria/calamares/install-kernel.sh` | Copia atómica de `vmlinuz-linux` desde el medio live a `$ROOT/boot/vmlinuz-linux` antes de `initcpio` |
| `/usr/lib/zankouria/calamares/finalize-target.sh` | Saneo de pacman destino, limpieza live-only, keyring Arch y `graphical.target`; verifica Firefox instalado, `firefox.desktop`, asociaciones HTTP/HTTPS/text/html (`/etc/xdg/mimeapps.list`, `/etc/skel/.config/mimeapps.list`) y `BrowserApplication=firefox.desktop` en `/etc/xdg/kdeglobals` |
| `/usr/share/doc/zankouria-calamares-config/` | Esta documentación y `PRUEBAS.md` |
| `/usr/share/licenses/zankouria-calamares-config/NOTICE` | Licencia y avisos |

No se instalan `branding.desc`, `stylesheet.qss` ni imágenes: los aporta
`zankouria-branding` en `/usr/share/calamares/branding/zankouria/` y
`settings.conf` referencia `branding: zankouria`.

## Secuencia y decisiones

- `show`: `welcome`, `locale`, `keyboard`, `partition`, `users`, `summary`.
- `exec`: `partition`, `mount`, `unpackfs`, `machineid`, `locale`, `keyboard`,
  `localecfg`, `fstab`, `shellprocess@zankouria-microcode`, `packages`,
  `shellprocess@zankouria-profiles`, `shellprocess@zankouria-kernel`,
  `initcpiocfg`, `initcpio`, `users`,
  `displaymanager`, `networkcfg`, `hwclock`, `services-systemd`, `grubcfg`,
  `bootloader`, `preservefiles`, `shellprocess@zankouria-finalize`,
  `removeuser`, `umount`.
- `finished` en el `show` final.
- Calamares 3.4.3 no tiene un módulo `timezone` separado: el módulo oficial
  `locale` gestiona locale y timezone. Se usa `region: Etc`, `zone: GMT`
  (UTC sin DST) con `useSystemTimezone: false`; el valor es editable en la UI
  y el archivo puede adaptarse por entorno. El enum del schema upstream omite
  `Etc`, pero el código de Calamares 3.4.3 crea y acepta la región `Etc`
  (`TimeZone.cpp`); no se usa GeoIP ni red.
- Idioma inicial `en_US.UTF-8` y teclado `us` provienen del live (Arch base);
  `guessLayout: true` y el locale del live permiten el valor inicial; ambos
  son configurables en la UI antes de instalar.
- Arch usa `initcpiocfg` + `initcpio` (mkinitcpio), no los módulos Debian
  `initramfscfg`/`initramfs`. `shellprocess@zankouria-kernel` copia antes el
  kernel del medio live: archiso deja `vmlinuz-linux` fuera de `airootfs.sfs`
  (en `/run/archiso/bootmnt/zankouria/boot/x86_64/vmlinuz-linux`), por lo que
  sin esa copia `mkinitcpio -p linux` falla con
  `ERROR: Invalid option -k -- '/boot/vmlinuz-linux' must be readable`.
- **`/boot` en BIOS/UEFI:** `partition.conf` define `efi.mountPoint: /boot`
  (ESP 1 GiB recomendado) y `bootloader.conf` usa systemd-boot en UEFI y GRUB
  en BIOS. En BIOS `$ROOT/boot` es el directorio `/boot` de la raíz ext4; en
  UEFI es el ESP montado en `/boot` por el módulo `mount`. El script copia a
  `$ROOT/boot/vmlinuz-linux` (0644), por lo que en ambos casos
  `mkinitcpio -p linux` lee `/boot/vmlinuz-linux` y escribe
  `/boot/initramfs-linux.img` en la misma partición que usará el bootloader.
  En particionado manual con systemd-boot el ESP debe montarse en `/boot`
  (coherente con `partition.conf`/`bootloader.conf`); no se cambian montajes
  ni bootloader fuera de esta configuración.
- En UEFI se instala systemd-boot (`efiBootLoader: "systemd-boot"`); en BIOS
  el módulo oficial `bootloader` cae a GRUB (`install_grub` con `i386-pc`),
  igual que el preset Archinstall 4.5. `grubcfg` prepara `/etc/default/grub`
  para BIOS/GRUB.
- Particionado: `initialPartitioningChoice: none`, todos los discos visibles,
  `allowManualPartitioning: true`, sin auto-borrado; el resumen y
  `prompt-install: true` muestran disco/layout a destruir y exigen
  confirmación explícita. `disable-cancel-during-exec: true` evita cancelar a
  mitad de la escritura.
- `users.conf` crea un usuario con `sudo` por `wheel`, contraseña y contraseña
  de root propias (no se reutiliza por defecto), sin autologin y con requisitos
  fuertes (`libpwquality`, longitud 8–64). `removeuser.conf` borra el usuario
  live `zankouria`; el nombre está prohibido para el usuario nuevo.
- `finalize-target.sh` sanea también `[Autologin] User=` en
  `/etc/sddm.conf*` heredado del live, retira drop-ins live de autologin
  serial/getty y desenmascara únicamente los symlinks exactos a `/dev/null` de
  las unidades enmascaradas por el live (`sshd.service`, `sshd.socket`,
  `getty@tty1.service`, `serial-getty@ttyS0.service`). El destino Calamares no
  hereda la máscara `serial-getty@ttyS0` del live; Archinstall tampoco la
  tiene. Cualquier configuración legítima (archivo regular o symlink a otra
  unidad) se conserva sin tocar y se verifica que no quede máscara live.
- `packages.conf` no ejecuta red ni `pacman -Sy`: los paquetes Base/Zankouria
  se consumen del airootfs live copiado por `unpackfs`, incluidos `firefox`
  (`MPL-2.0`, FOSS) como navegador predeterminado, `firefox.desktop` y las
  asociaciones HTTP/HTTPS/text/html en `/etc/xdg/mimeapps.list`,
  `/etc/skel/.config/mimeapps.list` y `/etc/xdg/kdeglobals`. La limpieza de
  paquetes live-only (`archiso`, `mkinitcpio-archiso`, `mkinitcpio-nfs-utils`,
  `nbd`, `archinstall`, `calamares`/`zankouria-calamares`,
  `zankouria-calamares-config`, `syslinux`, `zankouria-keyring`) se hace con
  `pacman -R` explícito en `finalize-target.sh`; no se usa `-Rs` para no
  arrastrar dependencias necesarias como `mkinitcpio`. `verify_target` falla
  cerrado si falta `firefox`, `firefox.desktop` o alguna asociación por
  defecto.
- Sin modo desatendido en producción: no se activa `autoProceed` ni
  `dont-chroot`. Las pruebas se realizan en QEMU con disco desechable
  (`calamares -d`), nunca en el host; ver `PRUEBAS.md`.

## Contrato de microcódigo (`install-microcode.sh`)

- Se ejecuta en el chroot destino (`shellprocess`, `dontChroot: false`).
- Consume primero el helper `/usr/lib/zankouria/hardware/ucode-select`
  (instalado por `zankouria-base`) si existe y devuelve `intel-ucode`,
  `amd-ucode` o `none`; si no existe,
  replica su semántica (systemd-detect-virt, flag `hypervisor`, DMI).
- VM (`systemd-detect-virt`, `hypervisor` en `/proc/cpuinfo` o DMI de
  hipervisor conocido): elimina `intel-ucode` y `amd-ucode` si existen; el
  microcódigo lo gestiona el host. Misma semántica que Archinstall 4.5.
- Bare metal `GenuineIntel`: deja solo `intel-ucode`; `AuthenticAMD`: deja
  solo `amd-ucode`; vendor desconocido: deja ninguno (`none`), nunca ambos.
- Si el paquete deseado no está instalado en el airootfs, lo instala solo
  desde `/opt/zankouria/iso-repo/x86_64/<pkg>-*.pkg.tar.zst` si existe un
  único archivo regular y su `.sig`; verifica la firma con
  `pacman-key --verify` antes de `pacman -U`. Si no hay fuente, falla.
- Al final verifica que no estén ambos paquetes.

## Contrato de kernel live (`install-kernel.sh`)

`shellprocess@zankouria-kernel` (`dontChroot: true`) ejecuta
`/usr/lib/zankouria/calamares/install-kernel.sh "${ROOT}"` en el host live
antes de `initcpiocfg`/`initcpio`:

- Valida la raíz destino (absoluta, no `/`, sin symlink, con `/etc/pacman.conf`
  y `/etc/mkinitcpio.d/linux.preset` regulares y `/usr/bin`).
- Localiza el kernel de forma estricta: ruta primaria
  `/run/archiso/bootmnt/zankouria/boot/x86_64/vmlinuz-linux`; si no existe,
  fallback controlado `/run/archiso/bootmnt/*/boot/*/vmlinuz-linux` con
  exactamente un candidato. Rechaza symlinks en el archivo o componentes,
  archivos no regulares/ilegibles/vacíos, rutas fuera de `bootmnt` y cabeceras
  inválidas. Valida cabecera `MZ` + `HdrS` en 0x202 (bzImage con stub EFI de
  Arch x86_64) o `ELF`; no usa `/mnt` del host ni descarga.
- Crea `$ROOT/boot` si falta (0755, rechazando symlink), copia a un temporal
  en el mismo directorio con `cp`, fija `0644`, verifica tamaño/cabecera y
  mueve atómicamente con `mv -f` a `$ROOT/boot/vmlinuz-linux`. No deja
  temporales en caso de fallo.
- Retira del destino `/etc/mkinitcpio.conf.d/archiso.conf` (drop-in live
  heredado del airootfs por `unpackfs`) antes de `initcpiocfg`/`initcpio` y de
  `kernel-install` (systemd-boot): sin este paso `mkinitcpio` generaba un
  initramfs con hooks `archiso` que no encontraba el medio live y el sistema
  UEFI caía en emergencia. Rechaza drop-in no regular o symlink; `finalize`
  también lo limpia/verifica como salvaguarda.
- `mkinitcpio -p linux` (módulos `initcpiocfg`/`initcpio`) lee entonces
  `/boot/vmlinuz-linux` y genera `/boot/initramfs-linux.img`.

## Contrato de selección pendiente (`write-profile-selection.sh`)

`shellprocess@zankouria-profiles` se ejecuta en el host live con `${ROOT}`
como argumento (`dontChroot: true`). Valida que la raíz es absoluta, no es `/`,
no es symlink y tiene `/etc`; escribe de forma atómica:

- `/etc/zankouria/profile-selection.json` (root:root 0644): contrato de
  selección de perfiles con `schema_version: "1.0"`,
  `kind: "zankouria.profile-selection"`, `status: "empty"`,
  `source: "calamares"`, `created_at` UTC, `profiles: []`,
  `options.include_optional: false`, `notes` informativo.
- `/etc/zankouria/perfiles-pendientes.txt` como aviso legado.

No toca `/var/lib/zankouria/profiles/` (registro de estado real) ni resuelve
perfiles (sin duplicar el resolver central).

## Contrato de finalización (`finalize-target.sh`)

Se ejecuta en el host live con la raíz destino como argumento; rechaza `/`,
rutas relativas, symlinks y raíces sin `/etc/pacman.conf` o `/usr/bin`.

1. Invoca `/usr/local/bin/zankouria-sanitize-installed-pacman "$ROOT"`
   (helper de saneo de pacman del live) y verifica `pacman.conf`: sin `[zankouria]`, sin
   `file:///opt/zankouria` **en líneas activas** (ignora líneas comentadas
   `^[[:space:]]*#` y comentarios tras espacios), sin
   `TrustAll`/`Never`/`SigLevel` `Optional` standalone, con
   `SigLevel = Required DatabaseOptional`,
   `LocalFileSigLevel = Required`, `RemoteFileSigLevel = Required`,
   `[options]`, `[core]`, `[extra]`, `Include = /etc/pacman.d/mirrorlist`;
   mirrorlist con `Server = https?://` en línea activa (sin
   `file:///opt/zankouria` activo); `/etc/zankouria/repo-status.txt` no vacío.
2. Sanea autologin SDDM heredado del live, retira drop-ins serial/getty y
   **desenmascara** las unidades que el live enmascara con symlink exacto a
   `/dev/null` (`sshd.service`, `sshd.socket`, `getty@tty1.service`,
   `serial-getty@ttyS0.service`): solo borra el symlink si su destino es
   exactamente `/dev/null`; si la ruta es un archivo regular, directorio o
   symlink a otro destino (configuración legítima), no se toca. Si el symlink
   no se puede retirar, falla cerrado. `verify_target` falla si queda cualquier
   symlink `-> /dev/null` en esas unidades o drop-ins `autologin.conf` live.
   El perfil live mantiene sus máscaras de hardening intactas.
3. Retira paquetes live-only con `pacman -R --noconfirm` (sin `-Rs`; si un
   paquete inesperado depende de uno a retirar, falla cerrado): instaladores
   (`archinstall`, Calamares/config/keyring dev), utilidades live-only
   (`squashfs-tools`, `rsync`, `arch-install-scripts`, `syslinux`), cadenas de
   desarrollo/QA del live (`git`, `python-pip`, `uv`, `grim`) y dependencias
   exclusivas de instaladores/live (`kpmcore`, `yaml-cpp`, `libpwquality`,
   `cracklib`, `python-pyparted`, `perl-error`/`perl-mailtools`/`perl-timedate`,
   `zlib-ng`, `jemalloc`, `python-*` exclusivos de `archinstall`/`python-pip`).
   Retira también archivos/launchers live-only (incluidos los dos
   lanzadores `zankouria-install-calamares.desktop` y
   `zankouria-archinstall.desktop` que `users` copió de `/etc/skel/Desktop`
   al home del usuario nuevo antes de finalizar; solo se borran esos nombres
   exactos y se conserva cualquier otro `.desktop` del usuario),
   `/etc/sudoers.d/10-zankouria-live`, unidad/symlink de
   `zankouria-dev-key.service`, copia del helper y clave dev si existieran;
   limpia `/opt/zankouria/{repo,buildrepo,iso-repo}` en destino si son
   directorios reales.
4. Reinicia el keyring destino a Arch oficial: borra `/etc/pacman.d/gnupg` y
   ejecuta `pacman-key --init && pacman-key --populate archlinux` en chroot
   (sin red; requiere `archlinux-keyring`), eliminando claves dev.
5. Ejecuta `systemctl set-default graphical.target`.
6. Verifica `/etc/zankouria/profile-selection.json` y el aviso legado
   escritos por `shellprocess@zankouria-profiles`, `/etc/mkinitcpio.conf` con
   hook `microcode` (helper `/usr/lib/zankouria/hardware/mkinitcpio-check` o
   grep), paquetes Base y Zankouria en destino, ausencia de
   Calamares y de clave dev, y que no estén ambos microcódigos.

## Dependencias y contrato con otros componentes

- `zankouria-calamares` (`provides=('calamares')`): binario
  `/usr/bin/calamares` y módulos oficiales; este paquete no toca sus archivos.
- `zankouria-branding`: componente
  `/usr/share/calamares/branding/zankouria/` con `branding.desc`, `qss` e
  imágenes; sin duplicar artwork. `branding.desc` debe declarar la clave
  obligatoria `slideshow` (lista de imágenes o QML existente); sin ella
  Calamares 3.4.3 aborta con `key not found: slideshow`. El branding de
  `zankouria-branding` main ya incluye `slideshow: []`.
- ISO live: debe incluir instalados en el airootfs los paquetes
  Base/KDE/SDDM/red/Bluetooth/hardware/Zankouria (`zankouria-profiles` y
  demás), `intel-ucode` y `amd-ucode`, el helper
  `/usr/local/bin/zankouria-sanitize-installed-pacman`, mirrorlist con
  `Server = https://...` y `zankouria-calamares-config`; no debe copiar
  `iso/calamares` legado. El paquete upstream real es `zankouria-calamares`
  (`provides=('calamares')`); `packages.x86_64` debe resolverlo
  explícitamente o por provide.
- Base/hardware: nombres de paquetes hardware/firmware/servicios; el script
  de microcódigo replica la semántica de Archinstall 4.5 y se reconcilia con
  `zankouria-base`.
- Archinstall/live: mismo saneo de pacman destino y mismo JSON de selección
  vacía (`source: "calamares"`), sin autologin root serial, sin claves dev ni
  sudoers NOPASSWD que se copien al destino; usuario live `zankouria` (usado
  por `removeuser`).
- Pruebas QEMU: VMs desechables BIOS/UEFI; log `/var/log/Calamares.log` en
  destino. La evidencia QEMU 4/4 experimental existente pertenece al ciclo
  previo sobre ISO experimental no pública; en el ciclo post-fusión no se
  generó ISO nueva (build bloqueado fail-closed INC-04-01..04) ni se ejecutó
  QEMU post-fusión (BLOCKED).

## Empaquetado reproducible

`update-tarball.sh` genera el tarball con Python stdlib: construye un `.tar`
GNU con entradas ordenadas, directorios `0755`, archivos `0644`/`0755`,
`uid=gid=0`, `uname=gname` vacíos y `mtime=1767225600`, y lo envuelve en un
gzip con cabecera `mtime=0`, sin nombre y bloques stored (sin depender de
`tar`, `gzip`, `zlib`, `umask` ni locale del entorno). El test regenera el
tarball con umasks `022`, `002` y `077` y exige igualdad byte a byte con el
versionado; tras regenerar hay que actualizar `sha256sums` del PKGBUILD y
`.SRCINFO` (`makepkg --printsrcinfo > .SRCINFO`).

## Limitaciones

- La validación local de este paquete es estática (YAML, claves, `bash -n`,
  tests unitarios de scripts y empaquetado). La instalación real en QEMU/hardware
  no se ha ejecutado en el ciclo post-fusión: no hubo ISO nueva (build bloqueado
  fail-closed INC-04-01..04) y QEMU post-fusión quedó BLOCKED. La evidencia QEMU
  experimental 4/4 existente es del ciclo previo sobre una ISO no pública.
- El paquete upstream `zankouria-calamares` 3.4.3-1 está presente en packages
  main (PR #17 fusionada); la validación en ejecución con `calamares --version` /
  `calamares -d` corresponde a la prueba de instalación QEMU/hardware, no a esta
  validación estática.
- `zankouria-keyring` (dev) no debe estar en la ISO live; si por error
  existiera, el destino lo retira y reinicia el keyring, pero la ISO debe
  corregirse en origen. La clave pública dev que la ISO live copia en
  `/usr/share/zankouria/keys/zankouria-dev.gpg` se retira del destino y el
  keyring destino se regenera solo con Arch oficial.
- El `branding.desc` de `zankouria-branding` debe mantener `slideshow`; sin esa
  clave Calamares 3.4.3 aborta con `key not found: slideshow`. El branding de
  main ya la incluye (`slideshow: []`).
- No hay repositorio Zankouria de producción (ZK-030/ZK-031): el destino
  queda con repos oficiales Arch y sin `[zankouria]`; los paquetes Zankouria
  instalados son los del live. No se inventan URLs ni claves.
- El mirrorlist destino se hereda del live y se valida; debe contener al menos
  un `Server = https://...` oficial. Si el live no lo aporta, la instalación
  falla cerrado.
