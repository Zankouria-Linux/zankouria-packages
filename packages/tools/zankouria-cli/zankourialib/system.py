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
        return output.splitlines()[0]
    return "no disponible"


def gpu_devices() -> list[dict[str, str]]:
    """Detecta GPUs desde /sys/class/drm. No consulta drivers ni runtimes."""
    devices: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    base = "/sys/class/drm"
    try:
        entries = sorted(os.listdir(base))
    except OSError:
        return devices
    for entry in entries:
        if not entry.startswith("card") or "-" in entry:
            continue
        device = os.path.join(base, entry, "device")
        try:
            vendor = read_text(os.path.join(device, "vendor")).strip()
            device_id = read_text(os.path.join(device, "device")).strip()
        except OSError:
            continue
        if not vendor or (vendor, device_id) in seen:
            continue
        seen.add((vendor, device_id))
        devices.append(
            {
                "vendor_id": vendor,
                "vendor": VENDOR_NAMES.get(vendor, vendor),
                "device_id": device_id,
                "path": entry,
            }
        )
    return devices


def collect() -> SystemInfo:
    osr = read_os_release()
    total, available = memory_values()
    usage = shutil.disk_usage("/")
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
        storage_total=usage.total,
        storage_free=usage.free,
        desktop=desktop,
        session=session,
        pacman=pacman_version(),
        gpus=gpu_devices(),
    )
