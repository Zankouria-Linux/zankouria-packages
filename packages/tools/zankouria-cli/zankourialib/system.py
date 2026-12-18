"""Información del sistema y sondas de hardware/servicios en solo lectura."""

from __future__ import annotations

import json
import os
import platform
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .util import read_os_release, read_text, run

VENDOR_NAMES = {
    "0x10de": "NVIDIA",
    "0x1002": "AMD",
    "0x8086": "Intel",
}

CPU_VENDOR_NAMES = {
    "GenuineIntel": "Intel",
    "AuthenticAMD": "AMD",
}

VIRT_MARKERS = (
    ("QEMU", "qemu"),
    ("KVM", "kvm"),
    ("VMware", "vmware"),
    ("VirtualBox", "virtualbox"),
    ("innotek", "virtualbox"),
    ("Xen", "xen"),
    ("Microsoft Corporation", "hyperv"),
    ("Parallels", "parallels"),
    ("OpenStack", "openstack"),
    ("Bochs", "bochs"),
)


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


# ---------------------------------------------------------------------------
# Sondas de diagnóstico en solo lectura (tolerantes a ausencias)


def _read_trim(path: str) -> str:
    return read_text(path).strip()


def _read_int(path: str) -> int | None:
    raw = _read_trim(path)
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _link_basename(path: str) -> str:
    if not os.path.islink(path):
        return ""
    try:
        return os.path.basename(os.path.realpath(path))
    except OSError:
        return ""


def cpu_details(cpuinfo_path: str = "/proc/cpuinfo") -> dict:
    """Resumen de CPU/microcódigo desde /proc/cpuinfo (sin ejecutar binarios)."""
    text = read_text(cpuinfo_path)
    fields: dict[str, str] = {}
    flags: list[str] = []
    processors = 0
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key == "processor":
            processors += 1
            continue
        if key == "flags" and not flags:
            flags = value.split()
        elif key in (
            "model name",
            "vendor_id",
            "microcode",
            "stepping",
            "model",
            "family",
            "cpu cores",
            "siblings",
        ) and key not in fields:
            fields[key] = value
    vendor_id = fields.get("vendor_id", "")
    return {
        "model_name": fields.get("model name", ""),
        "vendor_id": vendor_id,
        "vendor": CPU_VENDOR_NAMES.get(vendor_id, vendor_id or "desconocido"),
        "microcode": fields.get("microcode", ""),
        "stepping": fields.get("stepping", ""),
        "model": fields.get("model", ""),
        "family": fields.get("family", ""),
        "processors": processors,
        "hypervisor_flag": "hypervisor" in flags,
        "flags": flags,
        "source": str(cpuinfo_path),
    }


def microcode_info(cpuinfo_path: str = "/proc/cpuinfo") -> dict:
    cpu = cpu_details(cpuinfo_path)
    vendor_id = cpu.get("vendor_id", "")
    if vendor_id == "GenuineIntel":
        expected = "intel-ucode"
    elif vendor_id == "AuthenticAMD":
        expected = "amd-ucode"
    else:
        expected = ""
    revision = cpu.get("microcode", "")
    source = cpu.get("source", str(cpuinfo_path)) if revision else ""
    if not revision:
        sys_rev = _read_trim("/sys/devices/system/cpu/cpu0/microcode/version")
        if sys_rev:
            revision = sys_rev
            source = "/sys/devices/system/cpu/cpu0/microcode/version"
    return {
        "vendor_id": vendor_id,
        "vendor": cpu.get("vendor", "desconocido"),
        "revision": revision,
        "expected_package": expected,
        "source": source,
        "hypervisor_flag": bool(cpu.get("hypervisor_flag")),
    }


def _container_marker() -> str:
    for marker, kind in (
        ("/.dockerenv", "docker"),
        ("/run/.containerenv", "podman"),
    ):
        if os.path.exists(marker):
            return kind
    cgroup = read_text("/proc/1/cgroup").lower()
    for token in ("docker", "kubepods", "podman", "libpod", "lxc"):
        if token in cgroup:
            return token
    return ""


