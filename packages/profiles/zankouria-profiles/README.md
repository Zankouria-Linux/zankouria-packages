# zankouria-profiles

Paquete de datos de Zankouria Linux: instala el catálogo verificado de
paquetes, todos los manifiestos de perfiles activos, los JSON Schema, la
documentación de perfiles y el validador/resolutor central bajo
`/usr/share/zankouria/profiles/`.

## Contenido instalado

```text
/usr/share/zankouria/profiles/
  README.md
  validate_profiles.py               # 0755; validate | list | resolve + API central
  schema/profile.schema.json
  schema/catalog.schema.json
  catalog/verified-packages.yaml     # 254 paquetes oficiales/zankouria (2026-12-17)
  base/profile.yaml
  development/profile.yaml
  ai-ml/profile.yaml
  data-engineering/profile.yaml      # + catalog.yaml, subprofiles.yaml, docs
  local-llm/profile.yaml             # + catalog.yaml, sources.yaml, docs/, models/
  gaming/profile.yaml                # + docs de composición/multilib/GPU
  addons/amd-gpu-compute/profile.yaml
  addons/nvidia-gpu-compute/profile.yaml
  addons/intel-gpu-compute/profile.yaml
  docs/{ARCHITECTURE,CATALOG,ROADMAP}.md
  <docs auxiliares de cada perfil>
/usr/share/licenses/zankouria-profiles/NOTICE
```

`packages/profiles/zankouria-profiles/zankouria-profiles-0.1.0.tar.gz` es un
snapshot determinista (mismas rutas relativas, sin `__pycache__`, modo 0644 y
`validate_profiles.py` 0755).

### Snapshot actual y dependencia de integración con PR #8

- Resto del árbol: `zankouria-packages` main
  `a2d77278c1134e1e22d8edfb1edd6e7a4c49655f` (manifests, schema, catálogo, docs).
- `validate_profiles.py` empaquetado: versión final de Agente 8, rama
  `next/profile-resolver-cli-welcome`, commit
  `2f6ee31f5f84abf2fb633d5dcf13ceaa428ab40d`; sha256
  `9f8003f50cebc1bcb1bc9744fcbea2bdd0af4aa31cf2a29c6b258762622a61f4`.
  Incluye el estado honesto post-QEMU (Base instalada; especializados no
  seleccionados `not_installed` sin falsos positivos).
- `snapshot-manifest.json` registra la lista exacta de archivos, permisos,
  sha256 por archivo, sha256 del tarball y sha256 del validator final; el test
  lo contrasta contra el tarball, PKGBUILD y contenido instalado.
- El empaquetado es determinista entre checkouts/CI: normaliza permisos de
  directorios (`0755`) y archivos (`0644`, validator `0755`), usa
  `LC_ALL=C`/`TZ=UTC`, `umask 022`, GNU tar (`--sort=name`, mtime fijo,
  owner/group 0) y `gzip -n -9`; el test lo verifica incluso con dirs `0775` y
  archivos `0664` de umask CI.
- **El PR #7 (`zankouria-profiles`) depende de que se integre antes/junto el
  PR #8 (CLI/validator)**: el sistema instalado debe usar las mismas reglas que
  la CLI. En un checkout aislado de #7 el `profiles/validate_profiles.py` local
  sigue siendo el anterior; el test de sincronía total se activa y exige
  igualdad byte a byte cuando el validator local coincide con el empaquetado.
  Tras fusionar #8, ejecutar `update-snapshot.sh` sin `--validator` para
  confirmar el snapshot integrado y actualizar `sha256sums`/`.SRCINFO`.

- Licencia: `GPL-3.0-or-later`.
- `depends`: `python`, `python-yaml` (el validador central se ejecuta en
  runtime). No depende de `zankouria-cli` ni de red/Git.
- No instala scripts de instalación ni servicios; no escribe fuera de
  `/usr/share/zankouria/profiles/` y `/usr/share/licenses/zankouria-profiles/`.
- Ningún perfil se instala automáticamente: el paquete solo distribuye el
  catálogo y sus reglas.

## Uso

```bash
python3 /usr/share/zankouria/profiles/validate_profiles.py validate --json
python3 /usr/share/zankouria/profiles/validate_profiles.py list --json
python3 /usr/share/zankouria/profiles/validate_profiles.py resolve --profile ai-ml --json
zankouria profile list                       # CLI detecta /usr/share/zankouria/profiles
```

La CLI y Welcome deben consumir esta ruta de sistema; el validador resuelve
`--profiles-dir` por defecto a partir de `__file__`, por lo que funciona desde
la ruta instalada sin depender del repositorio ni de `$startdir`.

## Re-sincronizar el snapshot

Cualquier cambio en `profiles/` (validator, schema, catálogo, manifiestos o
docs) exige regenerar tarball y `snapshot-manifest.json` antes de publicar:

```bash
# Pre-integración de PR #8: usar el validator final desde su worktree/commit.
packages/profiles/zankouria-profiles/update-snapshot.sh \
  --validator ../agent-08/packages/profiles/validate_profiles.py
# Post-integración de PR #8: el árbol local ya contiene el validator final.
packages/profiles/zankouria-profiles/update-snapshot.sh

# copiar el sha256 impreso a sha256sums[0] de PKGBUILD
cd packages/profiles/zankouria-profiles
makepkg --printsrcinfo > .SRCINFO
python3 -m unittest tests/ci/test_zankouria_profiles_package.py -v
```

El test `tests/ci/test_zankouria_profiles_package.py` escribe de forma explícita
si la sincronización total está pendiente de #8; una vez el validator local es
el final, falla byte a byte si el árbol `profiles/` difiere del tarball. Siempre
falla si falta algún manifiesto/schema/docs, si hay archivos extra o secretos,
si el manifiesto/tarball/PKGBUILD no coinciden, si el validador instalado final
no valida/resuelve/planifica el catálogo (9 perfiles, 254 paquetes), si hay
rutas Git/`file://` en runtime o si el contenido instalado no es el esperado.
