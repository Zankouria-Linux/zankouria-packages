#!/usr/bin/env python3
"""Tests de hardware-probe: fixtures por fabricante, ausencias, comandos faltantes y solo lectura."""

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG_DIR = ROOT / "packages" / "tools" / "hardware-probe"
SCRIPT = PKG_DIR / "hardware_probe.py"
FIXTURES = ROOT / "tests" / "ci" / "fixtures" / "hardware-probe"


def load_probe():
    spec = importlib.util.spec_from_file_location("hardware_probe", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PROBE = load_probe()


def build_fixture(root: Path, name: str) -> dict:
    data = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    for rel in data.get("dirs", []):
        (root / rel).mkdir(parents=True, exist_ok=True)
    for rel, content in data.get("files", {}).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    for rel, target in data.get("symlinks", {}).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, path)
    return data


class FixtureRunner:
    def __init__(self, commands: dict):
        self.commands = commands
        self.calls = []

    def __call__(self, argv):
        self.calls.append(list(argv))
        if not PROBE.ProbeEnv._is_allowed(tuple(argv)):
            raise AssertionError(f"comando fuera de allowlist: {argv}")
        entry = self.commands.get(" ".join(argv))
        if entry is None:
            return None
        return entry.get("rc", 0), entry.get("stdout", ""), entry.get("stderr", "")


def run_fixture(name: str):
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    data = build_fixture(root, name)
    runner = FixtureRunner(data.get("commands", {}))
    report = PROBE.collect(PROBE.ProbeEnv(root=root, run_commands=True, runner=runner))
    return tmp, report, runner, data


