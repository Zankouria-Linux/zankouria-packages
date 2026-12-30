# Propuesta de formato SBOM — CycloneDX vs SPDX (experimental)

**Estado:** documento de trabajo M-09 (2026-12-17). No declara formato definitivo
aprobado ni sustituye una ADR; no afirma conformidad certificada con esquemas
oficiales. La herramienta `license-audit` genera ambos formatos de forma
experimental para poder comparar con datos reales de composición.

## Contexto

Zankouria necesita un SBOM que represente la **composición real** (paquetes
instalados frente a declarados por perfiles, dependencias transitivas y paquetes
no catalogados), conservando procedencia, versión, fuente, hash cuando exista y
clasificación `FOSS/Mixed/Proprietary/Unknown` sin convertir Unknown en FOSS.
Arch es rolling y el catálogo central aún no contiene dependencias ni hashes de
artefactos; el catálogo expone `url` de Arch y `version_checked`.

## Comparación

| Criterio | CycloneDX 1.5 / 1.6 | SPDX 2.3 (JSON) |
|---|---|---|
| Propósito principal | Inventario de componentes y cadena de suministro; encaja con vulnerabilidades (VEX/CPE/PURL) | Licencias y cumplimiento; estándar ISO (SPDX 2.3) con modelo de paquetes/ficheros/relaciones |
| Estructura | `bomFormat`, `specVersion`, `metadata`, `components`, `dependencies` | `spdxVersion`, `dataLicense`, `packages`, `relationships`, `creationInfo` |
| Licencias | `licenses` admite `license.id` SPDX, `license.name` o `expression` | `licenseConcluded`/`licenseDeclared` con expresiones SPDX estrictas o `NOASSERTION` |
| Tokens Arch no SPDX (`GPL2`, `custom`, `LicenseRef-*`) | Se pueden conservar como `license.name` sin validar como SPDX, además de propiedades `zankouria:*` | Requieren `NOASSERTION` si no son expresión SPDX segura; los tokens raw van en `comment` JSON |
| Grafo de dependencias | `dependencies[].dependsOn` con `bom-ref` | `relationships` `DEPENDS_ON`/`CONTAINS`/`DESCRIBES` con `SPDXID` |
| Metadatos propios (presencia, perfiles, clase efectiva, anomalías) | `properties` con prefijo `zankouria:` | `comment` JSON por paquete (SPDX 2.3 no tiene properties genéricas equivalentes) |
| Versiones | 1.5 y 1.6 comparten el subconjunto usado; 1.6 es la línea actual | 2.3 estable; 3.0 no se evalúa aquí |
| Ecosistema y consumo | Fuerte en herramientas de vulnerabilidades/SBOM y CI; `cyclonedx`/`grype`/`trivy` consumen CycloneDX | Fuerte en auditoría de licencias y clientes de cumplimiento; soporte amplio |
| Esquema oficial | Esquema JSON grande; aquí solo validación estructural propia del subconjunto | Esquema JSON grande; aquí solo validación estructural propia del subconjunto |
| Determinismo | `serialNumber` UUID v5 derivado del contenido + timestamp; orden estable por nombre | `documentNamespace` derivado de hash del contenido; IDs `SPDXRef-Package-*` deterministas |
| Punto débil para Zankouria | Licencias `name` no normalizadas pueden parecer menos estrictas a consumidores que esperan SPDX | Pérdida de detalle si se fuerza `NOASSERTION`; metadatos propios encajonados en `comment` |

## Propuesta (no vinculante)

1. **Mantener ambos generadores experimentales** en `license-audit` durante el
   ciclo actual; los tests validan estructura y las limitaciones se documentan.
2. Como candidato principal para una futura integración de producto/CI, preferir
   **CycloneDX 1.6** (o 1.5 si un consumidor concreto aún no soporta 1.6) por su
   representación directa de componentes, propiedades de presencia/clase y grafo
   de dependencias, manteniendo los tokens Arch crudos sin falsificar SPDX.
3. Mantener **SPDX 2.3** como salida secundaria orientada a cumplimiento de
   licencias, aceptando `NOASSERTION` cuando la expresión SPDX no sea segura y
   conservando la evidencia raw en `comment`.
4. Antes de fijar formato definitivo: aprobar ADR, validar contra esquemas
   oficiales en CI sin red (vendorizados o con validadores instalados), definir
   política de hashes/firmas de artefactos y cómo se obtiene el cierre de
   dependencias real de pacman sin depender solo de `profile.yaml`.

## Decisiones de representación ya aplicadas en el generador experimental

- Todo componente incluye `zankouria:presence` (`installed`, `declared`,
  `installed+declared`, `transitive`, `transitive-unresolved`),
  `zankouria:catalog-status` (`verified`, `not_in_catalog`, `unresolved`),
  `zankouria:license-class`, `zankouria:closure-license-class`,
  `zankouria:raw-license-class`, `zankouria:license-raw` (o equivalente en
  `comment` SPDX), `zankouria:profiles` y `zankouria:anomalies`.
- Si la clase efectiva es `Unknown`, no se emite bloque `licenses` en CycloneDX ni
  expresión de licencia en SPDX (`NOASSERTION`); el raw queda como evidencia en
  propiedades/comentario. Un `Proprietary` con `license_raw` FOSS tampoco emite
  `licenses`/expresión FOSS (se conserva la evidencia raw en propiedades/comentario);
  el validador estructural y el gate rechazan documentos que lo incumplan. Así un
  paquete no catalogado con `license_raw: [MIT]` no se etiqueta FOSS.
- `filesAnalyzed: false` en SPDX: el SBOM es de paquetes, no de ficheros.
- `zankouria:format-status = experimental-not-certified` en cada documento.
- `documentNamespace` SPDX deriva de componentes + versión + timestamp; CycloneDX
  deriva `serialNumber` UUID v5 de componentes + versión + timestamp. Con timestamp
  fijo (o `SOURCE_DATE_EPOCH`) los tres formatos son reproducibles byte a byte; el
  comando `gate` lo verifica y exige timestamp reproducible.

## Limitaciones abiertas

- No hay validación contra el JSON Schema oficial completo de CycloneDX/SPDX.
- No hay PURL ni CPE normalizados todavía (solo `name`, `version`, URL de
  catálogo y propiedades); un consumidor de vulnerabilidades requeriría añadirlos
  con política de identidad de paquete.
- No hay hashes de paquetes reales desde `pacman -Q`; el fixture de ejemplo usa
  hashes sintéticos explícitamente marcados.
- No hay cobertura de ficheros, firmas ni provenance de build (SLSA/attestations).
- No se incluyen dependencias no declaradas en catálogo/perfil/fixture/pacman -Qi;
  el SBOM no debe interpretarse como cierre completo de dependencias del sistema.
