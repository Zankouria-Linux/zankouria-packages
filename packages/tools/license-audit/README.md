# license-audit — auditoría de licencias, gate L-14 y SBOM experimental (M-09 / ZK-022)

Herramienta Python offline de auditoría de licencias FOSS/Mixed/Proprietary/Unknown,
generación de SBOM **experimental** y gate L-14/SBOM reproducible para Zankouria Linux.
No modifica el catálogo central (`profiles/catalog/verified-packages.yaml`), perfiles,
schema ni el validador central; solo los lee. No consulta red ni requiere root. No crea
paquetes nuevos ni se integra todavía en PKGBUILD/ISO/instalador.

## Requisitos

- Python 3.10+.
- PyYAML (`python-yaml`), ya usado por el validador central. Si falta, la herramienta
  falla cerrado con `YAML_UNAVAILABLE`.
- Para `--pacman-q` (opcional, solo lectura): `pacman` instalado. Los tests usan
  fixtures y no invocan pacman.

## Uso

Ejecutar desde la raíz del repo `zankouria-packages`:

```bash
# 1) Auditoría reproducible del catálogo verificado completo
./packages/tools/license-audit/license-audit audit-catalog \
  --catalog profiles/catalog/verified-packages.yaml \
  --output /tmp/catalogo-audit.json \
  --matrix-tsv /tmp/catalogo-licencias.tsv

# 2) Composición declarada (perfiles) + instalada real o fixture
./packages/tools/license-audit/license-audit composition \
  --profile base \
  --installed-file packages/tools/license-audit/fixtures/installed-example.json \
  --output /tmp/composicion.json
# Salida 3 = composición bloqueada fail-closed (Unknown/dependencia sin resolver).

# 2b) Instalación real (solo lectura: pacman -Q y pacman -Qi)
./packages/tools/license-audit/license-audit composition \
  --profile base --pacman-q --output /tmp/composicion-host.json

# 3) SBOM experimental (CycloneDX 1.5/1.6 o SPDX 2.3)
./packages/tools/license-audit/license-audit sbom \
  --profile base \
  --installed-file packages/tools/license-audit/fixtures/installed-example.json \
  --format cyclonedx-1.5 \
  --timestamp 2026-12-17T00:00:00Z \
  --output /tmp/sbom.cdx.json

./packages/tools/license-audit/license-audit sbom ... --format spdx-2.3 --output /tmp/sbom.spdx.json

# 4) Gate L-14/SBOM reproducible (exit 0/1/3; timestamp fijo o SOURCE_DATE_EPOCH)
./packages/tools/license-audit/license-audit gate \
  --profile base \
  --installed-file packages/tools/license-audit/fixtures/installed-example.json \
  --timestamp 2026-12-17T00:00:00Z \
  --sbom-dir /tmp/sbom-gate \
  --output /tmp/gate.json
# Estricto por defecto: con Unknown/L-14 abierto devuelve 3 (blocked_l14).
# --allow-open-l14 devuelve 0 solo para seguimiento informativo; NO es release gate.

# 5) Tests propios (offline)
python3 -m unittest tests/ci/test_license_audit_sbom.py tests/ci/test_license_gate.py -v
```

Formatos SBOM aceptados: `cyclonedx-1.5`, `cyclonedx-1.6`, `spdx-2.3`.
`--timestamp` fija el timestamp UTC (`YYYY-MM-DDTHH:MM:SSZ`); alternativa
reproducible: variable `SOURCE_DATE_EPOCH`. Sin ninguna de las dos se usa la hora
UTC actual.

Entradas para `composition`/`sbom`:

- `--catalog` (por defecto `profiles/catalog/verified-packages.yaml`).
- `--profiles-root` (por defecto `profiles`) y `--profile ID` repetible. Si se
  pide algún perfil, se añade `base` implícitamente y se expande `depends_on`
  con detección de ciclos. Sin `--profile` se puede auditar solo lo instalado.
- `--installed-file FILE`: fixture JSON (`{"packages": [...]}` o lista). Campos por
  paquete: `name` (obligatorio), `version`, `source`, `depends`/`dependencies`,
  `license_raw`, `license_class`, `hashes: [{"algorithm","value"}]` o `sha256`.
- `--pacman-q`: consulta real de solo lectura `pacman -Q` + `pacman -Qi`
  (dependencias directas); no instala, no pide root, no modifica el sistema.
- `--extra-catalog FILE` repetible: catálogos locales de perfil u otros YAML con
  `packages[].dependencies`; solo aportan aristas de dependencia/versión
  informativas. **No** convierten un paquete fuera del catálogo central en FOSS.

