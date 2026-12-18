# Model manager: consulta previa, validacion y descarga explicita

Herramienta del perfil: `profiles/local-llm/tools/model-manager.py` (Python 3,
solo biblioteca estandar, sin dependencias externas ni root). No se ejecuta al
instalar el perfil, no descarga nada automaticamente y no incluye pesos.

## Registros de metadatos

Cada modelo candidato es un archivo JSON en `profiles/local-llm/models/`
(excepto `model-metadata.schema.json`) que cumple
[`../models/model-metadata.schema.json`](../models/model-metadata.schema.json).
Incluye:

| Campo | Uso |
|---|---|
| `id`, `display_name` | Identidad del modelo; `id` es unico y estable. |
| `available` | `false` si no hay fuente oficial verificada; el gestor muestra **NO DISPONIBLE** y bloquea la descarga. |
| `unavailable_reason` | Obligatorio cuando `available: false`. |
| `source.publisher`, `model_card_url`, `revision`, `artifact_url` | Origen y artefacto. Para `available: true` se exigen ficha HTTPS, revision fijada y URL HTTPS del artefacto. |
| `size_bytes`, `format`, `quantization`, `architecture` | Tamano exacto y variante antes de descargar. |
| `license.name`, `spdx`, `url`, `redistribution_allowed`, `acceptance_required` | Licencia de los pesos (independiente del runtime). `Unknown`/ausente se rechaza. |
| `checksum.algorithm`, `value` | SHA-256 hex lowercase de 64 caracteres. |
| `provenance.retrieved_from`, `retrieved_at`, `verification_status`, `notes` | Fecha/fuente de consulta y estado de verificacion. |
| `recommended_hardware.min_ram_gb`, `min_disk_gb`, `notes` | Hardware recomendado orientativo (no garantia de rendimiento). |

`models/example-metadata.json` es un **fixture de metadatos** con
`available: false`, sin URL de descarga y sin pesos; sirve para probar el gestor
y el contrato de esquema. No es un modelo real ni se puede descargar.

## Uso

```bash
# Listar registros y disponibilidad (sin red)
python3 profiles/local-llm/tools/model-manager.py list

# Consultar todos los metadatos antes de descargar (sin red)
python3 profiles/local-llm/tools/model-manager.py show fixture-metadata-only

# Verificar el SHA-256 de un archivo local ya descargado manualmente
python3 profiles/local-llm/tools/model-manager.py verify <id> /ruta/modelo.gguf

# Descarga solo si el modelo esta disponible, la licencia/URL/hash son validos
# y el usuario confirma explicitamente en terminal (o con --confirm-download)
python3 profiles/local-llm/tools/model-manager.py download <id> --dest ~/modelos
```

Comportamiento de seguridad:

- `list` y `show` no abren conexiones de red.
- Un registro con `available: false` se presenta como **NO DISPONIBLE** y
  `download` sale con codigo 2 sin pedir confirmacion ni descargar.
- La descarga exige confirmacion explicita: escribir `descargar <id>` en una
  terminal interactiva o pasar `--confirm-download`. Sin terminal interactiva
  y sin ese flag se cancela con codigo 3.
- Se validan URL HTTPS, ausencia de credenciales en la URL, rechazo de dominios
  reservados/ficticios (`.invalid`, `.example`, `.test`, `.localhost`, `.local`,
  `example.com/net/org`), rechazo de IPs literales y comprobacion de la URL
  final tras redirecciones. Una URL no verificada o no HTTPS bloquea la
  descarga.
- Se rechazan metadatos incompletos, licencia `Unknown`/ausente, `spdx`
  ambiguo (`NOASSERTION`/`NONE`), hash SHA-256 mal formado, campos
  desconocidos y `recommended_hardware` incompleto.
- Se comprueba espacio libre y que el destino no exista; la descarga se escribe
  en `.part`, se valida tamano y SHA-256 en streaming y solo entonces se
  renombra. Cualquier discrepancia elimina el parcial y falla con codigo 5.
- Codigos de salida: `0` ok, `1` metadatos/red/IO invalidos, `2` no disponible,
  `3` descarga no confirmada, `4` precondicion incumplida (espacio/destino),
  `5` hash o tamano no coincide.

## Limites conocidos

- El catalogo incluido solo contiene un fixture no descargable; no hay modelos
  reales preconfigurados ni pesos en el repositorio. El usuario debe crear los
  JSON de metadatos desde la ficha oficial del modelo y verificar el SHA-256
  publicado; el gestor no inventa fuentes ni URLs.
- El SHA-256 solo es confiable si procede de la fuente oficial fijada a una
  revision concreta; el gestor no sustituye la revision legal de la licencia ni
  la revision humana del modelo.
- La descarga HTTPS usa `urllib` y valida el hash, pero no firma ni atiende
  mirrors; no se usa para modelos de terceros sin consentimiento explicito.
- `ollama pull` sigue siendo una descarga manual independiente del registro;
  antes de usarlo, contrastar origen, tamano, licencia y hash con estos
  metadatos.
