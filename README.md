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
| `tests/unit/` | Pruebas unitarias de la CLI |

## Pruebas

```bash
make test
make test-coverage
make validate
```

`make validate` comprueba la sintaxis de los PKGBUILDs con
`makepkg --printsrcinfo`; no construye paquetes.

## Build reproducible

El build completo se orquesta desde `zankouria-linux` con
`dependencies.lock`, que fija el commit exacto de este repositorio.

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

## Licencias

Cada paquete conserva su licencia y su `NOTICE`. No se aceptan binarios
propietarios en este repositorio.
