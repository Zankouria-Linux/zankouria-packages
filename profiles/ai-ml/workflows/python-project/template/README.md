# Proyecto Python aislado (plantilla AI/ML)

Estructura minima para un proyecto Python con entorno virtual propio. No usa
el Python del sistema para instalar paquetes.

## Activación y uso

```bash
source .venv/bin/activate
python -m pytest -q
deactivate
```

Sin activar el entorno, usa `.venv/bin/python` directamente.

## Aislamiento y reproducibilidad

- El entorno se crea con `python -m venv .venv` (por defecto) o con `uv venv .venv`
  si se creo con `--manager uv`. No se instala nada fuera de `.venv`.
- `requirements.txt` y `requirements-dev.txt` fijan versiones exactas (`==`) de lo
  probado en este snapshot; para actualizar, cambia el pin y regenera la evidencia.
- Si usas `uv`, guarda el lock con `uv lock` / `uv sync`; si usas `pip`, genera un
  lock con `.venv/bin/python -m pip freeze > requirements.lock.txt`.
- No ejecutes `pip install` como root ni sobre el Python del sistema Arch.
- `--system-site-packages` existe solo para casos deliberados (por ejemplo leer un
  paquete instalado por pacman); por defecto el venv esta aislado del sistema.

## Crear un proyecto nuevo

```bash
./create.sh /ruta/al/proyecto --manager venv
# o con instalacion de dependencias dentro del venv:
./create.sh /ruta/al/proyecto --manager venv --install
```
