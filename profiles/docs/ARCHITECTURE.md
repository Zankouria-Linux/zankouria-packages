# Arquitectura de perfiles y composición de instalación

**Alcance:** contrato experimental de perfiles v1.0 y documentación de producto.
No modifica el alcance formal de Zankouria 0.1 (ADR-0017 se mantiene) ni declara
0.1 finalizada. No se modifican ADR aprobadas ni el backlog de
`zankouria-linux`. Los perfiles y add-ons están presentes en `main` y se
distribuyen mediante `zankouria-profiles` en `/usr/share/zankouria/profiles/`.

## Principios

- **Base ligero siempre presente:** el perfil `base` (`default_enabled: true`,
  FOSS) aporta el sistema mínimo Arch + identidad/CLI Zankouria. Toda
  composición lo incluye aunque no se pida.
- **Perfiles especializados opcionales y desactivados por defecto:**
  Development, AI/ML, Data Engineering, Local LLM y Gaming se activan por
  selección explícita (`default_enabled: false`); no arrastran drivers GPU.
- **Aceleradores GPU como complementos separados:** AMD/NVIDIA/Intel GPU Compute
  son add-ons `kind: gpu-compute` opt-in, con `driver_auto_install: false`.
  NVIDIA declara `Mixed`/`Proprietary` y `requires_explicit_consent: true`; no
  se instala automáticamente ni en silencio.
- **FOSS-first con excepciones explícitas:** `Mixed`/`Proprietary` solo con
  justificación por paquete, avisos y consentimiento (flujo ADR-0010
  pendiente). `Unknown` nunca se admite en perfil activo.
- **Datos, no código:** añadir un perfil es añadir `profiles/<id>/profile.yaml`
  validado; ni CLI ni instalador central contienen listas de perfiles.

## Capas del producto

```text
Instaladores experimentales: Archinstall 4.5 (ruta de referencia) y Calamares
3.4.3 (ruta gráfica alternativa; zankouria-calamares + zankouria-calamares-config)
KDE Plasma por defecto en la capa de escritorio/ISO, fuera del perfil Base ligero
        │
        ├── perfil Base (siempre) ── sistema mínimo Arch + zankouria-base/cli
        ├── perfiles de dominio opcionales (Development, AI/ML, Data Eng., Local LLM, Gaming)
        └── add-ons GPU opcionales (AMD/NVIDIA/Intel GPU Compute; explícitos)
```

KDE Plasma sigue siendo el escritorio por defecto del producto y se gestiona en
la selección de escritorio de los instaladores/ISO (donde viven
`zankouria-branding`, `zankouria-kde-theme`, `zankouria-wallpapers`). El perfil
Base declara honestamente las dependencias reales de `zankouria-base`: 14
paquetes FOSS required (incluidos red/Wi-Fi/Bluetooth/KDE applets), `linux-firmware`
(Mixed, excepción de firmware `FOSS_POLICY`) y los microcódigos opcionales
`intel-ucode`/`amd-ucode` (Proprietary, condicionados por CPU en hardware físico;
ninguno en invitados). No incluye drivers GPU propietarios ni stacks de cómputo.
Esto mantiene Base pequeño y auditable sin ocultar la excepción de firmware; no
reduce el compromiso de KDE por defecto en la instalación de escritorio.

Los repositorios funcionales (`core`, `system`, `ai`, `gpu`, `dev`, `gaming`,
`desktop`, `nvidia`) son destinos de artefactos; el perfil declara procedencia
y licencia por paquete, no por repositorio.

## Contrato de manifiesto y catálogo

- Manifiesto: `profiles/<id>/profile.yaml` (`schema_version: "1.0"`), reglas en
  `profiles/README.md` y `profiles/schema/profile.schema.json`.
- Base: `profiles/base/profile.yaml`. Add-ons GPU en
  `profiles/addons/<vendor>-gpu-compute/profile.yaml` (id = directorio).
- Catálogo verificado: `profiles/catalog/verified-packages.yaml`, solo paquetes
  reales de repos oficiales Arch (`core`/`extra`/`multilib`) o Zankouria
  (`zankouria`), con `license_raw` exacta y `license_class`
  `FOSS`/`Mixed`/`Proprietary`; sin `Unknown`, sin AUR, sin paquetes
  inventados. `AUR revisado` y `upstream` existen en el enum del schema para
  trazabilidad/futuro, pero el catálogo publicado no los incluye y el validador
  rechaza AUR en perfiles activos (`PACKAGE_POLICY`). Cualquier propuesta
  upstream futura requeriría entrada verificada propia, `role` recommended u
  optional y aviso de instalación vía venv/upstream, nunca required.
