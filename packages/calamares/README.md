# zankouria-calamares (Calamares upstream package)

Paquete Arch Linux del upstream **Calamares 3.4.3** para Zankouria Linux.
Instala únicamente binarios, bibliotecas, módulos y recursos upstream; la
configuración Zankouria (`settings.conf`, módulos, branding) pertenece a
`zankouria-calamares-config` en `/etc/calamares`.

- Directorio: `packages/calamares/`
- Nombre de paquete: `zankouria-calamares` (contrato de paquete; `provides=('calamares')`)
- Versión: `3.4.3-1`
- Arquitectura validada: `x86_64`
- Licencia agregada: `GPL-3.0-or-later`, `LGPL-3.0-or-later`, `LGPL-2.1-only`,
  `BSD-2-Clause`, `MIT`, `CC-BY-4.0`, `CC0-1.0` (conjunto REUSE del upstream;
  textos en `/usr/share/licenses/zankouria-calamares/`)

## Fuente oficial y verificación (2026-12-17)

- Repositorio oficial actual: <https://codeberg.org/Calamares/calamares>
  (rama por defecto `calamares`). El antiguo GitHub
  `https://github.com/calamares/calamares` está **archivado** (verificado por
  API GitHub `archived: true`); no se usa como fuente.
- Release estable: `v3.4.3` (publicada 2026-09-10, tag commit
  `af2eaf829b7c60ae5b69b9fe68f9158dc98d3331`).
- Tarball oficial:
  `https://codeberg.org/Calamares/calamares/releases/download/v3.4.3/calamares-3.4.3.tar.gz`
  SHA-256 `144cbbf6bdcebfb21685950db4f0777218519df095f62f4aa392f28348110d18`
  (coincide con el publicado en las notas del release Codeberg).
- Firma GPG separada:
  `https://codeberg.org/Calamares/calamares/releases/download/v3.4.3/calamares-3.4.3.tar.gz.asc`
  SHA-256 `4319b5104dd2e9545665fefdf475a4e88452f77f2ae7b5d70f695398226fc016`.
  Firma válida de `6D0837841C068A233F24127B14B6CC381BC256D6` (subclave de
  firma ed25519 creada 2026-02-03, vigente hasta 2027-02-28), primaria
  `00ACD15E25A79FEE028B0EE57FEA3DA6169C77D6` (Adriaan de Groot, mantenedor
  upstream). Clave pública obtenida del perfil Codeberg del mantenedor
  (`https://codeberg.org/adridg.gpg`, indicado en `ci/RELEASE.md` upstream) y
  contrastada con `https://keys.openpgp.org/vks/v1/by-fingerprint/...`; la
  página <https://calamares.io/about/> documenta la clave de firma.
- `validpgpkeys` usa la huella de la clave **primaria**
  (`00ACD15E25A79FEE028B0EE57FEA3DA6169C77D6`) porque `makepkg` compara el
  campo `VALIDSIG` de la primaria cuando firma una subclave. `makepkg` falla
  cerrado si la clave pública no está importada en el keyring del builder; no
  se usa `--skipinteg` ni `SKIPPGPCHECK`.
- `sha256sums` fija tanto el tarball como el `.asc` (sin `SKIP`).
- AUR u otros terceros no se usan como autoridad ni fuente.

## Dependencias

`depends` cubre las bibliotecas enlazadas directamente (`readelf -d` sobre
todos los ELF instalados) y herramientas base usadas por los módulos:
Qt6 Base/Declarative/SVG, KF6 CoreAddons/Crash/I18n/WidgetsAddons, KPMcore,
libparted, libpwquality, ICU, libxcrypt, Python 3 (enlace embebido, pybind11
incluido en upstream), yaml-cpp, libglvnd, polkit (`pkexec`), bash (`/bin/sh`),
systemd (`systemctl`/`timedatectl`/`bootctl`), util-linux (`mount`/`umount`/
`blkid`/`lsblk`/`hwclock`), pacman (módulo `packages` backend pacman), shadow
(`useradd`/`usermod`/`groupadd`), dbus (`dbus-uuidgen`), tzdata.

`makedepends`: cmake, ninja, extra-cmake-modules, gettext, qt6-base,
qt6-declarative, qt6-svg, qt6-tools (`lrelease6`/Qt6LinguistTools), yaml-cpp,
kcoreaddons, kcrash, ki18n, kwidgetsaddons, polkit-qt6, kpmcore, parted,
libpwquality, icu, libxcrypt, python. `WITH_PYBIND11=ON` usa el pybind11
vendorizado en el tarball; no requiere Boost.Python.

