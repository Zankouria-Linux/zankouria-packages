# Perfil Development (`development`)

Perfil opcional de estación de desarrollo y productividad para Zankouria Linux.
`default_enabled: false`: no se instala automáticamente; requiere selección
explícita (`base` se incluye siempre de forma implícita) y confirmación del plan.

## Contrato

- `schema_version: "1.0"`, `kind: development`, `depends_on: ["base"]`, sin conflictos.
- Manifiesto: `profiles/development/profile.yaml`; catálogo verificado de paquetes:
  `profiles/catalog/verified-packages.yaml` (todas las entradas usan el mismo
  `source` y `license_class` del catálogo).
- Requisitos: `x86_64`, 4 GiB de RAM y 15 GiB de disco libres; sin GPU.

## Licencias y procedencia

- **FOSS-first:** los 40 paquetes incluidos son `FOSS` según el catálogo
  verificado contra la API de Arch Linux (2026-12-17), procedentes de `core`
  (8) y `extra` (32). No se incluye ningún paquete `Mixed`, `Proprietary`,
  `Unknown`, de `[multilib]` ni de `upstream`.
- **Diferencia explícita:** los componentes `Mixed` o `Proprietary` (por
  ejemplo drivers/aceleradores NVIDIA o CUDA) no forman parte de este perfil;
  solo pueden añadirse mediante los add-ons GPU explícitos, con inventario no
  libre y consentimiento. El perfil tampoco instala drivers GPU ni frameworks
  AI.

## Categorías incluidas

| Categoría | Paquetes |
|---|---|
| Git | `git`, `git-lfs` |
| Shell | `shellcheck`, `shfmt`, `direnv` |
| Productividad CLI | `fzf`, `ripgrep`, `fd`, `jq`, `yq`, `hyperfine`, `just` |
| Editores | `neovim`, `vim` |
| Depuración | `gdb`, `strace`, `valgrind` |
| Compilación | `gcc`, `binutils`, `make`, `pkgconf`, `clang`, `cmake`, `ninja`, `meson`, `autoconf`, `automake`, `libtool` |
| Contenedores | `podman`, `buildah`, `skopeo` |
| Terminal | `tmux` |
| Desarrollo Python | `python`, `uv`, `python-pip`, `python-virtualenv`, `python-pytest`, `ruff`, `pre-commit`, `python-build` |

### Brecha de catálogo (seguimiento)

La categoría de documentación técnica dedicada no tiene paquetes
seleccionados en el catálogo verificado actual: `man-db`, `man-pages`,
`doxygen`, `tealdeer`/`tldr` o `pandoc` no figuran en
`profiles/catalog/verified-packages.yaml`. Por contrato no se inventan
entradas ni se declaran paquetes fuera de catálogo; se solicita su
incorporación en seguimiento. La documentación de uso de la CLI y de los
perfiles se cubre con `zankouria welcome`, `zankouria --help` y la sección
`documentation` del manifiesto.

## Uso con la CLI

```bash
zankouria profile list --profiles-dir profiles
zankouria profile show development --profiles-dir profiles
zankouria profile check development --profiles-dir profiles
zankouria profile plan development --profiles-dir profiles
zankouria profile install development --profiles-dir profiles
```

La CLI lee `profiles/` por defecto desde `/usr/share/zankouria/profiles`, la
raíz del repositorio o el directorio actual, y acepta `--profiles-dir` o
`ZANKOURIA_PROFILES_DIR`. El backend de `install` es estratégico en modo seco:
muestra el plan, exige confirmación explícita y no ejecuta `pacman` ni escribe
en el sistema.
