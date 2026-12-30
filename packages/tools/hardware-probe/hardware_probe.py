#!/usr/bin/env python3
"""hardware-probe: diagnóstico de hardware solo lectura (sin root, sin red).

Recopila CPU/microcódigo, PCI, USB, módulos kernel, firmware visible, Wi-Fi,
rfkill, Bluetooth/BlueZ, GPU/Vulkan, servicios y paquetes relevantes.
No instala, no modifica servicios/red/Bluetooth y no ejecuta pruebas
funcionales (asociación, emparejamiento, render/cómputo). Un estado
"detected" solo significa que el hardware/atributo es observable.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCHEMA_VERSION = 1
TOOL_NAME = "hardware-probe"

# Allowlist estricta de comandos externos de solo lectura.
ALLOWED_COMMANDS = {
    ("lspci", "-Dnnk"),
    ("lsusb",),
    ("systemctl", "is-active"),
    ("systemctl", "is-enabled"),
    ("bluetoothctl", "--version"),
    ("bluetoothctl", "show"),
    ("nmcli", "--version"),
    ("nmcli", "-t", "general", "status"),
    ("nmcli", "-t", "device", "status"),
    ("ethtool", "-i"),
    ("vulkaninfo", "--summary"),
    ("dmesg",),
    ("pacman", "-Q"),
    ("systemd-detect-virt",),
}

PCI_VENDORS = {
    "0x1002": "AMD",
    "0x10de": "NVIDIA",
    "0x8086": "Intel",
    "0x1af4": "Red Hat (virtio)",
    "0x15ad": "VMware",
    "0x1234": "QEMU",
    "0x80ee": "VirtualBox",
    "0x102b": "Matrox",
    "0x1a03": "ASPEED",
    "0x14e4": "Broadcom",
    "0x10ec": "Realtek",
    "0x14c3": "MediaTek",
    "0x168c": "Qualcomm Atheros",
    "0x144d": "Samsung",
    "0x1b21": "ASMedia",
    "0x1022": "AMD",
}

WIFI_DRIVERS = {
    "iwlwifi", "ath9k", "ath10k_pci", "ath11k_pci", "ath12k_pci",
    "brcmfmac", "rtlwifi", "rtw88", "rtw89", "mt76", "mt7921e", "mt7925e",
    "rtl8xxxu", "rtl8188ee", "rtl8192ce", "rtl8192se", "rtl8723ae",
}

# driver -> (directorio bajo /usr/lib/firmware, paquetes linux-firmware-*)
FIRMWARE_HINTS = {
    "amdgpu": ("amdgpu", ("linux-firmware-amdgpu",)),
    "radeon": ("radeon", ("linux-firmware-radeon",)),
    "nouveau": ("nvidia", ("linux-firmware-nvidia",)),
    "nvidia": ("nvidia", ("linux-firmware-nvidia",)),
    "i915": ("i915", ("linux-firmware-intel",)),
    "xe": ("xe", ("linux-firmware-intel",)),
    "iwlwifi": ("intel/iwlwifi", ("linux-firmware-intel",)),
    "iwlmvm": ("intel/iwlwifi", ("linux-firmware-intel",)),
    "ath10k_pci": ("ath10k", ("linux-firmware-atheros",)),
    "ath11k_pci": ("ath11k", ("linux-firmware-atheros",)),
    "ath12k_pci": ("ath12k", ("linux-firmware-atheros",)),
    "ath9k_htc": ("ath9k_htc", ("linux-firmware-atheros",)),
    "brcmfmac": ("brcm", ("linux-firmware-broadcom",)),
    "rtlwifi": ("rtlwifi", ("linux-firmware-realtek",)),
    "rtw88": ("rtw88", ("linux-firmware-realtek",)),
    "rtw89": ("rtw89", ("linux-firmware-realtek",)),
    "mt76": ("mediatek", ("linux-firmware-mediatek",)),
    "btintel": ("intel", ("linux-firmware-intel",)),
    "btrtl": ("rtl_bt", ("linux-firmware-realtek",)),
    "btbcm": ("brcm", ("linux-firmware-broadcom",)),
    "btmtk": ("mediatek", ("linux-firmware-mediatek",)),
}

BT_USB_VENDOR_HINTS = {
    "8087": ("intel", ("linux-firmware-intel",)),
    "0bda": ("rtl_bt", ("linux-firmware-realtek",)),
    "0a5c": ("brcm", ("linux-firmware-broadcom",)),
    "0e8d": ("mediatek", ("linux-firmware-mediatek",)),
}

FIRMWARE_PREFIX_HINTS = {
    "rtw88": ("rtw88", ("linux-firmware-realtek",)),
    "rtw89": ("rtw89", ("linux-firmware-realtek",)),
    "rtl8": ("rtlwifi", ("linux-firmware-realtek",)),
    "ath10k": ("ath10k", ("linux-firmware-atheros",)),
    "ath11k": ("ath11k", ("linux-firmware-atheros",)),
    "ath12k": ("ath12k", ("linux-firmware-atheros",)),
    "ath9k": ("ath9k_htc", ("linux-firmware-atheros",)),
    "mt76": ("mediatek", ("linux-firmware-mediatek",)),
    "mt792": ("mediatek", ("linux-firmware-mediatek",)),
}

UCODE_PACKAGES = {"GenuineIntel": "intel-ucode", "AuthenticAMD": "amd-ucode"}
UCODE_FW_DIRS = {"intel-ucode": "usr/lib/firmware/intel-ucode", "amd-ucode": "usr/lib/firmware/amd-ucode"}
UCODE_EARLY = {"intel-ucode": "boot/intel-ucode.img", "amd-ucode": "boot/amd-ucode.img"}

PACKAGE_RE = re.compile(
    r"^(?:intel-ucode|amd-ucode|linux(?:-[a-z0-9-]+)?|"
    r"networkmanager(?:-[a-z0-9-]+)?|wpa_supplicant|bluez(?:-[a-z0-9-]+)?|"
    r"bluedevil|plasma-nm|mesa(?:-[a-z0-9-]+)?|vulkan-[a-z0-9-]+|"
    r"nvidia(?:-[a-z0-9-]+)?|xf86-video-[a-z0-9-]+|mkinitcpio|iwd|"
    r"broadcom-wl|zankouria(?:-[a-z0-9-]+)?)$"
)

MODULE_RELEVANT_RE = re.compile(
    r"^(?:amdgpu|radeon|nouveau|nvidia|i915|xe|iwlwifi|iwlmvm|iwlme|"
    r"ath\d.*|brcmfmac|brcmfmac_wcc|brcmutil|rtw\d+.*|rtlwifi|rtl8xxxu|"
    r"mt76.*|mt792.*|btusb|btintel|btmtk|btbcm|btrtl|bluetooth|"
    r"igc|e1000|e1000e|r8169|nvme|virtio.*|vfio.*|kvm.*|ucode.*)$"
)

MAC_RE = re.compile(r"(?i)\b(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b")
SERVICES = (
    "NetworkManager.service",
    "bluetooth.service",
    "wpa_supplicant.service",
    "iwd.service",
)


def redact(text: str) -> str:
    return MAC_RE.sub("<redacted-mac>", text)


def truncate(text: str, limit: int = 300) -> str:
    text = redact(text.strip())
    return text if len(text) <= limit else text[: limit - 3] + "..."


class ProbeEnv:
    """Acceso de solo lectura a un root (host o fixture) y comandos allowlist."""

    def __init__(self, root: str | Path = "/", run_commands: bool = True, runner=None, timeout: float = 5.0):
        self.root = Path(root)
        self.run_commands = run_commands
        self.runner = runner
        self.timeout = timeout
        self.command_log: dict[str, dict] = {}
        self._cache: dict[tuple[str, ...], dict] = {}

    def _p(self, rel: str) -> Path:
        return self.root / rel.lstrip("/")

    def read_text(self, rel: str) -> str | None:
        try:
            return self._p(rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    def exists(self, rel: str) -> bool:
        return self._p(rel).exists()

    def lexists(self, rel: str) -> bool:
        return os.path.lexists(self._p(rel))

    def is_dir(self, rel: str) -> bool:
        return self._p(rel).is_dir()

    def is_file(self, rel: str) -> bool:
        return self._p(rel).is_file()

    def listdir(self, rel: str) -> list[str]:
        try:
            return sorted(os.listdir(self._p(rel)))
        except OSError:
            return []

    def iterdir(self, rel: str) -> list[Path]:
        base = self._p(rel)
        try:
            return sorted(base.iterdir())
        except OSError:
            return []

    def readlink(self, rel: str) -> str | None:
        try:
            return os.readlink(self._p(rel))
        except OSError:
            return None

    def link_basename(self, rel: str) -> str | None:
        target = self.readlink(rel)
        return Path(target).name if target else None

    def cmd(self, argv: list[str] | tuple[str, ...], timeout: float | None = None) -> dict:
        argv = tuple(argv)
        if not self._is_allowed(argv):
            raise ValueError(f"comando no permitido: {' '.join(argv)}")
        if argv in self._cache:
            return self._cache[argv]
        key = " ".join(argv)
        if not self.run_commands:
            result = {"available": False, "returncode": None, "stdout": "", "stderr": "", "error": "commands disabled"}
        elif self.runner is not None:
            raw = self.runner(list(argv))
            if raw is None:
                result = {"available": False, "returncode": 127, "stdout": "", "stderr": "not found", "error": "command not found"}
            else:
                rc, out, err = raw
                result = {
                    "available": rc != 127,
                    "returncode": rc,
                    "stdout": out or "",
                    "stderr": err or "",
                    "error": None if rc != 127 else "command not found",
                }
        else:
            exe = shutil.which(argv[0])
            if not exe:
                result = {"available": False, "returncode": 127, "stdout": "", "stderr": "", "error": "command not found"}
            else:
                env = os.environ.copy()
                env["LC_ALL"] = "C"
                env["LANG"] = "C"
                try:
                    proc = subprocess.run(
                        list(argv),
                        capture_output=True,
                        text=True,
                        timeout=timeout or self.timeout,
                        env=env,
                        check=False,
                    )
                    result = {
                        "available": True,
                        "returncode": proc.returncode,
                        "stdout": proc.stdout,
                        "stderr": proc.stderr,
                        "error": None,
                    }
                except subprocess.TimeoutExpired:
                    result = {"available": True, "returncode": None, "stdout": "", "stderr": "", "error": "timeout"}
                except OSError as exc:
                    result = {"available": False, "returncode": None, "stdout": "", "stderr": "", "error": f"os error: {exc.strerror or exc}"}
        self._cache[argv] = result
        self.command_log[key] = {
            "available": result["available"],
            "returncode": result["returncode"],
            "error": result["error"],
        }
        return result

    @staticmethod
    def _is_allowed(argv: tuple[str, ...]) -> bool:
        if not argv:
            return False
        if argv in ALLOWED_COMMANDS:
            return True
        # systemctl is-active/is-enabled y ethtool -i llevan un argumento final.
        if len(argv) == 3 and argv[:2] in {("systemctl", "is-active"), ("systemctl", "is-enabled")}:
            return True
        if len(argv) == 3 and argv[:2] == ("ethtool", "-i"):
            return True
        return False


def _read_first_line(text: str | None) -> str | None:
    if not text:
        return None
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return None


def collect_packages(env: ProbeEnv) -> dict:
    res = env.cmd(["pacman", "-Q"])
    if not res["available"]:
        return {"available": False, "total_installed": None, "relevant": {}, "error": res["error"]}
    if res["returncode"] != 0:
        detail = _read_first_line(res["stderr"]) or f"rc={res['returncode']}"
        return {"available": False, "total_installed": None, "relevant": {}, "error": truncate(detail)}
    relevant = {}
    total = 0
    for line in res["stdout"].splitlines():
        if not line.strip():
            continue
        parts = line.split(maxsplit=1)
        if not parts:
            continue
        total += 1
        if PACKAGE_RE.match(parts[0]):
            relevant[parts[0]] = parts[1].strip() if len(parts) > 1 else ""
    return {"available": True, "total_installed": total, "relevant": relevant, "error": None}


def collect_dmi(env: ProbeEnv) -> dict:
    fields = ("sys_vendor", "product_name", "board_name", "bios_vendor")
    out = {}
    for field in fields:
        value = None
        for base in ("sys/class/dmi/id", "sys/devices/virtual/dmi/id"):
            text = env.read_text(f"{base}/{field}")
            if text is not None and text.strip():
                value = text.strip()
                break
        out[field] = value
    return out


def parse_cpuinfo(text: str | None) -> dict:
    fields: dict[str, str] = {}
    if not text:
        return fields
    for line in text.splitlines():
        if not line.strip():
            break
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        if key not in fields:
            fields[key] = value.strip()
    return fields


def collect_virtualization(env: ProbeEnv, hypervisor_flag: bool, dmi: dict) -> dict:
    res = env.cmd(["systemd-detect-virt"])
    if res["available"] and res["stdout"].strip():
        value = (res["stdout"].strip().splitlines() or ["none"])[0].strip().lower()
        if value:
            return {"is_virtualized": value != "none", "type": value, "source": "systemd-detect-virt"}
    blob = " ".join(str(dmi.get(k) or "") for k in ("sys_vendor", "product_name", "board_name", "bios_vendor")).lower()
    heuristic = [
        ("qemu", "qemu/kvm"), ("kvm", "qemu/kvm"), ("vmware", "vmware"),
        ("virtualbox", "oracle"), ("innotek", "oracle"), ("microsoft", "microsoft"),
        ("hyper-v", "microsoft"), ("xen", "xen"), ("bochs", "bochs"),
        ("parallels", "parallels"), ("bhyve", "bhyve"),
    ]
    for token, name in heuristic:
        if token in blob:
            return {"is_virtualized": True, "type": name, "source": "dmi"}
    if hypervisor_flag:
        return {"is_virtualized": True, "type": "hypervisor-flag", "source": "cpuinfo-flags"}
    if dmi.get("sys_vendor") or dmi.get("product_name"):
        return {"is_virtualized": False, "type": "none", "source": "dmi-no-indicators"}
    return {"is_virtualized": None, "type": "unknown", "source": "unavailable"}


def collect_cpu(env: ProbeEnv, packages: dict, virtualization: dict) -> dict:
    cpuinfo = env.read_text("proc/cpuinfo")
    fields = parse_cpuinfo(cpuinfo)
    vendor_id = fields.get("vendor_id")
    flags = fields.get("flags", "").split()
    hypervisor_flag = "hypervisor" in flags
    sysfs_mc = env.read_text("sys/devices/system/cpu/cpu0/microcode/version")
    cpuinfo_mc = fields.get("microcode")
    sources = []
    revision = None
    if sysfs_mc and sysfs_mc.strip():
        revision = sysfs_mc.strip()
        sources.append("sysfs:/sys/devices/system/cpu/cpu0/microcode/version")
    if cpuinfo_mc and cpuinfo_mc.strip():
        sources.append("proc:/proc/cpuinfo")
        if revision is None:
            revision = cpuinfo_mc.strip()
    vendor = {"GenuineIntel": "Intel", "AuthenticAMD": "AMD"}.get(vendor_id or "", vendor_id)
    expected = UCODE_PACKAGES.get(vendor_id or "")
    installed = None
    if expected and packages.get("available"):
        installed = packages.get("relevant", {}).get(expected)
    fw_present = env.is_dir(UCODE_FW_DIRS[expected]) if expected else None
    early_present = env.exists(UCODE_EARLY[expected]) if expected else None
    virtualized = virtualization.get("is_virtualized")
    applicable = None if virtualized is None else not bool(virtualized)
    limitations = []
    if cpuinfo is None and not revision:
        status = "unavailable"
        microcode_status = "unavailable"
        limitations.append("No se pudo leer /proc/cpuinfo.")
    else:
        status = "detected"
        microcode_status = "detected" if revision else "pending"
        if not revision:
            limitations.append("Revisión de microcódigo no visible en /proc/cpuinfo ni sysfs.")
    if virtualized:
        limitations.append(
            "Invitado virtualizado: la revisión visible corresponde al host/CPU virtual; "
            "no aplica carga de microcódigo del invitado."
        )
    if revision:
        limitations.append(
            "Revisión de microcódigo observada; no se compara con la última versión del "
            "paquete/BIOS ni se valida que la actualización se haya aplicado."
        )
    if expected and packages.get("available") and installed is None:
        limitations.append(f"Paquete de microcódigo esperado no instalado: {expected}.")
    if expected and packages.get("available") and installed and fw_present is False:
        limitations.append(f"Paquete {expected} instalado pero falta {UCODE_FW_DIRS[expected]}.")
    if expected and fw_present and not installed and packages.get("available"):
        limitations.append(f"Firmware de microcódigo presente en {UCODE_FW_DIRS[expected]} sin paquete {expected} registrado.")
    evidence = []
    if cpuinfo is not None:
        evidence.append("proc:/proc/cpuinfo")
    if sysfs_mc and sysfs_mc.strip():
        evidence.append("sysfs:/sys/devices/system/cpu/cpu0/microcode/version")
    if packages.get("available"):
        evidence.append("pacman -Q")
    return {
        "id": "cpu:0",
        "vendor_id": vendor_id,
        "vendor": vendor,
        "device": fields.get("model name") or fields.get("Processor"),
        "family": fields.get("cpu family"),
        "model": fields.get("model"),
        "model_name": fields.get("model name") or fields.get("Processor"),
        "driver": None,
        "firmware": {
            "microcode_revision": revision,
            "microcode_sources": sources,
            "ucode_package": expected,
            "ucode_firmware_dir_present": fw_present,
            "ucode_early_image_present": early_present,
        },
        "packages": {expected: installed} if expected and installed else {},
        "evidence": evidence,
        "microcode_revision": revision,
        "microcode_sources": sources,
        "hypervisor_flag": hypervisor_flag,
        "ucode_expected_package": expected,
        "ucode_package_installed": installed,
        "ucode_firmware_present": fw_present,
        "ucode_early_image_present": early_present,
        "microcode_status": microcode_status,
        "microcode_applicable": applicable,
        "status": status,
        "limitations": limitations,
    }


def parse_lspci(text: str) -> dict[str, dict]:
    devices: dict[str, dict] = {}
    current = None
    main_re = re.compile(
        r"^(\S+)\s+(.*?)\s+\[([0-9a-fA-F]{4})\]:\s+(.*?)\s+\[([0-9a-fA-F]{4}):([0-9a-fA-F]{4})\](.*)$"
    )
    for line in text.splitlines():
        if line and not line[0].isspace():
            match = main_re.match(line.strip())
            if not match:
                current = None
                continue
            addr, class_name, class_code, desc, vendor, device, tail = match.groups()
            current = addr.lower()
            devices[current] = {
                "address": current,
                "class": f"0x{class_code.lower()}00",
                "class_base": class_code.lower(),
                "class_name": class_name.strip(),
                "vendor_id": f"0x{vendor.lower()}",
                "device_id": f"0x{device.lower()}",
                "description": desc.strip(),
                "driver": None,
                "module": None,
            }
        elif current and line.strip().startswith("Kernel driver in use:"):
            devices[current]["driver"] = line.split(":", 1)[1].strip()
        elif current and line.strip().startswith("Kernel modules:"):
            devices[current]["module"] = line.split(":", 1)[1].strip().split(",")[0].strip()
    return devices


def collect_pci(env: ProbeEnv) -> list[dict]:
    lspci_res = env.cmd(["lspci", "-Dnnk"])
    lspci = {}
    if lspci_res["available"] and lspci_res["returncode"] == 0:
        lspci = parse_lspci(lspci_res["stdout"])
    entries: dict[str, dict] = {}
    for child in env.iterdir("sys/bus/pci/devices"):
        rel = f"sys/bus/pci/devices/{child.name}"
        if not env.is_file(f"{rel}/vendor"):
            continue
        vendor = (env.read_text(f"{rel}/vendor") or "").strip().lower()
        device = (env.read_text(f"{rel}/device") or "").strip().lower()
        klass = (env.read_text(f"{rel}/class") or "").strip().lower()
        if not vendor.startswith("0x"):
            vendor = "0x" + vendor
        if not device.startswith("0x"):
            device = "0x" + device
        if not klass.startswith("0x"):
            klass = "0x" + klass
        driver = env.link_basename(f"{rel}/driver")
        module = env.link_basename(f"{rel}/driver/module") or driver
        info = lspci.get(child.name.lower(), {})
        entries[child.name.lower()] = {
            "address": child.name.lower(),
            "class": klass,
            "class_base": klass[2:6] if len(klass) >= 6 else "",
            "vendor_id": vendor,
            "device_id": device,
            "vendor_name": PCI_VENDORS.get(vendor, info.get("vendor_name") or vendor),
            "device_name": info.get("description") or None,
            "description": info.get("description") or info.get("class_name") or None,
            "class_name": info.get("class_name") or None,
            "subsystem_vendor_id": (env.read_text(f"{rel}/subsystem_vendor") or "").strip().lower() or None,
            "subsystem_device_id": (env.read_text(f"{rel}/subsystem_device") or "").strip().lower() or None,
            "driver": driver or info.get("driver"),
            "module": module or info.get("module"),
            "source": "sysfs+lspci" if info else "sysfs",
        }
    for addr, info in lspci.items():
        if addr in entries:
            continue
        entries[addr] = {
            "address": addr,
            "class": info["class"],
            "class_base": info["class_base"],
            "vendor_id": info["vendor_id"],
            "device_id": info["device_id"],
            "vendor_name": PCI_VENDORS.get(info["vendor_id"], info["vendor_id"]),
            "device_name": info.get("description"),
            "description": info.get("description"),
            "class_name": info.get("class_name"),
            "subsystem_vendor_id": None,
            "subsystem_device_id": None,
            "driver": info.get("driver"),
            "module": info.get("module"),
            "source": "lspci",
        }
    return [entries[key] for key in sorted(entries)]


def parse_lsusb(text: str) -> list[dict]:
    out = []
    regex = re.compile(r"^Bus (\d+) Device (\d+): ID ([0-9a-fA-F]{4}):([0-9a-fA-F]{4})\s*(.*)$")
    for line in text.splitlines():
        match = regex.match(line.strip())
        if not match:
            continue
        bus, dev, vendor, product, desc = match.groups()
        out.append({
            "id": f"bus{bus}-dev{dev}",
            "busnum": bus,
            "devnum": dev,
            "vendor_id": f"0x{vendor.lower()}",
            "product_id": f"0x{product.lower()}",
            "manufacturer": None,
            "product": None,
            "description": desc.strip() or None,
            "device_class": None,
            "bluetooth_candidate": "bluetooth" in desc.lower(),
            "driver": None,
            "module": None,
            "source": "lsusb",
        })
    return out


def collect_usb(env: ProbeEnv) -> list[dict]:
    lsusb_res = env.cmd(["lsusb"])
    lsusb = parse_lsusb(lsusb_res["stdout"]) if lsusb_res["available"] and lsusb_res["returncode"] == 0 else []
    by_bus_dev = {(d["busnum"], d["devnum"]): d for d in lsusb}
    by_vid_pid: dict[tuple[str, str], list[dict]] = {}
    for item in lsusb:
        by_vid_pid.setdefault((item["vendor_id"], item["product_id"]), []).append(item)
    entries = []
    for child in env.iterdir("sys/bus/usb/devices"):
        rel = f"sys/bus/usb/devices/{child.name}"
        if not env.is_file(f"{rel}/idVendor"):
            continue
        vendor = "0x" + (env.read_text(f"{rel}/idVendor") or "").strip().lower().removeprefix("0x")
        product = "0x" + (env.read_text(f"{rel}/idProduct") or "").strip().lower().removeprefix("0x")
        busnum = (env.read_text(f"{rel}/busnum") or "").strip() or None
        devnum = (env.read_text(f"{rel}/devnum") or "").strip() or None
        cls = (env.read_text(f"{rel}/bDeviceClass") or "").strip().lower()
        sub = (env.read_text(f"{rel}/bDeviceSubClass") or "").strip().lower()
        proto = (env.read_text(f"{rel}/bDeviceProtocol") or "").strip().lower()
        driver = env.link_basename(f"{rel}/driver")
        module = env.link_basename(f"{rel}/driver/module") or driver
        # En dispositivos compuestos (p. ej. Bluetooth USB) el driver útil está
        # en la interfaz, no en el nodo USB genérico "usb".
        if driver in (None, "usb"):
            for iface in env.iterdir(rel):
                if iface.name.startswith(child.name + ":"):
                    irel = f"sys/bus/usb/devices/{iface.name}"
                    iface_driver = env.link_basename(f"{irel}/driver")
                    if iface_driver:
                        driver = iface_driver
                        module = env.link_basename(f"{irel}/driver/module") or iface_driver
                        break
        matched = by_bus_dev.get((busnum, devnum)) if busnum and devnum else None
        if matched is None:
            candidates = by_vid_pid.get((vendor, product), [])
            matched = candidates[0] if candidates else None
        description = (matched or {}).get("description")
        manufacturer = (env.read_text(f"{rel}/manufacturer") or "").strip() or (matched or {}).get("manufacturer")
        product_name = (env.read_text(f"{rel}/product") or "").strip() or (matched or {}).get("product")
        if not description:
            description = " ".join(x for x in (manufacturer, product_name) if x) or None
        device_class = "/".join(x or "?" for x in (cls, sub, proto)) if cls else None
        bluetooth = (cls == "e0" and sub == "01" and proto == "01") or "bluetooth" in (description or "").lower()
        entries.append({
            "id": child.name,
            "busnum": busnum,
            "devnum": devnum,
            "vendor_id": vendor,
            "product_id": product,
            "manufacturer": manufacturer,
            "product": product_name,
            "description": description,
            "device_class": device_class,
            "bluetooth_candidate": bluetooth,
            "driver": driver,
            "module": module,
            "source": "sysfs+lsusb" if matched else "sysfs",
        })
    if not entries and lsusb:
        entries = lsusb
    return sorted(entries, key=lambda item: item["id"])


def collect_rfkill(env: ProbeEnv) -> list[dict]:
    out = []
    for child in env.iterdir("sys/class/rfkill"):
        if not re.match(r"^rfkill\d+$", child.name):
            continue
        rel = f"sys/class/rfkill/{child.name}"
        soft = (env.read_text(f"{rel}/soft") or "0").strip()
        hard = (env.read_text(f"{rel}/hard") or "0").strip()
        out.append({
            "index": int(child.name.removeprefix("rfkill")),
            "name": (env.read_text(f"{rel}/name") or "").strip() or None,
            "type": (env.read_text(f"{rel}/type") or "").strip() or None,
            "soft_blocked": soft not in ("0", "", None),
            "hard_blocked": hard not in ("0", "", None),
        })
    return sorted(out, key=lambda item: item["index"])


def _rfkill_match(rfkill: list[dict], kind: str, name: str | None) -> dict | None:
    for entry in rfkill:
        if entry.get("type") == kind and (name is None or entry.get("name") == name):
            return entry
    return None


def collect_modules(env: ProbeEnv) -> dict:
    text = env.read_text("proc/modules")
    loaded = []
    relevant = []
    if text is not None:
        for line in text.splitlines():
            parts = line.split()
            if len(parts) < 3:
                continue
            name, size, refcount = parts[0], parts[1], parts[2]
            state = parts[4] if len(parts) > 4 else ""
            loaded.append(name)
            if MODULE_RELEVANT_RE.match(name):
                version = (env.read_text(f"sys/module/{name}/version") or "").strip() or None
                srcversion = (env.read_text(f"sys/module/{name}/srcversion") or "").strip() or None
                relevant.append({
                    "name": name,
                    "size": int(size) if size.isdigit() else size,
                    "refcount": int(refcount) if refcount.isdigit() else refcount,
                    "state": state,
                    "version": version,
                    "srcversion": srcversion,
                })
    return {
        "loaded_count": len(loaded),
        "loaded": loaded,
        "relevant": relevant,
        "versions": {m["name"]: {"version": m["version"], "srcversion": m["srcversion"]} for m in relevant},
        "readable": text is not None,
    }


def firmware_info(env: ProbeEnv, driver: str | None, vendor_id: str | None, packages: dict) -> dict:
    hint = None
    pkg_names: tuple[str, ...] = ()
    if driver:
        driver_l = driver.lower()
        if driver_l in FIRMWARE_HINTS:
            hint, pkg_names = FIRMWARE_HINTS[driver_l]
        else:
            for prefix in sorted(FIRMWARE_PREFIX_HINTS, key=len, reverse=True):
                if driver_l.startswith(prefix):
                    hint, pkg_names = FIRMWARE_PREFIX_HINTS[prefix]
                    break
    if hint is None and driver and driver.lower() == "btusb" and vendor_id:
        v = vendor_id.lower().removeprefix("0x")
        if v in BT_USB_VENDOR_HINTS:
            hint, pkg_names = BT_USB_VENDOR_HINTS[v]
    installed = {}
    if packages.get("available"):
        for pkg in pkg_names:
            if pkg in packages.get("relevant", {}):
                installed[pkg] = packages["relevant"][pkg]
    return {
        "firmware_dir_hint": hint,
        "firmware_dir_present": env.is_dir(f"usr/lib/firmware/{hint}") if hint else None,
        "firmware_packages": installed,
    }


def collect_services(env: ProbeEnv) -> dict:
    out = {}
    for service in SERVICES:
        states = {}
        for action in ("active", "enabled"):
            res = env.cmd(["systemctl", f"is-{action}", service])
            if not res["available"]:
                states[action] = "unavailable"
            else:
                line = _read_first_line(res["stdout"])
                states[action] = line if line else ("unknown" if res["returncode"] is not None else "unavailable")
        out[service] = states
    return out


def _parse_nmcli_devices(text: str) -> dict[str, dict]:
    devices = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        fields = re.split(r"(?<!\\):", line)
        if len(fields) >= 3:
            devices[fields[0].replace("\\:", ":")] = {
                "type": fields[1],
                "state": fields[2],
            }
    return devices


def collect_wifi(env: ProbeEnv, pci: list[dict], rfkill: list[dict], packages: dict,
                 services: dict, ethtool_out: dict) -> dict:
    interfaces = []
    for child in env.iterdir("sys/class/net"):
        rel = f"sys/class/net/{child.name}"
        if not (env.is_dir(f"{rel}/wireless") or env.lexists(f"{rel}/phy80211")):
            continue
        driver = env.link_basename(f"{rel}/device/driver") or env.link_basename(f"{rel}/driver")
        module = env.link_basename(f"{rel}/device/driver/module") or env.link_basename(f"{rel}/driver/module") or driver
        phy = env.link_basename(f"{rel}/phy80211")
        operstate = (env.read_text(f"{rel}/operstate") or "").strip() or None
        device_link = env.readlink(f"{rel}/device")
        pci_address = None
        if device_link and re.match(r"^[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]$", Path(device_link).name):
            pci_address = Path(device_link).name
        rf = _rfkill_match(rfkill, "wlan", phy)
        eth = env.cmd(["ethtool", "-i", child.name])
        eth_info = {"available": eth["available"], "returncode": eth["returncode"], "error": None}
        firmware_version = None
        if eth["available"] and eth["returncode"] == 0:
            for line in eth["stdout"].splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                key = key.strip().lower().replace("-", "_").replace(" ", "_")
                if key in ("driver", "version", "firmware_version", "bus_info"):
                    eth_info[key] = value.strip() or None
                    if key == "firmware_version":
                        firmware_version = value.strip() or None
        elif eth["error"]:
            eth_info["error"] = eth["error"]
        elif eth["returncode"] not in (0, None):
            eth_info["error"] = truncate(eth["stderr"] or f"rc={eth['returncode']}")
        ethtool_out[child.name] = eth_info
        interfaces.append({
            "name": child.name,
            "driver": driver,
            "module": module,
            "phy": phy,
            "pci_address": pci_address,
            "operstate": operstate,
            "rfkill_soft_blocked": bool(rf["soft_blocked"]) if rf else None,
            "rfkill_hard_blocked": bool(rf["hard_blocked"]) if rf else None,
            "nm_state": None,
            "firmware_version": firmware_version,
        })
    devices = []
    for dev in pci:
        if dev.get("class_base") != "0280" and (dev.get("driver") or "") not in WIFI_DRIVERS:
            continue
        info = firmware_info(env, dev.get("driver"), dev.get("vendor_id"), packages)
        matching_ifaces = [i for i in interfaces if i.get("pci_address") == dev["address"]]
        rf_soft = matching_ifaces[0]["rfkill_soft_blocked"] if matching_ifaces else None
        rf_hard = matching_ifaces[0]["rfkill_hard_blocked"] if matching_ifaces else None
        devices.append({
            "address": dev["address"],
            "vendor_id": dev["vendor_id"],
            "device_id": dev["device_id"],
            "vendor_name": dev.get("vendor_name"),
            "device_name": dev.get("device_name"),
            "driver": dev.get("driver"),
            "module": dev.get("module"),
            "rfkill_soft_blocked": rf_soft,
            "rfkill_hard_blocked": rf_hard,
            **info,
        })
    nmcli_version = None
    general_status = None
    nm_devices = {}
    ver = env.cmd(["nmcli", "--version"])
    if ver["available"] and ver["returncode"] == 0:
        match = re.search(r"version\s+([0-9][0-9A-Za-z.+~:-]*)", ver["stdout"], re.I)
        nmcli_version = match.group(1) if match else _read_first_line(ver["stdout"])
    gen = env.cmd(["nmcli", "-t", "general", "status"])
    if gen["available"] and gen["returncode"] == 0:
        general_status = _read_first_line(gen["stdout"])
    dev_res = env.cmd(["nmcli", "-t", "device", "status"])
    if dev_res["available"] and dev_res["returncode"] == 0:
        nm_devices = _parse_nmcli_devices(dev_res["stdout"])
    for iface in interfaces:
        if iface["name"] in nm_devices:
            iface["nm_state"] = nm_devices[iface["name"]]["state"]
    if interfaces or devices:
        status = "detected" if (interfaces or any(d.get("driver") for d in devices)) else "pending"
    else:
        status = "unavailable"
    return {
        "status": status,
        "interfaces": interfaces,
        "devices": devices,
        "networkmanager": {
            "package": packages.get("relevant", {}).get("networkmanager"),
            "service": services.get("NetworkManager.service"),
            "nmcli_version": nmcli_version,
            "general_status": general_status,
            "devices": nm_devices,
        },
        "wpa_supplicant": {
            "package": packages.get("relevant", {}).get("wpa_supplicant"),
            "service": services.get("wpa_supplicant.service"),
        },
        "iwd": {
            "package": packages.get("relevant", {}).get("iwd"),
            "service": services.get("iwd.service"),
        },
    }


def parse_bluetoothctl_show(text: str) -> dict:
    wanted = {
        "Manufacturer", "Version", "Name", "Alias", "Class", "Powered",
        "PowerState", "Discoverable", "Pairable",
    }
    out: dict[str, str | None] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        if key in wanted:
            # Name/Alias suelen contener el hostname o un alias local.
            out[key] = "<redacted>" if key in ("Name", "Alias") and value.strip() else value.strip()
    return out


def collect_bluetooth(env: ProbeEnv, usb: list[dict], rfkill: list[dict], packages: dict,
                      services: dict) -> dict:
    controllers = []
    for child in env.iterdir("sys/class/bluetooth"):
        if not re.match(r"^hci\d+$", child.name):
            continue
        rel = f"sys/class/bluetooth/{child.name}"
        target = env.readlink(f"{rel}/device") or ""
        interface = Path(target).name if target else None
        driver = None
        module = None
        if interface and ":" in interface:
            driver = env.link_basename(f"sys/bus/usb/devices/{interface}/driver")
            module = env.link_basename(f"sys/bus/usb/devices/{interface}/driver/module") or driver
        if driver is None:
            driver = env.link_basename(f"{rel}/device/driver")
            module = env.link_basename(f"{rel}/device/driver/module") or driver
        rf = _rfkill_match(rfkill, "bluetooth", child.name)
        controllers.append({
            "name": child.name,
            "interface": interface,
            "driver": driver,
            "module": module,
            "rfkill_soft_blocked": bool(rf["soft_blocked"]) if rf else None,
            "rfkill_hard_blocked": bool(rf["hard_blocked"]) if rf else None,
        })
    usb_devices = []
    for item in usb:
        if not item.get("bluetooth_candidate"):
            continue
        info = firmware_info(env, item.get("driver"), item.get("vendor_id"), packages)
        if info["firmware_dir_hint"] is None:
            v = (item.get("vendor_id") or "").lower().removeprefix("0x")
            if v in BT_USB_VENDOR_HINTS:
                hint, pkg_names = BT_USB_VENDOR_HINTS[v]
                installed = {}
                if packages.get("available"):
                    for pkg in pkg_names:
                        if pkg in packages.get("relevant", {}):
                            installed[pkg] = packages["relevant"][pkg]
                info = {
                    "firmware_dir_hint": hint,
                    "firmware_dir_present": env.is_dir(f"usr/lib/firmware/{hint}"),
                    "firmware_packages": installed,
                }
        usb_devices.append({
            "id": item["id"],
            "vendor_id": item["vendor_id"],
            "product_id": item["product_id"],
            "description": item.get("description"),
            "driver": item.get("driver"),
            "module": item.get("module"),
            **info,
        })
    bluez_version = env.cmd(["bluetoothctl", "--version"])
    btctl_version = None
    if bluez_version["available"] and bluez_version["returncode"] == 0:
        match = re.search(r"([0-9]+(?:\.[0-9]+)+)", bluez_version["stdout"])
        btctl_version = match.group(1) if match else _read_first_line(bluez_version["stdout"])
    service = services.get("bluetooth.service")
    show_info = None
    show_error = None
    service_active = (service or {}).get("active") == "active"
    if controllers or service_active:
        show = env.cmd(["bluetoothctl", "show"])
        if show["available"] and show["returncode"] == 0:
            show_info = parse_bluetoothctl_show(show["stdout"])
        elif not show["available"]:
            show_error = show["error"]
        else:
            show_error = truncate(_read_first_line(show["stderr"]) or _read_first_line(show["stdout"]) or f"rc={show['returncode']}")
    else:
        show_error = "sin controlador o servicio Bluetooth inactivo"
    if controllers or usb_devices:
        if controllers and service_active:
            status = "detected"
        else:
            status = "pending"
    else:
        status = "unavailable"
    return {
        "status": status,
        "controllers": controllers,
        "usb_devices": usb_devices,
        "bluez": {
            "package": packages.get("relevant", {}).get("bluez"),
            "bluez_utils_package": packages.get("relevant", {}).get("bluez-utils"),
            "bluetoothctl_version": btctl_version,
            "controller_show": show_info,
            "controller_show_error": show_error,
        },
        "service": service,
    }


def parse_vulkaninfo_summary(text: str) -> dict:
    instance_version = None
    match = re.search(r"Vulkan Instance Version:\s*(\S+)", text)
    if match:
        instance_version = match.group(1)
    devices = []
    current = None
    for line in text.splitlines():
        gpu_match = re.match(r"^\s*GPU(\d+):\s*$", line)
        if gpu_match:
            current = {"gpu_index": int(gpu_match.group(1))}
            devices.append(current)
            continue
        if current is None:
            continue
        kv = re.match(r"^\s+([A-Za-z][A-Za-z0-9]*)\s*=\s*(.*?)\s*$", line)
        if kv:
            raw_key = re.sub(r"ID$", "Id", kv.group(1))
            key = re.sub(r"(?<!^)(?=[A-Z])", "_", raw_key).lower()
            value = kv.group(2)
            current[key] = value
        elif line.strip() and not line.startswith(("\t", " ")):
            current = None
    normalized = []
    for dev in devices:
        vendor = (dev.get("vendor_id") or "").lower()
        device = (dev.get("device_id") or "").lower()
        if vendor and not vendor.startswith("0x"):
            vendor = "0x" + vendor
        if device and not device.startswith("0x"):
            device = "0x" + device
        normalized.append({
            "gpu_index": dev.get("gpu_index"),
            "device_name": dev.get("device_name"),
            "vendor_id": vendor or None,
            "device_id": device or None,
            "driver_name": dev.get("driver_name"),
            "driver_info": dev.get("driver_info"),
            "driver_id": dev.get("driver_id"),
            "api_version": dev.get("api_version"),
            "driver_version": dev.get("driver_version"),
            "device_type": dev.get("device_type"),
            "matched_pci_device": None,
        })
    return {"instance_version": instance_version, "devices": normalized}


def collect_gpu(env: ProbeEnv, pci: list[dict], packages: dict) -> dict:
    devices = []
    for dev in pci:
        if dev.get("class_base") not in ("0300", "0302", "0380"):
            continue
        info = firmware_info(env, dev.get("driver"), dev.get("vendor_id"), packages)
        devices.append({
            "address": dev["address"],
            "vendor_id": dev["vendor_id"],
            "device_id": dev["device_id"],
            "vendor": dev.get("vendor_name"),
            "device_name": dev.get("device_name"),
            "driver": dev.get("driver"),
            "module": dev.get("module"),
            "status": "detected" if dev.get("driver") else "pending",
            **info,
        })
    res = env.cmd(["vulkaninfo", "--summary"], timeout=15)
    vulkan = {"available": False, "instance_version": None, "devices": [], "error": None}
    if res["available"]:
        parsed = parse_vulkaninfo_summary((res["stdout"] or "") + "\n" + (res["stderr"] or ""))
        if parsed["devices"]:
            vulkan["available"] = True
            vulkan["instance_version"] = parsed["instance_version"]
            for item in parsed["devices"]:
                for gpu in devices:
                    if item["vendor_id"] == gpu["vendor_id"] and item["device_id"] == gpu["device_id"]:
                        item["matched_pci_device"] = gpu["address"]
                        break
            vulkan["devices"] = parsed["devices"]
        if res["returncode"] != 0 and not parsed["devices"]:
            vulkan["error"] = truncate(_read_first_line(res["stderr"]) or f"rc={res['returncode']}")
    else:
        vulkan["error"] = res["error"]
    return {"devices": devices, "vulkan": vulkan}


def collect_firmware(env: ProbeEnv, ethtool_out: dict) -> dict:
    dmesg = env.cmd(["dmesg"])
    reports = []
    dmesg_status = {"available": False, "error": None}
    if dmesg["available"] and dmesg["returncode"] == 0:
        dmesg_status["available"] = True
        keywords = re.compile(
            r"(firmware|microcode|iwlwifi|amdgpu|btusb|btintel|rtl_bt|rtw|ath1\d|brcm|mt76|nouveau|nvidia|i915|\bxe\b)",
            re.I,
        )
        event_re = re.compile(r"(firmware|microcode|loaded|loading|failed|error|timeout|not found|cannot|ucode)", re.I)
        for line in dmesg["stdout"].splitlines():
            if keywords.search(line) and event_re.search(line):
                severity = "error" if re.search(r"(fail|error|timeout|not found|cannot|denied)", line, re.I) else "info"
                hint = None
                for token in ("iwlwifi", "amdgpu", "btusb", "btintel", "rtl_bt", "rtw", "ath", "brcm", "mt76", "nouveau", "nvidia", "i915", "xe"):
                    if token in line.lower():
                        hint = token
                        break
                reports.append({"source": "dmesg", "line": truncate(line), "severity": severity, "device_hint": hint})
                if len(reports) >= 200:
                    break
    elif dmesg["available"]:
        dmesg_status["error"] = truncate(_read_first_line(dmesg["stderr"]) or f"rc={dmesg['returncode']}")
    else:
        dmesg_status["error"] = dmesg["error"]
    debug_text = None
    debug_status = "unavailable: absent"
    debug_rel = "sys/kernel/debug/dri/0/amdgpu_firmware_info"
    if env.exists(debug_rel):
        debug_text = env.read_text(debug_rel)
        if debug_text is None:
            debug_status = "unavailable: unreadable (permisos)"
        else:
            debug_status = "readable"
    loaded_visible = bool(reports) or any(v.get("firmware_version") for v in ethtool_out.values()) or bool(debug_text)
    loaded_verified = (
        any(v.get("firmware_version") for v in ethtool_out.values())
        or bool(debug_text)
        or any(
            r["severity"] == "info" and "firmware" in r["line"].lower()
            and re.search(r"(load|version|ucode)", r["line"], re.I)
            for r in reports
        )
    )
    limitations = []
    if not dmesg_status["available"]:
        limitations.append(f"dmesg no legible ({dmesg_status['error'] or 'no disponible'}); firmware cargado no verificable por esa vía.")
    if debug_status.startswith("unavailable"):
        limitations.append("debugfs amdgpu_firmware_info no disponible (ausente o sin permisos); no se afirma versión de firmware GPU.")
    if not loaded_visible:
        limitations.append("Sin evidencia legible de firmware cargado; paquetes/directorios de firmware no prueban carga ni funcionamiento.")
    return {
        "loaded_visible": loaded_visible,
        "loaded_verified": loaded_verified,
        "reports": reports,
        "ethtool": ethtool_out,
        "debugfs": {"amdgpu_firmware_info": debug_text[:4000] if debug_text else debug_status},
        "dmesg": dmesg_status,
        "limitations": limitations,
    }


BT_VENDOR_NAMES = {
    "0x8087": "Intel",
    "0x0bda": "Realtek",
    "0x0e8d": "MediaTek",
    "0x0a5c": "Broadcom",
}


def _enrich_report_items(pci: list[dict], usb: list[dict], wifi: dict, bluetooth: dict,
                         gpu: dict, firmware: dict) -> None:
    """Añade el contrato común por ítem (id/vendor/device/driver/firmware/packages/status/evidence/limitations)."""
    pci_source = {d["address"]: d.get("source", "") for d in pci}
    gpu_by_addr = {d["address"]: d for d in gpu["devices"]}
    wifi_by_addr = {d["address"]: d for d in wifi["devices"]}
    vulkan_pci = {v.get("matched_pci_device") for v in gpu["vulkan"]["devices"] if v.get("matched_pci_device")}

    def _dmesg_loaded(hints: tuple[str, ...]) -> bool | None:
        found = any(
            r.get("severity") == "info" and r.get("device_hint") in hints
            for r in firmware.get("reports", [])
        )
        return True if found else None

    for dev in gpu["devices"]:
        addr = dev["address"]
        dev.update({
            "id": f"gpu:{addr}",
            "vendor": dev.get("vendor") or dev.get("vendor_id"),
            "device": dev.get("device_name") or dev.get("device_id"),
            "firmware": {
                "hint": dev.get("firmware_dir_hint"),
                "directory_present": dev.get("firmware_dir_present"),
                "loaded_visible": _dmesg_loaded(("amdgpu", "radeon", "nouveau", "nvidia", "i915", "xe")),
            },
            "packages": dev.get("firmware_packages", {}),
            "evidence": [f"sysfs:/sys/bus/pci/devices/{addr}"]
            + (["lspci -Dnnk"] if "lspci" in pci_source.get(addr, "") else [])
            + (["vulkaninfo --summary"] if addr in vulkan_pci else []),
            "limitations": [] if dev.get("driver") else ["Sin driver vinculado en sysfs"],
        })
    for item in gpu["vulkan"]["devices"]:
        item.update({
            "id": f"vulkan:GPU{item.get('gpu_index')}",
            "vendor": item.get("vendor_id"),
            "device": item.get("device_name"),
            "driver": item.get("driver_name"),
            "firmware": {"loaded_visible": None},
            "packages": {},
            "status": "detected",
            "evidence": ["vulkaninfo --summary"],
            "limitations": ["Enumeración Vulkan; no valida render ni cómputo"],
        })
    for dev in wifi["devices"]:
        addr = dev["address"]
        matching = [i for i in wifi["interfaces"] if i.get("pci_address") == addr]
        fw_version = next((i.get("firmware_version") for i in matching if i.get("firmware_version")), None)
        blocked = any(i.get("rfkill_soft_blocked") or i.get("rfkill_hard_blocked") for i in matching)
        dev.update({
            "id": f"wifi:{addr}",
            "vendor": dev.get("vendor_name") or dev.get("vendor_id"),
            "device": dev.get("device_name") or dev.get("device_id"),
            "firmware": {
                "hint": dev.get("firmware_dir_hint"),
                "directory_present": dev.get("firmware_dir_present"),
                "version": fw_version,
                "loaded_visible": True if fw_version else _dmesg_loaded(("iwlwifi", "ath", "rtw", "brcm", "mt76")),
            },
            "packages": dev.get("firmware_packages", {}),
            "status": "detected" if dev.get("driver") else "pending",
            "evidence": [f"sysfs:/sys/bus/pci/devices/{addr}"]
            + (["lspci -Dnnk"] if "lspci" in pci_source.get(addr, "") else [])
            + ([f"ethtool -i {matching[0]['name']}"] if matching and fw_version else []),
            "limitations": ["Bloqueada por rfkill (no se desbloquea ni se prueba asociación)"] if blocked else [],
        })
    for iface in wifi["interfaces"]:
        dev = wifi_by_addr.get(iface.get("pci_address"))
        blocked = iface.get("rfkill_soft_blocked") or iface.get("rfkill_hard_blocked")
        iface.update({
            "id": f"wifi:iface:{iface['name']}",
            "vendor": dev.get("vendor_name") if dev else None,
            "device": iface["name"],
            "firmware": {
                "hint": dev.get("firmware_dir_hint") if dev else None,
                "directory_present": dev.get("firmware_dir_present") if dev else None,
                "version": iface.get("firmware_version"),
                "loaded_visible": True if iface.get("firmware_version") else None,
            },
            "packages": dev.get("firmware_packages", {}) if dev else {},
            "status": "detected" if iface.get("driver") else "pending",
            "evidence": [f"sysfs:/sys/class/net/{iface['name']}"]
            + ([f"ethtool -i {iface['name']}"] if iface.get("firmware_version") else []),
            "limitations": ["Bloqueada por rfkill (no se desbloquea ni se prueba asociación)"] if blocked else [],
        })
    usb_bt = {u["id"]: u for u in bluetooth["usb_devices"]}
    for dev in bluetooth["usb_devices"]:
        dev.update({
            "id": f"bluetooth:usb:{dev['id']}" if not str(dev["id"]).startswith("bluetooth:") else dev["id"],
            "sysfs_id": dev["id"] if not str(dev["id"]).startswith("bluetooth:") else dev.get("sysfs_id"),
            "vendor": BT_VENDOR_NAMES.get(dev.get("vendor_id")) or dev.get("vendor_id"),
            "device": dev.get("description") or dev.get("product_id"),
            "firmware": {
                "hint": dev.get("firmware_dir_hint"),
                "directory_present": dev.get("firmware_dir_present"),
                "loaded_visible": _dmesg_loaded(("btusb", "btintel", "rtl_bt", "btbcm", "btmtk")),
            },
            "packages": dev.get("firmware_packages", {}),
            "status": "detected" if dev.get("driver") else "pending",
            "evidence": [f"sysfs:/sys/bus/usb/devices/{dev.get('sysfs_id') or dev['id']}"],
            "limitations": ["Emparejamiento/A2DP no validado"],
        })
    for ctl in bluetooth["controllers"]:
        interface = ctl.get("interface") or ""
        match = usb_bt.get(interface.split(":")[0])
        ctl.update({
            "id": f"bluetooth:{ctl['name']}",
            "vendor": BT_VENDOR_NAMES.get(match.get("vendor_id")) if match else None,
            "device": ctl["name"],
            "firmware": {
                "hint": match.get("firmware_dir_hint") if match else None,
                "directory_present": match.get("firmware_dir_present") if match else None,
                "loaded_visible": _dmesg_loaded(("btusb", "btintel", "rtl_bt", "btbcm", "btmtk")),
            },
            "packages": match.get("firmware_packages", {}) if match else {},
            "status": "detected" if ctl.get("driver") else "pending",
            "evidence": [f"sysfs:/sys/class/bluetooth/{ctl['name']}", "systemctl is-active bluetooth.service"]
            + (["bluetoothctl show"] if bluetooth["bluez"].get("controller_show") else []),
            "limitations": ["Emparejamiento/A2DP no validado"],
        })
    for dev in pci:
        addr = dev["address"]
        special = gpu_by_addr.get(addr) or wifi_by_addr.get(addr)
        dev.update({
            "id": f"pci:{addr}",
            "vendor": dev.get("vendor_name") or dev.get("vendor_id"),
            "device": dev.get("device_name") or dev.get("class_name") or dev.get("device_id"),
            "firmware": dict(special["firmware"]) if special else {"hint": None, "directory_present": None, "loaded_visible": None},
            "packages": dict(special.get("packages", {})) if special else {},
            "status": special["status"] if special else "detected",
            "evidence": [f"sysfs:/sys/bus/pci/devices/{addr}"]
            + (["lspci -Dnnk"] if "lspci" in dev.get("source", "") else []),
            "limitations": [] if dev.get("driver") else ["Sin driver vinculado en sysfs"],
        })
    for item in usb:
        bt = next((u for u in bluetooth["usb_devices"] if u.get("sysfs_id") == item["id"]), None)
        item.update({
            "vendor": item.get("manufacturer") or item.get("vendor_id"),
            "device": item.get("description") or item.get("product") or item.get("product_id"),
            "firmware": dict(bt["firmware"]) if bt else {"hint": None, "directory_present": None, "loaded_visible": None},
            "packages": dict(bt.get("packages", {})) if bt else {},
            "status": "detected" if item.get("driver") else "pending",
            "evidence": [f"sysfs:/sys/bus/usb/devices/{item['id']}"]
            + (["lsusb"] if "lsusb" in item.get("source", "") else []),
            "limitations": [] if item.get("driver") else ["Sin driver vinculado en sysfs"],
        })


def collect(env: ProbeEnv | None = None) -> dict:
    env = env or ProbeEnv()
    packages = collect_packages(env)
    dmi = collect_dmi(env)
    cpuinfo = env.read_text("proc/cpuinfo")
    cpu_fields = parse_cpuinfo(cpuinfo)
    hypervisor_flag = "hypervisor" in cpu_fields.get("flags", "").split()
    virtualization = collect_virtualization(env, hypervisor_flag, dmi)
    cpu = collect_cpu(env, packages, virtualization)
    modules = collect_modules(env)
    pci = collect_pci(env)
    usb = collect_usb(env)
    rfkill = collect_rfkill(env)
    services = collect_services(env)
    ethtool_out: dict = {}
    wifi = collect_wifi(env, pci, rfkill, packages, services, ethtool_out)
    bluetooth = collect_bluetooth(env, usb, rfkill, packages, services)
    gpu = collect_gpu(env, pci, packages)
    firmware = collect_firmware(env, ethtool_out)
    modules["bound"] = {
        "pci": {d["address"]: d["driver"] for d in pci if d.get("driver")},
        "usb": {u["id"]: u["driver"] for u in usb if u.get("driver")},
    }
    kernel = (env.read_text("proc/sys/kernel/osrelease") or "").strip() or platform.release()
    hostname = (env.read_text("etc/hostname") or "").strip() or None
    os_release = {}
    os_text = env.read_text("etc/os-release") or env.read_text("usr/lib/os-release") or ""
    for line in os_text.splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            os_release[key.strip()] = value.strip().strip('"').strip("'")
    limitations = [
        "Sonda solo lectura: detected/pending describe observación de hardware/atributos; "
        "no implican funcionamiento (asociación Wi-Fi, emparejamiento Bluetooth, render/cómputo GPU, actualización de microcódigo)."
    ]
    if virtualization.get("is_virtualized"):
        limitations.append(
            f"Entorno virtualizado ({virtualization.get('type')}, fuente {virtualization.get('source')}): "
            "hardware físico, firmware y microcódigo del host no verificables desde el invitado."
        )
    if virtualization.get("is_virtualized") is None:
        limitations.append("Virtualización no determinable (sin systemd-detect-virt, DMI ni flag hypervisor).")
    if not env.run_commands:
        limitations.append("Ejecución de comandos externos deshabilitada (--no-commands).")
    else:
        missing_bins = []
        for key, meta in env.command_log.items():
            if meta.get("error") == "command not found":
                binary = key.split(" ", 1)[0]
                if binary not in missing_bins:
                    missing_bins.append(binary)
        if missing_bins:
            limitations.append("Comandos no disponibles: " + ", ".join(sorted(missing_bins)) + " (se continúa con sysfs/proc).")
    if cpuinfo is None:
        limitations.append("CPU no legible (/proc/cpuinfo ausente).")
    if not modules.get("readable"):
        limitations.append("Módulos kernel no legibles (/proc/modules ausente).")
    if not env.is_dir("sys/bus/pci/devices") and not (env.command_log.get("lspci -Dnnk", {}).get("available")):
        limitations.append("PCI no enumerable (sysfs PCI y lspci no disponibles).")
    if not env.is_dir("sys/bus/usb/devices") and not (env.command_log.get("lsusb", {}).get("available")):
        limitations.append("USB no enumerable (sysfs USB y lsusb no disponibles).")
    if wifi["status"] == "unavailable":
        limitations.append("No se detectó interfaz ni dispositivo Wi-Fi.")
    for iface in wifi["interfaces"]:
        if iface.get("rfkill_soft_blocked") or iface.get("rfkill_hard_blocked"):
            limitations.append(
                f"Wi-Fi {iface['name']} bloqueada por rfkill "
                f"(soft={iface.get('rfkill_soft_blocked')}, hard={iface.get('rfkill_hard_blocked')}); "
                "no se desbloquea ni se prueba asociación."
            )
    if bluetooth["status"] == "unavailable":
        limitations.append("No se detectó controlador Bluetooth.")
    if bluetooth["controllers"] and bluetooth["status"] == "pending":
        limitations.append("Controlador Bluetooth presente pero servicio bluetooth.service no activo; no se inicia ni se valida.")
    if not gpu["devices"]:
        limitations.append("No se detectaron GPU en sysfs PCI/lspci.")
    if gpu["vulkan"]["available"]:
        limitations.append("Vulkan enumerado por vulkaninfo; no se prueba render ni cómputo.")
    else:
        limitations.append("Vulkan no enumerado (vulkaninfo no disponible o sin dispositivos).")
    if not firmware["loaded_visible"]:
        limitations.append("Firmware cargado no visible; firmware instalado no implica carga ni funcionamiento.")
    if rfkill:
        blocked = [r for r in rfkill if r["soft_blocked"] or r["hard_blocked"]]
        if blocked:
            limitations.append(
                "rfkill bloqueado: " + ", ".join(
                    f"{r['type']}:{r['name']}(soft={r['soft_blocked']},hard={r['hard_blocked']})" for r in blocked
                )
            )
    _enrich_report_items(pci, usb, wifi, bluetooth, gpu, firmware)
    if virtualization.get("is_virtualized") is True:
        hardware_origin = "virtual"
    elif virtualization.get("is_virtualized") is False:
        hardware_origin = "physical"
    else:
        hardware_origin = "unknown"
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL_NAME,
        "hardware_origin": hardware_origin,
        "system": {
            "kernel": kernel,
            "arch": platform.machine(),
            "hostname": "<redacted>" if hostname else None,
            "os": {
                "id": os_release.get("ID"),
                "name": os_release.get("NAME"),
                "pretty_name": os_release.get("PRETTY_NAME"),
                "version_id": os_release.get("VERSION_ID"),
            },
            "dmi": dmi,
            "virtualization": virtualization,
        },
        "cpu": cpu,
        "pci": pci,
        "usb": usb,
        "kernel_modules": modules,
        "firmware": firmware,
        "wifi": wifi,
        "bluetooth": bluetooth,
        "rfkill": rfkill,
        "gpu": gpu,
        "services": services,
        "packages": packages,
        "commands": env.command_log,
        "limitations": limitations,
        "redaction": "MACs redactadas en textos libres; Name/Alias de BlueZ y system.hostname redactados",
    }


def format_human(report: dict) -> str:
    lines = ["hardware-probe — diagnóstico solo lectura (detected no implica funcionamiento)"]
    system = report["system"]
    os_info = system["os"]
    virt = system["virtualization"]
    lines.append(f"Sistema: {os_info.get('pretty_name') or os_info.get('name') or 'desconocido'} | kernel {system.get('kernel')} | arch {system.get('arch')}")
    dmi = system["dmi"]
    if any(dmi.values()):
        lines.append("DMI: " + " / ".join(str(v) for v in (dmi.get("sys_vendor"), dmi.get("product_name"), dmi.get("board_name"), dmi.get("bios_vendor")) if v))
    lines.append(f"Virtualización: {virt.get('type')} (is_virtualized={virt.get('is_virtualized')}, origen={report.get('hardware_origin')}, fuente={virt.get('source')})")
    cpu = report["cpu"]
    lines.append(
        f"CPU: {cpu.get('model_name') or 'desconocida'} | vendor={cpu.get('vendor_id')} ({cpu.get('vendor')}) "
        f"family={cpu.get('family')} model={cpu.get('model')} | microcode={cpu.get('microcode_revision')} "
        f"[{cpu.get('microcode_status')}]"
    )
    lines.append(
        f"  microcódigo: paquete esperado={cpu.get('ucode_expected_package')} instalado={cpu.get('ucode_package_installed')} "
        f"firmware_presente={cpu.get('ucode_firmware_present')} early_img={cpu.get('ucode_early_image_present')} "
        f"aplicable={cpu.get('microcode_applicable')}"
    )
    gpu = report["gpu"]
    lines.append("GPU:")
    if gpu["devices"]:
        for dev in gpu["devices"]:
            lines.append(
                f"  - {dev['address']} {dev.get('vendor')} {dev['vendor_id']}:{dev['device_id']} "
                f"{dev.get('device_name') or ''} driver={dev.get('driver') or 'sin driver'} "
                f"status={dev.get('status')} firmware_dir={dev.get('firmware_dir_hint')} "
                f"({dev.get('firmware_dir_present')}) paquetes={dev.get('firmware_packages')}"
            )
    else:
        lines.append("  - ninguna detectada")
    vulkan = gpu["vulkan"]
    lines.append(f"Vulkan: available={vulkan.get('available')} instance={vulkan.get('instance_version')} error={vulkan.get('error')}")
    for dev in vulkan.get("devices", []):
        lines.append(
            f"  - GPU{dev.get('gpu_index')}: {dev.get('device_name')} vendor={dev.get('vendor_id')} "
            f"device={dev.get('device_id')} driver={dev.get('driver_name')} info={dev.get('driver_info')} "
            f"pci={dev.get('matched_pci_device')}"
        )
    wifi = report["wifi"]
    lines.append(f"Wi-Fi [{wifi['status']}]:")
    for iface in wifi["interfaces"]:
        lines.append(
            f"  - iface {iface['name']}: driver={iface.get('driver')} phy={iface.get('phy')} "
            f"operstate={iface.get('operstate')} nm_state={iface.get('nm_state')} "
            f"rfkill_soft={iface.get('rfkill_soft_blocked')} rfkill_hard={iface.get('rfkill_hard_blocked')} "
            f"firmware={iface.get('firmware_version')}"
        )
    for dev in wifi["devices"]:
        lines.append(
            f"  - pci {dev['address']} {dev.get('vendor_name')} {dev['vendor_id']}:{dev['device_id']} "
            f"{dev.get('device_name') or ''} driver={dev.get('driver')} firmware_dir={dev.get('firmware_dir_hint')} "
            f"({dev.get('firmware_dir_present')}) paquetes={dev.get('firmware_packages')}"
        )
    nm = wifi["networkmanager"]
    lines.append(
        f"  NetworkManager: paquete={nm.get('package')} service={nm.get('service')} "
        f"nmcli={nm.get('nmcli_version')} general={nm.get('general_status')}"
    )
    lines.append(f"  wpa_supplicant: paquete={wifi['wpa_supplicant'].get('package')} service={wifi['wpa_supplicant'].get('service')}")
    bt = report["bluetooth"]
    lines.append(f"Bluetooth [{bt['status']}]:")
    for ctl in bt["controllers"]:
        lines.append(
            f"  - {ctl['name']} interface={ctl.get('interface')} driver={ctl.get('driver')} "
            f"rfkill_soft={ctl.get('rfkill_soft_blocked')} rfkill_hard={ctl.get('rfkill_hard_blocked')}"
        )
    for dev in bt["usb_devices"]:
        lines.append(
            f"  - usb {dev['id']} {dev.get('vendor_id')}:{dev.get('product_id')} {dev.get('description')} "
            f"driver={dev.get('driver')} firmware_dir={dev.get('firmware_dir_hint')} "
            f"({dev.get('firmware_dir_present')}) paquetes={dev.get('firmware_packages')}"
        )
    bluez = bt["bluez"]
    show = bluez.get("controller_show") or {}
    lines.append(
        f"  BlueZ: paquete={bluez.get('package')} bluetoothctl={bluez.get('bluetoothctl_version')} "
        f"service={bt.get('service')} Powered={show.get('Powered')} PowerState={show.get('PowerState')} "
        f"error={bluez.get('controller_show_error')}"
    )
    lines.append("rfkill:")
    for entry in report["rfkill"]:
        lines.append(
            f"  - {entry['index']}: {entry['type']}:{entry['name']} soft_blocked={entry['soft_blocked']} hard_blocked={entry['hard_blocked']}"
        )
    if not report["rfkill"]:
        lines.append("  - sin entradas")
    lines.append("Servicios:")
    for name, state in report["services"].items():
        lines.append(f"  - {name}: active={state.get('active')} enabled={state.get('enabled')}")
    fw = report["firmware"]
    lines.append(f"Firmware visible: loaded_visible={fw['loaded_visible']} loaded_verified={fw['loaded_verified']} dmesg={fw['dmesg']}")
    for name, info in fw["ethtool"].items():
        lines.append(f"  - ethtool {name}: driver={info.get('driver')} firmware_version={info.get('firmware_version')} error={info.get('error')}")
    for item in fw["reports"][:12]:
        lines.append(f"  - dmesg[{item['severity']}] {item['line']}")
    modules = report["kernel_modules"]
    lines.append(f"Módulos kernel: {modules['loaded_count']} cargados; relevantes:")
    for mod in modules["relevant"]:
        lines.append(f"  - {mod['name']} version={mod.get('version')} refcount={mod.get('refcount')}")
    pkgs = report["packages"]
    lines.append(f"Paquetes relevantes (pacman disponible={pkgs['available']}, total={pkgs.get('total_installed')}):")
    for name, version in sorted(pkgs.get("relevant", {}).items()):
        lines.append(f"  - {name} {version}")
    lines.append(f"PCI: {len(report['pci'])} dispositivos | USB: {len(report['usb'])} dispositivos")
    for dev in report["pci"]:
        if dev.get("class_base", "")[:2] in ("02", "03") or dev.get("driver"):
            lines.append(
                f"  - PCI {dev['address']} [{dev.get('class_base')}] {dev.get('vendor_name')} {dev['vendor_id']}:{dev['device_id']} "
                f"{dev.get('description') or ''} driver={dev.get('driver')}"
            )
    lines.append("Limitaciones:")
    for item in report["limitations"]:
        lines.append(f"  - {item}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="hardware-probe",
        description="Diagnóstico de hardware solo lectura (JSON con --json; sin root, sin red, sin cambios).",
    )
    parser.add_argument("--json", action="store_true", help="salida JSON")
    parser.add_argument("--root", default="/", help="raíz de sistema a inspeccionar (fixtures/auditoría; por defecto /)")
    parser.add_argument("--no-commands", action="store_true", help="no ejecutar binarios externos; solo sysfs/proc")
    args = parser.parse_args(argv)
    env = ProbeEnv(root=args.root, run_commands=not args.no_commands)
    report = collect(env)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(format_human(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
