# Modelos: metadatos previos, licencias y verificacion

## Reglas del perfil

- **No se incluyen pesos de modelos** en `profiles/local-llm/`, en el
  repositorio, en paquetes del perfil ni en la ISO.
- **No se descargan modelos silenciosamente** ni se incluyen scripts que
  descarguen modelos automaticamente al instalar el perfil.
- La licencia de los pesos es independiente de la licencia del runtime
  (llama.cpp/Ollama son MIT; un modelo puede ser Apache-2.0, Llama Community,
  Gemma Terms, CC-BY-NC, propietario, etc.).
- El formato principal de llama.cpp/Ollama es **GGUF**. Un archivo GGUF no es
  garantia de compatibilidad con una version concreta del runtime, ni de
  calidad/seguridad del contenido.
- La descarga y el uso de un modelo son decisiones explicitas del usuario.

## Mecanismo de consulta previa (sin descarga)

Cada modelo candidato se documenta en un registro JSON en `models/` que debe
cumplir [`../models/model-metadata.schema.json`](../models/model-metadata.schema.json)
antes de descargar nada. El registro
[`../models/example-metadata.json`](../models/example-metadata.json) es un
**fixture de metadatos** (`available: false`) sin pesos ni URL de descarga; no
representa ningun modelo real y el gestor bloquea su descarga.

La herramienta [`../tools/model-manager.py`](../tools/model-manager.py) consulta
esos metadatos **antes** de descargar y muestra nombre, origen, tamano, formato,
cuantizacion, licencia, hash y hardware recomendado; `list`/`show`/`verify` no
abren conexiones de red. Guia completa en
[`model-manager.md`](model-manager.md).

Campos obligatorios que el usuario debe completar desde la ficha oficial del
modelo y verificar:

| Campo | Que responde |
|---|---|
| `id`, `display_name`, `architecture`, `quantization` | Identidad y variante del modelo. |
| `format` | `gguf`, `safetensors` u `other`; confirmar compatibilidad con el runtime elegido. |
| `source.publisher`, `source.model_card_url`, `source.revision`, `source.artifact_url` | Origen, ficha oficial, revision/commit inmutable y URL HTTPS del artefacto. Obligatorios para `available: true`. |
| `size_bytes` | Tamano exacto del artefacto antes de descargar; comprobar espacio libre. |
| `license.name`, `license.spdx` (si aplica), `license.url`, `license.redistribution_allowed`, `license.acceptance_required` | Licencia de los pesos y si permite redistribucion/requiere aceptacion. `Unknown` o ausente se rechaza. |
| `checksum.algorithm`, `checksum.value` | SHA-256 (64 hex lowercase) publicado por el origen para el archivo exacto. |
| `provenance.retrieved_from`, `provenance.retrieved_at`, `provenance.verification_status` | Fecha/fuente de la consulta y si la verificacion fue declarada por el upstream o verificada localmente. |
| `available`, `unavailable_reason` | `false` si no hay fuente oficial verificada: se presenta como **NO DISPONIBLE** y no se permite descarga. |
| `recommended_hardware.min_ram_gb`, `min_disk_gb`, `notes` | Hardware recomendado orientativo; no garantiza rendimiento. |

Flujo recomendado:

1. Consultar la ficha oficial del modelo y crear el JSON de metadatos segun el
   esquema. No ejecutar scripts remotos ni instaladores para obtenerlos.
2. Ejecutar `model-manager.py list` y `show <id>` para revisar tamano, origen,
   formato, cuantizacion, licencia, hash y hardware recomendado. Si no hay
   fuente oficial verificada, marcar `available: false` y no descargar.
3. Comprobar espacio libre (`df -h`) y que el runtime soporta el formato y
   arquitectura del modelo.
4. Descargar solo tras revision y confirmacion explicita
   (`model-manager.py download <id> --dest DIR` en terminal, o
   `--confirm-download` si el usuario acepta explicitamente la confirmacion no
   interactiva), o manualmente desde el origen oficial con la revision fijada.
   No usar enlaces acortados, mirrors no oficiales ni URLs ficticias.
5. Verificar el hash local (`model-manager.py verify <id> ARCHIVO` o
   `sha256sum`):

   ```bash
   sha256sum /ruta/al/modelo.gguf
   ```

   Si el hash no coincide, descartar el archivo y no cargarlo en el runtime. El
   gestor elimina el `.part` ante cualquier discrepancia de tamano o SHA-256.
6. Tratar el archivo como dato no confiable: no ejecutarlo como root, aislar
   directorios y revisar la licencia antes de redistribuirlo.

## Gestion de modelos

- **Model manager** (`profiles/local-llm/tools/model-manager.py`) permite
  `list`, `show`, `verify` y `download` con validacion de URL HTTPS (sin
  credenciales, dominios reservados ni IPs literales), licencia conocida,
  checksum SHA-256 y confirmacion explicita. No incluye modelos reales ni URLs
  inventadas; el unico registro de ejemplo es un fixture no disponible.
- **Ollama** incluye `ollama list`, `ollama show`, `ollama pull` y `ollama rm`.
  `ollama pull` descarga pesos de forma explicita; antes de usarlo, contrastar
  su origen/tamano/licencia con el registro de metadatos. No se ejecuta
  automaticamente al instalar el perfil.
- **llama.cpp** incluye `llama-gguf`, `llama-gguf-hash`, `llama-gguf-split` e
  `llama-gguf*` utilidades de inspeccion/manipulacion en el paquete
  `llama-cpp`; consultar `--help`.
- **`llm-manager`** (extra, BSD-3-Clause) fue evaluado y excluido: su ultima
  actualizacion en Arch es de 2024-10-19 y solo configura modelos para Ollama;
  no aporta nada que no cubra `ollama`.
- **vLLM** (sin paquete oficial, solo AUR) no se incluye; si el usuario lo
  evalua por su cuenta, debe revisar su formato esperado (principalmente
  safetensors/PyTorch y cuantizaciones soportadas, no asumir GGUF).

## Verificacion criptografica y limitaciones

El SHA-256 del registro solo es tan confiable como la fuente oficial que lo
publica; verificar que el dominio corresponda al proyecto y que el checksum
este asociado a la revision fijada. El esquema no descarga ni valida el archivo
por si mismo; evita declarar el modelo como verificado hasta ejecutar la
comparacion local (`locally-verified-after-download`). No se ha descargado ni
probado ningun modelo real en este ciclo: no hay fuente oficial de un modelo
fixture redistribuible verificada en el perfil, por lo que la inferencia real
queda pendiente y las pruebas usan un backend simulado en loopback.
