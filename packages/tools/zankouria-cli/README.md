# zankouria-cli

CLI de Zankouria Linux en Python. Depende de `python`, `python-yaml` (PyYAML),
`zankouria-profiles` (catálogo verificado, manifiestos y validador/resolutor
central instalados en `/usr/share/zankouria/profiles/`) y `kdialog`
(`extra` oficial Arch 26.12.0-1, LGPL-2.0-or-later; ventana real cerrable del
primer inicio KDE).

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
zankouria doctor [--json]            diagnóstico no-root solo lectura (OS/kernel,
                                     CPU/memoria/almacenamiento, GPU/driver/Vulkan,
                                     Wi-Fi/Bluetooth/NetworkManager, microcódigo,
                                     firmware, repos/firmas/Include/multilib,
                                     KDE/Plasma/SDDM/servicios, paquetes, perfiles
                                     y composición real FOSS/Mixed/Proprietary/Unknown)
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
- **Frontera de privilegios (H-06):** los overrides `--profiles-root`/
  `--profiles-dir`/`--state-dir`/`--selection-file` y las variables
  `ZANKOURIA_*` son solo para operaciones no privilegiadas, tests y fixtures.
  El helper interno `profile _commit` **no acepta** esas flags (argparse las
  rechaza) ni variables de entorno: usa exclusivamente las rutas canónicas
  `/usr/share/zankouria/profiles` y `/var/lib/zankouria/profiles`. Si `profile
  install` necesita elevación con overrides no canónicos, falla cerrado
  (`PRIVILEGE_REQUIRED`, exit 4) antes de invocar `pkexec`/`sudo`. Si root
  ejecuta directamente con overrides no canónicos se rechaza
  (`UNTRUSTED_PATH`) antes de cargar el validador (excepción: backend de tests
  con `pacman_runner` inyectado que no toca root real). El helper/root valida
  que raíz de perfiles, `validate_profiles.py`, catálogo, archivos y state-dir
  sean root-owned, sin symlinks en componentes, sin escritura para
  grupo/otros, con state-dir 0755/archivo 0644; sanitiza entorno/cwd (`PATH`
  seguro, sin `PYTHON*`/`ZANKOURIA_*`/`LD_*`) y `zankouria` usa un launcher
  Python aislado (`/usr/bin/python3 -I`) con validación de
  `/usr/lib/zankouria` root-owned.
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
  - **Intención vs coincidencia ambiental:** un perfil no-Base (`default_enabled:
    false`; especializado o add-on GPU) **sin registro en `state.json` ni
    selección pendiente** se reporta `not_installed` aunque algunos de sus
    paquetes coincidan con Base u otros perfiles (p. ej. `python`/`git`
    compartidos): no se marca `partially_installed` por solapamiento. Si un
    perfil no-Base tiene **todos** sus `required` + `recommended` presentes sin
    registro, se reporta `inconsistent` con detalle "paquetes presentes sin
    registro" para no atribuir instalación sin intención registrada.
  - `installed`: registro `installed`/verificado con todos los paquetes
    esperados presentes; o **Base** (`kind: base`, `default_enabled: true`) sin
    registro con todos sus `required` reales presentes. Solo Base se calcula
    por paquetes reales sin registro.
  - `partially_installed`: registro de selección existente (installed/pending/
    partial/failed) con algunos esperados presentes y otros ausentes
    (desinstalación manual como `shfmt`, transacción parcial/fallida/
    interrumpida). Base sin registro también puede ser parcial si faltan
    paquetes reales.
  - `pending`: selección pendiente de instalador (`profile-selection.json`
    `status: pending`) sin registro, o registro `pending` sin paquetes
    esperados instalados aún; nunca instala nada solo.
  - `not_installed`: sin registro/selección pendiente; Base sin paquetes
    required presentes o perfil no-Base no seleccionado (aunque existan
    paquetes coincidentes ambientales).
  - `inconsistent`: registro corrupto/incoherente, consentimiento no consta,
    registro `installed` con contradicción real (p. ej. ningún paquete
    esperado presente) o no-Base con todos sus `required`+`recommended`
    físicamente presentes pero sin registro de selección.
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
  capturar rc/señal y verificar con `pacman -Qq`; `transaction.status` distingue
  `completed`, `failed` e `interrupted` y **nunca** se marca `installed`/
  `completed` sin verificación real de paquetes. El registro persistente no es
  fuente de verdad superior a pacman: `profile installed` detecta el estado real
  (parcial/inconsistente) aunque el registro diga otra cosa; un registro
  corrupto/inválido falla cerrado (`STATE_INVALID`, exit 1) sin
  sobrescribirse. Los archivos antiguos `<id>.json` se ignoran y nunca
  convierten un perfil en instalado. Una transacción interrumpida/parcial se
  puede reintentar con `profile install` (no es no-op y vuelve a verificar).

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
   Sin consentimiento/confirmación (incluidos `n`, EOF y SIGINT/SIGTERM
   recibidos durante los prompts) sale 3 (`CONFIRMATION_REQUIRED`/
   `CONSENT_REQUIRED`) sin tocar el sistema. Si ya se confirmó y llega
   SIGINT/SIGTERM antes de lanzar la transacción, sale 5
   (`TRANSACTION_INTERRUPTED`) sin ejecutar pacman.
