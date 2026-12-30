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
  catalog/verified-packages.yaml     # 261 paquetes oficiales/zankouria (2026-12-30)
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

## Snapshot actual (integración Fase B: M-11 + Firefox + loopback, 2026-12-30)

- Base main `zankouria-packages`: `167c087b5b4d6f2676de90c86ac2d8d962c4ed51`
  más la rama local integrada `next/physical-validation-integration`
  (catálogo/Base/validador/docs + local-llm loopback + L-14 tooling/catálogo).
- Validador central empaquetado: sha256
  `51ce4c7c459ddb1ba1461360b74b382e6e2c09308a01302e34f521297d99e06f`.
  Incluye `catalog_composition()`/`license_composition()`/`composition_scope_note()`
  y conserva el contrato de perfiles v1.0 (`9 perfiles`, `261 paquetes`).
  M-11: el catálogo y Base declaran las dependencias reales de `zankouria-base`,
  `linux-firmware` (Mixed) y microcódigos opcionales `intel-ucode`/`amd-ucode`
  (Proprietary); la composición distingue `manifest_foss_only` de `foss_only`,
  expone `includes_system_dependencies`/`includes_firmware_microcode` y no
  etiqueta Base como FOSS-only. Base conserva caveat FOSS_POLICY y el
  inventario no libre sin consentimiento opt-in para la excepción de firmware.
- Firefox: el catálogo incorpora `firefox` (`extra`, `161.0.1-1`, `MPL-2.0`,
  FOSS) y Base lo declara `required` como navegador predeterminado (16
  required: 15 FOSS + `linux-firmware` Mixed; 2 microcódigos opcionales).
- Catálogo/L-14: 261 paquetes (235 FOSS/9 Mixed/17 Proprietary, 0 Unknown de
  catálogo); `amd-ucode` (`LicenseRef-amd-ucode`) e `intel-ucode`
  (`LicenseRef-Intel-Microcode`) normalizados como Proprietary con evidencia
  upstream. L-14 sigue abierto por Unknown de composición (gate estricto rc=3).
- Local LLM: el snapshot incluye las plantillas manuales de drop-ins systemd
  `local-llm/config/systemd/{ollama,llama-server}.service.d/10-loopback.conf`
  (sin habilitar unidades ni abrir binds no loopback).
- Snapshot: `135` archivos, `9` perfiles, catálogo `261` paquetes,
  `combined_tree_sha256`:
  `a988d8fa041c5cbfe3b63aafd6f08f938db113ff5bef484453bc6e67c087d3ef`.
  Tarball sha256:
  `c3a60ad55a80b1ea84b468148fc91a47680a24a1a228571e1dd7756fc0e48b3f`.
  Incluye la integración Firefox (Base, catálogo, validador y docs de perfiles),
  los drop-ins loopback de Local LLM y la evidencia 2026-12-29 de host en docs
  de Gaming/AI/ML con alcance acotado, no ISO Zankouria.
  PKGBUILD `sha256sums` actualizado; `provenance` vacía (`base_commit: ""`,
  `sources: []`, `external_changes: {}`) porque el árbol local `profiles/` ya
  contiene todo el snapshot y coincide byte a byte.
- `snapshot-manifest.json` registra `tarball_sha256`, `validator`,
  `combined_tree_sha256` (hash canónico de `path:mode:sha256` ordenado),
  `files` (rutas/modos/hashes) y `provenance` (`schema_version`, `base_commit`,
  `sources`, `external_changes`). Se valida fail-closed que cada hash coincide
  con el archivo empaquetado y que no sobran archivos/symlinks/secretos.
- Post-integración: `local_sync_state` exige igualdad total entre `profiles/`
  local y el snapshot/tarball; cualquier diferencia, archivo extra o ausente
  falla. `test_full_tree_sync_when_local_validator_integrated` verifica la
  reproducibilidad determinista del tarball desde `profiles/`.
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
catálogo (`9 perfiles`, `261 paquetes`). No hay fallback a Git/worktrees.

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
