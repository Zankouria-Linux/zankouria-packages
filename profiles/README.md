# Perfiles de Zankouria Linux — contrato común v1.0

Contrato de datos para describir perfiles de software opcionales sobre una base
mínima, con procedencia y licencia por paquete, validación fail-closed y
composición determinista. **Estado experimental / hoja de ruta futura:** estos
perfiles no cambian el alcance formal de Zankouria 0.1 (ADR-0017: perfiles
especializados fuera de 0.1, ZK-046 en M4 como tarea futura) y no declaran 0.1
finalizada; ver [docs/ROADMAP.md](docs/ROADMAP.md).

## Estructura

```text
profiles/
  README.md                       este documento
  schema/profile.schema.json      JSON Schema declarativo 2020-12 (v1.0)
  schema/catalog.schema.json      JSON Schema del catálogo verificado
  validate_profiles.py            validador/resolutor reutilizable (Python 3 + PyYAML)
  catalog/verified-packages.yaml  catálogo verificado (solo Arch oficial/Zankouria)
  base/profile.yaml               perfil Base (default_enabled: true)
  addons/amd-gpu-compute/profile.yaml
  addons/nvidia-gpu-compute/profile.yaml
  addons/intel-gpu-compute/profile.yaml
  docs/ARCHITECTURE.md            arquitectura, composición y consumo
  docs/CATALOG.md                 matriz de software, licencias y fuentes (2026-12-17)
  docs/ROADMAP.md                 hoja de ruta y límites de alcance
```

Los perfiles de dominio (`profiles/development/`, `profiles/ai-ml/`,
`profiles/data-engineering/`, `profiles/local-llm/`, `profiles/gaming/`) los
implementan los Agentes 4–8 en sus ramas; esta rama solo define el contrato,
Base, add-ons GPU, catálogo, documentación y pruebas. **Añadir un perfil no
modifica el instalador central, la CLI, el schema ni el validador**: el
consumidor descubre `profiles/**/profile.yaml` por datos.

## Manifest `profile.yaml` (contrato v1.0)

Campos obligatorios (detalle exacto en `schema/profile.schema.json`; objeto
cerrado, sin campos extra):

| Campo | Reglas |
|---|---|
| `schema_version` | `"1.0"` exacto; otra versión se rechaza (`UNSUPPORTED_SCHEMA_VERSION`). |
| `id` | slug `^[a-z0-9]+(?:-[a-z0-9]+)*$`, único y igual al directorio padre. Base es `base`. |
| `name`, `description` | strings no vacíos. |
| `kind` | `base`, `development`, `ai-ml`, `data-engineering`, `local-llm`, `gaming`, `gpu-compute`. |
| `default_enabled` | Solo `base` puede ser `true`; cualquier otro perfil debe ser `false`. |
| `depends_on` | IDs existentes, sin duplicados, autodependencia ni ciclos. Base se incluye siempre implícitamente. |
| `conflicts_with` | IDs existentes; el conflicto se aplica si cualquiera de los lados lo declara. |
| `packages` | Lista no vacía de entradas de procedencia/licencia (abajo). |
| `hardware_requirements` | `architectures`, `min_ram_gb`, `min_disk_gb`, `requires_gpu`, `gpu_vendors`, `notes`. |
| `warnings` | Lista de strings; obligatoria no vacía si hay `Mixed`/`Proprietary`, `multilib`, `upstream` o `kind: gpu-compute`. |
| `documentation` | Lista no vacía de URLs `https://` o rutas relativas sin `..`. |
| `gpu_addon` | Obligatorio si y solo si `kind: gpu-compute` (ver abajo). |

Cada entrada de `packages` (todos los campos obligatorios):

```yaml
- name: gcc
  source: extra            # core | extra | multilib | zankouria | AUR revisado | upstream
  license_class: FOSS      # FOSS | Mixed | Proprietary | Unknown
  role: required           # required | recommended | optional
  dependencies: []         # nombres reales; informativo (pacman resuelve el cierre)
  hardware_conditions: []  # condiciones de hardware; vacío si es general
  justification: "Toolchain C/C++ base del perfil."
```

