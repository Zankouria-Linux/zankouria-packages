# Hoja de ruta funcional de perfiles

**Aviso de alcance:** esta hoja de ruta es contrato experimental de producto y
no cambia el alcance formal de Zankouria 0.1 definido por ADR-0017 ni el
backlog. Los perfiles están integrados como datos en `main`, pero no se
instalan automáticamente ni prometen disponibilidad o implementación verificada;
**0.1 no está finalizada**. No se modifican ADR aprobadas ni el backlog de
`zankouria-linux`.

## Estado actual del contrato (experimental)

| Elemento | Estado | Evidencia |
|---|---|---|
| Contrato común de perfiles v1.0 (schema JSON + validador fail-closed) | Entregado localmente en `profiles/` | `profiles/schema/*.json`, `profiles/validate_profiles.py` |
| Perfil Base (`base`) | 16 paquetes required (15 FOSS incluido `firefox` MPL-2.0 como navegador predeterminado + `linux-firmware` Mixed, excepción FOSS_POLICY) y 2 microcódigos opcionales Proprietary condicionados por CPU | `profiles/base/profile.yaml`; catálogo Arch 2026-12-17/2026-12-29/2026-12-30 |
| Add-ons GPU AMD/NVIDIA/Intel (`kind: gpu-compute`) | Manifiestos experimentales, opcionales, `default_enabled: false` | `profiles/addons/*/profile.yaml` |
| Catálogo verificado Arch/Zankouria (2026-12-30) | Entregado localmente; 261 paquetes (235 FOSS/9 Mixed/17 Proprietary), solo oficial/Zankouria, sin Unknown/AUR | `profiles/catalog/verified-packages.yaml`, `docs/CATALOG.md` |
| Matriz de software y propuestas no admitidas | Entregada localmente | `profiles/docs/CATALOG.md` |
| Perfiles Development, AI/ML, Data Engineering, Local LLM, Gaming | Integrados como datos en `main`; opcionales y `default_enabled: false` | `profiles/*/profile.yaml` y docs de cada perfil |
| Consumo por CLI/instalador | Implementado en `zankouria-cli` (`welcome`, `profile list/show/check/plan/install/installed`, alias temporal `apply`) con validador central; instaladores escriben selección pendiente `status: "empty"` en `/etc/zankouria/profile-selection.json` y estado en `/var/lib/zankouria/profiles/state.json` | `docs/ARCHITECTURE.md`, `packages/tools/zankouria-cli/README.md` |
| Integración real con hardware/modelos/consentimiento/SBOM | Parcial: consentimiento explícito en CLI/plan; detección GPU y auditoría SBOM/licencias pendientes | Pendiente |

## Secuencia funcional propuesta (fuera del alcance formal de 0.1)

1. **Contrato y catálogo:** schema v1.0, Base, add-ons GPU, catálogo
   verificado, validador/resolutor y pruebas; revisión continua de perfiles
   contra schema/validador y composición.
2. **Perfiles de dominio como datos:** Development, AI/ML (CPU), Data
   Engineering, Local LLM y Gaming usando solo el catálogo verificado; cada
   uno opcional, sin drivers GPU automáticos, con advertencias de
   Mixed/Proprietary/multilib/upstream y documentación. Cualquier cambio de
   manifiesto requiere validación y regeneración del snapshot de
   `zankouria-profiles`.
3. **Consumo por CLI/instalador:** la CLI `zankouria` ya consume el plan JSON
   en `/usr/share/zankouria/profiles/` (list/show/check/plan/install/installed,
   deduplicación, avisos, consentimiento explícito, estado real con pacman);
   los instaladores Archinstall/Calamares escriben la selección pendiente vacía
   y no instalan perfiles automáticamente. Las pruebas QEMU de instalación y
   la lectura de selección pendiente por CLI/instalador siguen pendientes.
4. **Madurez de GPU:** detección PCI ID/base versionada (ADR-0009), doble
   kernel y headers (ADR-0007), transición/rollback y consentimiento NVIDIA
   (ADR-0010, ADR-0013, ADR-0014, ZK-113/ZK-114/ZK-118), validación en hardware
   física y niveles `Installation/Compute/Hardware Tested`. Hasta entonces los
   add-ons son propuestas experimentales. `nvidia-580xx-*` no existe en repos
   oficiales Arch (solo AUR, prohibido): Maxwell/Pascal/Volta quedan fuera de
   esta add-on.
5. **AI/ML y aceleración:** plantillas `uv` reproducibles y separación de
   drivers/CUDA/frameworks (ADR-0006), auditoría de cierre/SBOM (ZK-022),
   modelos/datasets fuera de ISO con licencia Open Source AI Definition 1.0;
   `jax`, `vllm`, `open-webui` y variantes GPU de PyTorch/TensorFlow no son
   paquetes oficiales Arch actuales y quedan como propuestas upstream/AUR no
   admitidas hasta verificación y aprobación (nunca `required`).
6. **Datos y LLM local:** PostgreSQL/Valkey/SQLite/DuckDB/Arrow/Kafka y
   Ollama/llama-cpp/whisper-cpp sobre paquetes oficiales verificados; bases de
   datos, servicios y modelos requieren configuración/almacenamiento posterior
   fuera del perfil.
7. **Gaming FOSS:** Mesa/Vulkan/Wine/VKD3D/GameMode/MangoHud/Gamescope/Lutris
   sobre catálogo; DXVK/VKD3D-Proton/Heroic/vkBasalt/Bottles no son paquetes
   oficiales Arch actuales (propuestas futuras). Steam es propietario/multilib
   y solo podría ser opcional explícito con aviso; no entra en perfil FOSS por
   defecto.
8. **Snapshots y release:** versiones reales resueltas por snapshot firmado
   (ADR-0008/ZK-032/ZK-030/ZK-034), reproducibilidad y auditoría de licencias
   de release; antes de eso no hay promesa de disponibilidad ni de instalación
   reproducible de perfiles.

## Dependencias de producto

- **Perfiles de dominio (Development, AI/ML, Data Engineering, Local LLM, Gaming):** datos validados en `profiles/{development,ai-ml,data-engineering,local-llm,gaming}/profile.yaml`; usan solo el esquema v1.0 y paquetes de `profiles/catalog/verified-packages.yaml`. Cualquier cambio requiere validación, pruebas y regeneración del snapshot `zankouria-profiles`.
- **Instaladores:** Archinstall 4.5 es la ruta de referencia y Calamares 3.4.3 la ruta gráfica experimental (`zankouria-calamares` 3.4.3-1 + `zankouria-calamares-config`); ambos escriben `/etc/zankouria/profile-selection.json` con `status: "empty"` y no instalan perfiles. La futura selección de perfiles desde instalador es trabajo posterior.
- **CLI:** `zankouria-cli` depende de `zankouria-profiles` y `python-yaml` y falla cerrado si falta el catálogo/validador; el registro de estado es `/var/lib/zankouria/profiles/state.json`.
- **Producto/backlog:** cualquier conversión de perfiles en alcance de release requiere decisión futura explícita; este documento no la toma ni altera ADR/backlog.

## Criterios de parada / honestidad

- No se declara ningún perfil instalable/verificado en hardware, ni 0.1
  finalizada, ni disponibilidad de modelos/datasets, ni soporte completo de
  NVIDIA/ROCm/oneAPI.
- Un perfil solo puede promoverse si: schema/validador verdes, todos sus
  paquetes en catálogo verificado con licencia procedente, composición sin
  duplicados/conflictos, avisos/consentimiento correctos, pruebas en chroot/VM
  y, si hay GPU, hardware físico y revisión legal/consentimiento aplicables.
