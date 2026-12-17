# Perfil Gaming modular (Zankouria Linux)

Manifiesto de contrato `schema_version: "1.0"` para el perfil `gaming`.
Es un perfil **no base** (`default_enabled: false`): nunca se instala por
sí solo y no modifica el sistema base. La instalación real de paquetes,
volcado de `pacman.conf` o drivers no forma parte de este repositorio.

## Documentos

- `CATALOG.md`: inventario verificado (fecha, fuente, versión, licencia,
  rol, dependencias, condiciones hardware y justificación), incluidas las
  propuestas AUR revisadas que el contrato no admite en perfiles activos.
- `SUBPROFILES.md`: agrupación funcional (Gaming base, Steam, Gaming tools,
  Compatibility layers, GPU-specific gaming) y correspondencia con roles.
- `COMPATIBILITY.md`: Steam, Steam Play/Proton, Wine, DXVK/VKD3D, Lutris,
  Heroic y arquitecturas soportadas; qué es cliente/servicio propietario y
  qué es herramienta libre.
- `LICENSES.md`: clasificación FOSS/Mixed/Proprietary, evidencias y
  redistribución; contenido de terceros y juegos quedan fuera.
- `EXECUTION.md`: flujo de selección, consentimiento explícito, multilib,
  GPU y verificación; el instalador 0.1 aún no existe.
- `MULTILIB.md`: por qué se requiere `[multilib]`, impacto y flujo de
  consentimiento sin editar `pacman.conf` automáticamente.
- `GPU.md`: componentes y condiciones por AMD, Intel, NVIDIA y Nouveau;
  FOSS-first, sin drivers automáticos ni paquetes `nvidia*` en este perfil.

## Estado

Manifiesto de contrato/arquitectura, no una promesa de disponibilidad ni
de compatibilidad con juegos concretos. No se probó en GPU física con
juegos reales; las versiones son una foto de Arch Linux al 2026-12-17.
