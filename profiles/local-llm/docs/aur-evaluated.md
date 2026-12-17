# AUR evaluado y no incluido (consulta 2026-12-17)

AUR es un repositorio no oficial mantenido por usuarios. Se consulto AUR RPC
v5 el 2026-12-17; ninguno de estos paquetes forma parte del catalogo activo ni
de los subgrupos del perfil, no se instala ni compila automaticamente y no se
asumen binarios oficiales ni auditoria de sus `PKGBUILD`.

| Paquete AUR | Version | Licencia declarada | Ultima modificacion | Dependencias principales | Evaluacion |
|---|---:|---|---|---|---|
| `open-webui` | 0.14.0-1 | `BSD-3-Clause`, `custom:Open-WebUI`, `MIT` (mixta) | 2026-12-08 | `uv`, `ollama` | **No incluido.** Es la unica Web UI local relevante encontrada; no existe en `core`/`extra` (`q=open-webui` oficial: 0). Su licencia Open WebUI tiene clausula de marca: no se puede alterar la marca en despliegues de mas de 50 usuarios. Requiere revision manual del `PKGBUILD`; no habilitar servicio ni exponer puerto fuera de loopback. |
| `open-webui-git` | 0.6.22.r0.g438e5d9-1 | no declarada en busqueda | fuera de fecha (epoch 1789343735) | `uv`, `ollama` | **No incluido.** Desactualizado/flagged y sin ventaja frente a `open-webui`. |
| `python-vllm` | 0.12.0-1 | Apache-2.0 | 2025-12-03 (fuera de fecha, epoch 1764769988) | `python-pytorch`, `python-transformers`, `python-triton` y decenas de paquetes Python | **No incluido.** Sin paquete oficial; dependencia Python/GPU enorme; version AUR marcada fuera de fecha. |
| `python-vllm-cuda` | 0.34.0-1 | Apache-2.0 | 2026-12-06 | `python-pytorch`, `python-triton`, `python-transformers`, `python-*` (muchas) | **No incluido.** Solo AUR; asume stack CUDA y gran arbol Python; no se garantiza compatibilidad GPU. |
| `python-vllm-rocm` | 0.34.0-1 | Apache-2.0 | 2026-11-23 | `python-pytorch-opt-rocm`, `rocblas`, `amdsmi`, `python-*` | **No incluido.** Solo AUR; stack ROCm/Python pesado; no se garantiza compatibilidad GPU. |
| `koboldcpp` | 1.126.2-1 | AGPL-3.0-only | 2026-12-12 | `python`, `vulkan-icd-loader`, `python-requests` | **No incluido.** Alternativa/UI de inferencia GGUF en AUR; licencia AGPL y empaquetado no oficial; ya hay runtimes oficiales. |
| `sillytavern` | 1.19.1-1 | AGPL-3.0-only | 2026-11-20 | `nodejs` | **No incluido.** Interfaz frontend, no motor de inferencia; solo AUR; no cubre el objetivo de runtime local. |
| `lmstudio-bin` | 0.4.31-1 | EULA (propietaria) | 2026-12-11 | `fuse2`, `gtk3`, `nss`, `libxcrypt-compat` | **No incluido.** LM Studio es propietario, no hay paquete oficial Arch; `lmstudio-bin` es repack AUR no oficial y su EULA es incompatible con la politica FOSS del catalogo activo. |
| `lmstudio-beta` | 0.4.14-1 | `LicenseRef-EULA` (propietaria) | flagged/out-of-date (epoch 1786884711) | `gtk3`, `dbus`, `mesa`, etc. | **No incluido.** Beta propietaria y flagged; sin ventaja de auditoria. |

Otros resultados de busquedas AUR el mismo dia: `localai` sin coincidencias;
`vllm` sin paquete con ese nombre exacto (si `python-vllm*`); `lm-studio` sin
coincidencias. La busqueda de `open-webui` devolvio 8 paquetes incluyendo
variantes `-git`, `-bin`, `-openrc`, `-dinit`; todas quedan fuera del perfil.

## Por que no se incluyen

1. AUR no es repositorio oficial y sus `PKGBUILD` pueden cambiar sin la
   revision de Arch; el perfil no ejecuta instaladores de AUR ni compila.
2. Varios candidatos son propietarios (LM Studio) o tienen licencias
   restrictivas/mixtas (Open WebUI) que requieren decision explicita del
   usuario.
3. vLLM requiere un stack Python/GPU muy grande y versiones AUR con frecuencia
   desactualizadas; no se probo compatibilidad ni rendimiento.
4. No se inventan paquetes oficiales ni sustitutos: si no existe paquete
   oficial, el perfil lo documenta como no incluido.

## Si el usuario decide evaluar AUR manualmente

Revisar `PKGBUILD`/`git diff`, comprobar dependencias y licencias, compilar en
un entorno controlado, no ejecutar scripts remotos no auditados y aplicar
[`security.md`](security.md) (loopback, sin servicios automaticos, autenticacion
y verificacion de modelos). Nunca anadir estos paquetes a un manifiesto del
perfil sin una revision nueva.
