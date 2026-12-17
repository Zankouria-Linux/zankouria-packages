# Hoja de ruta funcional de perfiles

**Aviso de alcance (H-03):** esta hoja de ruta es arquitectura/experimental y
no cambia el alcance formal de Zankouria 0.1 definido por ADR-0017 ni el
backlog. Los perfiles especializados (AI/ML, Development, Gaming, etc.)
permanecen fuera de 0.1 y en M4/ZK-046 como trabajo futuro; **0.1 no está
finalizada** y nada de esto promete disponibilidad o implementación verificada.
No se modifican ADR aprobadas ni `docs/TASK_BACKLOG.md`.

## Estado actual del contrato (experimental)

| Elemento | Estado | Evidencia |
|---|---|---|
| Contrato común de perfiles v1.0 (schema JSON + validador fail-closed) | Entregado localmente en `profiles/` | `profiles/schema/*.json`, `profiles/validate_profiles.py` |
| Perfil Base ligero (`base`) | Entregado localmente; manifiesto FOSS de 9 paquetes | `profiles/base/profile.yaml`; probado en catálogo Arch 2026-12-17 |
| Add-ons GPU AMD/NVIDIA/Intel (`kind: gpu-compute`) | Manifiestos experimentales, opcionales, `default_enabled: false` | `profiles/addons/*/profile.yaml` |
| Catálogo verificado Arch/Zankouria (2026-12-17) | Entregado localmente; solo oficial/Zankouria, sin Unknown/AUR | `profiles/catalog/verified-packages.yaml`, `docs/CATALOG.md` |
| Matriz de software y propuestas no admitidas | Entregada localmente | `profiles/docs/CATALOG.md` |
| Perfiles Development, AI/ML, Data Engineering, Local LLM, Gaming | Propiedad de Agentes 4–8; en progreso en sus ramas; no incluidos en esta rama | Handoff `agent-01-evidence/profile-contract-handoff.md` |
| Consumo por CLI/instalador (`archinstall`) | No implementado en esta rama; solo contrato de plan JSON documentado | `docs/ARCHITECTURE.md` |
| Integración real con hardware/modelos/consentimiento/SBOM | No iniciado; fuera de 0.1 | Pendiente |

## Secuencia funcional propuesta (fuera del alcance formal de 0.1)

1. **Contrato y catálogo (esta fase):** schema v1.0, Base, add-ons GPU,
   catálogo verificado, validador/resolutor y pruebas; revisión de perfiles de
   Agentes 4–8 contra schema/validador y composición.
2. **Perfiles de dominio como datos:** Development, AI/ML (CPU), Data
   Engineering, Local LLM y Gaming usando solo el catálogo verificado; cada
   uno opcional, sin drivers GPU, con advertencias de Mixed/Proprietary/
   multilib/upstream y documentación. La integración de sus PRs dependerá de
   revisión (no de esta fase).
3. **Consumo por CLI/instalador:** wrapper/lector del plan JSON en el flujo de
   `archinstall` (instalación por perfil, selección múltiple, deduplicación,
   avisos y consentimiento explícito para Mixed/Proprietary). Requiere cambios
   posteriores en `zankouria-linux`/CLI y pruebas de instalación; no se hace
   aquí ni se declara hecho.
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

## Dependencias con otros agentes (ciclo `distribution-features-2026-12-17`)

- **Agentes 4–8 (perfiles):** aportan `profiles/{development,ai-ml,data-engineering,local-llm,gaming}/profile.yaml` usando el esquema v1.0 y solo paquetes de `profiles/catalog/verified-packages.yaml`; Agent 1 revisará validez, composición y catálogo en seguimiento.
- **Agentes 2–3 (branding/instalador):** el instalador 0.1 mantiene KDE Plasma por defecto (`archinstall`), fuera del Base ligero; no se modifica aquí. La futura lectura del plan de perfiles es trabajo posterior separado.
- **Agente 9 (auditoría R2):** hallazgos H-03/H-04 incorporados en handoff v1.1, catálogo, docs y pruebas; pendiente nueva verificación independiente.
- **Producto/backlog:** cualquier conversión de perfiles en alcance de release requiere decisión futura explícita; este documento no la toma ni altera ADR/backlog.

## Criterios de parada / honestidad

- No se declara ningún perfil instalable/verificado en hardware, ni 0.1
  finalizada, ni disponibilidad de modelos/datasets, ni soporte completo de
  NVIDIA/ROCm/oneAPI.
- Un perfil solo puede promoverse si: schema/validador verdes, todos sus
  paquetes en catálogo verificado con licencia procedente, composición sin
  duplicados/conflictos, avisos/consentimiento correctos, pruebas en chroot/VM
  y, si hay GPU, hardware físico y revisión legal/consentimiento aplicables.
