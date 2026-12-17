#!/usr/bin/env python3
"""Pruebas del paquete zankouria-profiles (Agente 7).

Verifican metadata PKGBUILD/.SRCINFO, tarball determinista idéntico al árbol
activo profiles/, instalación completa bajo /usr/share/zankouria/profiles/,
validador instalado operativo sin depender del repo/Git, ruta de sistema y
ausencia de secretos.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PKG_DIR = ROOT / "packages" / "profiles" / "zankouria-profiles"
PKGBUILD = PKG_DIR / "PKGBUILD"
SRCINFO = PKG_DIR / ".SRCINFO"
NOTICE = PKG_DIR / "NOTICE"
PROFILES = ROOT / "profiles"
TARBALL = PKG_DIR / "zankouria-profiles-0.1.0.tar.gz"
TARBALL_TOP = "zankouria-profiles-0.1.0"
INSTALL_ROOT = Path("usr/share/zankouria/profiles")
LICENSE_FILE = Path("usr/share/licenses/zankouria-profiles/NOTICE")

EXPECTED_PROFILES = {
    "base",
    "development",
    "ai-ml",
    "data-engineering",
    "local-llm",
    "gaming",
    "amd-gpu-compute",
    "nvidia-gpu-compute",
    "intel-gpu-compute",
}
EXPECTED_FILES = {
    "README.md",
    "validate_profiles.py",
    "schema/profile.schema.json",
    "schema/catalog.schema.json",
    "catalog/verified-packages.yaml",
    "base/profile.yaml",
    "development/profile.yaml",
    "ai-ml/profile.yaml",
    "data-engineering/profile.yaml",
    "local-llm/profile.yaml",
    "gaming/profile.yaml",
    "addons/amd-gpu-compute/profile.yaml",
    "addons/nvidia-gpu-compute/profile.yaml",
    "addons/intel-gpu-compute/profile.yaml",
    "docs/ARCHITECTURE.md",
    "docs/CATALOG.md",
    "docs/ROADMAP.md",
}
FORBIDDEN_RUNTIME_PATTERNS = (
    re.compile(r"file://"),
    re.compile(r"\$startdir"),
    re.compile(re.escape(str(ROOT))),
    re.compile(r"/home/"),
    re.compile(r"/mnt/"),
    re.compile(r"worktrees/"),
    re.compile(r"\.git/"),
)
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(r"BEGIN PGP PRIVATE KEY BLOCK"),
    re.compile(r"ssh-(?:rsa|ed25519|dss) AAAA"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
)
FORBIDDEN_FILE_NAMES = {
    "id_rsa",
    "id_ed25519",
    "credentials.json",
    ".env",
}
FORBIDDEN_SUFFIXES = (".key", ".pem", ".gpg", ".p12", ".pfx")


def sha256_file(path):
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pkgbuild_fields():
    script = (
        'source "$1"\n'
        'printf "pkgname=%s\\n" "$pkgname"\n'
        'printf "pkgver=%s\\n" "$pkgver"\n'
        'printf "pkgrel=%s\\n" "$pkgrel"\n'
        'printf "arch=%s\\n" "${arch[*]}"\n'
        'printf "url=%s\\n" "$url"\n'
        'printf "license=%s\\n" "${license[*]}"\n'
        'for item in "${depends[@]}"; do printf "depends=%s\\n" "$item"; done\n'
        'for item in "${optdepends[@]}"; do printf "optdepends=%s\\n" "$item"; done\n'
        'for item in "${source[@]}"; do printf "source=%s\\n" "$item"; done\n'
        'for item in "${sha256sums[@]}"; do printf "sha256sums=%s\\n" "$item"; done\n'
    )
    proc = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script, "_", str(PKGBUILD)],
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(f"PKGBUILD no evaluable: {proc.stderr}")
    fields = {}
    for line in proc.stdout.splitlines():
        key, _, value = line.partition("=")
        fields.setdefault(key, []).append(value)
    return fields


def profiles_relative_files(root):
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and path.suffix != ".pyc"
    )


class ZankouriaProfilesPackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="zankouria-profiles-pkg-")
        cls.tmp = Path(cls._tmp.name)
        cls.fields = pkgbuild_fields()
        srcdir = cls.tmp / "srcdir"
        cls.pkgdir = cls.tmp / "pkgdir"
        srcdir.mkdir()
        cls.pkgdir.mkdir()
        with tarfile.open(TARBALL, "r:gz") as archive:
            archive.extractall(srcdir, filter="data")
        shutil.copy2(NOTICE, srcdir / "NOTICE")
        proc = subprocess.run(
            [
                "bash",
                "-euo",
                "pipefail",
                "-c",
                'srcdir="$1"; pkgdir="$2"; source "$3"; package',
                "_",
                str(srcdir),
                str(cls.pkgdir),
                str(PKGBUILD),
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0:
            raise AssertionError(
                f"package() falló rc={proc.returncode}: {proc.stderr}"
            )
        cls.installed = cls.pkgdir / INSTALL_ROOT

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_pkgbuild_metadata_hashes_and_srcinfo(self):
        self.assertEqual(self.fields["pkgname"], ["zankouria-profiles"])
        self.assertEqual(self.fields["pkgver"], ["0.1.0"])
        self.assertEqual(self.fields["pkgrel"], ["1"])
        self.assertEqual(self.fields["arch"], ["any"])
        self.assertEqual(self.fields["license"], ["GPL-3.0-or-later"])
        self.assertEqual(set(self.fields["depends"]), {"python", "python-yaml"})
        for dep in self.fields["depends"] + self.fields.get("optdepends", []):
            self.assertFalse(dep.startswith("zankouria-cli"), "evita ciclo con CLI")
        self.assertEqual(
            self.fields["source"], ["zankouria-profiles-0.1.0.tar.gz", "NOTICE"]
        )
        hashes = self.fields["sha256sums"]
        self.assertEqual(len(hashes), 2)
        for digest in hashes:
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertEqual(hashes[0], sha256_file(TARBALL))
        self.assertEqual(hashes[1], sha256_file(NOTICE))
        self.assertTrue(NOTICE.is_file() and NOTICE.stat().st_size > 0)

        makepkg = shutil.which("makepkg")
        if not makepkg:
            self.skipTest("makepkg no disponible en este entorno")
        proc = subprocess.run(
            [makepkg, "--printsrcinfo"],
            cwd=PKG_DIR,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, SRCINFO.read_text(encoding="utf-8"))

    def test_tarball_is_deterministic_snapshot_of_active_profiles_tree(self):
        with tarfile.open(TARBALL, "r:gz") as archive:
            members = archive.getmembers()
        for member in members:
            self.assertTrue(member.isfile() or member.isdir(), member.name)
            self.assertFalse(member.issym() or member.islnk(), member.name)
        member_files = sorted(
            member.name.split("/", 1)[1]
            for member in members
            if member.isfile() and member.name.startswith(TARBALL_TOP + "/")
        )
        self.assertEqual(member_files, profiles_relative_files(PROFILES))

        stage = self.tmp / "expected-stage"
        target = stage / TARBALL_TOP
        shutil.copytree(
            PROFILES,
            target,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        for path in target.rglob("*"):
            if path.is_file():
                os.chmod(path, 0o755 if path.name == "validate_profiles.py" else 0o644)
        expected = self.tmp / "expected.tar.gz"
        cmd = (
            "set -euo pipefail; "
            f"tar --sort=name --mtime='@1767225600' --owner=0 --group=0 "
            f"--numeric-owner --format=gnu -C '{stage}' -cf - '{TARBALL_TOP}' "
            f"| gzip -n -9 > '{expected}'"
        )
        proc = subprocess.run(["bash", "-c", cmd], text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            sha256_file(expected),
            sha256_file(TARBALL),
            "tarball desincronizado con profiles/: ejecutar update-snapshot.sh, "
            "actualizar sha256sums y regenerar .SRCINFO",
        )

    def test_installed_layout_complete_and_validator_accepts_catalog(self):
        source_files = profiles_relative_files(PROFILES)
        installed_files = profiles_relative_files(self.installed)
        self.assertEqual(installed_files, source_files)
        for rel in source_files:
            self.assertEqual(
                sha256_file(self.installed / rel),
                sha256_file(PROFILES / rel),
                f"contenido distinto tras instalar: {rel}",
            )
        for rel in EXPECTED_FILES:
            self.assertIn(rel, installed_files)
            self.assertTrue((self.installed / rel).is_file())
        self.assertEqual(
            sha256_file(self.pkgdir / LICENSE_FILE), sha256_file(NOTICE)
        )

        installed_manifests = {
            rel.split("/")[0]
            for rel in installed_files
            if rel.endswith("/profile.yaml") and rel.count("/") == 1
        } | {
            rel.split("/")[1]
            for rel in installed_files
            if rel.startswith("addons/")
            and rel.endswith("/profile.yaml")
            and rel.count("/") == 2
        }
        active_manifests = {
            rel.split("/")[0]
            for rel in source_files
            if rel.endswith("/profile.yaml") and rel.count("/") == 1
        } | {
            rel.split("/")[1]
            for rel in source_files
            if rel.startswith("addons/")
            and rel.endswith("/profile.yaml")
            and rel.count("/") == 2
        }
        self.assertEqual(installed_manifests, active_manifests)
        self.assertTrue(EXPECTED_PROFILES.issubset(installed_manifests))

        validator = self.installed / "validate_profiles.py"
        self.assertTrue(validator.stat().st_mode & stat.S_IXUSR)
        isolated = self.tmp / "cwd-isolated"
        isolated.mkdir(exist_ok=True)
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(self.tmp),
            "LC_ALL": "C.UTF-8",
        }
        proc = subprocess.run(
            [str(validator), "validate", "--json"],
            cwd=isolated,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(set(payload["profiles"]), active_manifests)
        catalog = yaml.safe_load(
            (self.installed / "catalog" / "verified-packages.yaml").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(payload["catalog_packages"], len(catalog["packages"]))

        proc = subprocess.run(
            [str(validator), "list", "--json"],
            cwd=isolated,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        listed = {item["id"] for item in json.loads(proc.stdout)["profiles"]}
        self.assertEqual(listed, active_manifests)

        proc = subprocess.run(
            [str(validator), "resolve", "--profile", "ai-ml", "--profile", "development", "--json"],
            cwd=isolated,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        plan = json.loads(proc.stdout)
        self.assertIn("base", plan["profiles"])
        self.assertIn("ai-ml", plan["profiles"])

    def test_no_runtime_git_paths_and_only_expected_install_paths(self):
        all_files = sorted(
            path.relative_to(self.pkgdir).as_posix()
            for path in self.pkgdir.rglob("*")
            if path.is_file()
        )
        self.assertEqual(
            set(all_files),
            {str(INSTALL_ROOT / rel) for rel in profiles_relative_files(self.installed)}
            | {str(LICENSE_FILE)},
        )
        for path in self.installed.rglob("*"):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(self.installed).as_posix()
            for pattern in FORBIDDEN_RUNTIME_PATTERNS:
                self.assertIsNone(
                    pattern.search(text),
                    f"ruta no portable/File URL en {rel}: {pattern.pattern}",
                )

    def test_no_secrets_or_private_keys(self):
        installed_regular = [
            path for path in self.pkgdir.rglob("*") if path.is_file()
        ]
        self.assertTrue(installed_regular)
        for path in self.pkgdir.rglob("*"):
            self.assertFalse(path.is_symlink(), str(path))
        for path in installed_regular:
            name = path.name
            self.assertNotIn(name, FORBIDDEN_FILE_NAMES)
            self.assertFalse(name.endswith(FORBIDDEN_SUFFIXES), name)
            text = path.read_text(encoding="utf-8")
            for pattern in SECRET_PATTERNS:
                self.assertIsNone(
                    pattern.search(text),
                    f"posible secreto en {path.relative_to(self.pkgdir)}: {pattern.pattern}",
                )
            if path.name != "validate_profiles.py":
                self.assertFalse(
                    path.stat().st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH),
                    f"archivo ejecutable inesperado: {path}",
                )


if __name__ == "__main__":
    unittest.main()
