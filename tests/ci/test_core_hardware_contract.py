#!/usr/bin/env python3
"""Contrato del paquete zankouria-base: identidad + hardware base."""

import hashlib
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG_DIR = ROOT / "packages" / "core" / "zankouria-base"
PKGBUILD = PKG_DIR / "PKGBUILD"
SRCINFO = PKG_DIR / ".SRCINFO"
DOC = PKG_DIR / "HARDWARE_COMPATIBILITY.md"
INSTALL = PKG_DIR / "zankouria.install"

EXPECTED_DEPENDS = {
    "networkmanager",
    "wpa_supplicant",
    "bluez",
    "bluez-utils",
    "plasma-nm",
    "bluedevil",
    "linux-firmware",
}


def parse_pkgbuild_array(text, name):
    match = re.search(rf"^{name}=\((.*?)\n?\)", text, re.M | re.S)
    if not match:
        return []
    return re.findall(r"'([^']*)'", match.group(1))


def parse_srcinfo(text):
    data = {"depends": [], "optdepends": [], "sha256sums": [], "source": []}
    fields = {}
    for line in text.splitlines():
        if line.startswith("\t") and " = " in line:
            key, value = line.strip().split(" = ", 1)
            if key in data:
                data[key].append(value)
            else:
                fields[key] = value
        elif line.startswith("pkgbase = "):
            fields["pkgbase"] = line.split(" = ", 1)[1]
    data["fields"] = fields
    return data


class TestZankouriaBaseContract(unittest.TestCase):
    def setUp(self):
        self.pkgbuild_text = PKGBUILD.read_text(encoding="utf-8")
        self.srcinfo_text = SRCINFO.read_text(encoding="utf-8")
        self.srcinfo = parse_srcinfo(self.srcinfo_text)

    def test_architecture_and_identity(self):
        self.assertEqual(self.srcinfo["fields"].get("arch"), "any")
        self.assertEqual(self.srcinfo["fields"].get("pkgbase"), "zankouria-base")
        self.assertEqual(self.srcinfo["fields"].get("license"), "GPL-3.0-or-later")
        self.assertEqual(self.srcinfo["fields"].get("install"), "zankouria.install")
        self.assertIn("pkgname = zankouria-base", self.srcinfo_text)
        self.assertIn("os-release", self.srcinfo["source"])
        self.assertIn("NOTICE", self.srcinfo["source"])

    def test_exact_base_hardware_depends_and_no_conflicting_backends(self):
        self.assertEqual(set(self.srcinfo["depends"]), EXPECTED_DEPENDS)
        forbidden_depends = {
            "intel-ucode",
            "amd-ucode",
            "iwd",
            "nvidia",
            "nvidia-utils",
            "nvidia-open",
            "nvidia-open-dkms",
            "catalyst",
            "broadcom-wl",
            "rocm-hip-sdk",
            "cuda",
        }
        self.assertFalse(
            forbidden_depends & set(self.srcinfo["depends"]),
            self.srcinfo["depends"],
        )
        self.assertIn("linux-firmware", self.srcinfo["depends"])
        self.assertIn("wpa_supplicant", self.srcinfo["depends"])
        self.assertIn("bluez-utils", self.srcinfo["depends"])
        self.assertIn("plasma-nm", self.srcinfo["depends"])
        self.assertIn("bluedevil", self.srcinfo["depends"])
        optdepends = " ".join(self.srcinfo["optdepends"])
        for optional in ("bluez-obex", "modemmanager", "linux-firmware-qcom", "zankouria-cli"):
            self.assertIn(optional, optdepends)

    def test_sources_and_sha256sums_match_and_srcinfo_is_synced(self):
        self.assertEqual(len(self.srcinfo["source"]), len(self.srcinfo["sha256sums"]))
        for source, expected in zip(self.srcinfo["source"], self.srcinfo["sha256sums"]):
            path = PKG_DIR / source
            self.assertTrue(path.is_file(), source)
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(actual, expected, source)
        pkgbuild_sources = parse_pkgbuild_array(self.pkgbuild_text, "source")
        pkgbuild_sums = parse_pkgbuild_array(self.pkgbuild_text, "sha256sums")
        self.assertEqual(pkgbuild_sources, self.srcinfo["source"])
        self.assertEqual(pkgbuild_sums, self.srcinfo["sha256sums"])
        self.assertEqual(pkgbuild_sums, [hashlib.sha256((PKG_DIR / s).read_bytes()).hexdigest()
                                         for s in pkgbuild_sources])

    def test_srcinfo_matches_makepkg_printsrcinfo(self):
        makepkg = shutil.which("makepkg")
        self.assertIsNotNone(makepkg, "makepkg requerido para validar .SRCINFO")
        proc = subprocess.run(
            [makepkg, "--printsrcinfo"],
            cwd=PKG_DIR,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), self.srcinfo_text.strip())

    def test_helpers_and_docs_are_packaged_without_enabling_services(self):
        package_fn = PKGBUILD.read_text(encoding="utf-8")
        self.assertIn("/usr/lib/zankouria/hardware/ucode-select", package_fn)
        self.assertIn("/usr/lib/zankouria/hardware/mkinitcpio-check", package_fn)
        self.assertIn("/usr/share/zankouria/docs/hardware-compatibility.md", package_fn)
        self.assertNotIn("systemctl", package_fn)
        self.assertNotIn("systemctl", INSTALL.read_text(encoding="utf-8"))
        self.assertNotIn("/etc/systemd/system", package_fn)
        self.assertIn("backup=()", self.pkgbuild_text)

    def test_documentation_covers_hardware_and_limits(self):
        text = DOC.read_text(encoding="utf-8")
        for needle in (
            "intel-ucode",
            "amd-ucode",
            "linux-firmware-intel",
            "linux-firmware-amd",
            "linux-firmware-realtek",
            "linux-firmware-broadcom",
            "linux-firmware-atheros",
            "linux-firmware-mediatek",
            "linux-firmware-qcom",
            "networkmanager",
            "wpa_supplicant",
            "plasma-nm",
            "bluez",
            "bluez-utils",
            "bluedevil",
            "NetworkManager.service",
            "bluetooth.service",
            "mkinitcpio",
            "microcode",
            "WHENCE",
            "No validado aquí",
            "No se afirma compatibilidad universal",
        ):
            self.assertIn(needle, text, needle)


if __name__ == "__main__":
    unittest.main()
