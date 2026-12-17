# zankouria-cli

CLI de Zankouria Linux en Python. Depende de `python` y `python-yaml` (PyYAML)
para leer los manifiestos YAML del contrato de perfiles v1.0; los manifiestos se
leen con `yaml.safe_load` y si PyYAML falta las operaciones de perfiles fallan
cerrado con `ERROR[PYYAML_MISSING]`.

## Comandos

```text
zankouria info                       identidad de la distribución
zankouria system info                información del sistema/hardware
zankouria doctor                     diagnóstico no-root (incluye GPU/driver,
                                     Plasma, repos, paquetes y configuración)
zankouria gpu info                   GPUs detectadas y driver vinculado en sysfs
zankouria repo status                repositorios y firmas de pacman
zankouria welcome [--json]           bienvenida de primer arranque (solo lectura)
zankouria profile list [--json]
zankouria profile show ID [--json]
zankouria profile check ID [ID ...] [--json]
zankouria profile plan ID [ID ...] [--json]
zankouria profile install ID [ID ...]
zankouria profile installed [--json]
zankouria profile ... --profiles-dir RUTA
```

`welcome` y `profile` aceptan `--profiles-dir` (o la variable
`ZANKOURIA_PROFILES_DIR`). Sin ruta explícita se busca, en orden,
`/usr/share/zankouria/profiles`, `<raíz del repo>/profiles` y
`./profiles`. El catálogo verificado se espera en
`<profiles-dir>/catalog/verified-packages.yaml` y los manifiestos en
`<profiles-dir>/<id>/profile.yaml` o `<profiles-dir>/addons/<id>/profile.yaml`
(contrato común v1.0 de `profiles/README.md`).

## Seguridad y permisos

- `info`, `system info`, `doctor`, `gpu info`, `repo status`, `welcome`,
  `profile list|show|check|plan|installed` son de solo lectura y no requieren
  root. No ejecutan scripts remotos, no descargan nada, no sincronizan bases de
  datos de pacman, no modifican configuraciones y no eliminan archivos.
- `profile check/plan/install` resuelven el perfil y sus dependencias,
  deduplican paquetes, comprueban catálogo verificado, licencias (`Unknown`
  prohibido; `Mixed`/`Proprietary` se muestran en inventario no libre y exigen
  consentimiento), conflictos, ciclos, arquitectura, RAM, disco, GPU y
  `[multilib]` (si el perfil requiere `[multilib]` y no está configurado se
  bloquea con `MULTILIB_DISABLED`; nunca se edita `pacman.conf`).
- `profile plan` muestra el diff/preview de paquetes ya instalados frente a
  los que se instalarían y el comando previsto, sin ejecutarlo.
- `profile install` muestra primero el plan y pide confirmación explícita
  (`[s/N]`, por defecto No). Si se rechaza, se cancela sin cambios y sale con
  código 1. Si se confirma, usa `StrategicBackend` en modo seco
  (`strategic-dry-run`): no ejecuta `pacman` ni escribe en el sistema; solo
  muestra los comandos previstos y confirma `Cambios aplicados: 0`. Un backend
  real futuro debe mantener la puerta `confirmed is True`.
- `profile installed` consulta marcas de estado en
  `/var/lib/zankouria/profiles/<id>.json` (configurable con `--state-dir` o
  `ZANKOURIA_PROFILE_STATE_DIR`) y cobertura de paquetes requeridos frente a
  `pacman -Qq`. El backend seco no escribe marcas.

Códigos de salida: `0` correcto/compatible/confirmado en seco; `1` error de
perfil, incompatibilidad, cancelación o rechazo; `2` uso incorrecto de la CLI.
Los errores de perfil se imprimen como `ERROR[<CÓDIGO>]: mensaje` por stderr;
con `--json` también se emite JSON de error por stdout.