4. Solo tras confirmación final (`[s/N]`, default No) solicita privilegios
   limitados a la transacción: como root ejecuta el helper interno que
   revalida y llama a `pacman`; como usuario invoca un único `pkexec` (sesión
   gráfica) o `sudo --` con argv fijo, sin shell y **sin rutas
   `--profiles-root`/`--state-dir`** (el helper fija las canónicas y las
   valida root-owned/sin symlinks antes de importar `validate_profiles.py` o
   escribir estado). Los IDs/opcionales del helper se sanitizan contra
   inyección de opciones; binarios `zankouria`/`pkexec`/`sudo` existentes
   deben ser root-owned sin escritura ajena. Si no hay elevación disponible,
   se cancela/interrumpe el prompt o hay overrides no canónicos con elevación,
   sale 4 (`PRIVILEGE_REQUIRED`) sin cambios ni procesos lanzados.
5. Backend pacman real aislado: `pacman -S --needed --noconfirm -- <paquetes
   validados>` mediante `subprocess` sin shell; sin `--skipinteg`, sin
   `TrustAll`/deshabilitar firmas, sin AUR, sin scripts remotos, sin fuentes
   desconocidas. Captura stdout/stderr/rc y maneja **SIGINT y SIGTERM**: se
   registra la intención de interrupción, se reenvía la señal al proceso hijo
   en su propia sesión, se espera su salida sin `kill -9` ni retirar
   `db.lck`/locks y se verifica el estado real con `pacman -Qq`; un fallo de
   hijo/backend o rc≠0 también queda registrado. Escribe `state.json`
   `pending` antes de ejecutar y final `installed`/`partial`/`failed` después;
   interrupción/fallo sale 5 (`TRANSACTION_INTERRUPTED`/`PACMAN_FAILED`/
   `VERIFICATION_FAILED`/`PACKAGE_QUERY_UNAVAILABLE`) y la verificación final
   consulta `pacman -Qq`. **No existe reversión automática**; pacman deja el
   estado real.
6. Tests: nunca ejecutan pacman/sudo reales del host; usan
   `PacmanTransactionBackend(pacman_runner=...)` / `transaction_backend`
   inyectable con fake root/estado temporal, señales inyectadas en tests
   (`tests/unit/test_cli_transaction_reliability.py`) y pruebas de frontera de
   privilegios/exploit bloqueado en
   `tests/unit/test_cli_transaction_security.py`.

