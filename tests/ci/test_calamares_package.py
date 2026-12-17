#!/usr/bin/env python3
"""Contrato estático del paquete upstream zankouria-calamares (Calamares 3.4.3)."""

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKGDIR = ROOT / "packages" / "calamares"
PKGBUILD = PKGDIR / "PKGBUILD"
SRCINFO = PKGDIR / ".SRCINFO"
README = PKGDIR / "README.md"
SECURITY = PKGDIR / "SECURITY.md"

TARBALL_SHA256 = "144cbbf6bdcebfb21685950db4f0777218519df095f62f4aa392f28348110d18"
ASC_SHA256 = "4319b5104dd2e9545665fefdf475a4e88452f77f2ae7b5d70f695398226fc016"
PRIMARY_FINGERPRINT = "00ACD15E25A79FEE028B0EE57FEA3DA6169C77D6"
SIGNING_SUBKEY = "6D0837841C068A233F24127B14B6CC381BC256D6"


def srcinfo_fields(text):
    fields = {}
    for line in text.splitlines():
        line = line.strip()
        if " = " not in line:
            continue
        key, value = line.split(" = ", 1)
        fields.setdefault(key, []).append(value)
    return fields


class CalamaresPackageContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pkgbuild_text = PKGBUILD.read_text(encoding="utf-8")
        cls.srcinfo_text = SRCINFO.read_text(encoding="utf-8")
        cls.fields = srcinfo_fields(cls.srcinfo_text)
        cls.readme_text = README.read_text(encoding="utf-8")
        cls.security_text = SECURITY.read_text(encoding="utf-8")

    def test_package_files_exist_and_no_zankouria_config_is_shipped(self):
        for path in (PKGBUILD, SRCINFO, README, SECURITY):
            self.assertTrue(path.is_file(), f"falta {path}")
        extra = sorted(
            p.name for p in PKGDIR.iterdir() if p.is_file() and p.name not in {
                "PKGBUILD", ".SRCINFO", "README.md", "SECURITY.md"
            }
        )
        self.assertEqual(extra, [], f"archivos inesperados en packages/calamares: {extra}")
        self.assertNotIn("settings.conf", self.pkgbuild_text)
        self.assertNotIn("branding.desc", self.pkgbuild_text)

    def test_pkgbuild_syntax(self):
        proc = subprocess.run(
            ["bash", "-n", str(PKGBUILD)], capture_output=True, text=True, check=False
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_identity_version_and_contract_name(self):
        self.assertEqual(self.fields["pkgbase"], ["zankouria-calamares"])
        self.assertEqual(self.fields["pkgname"], ["zankouria-calamares"])
        self.assertEqual(self.fields["pkgver"], ["3.4.3"])
        self.assertEqual(self.fields["pkgrel"], ["1"])
        self.assertEqual(self.fields["arch"], ["x86_64"])
        self.assertEqual(self.fields["provides"], ["calamares"])
        self.assertEqual(self.fields["url"], ["https://calamares.io/"])

    def test_official_codeberg_source_and_checksums(self):
        sources = self.fields["source"]
        self.assertEqual(
            sources,
            [
                "https://codeberg.org/Calamares/calamares/releases/download/v3.4.3/calamares-3.4.3.tar.gz",
                "https://codeberg.org/Calamares/calamares/releases/download/v3.4.3/calamares-3.4.3.tar.gz.asc",
            ],
        )
        self.assertEqual(self.fields["sha256sums"], [TARBALL_SHA256, ASC_SHA256])
        joined = "\n".join(sources).lower()
        self.assertNotIn("github.com", joined)
        self.assertNotIn("aur.archlinux.org", joined)
        self.assertNotIn("skip", "\n".join(self.fields["sha256sums"]).lower())
        self.assertNotIn("--skipinteg", self.pkgbuild_text)
        self.assertNotIn("SKIPPGPCHECK", self.pkgbuild_text)
        self.assertNotIn("sha256sums=('SKIP')", self.pkgbuild_text)

    def test_signed_release_and_upstream_key_documented(self):
        self.assertEqual(self.fields["validpgpkeys"], [PRIMARY_FINGERPRINT])
        self.assertIn(PRIMARY_FINGERPRINT, self.readme_text)
        self.assertIn(SIGNING_SUBKEY, self.readme_text)
        self.assertIn(TARBALL_SHA256, self.readme_text)
        self.assertIn(ASC_SHA256, self.readme_text)
        self.assertIn("codeberg.org/adridg.gpg", self.readme_text)
        self.assertIn("archivado", self.readme_text)

    def test_licenses_cover_upstream_reuse_set(self):
        expected = {
            "GPL-3.0-or-later",
            "LGPL-3.0-or-later",
            "LGPL-2.1-only",
            "BSD-2-Clause",
            "MIT",
            "CC-BY-4.0",
            "CC0-1.0",
        }
        self.assertEqual(set(self.fields["license"]), expected)
        self.assertIn("LICENSES/*.txt", self.pkgbuild_text)
        self.assertIn("/usr/share/licenses/", self.pkgbuild_text)

    def test_build_options_and_runtime_dependencies(self):
        for token in (
            "-DWITH_QT6=ON",
            "-DWITH_QML=ON",
            "-DWITH_PYTHON=ON",
            "-DWITH_PYBIND11=ON",
            "-DINSTALL_POLKIT=ON",
            "-DINSTALL_COMPLETION=ON",
            "-DINSTALL_CONFIG=OFF",
            "-DBUILD_CRASH_REPORTING=ON",
            "-DBUILD_TESTING=OFF",
            "-DCMAKE_BUILD_TYPE=None",
        ):
            self.assertIn(token, self.pkgbuild_text)
        depends = set(self.fields["depends"])
        for pkg in (
            "qt6-base",
            "qt6-declarative",
            "qt6-svg",
            "kcoreaddons",
            "kcrash",
            "ki18n",
            "kwidgetsaddons",
            "kpmcore",
            "parted",
            "python",
            "yaml-cpp",
            "polkit",
            "hicolor-icon-theme",
            "systemd",
            "util-linux",
            "pacman",
        ):
            self.assertIn(pkg, depends, f"falta dependencia runtime {pkg}")
        # No se requieren bindings PyQt: los módulos Python usan pybind11 embebido.
        self.assertNotIn("python-pyqt6", depends)
        self.assertNotIn("python-pyqt5", depends)
        self.assertNotIn("boost", self.fields["makedepends"])
        self.assertNotIn("python-boost", self.fields["makedepends"])

    def test_optdepends_include_module_tools_without_aur(self):
        opt = "\n".join(self.fields.get("optdepends", []))
        for tool in (
            "mkinitcpio",
            "grub",
            "os-prober",
            "squashfs-tools",
            "rsync",
            "networkmanager",
            "xorg-setxkbmap",
            "sudo",
            "btrfs-progs",
            "e2fsprogs",
            "lvm2",
            "cryptsetup",
            "python-toml",
        ):
            self.assertIn(tool, opt)
        self.assertNotIn("aur", opt.lower())

    def test_srcinfo_matches_makepkg_printsrcinfo(self):
        if shutil.which("makepkg") is None:
            self.skipTest("makepkg no disponible en este entorno")
        proc = subprocess.run(
            ["makepkg", "--printsrcinfo"],
            cwd=PKGDIR,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, self.srcinfo_text)

    def test_security_notes_cover_privileged_shell_paths(self):
        for token in (
            "shellprocess",
            "contextualprocess",
            "/bin/sh -c",
            "pkexec",
            "bootloader",
            "finished",
            "displaymanager",
            "tracking",
            "pacman",
            "DEBUG_PARTITION_UNSAFE",
            "INSTALL_CONFIG=OFF",
        ):
            self.assertIn(token, self.security_text)
        self.assertIn("SECURITY.md", self.readme_text)


if __name__ == "__main__":
    unittest.main()