class TestHardwareProbeFixtures(unittest.TestCase):
    def test_amd_host_like_detects_amd_gpu_wifi_bt_and_microcode(self):
        tmp, report, runner, data = run_fixture("amd_host_like")
        self.addCleanup(tmp.cleanup)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["tool"], "hardware-probe")
        self.assertEqual(report["hardware_origin"], "physical")
        for item in (
            [report["cpu"]]
            + report["pci"]
            + report["usb"]
            + report["gpu"]["devices"]
            + report["gpu"]["vulkan"]["devices"]
            + report["wifi"]["devices"]
            + report["wifi"]["interfaces"]
            + report["bluetooth"]["controllers"]
            + report["bluetooth"]["usb_devices"]
        ):
            for key in ("id", "vendor", "device", "driver", "firmware", "packages", "status", "evidence", "limitations"):
                self.assertIn(key, item, f"{key} falta en {item.get('id')}")
            self.assertIn(item["status"], {"detected", "pending", "unavailable"})
            self.assertIsInstance(item["evidence"], list)
            self.assertIsInstance(item["limitations"], list)
        self.assertEqual(report["system"]["os"]["id"], "zankouria")
        self.assertEqual(report["system"]["virtualization"]["is_virtualized"], False)
        self.assertEqual(report["system"]["virtualization"]["source"], "systemd-detect-virt")
        cpu = report["cpu"]
        self.assertEqual(cpu["vendor_id"], "AuthenticAMD")
        self.assertEqual(cpu["vendor"], "AMD")
        self.assertEqual(cpu["family"], "25")
        self.assertEqual(cpu["model"], "33")
        self.assertEqual(cpu["microcode_revision"], "0xa201213")
        self.assertEqual(cpu["microcode_status"], "detected")
        self.assertEqual(cpu["ucode_expected_package"], "amd-ucode")
        self.assertEqual(cpu["ucode_package_installed"], "1:20261124-1")
        self.assertTrue(cpu["ucode_firmware_present"])
        self.assertTrue(cpu["ucode_early_image_present"])
        self.assertTrue(cpu["microcode_applicable"])
        self.assertTrue(any("no se compara" in item for item in cpu["limitations"]))

        gpu = report["gpu"]
        self.assertEqual(len(gpu["devices"]), 1)
        dev = gpu["devices"][0]
        self.assertEqual(dev["vendor"], "AMD")
        self.assertEqual(dev["vendor_id"], "0x1002")
        self.assertEqual(dev["device_id"], "0x7550")
        self.assertEqual(dev["driver"], "amdgpu")
        self.assertEqual(dev["status"], "detected")
        self.assertEqual(dev["firmware_dir_hint"], "amdgpu")
        self.assertTrue(dev["firmware_dir_present"])
        self.assertIn("linux-firmware-amdgpu", dev["firmware_packages"])
        vulkan = gpu["vulkan"]
        self.assertTrue(vulkan["available"])
        self.assertEqual(vulkan["instance_version"], "1.4.370")
        vdev = vulkan["devices"][0]
        self.assertEqual(vdev["device_name"], "AMD Radeon RX 9070 XT (RADV GFX1201)")
        self.assertEqual(vdev["vendor_id"], "0x1002")
        self.assertEqual(vdev["device_id"], "0x7550")
        self.assertEqual(vdev["driver_name"], "radv")
        self.assertEqual(vdev["matched_pci_device"], "0000:0a:00.0")

        wifi = report["wifi"]
        self.assertEqual(wifi["status"], "detected")
        iface = wifi["interfaces"][0]
        self.assertEqual(iface["name"], "wlan0")
        self.assertEqual(iface["driver"], "iwlwifi")
        self.assertEqual(iface["phy"], "phy0")
        self.assertEqual(iface["pci_address"], "0000:06:00.0")
        self.assertTrue(iface["rfkill_soft_blocked"])
        self.assertFalse(iface["rfkill_hard_blocked"])
        self.assertEqual(iface["operstate"], "down")
        self.assertEqual(iface["nm_state"], "unavailable")
        self.assertEqual(iface["firmware_version"], "77.563a6e92.0 cc-a0-77.ucode")
        wdev = wifi["devices"][0]
        self.assertEqual(wdev["driver"], "iwlwifi")
        self.assertEqual(wdev["firmware_dir_hint"], "intel/iwlwifi")
        self.assertTrue(wdev["firmware_dir_present"])
        self.assertIn("linux-firmware-intel", wdev["firmware_packages"])
        self.assertEqual(wifi["networkmanager"]["service"], {"active": "active", "enabled": "enabled"})
        self.assertEqual(wifi["wpa_supplicant"]["service"], {"active": "inactive", "enabled": "disabled"})
        self.assertEqual(wifi["iwd"]["service"], {"active": "inactive", "enabled": "disabled"})
        self.assertEqual(wifi["networkmanager"]["nmcli_version"], "1.58.1-3")

        bt = report["bluetooth"]
        self.assertEqual(bt["status"], "detected")
        ctl = bt["controllers"][0]
        self.assertEqual(ctl["name"], "hci0")
        self.assertEqual(ctl["interface"], "1-5:1.0")
        self.assertEqual(ctl["driver"], "btusb")
        self.assertFalse(ctl["rfkill_soft_blocked"])
        self.assertEqual(bt["service"], {"active": "active", "enabled": "enabled"})
        self.assertEqual(bt["bluez"]["package"], "5.88-1")
        self.assertEqual(bt["bluez"]["bluetoothctl_version"], "5.88")
        self.assertEqual(bt["bluez"]["controller_show"]["Powered"], "yes")
        self.assertEqual(bt["bluez"]["controller_show"]["Name"], "<redacted>")
        self.assertEqual(bt["bluez"]["controller_show"]["Alias"], "<redacted>")
        self.assertEqual(report["system"]["hostname"], "<redacted>")
        usb_bt = bt["usb_devices"][0]
        self.assertEqual(usb_bt["vendor_id"], "0x8087")
        self.assertEqual(usb_bt["product_id"], "0x0029")
        self.assertEqual(usb_bt["driver"], "btusb")
        self.assertEqual(usb_bt["firmware_dir_hint"], "intel")
        self.assertTrue(usb_bt["firmware_dir_present"])
        self.assertIn("linux-firmware-intel", usb_bt["firmware_packages"])

        self.assertEqual(len(report["rfkill"]), 2)
        types = {item["type"]: item for item in report["rfkill"]}
        self.assertTrue(types["wlan"]["soft_blocked"])
        self.assertFalse(types["bluetooth"]["soft_blocked"])

        firmware = report["firmware"]
        self.assertTrue(firmware["loaded_visible"])
        self.assertTrue(firmware["loaded_verified"])
        self.assertEqual(firmware["ethtool"]["wlan0"]["firmware_version"], "77.563a6e92.0 cc-a0-77.ucode")
        self.assertEqual(firmware["dmesg"], {"available": True, "error": None})
        self.assertTrue(any("loaded firmware" in item["line"] for item in firmware["reports"]))

        services = report["services"]
        self.assertEqual(services["NetworkManager.service"], {"active": "active", "enabled": "enabled"})
        self.assertEqual(services["bluetooth.service"], {"active": "active", "enabled": "enabled"})
        self.assertEqual(services["wpa_supplicant.service"], {"active": "inactive", "enabled": "disabled"})
        self.assertTrue(any("rfkill" in item for item in report["limitations"]))
        self.assertTrue(any("no implican funcionamiento" in item for item in report["limitations"]))
        dumped = json.dumps(report)
        self.assertNotIn("84:1B:77:2E:28:12", dumped)
        self.assertNotIn("fixture-host", dumped)
        for call in runner.calls:
            self.assertTrue(PROBE.ProbeEnv._is_allowed(tuple(call)))

    def test_intel_laptop_detects_intel_cpu_gpu_wifi_and_pending_bluetooth(self):
        tmp, report, _, _ = run_fixture("intel_laptop")
        self.addCleanup(tmp.cleanup)
        cpu = report["cpu"]
        self.assertEqual(cpu["vendor"], "Intel")
        self.assertEqual(cpu["ucode_expected_package"], "intel-ucode")
        self.assertEqual(cpu["ucode_package_installed"], "20261110-1")
        self.assertEqual(cpu["microcode_revision"], "0xb4")
        self.assertTrue(cpu["microcode_applicable"])
        self.assertEqual(report["gpu"]["devices"][0]["driver"], "i915")
        self.assertEqual(report["gpu"]["devices"][0]["vendor"], "Intel")
        self.assertEqual(report["gpu"]["devices"][0]["firmware_dir_hint"], "i915")
        self.assertTrue(report["gpu"]["vulkan"]["available"])
        self.assertEqual(report["gpu"]["vulkan"]["devices"][0]["driver_name"], "anv")
        self.assertEqual(report["gpu"]["vulkan"]["devices"][0]["matched_pci_device"], "0000:00:02.0")
        wifi = report["wifi"]
        self.assertEqual(wifi["status"], "detected")
        self.assertFalse(wifi["interfaces"][0]["rfkill_soft_blocked"])
        self.assertEqual(wifi["interfaces"][0]["nm_state"], "connected")
        bt = report["bluetooth"]
        self.assertEqual(bt["status"], "pending")
        self.assertEqual(bt["controllers"][0]["driver"], "btusb")
        self.assertEqual(bt["service"], {"active": "inactive", "enabled": "disabled"})
        self.assertIn("No default controller available", bt["bluez"]["controller_show_error"])
        self.assertTrue(any("bluetooth.service no activo" in item for item in report["limitations"]))
        self.assertTrue(report["firmware"]["loaded_visible"])

    def test_nvidia_desktop_detects_nvidia_driver_and_vulkan_without_wifi_bt(self):
        tmp, report, _, _ = run_fixture("nvidia_desktop")
        self.addCleanup(tmp.cleanup)
        self.assertEqual(report["cpu"]["vendor"], "AMD")
        gpu = report["gpu"]
        self.assertEqual(gpu["devices"][0]["vendor"], "NVIDIA")
        self.assertEqual(gpu["devices"][0]["vendor_id"], "0x10de")
        self.assertEqual(gpu["devices"][0]["device_id"], "0x2684")
        self.assertEqual(gpu["devices"][0]["driver"], "nvidia")
        self.assertEqual(gpu["devices"][0]["status"], "detected")
        self.assertIn("linux-firmware-nvidia", gpu["devices"][0]["firmware_packages"])
        self.assertTrue(gpu["vulkan"]["available"])
        self.assertEqual(gpu["vulkan"]["devices"][0]["driver_name"], "NVIDIA")
        self.assertEqual(gpu["vulkan"]["devices"][0]["matched_pci_device"], "0000:01:00.0")
        self.assertEqual(report["wifi"]["status"], "unavailable")
        self.assertEqual(report["bluetooth"]["status"], "unavailable")
        self.assertTrue(any("No se detectó interfaz ni dispositivo Wi-Fi" in item for item in report["limitations"]))
        self.assertTrue(any("No se detectó controlador Bluetooth" in item for item in report["limitations"]))
        self.assertIn("570.86.16", {m["name"]: m for m in report["kernel_modules"]["relevant"]}["nvidia"]["version"])

    def test_nvidia_pending_without_driver_does_not_infer_function(self):
        tmp, report, _, _ = run_fixture("nvidia_pending")
        self.addCleanup(tmp.cleanup)
        gpu = report["gpu"]
        self.assertEqual(gpu["devices"][0]["vendor"], "NVIDIA")
        self.assertIsNone(gpu["devices"][0]["driver"])
        self.assertEqual(gpu["devices"][0]["status"], "pending")
        self.assertFalse(gpu["vulkan"]["available"])
        self.assertFalse(report["firmware"]["loaded_visible"])
        self.assertFalse(report["firmware"]["loaded_verified"])
        self.assertEqual(report["firmware"]["dmesg"]["available"], False)
        self.assertIn("Operation not permitted", report["firmware"]["dmesg"]["error"])
        self.assertIn("linux-firmware", report["packages"]["relevant"])
        self.assertTrue(any("Firmware cargado no visible" in item for item in report["limitations"]))

    def test_realtek_mediatek_broadcom_vendor_hints_and_missing_commands(self):
        tmp, report, runner, _ = run_fixture("realtek_mediatek_broadcom")
        self.addCleanup(tmp.cleanup)
        wifi = report["wifi"]
        hints = {d["driver"]: d for d in wifi["devices"]}
        self.assertEqual(hints["rtw89_8852be"]["firmware_dir_hint"], "rtw89")
        self.assertIn("linux-firmware-realtek", hints["rtw89_8852be"]["firmware_packages"])
        self.assertEqual(hints["mt7921e"]["firmware_dir_hint"], "mediatek")
        self.assertIn("linux-firmware-mediatek", hints["mt7921e"]["firmware_packages"])
        self.assertEqual(hints["brcmfmac"]["firmware_dir_hint"], "brcm")
        self.assertIn("linux-firmware-broadcom", hints["brcmfmac"]["firmware_packages"])
        self.assertTrue(all(d["firmware_dir_present"] for d in wifi["devices"]))
        self.assertEqual(wifi["status"], "detected")
        bt = report["bluetooth"]
        self.assertEqual(bt["status"], "pending")
        usb_hints = {d["vendor_id"]: d["firmware_dir_hint"] for d in bt["usb_devices"]}
        self.assertEqual(usb_hints, {"0x0bda": "rtl_bt", "0x0e8d": "mediatek", "0x0a5c": "brcm"})
        self.assertTrue(all(d["driver"] == "btusb" for d in bt["usb_devices"]))
        self.assertEqual(report["services"]["NetworkManager.service"], {"active": "unavailable", "enabled": "unavailable"})
        self.assertFalse(report["firmware"]["loaded_visible"])
        self.assertFalse(report["firmware"]["dmesg"]["available"])
        self.assertTrue(any("Comandos no disponibles" in item for item in report["limitations"]))
        self.assertTrue(any(call[0] == "lspci" for call in runner.calls))
        self.assertTrue(any(call[0] == "lsusb" for call in runner.calls))

    def test_qemu_guest_is_virtualized_and_does_not_claim_host_validation(self):
        tmp, report, _, _ = run_fixture("qemu_guest")
        self.addCleanup(tmp.cleanup)
        virt = report["system"]["virtualization"]
        self.assertTrue(virt["is_virtualized"])
        self.assertEqual(report["hardware_origin"], "virtual")
        self.assertEqual(virt["type"], "kvm")
        self.assertEqual(virt["source"], "systemd-detect-virt")
        cpu = report["cpu"]
        self.assertEqual(cpu["microcode_status"], "detected")
        self.assertFalse(cpu["microcode_applicable"])
        self.assertIsNone(cpu["ucode_package_installed"])
        self.assertTrue(any("Invitado virtualizado" in item for item in cpu["limitations"]))
        self.assertTrue(any("Entorno virtualizado" in item for item in report["limitations"]))
        self.assertEqual(report["gpu"]["devices"][0]["vendor"], "Red Hat (virtio)")
        self.assertEqual(report["gpu"]["devices"][0]["driver"], "virtio-pci")
        self.assertEqual(report["wifi"]["status"], "unavailable")
        self.assertEqual(report["bluetooth"]["status"], "unavailable")
        self.assertFalse(report["gpu"]["vulkan"]["available"])

    def test_minimal_absent_root_tolerates_everything_missing(self):
        tmp, report, runner, _ = run_fixture("minimal_absent")
        self.addCleanup(tmp.cleanup)
        self.assertEqual(report["cpu"]["status"], "unavailable")
        self.assertEqual(report["cpu"]["microcode_status"], "unavailable")
        self.assertEqual(report["pci"], [])
        self.assertEqual(report["usb"], [])
        self.assertFalse(report["kernel_modules"]["readable"])
        self.assertEqual(report["kernel_modules"]["loaded_count"], 0)
        self.assertEqual(report["wifi"]["status"], "unavailable")
        self.assertEqual(report["bluetooth"]["status"], "unavailable")
        self.assertEqual(report["gpu"]["devices"], [])
        self.assertFalse(report["gpu"]["vulkan"]["available"])
        self.assertFalse(report["packages"]["available"])
        self.assertEqual(report["packages"]["relevant"], {})
        for state in report["services"].values():
            self.assertEqual(state, {"active": "unavailable", "enabled": "unavailable"})
        self.assertTrue(any("CPU no legible" in item for item in report["limitations"]))
        self.assertTrue(any("PCI no enumerable" in item for item in report["limitations"]))
        self.assertTrue(any("USB no enumerable" in item for item in report["limitations"]))
        self.assertTrue(any("Módulos kernel no legibles" in item for item in report["limitations"]))
        self.assertTrue(any("Comandos no disponibles" in item for item in report["limitations"]))
        self.assertTrue(any("Firmware cargado no visible" in item for item in report["limitations"]))
        self.assertIsNone(report["system"]["virtualization"]["is_virtualized"])
        self.assertTrue(any("Virtualización no determinable" in item for item in report["limitations"]))
        self.assertTrue(runner.calls)
        self.assertTrue(all(meta["available"] is False for meta in report["commands"].values()))

    def test_unknown_cpu_vendor_has_no_ucode_package_assumption(self):
        tmp, report, _, _ = run_fixture("unknown_cpu")
        self.addCleanup(tmp.cleanup)
        cpu = report["cpu"]
        self.assertEqual(cpu["vendor_id"], "CentaurHauls")
        self.assertIsNone(cpu["ucode_expected_package"])
        self.assertIsNone(cpu["ucode_package_installed"])
        self.assertIsNone(cpu["ucode_firmware_present"])
        self.assertEqual(cpu["microcode_revision"], "0x1234")
        self.assertEqual(cpu["microcode_status"], "detected")
        self.assertEqual(cpu["status"], "detected")
        self.assertTrue(cpu["microcode_applicable"])
        self.assertFalse(any("Paquete de microcódigo esperado" in item for item in cpu["limitations"]))

    def test_firmware_package_present_is_not_loaded_firmware_proof(self):
        tmp, report, _, _ = run_fixture("firmware_pkg_only")
        self.addCleanup(tmp.cleanup)
        gpu = report["gpu"]["devices"][0]
        self.assertTrue(gpu["firmware_dir_present"])
        self.assertIn("linux-firmware-amdgpu", gpu["firmware_packages"])
        self.assertEqual(gpu["status"], "detected")
        self.assertFalse(report["firmware"]["loaded_visible"])
        self.assertFalse(report["firmware"]["loaded_verified"])
        self.assertEqual(report["firmware"]["dmesg"]["available"], False)
        self.assertTrue(any("Firmware cargado no visible" in item for item in report["limitations"]))
        self.assertTrue(any("no prueban carga" in item for item in report["firmware"]["limitations"]))