Alias `profile apply`: mismo flujo exacto que `install`, con aviso
`apply está obsoleto; usa install` en stderr. No se documenta en completions;
se conserva por compatibilidad temporal (M-06).

Códigos de salida: `0` éxito/consulta/plan compatible; `1` error de
validación/catálogo/plan/estado (`STATE_INVALID`, `PLAN_INVALID`,
`PACKAGE_QUERY_UNAVAILABLE` antes de confirmar); `2` uso incorrecto
(argparse); `3` confirmación/consentimiento cancelado o ausente (incluye `n`,
EOF y SIGINT/SIGTERM en los prompts); `4` privilegios no disponibles o
elevación cancelada sin transacción; `5` transacción interrumpida/fallida/
verificación incompleta (`TRANSACTION_INTERRUPTED`, `PACMAN_FAILED`,
`VERIFICATION_FAILED`, `PACKAGE_QUERY_UNAVAILABLE` tras ejecutar).
Errores humanos: `ERROR[<CÓDIGO>]: mensaje` por stderr; con `--json` también
objeto `{"ok": false, "error": {"code": "...", "message": "..."}}` en stdout.

## Welcome y autostart KDE

`zankouria welcome [--json]` es solo lectura y sin root: muestra versión,
hardware, red, GPU, perfiles disponibles/instalados con su estado real,
selección pendiente, documentación, diagnóstico y comandos de consulta no
destructivos. Si falta el catálogo muestra error comprensible indicando
`zankouria-profiles` y sigue siendo utilizable/cerrable.

El paquete depende de `kdialog` e instala
`/etc/xdg/autostart/zankouria-welcome.desktop` (`OnlyShowIn=KDE;`,
`X-KDE-autostart-after=panel`),
`/usr/lib/zankouria/zankouria-welcome-autostart` y
`/etc/xdg/plasma-welcomerc`. Se ejecuta en la sesión gráfica del usuario
normal (nunca root ni desde SDDM/greeter) y muestra la bienvenida en una
ventana real cerrable priorizando
`kdialog --title "Zankouria Welcome" --msgbox <texto>` (botón Aceptar/Cerrar).
**Orden correcto:** `--title` va antes de `--msgbox`; al revés KDialog toma
`--title` como texto del mensaje y muestra una ventana mínima sin cuerpo.
`zenity --info` y `konsole` son fallbacks de ventana, y `notify-send` es solo
aviso transitorio.

- **Sentinel honesto:** `~/.local/state/zankouria/welcome-seen` solo se
  escribe tras confirmar/cerrar la ventana real (`rc=0` de `kdialog`/`zenity`/
  `konsole`). Si falla la GUI, no hay herramienta gráfica o solo se usó
  `notify-send`, **no** se marca `welcome-seen` y se registra el motivo en
  `~/.local/state/zankouria/autostart.log`; se reintentará en el siguiente
  login. El cierre con botón Aceptar/Cerrar (o `--force`) actualiza el
  marcador. **Solo es válido** un archivo regular (no symlink) legible con
  exactamente una línea `closed_at=<YYYY-MM-DDTHH:MM:SSZ>`; un archivo de
  0 bytes, vacío/blanco, truncado, corrupto, directorio, symlink o ilegible se
  ignora (Welcome se vuelve a mostrar y el motivo se registra en
  `autostart.log`). La escritura es atómica tras confirmación (temporal en el
  mismo directorio, `fsync` si `sync` está disponible, `mv`; fallback sin
  seguir symlinks en PATH mínimo) para no dejar un sentinel de 0 bytes ante un
  apagado forzado.
- **Diagnóstico JSON:** `zankouria doctor --json` imprime únicamente el JSON
  de contrato (`schema_version`, `status`, `code`, `summary`, `checks`) desde
  `doctor.build_report()` con exit 0/1/2; cada check lleva `id` ASCII estable,
  `name`, `status` (`OK|INFO|WARN|ERROR`) y `detail`. Si el diagnóstico falla
  de forma catastrófica devuelve JSON `BROKEN`/código 2 con `error`. El
  diagnóstico es solo lectura, sin root ni comandos destructivos; no
  certifica hardware/frameworks/GPU por paquetes presentes y no etiqueta
  `FOSS-only` si hay `Mixed`/`Proprietary`/`Unknown`.
