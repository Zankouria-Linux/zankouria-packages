# zankouria-cli

CLI de Zankouria Linux en Python. Depende de `python`, `python-yaml` (PyYAML)
y `zankouria-profiles` (catálogo verificado, manifiestos y validador/resolutor
central instalados en `/usr/share/zankouria/profiles/`).

La CLI **no duplica reglas** de perfiles: carga el validador central instalado
(`/usr/share/zankouria/profiles/validate_profiles.py`) y delega en él schema,
catálogo, dependencias, conflictos, licencias/procedencia, hardware,
arquitectura, GPU, AUR, opcionales, multilib, repositorios y firmas. Si el
catálogo/validador no está instalado falla cerrado con un mensaje que indica
instalar el paquete `zankouria-profiles` (`PROFILES_DIR_MISSING`/
`VALIDATOR_MISSING`/`CATALOG_MISSING`, exit 1). No hay fallback a Git,
worktrees, `cwd`, `$startdir` ni al directorio `profiles/` del repositorio.

## Comandos

```text
zankouria info                       identidad de la distribución
zankouria system info                información del sistema/hardware/red
zankouria doctor                     diagnóstico no-root (incluye GPU/driver,
                                     Plasma, repos, firmas, paquetes y config)
zankouria gpu info                   GPUs detectadas y driver vinculado en sysfs
zankouria repo status                repositorios, Include resuelto y SigLevel
zankouria welcome [--json]           bienvenida de primer arranque (solo lectura)
zankouria profile list [--json]
zankouria profile show ID [--json]
zankouria profile check ID [ID ...] [--json] [--include-optional PKG ...]
zankouria profile plan ID [ID ...] [--json] [--include-optional PKG ...]
zankouria profile install ID [ID ...] [--include-optional PKG ...]
                                     [--accept-mixed] [--accept-proprietary]
zankouria profile apply ID [ID ...]  alias temporal obsoleto de install
zankouria profile installed [--json]
```

Opciones comunes de perfiles/Welcome:

- `--profiles-root RUTA` (alias compatible `--profiles-dir`): override explícito
  de la raíz de perfiles. Variable de entorno documentada para tests/desarrollo:
  `ZANKOURIA_PROFILES_ROOT` (alias `ZANKOURIA_PROFILES_DIR`). Sin override se
  usa exactamente `/usr/share/zankouria/profiles`.
- `--state-dir DIR`: directorio que contiene `state.json` (por defecto
  `/var/lib/zankouria/profiles`; tests: `ZANKOURIA_PROFILE_STATE_DIR`).
- `--selection-file RUTA`: ruta de la selección pendiente
  (`/etc/zankouria/profile-selection.json`; tests:
  `ZANKOURIA_PROFILE_SELECTION_PATH`).
- `--include-optional PKG`: selección explícita de un paquete opcional
  (repetible). Por defecto **ningún** opcional se instala; se muestran como
  excluidos (`not_selected`). Los `required` + `recommended` son la selección
  por defecto. Un perfil con solo `required` está completo cuando están
  presentes.

## Descubrimiento, catálogo y estado

- Catálogo/manifests/validator: `/usr/share/zankouria/profiles/` instalados por
  `zankouria-profiles`; catálogo en
  `/usr/share/zankouria/profiles/catalog/verified-packages.yaml`.
- `profile list` muestra todos los perfiles disponibles (Base, Development,
  AI/ML, Data Engineering, Local LLM, Gaming y add-ons GPU) y su estado real
  (`Installed`, `Partially installed`, `Pending`, `Not installed`,
  `Inconsistent`), distinguiendo disponibles de instalados.
- `profile show ID` detalla descripción/finalidad, paquetes principales,
  tamaño aproximado desde `installed_size_bytes` del catálogo, dependencias,
  hardware, licencias (FOSS/Mixed/Proprietary), procedencia, opcionales,
  conflictos, multilib y GPU.
- `profile installed` **siempre** verifica los paquetes reales con `pacman -Qq`
  (solo lectura, sin root) además de leer el registro root-owned
  `/var/lib/zankouria/profiles/state.json`; no confía solo en el registro.
  Muestra faltantes y qué corregir (`zankouria profile install <id>`). Si
  pacman no responde falla cerrado con `PACKAGE_QUERY_UNAVAILABLE` (exit 1).
  - `installed`: paquetes esperados presentes (registro presente o, sin
    registro, todos los `required` del manifiesto — Base implícita incluida).
  - `partially_installed`: algunos esperados presentes y otros ausentes
    (desinstalación manual, transacción parcial/fallida/interrumpida).
  - `pending`: intención pendiente (`profile-selection.json` o registro
    `pending`) sin paquetes esperados instalados aún; nunca instala nada solo.
  - `not_installed`: sin registro/selección pendiente y ningún `required`
    presente.
  - `inconsistent`: registro corrupto/incoherente, consentimiento no consta o
    registro `installed` con contradicción real (p. ej. ningún paquete
    esperado presente).
