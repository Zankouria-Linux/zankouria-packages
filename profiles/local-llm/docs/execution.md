# Ejecucion manual y utilidades

Este perfil no instala paquetes ni inicia servicios. Los comandos siguientes
son ejemplos manuales para despues de instalar el subgrupo elegido con
`pacman`; ajustar rutas, modelo y opciones a la version instalada. Consultar
siempre `--help` y la documentacion empaquetada.

## Plantillas de entorno loopback

En [`../config/`](../config/README.md) hay plantillas manuales (no unidades
systemd, no se instalan ni habilitan servicios):

- `config/ollama-loopback.env`: `OLLAMA_HOST=127.0.0.1:11434`.
- `config/llama-server-loopback.env`: `LLAMA_ARG_HOST=127.0.0.1`,
  `LLAMA_ARG_PORT=8080`.

Uso manual en primer plano (usuario sin privilegios, sin `systemctl enable`):

```bash
set -a
. profiles/local-llm/config/ollama-loopback.env
set +a
ollama serve
```

```bash
set -a
. profiles/local-llm/config/llama-server-loopback.env
set +a
llama-server --host 127.0.0.1 --port 8080 -m /ruta/al/modelo.gguf
```

Comprobar el endpoint solo en loopback (el script rechaza hosts que no sean
`127.0.0.1`/`::1` antes de conectar y no sigue redirecciones):

```bash
python3 profiles/local-llm/tools/local-api-check.py \
  --url http://127.0.0.1:8080 --path /health
```

### Drop-ins systemd manuales (solo si se decide habilitar una unidad)

Las unidades `ollama.service` y `llama-server.service` no fijan un bind
loopback explicito; el perfil no las instala ni ejecuta `systemctl enable`. Si
el usuario decide habilitarlas manualmente, instalar antes el drop-in
correspondiente de `config/systemd/` (copia manual; no la hace el perfil ni
`zankouria profile install`):

```bash
sudo install -Dm644 \
  /usr/share/zankouria/profiles/local-llm/config/systemd/ollama.service.d/10-loopback.conf \
  /etc/systemd/system/ollama.service.d/10-loopback.conf
sudo install -Dm644 \
  /usr/share/zankouria/profiles/local-llm/config/systemd/llama-server.service.d/10-loopback.conf \
  /etc/systemd/system/llama-server.service.d/10-loopback.conf
# llama-server de usuario: destino ~/.config/systemd/user/llama-server.service.d/
sudo systemctl daemon-reload
```

Antes de habilitar o reiniciar, comprobar la configuracion efectiva con
`systemctl cat ollama.service llama-server.service`,
`systemctl show ollama.service -p Environment`,
`systemctl show llama-server.service -p Environment` (o `--user`) y
`ss -ltnp`: solo debe aparecer `127.0.0.1:11434` / `127.0.0.1:8080`, nunca
`0.0.0.0`, `*` ni `[::]`. El drop-in fija
`Environment="OLLAMA_HOST=127.0.0.1:11434"` y
`Environment="LLAMA_ARG_HOST=127.0.0.1"` / `LLAMA_ARG_PORT=8080`, pero no
corrige flags `--host` no loopback en `ExecStart` ni variables de otros
archivos de entorno.

## llama.cpp (CPU o backend GPU separado)

Paquete: `llama-cpp` (depende de `ggml`). Binarios principales verificados en
el listado oficial de Arch: `llama-cli`, `llama-server`, `llama-quantize`,
`llama-imatrix`, `llama-gguf`, `llama-gguf-hash`, `llama-gguf-split`, `llama-bench`,
`llama-perplexity`, `llama-tokenize`, entre otros.

Arranque manual del servidor HTTP solo en loopback:

```bash
llama-server --help
llama-server --host 127.0.0.1 --port 8080 -m /ruta/al/modelo.gguf
```

