# Modelos: metadatos previos, licencias y verificacion

## Reglas del perfil

- **No se incluyen pesos de modelos** en `profiles/local-llm/`, en el
  repositorio, en paquetes del perfil ni en la ISO.
- **No se descargan modelos silenciosamente** ni se incluyen scripts que
  descarguen modelos automaticamente.
- La licencia de los pesos es independiente de la licencia del runtime
  (llama.cpp/Ollama son MIT; un modelo puede ser Apache-2.0, Llama Community,
  Gemma Terms, CC-BY-NC, propietario, etc.).
- El formato principal de llama.cpp/Ollama es **GGUF**. Un archivo GGUF no es
  garantia de compatibilidad con una version concreta del runtime, ni de
  calidad/seguridad del contenido.
- La descarga y el uso de un modelo son decisiones explicitas del usuario.

## Mecanismo de consulta previa (sin descarga)

Cada modelo candidato se documenta en un registro JSON que debe cumplir
[`../models/model-metadata.schema.json`](../models/model-metadata.schema.json)
antes de descargar nada. El ejemplo
[`../models/example-metadata.json`](../models/example-metadata.json) es una
plantilla con dominio `.invalid`; no representa ningun modelo real ni contiene
pesos.

Campos obligatorios que el usuario debe completar desde la ficha oficial del
modelo y verificar:

| Campo | Que responde |
|---|---|
| `id`, `display_name`, `architecture`, `quantization` | Identidad y variante del modelo. |
| `format` | `gguf`, `safetensors` u `other`; confirmar compatibilidad con el runtime elegido. |
| `source.publisher`, `source.model_card_url`, `source.revision`, `source.artifact_url` | Origen, ficha oficial y revision/commit inmutable. |
| `size_bytes` | Tamano exacto del artefacto antes de descargar; comprobar espacio libre. |
| `license.name`, `license.spdx` (si aplica), `license.url`, `license.redistribution_allowed`, `license.acceptance_required` | Licencia del modelo y si permite redistribucion/requiere aceptacion. |
| `checksum.algorithm`, `checksum.value` | SHA-256 publicado por el origen para el archivo exacto. |
| `provenance.retrieved_from`, `provenance.retrieved_at`, `provenance.verification_status` | Fecha/fuente de la consulta y si la verificacion fue declarada por el upstream o verificada localmente. |

Flujo manual recomendado:

1. Consultar la ficha oficial del modelo y crear el JSON de metadatos segun el
   esquema. No ejecutar scripts remotos ni instaladores para obtenerlos.
2. Revisar que `size_bytes`, `format`, `license` y `checksum` esten completos y
   que la licencia sea aceptable para el uso previsto (personal/comercial).
3. Comprobar espacio libre (`df -h`) y que el runtime soporta el formato y
   arquitectura del modelo.
4. Descargar **manualmente** solo tras la revision, desde el origen oficial y
   con la revision fijada. No usar enlaces acortados ni mirros no oficiales.
5. Calcular el hash local y comparar con `checksum.value`:

   ```bash
   sha256sum /ruta/al/modelo.gguf
   ```

   Si el hash no coincide, descartar el archivo y no cargarlo en el runtime.
6. Tratar el archivo como dato no confiable: no ejecutarlo como root, aislar
   directorios y revisar la licencia antes de redistribuirlo.

## Gestion de modelos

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
este asociado a la revision fijada. El esquema no descarga ni valida el
archivo por si mismo; evita declarar el modelo como verificado hasta ejecutar
la comparacion local (`locally-verified-after-download`).
