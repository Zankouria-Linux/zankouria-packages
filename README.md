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

## Licencias

Cada paquete conserva su licencia y su `NOTICE`. No se aceptan binarios
propietarios en este repositorio.
