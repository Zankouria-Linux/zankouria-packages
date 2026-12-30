# zankouria-packages

PKGBUILDs y fuentes propias de Zankouria Linux. Este repositorio contiene solo
código fuente y metadatos de empaquetado; los binarios se generan en el
repositorio de build (`zankouria-linux`) y no se versionan aquí.

## Contenido

| Ruta | Paquete |
|---|---|
| `packages/core/zankouria-base/` | Identidad del sistema, defaults, dependencias hardware base y helpers de microcódigo |
| `packages/keyring/zankouria-keyring/` | Clave pública de desarrollo (no es ancla de producción) |
| `packages/tools/zankouria-cli/` | CLI `zankouria` (`welcome`, `profile`, `doctor`, `system`, `gpu`, `repo`; Python + `python-yaml`, `zankouria-profiles` y `kdialog`) |
| `packages/profiles/zankouria-profiles/` | Snapshot determinista del catálogo, manifiestos de perfiles, schema y validador central instalados en `/usr/share/zankouria/profiles/` |
| `packages/calamares/` | `zankouria-calamares` 3.4.3-1 (`provides=('calamares')`): binarios y módulos upstream Calamares |
| `packages/calamares-config/` | `zankouria-calamares-config`: configuración `/etc/calamares` y hooks de destino |
| `packages/tools/license-audit/` | `license-audit`: auditoría offline de licencias y SBOM experimental (PR #30 fusionada) |
| `packages/tools/hardware-probe/` | `hardware-probe`: sonda de hardware de solo lectura (PR #31 fusionada) |
| `tests/unit/` | Pruebas unitarias de CLI, perfiles y validadores propios |
| `tests/ci/` | Contratos de perfiles, validación pacman/offline bundle, Calamares, snapshots, hardware-probe, license-audit y coherencia documental |

Estado post-fusión de `main`: `deec668d19775bfd3280bd5792daf405415279e2` con las 12 PRs del
ciclo (#22–#31) fusionadas y 0 PRs abiertas. Los docs de producto y las herramientas
experimentales anteriores están presentes en este checkout.

## Pruebas

```bash
make test
make test-coverage
python3 -m unittest discover -s tests/ci -p 'test_*.py' -v
make validate
make validate-pacman
make validate-offline-bundle
```

`make test` ejecuta `tests/unit/`. `tests/ci/` cubre perfiles, validadores,
Calamares/configuración, contratos pacman/offline-bundle, snapshots, hardware-probe,
license-audit y coherencia documental; el snapshot combinado de la PR #23 ya está integrado
en `main` y `tests/ci/test_zankouria_profiles_package.py` valida su igualdad byte a byte.
`make validate` comprueba la sintaxis de los PKGBUILDs con `makepkg --printsrcinfo`, ejecuta
`make validate-pacman` sobre los fixtures representativos de `tests/ci/fixtures/pacman/` y
valida el bundle offline de referencia con `make validate-offline-bundle`; no construye
paquetes.

## Build reproducible

El build completo se orquesta desde `zankouria-linux` con
`dependencies.lock`, que fija el commit exacto de este repositorio. El lock de linux `main`
sigue fijando packages `5ea69455d2b12e06dc7cd2cdbc0d6fbdeb517785` (H-01 abierta) frente a este
`main` `deec668d19775bfd3280bd5792daf405415279e2`; el resync está propuesto en una rama local
del ciclo, no fusionado en `main`. El build post-fusión de linux queda además bloqueado
fail-closed (INC-04-01: `hardware-probe` no está en el conjunto esperado de linux main).

## Contrato clean-chroot (stub fail-closed, no operativo)

`.github/workflows/clean-chroot-build.yml` sigue siendo un stub hosted
deshabilitado: solo `workflow_dispatch`, sin runner self-hosted, secretos,
Docker, privilegios ni build; el job ejecuta `preflight` (que valida la
politica de `pacman.conf` sobre el fixture representativo versionado) y falla
siempre en `gate`. No invoca `validate-snapshot`, no lee el snapshot local y
clean-chroot no es operativo; `release_ready=false`.

`.github/workflows/scripts/clean_chroot_contract.py` expone
`validate-pacman-conf` y lo usa tambien en `preflight`; la validacion hosted
no-release (`ci.yml` -> `make validate` -> `validate-pacman`) ejecuta el
validador real sobre `tests/ci/fixtures/pacman/upstream.conf` y
`zankouria.conf` con DBs sinteticas fijadas en `checksums.sha256`. Un
`pacman.conf` invalido, un validador ausente o una excepcion fallan cerrado.
Ademas valida `pacman.conf` de forma estricta dentro de
`validate-snapshot --stage hashes` (offline/tests):
`[options]` cerrada (`Architecture=x86_64`, `SigLevel`, `LocalFileSigLevel` y
`RemoteFileSigLevel=Required`, `GPGDir`/`DBPath`/`CacheDir`/`LogFile`/`HookDir`
absolutos, normalizados y aislados, sin `Include`/`RootDir`/`XferCommand`/
`CacheServer`, valores desconocidos ni duplicados); `[core]` y `[extra]`
obligatorios con `SigLevel = Required DatabaseOptional` y DB `<repo>.db`
presente en el snapshot y fijada en `checksums.sha256` (la DB upstream no
tiene `.sig`); `[zankouria]` opcional con `SigLevel = Required DatabaseRequired`;
`Server` solo `file:///arch-snapshot/repos/$repo/os/$arch` o la ruta literal
del repo; se rechazan `TrustAll`, `Never`, `Optional` de paquete, overrides que
debiliten la politica, repos inesperados, placeholders y rutas no permitidas.
Esta validacion no acredita firmas ni procedencia ni autoriza release.

### Contrato offline bundle v1.0 (`validate-offline-bundle`)

Para el layout real de Linux, donde `pacman.conf` no pertenece al snapshot
verificado, `clean_chroot_contract.py validate-offline-bundle` consume un
bundle autocontenido con dos areas disjuntas: `snapshot/` (solo
`ARCH-SNAPSHOT.json`, `checksums.sha256`, `repos/`, keyring fijado, paquetes y
`.sig`; nunca `pacman.conf`) y `config/` (`pacman.conf`, `mirrorlist.conf`,
`keyring.conf` y `verification.json` opcional). `OFFLINE-BUNDLE.json` declara
esquema cerrado, identidad, dominio, procedencia, membresia y SHA-256 de
`arch-snapshot.lock` y de cada archivo de configuracion;
`arch-snapshot.lock` fija el manifiesto y los checksums del snapshot. El
validador rechaza faltantes, extras, symlinks, duplicados, contradicciones,
dominio incorrecto, hashes alterados y violaciones de la politica
`pacman.conf` (upstream `[core]`/`[extra]` `Required DatabaseOptional` con DBs
fijadas; `[zankouria]` `Required DatabaseRequired`; `Architecture=x86_64`;
rutas keyring/mirrorlist aisladas; sin `TrustAll`/`Never`/`Optional` ni
`Include`/servidores remotos). Por defecto opera en etapa `hashes`, que **no**
acredita procedencia, firmas criptograficas ni release (`release_ready=false`);
las etapas `provenance`/`authorized` reutilizan el verificador externo fijado
por SHA-256. El layout legado con `pacman.conf` dentro del snapshot/fixtures
sigue admitido por `validate-snapshot` y `validate-pacman-conf`.

## Fuentes autocontenidas

`zankouria-cli` declara un único `zankouria-cli-0.1.0.tar.gz` versionado en su
directorio. El tarball contiene `zankouria`, `zankourialib/`, `completions/`,
`autostart/zankouria-welcome.desktop`, `zankouria-welcome-autostart` y
`NOTICE`, y se regenera de forma determinista y portable (sin depender de
versiones de `tar`/`gzip`/`zlib`: ustar POSIX fijo + gzip con bloques deflate
almacenados y cabecera/mtime/owner/permisos fijos) desde la raíz del
repositorio:

```bash
python3 packages/tools/zankouria-cli/build-tarball.py
sha256sum packages/tools/zankouria-cli/zankouria-cli-0.1.0.tar.gz
```

Si cambia el tarball, actualiza `sha256sums` en el PKGBUILD y regenera
`.SRCINFO` con `makepkg --printsrcinfo > .SRCINFO`.

`zankouria-keyring` mantiene `sha256sums=('SKIP')` porque
`zankouria-dev.gpg` es una clave de desarrollo generada fuera de Git con
`repositories/scripts/make-dev-key.sh`; no se versiona y no es un ancla de
producción. El reemplazo de ZK-030 debe versionar la clave pública de
producción y fijar su `sha256sums` real.

## Perfiles (`zankouria-profiles`)

`zankouria-profiles` empaqueta un snapshot determinista del árbol `profiles/`
en `packages/profiles/zankouria-profiles/zankouria-profiles-0.1.0.tar.gz`
(`sha256sums` reales) con `snapshot-manifest.json` (archivos, permisos, hashes,
tarball y validator final) y lo instala en `/usr/share/zankouria/profiles/`
junto con `NOTICE` en `/usr/share/licenses/zankouria-profiles/`. Declara
`depends=('python' 'python-yaml')` para el validador central y no depende de
`zankouria-cli`, Git, worktrees, `$startdir` ni red.

El validator empaquetado y el snapshot se regeneran de forma determinista desde
`profiles/` con `packages/profiles/zankouria-profiles/update-snapshot.sh`; el SHA-256 vigente
del validador y el manifiesto quedan en `snapshot-manifest.json` y `PKGBUILD`. El snapshot
combinado vigente en la rama integrada del ciclo es de 135 archivos (M-11 + Firefox +
drop-ins loopback de Local LLM), catálogo 261 paquetes (0 Unknown de catálogo; L-14 abierto
por composición), tarball `c3a60ad55a80b1ea84b468148fc91a47680a24a1a228571e1dd7756fc0e48b3f`,
`combined_tree_sha256` `a988d8fa041c5cbfe3b63aafd6f08f938db113ff5bef484453bc6e67c087d3ef`
y validator `51ce4c7c459ddb1ba1461360b74b382e6e2c09308a01302e34f521297d99e06f` (ver
`snapshot-manifest.json`). El test propio exige igualdad byte a byte entre el árbol
`profiles/` local, el snapshot empaquetado y el validator. Ante cambios en `profiles/`,
regenerar tarball/manifiesto, `sha256sums` y `.SRCINFO`:

```bash
packages/profiles/zankouria-profiles/update-snapshot.sh
# actualizar sha256sums[0] en packages/profiles/zankouria-profiles/PKGBUILD
( cd packages/profiles/zankouria-profiles && makepkg --printsrcinfo > .SRCINFO )
python3 -m unittest tests/ci/test_zankouria_profiles_package.py -v
```

## Licencias

Cada paquete conserva su licencia y su `NOTICE`. No se aceptan binarios
propietarios en este repositorio.
