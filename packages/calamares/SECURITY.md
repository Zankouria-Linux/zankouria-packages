# Hallazgos de seguridad — Calamares 3.4.3 upstream

Revisión estática del tarball oficial `calamares-3.4.3.tar.gz` (SHA-256
`144cbbf6bdcebfb21685950db4f0777218519df095f62f4aa392f28348110d18`).
Calamares se ejecuta como root (vía `pkexec`, política
`io.calamares.calamares.pkexec.run`, `allow_active=auth_admin`), por lo que
cada módulo privilegiado forma parte del límite de confianza. El paquete no
modifica código upstream; estas notas guían la configuración
`zankouria-calamares-config` y la revisión de seguridad.

## Ejecución de shell y procesos

- `shellprocess` (`src/modules/shellprocess/ShellProcessJob.cpp` +
  `src/libcalamares/utils/CommandList.cpp`) ejecuta cada comando con
  `/bin/sh -c <comando>` (en host o `chroot <root> /bin/sh -c` según
  `dontChroot`), expandiendo `${ROOT}`, `${USER}`, `${LANG}` y `gs[...]` con
  `expandMacrosShellQuote` antes de pasarlo al shell. La configuración
  (`script`) es root-owned en `/etc/calamares/modules/`; cualquier valor
  derivado de datos no confiables (nombres de usuario, etc.) interpolado en
  `script` es inyección de comandos root. **Recomendación para la configuración
  Zankouria:** usar listas de argumentos/`contextualprocess` con comandos
  literales y nunca
  interpolar entradas del usuario en `shellprocess`; revisar cada script.
- `contextualprocess` usa el mismo `CommandList` (`/bin/sh -c`) y ramifica por
  valores de GlobalStorage; misma advertencia de interpolación.
- `bootloader` (`src/modules/bootloader/main.py`) ejecuta varios
  `check_target_env_call(["sh", "-c", "ZPOOL_VDEV_NAME_PATH=1 " + " ".join(...)])`
  con valores de configuración (`grubInstall`, `grubMkconfig`, `grubProbe`,
  etc.) y datos de GlobalStorage; también usa `subprocess` en host. La
  configuración es root-owned; no debe permitir valores controlados por el
  usuario final. `efiBootMgr`/`grubInstall` deben ser rutas/binarios fijos.
- `finished` (`src/modules/finished/Config.cpp`) ejecuta
  `QProcess::execute("/bin/sh", {"-c", m_restartNowCommand})` con la cadena de
  configuración `restartNowCommand`; fijarla a un comando literal seguro
  (`systemctl reboot`/`shutdown -r now`), no editable por usuario.
- `displaymanager` (`src/modules/displaymanager/main.py`) usa `os.system()` con
  interpolación de cadenas (`sed -i ...` con `root_mount_point` y nombres de
  sesión/greeter). Los valores vienen de configuración y del sistema destino;
  evitar nombres no confiables y revisar la configuración de SDDM/LightDM.
- `users` (`CreateUserJob.cpp`) usa `sh -c` para expandir globs al preservar
  home (`mv -f /home/<login>/.* ...`) con `loginName` validado por Calamares;
  `SetPasswordJob` llama `usermod -p` con hash generado (no `passwd` por
  stdin). `MiscJobs` escribe `/etc/sudoers.d/10-installer` con el grupo
  configurado (`sudoersGroup`) y `sudoStyle`; la configuración Zankouria debe
  fijar `sudoersGroup: wheel` (o vacío para no crear sudoers) y no usar estilos
  amplios innecesarios.
- `keyboard` (`src/modules/keyboard/Config.cpp`) ejecuta `setxkbmap` y
  `sudo -u #<uid> gsettings ...` en la sesión live; `plasmalnf` también usa
  `sudo` (omitido en este build). `sudo` en live debe estar disponible solo de
  forma interactiva/limitada (ver hardening live).
- `packages` (`src/modules/packages/main.py`) ejecuta el backend configurado;
  para Arch, `pacman -S --noconfirm ...` (con `--needed` opcional y
  `--disable-download-timeout` opcional). No añade `--skipinteg`; la seguridad
  de firmas depende de `pacman.conf` destino. No configurar `backend: pamac`
  (borra `db.lck` en `Pmac.del_db_lock`).
- `unpackfs` usa `mount`, `umount`, `unsquashfs`, `rsync` (argv, sin shell);
  `unpackfsc` usa `unsquashfs`, `fsarchiver`, `tar`, `dump.erofs`, `fsck.erofs`
  con `Calamares::Utils::Runner` (argv). Validar rutas de origen y no aceptar
  imágenes no firmadas en la ISO.
- `mount` usa `mount`/`umount`/`btrfs`/`chcon` con argv; `rawfs` usa `e2fsck`,
  `resize2fs`, `blkid`; `partition` y `fsresizer` delegan en KPMcore y
  `lsblk`/`mount`/`xfs_admin`/`blkid` (argv). Son módulos destructivos por
  diseño: la confirmación de disco a destruir y la revisión de la selección
  corresponden a la UI/configuración Zankouria, no al paquete upstream.
- `locale` ejecuta `timedatectl` en host; `services-systemd` ejecuta
  `systemctl` dentro del target; `machineid` ejecuta
  `systemd-machine-id-setup --root=...` y `dbus-uuidgen --ensure`.
- `tracking` es opt-in por configuración; puede enviar datos a un servidor
  externo (el test upstream `test_libcalamaresuipaste` contacta
  `termbin.com`). **No habilitar `tracking`** en Zankouria salvo decisión
  explícita de privacidad.
- `netinstall` descarga listas de paquetes/URLs desde la configuración; no
  usarlo con URLs no confiables; `packagechooser` no ejecuta comandos por sí
  mismo, pero puede alimentar `packages`/`shellprocess`.

## Privilegios y Polkit

- `io.calamares.calamares.policy` autoriza `pkexec /usr/bin/calamares` a
  usuarios activos con `auth_admin` (`allow_any=no`, `allow_inactive=no`,
  `allow_active=auth_admin`, `allow_gui=true`). Es la política estándar de
  upstream; requiere agente Polkit en la sesión live.
- `calamares.desktop` usa `Exec=sh -c "pkexec calamares"`; no ejecutar
  Calamares como root directo desde autostart ni como usuario sin agente
  Polkit.
- `DEBUG_PARTITION_UNSAFE` está `OFF` y `DEBUG_PARTITION_BAIL_OUT` `ON` en
  este build (no se pasan flags de depuración). No recompilar con
  `DEBUG_PARTITION_UNSAFE=ON` en producción.
- `INSTALL_CONFIG=OFF`: no se instalan `settings.conf` ni `.conf` de ejemplo
  upstream; toda la configuración activa es responsabilidad de
  `zankouria-calamares-config` (revisada y root-owned `0644`/`0755`).
- El paquete no incluye claves, secretos ni scripts remotos; no usa
  `--skipinteg` ni fuentes AUR/GitHub archivado.