def virtualization_info(
    cpuinfo_path: str = "/proc/cpuinfo",
    dmi_dir: str = "/sys/class/dmi/id",
    *,
    use_commands: bool = True,
    check_container: bool = True,
) -> dict:
    """Distingue hardware físico, VM y contenedor con fuentes explícitas."""
    dmi = {
        key: _read_trim(os.path.join(dmi_dir, key))
        for key in ("sys_vendor", "product_name", "board_vendor", "bios_vendor")
    }
    has_dmi = any(dmi.values())
    result = {
        "virtualized": None,
        "hardware": "unknown",
        "type": "unknown",
        "source": "unknown",
        "detail": "",
        "dmi": dmi,
    }
    if check_container:
        container = _container_marker()
        if container:
            result.update(
                {
                    "virtualized": True,
                    "hardware": "container",
                    "type": "container",
                    "source": "container-marker",
                    "detail": f"contenedor ({container}); no representa hardware físico completo",
                }
            )
            return result
    haystack = " ".join(value for value in dmi.values() if value)
    lowered = haystack.lower()
    if lowered:
        for marker, kind in VIRT_MARKERS:
            if marker.lower() in lowered:
                result.update(
                    {
                        "virtualized": True,
                        "hardware": "vm",
                        "type": kind,
                        "source": "dmi",
                        "detail": f"VM detectada por DMI ({dmi.get('sys_vendor') or '?'} / {dmi.get('product_name') or '?'})",
                    }
                )
                return result
    cpu = cpu_details(cpuinfo_path)
    if cpu.get("hypervisor_flag"):
        result.update(
            {
                "virtualized": True,
                "hardware": "vm",
                "type": "unknown",
                "source": "cpuinfo-hypervisor",
                "detail": "flag hypervisor presente en /proc/cpuinfo; tipo de VM no determinado",
            }
        )
        return result
    if has_dmi:
        result.update(
            {
                "virtualized": False,
                "hardware": "physical",
                "type": "none",
                "source": "dmi",
                "detail": f"hardware físico según DMI ({dmi.get('sys_vendor') or '?'} / {dmi.get('product_name') or '?'})",
            }
        )
        return result
    if use_commands and shutil.which("systemd-detect-virt"):
        code, output = run(["systemd-detect-virt"], timeout=2)
        kind = (output.splitlines()[0].strip() if output else "").lower()
        if code == 0 and kind and kind != "none":
            hardware = (
                "container"
                if kind in ("docker", "podman", "lxc", "lxc-libvirt", "systemd-nspawn", "openvz", "wsl")
                else "vm"
            )
            result.update(
                {
                    "virtualized": True,
                    "hardware": hardware,
                    "type": kind,
                    "source": "systemd-detect-virt",
                    "detail": f"virtualización detectada: {kind}",
                }
            )
            return result
        if (code in (0, 1)) and kind in ("", "none"):
            result.update(
                {
                    "virtualized": False,
                    "hardware": "physical",
                    "type": "none",
                    "source": "systemd-detect-virt",
                    "detail": "systemd-detect-virt: none",
                }
            )
            return result
    result["detail"] = (
        "no se pudo determinar hardware físico vs VM (DMI/flag hypervisor/"
        "systemd-detect-virt no disponibles)"
    )
    return result


def rfkill_state(base: str = "/sys/class/rfkill") -> list[dict]:
    result: list[dict] = []
    try:
        entries = sorted(os.listdir(base))
    except OSError:
        return result
    for entry in entries:
        path = os.path.join(base, entry)
        if not os.path.isdir(path):
            continue
        soft = _read_int(os.path.join(path, "soft"))
        hard = _read_int(os.path.join(path, "hard"))
        name = _read_trim(os.path.join(path, "name")) or entry
        kind = _read_trim(os.path.join(path, "type"))
        index_raw = _read_trim(os.path.join(path, "index"))
        index = int(index_raw) if index_raw.isdigit() else None
        result.append(
            {
                "index": index,
                "name": name,
                "type": kind,
                "soft": soft,
                "hard": hard,
                "soft_blocked": soft == 1,
                "hard_blocked": hard == 1,
                "blocked": soft == 1 or hard == 1,
            }
        )
    return result