- **Supresión limpia de Plasma Welcome Center (KDE `plasma-welcome`):** el
  paquete instala la configuración de sistema KConfig
  `/etc/xdg/plasma-welcomerc`:

  ```ini
  [General]
  LastSeenVersion=99.0.0
  ShowUpdatePage=false
  ```

  El daemon KDED `kded_plasma_welcome` abre `KConfig("plasma-welcomerc")`
  grupo `General`; KConfig lee `/etc/xdg/plasma-welcomerc` como configuración
  de sistema y la superpone con `~/.config/plasma-welcomerc` (el usuario solo
  sobrescribe claves locales). Con `LastSeenVersion=99.0.0`, la versión previa
  es mayor que la actual de Plasma, no es un primer inicio ni una actualización
  significativa (`ShowUpdatePage=false` evita además el Welcome Center tras
  futuras actualizaciones), por lo que no se lanza `plasma-welcome`; el daemon
  escribe después la versión actual en la configuración de usuario. Funciona
  también para usuarios existentes sin configuración local ni `/etc/skel`
  (verificado con `kreadconfig6 --file plasma-welcomerc` usando
  `XDG_CONFIG_DIRS` como cadena de sistema; no se requiere copia en
  `/etc/skel`, aunque el usuario puede lanzar `plasma-welcome` manualmente si
  lo desea). No se modifica el paquete `plasma-welcome` ni se mata su proceso;
  Zankouria Welcome es la bienvenida de primer inicio KDE.
- **Orden/visibilidad:** el `.desktop` usa `X-KDE-autostart-after=panel` y el
  script espera 2 s por defecto (`ZANKOURIA_WELCOME_DELAY=0` lo desactiva) tras
  el arranque del panel para que `kdialog` quede visible con el escritorio ya
  iniciado; con Plasma Welcome Center suprimido no hay otra ventana que la
  tape y no se depende de su orden de arranque.
- Reinicio manual: `rm -f ~/.local/state/zankouria/welcome-seen` y volver a
  iniciar sesión, o ejecutar
  `/usr/lib/zankouria/zankouria-welcome-autostart --force` /
  `zankouria welcome`. No sobrescribe configuraciones de usuario ni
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

## Empaquetado reproducible

`zankouria-cli-0.1.0.tar.gz` se regenera de forma determinista y portable con
`python3 build-tarball.py [SALIDA] [--overlay DIR] [--overlay-rev REV]`
(desde la raíz del repositorio). Sin overlay empaqueta los archivos de esta
rama. Con `--overlay` solo admite los módulos de diagnóstico
`zankourialib/{doctor,system,repo,gpu}.py` y módulos `*.py` nuevos de otro
checkout de `zankouria-cli` (nunca reemplaza `cli.py`/`profiles.py`/
`welcome.py`/`util.py` ni sigue symlinks) y añade
`DIAGNOSTICS-PROVENANCE.json` con SHA-256 por archivo y la revisión de origen.
El tarball versionado puede incluir ese overlay de diagnóstico; su procedencia
exacta (revisión y hashes) queda dentro de `DIAGNOSTICS-PROVENANCE.json` y se
verifica en los tests del paquete.
Los tests `tests/unit/test_cli_package.py` validan contenido, manifiesto,
permisos, cabecera gzip fija y reconstrucción byte a byte (por defecto o con
overlay). Tras regenerar: actualizar `sha256sums` en `PKGBUILD`, regenerar
`.SRCINFO` con `makepkg --printsrcinfo > .SRCINFO` y ejecutar
`make test` y `make validate`.
