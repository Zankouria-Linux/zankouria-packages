# Flujo de selección, consentimiento y ejecución

La CLI 0.1 (`zankouria profile plan/check/install`) ya implementa el
resolvedor central, la puerta de multilib (lectura de `pacman.conf`, sin
editarlo), el inventario no libre y el consentimiento explícito. Los
subperfiles de `profiles/gaming/subprofiles.yaml` son presets declarativos
validados por tests; el resolvedor central todavía no los consume como unidad
y la activación de opcionales es paquete a paquete.

## 1. Descubrimiento y selección explícita

1. `profiles/gaming/profile.yaml` se descubre por datos; `default_enabled`
   es `false`. Nunca se añade a una composición por detección de hardware ni
   por defecto.
2. El usuario pide explícitamente el perfil (`zankouria profile plan gaming`
   / `install gaming`). El resolvedor añade `base` y expande
   `depends_on: ["base"]`.
3. Solo los paquetes `required` del perfil forman la base mínima (`gaming-base`
   en `subprofiles.yaml`: `vulkan-icd-loader`, `vulkan-tools`, `mangohud`,
   `gamemode`), todos FOSS de `extra`. Ningún paquete `optional` (compat 64-bit
   Wine/VKD3D, compat 32-bit `lib32-*`, Steam, herramientas, add-ons GPU)
   se instala sin selección explícita del usuario.
4. Activación exacta de opcionales (repetir `--include-optional` por paquete):
   - Gaming base sin opcionales ni multilib:
     `zankouria profile plan gaming --json` (solo `required`; `ok: true` con
     `repo_data` sin `[multilib]`; no modifica el sistema).
   - Herramientas/compat 64-bit sin multilib:
     `zankouria profile plan gaming --include-optional gamescope --include-optional goverlay --include-optional lutris --include-optional wine --include-optional vkd3d --include-optional winetricks --json`.
   - GPU AMD 64-bit sin multilib: añadir
     `--include-optional mesa --include-optional vulkan-radeon` (Intel:
     `vulkan-intel`; Nouveau: `vulkan-nouveau`); es alternativo, no mezclar
     vendors.
   - Multilib + Steam (solo con `[multilib]` ya habilitado manualmente por el
     usuario): `--include-optional steam` más el proveedor GPU 32-bit
     correspondiente (`lib32-vulkan-radeon` o `lib32-vulkan-intel`); el plan
     exige consentimiento Propietario.
5. No hay auto-instalación de launchers, drivers GPU, paquetes AUR ni
   contenido de terceros. `subprofiles.yaml` no se consume aún; sus roles
   reflejan los de `profile.yaml` y su activación efectiva es
   `--include-optional`.

## 2. Comprobaciones previas (advisory)

- Arquitectura `x86_64`; el contrato del resolutor rechaza intersecciones de
  arquitecturas vacías.
- GPU con soporte Vulkan para Steam/Proton/Gamescope; el perfil declara
  `requires_gpu: true` con vendors `amd`, `intel`, `nvidia`. La detección de
  GPU es informativa (`zankouria profile check/plan`): no instala drivers.
- Mínimos declarados: 4 GB RAM y 10 GB disco para el perfil sin juegos; los
  juegos, prefijos Wine/Proton (Wine ~0,6 GB instalado, Wine Mono+Gecko
  ~0,45 GB) y drivers NVIDIA (~1,7 GB entre 64 y 32 bits) requieren
  bastante más espacio. Las cifras son de la API Arch 2026-12-17.
- No se promete compatibilidad con juegos concretos ni anti-cheat.

## 3. Puerta de licencias y consentimiento explícito

Antes de instalar nada, el instalador/CLI muestra al usuario:

- resumen por clase (`FOSS`, `Mixed`, `Proprietary`, `Unknown` siempre 0);
- inventario no libre: `steam` (Proprietary, Steam Subscriber Agreement);
- aviso de que las propuestas AUR (`heroic-games-launcher-bin`,
  `proton-ge-custom-bin`, `protonup-qt`, `dxvk-bin`, `vkbasalt`,
  `input-remapper`, `xpadneo-dkms`, `xone-dkms`, `dualsensectl`,
  `game-devices-udev`, `jstest-gtk-git`) **no** forman parte del perfil
  activo y no se instalarán automáticamente (el contrato rechaza AUR en
  perfiles activos); ver `PENDING_CATALOG.md`;
- aviso de que paquetes oficiales verificados localmente pero ausentes del
  catálogo central (`steam-devices`, `vulkan-mesa-layers`,
  `lib32-vulkan-mesa-layers`, `umu-launcher`, `antimicrox`,
  `sc-controller`, `intel-media-driver`, `libva-intel-driver`,
  `lib32-vulkan-nouveau`, `nvidia-prime`, `libva-nvidia-driver`) tampoco se
  instalan desde este perfil hasta su incorporación en seguimiento;
