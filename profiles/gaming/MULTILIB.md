# Multilib: requisito explícito, nunca silencioso

## Qué paquetes del perfil lo requieren

Tienen `source: multilib` en `profile.yaml` (todos `optional`, ninguno se
instala automáticamente y forman `compat-32`/`steam`/parte 32-bit de los
add-ons GPU en `subprofiles.yaml`):

- Steam: `steam`.
- Compat-32: `lib32-mangohud`, `lib32-gamemode`, `lib32-vulkan-icd-loader`,
  `lib32-vkd3d`.
- GPU 32 bits: `lib32-mesa`, `lib32-vulkan-radeon`, `lib32-vulkan-intel`.

Verificados localmente pero aún fuera del catálogo central (no declarados):
`steam-devices`, `lib32-vulkan-mesa-layers`, `umu-launcher` y
`lib32-vulkan-nouveau`; `steam` ya arrastra `steam-devices`. Ver
`PENDING_CATALOG.md`.

`steam` depende además de `lib32-vulkan-driver`; en el perfil el proveedor
32-bit disponible es `lib32-vulkan-radeon` o `lib32-vulkan-intel` (y
`lib32-vulkan-nouveau` cuando se incorpore al catálogo central; o
`lib32-nvidia-utils` fuera de este perfil). Sin un proveedor 32-bit de
Vulkan, Steam no resuelve todas sus dependencias.

## Lo que NO requiere multilib

`gaming-base` (`vulkan-icd-loader`, `vulkan-tools`, `mangohud`, `gamemode`),
`compat-64` (`wine`, `wine-staging`, `winetricks`, `wine-mono`, `wine-gecko`,
`vkd3d`), `tools` (`gamescope`, `goverlay`, `lutris`) y los paquetes 64-bit de
los add-ons GPU (`mesa`, `vulkan-radeon`, `vulkan-intel`, `vulkan-nouveau`)
son `extra` y funcionan sin habilitar `[multilib]`. El resolvedor central
(`profile plan`/`resolve` con `repo_data` sin `multilib`) mantiene el plan
`ok: true`, excluye los opcionales multilib como `multilib_disabled` y no
emite `MULTILIB_DISABLED`; las pruebas de `tests/ci/test_profile_gaming.py`
simulan un `pacman.conf` sin `[multilib]` y verifican este comportamiento.

## Implicaciones

- Arch Linux solo habilita `[multilib]` en `pacman.conf` si el usuario lo
  edita; por defecto viene comentado. Es un cambio de configuración del
  sistema, no del perfil.
- Activa un repositorio adicional de paquetes de 32 bits (solo x86_64) y
  duplica bibliotecas gráficas (`lib32-mesa` ~58 MB instalados,
  `lib32-vulkan-*` ~18-45 MB, `lib32-mangohud` ~7 MB según API Arch del
  2026-12-17), además de dependencias transitivas.
- Mantener 32/64 bits sincronizados evita roturas tipo "partial upgrade";
  actualizar con el repositorio multilib habilitado y sin mezclar snapshots
  incompatibles.
- Los drivers Vulkan/OpenGL de 32 bits deben corresponder al hardware; no
  sustituyen al driver de 64 bits.
- Licencias: los `lib32-*` del perfil son FOSS; `lib32-nvidia-utils`
  (NVIDIA propietario, fuera del perfil) requiere consentimiento adicional.

## Flujo de consentimiento explícito (sin tocar `pacman.conf`)

1. El manifiesto declara los paquetes `source: multilib` y `warnings`
   menciona explícitamente que el usuario debe habilitar `[multilib]` en
   `pacman.conf`; el perfil `gaming` sigue `default_enabled: false`.
2. Al seleccionar un paquete multilib (`--include-optional steam` o
   `--include-optional lib32-*`), `zankouria profile plan`/`check` lee
   `pacman.conf` y devuelve `ok: false` con `MULTILIB_DISABLED` y
   `multilib.required: true`; no instala esos paquetes ni modifica el archivo.
   Si se omiten los paquetes multilib, el plan sigue siendo válido aunque
   `multilib.enabled` sea `false`.
3. Con `[multilib]` ya habilitado por el usuario/administrador, el plan exige
   consentimiento explícito para Steam (Propietario) y muestra:
   - que se requiere `[multilib]` y que está deshabilitado;
   - el fragmento exacto a añadir/descomentar:
     ```ini
     [multilib]
     Include = /etc/pacman.d/mirrorlist
     ```
   - el impacto (repo 32 bits, descarga/espacio, dependencias `lib32-*`).
4. Solo con confirmación explícita afirmativa del usuario se continúa. La
   confirmación no autoriza al perfil a editar `pacman.conf` por sí solo:
   el archivo del sistema lo modifica el usuario/administrador o un
   instalador con su propia política y consentimiento visible.
5. Si el usuario rechaza, se omiten los paquetes multilib y Steam; el resto
   del perfil (FOSS 64 bits) sigue siendo válido.
6. El perfil y sus pruebas **no** escriben `/etc/pacman.conf`, no ejecutan
   `pacman -Syu`, no descomentan secciones y no modifican `SigLevel`.