- La matriz humana y evidencia de las consultas Arch (2026-12-17 y 2026-12-29
  para M-11: firmware/microcódigo/deps de Base) está en `profiles/docs/CATALOG.md`.
- Clasificación de licencias: se registra la licencia propia verificada y se
  anotan cierres conocidos (p. ej. `nvidia-open-dkms`/`nvidia-settings` Mixed
  por `nvidia-utils`; `python-pytorch`/`tensorflow` Mixed por `intel-oneapi-*`
  propietario; `cuda`/`cudnn`/`nvidia-utils` Proprietary). La auditoría de
  cierre/SBOM ZK-022 sigue pendiente; este contrato no certifica licencias.

## Resolución de composición

Algoritmo en `profiles/validate_profiles.py::resolve_profiles` (fail-closed):

1. Validar selección: ID desconocido → `UNKNOWN_PROFILE`; Base siempre se
   añade; `depends_on` se expande en DFS con detección de ciclos
   (`DEPENDENCY_CYCLE`) y dependencias inexistentes (`UNKNOWN_DEPENDENCY`).
2. Conflictos: se comprueba la unión de `conflicts_with` de todos los perfiles
   seleccionados (aunque solo un lado lo declare) → `PROFILE_CONFLICT`. La
   validación global rechaza además un perfil cuyo cierre de dependencias
   incluya un conflicto.
3. Hardware: intersección de `architectures` (vacía →
   `ARCHITECTURE_INCOMPATIBLE`), `max` de RAM/disco, unión de `gpu_vendors` y
   `requires_gpu` si algún perfil lo exige, unión de notas.
4. Paquetes: deduplicación por `name`; si el mismo paquete aparece en varios
   perfiles se conserva el rol más fuerte (`required > recommended > optional`)
   y se registran los perfiles de origen; `source`/`license_class` deben
   coincidir con el catálogo y entre apariciones
   (`PACKAGE_METADATA_MISMATCH`/`PACKAGE_METADATA_CONFLICT`).
5. Licencias/seguridad: cualquier `Unknown` o AUR falla
   (`LICENSE_UNKNOWN_FORBIDDEN`/`SOURCE_NOT_ADMISSIBLE`); cualquier paquete
   GPU protegido fuera de `kind: gpu-compute` falla
   (`GPU_PACKAGE_OUTSIDE_ADDON`). `requires_explicit_consent` del plan es
   `true` si hay cualquier `Mixed`/`Proprietary` o si un add-on GPU lo declara.
6. Salida: plan JSON estable con `profiles` (base primero, resto ordenado),
   `packages` por rol, `pacman_packages` (core/extra/multilib/Zankouria),
   `upstream_packages` (solo si existiera catálogo upstream verificado),
   `warnings`, `hardware_requirements`, `license_summary`,
   `requires_explicit_consent`, `documentation`.

### Ejemplos de combinación conceptual

- **`Base + Development + AI/ML + AMD GPU Compute`**: Base aporta sistema y
  CLI; Development toolchain; AI/ML frameworks CPU (`python-pytorch` Mixed por
  Intel MKL → aviso/consentimiento en el plan); AMD add-on aporta
  `hip-runtime-amd`/`rocminfo` y opcionales ROCm. Sin duplicados: `python`,
  `git`, etc. se deduplican con rol más fuerte; no se instala driver NVIDIA ni
  paquetes oneAPI. Advertencias agregadas de AI/ML (si Mixed) y del add-on AMD
  (experimental, firmware/ROCm). Plan: `requires_explicit_consent: true` si
  AI/ML incluye PyTorch/TensorFlow Mixed.
- **`Base + Local LLM + NVIDIA GPU Compute`**: Local LLM aporta `ollama`/
  `llama-cpp` CPU-capaz; NVIDIA add-on aporta driver/DKMS/CUDA/opcionales con
  inventario no libre, `requires_explicit_consent: true`, `driver_auto_install:
  false`. Nunca se instala el add-on por detectar GPU; el instalador debe pedir
  confirmación explícita y rechazar modo `foss-only`.
- **`Base + Gaming + AMD/Intel GPU Compute`**: Gaming aporta Mesa/Vulkan/Wine/
  GameMode/MangoHud/Lutris (y `steam` solo si se acepta su licencia
  propietaria/multilib con aviso); el add-on GPU es independiente y explícito.
- **`Base` sola**: 16 paquetes required (15 FOSS incluido `firefox` MPL-2.0 como
  navegador predeterminado + `linux-firmware` Mixed como excepción FOSS_POLICY,
  inventariado sin consentimiento opt-in) y 2 microcódigos opcionales
  Proprietary condicionados por CPU; sin GPU. El plan por defecto no instala
  microcódigos automáticamente y la composición declara
  `includes_system_dependencies`/`includes_firmware_microcode`; el escritorio
  KDE se decide en la capa del instalador.