class TestHardwareProbeCliAndSafety(unittest.TestCase):
    def test_cli_json_human_without_commands_on_fixture(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        build_fixture(root, "amd_host_like")
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(root), "--no-commands", "--json"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["cpu"]["vendor"], "AMD")
        self.assertEqual(report["gpu"]["devices"][0]["driver"], "amdgpu")
        self.assertEqual(report["system"]["hostname"], "<redacted>")
        self.assertNotIn("fixture-host", proc.stdout)
        self.assertFalse(report["firmware"]["loaded_visible"])
        self.assertTrue(any("--no-commands" in item for item in report["limitations"]))
        self.assertTrue(all(meta["error"] == "commands disabled" for meta in report["commands"].values()))
        human = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(root), "--no-commands"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(human.returncode, 0, human.stderr)
        self.assertIn("hardware-probe", human.stdout)
        self.assertIn("CPU: AMD Ryzen 9 5950X", human.stdout)
        self.assertIn("GPU:", human.stdout)
        self.assertIn("Vulkan:", human.stdout)
        self.assertIn("Bluetooth [", human.stdout)
        self.assertIn("Limitaciones:", human.stdout)

    def test_cli_on_minimal_absent_root_exits_zero(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        build_fixture(root, "minimal_absent")
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(root), "--no-commands", "--json"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["cpu"]["status"], "unavailable")
        self.assertEqual(report["wifi"]["status"], "unavailable")

    def test_allowlist_is_read_only_and_has_no_network_or_destructive_commands(self):
        self.assertEqual(
            PROBE.ALLOWED_COMMANDS,
            {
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
            },
        )
        # systemctl/nmcli/bluetoothctl/pacman están permitidos solo con subcomandos de lectura;
        # se comprueba que no haya variantes destructivas en la allowlist.
        for argv in PROBE.ALLOWED_COMMANDS:
            if argv[0] == "systemctl":
                self.assertIn(argv[1], {"is-active", "is-enabled"})
            if argv[0] == "bluetoothctl":
                self.assertIn(argv[1], {"--version", "show"})
            if argv[0] == "nmcli":
                self.assertNotIn("connect", argv)
                self.assertNotIn("up", argv)
                self.assertNotIn("down", argv)
                self.assertNotIn("off", argv)
            if argv[0] == "pacman":
                self.assertEqual(argv[1:], ("-Q",))
            for arg in argv:
                self.assertNotIn(arg, {"start", "stop", "restart", "enable", "disable", "unblock", "block", "connect", "disconnect", "scan", "rescan", "power", "on", "off", "pair", "remove", "install"})
        source = SCRIPT.read_text(encoding="utf-8")
        for token in ("shell=True", "sudo ", "urllib", "http://", "https://", "requests.", "socket.", "modprobe", "insmod", "rmmod", "mkfs"):
            self.assertNotIn(token, source)
        self.assertNotIn("rfkill", {a[0] for a in PROBE.ALLOWED_COMMANDS})
        self.assertNotIn("networkmanager", {a[0] for a in PROBE.ALLOWED_COMMANDS})

    def test_redact_mac_addresses(self):
        self.assertEqual(
            PROBE.redact("Controller 84:1B:77:2E:28:12 (public) aa:bb:cc:dd:ee:ff"),
            "Controller <redacted-mac> (public) <redacted-mac>",
        )

    def test_parse_bluetoothctl_show_redacts_name_and_alias(self):
        parsed = PROBE.parse_bluetoothctl_show(
            "\tName: private-host\n\tAlias: private-alias\n\tPowered: yes\n\tClass: 0x00780104\n"
        )
        self.assertEqual(parsed["Name"], "<redacted>")
        self.assertEqual(parsed["Alias"], "<redacted>")
        self.assertEqual(parsed["Powered"], "yes")
        self.assertEqual(parsed["Class"], "0x00780104")

    def test_pkgbuild_sources_and_srcinfo_are_synced(self):
        pkgbuild = PKG_DIR / "PKGBUILD"
        srcinfo = PKG_DIR / ".SRCINFO"
        if not pkgbuild.exists():
            self.skipTest("PKGBUILD no incluido")
        self.assertTrue(srcinfo.exists())
        srcinfo_text = srcinfo.read_text(encoding="utf-8")
        sources = []
        sums = []
        for line in srcinfo_text.splitlines():
            if line.startswith("\tsource = "):
                sources.append(line.split(" = ", 1)[1])
            elif line.startswith("\tsha256sums = "):
                sums.append(line.split(" = ", 1)[1])
        self.assertTrue(sources)
        self.assertEqual(len(sources), len(sums))
        for source, expected in zip(sources, sums):
            path = PKG_DIR / source
            self.assertTrue(path.is_file(), source)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), expected, source)
        makepkg = shutil.which("makepkg")
        if makepkg:
            proc = subprocess.run([makepkg, "--printsrcinfo"], cwd=PKG_DIR, capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), srcinfo_text.strip())


if __name__ == "__main__":
    unittest.main()
