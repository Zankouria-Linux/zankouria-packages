# Perfil Gaming modular (Zankouria Linux)

Manifiesto de contrato `schema_version: "1.0"` para el perfil `gaming`.
Es un perfil **no base** (`default_enabled: false`): nunca se instala por
sí solo y no modifica el sistema base. La instalación real de paquetes,
volcado de `pacman.conf` o drivers no forma parte de este repositorio.

El perfil es **composable**: `profile.yaml` contiene el manifiesto plano
validado por el resolvedor central (25 paquetes del catálogo verificado: 4
`required` FOSS y 21 `optional` opt-in), y `subprofiles.yaml` declara los
grupos funcionales: Gaming FOSS base, compatibilidad 64-bit, compatibilidad
32-bit (multilib), Steam, herramientas y add-ons GPU AMD/Intel/NVIDIA.
Gaming base, compatibilidad 64-bit y herramientas **no requieren** `[multilib]`;
Steam, los `lib32-*` y las variantes de 32 bits de los add-ons GPU sí lo
requieren de forma explícita (`MULTILIB.md`).

## Documentos

- `CATALOG.md`: inventario verificado (fecha, fuente, versión, licencia,
  rol, dependencias, condiciones hardware y justificación), incluidas las
  propuestas AUR revisadas que el contrato no admite en perfiles activos.
- `PENDING_CATALOG.md`: propuestas de paquetes oficiales verificados localmente
  pero ausentes del catálogo central y AUR revisado no admitido; ninguno entra
  al perfil activo.
- `subprofiles.yaml`: presets de composición (no consumidos aún por el
  validador central) con `default_enabled: false`, dependencias/conflictos y
  mapeo 1:1 con los paquetes de `profile.yaml`.
- `SUBPROFILES.md`: agrupación funcional (Gaming base, Steam, Gaming tools,
  Compatibility layers, GPU-specific gaming), correspondencia con roles y
  composición sin multilib.
- `COMPATIBILITY.md`: Steam, Steam Play/Proton, Wine, DXVK/VKD3D, Lutris,
  Heroic, mandos y arquitecturas soportadas; qué es cliente/servicio
  propietario y qué es herramienta libre.
- `LICENSES.md`: clasificación FOSS/Mixed/Proprietary, evidencias y
  redistribución; contenido de terceros y juegos quedan fuera.
- `EXECUTION.md`: flujo de selección, flags/consentimientos exactos, multilib,
  GPU y verificación; la CLI 0.1 ya implementa `plan`/`install` con
  confirmación, mientras `subprofiles.yaml` es todavía un preset documental.
- `MULTILIB.md`: por qué se requiere `[multilib]`, impacto y flujo de
  consentimiento sin editar `pacman.conf` automáticamente.
- `GPU.md`: componentes y condiciones por AMD, Intel, NVIDIA y Nouveau;
  FOSS-first, sin drivers automáticos ni paquetes `nvidia*` en este perfil.

## Estado

Manifiesto de contrato/arquitectura, no una promesa de disponibilidad ni
de compatibilidad con juegos concretos. Las pruebas del perfil son estáticas
y de resolvedor (incluida simulación de `pacman.conf` sin `[multilib]`).
La evidencia funcional acotada del ciclo (host CachyOS, 2026-12-29, informe
`14-hardware-functional-validation.md`) incluye enumeración con `vulkaninfo
--summary`, render Vulkan básico con `vkcube` (2 frames, RADV GFX1201) y un
kernel HIP `vecadd` en AMD RX 9070 XT; es evidencia de host de pruebas, no de
la ISO Zankouria ni de una instalación Zankouria, y no se probaron Steam,
Proton, juegos reales, frames de juego, GPUs NVIDIA/Intel físicas ni anti-cheat.
Las versiones del inventario son una foto de Arch Linux al 2026-12-17.