- Selección pendiente de instaladores: `/etc/zankouria/profile-selection.json`
  (JSON cerrado `kind: zankouria.profile-selection`, `status: empty|pending`).
  Un JSON inválido, duplicado o con ID desconocido falla cerrado con
  `PENDING_SELECTION_INVALID`/`UNKNOWN_PROFILE` al consultarse en
  `profile list`/`installed`; Welcome lo muestra como error sin romperse.
- `state.json` (`kind: zankouria.profile.state`, root:root 0644, escritura
  atómica) guarda estado `pending|installed|partial|failed`, selección resuelta,
  paquetes por rol, opcionales elegidos, consentimientos explícitos
  (`mixed_accepted`/`proprietary_accepted`), transacción (backend, rc, tiempos,
  error) y verificación (`present`/`missing`). El registro `pending` se escribe
  atómicamente antes de pacman y el final (`installed`/`partial`/`failed`) tras
  capturar rc/señal y verificar con `pacman -Qq`. Los archivos antiguos
  `<id>.json` se ignoran y nunca convierten un perfil en instalado.

## Plan y compatibilidad

`check` y `plan` delegan en el validator central y son solo lectura (no
escriben, no ejecutan `pacman` de escritura, no piden root, no descargan, no
modifican `pacman.conf`). `plan` muestra:

- perfiles resueltos, solicitados y dependencias transitivas de perfiles y
  paquetes declarados (`required`, `recommended`, `optional`);
- ya instalados frente a nuevos a instalar, excluidos (`not_selected` /
  `unavailable`) y no disponibles;
- arquitectura detectada/requerida, RAM, disco libre, GPU detectada,
  add-ons GPU compatibles (nunca autoinstalados), drivers/runtimes compatibles;
- repositorios configurados, multilib habilitado/requerido, firmas y
  verificación de catálogo/manifiestos/paquetes;
- licencias FOSS/Mixed/Proprietary, inventario no libre con justificación,
  consentimiento explícito requerido y warnings;
- tamaño estimado a instalar desde `installed_size_bytes` del catálogo
  (estimación, no tamaño real de disco) y comando previsto (no ejecutado).

Política de multilib: si `[multilib]` no está habilitado, un plan por defecto
de Gaming no se bloquea (los paquetes multilib son opcionales y se muestran
excluidos/no disponibles); no se ofrece ni instala ningún paquete de
`[multilib]`. Si se pide explícitamente un opcional multilib sin multilib
habilitado, o si la selección requiere multilib, el plan falla cerrado con
`MULTILIB_DISABLED` y no se modifica `pacman.conf` automáticamente. Los
paquetes de repositorios no configurados o con firmas debilitadas nunca se
ofrecen/instalan (`REPOSITORY_NOT_CONFIGURED`/`REPOSITORY_INSECURE`); los
paquetes `zankouria` ya instalados por el instalador no exigen un repositorio
Zankouria de producción configurado. AUR (`AUR revisado`), `Unknown` y paquetes
`upstream` seleccionados se rechazan/fallan cerrado.

`plan --json` devuelve el objeto canónico del contrato v1.0 (`kind:
zankouria.profile.plan`, `ok`, `profiles`, `selected_profiles`, `packages`,
`transitive_packages`, `package_details`, `pacman_packages`,
`upstream_packages`, `installed`, `already_installed`, `new`, `to_install`,
`excluded`, `conflicts`, `issues`, `hardware_requirements`, `architecture`,
`gpu`, `licenses`, `license_summary`, `requires_explicit_consent`, `consent`,
`multilib`, `size`, `repositories`, `verification`, `warnings`,
`documentation`, `installed_known`, `has_changes`, `commands`).
`check --json` devuelve la resolución + `issues` sin `to_install`/`new`.

## Instalación segura

`zankouria profile install <id>...` (canónico; `apply` es alias temporal que
imprime aviso de deprecación):

1. Revalida catálogo/manifiestos/schema, dependencias, conflictos, hardware,
   arquitectura, GPU, repositorios/firmas y licencias mediante el validator
   central; recompone el plan definitivo en el momento de la transacción.
