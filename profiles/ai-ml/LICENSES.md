# Licencias, procedencia y redistribucion (`ai-ml`)

Fecha de consulta: 2026-12-17 (UTC). Clasificacion basada en metadatos de
licencia de las bases oficiales Arch (`core`, `extra`, `multilib`) y revision
de licencias upstream cuando Arch usa un identificador `custom` o propio.
El detalle por paquete esta en el catalogo verificado central, en el manifiesto
`profile.yaml` de este perfil y en `agent-05-evidence/license-closure-analysis.json`.

## Clasificacion usada

- `FOSS`: licencia directa FOSS y sin dependencia obligatoria propietaria
  conocida en el cierre analizado del snapshot.
- `Mixed`: el paquete es FOSS o dual, pero arrastra obligatoriamente
  componentes propietarios o con terminos no FOSS (por ejemplo MKL/oneAPI de
  Intel, CUDA/cuDNN de NVIDIA, `nvidia-utils`).
- `Proprietary`: licencia directa propietaria o EULA (NVIDIA CUDA/cuDNN/driver,
  Intel oneAPI EULA/Simplified, NVIDIA Nsight).
- `Unknown`: sin licencia verificable; **ningun paquete Unknown se incluye en
  listas activas**.

## Casos relevantes verificados

- **NumPy**: Arch declara `custom`; el `LICENSE.txt` upstream es BSD-3-Clause
  (copyright NumPy Developers). Se clasifica `FOSS` y se conserva la nota de
  metadatos Arch.
- **PyTorch**: Arch declara `BSD-3-Clause-Modification`; el `LICENSE` upstream
  es la variante BSD-3-Clause de PyTorch. Todos los paquetes oficiales
  `python-pytorch*` dependen obligatoriamente de `intel-oneapi-mkl` y
  `intel-oneapi-openmp` (propietarios, `LicenseRef-Intel-Simplified` /
  `LicenseRef-Intel-EULA-Developer-Tools`), por lo que se clasifican `Mixed`
  incluso en CPU y ROCm. Las variantes CUDA anaden `cuda`/`cudnn` propietarias.
- **TensorFlow/Keras**: Apache-2.0 directo, pero dependen de
  `intel-oneapi-openmp` y `intel-oneapi-compiler-shared-runtime-libs`
  propietarios; clase `Mixed`. La variante CUDA anade `python-pycuda` ->
  `cuda`/`nvidia-utils` propietarios.
- **JupyterLab**: Arch usa `LicenseRef-JupyterLab`; el `LICENSE` upstream es
  BSD-3-Clause. Se clasifica `FOSS` con la nota de metadatos.
- **ROCm**: componentes MIT/NCSA/BSD-3-Clause/Apache-2.0. Los metapaquetes
  `rocm-hip-sdk`, `rocm-hip-runtime`, `rocm-hip-libraries`,
  `rocm-language-runtime`, `rocm-ml-libraries`, `rocm-ml-sdk`,
  `rocm-opencl-sdk` figuran con `LicenseRef-None` por ser paquetes vacios sin
  archivos; sus dependencias son FOSS. Se documenta la particularidad y no se
  confunde con `Unknown`.
- **Blackwell / NVIDIA abierto**: `nvidia-open*` son MIT/GPL-2.0-only, pero
  dependen de `nvidia-utils` (EULA NVIDIA propietario): `Mixed`.
- **Intel oneAPI**: `intel-oneapi-mkl` (`LicenseRef-Intel-Simplified`),
  `intel-oneapi-openmp`, `intel-oneapi-dpcpp-cpp`,
  `intel-oneapi-compiler-shared-runtime-libs` y `intel-oneapi-toolkit`
  (EULA/Simplified) son `Proprietary`; `intel-oneapi-tbb` mezcla Apache-2.0 con
  EULA/Simplified (`Mixed`). No se instalan por defecto.
- **Firmware**: `linux-firmware-amdgpu`/`nvidia`/`intel` contienen blobs de
  firmware redistribuibles con licencias vendor (WHENCE + vendor/MIT/GPL);
  clase `Mixed`/no FOSS. No estan en listas activas; son prerrequisito manual
  de hardware GPU.
- **AUR**: solo se consulto el RPC de AUR; no se auditaron PKGBUILDs ni se
  construyeron paquetes. `anaconda` declara licencia `custom` no verificable
  como FOSS y queda rechazado/no activo. `miniconda3` declara BSD-3-Clause pero
  esta OOD y los canales/defaults de Anaconda tienen terminos de servicio
  propios; no activo. `python-tensorflow-rocm`/`python-tensorflow-opt-rocm`
  estan OOD (2026-07-04) y no activos. Transformers/Accelerate/Optuna/MLflow/
  W&B/py-spy/Scalene/Micromamba quedan como evaluados separados, no activos.

## Redistribucion y patentes

- `zankouria-packages` versiona solo metadatos/PKGBUILDs propios; este perfil
  es metadata YAML/Markdown y no redistribuye binarios ni codigo de terceros.
- CUDA Toolkit, cuDNN, driver NVIDIA y Nsight se rigen por EULA de NVIDIA;
  redistribucion y uso estan restringidos por esos terminos. El perfil no
  copia binarios; solo referencia paquetes oficiales Arch y exige aceptacion
  explicita (`Mixed`/`Proprietary`).
- Intel oneAPI se rige por Intel EULA/Simplified Software License; no se
  incluye en subperfiles FOSS por defecto.
- ROCm y sus librerias usan MIT/NCSA/BSD/Apache; verificar avisos de
  redistribucion al empaquetar. OpenSSL/OpenMPI/MPICH/BLAS/LAPACK y otras
  dependencias del sistema conservan sus licencias FOSS.
- No hay patentes de codecs/decodificadores de video en el perfil; las
  licencias de modelos/datasets y pesos (p. ej. Hugging Face) son independientes
  y deben revisarse por proyecto. El perfil no incluye pesos.
- Los paquetes AUR son recetas de terceros no auditadas por Zankouria; su
  inclusion futura requeriria revision de PKGBUILD, fuentes, hashes y licencia.

## Evidencia

- `arch-official-db-snapshot.json`: metadatos oficiales con hashes de DBs.
- `license-closure-analysis.json`: clase por paquete y cierre transitivo de
  dependencias (con resolucion de virtuales por paquete exacto).
- `aur-info-selected.json` / `aur-searches.json`: evaluacion AUR.
- `upstream-sources.json` y archivos descargados: NVIDIA README, ROCm matrix,
  Intel compute-runtime README, JAX/TensorFlow install, licencias NumPy,
  PyTorch y JupyterLab.