def wifi_state(
    net_base: str = "/sys/class/net",
    rfkill_base: str = "/sys/class/rfkill",
) -> dict:
    """Interfaces Wi-Fi en sysfs y rfkill; no prueba asociación/conectividad."""
    interfaces: list[dict] = []
    try:
        entries = sorted(os.listdir(net_base))
    except OSError:
        entries = []
    for entry in entries:
        path = os.path.join(net_base, entry)
        wireless = (
            os.path.exists(os.path.join(path, "wireless"))
            or os.path.exists(os.path.join(path, "phy80211"))
            or "DEVTYPE=wlan" in read_text(os.path.join(path, "uevent"))
        )
        if not wireless:
            continue
        interfaces.append(
            {
                "name": entry,
                "state": _read_trim(os.path.join(path, "operstate")) or "unknown",
                "address": _read_trim(os.path.join(path, "address")),
                "phy": _link_basename(os.path.join(path, "phy80211")),
                "driver": _link_basename(os.path.join(path, "device", "driver")),
            }
        )
    rfkill_all = rfkill_state(rfkill_base)
    wlan_rfkill = [
        item
        for item in rfkill_all
        if str(item.get("type", "")).lower() in ("wlan", "wifi", "wireless")
    ]
    return {
        "hardware_present": bool(interfaces) or bool(wlan_rfkill),
        "interfaces": interfaces,
        "rfkill": wlan_rfkill,
        "blocked": any(item.get("blocked") for item in wlan_rfkill),
    }


def bluetooth_state(
    base: str = "/sys/class/bluetooth",
    rfkill_base: str = "/sys/class/rfkill",
) -> dict:
    """Adaptadores Bluetooth visibles en sysfs y rfkill; no prueba emparejamiento."""
    adapters: list[dict] = []
    try:
        entries = sorted(os.listdir(base))
    except OSError:
        entries = []
    seen: set[str] = set()
    for entry in entries:
        path = os.path.join(base, entry)
        if not os.path.isdir(path):
            continue
        name = entry.split(":", 1)[0] if ":" in entry else entry
        if not name.startswith("hci"):
            continue
        if name in seen:
            continue
        seen.add(name)
        adapters.append(
            {
                "name": name,
                "address": _read_trim(os.path.join(path, "address")),
            }
        )
    rfkill_all = rfkill_state(rfkill_base)
    bt_rfkill = [
        item
        for item in rfkill_all
        if str(item.get("type", "")).lower() == "bluetooth"
    ]
    return {
        "hardware_present": bool(adapters) or bool(bt_rfkill),
        "adapters": adapters,
        "rfkill": bt_rfkill,
        "blocked": any(item.get("blocked") for item in bt_rfkill),
    }


def _unit_present(service: str) -> bool:
    name = service if service.endswith(".service") else f"{service}.service"
    for directory in (
        "/etc/systemd/system",
        "/run/systemd/system",
        "/usr/lib/systemd/system",
        "/lib/systemd/system",
    ):
        if os.path.exists(os.path.join(directory, name)):
            return True
    return False


def service_state(
    service: str,
    *,
    runner=None,
) -> dict:
    """Estado read-only de una unidad systemd (`systemctl is-active`)."""
    runner = runner or run
    if shutil.which("systemctl") is None:
        return {
            "service": service,
            "state": "unknown",
            "active": None,
            "unit_present": _unit_present(service),
            "detail": "systemctl no disponible",
        }
    code, output = runner(["systemctl", "is-active", service], timeout=3)
    first = output.splitlines()[0].strip().lower() if output else ""
    valid = {
        "active",
        "inactive",
        "failed",
        "activating",
        "deactivating",
        "reloading",
        "maintenance",
        "unknown",
    }
    if first in valid:
        return {
            "service": service,
            "state": first,
            "active": first == "active",
            "unit_present": _unit_present(service),
            "detail": "",
        }
    if code == 127:
        detail = "systemctl no disponible"
    elif not output:
        detail = f"sin salida de systemctl (código {code})"
    else:
        detail = output.splitlines()[0].strip()[:160]
    return {
        "service": service,
        "state": "unknown",
        "active": None,
        "unit_present": _unit_present(service),
        "detail": detail,
    }


SERVICE_NAMES = ("NetworkManager", "bluetooth", "sddm")


def services_state(names: tuple[str, ...] = SERVICE_NAMES) -> dict[str, dict]:
    return {name: service_state(name) for name in names}