El catálogo central también admite un campo opcional `dependencies` por entrada si
se añade en el futuro; la herramienta lo usa como aristas declaradas por catálogo.

## Reglas de clasificación y límites de normalización (fail-closed)

- Se interpreta **solo** `license_raw` (lista explícita de strings) y la clase
  declarada en catálogo/perfil. Nunca se infiere licencia por nombre de paquete,
  repositorio, URL ni `notes` (la prosa de verificación no es evidencia automática).
- Tokens FOSS conocidos (lista explícita en `license_audit/classify.py`: MIT,
  Apache-2.0, GPL/LGPL/AGPL, BSD, ISC, MPL, CC0, OFL, PSF, `Vim`, `blessing`,
  `Bitstream-Vera`, etc., con expresiones `AND`/`OR`/`WITH <excepción FOSS>`).
- Allowlist FOSS exacta para referencias de licencia verificadas:
  `LicenseRef-Public-Domain` (dedicatoria a dominio público documentada en
  OpenSSH LICENCE §4 y matplotlib LICENSE_FREETYPE; no se acepta ningún otro
  `LicenseRef-*` por prefijo).
- Tokens propietarios reconocidos por token (`LicenseRef-NVIDIA*`,
  `LicenseRef-Intel-EULA*`, `LicenseRef-Intel-Simplified`, `LicenseRef-steam*`)
  y referencias exactas verificadas upstream para microcódigo propietario
  (`LicenseRef-amd-ucode`, `LicenseRef-Intel-Microcode`); se clasifican
  `Proprietary`, nunca FOSS.
- Cualquier otro token (`custom`, `custom:vim`, `LicenseRef-*` no reconocido,
  `None`, vacío, tipo inválido) ⇒ `Unknown`.
- **Límites de normalización** (no se normaliza más allá de esto; ampliarlo exige
  revisión explícita y tests):
  - entrada: solo lista `license_raw` de strings; `notes`, nombre, URL y
    repositorio se ignoran;
  - separación por espacios; paréntesis solo como agrupación balanceada;
  - operadores `AND`, `OR`, `WITH` **sensibles a mayúsculas**; `WITH` solo admite
    una excepción de la lista explícita `FOSS_EXCEPTIONS` (`Linux-syscall-note`,
    `LLVM-exception`, `GCC-exception-*`, `Libtool-exception`,
    `Classpath-exception-2.0`, `Autoconf-exception-*`, `Font-exception-2.0`,
    `Bison-exception-2.2`);
  - sin plegado de mayúsculas (`mit` ⇒ `Unknown`), sin comas, sin normalizar
    guiones, signos `+`, alias o tokens SPDX deprecados fuera de `FOSS_TOKENS`;
  - `LicenseRef-Public-Domain` es el único `LicenseRef-*` FOSS permitido, por
    coincidencia exacta y evidencia upstream; cualquier otro `LicenseRef-*`
    sigue `Unknown` salvo las referencias propietarias exactas
    `LicenseRef-amd-ucode` y `LicenseRef-Intel-Microcode`, que solo producen
    `Proprietary` (coincidencia exacta; variantes con sufijo ⇒ `Unknown`);
  - expresión malformada (operador colgante o al inicio, paréntesis
    desbalanceado, `WITH` sin excepción conocida, licencias sin operador) ⇒
    `Unknown` con anomalía `RAW_INVALID_EXPRESSION` y razón de bloqueo
    `RAW_LICENSE_INVALID`;
  - `OR` es unión conservadora: `FOSS OR Proprietary` ⇒ `Mixed` (no se elige la
    rama FOSS sin revisión).
- Clase efectiva de catálogo: `Unknown` si `license_class` o `license_raw` son
  `Unknown`; si `catalog_license_class=FOSS` y `license_raw` es propietario/mixto
  (contradicción) ⇒ `Unknown`; en otro caso unión conservadora
  `FOSS < Mixed < Proprietary`. La clase declarada del catálogo no se modifica en
  la matriz, solo se reporta la anomalía.
- En composición, un paquete que no está en el catálogo central (aunque aparezca
  instalado o con `license_raw: [MIT]` en un fixture/catálogo local) ⇒ `Unknown`.
- La clase de cierre (`closure_license_class`) propaga Mixed/Proprietary/Unknown
  de dependencias transitivas; `Unknown` domina, luego `Proprietary`, `Mixed`, `FOSS`.