`optdepends` documenta herramientas de módulos concretos (mkinitcpio, grub,
efibootmgr, os-prober, rEFInd, dracut, plymouth, squashfs-tools, erofs-utils,
fsarchiver, rsync, NetworkManager, setxkbmap/XKB, sudo, utilidades de
sistemas de archivos, cryptsetup). No se añade AUR ni dependencias no oficiales.
El módulo `zfs` requiere `zfs-utils`, que no estaba en repos oficiales Arch en
la verificación; no se declara ni instala.

## Build y opciones

```bash
makepkg --printsrcinfo > .SRCINFO
# Importar la clave pública upstream en el keyring del builder antes de construir:
gpg --import adridg.gpg   # https://codeberg.org/adridg.gpg
# comprobar: gpg --show-keys --with-fingerprint adridg.gpg
makepkg -f
```

Opciones CMake usadas en `PKGBUILD`: Qt6 (`WITH_QT6=ON`), QML
(`WITH_QML=ON`), Python + pybind11 (`WITH_PYTHON=ON`, `WITH_PYBIND11=ON`),
`INSTALL_POLKIT=ON`, `INSTALL_COMPLETION=ON`, `BUILD_CRASH_REPORTING=ON`,
`INSTALL_CONFIG=OFF`, `BUILD_TESTING=OFF`, prefijo `/usr`, libdir `lib`,
`CMAKE_BUILD_TYPE=None` (flags de makepkg). `INSTALL_CONFIG=OFF` evita que
upstream instale `settings.conf`/`.conf` de ejemplo; el paquete no incluye
configuración Zankouria ni `/etc/calamares`.

No se incluyó `check()` en el PKGBUILD: el build de pruebas upstream
(`BUILD_TESTING=ON`, `QT_QPA_PLATFORM=offscreen`) dio 134/136 en Arch actual;
los 2 fallos son de entorno/versión, no de empaquetado:
`libcalamarespartitionkpmtest` espera el nombre de FS `reiser` (KPMcore
26.12.0 ya no lo lista) y `test_libcalamaresuipaste` depende de la red externa
`termbin.com`. Los resultados se obtuvieron en el entorno de build del paquete; no se
versionan logs de esa ejecución.

## Contenido instalado

- `/usr/bin/calamares`
- `/usr/lib/libcalamares.so*`, `/usr/lib/libcalamaresui.so*`
- `/usr/lib/calamares/libcalamares.so` (symlink para módulos Python)
- `/usr/lib/calamares/modules/<modulo>/` (58 módulos; la lista exacta se obtiene
  del paquete construido)
- `/usr/share/calamares/branding/default/` (branding upstream de ejemplo)
- `/usr/share/calamares/qml/calamares/slideshow/`
- `/usr/share/applications/calamares.desktop` (`Exec=sh -c "pkexec calamares"`)
- `/usr/share/polkit-1/actions/io.calamares.calamares.policy`
- `/usr/share/bash-completion/completions/calamares`
- `/usr/share/man/man8/calamares.8`
- `/usr/share/locale/*/LC_MESSAGES/calamares-*.mo`
- `/usr/include/libcalamares/`, `/usr/lib/cmake/Calamares/` (headers/CMake para
  módulos C++ externos)
- `/usr/share/licenses/zankouria-calamares/*.txt`

Rutas que Calamares upstream espera en ejecución: configuración en
`/etc/calamares/settings.conf`, módulos/config en `/etc/calamares/modules/`,
branding en `/etc/calamares/branding/<nombre>/` (tiene prioridad sobre
`/usr/share/calamares/branding`); config por defecto del módulo en
`/etc/calamares/modules/<modulo>.conf` o `/usr/share/calamares/modules/`.
`zankouria-calamares-config` debe instalar esas rutas.

Módulos omitidos en este build por dependencias opcionales no instaladas:
`interactiveterminal` (KF6Service/KF6Parts) y `plasmalnf` (libplasma).
El resto de módulos upstream están compilados (58). `yaml-schema` tests
deshabilitados porque `python-jsonschema` no está en `makedepends`.

## Seguridad

Ver `SECURITY.md` en este directorio: módulos privilegiados, ejecución de
shell en `shellprocess`/`contextualprocess`/`bootloader`/`finished`,
`os.system` en `displaymanager`, `sudo` en `keyboard`/`plasmalnf`, política
Polkit y recomendaciones para la configuración Zankouria.