def display_manager_state(
    link_path: str = "/etc/systemd/system/display-manager.service",
) -> dict:
    is_link = os.path.islink(link_path)
    target = ""
    if is_link:
        try:
            target = os.path.basename(os.path.realpath(link_path))
        except OSError:
            target = ""
    return {
        "path": link_path,
        "link": is_link,
        "target": target,
        "present": os.path.exists(link_path),
    }


def sddm_state(
    *,
    service: dict | None = None,
    config_paths: tuple[str, ...] = ("/etc/sddm.conf", "/etc/sddm.conf.d"),
) -> dict:
    service = service or service_state("sddm")
    config_files: list[str] = []
    for item in config_paths:
        path = Path(item)
        if path.is_file():
            config_files.append(str(path))
        elif path.is_dir():
            try:
                config_files.extend(
                    str(child)
                    for child in sorted(path.iterdir())
                    if child.is_file()
                )
            except OSError:
                pass
    dm = display_manager_state()
    return {
        "service": service,
        "display_manager": dm,
        "config_files": config_files,
        "configured": bool(dm.get("target") or config_files),
    }


def networkmanager_state(
    *,
    service: dict | None = None,
    config_dir: str = "/etc/NetworkManager",
) -> dict:
    service = service or service_state("NetworkManager")
    path = Path(config_dir)
    files: list[str] = []
    if path.is_dir():
        try:
            files = sorted(str(child) for child in path.iterdir() if child.is_file())
        except OSError:
            files = []
    return {
        "service": service,
        "config_dir": str(path),
        "config_present": path.is_dir(),
        "config_files": files,
    }


def vulkan_state(
    icd_dirs: tuple[str, ...] = (
        "/usr/share/vulkan/icd.d",
        "/etc/vulkan/icd.d",
        "/usr/local/share/vulkan/icd.d",
    ),
) -> dict:
    """Manifiestos ICD Vulkan y presencia de librerías; no prueba render."""
    icds: list[dict] = []
    errors: list[str] = []
    for directory in icd_dirs:
        try:
            entries = sorted(Path(directory).glob("*.json"))
        except OSError:
            continue
        for path in entries:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                errors.append(f"{path}: {exc}")
                continue
            icd = data.get("ICD") if isinstance(data, dict) else None
            library = ""
            if isinstance(icd, dict):
                library = str(icd.get("library_path") or "")
            library_present = False
            if library:
                try:
                    candidate = Path(library)
                    if candidate.is_absolute():
                        library_present = candidate.is_file()
                    else:
                        for base in (
                            directory,
                            "/usr/lib",
                            "/usr/lib64",
                            "/usr/local/lib",
                            "/lib",
                            "/lib64",
                        ):
                            if (Path(base) / library).is_file():
                                library_present = True
                                break
                except OSError:
                    library_present = False
            icds.append(
                {
                    "manifest": str(path),
                    "name": path.stem,
                    "api_version": str(data.get("api_version", "")) if isinstance(data, dict) else "",
                    "library": library,
                    "library_present": library_present,
                }
            )
    return {
        "icds": icds,
        "errors": errors,
        "present": bool(icds),
        "all_libraries_present": bool(icds)
        and all(item.get("library_present") for item in icds),
    }


def _safe_probe(func, default):
    try:
        return func()
    except Exception as exc:  # una sonda nunca debe tumbar el diagnóstico
        if isinstance(default, dict):
            return {"error": f"{type(exc).__name__}: {exc}"}
        return default


def hardware_probes() -> dict:
    """Agrega las sondas de solo lectura usadas por `zankouria doctor`."""
    services = _safe_probe(
        lambda: services_state(), {name: {"state": "unknown", "detail": "sonda falló"} for name in SERVICE_NAMES}
    )
    return {
        "virtualization": _safe_probe(virtualization_info, {}),
        "cpu": _safe_probe(cpu_details, {}),
        "microcode": _safe_probe(microcode_info, {}),
        "rfkill": _safe_probe(rfkill_state, []),
        "wifi": _safe_probe(wifi_state, {}),
        "bluetooth": _safe_probe(bluetooth_state, {}),
        "services": services,
        "networkmanager": _safe_probe(
            lambda: networkmanager_state(service=services.get("NetworkManager")), {}
        ),
        "sddm": _safe_probe(
            lambda: sddm_state(service=services.get("sddm")), {}
        ),
        "vulkan": _safe_probe(vulkan_state, {}),
    }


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