- `overall.status`:
  - `blocked` (CLI exit 3): cualquier componente/dependencia `Unknown`, sin
    resolver o con metadatos de perfil divergentes. `auto_include_allowed=false`.
  - `requires_explicit_consent` (CLI exit 0): sin bloqueos Unknown, pero hay
    Mixed/Proprietary; compatible FOSS-only = false; requiere consentimiento.
  - `allowed_foss` (CLI exit 0): todo FOSS y sin bloqueos.
- `composition` devuelve exit 1 para catálogo/manifiesto/fixture inválido o
  ausente, y exit 3 para composición bloqueada fail-closed. `sbom` devuelve 0 si
  genera y valida estructuralmente el documento (aunque la composición esté
  bloqueada; el SBOM representa el estado real con Unknown explícito).

## Salidas

`audit-catalog` JSON: metadatos del catálogo (ruta, SHA-256, `checked_at`),
estadísticas por clase de catálogo/raw/efectiva, anomalías, lista de paquetes con
`name`, `source`, `version`, `url`, `license_raw`, `catalog_license_class`,
`raw_license_class`, `effective_license_class`, `ambiguous_tokens`, `anomalies`,
`notes_mention_verification`, `requires_manual_verification`,
`fail_closed_unknown`, y limitaciones. `--matrix-tsv` produce la matriz plana.

`composition` JSON: `overall` (estado, bloqueos, consentimiento, clase global),
`statistics` (presencia instalado/declarado/transitivo, clases, listas
`installed_not_declared`, `declared_not_installed`, `transitive_only`,
`unknown_components`, etc.) y `components` con versión instalada/catálogo,
procedencia, fuente, URL, hashes disponibles, licencia raw/clases, dependencias,
cierre transitivo, presencia, perfiles declarantes, anomalías y detalle.

SBOM: CycloneDX 1.5/1.6 (`bomFormat`, `specVersion`, `serialNumber`, componentes
`type=library`, `bom-ref=pkg:<nombre>`, `licenses` con `name` crudo solo si la
clase efectiva no es Unknown y no es Proprietary con raw FOSS, hashes si existen,
`externalReferences` a la URL de catálogo y `properties zankouria:*` con presencia,
estado de catálogo, clases, raw, razones raw, perfiles y anomalías; grafo
`dependencies`) y SPDX 2.3 JSON (`spdxVersion`, `SPDXID`, paquetes
`filesAnalyzed:false`, `licenseConcluded`/`licenseDeclared` con expresión SPDX
conservadora o `NOASSERTION` para Unknown/Proprietary, metadatos en `comment` JSON,
`DESCRIBES`/`CONTAINS`/`DEPENDS_ON`; `documentNamespace` derivado de componentes y
timestamp). Ambos son **experimentales y no certificados**; la validación es
estructural propia (`sbom.validate_sbom_structure`), no contra los esquemas
oficiales completos. El gate exige timestamp fijo o `SOURCE_DATE_EPOCH` y verifica
reproducibilidad byte a byte.

## Gate L-14/SBOM e integración CI

`gate` ejecuta, sin red ni escritura en el repo:

1. auditoría del catálogo dos veces (JSON byte a byte) e invariantes fail-closed
   (raw ambiguo/inválido ⇒ `Unknown`; `FOSS` solo con catálogo+raw FOSS;
   contradicciones ⇒ `Unknown`; sin sobrescribir clases del catálogo);
2. invariantes de composición (fuera de catálogo ⇒ `Unknown`; `Unknown` ⇒ blocker
   `LICENSE_UNKNOWN_FAIL_CLOSED` y status `blocked`; `auto_include_allowed` solo
   con status `allowed_foss`; `blocked` y blockers coherentes);
3. los tres SBOM (CycloneDX 1.5, 1.6 y SPDX 2.3) dos veces con timestamp fijo,
   validación estructural, que `Unknown`/`Proprietary` no se emitan como FOSS y
   hashes de fixture preservados; opcionalmente escribe los SBOM en `--sbom-dir`;
4. informe JSON determinista con `checks`, `violations`, `l14`, `catalog`,
   `composition` y SHA-256 de cada SBOM.

Códigos de salida: `0` (`passed`, o `passed_with_open_l14` solo con
`--allow-open-l14`), `1` (`failed` por violación/entrada inválida), `3`
(`blocked_l14` fail-closed si hay `Unknown`/composición bloqueada). Sin timestamp
fijo ni `SOURCE_DATE_EPOCH` el gate falla (exit 1) para no generar artefactos no
reproducibles.