2. Rechaza planes incompatibles antes de pedir privilegios (`ok: false`,
   exit 1); no hay operaciones privilegiadas antes de la confirmación.
3. Muestra plan definitivo, inventario no libre, impacto de tamaño y warnings.
   Mixed/Proprietary exigen aceptación explícita e individual: prompts
   específicos (`[s/N]`) o flags explícitos `--accept-mixed` /
   `--accept-proprietary` (nunca implícitas por confirmar el plan).
   Sin consentimiento/confirmación sale 3 (`CONFIRMATION_REQUIRED`/
   `CONSENT_REQUIRED`) sin tocar el sistema.
4. Solo tras confirmación final (`[s/N]`, default No) solicita privilegios
   limitados a la transacción: como root ejecuta el helper interno que
   revalida y llama a `pacman`; como usuario invoca un único `pkexec` (sesión
   gráfica) o `sudo --` con argv fijo y sin shell. Si no hay elevación
   disponible sale 4 (`PRIVILEGE_REQUIRED`) sin cambios.
5. Backend pacman real aislado: `pacman -S --needed --noconfirm -- <paquetes
   validados>` mediante `subprocess` sin shell; sin `--skipinteg`, sin
   `TrustAll`/deshabilitar firmas, sin AUR, sin scripts remotos, sin fuentes
   desconocidas. Captura stdout/stderr/rc y señales (SIGINT). Escribe
   `state.json` `pending` antes de ejecutar y final `installed`/`partial`/
   `failed` después; interrupción/fallo sale 5 (`TRANSACTION_INTERRUPTED`/
   `PACMAN_FAILED`/`VERIFICATION_FAILED`) y la verificación final consulta
   `pacman -Qq`. **No existe reversión automática**; pacman deja el estado real.
6. Tests: nunca ejecutan pacman/sudo reales del host; usan
   `PacmanTransactionBackend(pacman_runner=...)` / `transaction_backend`
   inyectable con fake root/estado temporal.

Alias `profile apply`: mismo flujo exacto que `install`, con aviso
`apply está obsoleto; usa install` en stderr. No se documenta en completions;
se conserva por compatibilidad temporal (M-06).

Códigos de salida: `0` éxito/consulta/plan compatible; `1` error de
validación/catálogo/plan/estado; `2` uso incorrecto (argparse); `3`
confirmación/consentimiento cancelado o ausente; `4` privilegios no
disponibles; `5` transacción interrumpida/fallida/verificación incompleta.
Errores humanos: `ERROR[<CÓDIGO>]: mensaje` por stderr; con `--json` también
objeto `{"ok": false, "error": {"code": "...", "message": "..."}}` en stdout.

## Welcome y autostart KDE

`zankouria welcome [--json]` es solo lectura y sin root: muestra versión,
hardware, red, GPU, perfiles disponibles/instalados con su estado real,
selección pendiente, documentación, diagnóstico y comandos de consulta no
destructivos. Si falta el catálogo muestra error comprensible indicando
`zankouria-profiles` y sigue siendo utilizable/cerrable.

El paquete instala `/etc/xdg/autostart/zankouria-welcome.desktop`
(`OnlyShowIn=KDE;`) y `/usr/lib/zankouria/zankouria-welcome-autostart`. Se
ejecuta en la sesión gráfica del usuario normal (nunca root ni desde SDDM),
muestra la bienvenida en una ventana cerrable (`kdialog`/`zenity`/`konsole`/
`notify-send` como fallback) y guarda el marcador de usuario
`~/.local/state/zankouria/welcome-seen` para no reaparecer en cada login.
Cerrar la ventana con el botón Cerrar/Aceptar o Escape. Para reiniciarla
manualmente: `rm -f ~/.local/state/zankouria/welcome-seen` y volver a iniciar
sesión, o ejecutar `/usr/lib/zankouria/zankouria-welcome-autostart --force` /
`zankouria welcome` directamente. No sobrescribe configuraciones de usuario ni
descarga/instala nada.

## Repositorios/firmas (M-03)

`zankouria repo status` y `zankouria doctor` resuelven `Include` de
`/etc/pacman.conf` (rutas absolutas/relativas, globs, detección de ciclos y
errores) y evalúan el `SigLevel` efectivo por repositorio (propio o heredado
de `[options]`). `TrustAll`, `Never`, `Optional` en paquetes, `SigLevel`
ausente o tokens desconocidos se marcan como **INSEGURO** (exit 1 en
`repo status`; WARN visible en `doctor`), sin debilitar ni modificar nunca
`pacman.conf`. `Required DatabaseOptional`/`Required` con `TrustedOnly` es la
política segura esperada.
