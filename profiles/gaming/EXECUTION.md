# Flujo de selección, consentimiento y ejecución

El instalador/CLI 0.1 todavía **no implementa** este flujo; este documento
define el contrato operativo que debe cumplir. Las pruebas del perfil son
estáticas y verifican que el manifiesto no activa nada por defecto ni toca
`pacman.conf`.

## 1. Descubrimiento y selección explícita

1. `profiles/gaming/profile.yaml` se descubre por datos; `default_enabled`
   es `false`. Nunca se añade a una composición por detección de hardware ni
   por defecto.
2. El usuario pide explícitamente el perfil (`--profile gaming` en la CLI
   futura). El resolutor añade `base` y expande `depends_on: ["base"]`.
3. Solo los paquetes `required` del perfil forman la base mínima del perfil
   (cargador/herramientas Vulkan, MangoHud, GameMode), todos FOSS de `extra`.
   Ningún paquete `optional` (Steam, drivers GPU, Wine, Lutris, mandos,
   librerías de 32 bits) se instala sin selección explícita del usuario.
4. No hay auto-instalación de launchers, drivers GPU, paquetes AUR ni
   contenido de terceros.

## 2. Comprobaciones previas (advisory)

- Arquitectura `x86_64`; el contrato del resolutor rechaza intersecciones de
  arquitecturas vacías.
- GPU con soporte Vulkan para Steam/Proton/Gamescope; el perfil declara
  `requires_gpu: true` con vendors `amd`, `intel`, `nvidia`. La detección de
  GPU es solo informativa: no instala drivers.
- Mínimos declarados: 4 GB RAM y 10 GB disco para el perfil sin juegos; los
  juegos, prefijos Wine/Proton (Wine ~0,6 GB instalado, Wine Mono+Gecko
  ~0,45 GB) y drivers NVIDIA (~1,7 GB entre 64 y 32 bits) requieren
  bastante más espacio. Las cifras son de la API Arch 2026-12-17.
- No se promete compatibilidad con juegos concretos ni anti-cheat.

## 3. Puerta de licencias y consentimiento explícito

Antes de instalar nada, el instalador debe mostrar al usuario:

- resumen por clase (`FOSS`, `Mixed`, `Proprietary`, `Unknown` siempre 0);
- inventario no libre: `steam` (Propietario, Steam Subscriber Agreement);
- aviso de que las propuestas AUR (`heroic-games-launcher-bin`,
  `proton-ge-custom-bin`, `protonup-qt`, `dxvk-bin`, `vkbasalt`,
  `input-remapper`, `xpadneo-dkms`, `xone-dkms`, `dualsensectl`,
  `game-devices-udev`, `jstest-gtk-git`) **no** forman parte del perfil
  activo y no se instalarán automáticamente (el contrato rechaza AUR en
  perfiles activos);
- aviso de que paquetes oficiales verificados localmente pero ausentes del
  catálogo central (`steam-devices`, `vulkan-mesa-layers`,
  `lib32-vulkan-mesa-layers`, `umu-launcher`, `antimicrox`,
  `sc-controller`, `intel-media-driver`, `libva-intel-driver`,
  `lib32-vulkan-nouveau`, `nvidia-prime`, `libva-nvidia-driver`) tampoco se
  instalan desde este perfil hasta su incorporación en seguimiento;
- cualquier paquete `Mixed`/`Proprietary` exige confirmación afirmativa
  explícita; si el usuario no acepta el inventario no libre (por ejemplo
  Steam), se omiten esos `optional` y se conserva la base FOSS.

El perfil activo solo contiene Steam como propietario; no incluye Mixed ni
Unknown. Los drivers NVIDIA propietarios/abiertos se documentan fuera del
perfil (`GPU.md`); si el usuario decide usarlos, la ruta es un add-on
`gpu-compute` o instalación manual explícita con su propio consentimiento.

## 4. Puerta de multilib (explícita, sin edición automática)

Si el usuario selecciona Steam, `lib32-*` o cualquier entrada `multilib`:

1. Detectar si `[multilib]` está activo en `/etc/pacman.conf` (lectura).
2. Si no lo está, mostrar el bloque exacto y el impacto (`MULTILIB.md`) y
   pedir consentimiento explícito afirmativo.
3. El perfil/instalador **no** edita `/etc/pacman.conf` por su cuenta. El
   usuario (o administrador) habilita el repositorio tras revisar el cambio;
   el instalador solo puede mostrar el fragmento y esperar confirmación
   externa. Si el usuario rechaza, se omiten los paquetes `multilib`.
4. No se debilita `SigLevel`, no se añaden repositorios no firmados y no se
   mezclan snapshots incompatibles.

## 5. Puerta de GPU y drivers

1. El usuario elige el grupo GPU (AMD, Intel, Nouveau) como `optional`
   explícito; no se instala por detección.
2. Antes de instalar el grupo se muestra driver/proveedor y condiciones
   hardware; los paquetes `nvidia*`/`lib32-nvidia*` quedan fuera de
   `profile.yaml` por el contrato (reservados a `kind: gpu-compute`) y solo
   pueden venir de un add-on explícito o decisión manual fuera de este
   perfil.
3. Si hay usuarios propietarios NVIDIA, se muestra el inventario no libre y
   se exige consentimiento explícito; nunca se instala silenciosamente.
4. `steam` requiere un proveedor de `vulkan-driver` y `lib32-vulkan-driver`;
   si el usuario eligió Steam sin grupo GPU, el instalador debe avisar y no
   asumir un driver por su cuenta.

## 6. Instalación y verificación

- Solo paquetes de repositorios oficiales (`core`/`extra`/`multilib`) o
  `zankouria` listados en el catálogo verificado; sin AUR ni upstream en
  este perfil.
- Tras habilitar multilib/instalar drivers por decisión del usuario:
  `vulkaninfo --summary` debe listar al menos un ICD; `mangohud` y
  `gamemode` se prueban con una aplicación Vulkan/OpenGL cualquiera.
- No se descargan juegos ni contenido de terceros en esta fase.
- Desinstalación/rollback manual: retirar los `optional` elegidos con la
  herramienta de paquetes; `base` no se toca. Si el usuario desea desactivar
  `[multilib]`, debe editar `pacman.conf` manualmente; el perfil no ofrece
  reversión automática de configuración del sistema.