**Integración real disponible:** `.github/workflows/ci.yml` ejecuta
`python3 -m unittest discover -s tests/ci -v`, que descubre automáticamente
`tests/ci/test_license_audit_sbom.py` y `tests/ci/test_license_gate.py` (no requiere
cambiar el workflow). El `Makefile` actual no invoca `license-audit` y está fuera
del ownership de Agent 11; si se autoriza, el punto exacto es añadir un target
`validate-license` a `validate` (o un step al job `validate-hosted-nonrelease`) con:

```bash
./packages/tools/license-audit/license-audit gate \
  --profile base \
  --installed-file packages/tools/license-audit/fixtures/installed-example.json \
  --timestamp 2026-12-17T00:00:00Z \
  --sbom-dir out/sbom \
  --output out/license-gate.json
```

Agente 09 del ciclo `iso-build-recovery-2026-12-29` normalizó en el catálogo las
13 entradas FOSS con `license_raw` ambiguo (`autoconf`, `gamescope`,
`jdk-openjdk`, `jdk17-openjdk`, `jdk21-openjdk`, `jupyterlab`, `neovim`,
`openssh`, `python-matplotlib`, `python-numpy`, `sqlite`, `sudo`, `vim`) con
evidencia upstream; las PRs #32/#33 están fusionadas en main `167c087b`
(catálogo 260 paquetes, M-11 incluido). En la rama integrada del ciclo
`physical-validation-and-integration-2026-12-30` el catálogo tiene **261
paquetes** (M-11 + `firefox` MPL-2.0) y el handoff L-14 de catálogo está
aplicado: `intel-ucode` usa el token exacto `LicenseRef-Intel-Microcode`
(antes `custom`) y `amd-ucode` amplía su evidencia con el texto de licencia AMD.
`audit-catalog` da clase efectiva **FOSS 235 / Mixed 9 / Proprietary 17 /
Unknown 0** (sin Unknown de catálogo; `firefox`, `amd-ucode` e `intel-ucode`
sin anomalías; `amd-ucode` e `intel-ucode` son Proprietary, nunca FOSS). La
composición Base + `installed-example.json` tiene **85 componentes** y **58
Unknown** (dependencias declaradas fuera del catálogo/fixture +
`local-example-tool`), **116 blockers**; el gate estricto devuelve **3
`blocked_l14`** (`catalog_unknown=0`, `composition_unknown=58`,
`violations=0`). **L-14 sigue abierto por Unknown de composición**, no por
catálogo. Para seguimiento informativo en CI puede añadirse
`--allow-open-l14`, que devuelve 0 `passed_with_open_l14` con
`l14.status=open`; no es release gate y el release gate debe ejecutarse
**sin** ese flag y permanecer bloqueado mientras queden Unknown de composición.
Los tests de catálogo real derivan sus conteos del YAML validado, no de
constantes fijas.

## Limitaciones conocidas

- El catálogo central actual no contiene dependencias; la auditoría
  de catálogo solo puede marcar `Mixed` como cierre no derivable de `license_raw`.
  El cierre se resuelve en composición con `dependencies` de perfiles, fixture
  instalado, `pacman -Qi` o `--extra-catalog`.
- `pacman -Q` no entrega hashes ni licencias; la consulta real deja
  `hashes=[]` y `license_raw` solo si está en catálogo. El fixture de ejemplo
  contiene hashes sintéticos marcados como tales.
- `custom`/`LicenseRef-*` no incorporados explícitamente a `FOSS_TOKENS`, a la
  allowlist FOSS exacta o a las referencias propietarias exactas quedan como
  `Unknown` fail-closed; las `notes` del catálogo no se interpretan. En el
  catálogo integrado de 261 paquetes las 13 entradas FOSS ambiguas están
  normalizadas con evidencia upstream, `amd-ucode` (`LicenseRef-amd-ucode`) e
  `intel-ucode` (`LicenseRef-Intel-Microcode`) se clasifican `Proprietary` por
  sus tokens exactos (no se fuerzan a FOSS) y el catálogo queda con 0 Unknown;
  L-14 sigue abierto por Unknown de composición.
- `installed-example.json` es un fixture sintético: el hash SHA-256 de
  `local-example-tool` es el de payload vacío y se valida hexadecimal/longitud;
  no representa un artefacto real. `license_raw` del fixture debe ser lista de
  strings; elementos no-string se rechazan con `INSTALLED_INVALID_ENTRY`.
- El catálogo es Arch rolling; `version_checked`/`checked_at` son del catálogo,
  no una verificación en vivo.
- Sin verificación de firmas, sin hashes de artefactos oficiales, sin sustituir
  al validador central ni al flujo de consentimiento.
- Esbozo de decisión de formato en `docs/SBOM_DECISION.md`; no hay formato
  definitivo aprobado ni ADR.