### Reglas de validación (fail-closed)

1. **Paquetes reales:** cada `name` debe existir en
   `catalog/verified-packages.yaml` con `source` y `license_class` idénticos;
   si no, `PACKAGE_NOT_VERIFIED` / `PACKAGE_METADATA_MISMATCH`. No hay
   nombres inventados ni placeholders.
2. **Sin `Unknown`:** `license_class: Unknown` se rechaza siempre
   (`LICENSE_UNKNOWN_FORBIDDEN`), igual que en el catálogo verificado.
3. **AUR no admitido:** `source: AUR revisado` se conserva en el enum del
   schema para trazabilidad, pero el validador rechaza paquetes AUR en perfiles
   activos (`SOURCE_NOT_ADMISSIBLE`) por `PACKAGE_POLICY` (AUR no es fuente de
   producción). El catálogo verificado tampoco contiene AUR.
4. **Licencias no libres explícitas:** `Mixed`/`Proprietary` solo en perfiles
   no-base, con justificación y `warnings` no vacía; en add-ons GPU
   `gpu_addon.requires_explicit_consent` debe ser `true` si existe cualquier
   `Mixed`/`Proprietary`. El consumidor debe mostrar el inventario y exigir
   confirmación explícita (flujo de consentimiento ADR-0010 aún pendiente).
5. **GPU no automática:** nombres de paquetes protegidos (`nvidia*`,
   `cuda*`, `cudnn*`, `nccl`, `cudss*`, `cutensor*`, `opencl-nvidia`,
   `rocm-*`, `hip-*`, `amdsmi`, `rocminfo`, `hsa-rocr`, `comgr`, `miopen*`,
   `rocblas*`, `rocfft*`, `rocsolver*`, `rocsparse*`, `roctracer*`,
   `rocprofiler*`, `intel-compute-runtime*`, `intel-oneapi*`, `level-zero*`,
   `oneapi*`, `intel-pti*`, `intel-level-zero*`, `intel-opencl*`) solo se
   admiten en perfiles `kind: gpu-compute`. Además `default_enabled: false`,
   `driver_auto_install: false` (literal) y `hardware_requirements.requires_gpu: true`
   con `gpu_vendors` coherente son obligatorios en add-ons GPU.
6. **Multilib y upstream:** `multilib` exige `warnings` no vacía y aviso de
   habilitar `[multilib]`; `source: upstream` no puede ser `required` y exige
   `warnings`. El catálogo verificado publicado solo contiene Arch oficial y
   Zankouria; las propuestas upstream/AUR van a la matriz/roadmap, no a
   `profile.yaml` activo.
7. **Duplicados/conflictos:** paquete duplicado dentro de un perfil se rechaza
   (`DUPLICATE_PACKAGE`); entre perfiles seleccionados se deduplica por nombre
   conservando el rol más fuerte (`required > recommended > optional`).
   Ciclos (`DEPENDENCY_CYCLE`), dependencias/conflictos inexistentes y
   conflictos con dependencias o entre perfiles seleccionados fallan cerrado.
8. **Hardware:** `gpu_vendors` no vacío exige `requires_gpu: true` y
   viceversa; al combinar se toma intersección de arquitecturas (vacía →
   `ARCHITECTURE_INCOMPATIBLE`), máximo de RAM/disco, unión de vendors/notas.
9. **Compatibilidad de versiones:** `schema_version` declara el contrato; solo
   `"1.0"` está soportado y cualquier otro valor falla cerrado. Los manifiestos
   no fijan versiones de paquetes: los snapshots futuros (ADR-0008/ZK-032,
   pendientes) resolverán versiones reales.

## Uso del validador

```bash
cd zankouria-packages
python3 profiles/validate_profiles.py validate
python3 profiles/validate_profiles.py validate --json
python3 profiles/validate_profiles.py list
python3 profiles/validate_profiles.py resolve --profile development --profile ai-ml --json
python3 -m unittest tests/ci/test_profiles_contract.py -v
```

