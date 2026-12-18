"""Información del sistema."""

from __future__ import annotations

import os
import platform
import shutil
from dataclasses import dataclass, field

from .util import read_os_release, read_text, run

VENDOR_NAMES = {
    "0x10de": "NVIDIA",
    "0x1002": "AMD",
    "0x8086": "Intel",
}


@dataclass
class SystemInfo:
    distro: str = "desconocida"
    version: str = ""
    kernel: str = ""
    arch: str = ""
    cpu: str = ""
    cores: int = 0
    memory_total: int = 0
    memory_available: int = 0
    storage_total: int = 0
    storage_free: int = 0
    desktop: str = ""
    session: str = ""
    pacman: str = ""
    plasma: str = ""
    gpus: list[dict[str, str]] = field(default_factory=list)


def cpu_model() -> str:
    for line in read_text("/proc/cpuinfo").splitlines():
        if line.lower().startswith("model name"):
            return line.split(":", 1)[1].strip()
    return platform.processor() or "desconocida"


def memory_values() -> tuple[int, int]:
    total = available = 0
    for line in read_text("/proc/meminfo").splitlines():
        if line.startswith("MemTotal:"):
            total = int(line.split()[1]) * 1024
        elif line.startswith("MemAvailable:"):
            available = int(line.split()[1]) * 1024
    return total, available


def desktop_session() -> tuple[str, str]:
    desktop = os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DESKTOP_SESSION") or "ninguno"
    session = os.environ.get("XDG_SESSION_TYPE") or "desconocida"
    return desktop, session


def pacman_version() -> str:
    code, output = run(["pacman", "--version"])
    if code == 0 and output:
        for line in output.splitlines():
            lower = line.lower()
            if "pacman" in lower:
                return line[lower.index("pacman") :].strip()
        return output.splitlines()[0].strip()
    return "no disponible"


def plasma_version() -> str:
    code, output = run(["plasmashell", "--version"], timeout=3)
    if code == 0 and output:
        return output.splitlines()[0].strip()
    return "no disponible"


def gpu_driver(device: str) -> str:
    """Devuelve el nombre del driver vinculado en sysfs o cadena vacía."""
    link = os.path.join(device, "driver")
    if not os.path.islink(link):
        return ""
    return os.path.basename(os.path.realpath(link))


def package_state(sync_dir: str = "/var/lib/pacman/sync") -> dict[str, object]:
    """Estado de paquetes en solo lectura. No sincroniza ni modifica la BD."""
    state: dict[str, object] = {
        "installed": None,
        "upgradable": None,
        "sync_dbs": 0,
        "detail": "",
    }
    try:
        state["sync_dbs"] = sum(
            1 for item in os.listdir(sync_dir) if item.endswith(".db")
        )
    except OSError:
        pass
    code, output = run(["pacman", "-Qq"], timeout=10)
    if code != 0:
        state["detail"] = (
            "pacman no disponible" if code == 127 else f"pacman -Q falló (código {code})"
        )
        return state
    state["installed"] = len([line for line in output.splitlines() if line.strip()])
    code_u, output_u = run(["pacman", "-Quq"], timeout=10)
    if code_u == 0:
        state["upgradable"] = len([line for line in output_u.splitlines() if line.strip()])
    elif code_u == 1 and not output_u.strip():
        state["upgradable"] = 0
    else:
        state["detail"] = f"actualizaciones no disponibles (código {code_u})"
    return state


def zankouria_config(base: str = "/etc/zankouria") -> dict[str, object]:
    """Lee la configuración de identidad instalada por zankouria-base."""
    return {
        "path": base,
        "present": os.path.isdir(base),
        "version": read_text(os.path.join(base, "version")).strip(),
        "channel": read_text(os.path.join(base, "channel")).strip(),
        "release": read_text(os.path.join(base, "release")).strip(),
    }


def installed_package_names() -> set[str] | None:
    """Lista real de paquetes instalados con `pacman -Qq` (solo lectura)."""
    code, output = run(["pacman", "-Qq"], timeout=10)
    if code != 0:
        return None
    return {line.strip() for line in output.splitlines() if line.strip()}


def network_interfaces(base: str = "/sys/class/net") -> list[dict[str, str]]:
    """Interfaces de red visibles en sysfs (lectura, sin probar conectividad)."""
    result: list[dict[str, str]] = []
    try:
        entries = sorted(os.listdir(base))
    except OSError:
        return result
    for entry in entries:
        if entry == "lo":
            continue
        state = read_text(os.path.join(base, entry, "operstate")).strip() or "unknown"
        address = read_text(os.path.join(base, entry, "address")).strip()
        result.append({"name": entry, "state": state, "address": address})
    return result


def gpu_devices(base: str = "/sys/class/drm") -> list[dict[str, str]]:
    """Detecta GPUs y driver vinculado desde sysfs. No consulta runtimes."""
    devices: list[dict[str, str]] = []
    try:
        entries = sorted(os.listdir(base))
    except OSError:
        return devices
    for entry in entries:
        if not entry.startswith("card") or "-" in entry:
            continue
        device = os.path.join(base, entry, "device")
        vendor = read_text(os.path.join(device, "vendor")).strip()
        device_id = read_text(os.path.join(device, "device")).strip()
        if not vendor:
            continue
        devices.append(
            {
                "vendor_id": vendor,
                "vendor": VENDOR_NAMES.get(vendor, vendor),
                "device_id": device_id,
                "path": entry,
                "driver": gpu_driver(device),
            }
        )
    return devices


def collect() -> SystemInfo:
    osr = read_os_release()
    total, available = memory_values()
    try:
        usage = shutil.disk_usage("/")
        storage_total, storage_free = usage.total, usage.free
    except OSError:
        storage_total = storage_free = 0
    desktop, session = desktop_session()
    return SystemInfo(
        distro=osr.get("PRETTY_NAME", osr.get("NAME", "desconocida")),
        version=osr.get("VERSION_ID", ""),
        kernel=platform.release(),
        arch=platform.machine(),
        cpu=cpu_model(),
        cores=os.cpu_count() or 0,
        memory_total=total,
        memory_available=available,
        storage_total=storage_total,
        storage_free=storage_free,
        desktop=desktop,
        session=session,
        pacman=pacman_version(),
        plasma=plasma_version(),
        gpus=gpu_devices(),
    )
