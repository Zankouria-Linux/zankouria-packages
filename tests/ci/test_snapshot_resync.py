#!/usr/bin/env python3
"""Prueba el resync determinista del snapshot zankouria-profiles tras añadir archivos."""

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "packages" / "profiles" / "zankouria-profiles"
SCRIPT = PKG / "resync-snapshot.sh"
SNAPSHOT_TEST = ROOT / "tests" / "ci" / "test_zankouria_profiles_package.py"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class SnapshotResyncTest(unittest.TestCase):
    def test_script_present_executable_and_syntax_ok(self):
        self.assertTrue(SCRIPT.is_file())
        self.assertTrue(SCRIPT.stat().st_mode & 0o111)
        proc = subprocess.run(
            ["bash", "-n", str(SCRIPT)], capture_output=True, text=True, check=False
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_current_metadata_consistent_with_validator_and_notice(self):
        manifest = json.loads(
            (PKG / "snapshot-manifest.json").read_text(encoding="utf-8")
        )
        tarball = PKG / "zankouria-profiles-0.1.0.tar.gz"
        self.assertEqual(manifest["tarball_sha256"], sha256_file(tarball))
        self.assertEqual(
            manifest["validator"]["sha256"],
            sha256_file(ROOT / "profiles" / "validate_profiles.py"),
        )
        pkgbuild = (PKG / "PKGBUILD").read_text(encoding="utf-8")
        self.assertIn(
            f"sha256sums=('{sha256_file(tarball)}' '{sha256_file(PKG / 'NOTICE')}')",
            pkgbuild,
        )
        test_text = SNAPSHOT_TEST.read_text(encoding="utf-8")
        self.assertIn(manifest["validator"]["sha256"], test_text)

    def test_resync_updates_tarball_manifest_pkgbuild_srcinfo_and_test_hash(self):
        if shutil.which("makepkg") is None:
            self.skipTest("makepkg no disponible")
        with tempfile.TemporaryDirectory(prefix="zankouria-resync-") as tmp:
            root = Path(tmp)
            shutil.copytree(
                PKG,
                root / "packages" / "profiles" / "zankouria-profiles",
            )
            shutil.copytree(
                ROOT / "profiles",
                root / "profiles",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            (root / "tests" / "ci").mkdir(parents=True)
            shutil.copy2(
                SNAPSHOT_TEST,
                root / "tests" / "ci" / "test_zankouria_profiles_package.py",
            )
            # Simula un archivo nuevo de un perfil (Agents 5–8) fuera del snapshot.
            new_file = root / "profiles" / "ai-ml" / "RESYNC_FIXTURE.md"
            new_file.write_text("# fixture de resync\n", encoding="utf-8")
            # Simula un validador distinto para comprobar el hash del test.
            validator = root / "profiles" / "validate_profiles.py"
            validator.write_text(
                validator.read_text(encoding="utf-8") + "\n# resync fixture\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    "bash",
                    str(root / "packages" / "profiles" / "zankouria-profiles" / "resync-snapshot.sh"),
                    "--no-verify",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            pkg = root / "packages" / "profiles" / "zankouria-profiles"
            manifest = json.loads(
                (pkg / "snapshot-manifest.json").read_text(encoding="utf-8")
            )
            paths = {entry["path"] for entry in manifest["files"]}
            self.assertIn("ai-ml/RESYNC_FIXTURE.md", paths)
            new_validator_sha = sha256_file(validator)
            self.assertEqual(manifest["validator"]["sha256"], new_validator_sha)
            tarball = pkg / "zankouria-profiles-0.1.0.tar.gz"
            self.assertEqual(manifest["tarball_sha256"], sha256_file(tarball))
            pkgbuild = (pkg / "PKGBUILD").read_text(encoding="utf-8")
            self.assertIn(
                f"sha256sums=('{sha256_file(tarball)}' '{sha256_file(pkg / 'NOTICE')}')",
                pkgbuild,
            )
            self.assertIn(
                new_validator_sha,
                (root / "tests" / "ci" / "test_zankouria_profiles_package.py").read_text(
                    encoding="utf-8"
                ),
            )
            srcinfo = (pkg / ".SRCINFO").read_text(encoding="utf-8")
            self.assertIn(f"sha256sums = {sha256_file(tarball)}", srcinfo)
            import tarfile

            with tarfile.open(tarball, "r:gz") as archive:
                names = archive.getnames()
            self.assertIn(
                "zankouria-profiles-0.1.0/ai-ml/RESYNC_FIXTURE.md", names
            )


if __name__ == "__main__":
    unittest.main()
