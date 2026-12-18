# Proyecto PyTorch (plantilla AI/ML)

Proyecto PyTorch minimo con `.venv` aislado. **PyTorch no se descarga ni instala
automaticamente** por `create.sh`: los paquetes oficiales Arch de PyTorch son
`Mixed` (dependen obligatoriamente de Intel oneAPI/MKL propietario) y requieren
consentimiento explicito; las wheels de PyPI pueden arrastrar CUDA/NVIDIA
propietario y ocupan varios GiB.

## Activación

```bash
source .venv/bin/activate
python -m pytest -q          # el test de forward se omite si torch no esta instalado
deactivate
```

## Instalar PyTorch explicitamente (elige una opcion)

### A. Paquete oficial Arch (subperfil `deep-learning`, Mixed/consentimiento)

- `python-pytorch 2.15.0-5` (`extra`, Python 3.14.10) declara
  `BSD-3-Clause-Modification` pero depende de `intel-oneapi-mkl` y
  `intel-oneapi-openmp` propietarios (`LicenseRef-Intel-Simplified` /
  `LicenseRef-Intel-EULA-Developer-Tools`). Solo si aceptas el inventario Mixed.
- Instala con pacman el paquete y sus dependencias (no con pip en `/usr`), y crea
  el proyecto con `--system-site-packages` para que el venv lea el paquete del
  sistema sin copiarlo:
  ```bash
  ./create.sh /ruta/proyecto --system-site-packages
  ```
- No se instalan drivers ni CUDA/ROCm/XPU; GPU es un add-on separado y no se
  afirma funcionamiento en GPU sin pruebas reales.

### B. Wheel CPU oficial en el venv aislado (PyPI/índice PyTorch CPU)

- El wheel PyPI por defecto de `torch` 2.16.0 (cp314) declara dependencias
  `cuda-toolkit`/`nvidia-*` para Linux (propietarias/Mixed y multi-GiB).
- Para CPU-only, usa el indice oficial CPU de PyTorch (version observada
  `2.16.0+cpu` cp314 en el indice CPU al 2026-12-17; verifica la version vigente
  y pina el resultado):
  ```bash
  .venv/bin/python -m pip install -r requirements-torch-cpu.txt
  .venv/bin/python -m pip freeze | grep -i '^torch' >> requirements-torch-cpu.txt
  ```
- No hay validación de ejecución en GPU en este proyecto; si necesitas GPU,
  usa un add-on GPU separado con hardware/driver compatible y consentimiento.

## Reproducibilidad

- `requirements.txt` fija `numpy==2.5.5` (utilidad numerica del proyecto; no
  incluye PyTorch); `requirements-dev.txt` fija `pytest==9.2.0`;
  `requirements-torch-cpu.txt` contiene la instalacion CPU opcional y debe quedar
  con pin exacto tras probar.
- No mezcles PyTorch de pacman y de pip; elige una ruta y registra versiones.
