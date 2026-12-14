"""Diagnóstico del sistema. No certifica hardware ni frameworks."""

from __future__ import annotations

from dataclasses import dataclass

from . import system
from .repo import repo_summary
from .util import human_bytes, read_text

OK = "OK"
INFO = "INFO"
WARN = "WARN"
ERROR = "ERROR"


@dataclass
class Check:
    name: str
    status: str
    detail: str


def _firmware_present() -> bool:
    try:
        from pathlib import Path

        return any(Path("/usr/lib/firmware").iterdir())
    except OSError:
        return False


def checks() -> list[Check]:
    info = system.collect()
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
    results.append(
        Check("Sesión", OK if info.session == "wayland" else INFO, info.session)
    )

    repo = repo_summary()
    results.append(
        Check(
            "Repositorio Zankouria",
            OK if repo["zankouria_configured"] else WARN,
            "configurado" if repo["zankouria_configured"] else "no configurado",
        )
    )
    results.append(
        Check(
            "Firmas de desarrollo",
            INFO,
            "clave dev presente" if repo["dev_key"] else "sin clave dev",
        )
    )
    results.append(
        Check(
            "Firmware",
            OK if _firmware_present() else WARN,
            "presente" if _firmware_present() else "ausente (perfil FOSS-only)",
        )
    )

    if info.gpus:
        for gpu in info.gpus:
            results.append(Check("GPU", INFO, f"{gpu['vendor']} {gpu['device_id']}"))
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
