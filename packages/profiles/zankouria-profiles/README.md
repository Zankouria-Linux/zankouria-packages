# zankouria-profiles

Paquete de datos de Zankouria Linux: instala el catálogo verificado de
paquetes, todos los manifiestos de perfiles activos, subperfiles, workflows y
documentación de perfiles, los JSON Schema, el validador/resolutor central y
los metadatos de procedencia del snapshot bajo `/usr/share/zankouria/profiles/`.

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
  ai-ml/{profile.yaml,subprofiles.yaml,PENDING_CATALOG.md,workflows/**,docs}
  data-engineering/{profile.yaml,catalog.yaml,subprofiles.yaml,PENDING_CATALOG.md,workflows/**,docs}
  local-llm/{profile.yaml,catalog.yaml,sources.yaml,subgroups.yaml,PENDING_CATALOG.md,config/**,tools/**,docs/,models/**}
  gaming/{profile.yaml,subprofiles.yaml,PENDING_CATALOG.md,README.md,*.md}
  addons/{amd,nvidia,intel}-gpu-compute/profile.yaml
  docs/{ARCHITECTURE,CATALOG,ROADMAP}.md
  <todos los archivos listados en snapshot-manifest.json>
/usr/share/licenses/zankouria-profiles/NOTICE
```

`packages/profiles/zankouria-profiles/zankouria-profiles-0.1.0.tar.gz` es un
snapshot determinista del árbol combinado (mismas rutas relativas, sin
`__pycache__`/`.pyc`/symlinks, modo 0644 y `validate_profiles.py` 0755).

## Snapshot actual (combinado, ciclo `product-maturity-2026-12-17`)

- Base main `zankouria-packages`: `5ea69455d2b12e06dc7cd2cdbc0d6fbdeb517785`.
- Validador central empaquetado (Agente 3, rama
  `next/system-doctor-pacman-diagnostics`): sha256
  `dfd4a413be18b2dbea0fe9766492e88b92f7884125fd56c541e0fbc466770502`.
  Incluye `catalog_composition()`/`license_composition()`/`composition_scope_note()`
  y conserva el contrato de perfiles v1.0 (`9 perfiles`, `254 paquetes`).
  M-11: `license_composition()` distingue `manifest_foss_only` de `foss_only`
  efectivo; Base lleva caveat explícito (`zankouria-base` depende de
  `linux-firmware`, excepción FOSS_POLICY) y la composición declara alcance
  solo-manifiesto sin deps de sistema/firmware/microcódigo.
- Fuentes externas combinadas únicamente en el snapshot/tarball (los diffs de
  otros agentes no se copian al árbol `profiles/` local de esta rama):
  - Agente 4 `next/docs-brand-consistency-profiles-docs`
    `3775adc7a49bcce0dc9975e6010b95aad1f43ce7` — `README.md`, `docs/*` (4 archivos).
  - Agente 5 `next/profile-ai-ml-maturity`
    `f21a79c2f1f70587165f01f25b53b89c8bc9a879` — `ai-ml/**` (55 archivos,
    incluidas las plantillas `workflows/*/template/src/**` añadidas con
    `git add -f`).
  - Agente 6 `next/profile-data-engineering-maturity`
    `8c08a1a1d7d10f97e722c89fe4d71a5dc1a31635` — `data-engineering/**` (32 archivos).
  - Agente 7 `next/profile-local-llm-maturity`
    `4343070974a4d8e72228d483501cae5d9700981e` — `local-llm/**` (17 archivos).
  - Agente 8 `next/profile-gaming-maturity`
    `e8fc8440718cb7ac54c9cf8031f16131341b2961` — `gaming/**` (11 archivos).
- Snapshot: `133` archivos, `9` perfiles, catálogo `254` paquetes,
  `combined_tree_sha256`:
  `0b43454b51beff1ad9fc34289bf8b9d9f0f6f960a5018a113e6feca0aa225689`.
  Tarball sha256:
  `e4357fd88e633bf123916e4eb470caf008801fafc1a3f3c0a5574ad1cd770876`.
  `base/profile.yaml` documenta la excepción de firmware/deps de
  `zankouria-base` (M-11); composición/doctor no etiquetan Base como FOSS-only
  efectivo y muestran la nota de alcance.
- `snapshot-manifest.json` registra `tarball_sha256`, `validator`,
  `combined_tree_sha256` (hash canónico de `path:mode:sha256` ordenado),
  `files` (rutas/modos/hashes) y `provenance`:
  `base_commit`, `sources` (agente/rama/commit/rutas) y `external_changes`
  (por archivo: `agent`, `commit`, `change: added|modified`, `base_sha256` o
  `null`, `snapshot_sha256`). Se valida fail-closed que cada hash `snapshot`
  coincide con el archivo empaquetado y que cada cambio pertenece a su fuente.
- Pre-integración: en esta rama aislada el árbol local `profiles/` contiene
  base + validador final propio, pero aún no los 119 cambios externos de
  Agents 4–8 (4 + 55 + 32 + 17 + 11 archivos). El test del paquete acepta
  únicamente esas diferencias conocidas si el archivo local coincide exactamente con
  `base_sha256` (modificados) o falta (añadidos); cualquier otro hash, archivo
  propio ausente, extra local, symlink o secreto falla. La comprobación de
  igualdad total byte a byte del árbol local (y reproducibilidad del tarball
  desde `profiles/`) se activa automáticamente al fusionar todas las PRs
  (árbol local == snapshot combinado); hoy queda un `skipTest` explícito mínimo
  en `test_full_tree_sync_when_local_validator_integrated`, sin fallos.
- `verify-combined-snapshot.py --source-dir DIR` comprueba byte a byte que
  tarball, manifiesto y árbol combinado coinciden (mismos archivos/hashes, sin
  extras, symlinks ni secretos; directorios 0755 y archivos 0644 salvo
  validador 0755). `resync-snapshot.sh --source-dir` lo ejecuta automáticamente.

## Re-sincronizar el snapshot

### Post-integración (árbol local `profiles/` completo)

Tras fusionar las PRs de perfiles/docs en main, el árbol `profiles/` local ya
contiene todos los archivos combinados; regenerar y verificar:

```bash
packages/profiles/zankouria-profiles/resync-snapshot.sh
# equivale a: update-snapshot.sh + actualizar PKGBUILD/.SRCINFO/hash test + tests
python3 packages/profiles/zankouria-profiles/verify-combined-snapshot.py \
  --source-dir profiles
python3 -m unittest discover -s tests/ci -p 'test_zankouria_profiles_package.py' -v
```

Si se ejecuta sin `--provenance`, el manifiesto queda con `provenance` vacía y
el test exige igualdad exacta del árbol local sin diferencias pendientes.

### Pre-integración con árbol combinado temporal

Para generar el snapshot combinado antes de fusionar ramas externas (como este
snapshot), construir un directorio temporal con el árbol base `profiles/` de
esta rama (incluido el validador propio) y superponer **solo** los archivos de
`profiles/` de cada commit externo (respetando sus subdirectorios:

`README.md`/`docs/` para Agente 4; `ai-ml/`; `data-engineering/`;
`local-llm/`; `gaming/`), sin modificar el `profiles/` local de la rama:

```bash
python3 /tmp/combined-profiles/validate_profiles.py validate --json \
  --profiles-dir /tmp/combined-profiles
packages/profiles/zankouria-profiles/resync-snapshot.sh \
  --source-dir /tmp/combined-profiles \
  --provenance /tmp/provenance.json
python3 packages/profiles/zankouria-profiles/verify-combined-snapshot.py \
  --source-dir /tmp/combined-profiles --json
```

`provenance.json` debe seguir el esquema de
`snapshot-manifest.json["provenance"]` (schema_version 1, base_commit,
sources con commits/rutas y external_changes por archivo con base/snapshot
sha256). `update-snapshot.sh` acepta `--validator RUTA`, `--source-dir DIR` y
`--provenance JSON`; `resync-snapshot.sh` propaga esos flags, actualiza
`sha256sums` de PKGBUILD, regenera `.SRCINFO` con `makepkg --printsrcinfo`,
actualiza el hash esperado del validador en
`tests/ci/test_zankouria_profiles_package.py`, ejecuta
`verify-combined-snapshot.py` si se pasó `--source-dir` y corre el test del
paquete (salvo `--no-verify`, reservado a tests aislados del propio script).

El empaquetado es determinista entre checkouts/CI: normaliza permisos de
directorios (`0755`) y archivos (`0644`, validador `0755`), usa
`LC_ALL=C`/`TZ=UTC`, `umask 022`, GNU tar (`--sort=name`, mtime fijo,
owner/group 0) y `gzip -n -9`; el test verifica que modos `0775`/`0664` del
checkout no cambian el hash.

El test `tests/ci/test_zankouria_profiles_package.py` falla siempre si falta
algún archivo/manifiesto/schema/docs, si hay archivo extra no listado, symlink,
secreto, modo incorrecto, hash incorrecto, tarball no reproducible, provenance
incoherente, o si el validador instalado final no valida/resuelve/planifica el
catálogo (`9 perfiles`, `254 paquetes`). No hay fallback a Git/worktrees.

- Licencia: `GPL-3.0-or-later`.
- `depends`: `python`, `python-yaml` (el validador central se ejecuta en
  runtime). No depende de `zankouria-cli` ni de red/Git.
- No instala scripts de instalación ni servicios; no escribe fuera de
  `/usr/share/zankouria/profiles/` y `/usr/share/licenses/zankouria-profiles/`.
- Ningún perfil se instala automáticamente: el paquete solo distribuye el
  catálogo, reglas, documentación y plantillas de perfiles.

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