Salida `0` si es válido; `1` si falla cualquier regla, con
`ERROR[<code>]: ...` en stderr o `{"ok": false, "error": {...}}` si `--json`.
Requiere Python 3 y PyYAML (ya instalado en CI `python-yaml` y en local); si
PyYAML falta, falla cerrado. El resolutor siempre incluye `base`, expande
`depends_on`, rechaza conflictos y devuelve un plan JSON estable con:

- `profiles` (base primero, resto ordenado), `packages` por rol (con
  `profiles` de origen), `pacman_packages`, `upstream_packages`;
- `warnings`, `hardware_requirements`, `license_summary`
  (`FOSS`/`Mixed`/`Proprietary`), `requires_explicit_consent`,
  `documentation`.

La CLI/instalador consumen ese plan JSON (subproceso o importando
`load_catalog`/`load_profiles`/`validate_all`/`resolve_profiles`) sin lógica de
perfiles embebida; el instalador `archinstall` conserva KDE Plasma como
escritorio por defecto fuera del perfil Base ligero. Ver
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) para el flujo de integración.

## Catálogo verificado

`catalog/verified-packages.yaml` solo contiene paquetes oficiales Arch
(`core`/`extra`/`multilib`) o Zankouria (`zankouria`), verificados contra la API
oficial Arch/PKGBUILDs el 2026-12-17, con `license_raw` exacta y clase
`FOSS`/`Mixed`/`Proprietary` (sin `Unknown`). Excluye, entre otros,
`rocm-hip-sdk` y metas ROCm con `LicenseRef-None`, `nvidia-580xx-*` (solo AUR)
y nombres no oficiales como `llama.cpp`, `vllm` u `open-webui`; `llama-cpp`
(con guion) sí es oficial `extra`. La matriz completa, fuentes, mantenimiento,
tamaños, dependencias y propuestas no admitidas está en
[docs/CATALOG.md](docs/CATALOG.md). Clasificar un paquete no certifica su
cierre ni su funcionamiento; la auditoría SBOM/cierre (ZK-022) sigue pendiente.

## Procedimiento de extensión

1. Crear `profiles/<id>/profile.yaml` con `schema_version: "1.0"`,
   `default_enabled: false`, `kind` correspondiente y `depends_on: ["base"]`
   (Base es implícito pero recomendado declararlo).
2. Usar exclusivamente paquetes presentes en `catalog/verified-packages.yaml`
   con `source` y `license_class` exactos; no incluir AUR, `Unknown`, paquetes
   GPU protegidos fuera de add-ons GPU ni nombres no verificados. Si falta un
   paquete real, documentarlo como propuesta en la matriz/roadmap y pedir su
   incorporación en revisión; no modificar el schema/validador/instalador.
3. Completar por paquete `dependencies`, `hardware_conditions` y
   `justification`; por perfil `hardware_requirements`, `warnings` (no vacía si
   aplica) y `documentation`.
4. Validar con `python3 profiles/validate_profiles.py validate` y resolver
   combinaciones con `resolve`. Añadir pruebas propias si el perfil introduce
   reglas específicas; las pruebas comunes viven en
   `tests/ci/test_profiles_contract.py`.
5. No documentar disponibilidad/implementación no verificada ni modificar ADR
   aprobadas/backlog/alcance de 0.1.

## Add-ons GPU

`amd-gpu-compute` (`gpu_addon.vendor: amd`, `compute_stack: rocm`,
`driver_auto_install: false`, `requires_explicit_consent: false`),
`nvidia-gpu-compute` (`nvidia`, `cuda`, `false`, `true`; incluye paquetes
Mixed/Proprietary reales), `intel-gpu-compute` (`intel`, `oneapi` como stack
mínimo FOSS Level Zero/OpenCL, `false`, `false`). Todos son opcionales,
`default_enabled: false`, exigen `requires_gpu: true` y nunca se instalan
automáticamente por detectar GPU; `nvidia-580xx-*` no existe en repos oficiales
Arch y no se incluye. Ver [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
[docs/ROADMAP.md](docs/ROADMAP.md) y la evidencia
`agent-01-evidence/profile-contract-handoff.md`.
