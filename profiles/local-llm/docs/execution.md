# Ejecucion manual y utilidades

Este perfil no instala paquetes ni inicia servicios. Los comandos siguientes
son ejemplos manuales para despues de instalar el subgrupo elegido con
`pacman`; ajustar rutas, modelo y opciones a la version instalada. Consultar
siempre `--help` y la documentacion empaquetada.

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

No habilitar `llama-server.service` sin revisar la unidad; si se usa systemd,
anadir `--host 127.0.0.1` en un override manual. El perfil no ejecuta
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
`ollama rm`). `ollama pull nombre:etiqueta` descarga pesos desde el registro
de Ollama; es una accion manual del usuario y no parte del perfil. Antes de
aceptarla, aplicar la revision de [`models.md`](models.md); Ollama no verifica
por si solo la licencia del modelo ni el SHA-256 publicado fuera de su
registro. No usar `OLLAMA_HOST=0.0.0.0` por defecto.

No habilitar `ollama.service` automaticamente; si se habilita manualmente,
revisar su unidad y fijar `OLLAMA_HOST=127.0.0.1:11434`.

## GPU: driver y backend

1. Instalar el driver/ICD requerido por el hardware de forma manual y acorde a
   la documentacion oficial; el perfil no instala drivers.
2. Instalar solo el complemento del backend elegido (`ggml-cuda`/`ollama-cuda`,
   `ggml-hip`/`ollama-rocm`, `ggml-vulkan`/`ollama-vulkan` o `ggml-sycl`).
3. Verificar el dispositivo con `lspci -k`, `vulkaninfo --summary` (si esta
   instalado), `rocminfo` o `nvidia-smi` segun corresponda.
4. Probar con un modelo pequeno y medir uso de RAM/VRAM; no asumir
   compatibilidad por el solo hecho de que el paquete exista.

## AUR

Ningun paquete AUR se instala desde el perfil. Si el usuario decide evaluar
Open WebUI, vLLM u otro candidato de [`aur-evaluated.md`](aur-evaluated.md),
debe revisar el `PKGBUILD`, compilar/instalar manualmente y aplicar los mismos
controles de bind loopback, autenticacion y licencias. No se incluyen scripts
remotos de instalacion.