- cualquier paquete `Mixed`/`Proprietary` exige confirmación afirmativa
  explícita. Para Steam:
  - `zankouria profile plan ... --include-optional steam --json` devuelve
    `requires_explicit_consent: true`, `proprietary_packages: ["steam"]` y
    motivo en `consent.reasons`; `plan`/`check` son solo lectura.
  - `zankouria profile install gaming --include-optional steam` pide
    confirmación interactiva `¿Aceptas explícitamente instalar paquetes
    Proprietary? [s/N]` o acepta `--accept-proprietary` (consentimiento
    explícito por flag); si se rechaza/cancela sale con código 3
    `ERROR[CONSENT_REQUIRED]` sin aplicar cambios. `--accept-mixed` existe
    para futuros paquetes Mixed (hoy gaming no declara ninguno).
  - si el usuario no acepta el inventario no libre (por ejemplo Steam), se
    omiten esos `optional` y se conserva la base FOSS.

El perfil activo solo contiene Steam como propietario; no incluye Mixed ni
Unknown. Los drivers NVIDIA propietarios/abiertos se documentan fuera del
perfil (`GPU.md`); si el usuario decide usarlos, la ruta es un add-on
`gpu-compute` o instalación manual explícita con su propio consentimiento.

## 4. Puerta de multilib (explícita, sin edición automática)

Si el usuario selecciona Steam, `lib32-*` o cualquier entrada `multilib`
(subperfiles `compat-32`, `steam` o parte 32-bit de `gpu-amd`/`gpu-intel`/
`gpu-nvidia`):

1. La CLI lee `/etc/pacman.conf` (solo lectura) y detecta si `[multilib]`
   está activo.
2. Si no lo está:
   - sin paquetes multilib seleccionados, el plan sigue `ok: true`, excluye
     los opcionales multilib como `multilib_disabled` y no emite
     `MULTILIB_DISABLED`;
   - si se pidió `--include-optional steam`/`lib32-*`, el plan devuelve
     `ok: false` con `MULTILIB_DISABLED`, `multilib.required: true` y esos
     paquetes no entran en `to_install`.
3. Si el usuario decide habilitar multilib, debe editar
   `/etc/pacman.conf` él mismo (o un administrador): el perfil no modifica el
   archivo, no descomenta `[multilib]`, no añade `Include` ni toca `SigLevel`.
   Se muestra el fragmento exacto de `MULTILIB.md` y el impacto; tras
   habilitarlo manualmente, se repite `plan`/`install`.
4. No se debilita `SigLevel`, no se añaden repositorios no firmados y no se
   mezclan snapshots incompatibles.
5. Si el usuario rechaza multilib, se omiten esos opcionales y el resto
   (`gaming-base`, `compat-64`, `tools`, GPU 64-bit) sigue siendo válido.

## 5. Puerta de GPU y drivers

1. El usuario elige el subperfil/add-on GPU (AMD, Intel, Nouveau) como
   `optional` explícito vía `--include-optional`; no se instala por detección.
2. Antes de instalar el grupo se muestra driver/proveedor y condiciones
   hardware; los paquetes `nvidia*`/`lib32-nvidia*` quedan fuera de
   `profile.yaml` por el contrato (reservados a `kind: gpu-compute`) y solo
   pueden venir de un add-on explícito o decisión manual fuera de este perfil.
3. Si hay usuarios propietarios NVIDIA, se muestra el inventario no libre y
   se exige consentimiento explícito; nunca se instala silenciosamente.
4. `steam` requiere un proveedor de `vulkan-driver` y `lib32-vulkan-driver`;
   si el usuario eligió Steam sin grupo GPU o sin proveedor 32-bit compatible,
   el instalador debe avisar y no asumir un driver por su cuenta.

## 6. Instalación y verificación

- Solo paquetes de repositorios oficiales (`core`/`extra`/`multilib`) o
  `zankouria` listados en el catálogo verificado; sin AUR ni upstream en
  este perfil.
- Tras habilitar multilib/instalar drivers por decisión del usuario:
  `vulkaninfo --summary` debe listar al menos un ICD; `mangohud` y
  `gamemode` se prueban con una aplicación Vulkan/OpenGL cualquiera.
- Evidencia funcional acotada del ciclo (host CachyOS 2026-12-29, informe
  `14-hardware-functional-validation.md`): render Vulkan básico con `vkcube`
  (2 frames, RADV GFX1201, Mesa 26.3.3) y kernel HIP `vecadd` en AMD RX 9070 XT
  (`bad_results=0`). Es evidencia de host de pruebas, no de la ISO Zankouria ni
  de una instalación Zankouria. No se validó Steam/Proton/juegos ni GPUs
  NVIDIA/Intel físicas; en QEMU sin passthrough no se afirma validación de
  gaming.
- No se descargan juegos ni contenido de terceros en esta fase.
- Desinstalación/rollback manual: retirar los `optional` elegidos con la
  herramienta de paquetes; `base` no se toca. Si el usuario desea desactivar
  `[multilib]`, debe editar `pacman.conf` manualmente; el perfil no ofrece
  reversión automática de configuración del sistema.
