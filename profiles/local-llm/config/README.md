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
