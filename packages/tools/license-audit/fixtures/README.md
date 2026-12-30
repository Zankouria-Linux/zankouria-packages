# Fixtures de license-audit

- `installed-example.json`: fixture offline de composición instalada de ejemplo
  (formato `{"schema_version","packages":[...]}`). Los hashes de
  `local-example-tool` son sintéticos: el SHA-256
  `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` corresponde
  a payload vacío y no representa un artefacto real. `load_installed_fixture`
  valida que hashes `md5/sha1/sha256/sha384/sha512` sean hexadecimales con la
  longitud esperada; cualquier otro valor falla con `INSTALLED_INVALID_HASHES`.
  `license_raw` debe ser lista de strings; elementos no-string fallan con
  `INSTALLED_INVALID_ENTRY`.
- Los tests (`tests/ci/test_license_audit_sbom.py`, `tests/ci/test_license_gate.py`)
  y `license-audit gate` verifican el fixture: parseo, hashes, composición,
  generación SBOM determinista y preservación de hashes en CycloneDX/SPDX.
