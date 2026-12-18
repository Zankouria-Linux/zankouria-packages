# Proyecto Scikit-learn aislado (plantilla AI/ML)

Proyecto minimo de aprendizaje automatico clasico en CPU: pipeline
`StandardScaler + LogisticRegression`, datos sinteticos reproducibles y tests.

## Activación y ejecución

```bash
source .venv/bin/activate
python -m sklearn_project.train --seed 42
python -m pytest -q
deactivate
```

## Aislamiento y reproducibilidad

- `.venv` aislado creado con `venv` (por defecto) o `uv`.
- `requirements.txt` fija `numpy==2.5.5` y `scikit-learn==1.10.0` (probados en
  Python 3.14 x86_64 con wheels oficiales); `requirements-dev.txt` fija
  `pytest==9.2.0`. No se instala nada en el Python del sistema.
- Semilla fija (`--seed`) y datos sinteticos (`make_classification`), sin
  descargas de datasets ni modelos; util para comprobar el entorno antes de usar
  datos propios.
- Para congelar tu entorno: `.venv/bin/python -m pip freeze > requirements.lock.txt`
  o `uv lock` si creaste el entorno con `--manager uv`.
- Si necesitas los paquetes del sistema Arch (subperfiles `scientific-python`/
  `traditional-ml`), instalalos con pacman y usa un venv aislado solo para
  dependencias extra; no mezcles `pip install` sobre `/usr`.
