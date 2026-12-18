# Experimento ML reproducible (plantilla AI/ML)

Experimento sintetico de regresion lineal con NumPy: configuracion en JSON,
semilla fija, metricas en `artifacts/metrics.json` y prueba automatica. No
descarga datasets ni modelos.

## Activación y ejecución

```bash
source .venv/bin/activate
python -m ml_experiment --config configs/experiment.json --output artifacts/metrics.json
python -m pytest -q
deactivate
```

## Estructura

- `configs/experiment.json`: hiperparametros y semilla.
- `src/ml_experiment/run.py`: entrenamiento/evaluacion determinista (`numpy`).
- `tests/test_experiment.py`: comprueba reproducibilidad, mejora de perdida y CLI.
- `artifacts/` (se crea al ejecutar): metricas JSON junto a la config usada.

## Aislamiento y reproducibilidad

- `.venv` se crea con `venv` (por defecto) o `uv`; `requirements.txt` fija
  `numpy==2.5.5` y `requirements-dev.txt` fija `pytest==9.2.0`.
- Misma config + misma version de NumPy => mismas metricas; registra hitos,
  datos/fixtures y config junto a los resultados.
- No instalar paquetes con pip sobre el Python del sistema. Para actualizar
  dependencias, cambia el pin y regenera `pip freeze > requirements.lock.txt`
  (o `uv lock` si usas uv).
