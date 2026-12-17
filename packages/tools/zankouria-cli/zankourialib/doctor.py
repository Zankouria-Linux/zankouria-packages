"""Diagnóstico del sistema. No certifica hardware ni frameworks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import system
from .repo import repo_summary
from .util import human_bytes

OK = "OK"
INFO = "INFO"
WARN = "WARN"
ERROR = "ERROR"


@dataclass
class Check:
    name: str
    status: str
    detail: str


def _firmware_present(path: str = "/usr/lib/firmware") -> bool:
    try:
        return any(Path(path).iterdir())
    except OSError:
        return False


def checks(info=None, repo=None) -> list[Check]:
    info = info if info is not None else system.collect()
    results: list[Check] = []

    results.append(
        Check("Distribución", OK if info.distro.startswith("Zankouria") else WARN, info.distro)
    )
    results.append(Check("Kernel", OK, info.kernel))
    results.append(Check("Arquitectura", OK if info.arch == "x86_64" else WARN, info.arch))
    results.append(Check("CPU", OK, f"{info.cpu} ({info.cores} hilos)"))
    results.append(
        Check(
            "Memoria",
            OK if info.memory_total >= 2 * 1024**3 else WARN,
            f"{human_bytes(info.memory_total)} total, {human_bytes(info.memory_available)} disponible",
        )
    )
    results.append(
        Check(
            "Almacenamiento",
            OK if info.storage_free >= 2 * 1024**3 else WARN,
            f"{human_bytes(info.storage_free)} libres de {human_bytes(info.storage_total)}",
        )
    )
    results.append(Check("Gestor de paquetes", OK if "Pacman" in info.pacman else WARN, info.pacman))
    results.append(Check("Escritorio", OK if info.desktop != "ninguno" else WARN, info.desktop))
    results.append(Check("Sesión", OK if info.session == "wayland" else INFO, info.session))

    repo = repo if repo is not None else repo_summary()
    names = repo.get("names") or []
    base_repos_ok = "core" in names and "extra" in names
    results.append(
        Check(
            "Repositorios base",
            OK if base_repos_ok else WARN,
            ", ".join(names) if base_repos_ok else f"faltan core/extra (configurados: {', '.join(names) or 'ninguno'})",
        )
    )
    results.append(
        Check(
            "Repositorio Zankouria",
            OK if repo["zankouria_configured"] else WARN,
            "configurado" if repo["zankouria_configured"] else "no configurado",
        )
    )
    parse_errors = repo.get("parse_errors") or []
    insecure = repo.get("insecure") or []
    insecure_details = repo.get("insecure_details") or {}
    if parse_errors:
        results.append(
            Check(
                "Firmas de pacman",
                WARN,
                "pacman.conf con errores/Include inválido: " + "; ".join(str(e) for e in parse_errors),
            )
        )
    elif insecure:
        details = []
        for name in insecure:
            reasons = insecure_details.get(name) or []
            details.append(f"{name}: " + ("; ".join(reasons) if reasons else "SigLevel debilitado"))
        results.append(
            Check("Firmas de pacman", WARN, "INSEGURA — " + " | ".join(details))
        )
    elif "repos" in repo:
        results.append(
            Check(
                "Firmas de pacman",
                OK,
                "todos los repositorios exigen firmas de paquetes (Required/TrustedOnly)",
            )
        )
    else:
        results.append(
            Check("Firmas de pacman", WARN, "estado de firmas no disponible (no se asume OK)")
        )
    results.append(
        Check(
            "Firmas de desarrollo",
            INFO,
            (
                "clave dev presente (solo desarrollo; no es ancla de producción)"
                if repo["dev_key"]
                else "sin clave dev"
            ),
        )
    )
    firmware = _firmware_present()
    results.append(
        Check("Firmware", OK if firmware else WARN, "presente" if firmware else "ausente (perfil FOSS-only)")
    )

    if info.gpus:
        for gpu in info.gpus:
            driver = gpu.get("driver", "")
            results.append(Check("GPU", INFO, f"{gpu['vendor']} {gpu['device_id']}"))
            results.append(
                Check(
                    "Driver GPU",
                    OK if driver else WARN,
                    f"{gpu['vendor']} {gpu['device_id']}: {driver}"
                    if driver
                    else f"{gpu['vendor']} {gpu['device_id']}: sin driver vinculado en sysfs",
                )
            )
            if gpu["vendor"] == "NVIDIA":
                results.append(
                    Check(
                        "NVIDIA",
                        INFO,
                        "detectada; la integración oficial no está incluida en Zankouria 0.1",
                    )
                )
    else:
        results.append(Check("GPU", INFO, "no detectada por /sys/class/drm"))

    plasma = info.plasma or "no disponible"
    kdesktop = any(token in info.desktop.lower() for token in ("kde", "plasma"))
    if kdesktop:
        results.append(
            Check(
                "Plasma",
                OK if plasma != "no disponible" else WARN,
                plasma if plasma != "no disponible" else "sesión KDE sin plasmashell disponible",
            )
        )
    else:
        results.append(Check("Plasma", INFO, f"sesión no KDE/Plasma; {plasma}"))

    packages = system.package_state()
    if packages.get("installed") is None:
        results.append(
            Check("Paquetes", WARN, str(packages.get("detail") or "pacman no disponible"))
        )
    elif packages.get("upgradable") is None:
        results.append(
            Check(
                "Paquetes",
                WARN,
                f"{packages['installed']} instalados; {packages.get('detail') or 'actualizaciones no disponibles'}",
            )
        )
    else:
        results.append(
            Check(
                "Paquetes",
                OK,
                f"{packages['installed']} instalados, {packages['upgradable']} actualizables",
            )
        )

    config = system.zankouria_config()
    if config.get("present") and config.get("version"):
        detail = f"versión {config['version']} canal {config.get('channel') or 'desconocido'}"
        results.append(Check("Configuración Zankouria", OK, detail))
    else:
        results.append(
            Check(
                "Configuración Zankouria",
                WARN,
                f"ausente o incompleta en {config.get('path', '/etc/zankouria')}",
            )
        )

    results.append(
        Check("Frameworks AI", INFO, "no incluidos en Zankouria 0.1; sin verificación de backend")
    )
    return results


def worst_status(results: list[Check]) -> int:
    if any(item.status == ERROR for item in results):
        return 2
    if any(item.status == WARN for item in results):
        return 1
    return 0


def format_results(results: list[Check]) -> str:
    width = max(len(item.name) for item in results) + 2
    lines = []
    for item in results:
        dots = "." * max(2, width - len(item.name))
        lines.append(f"{item.name} {dots} [{item.status}] {item.detail}")
    return "\n".join(lines)


def report() -> tuple[str, int]:
    results = checks()
    return format_results(results), worst_status(results)
