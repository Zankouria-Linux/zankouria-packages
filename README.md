# zankouria-packages

PKGBUILDs y fuentes propias de Zankouria Linux. Este repositorio contiene solo
código fuente y metadatos de empaquetado; los binarios se generan en el
repositorio de build (`zankouria-linux`) y no se versionan aquí.

## Contenido

| Ruta | Paquete |
|---|---|
| `packages/core/zankouria-base/` | Identidad del sistema y defaults |
| `packages/keyring/zankouria-keyring/` | Clave pública de desarrollo |
| `packages/tools/zankouria-cli/` | CLI `zankouria` (Python, stdlib) |
| `packages/profiles/zankouria-profiles/` | Catálogo, manifiestos de perfiles, schema y validador central instalados en `/usr/share/zankouria/profiles/` |
| `tests/unit/` | Pruebas unitarias de la CLI |

## Pruebas

```bash
make test
make test-coverage
make validate
make validate-pacman
make validate-offline-bundle
```

`make validate` comprueba la sintaxis de los PKGBUILDs con
`makepkg --printsrcinfo`, ejecuta `make validate-pacman` sobre los fixtures
representativos de `tests/ci/fixtures/pacman/` y valida el bundle offline de
referencia con `make validate-offline-bundle`; no construye paquetes.

## Build reproducible

El build completo se orquesta desde `zankouria-linux` con
`dependencies.lock`, que fija el commit exacto de este repositorio.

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
directorio. El tarball contiene `zankouria`, `zankourialib/`, `completions/` y
`NOTICE`, y se regenera de forma determinista desde la raíz del repositorio:

```bash
stage="$(mktemp -d)"
mkdir -p "$stage/zankouria-cli-0.1.0"
cp -a packages/tools/zankouria-cli/{zankouria,NOTICE,zankourialib,completions} \
  "$stage/zankouria-cli-0.1.0/"
find "$stage/zankouria-cli-0.1.0" -name __pycache__ -type d -prune -exec rm -rf {} +
tar --sort=name --mtime='@1767225600' --owner=0 --group=0 --numeric-owner \
  --format=gnu -C "$stage" -cf - zankouria-cli-0.1.0 | gzip -n -9 \
  > packages/tools/zankouria-cli/zankouria-cli-0.1.0.tar.gz
rm -rf "$stage"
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

El validator empaquetado es el final de PR #8
(`next/profile-resolver-cli-welcome`, commit
`2f6ee31f5f84abf2fb633d5dcf13ceaa428ab40d`); PR #7 debe integrarse con #8 para
que la CLI y el catálogo instalado compartan exactamente las mismas reglas. El
test propio falla si el árbol `profiles/` local deriva del snapshot y exige
igualdad byte a byte cuando `profiles/validate_profiles.py` local ya coincide
con el empaquetado (post-integración de #8). Ante cambios en `profiles/`,
regenerar tarball/manifiesto, `sha256sums` y `.SRCINFO`:

```bash
packages/profiles/zankouria-profiles/update-snapshot.sh \
  [--validator /ruta/validate_profiles.py]   # override solo pre-integración #8
# actualizar sha256sums[0] en packages/profiles/zankouria-profiles/PKGBUILD
( cd packages/profiles/zankouria-profiles && makepkg --printsrcinfo > .SRCINFO )
python3 -m unittest tests/ci/test_zankouria_profiles_package.py -v
```

## Licencias

Cada paquete conserva su licencia y su `NOTICE`. No se aceptan binarios
propietarios en este repositorio.