## Compatibilidad de versiones y evolución

- `schema_version` de manifiestos y catálogo es `"1.0"`. El validador soporta
  exactamente `"1.0"`; una versión desconocida falla cerrado
  (`UNSUPPORTED_SCHEMA_VERSION`). Cambios incompatibles futuros subirán versión
  de contrato/validador de forma explícita; no se reinterpretan manifiestos
  viejos en silencio.
- Los perfiles no fijan versiones de paquetes Arch (rolling). La resolución de
  versiones y reproducibilidad corresponden al snapshot fechado/artefacto
  futuro (ADR-0008/ZK-032, pendiente); el perfil es la selección lógica y la
  procedencia/licencia, no un lock de versiones.
- Los add-ons GPU registran `vendor` y `compute_stack`; la elección de flavor
  NVIDIA (open vs 580), doble kernel, transición y consentimiento
  (`/var/lib/zankouria/consent/`) siguen siendo trabajo futuro (ADR-0007,
  ADR-0010, ADR-0014, ZK-113/ZK-114/ZK-118). `nvidia-580xx-*` no existe en
  repos oficiales Arch (solo AUR, prohibido) y no se simula su disponibilidad.

## Consumo por CLI e instalador (sin tocar el instalador central)

1. Los consumidores (CLI `zankouria` y el validador central instalado en
   `/usr/share/zankouria/profiles/`) invocan
   `python3 /usr/share/zankouria/profiles/validate_profiles.py resolve --profile <id>... --json`
   o importan `load_catalog`, `load_profiles`, `validate_all`, `resolve_profiles`.
   La CLI no hace fallback a Git, worktrees, `cwd` ni al `profiles/` del repo.
2. El plan JSON es el contrato de salida: `zankouria profile list/show/check/plan`
   son solo lectura; `zankouria profile install <id>` (alias temporal
   `zankouria profile apply <id>`, con aviso de deprecación) revalida el plan,
   muestra `warnings`, `license_summary`, inventario no libre y
   `hardware_requirements`, exige confirmación y consentimiento explícito cuando
   `requires_explicit_consent` es `true`, y ejecuta pacman de forma aislada. El
   registro de estado vive en `/var/lib/zankouria/profiles/state.json` y la
   selección pendiente del instalador en `/etc/zankouria/profile-selection.json`.
   Los `upstream_packages` (si existieran) no se instalan con pacman: requerirán
   plantillas/venv `uv` futuras y no están cubiertos por el instalador actual.
3. Añadir un perfil nuevo solo requiere crear `profiles/<id>/profile.yaml`
   validado contra schema/catálogo; no se parchea el instalador ni la CLI. Los
   perfiles `development`, `ai-ml`, `data-engineering`, `local-llm` y `gaming` y
   los add-ons GPU ya están integrados como datos en `main`; cualquier cambio de
   CLI/instalador para consumir nuevas reglas es un trabajo posterior separado.
4. La validación de `profiles/` se ejecuta en CI (`tests/ci` en
   `zankouria-packages`) y localmente; el snapshot de `zankouria-profiles` debe
   regenerarse con `update-snapshot.sh` cuando cambie cualquier archivo de
   `profiles/` (incluidos estos documentos).

## Requisitos de hardware, licencias y modelos

- `hardware_requirements` es una cota declarativa (no certificación): mínimo
  RAM/disco, arquitectura, GPU/vendor. La detección real (`zankouria gpu info`/
  `doctor` y futura base PCI ID ADR-0009) pertenece al consumidor; no
  auto-selecciona add-ons GPU.
- Los modelos LLM/datasets no viajan en la ISO ni en los paquetes: se
  descargan/versiones aparte, con licencia propia (Open Source AI Definition
  1.0) y requisitos de disco/VRAM; el catálogo no los empaqueta ni promete
  soporte.
- `multilib` requiere habilitar `[multilib]` en `pacman.conf` (los perfiles que
  lo usan deben avisarlo en `warnings`); los paquetes `upstream`/venv no se
  instalan automáticamente.
- Firmware (`linux-firmware` y firmware GPU) es excepción explícita no FOSS:
  `linux-firmware` se declara en Base (Mixed) porque `zankouria-base` depende de
  él; los add-ons GPU no lo instalan automáticamente y el firmware GPU debe
  decidirse aparte. Los microcódigos Intel/AMD son opcionales Proprietary de
  Base condicionados por CPU (máximo uno en hardware físico; ninguno en VM).
