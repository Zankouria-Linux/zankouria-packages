# Gate L-14/SBOM (`license-audit gate`)

**Estado:** gate ejecutable offline, experimental en formato SBOM; no es release
gate aprobado ni cierra L-14 por sí mismo. Owner del tooling original: Agent 11
(ciclo post-merge-validation-2026-12-18); normalización L-14 del ciclo
`iso-build-recovery-2026-12-29`: Agent 09 (catálogo y tooling de licencias).

## Qué verifica

1. **Catálogo:** `audit_catalog` se ejecuta dos veces y el JSON debe ser idéntico
   byte a byte. Invariantes: raw ambiguo/inválido/vacío ⇒ `Unknown` con anomalía
   `RAW_*` y `FAIL_CLOSED_UNKNOWN`; `FOSS` efectivo solo si catálogo y raw son
   `FOSS`; contradicción `FOSS` vs raw propietario/mixto ⇒ `Unknown`; clases del
   catálogo no se sobrescriben; estadísticas suman `total_packages`.
2. **Composición:** paquete fuera de catálogo ⇒ `Unknown`; todo componente
   `Unknown` debe tener blocker `LICENSE_UNKNOWN_FAIL_CLOSED` y la composición debe
   estar `blocked`; `auto_include_allowed` solo si status `allowed_foss`; status
   `blocked` y lista de blockers coherentes; `allowed_foss` solo si todos los
   componentes son FOSS.
3. **SBOM:** genera CycloneDX 1.5, CycloneDX 1.6 y SPDX 2.3 dos veces con el
   timestamp fijo; exige JSON idéntico, validación estructural propia, que los
   componentes coincidan exactamente con la composición (además del paquete raíz
   SPDX) y que `Unknown`/`Proprietary` (con raw FOSS) no emitan licencias FOSS
   (`NOASSERTION` en SPDX).
4. **Fixtures:** `--installed-file` se carga con validación de hashes hexadecimales
   y longitud por algoritmo y de `license_raw` como lista de strings; el informe
   registra la fuente instalada y su conteo. Los hashes del fixture se preservan
   en el SBOM (CycloneDX `hashes`, SPDX `comment`). `installed-example.json`
   declara un SHA-256 sintético de payload vacío, marcado como tal.

## Uso y códigos de salida

```bash
./packages/tools/license-audit/license-audit gate \
  --profile base \
  --installed-file packages/tools/license-audit/fixtures/installed-example.json \
  --timestamp 2026-12-17T00:00:00Z \
  --sbom-dir /tmp/sbom-gate \
  --output /tmp/license-gate.json
```

- `--timestamp YYYY-MM-DDTHH:MM:SSZ` o `SOURCE_DATE_EPOCH` es obligatorio
  (reproducibilidad); si falta, exit `1`.
- Exit `0`: `passed` (L-14 cerrado) o `passed_with_open_l14` (solo con
  `--allow-open-l14`, modo seguimiento).
- Exit `1`: `failed` por violación de invariante/entrada inválida.
- Exit `3`: `blocked_l14` fail-closed si hay `Unknown` efectivo en catálogo o
  composición, o composición bloqueada.
- `--sbom-dir` escribe `sbom.cyclonedx-1.5.json`, `sbom.cyclonedx-1.6.json`,
  `sbom.spdx-2.3.json`; el informe incluye SHA-256 y bytes de cada uno.

## Integración

- **Ya activa:** `.github/workflows/ci.yml` ejecuta
  `python3 -m unittest discover -s tests/ci -v`, que incluye
  `tests/ci/test_license_audit_sbom.py` y `tests/ci/test_license_gate.py`.
- **Propuesta fuera de ownership (no editada):** añadir a `Makefile` un target
  `validate-license` o un step al job `validate-hosted-nonrelease` con el comando
  anterior. Mientras L-14 siga abierto el comando estricto devuelve 3; para CI
  informativo usar `--allow-open-l14`, pero el release gate debe ejecutarse sin
  ese flag.
- **Normalización L-14 (agente 09, ciclo `iso-build-recovery-2026-12-29`):** las
  13 entradas FOSS ambiguas se normalizaron en
  `profiles/catalog/verified-packages.yaml` con evidencia upstream
  (`autoconf`, `gamescope`, `jdk-openjdk`, `jdk17-openjdk`, `jdk21-openjdk`,
  `jupyterlab`, `neovim`, `openssh`, `python-matplotlib`, `python-numpy`,
  `sqlite`, `sudo`, `vim`). Las PRs #32/#33 están fusionadas en main `167c087b`
  (catálogo 260): `audit-catalog` da FOSS 234 / Mixed 9 / Proprietary 16 /
  Unknown 1 (`intel-ucode`, raw `custom`); `amd-ucode` (raw
  `LicenseRef-amd-ucode`) se clasifica `Proprietary` por referencia exacta
  evidenciada, nunca FOSS. `LicenseRef-Public-Domain` es el único `LicenseRef-*`
  FOSS aceptado (allowlist exacta) y `Vim`/`blessing` son tokens SPDX explícitos.
  La composición Base + fixture tiene 61 componentes con 38 Unknown (36
  dependencias sin resolver + `local-example-tool` + `intel-ucode`) y 75
  blockers; el gate estricto devuelve 3 (`blocked_l14`, `catalog_unknown=1`,
  `composition_unknown=38`, `violations=0`). `intel-ucode` sigue Unknown
  fail-closed hasta aplicar el handoff de catálogo `custom` →
  `LicenseRef-Intel-Microcode` (token exacto ya aceptado por el clasificador);
  tras aplicarlo catálogo quedaría con 0 Unknown pero la composición seguiría
  bloqueada y el gate estricto seguiría devolviendo 3. `--allow-open-l14`
  devuelve 0 `passed_with_open_l14` con `l14.status=open`; es solo seguimiento,
  no release gate.
