# zankouria-profiles

Paquete de datos de Zankouria Linux: instala el catálogo verificado de
paquetes, todos los manifiestos de perfiles activos, los JSON Schema, la
documentación de perfiles y el validador/resolutor central bajo
`/usr/share/zankouria/profiles/`.

## Contenido instalado

```text
/usr/share/zankouria/profiles/
  README.md
  validate_profiles.py               # 0755; validate | list | resolve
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
snapshot determinista del árbol `profiles/` del repositorio (mismas rutas
relativas, sin `__pycache__`, modo 0644 y `validate_profiles.py` 0755).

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
zankouria profile list                       # CLI detecta /usr/share/zankouria/profiles
```

La CLI y Welcome deben consumir esta ruta de sistema; el validador resuelve
`--profiles-dir` por defecto a partir de `__file__`, por lo que funciona desde
la ruta instalada sin depender del repositorio ni de `$startdir`.

## Re-sincronizar el snapshot

Cualquier cambio en `profiles/` (validator, schema, catálogo, manifiestos o
docs) exige regenerar el tarball antes de publicar el paquete:

```bash
packages/profiles/zankouria-profiles/update-snapshot.sh
# copiar el sha256 impreso a sha256sums[0] de PKGBUILD
cd packages/profiles/zankouria-profiles
makepkg --printsrcinfo > .SRCINFO
python3 -m unittest tests/ci/test_zankouria_profiles_package.py -v
```

El test `tests/ci/test_zankouria_profiles_package.py` falla si el tarball no
coincide byte a byte con `profiles/`, si falta algún manifiesto/schema/docs,
si el validador instalado no valida el catálogo, si hay rutas Git/`file://` en
runtime o si aparecen secretos/claves.
