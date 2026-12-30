# Plantillas de configuracion loopback

Archivos de entorno de ejemplo para arrancar manualmente los runtimes del
perfil `local-llm` escuchando **solo en `127.0.0.1`**:

- `ollama-loopback.env`: fija `OLLAMA_HOST=127.0.0.1:11434`.
- `llama-server-loopback.env`: fija `LLAMA_ARG_HOST=127.0.0.1` y
  `LLAMA_ARG_PORT=8080` (variables de `tools/server/README.md` de llama.cpp
  v1.1.1; el README upstream indica puerto por defecto 9931, por eso se fija
  un puerto local explicito y se recomienda pasar tambien `--host 127.0.0.1
  --port 8080` en la linea de comandos).

Estas plantillas **no** son unidades systemd, no se instalan en el sistema, no
habilitan ni inician servicios, no arrancan al instalar el perfil y no abren
puertos en el cortafuegos. El perfil no incluye servicios systemd propios ni
modifica unidades de `/usr/lib/systemd/system` o `/etc/systemd/system`.

## Drop-ins systemd manuales (solo si se decide habilitar una unidad)

Las unidades `ollama.service` (paquete `ollama`) y `llama-server.service`
(paquete `llama-cpp`) no fijan un bind loopback explicito: dependen del valor
por defecto upstream o de la configuracion del host. Para no asumir ese valor,
el perfil incluye plantillas de drop-in que solo fijan variables loopback y
**no se instalan ni habilitan automaticamente**:

- `systemd/ollama.service.d/10-loopback.conf`:
  `Environment="OLLAMA_HOST=127.0.0.1:11434"`.
- `systemd/llama-server.service.d/10-loopback.conf`:
  `Environment="LLAMA_ARG_HOST=127.0.0.1"` y
  `Environment="LLAMA_ARG_PORT=8080"` (sirve para la unidad de sistema y la
  de usuario).

Instalacion manual por el usuario, solo tras decidir habilitar la unidad (no
la ejecuta el perfil ni `zankouria profile install`):

```bash
# ollama.service (sistema)
sudo install -Dm644 \
  /usr/share/zankouria/profiles/local-llm/config/systemd/ollama.service.d/10-loopback.conf \
  /etc/systemd/system/ollama.service.d/10-loopback.conf

# llama-server.service (sistema; usar ~/.config/systemd/user/... para usuario)
sudo install -Dm644 \
  /usr/share/zankouria/profiles/local-llm/config/systemd/llama-server.service.d/10-loopback.conf \
  /etc/systemd/system/llama-server.service.d/10-loopback.conf

sudo systemctl daemon-reload
# para unidad de usuario: systemctl --user daemon-reload
```

Antes de habilitar o reiniciar una unidad, comprobar que no hay un
`OLLAMA_HOST=0.0.0.0` (u otro bind no loopback) en la unidad del host, sus
drop-ins o el entorno global, y verificar la configuracion efectiva:

```bash
systemctl cat ollama.service llama-server.service
systemctl show ollama.service -p Environment
systemctl show llama-server.service -p Environment   # o --user
```

El drop-in se aplica al final y sobrescribe `OLLAMA_HOST`/`LLAMA_ARG_HOST`
del mismo nombre, pero no corrige flags `--host` no loopback en `ExecStart` ni
variables equivalentes en otros archivos de entorno; revisar `systemctl cat` y
reiniciar manualmente solo si el usuario lo decide.

## Uso manual en primer plano

Uso manual (en primer plano, usuario sin privilegios):

```bash
set -a
. profiles/local-llm/config/ollama-loopback.env
set +a
ollama serve

# otra terminal:
python3 profiles/local-llm/tools/local-api-check.py \
  --url http://127.0.0.1:11434 --path /api/tags
```

```bash
set -a
. profiles/local-llm/config/llama-server-loopback.env
set +a
llama-server --host 127.0.0.1 --port 8080 -m "$HOME/models/modelo.gguf"

# otra terminal:
python3 profiles/local-llm/tools/local-api-check.py \
  --url http://127.0.0.1:8080 --path /health
```

Comprobar la escucha real con `ss -ltnp` y verificar que no aparece
`0.0.0.0`, `*` ni `[::]`. No ejecutar `systemctl enable`/`systemctl start` de
servicios de inferencia sin revision manual y sin fijar el bind loopback. Para
acceso remoto usar tunel SSH o proxy inverso TLS con autenticacion, nunca
exponer el puerto directamente.
