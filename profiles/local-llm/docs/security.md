# Seguridad de la inferencia local

## Exposicion de red: solo loopback por defecto

- El perfil **no expone APIs de red a todas las interfaces**. Cualquier
  servidor de inferencia debe escuchar en `127.0.0.1` (o `::1` si se usa IPv6
  local de forma explicita) y nunca en `0.0.0.0`/`::` por defecto.
- **Ollama**: la documentacion upstream indica que enlaza `127.0.0.1:11434`
  por defecto. Al arrancarlo manualmente, fijar de forma explicita
  `OLLAMA_HOST=127.0.0.1:11434`. No usar `OLLAMA_HOST=0.0.0.0` ni ampliar
  `OLLAMA_ORIGINS` sin necesidad; por defecto permite origenes locales
  `127.0.0.1` y `0.0.0.0`, lo que no debe confundirse con autenticacion.
  Evidencia: `agent-07-evidence/ollama-faq.html`.
- **llama.cpp (`llama-server`)**: la opcion upstream `--host` tiene por defecto
  `127.0.0.1` (documentacion de `tools/server/README.md` de la version
  empaquetada), pero se debe pasar `--host 127.0.0.1` explicitamente al
  arrancar para no depender del valor por defecto. El puerto por defecto
  documentado es `8080`; verificar/ajustar con `--port`.
- **Open WebUI** (solo AUR, no incluido): si el usuario decide instalarla por
  su cuenta, debe fijar bind `127.0.0.1`, activar autenticacion y no publicar
  el puerto en la red local sin TLS/proxy inverso. No forma parte del perfil.
- Para acceso remoto, usar tunel SSH o proxy inverso con TLS y autenticacion,
  ademas de cortafuegos; no abrir el puerto de inferencia directamente.

### Puertos y unidades incluidos por paquetes

- `ollama` instala `ollama.service` (sistema) y el binario `ollama`. La unidad
  Arch ejecuta `/usr/bin/ollama serve` sin variables de bind; confia en el
  valor por defecto upstream `127.0.0.1:11434`. El perfil **no habilita ni
  inicia** esta unidad.
- `llama-cpp` instala `llama-server.service` de sistema y de usuario en
  `/usr/lib/systemd/system/` y `/usr/lib/systemd/user/`. El perfil **no
  habilita ni inicia** estas unidades. Antes de habilitarlas manualmente,
  revisar `systemctl cat llama-server.service` y anadir `--host 127.0.0.1`.
- **Ningun servicio se habilita automaticamente al instalar el perfil**.
  Habilitar un servicio es una accion manual explicita del usuario.

## Controles recomendados

- Comprobar escucha con `ss -ltnp` y confirmar que solo aparece `127.0.0.1`
  (o `::1`), no `0.0.0.0`/`*`/`[::]`.
- No ejecutar los runtimes como root; usar usuario sin privilegios. Las
  unidades de sistema de Arch usan usuario dedicado donde aplica; las unidades
  de usuario de llama.cpp usan el usuario de la sesion.
- Limitar permisos de directorios de modelos/cache (`~/.ollama`,
  `/var/lib/ollama`, directorios de modelos) al usuario propietario.
- Mantener los paquetes actualizados (Arch rolling) y revisar avisos de
  versiones marcadas fuera de fecha (`llama-cpp`/`ggml*` al 2026-12-16).
- No aceptar peticiones ni modelos de origenes no confiables. Los archivos
  GGUF/safetensors y plantillas de chat son datos no confiables; un modelo
  puede contener contenido malicioso o inducir ejecucion de codigo/ordenes.

## Modelos y descargas

- **Sin pesos incluidos**: el perfil no contiene archivos de modelos, no los
  descarga y no ejecuta descargas silenciosas ni scripts remotos.
- Antes de descargar, revisar tamano, origen, formato, licencia, revision y
  SHA-256 segun [`models.md`](models.md) y el esquema
  [`../models/model-metadata.schema.json`](../models/model-metadata.schema.json).
- La descarga (por ejemplo un `ollama pull` explicito o descarga manual desde
  el origen oficial) es una accion consciente del usuario; verificar el
  SHA-256 tras la descarga y rechazar discrepancias.
- No ejecutar modelos como root ni con acceso innecesario a credenciales;
  restringir el alcance de datos sensibles enviados al modelo, ya que la
  inferencia procesa el prompt localmente pero puede registrarlo en logs o
  caches del runtime.
- La licencia de uso del modelo es independiente de la licencia del runtime;
  verificar si permite uso comercial, redistribucion o modificacion.

## Cadena de suministro

- Solo se usan paquetes oficiales de los repositorios Arch `core`/`extra`
  firmados por el sistema; no se usan instaladores remotos `curl | sh`.
- AUR no se activa automaticamente: es contenido no oficial mantenido por
  terceros. Cualquier uso de AUR requiere revision manual del `PKGBUILD` y
  compilacion/instalacion explicita por el usuario.
- No se instalan drivers GPU automaticamente; los drivers propietarios
  (`nvidia-utils`, `cuda`, `intel-oneapi-toolkit`) quedan fuera del perfil y
  requieren aceptacion de sus licencias.