Variables de entorno equivalentes documentadas en `tools/server/README.md` de
llama.cpp v1.1.1: `LLAMA_ARG_HOST` y `LLAMA_ARG_PORT` (el README upstream
indica `127.0.0.1` y puerto por defecto `9931`; el perfil fija
explicitamente `127.0.0.1:8080` en la plantilla y en los flags). No habilitar
`llama-server.service` sin revisar la unidad; si se usa systemd, instalar el
drop-in `config/systemd/llama-server.service.d/10-loopback.conf` y verificar
que `ExecStart` no lleva `--host 0.0.0.0`. El perfil no ejecuta
`systemctl enable`.

Cuantizacion y evaluacion (herramientas incluidas en `llama-cpp`; no hay
paquete separado; los pesos son aportados por el usuario):

```bash
llama-quantize --help
llama-imatrix --help
llama-bench --help
llama-perplexity --help
```

No ejecutar cuantizacion sobre un archivo sin espacio libre suficiente ni
sobrescribir el original sin copia.

## Ollama (CPU o paquete GPU separado)

Paquete base `ollama`; los paquetes `ollama-cuda`, `ollama-rocm` y
`ollama-vulkan` anaden backend GPU y dependen de `ollama`. Para evitar
exposicion de red y descargas accidentales, arrancar en primer plano con bind
loopback:

```bash
OLLAMA_HOST=127.0.0.1:11434 ollama serve
```

La gestion de modelos es explicita (`ollama list`, `ollama show`, `ollama pull`,
`ollama rm`). `ollama pull nombre:etiqueta` descarga pesos desde el registro de
Ollama; es una accion manual del usuario y no parte del perfil. Antes de
aceptarla, aplicar la revision de [`models.md`](models.md) y el gestor
[`model-manager.py`](../tools/model-manager.py); Ollama no verifica por si solo
la licencia del modelo ni el SHA-256 publicado fuera de su registro. No usar
`OLLAMA_HOST=0.0.0.0` por defecto.

No habilitar `ollama.service` automaticamente; si se habilita manualmente,
instalar el drop-in `config/systemd/ollama.service.d/10-loopback.conf`
(`Environment="OLLAMA_HOST=127.0.0.1:11434"`) y verificar con
`systemctl show ollama.service -p Environment` que no queda `0.0.0.0`.

## GPU: driver y backend

1. Instalar el driver/ICD requerido por el hardware de forma manual y acorde a
   la documentacion oficial; el perfil no instala drivers.
2. Instalar solo el complemento del backend elegido (`ggml-cuda`/`ollama-cuda`,
   `ggml-hip`/`ollama-rocm`, `ggml-vulkan`/`ollama-vulkan` o `ggml-sycl`).
   Estos paquetes no estan en el catalogo central verificado al 2026-12-17; ver
   [`../PENDING_CATALOG.md`](../PENDING_CATALOG.md).
3. Verificar el dispositivo con `lspci -k`, `vulkaninfo --summary` (si esta
   instalado), `rocminfo` o `nvidia-smi` segun corresponda.
4. Probar con un modelo pequeno y medir uso de RAM/VRAM; no asumir
   compatibilidad por el solo hecho de que el paquete exista.

## Pruebas de este ciclo y limites

- La configuracion loopback se prueba con un backend simulado en Python que
  escucha en `127.0.0.1` y devuelve texto fixture; se comprueba `/health` con
  `local-api-check.py` y que el cliente rechaza hosts no loopback.
- **Inferencia real en CPU pendiente**: no hay pesos de modelo incluidos ni
  fuente oficial de modelo fixture redistribuible verificada; no se descargo
  ningun modelo. No se afirma ningun resultado de inferencia real.
- **GPU real pendiente**: no hay GPU fisica probada en este entorno; la matriz
  de backends es de metadatos oficiales de Arch y no garantiza funcionamiento.

## AUR

Ningun paquete AUR se instala desde el perfil. Si el usuario decide evaluar
Open WebUI, vLLM u otro candidato de [`aur-evaluated.md`](aur-evaluated.md),
debe revisar el `PKGBUILD`, compilar/instalar manualmente y aplicar los mismos
controles de bind loopback, autenticacion y licencias. No se incluyen scripts
remotos de instalacion.
