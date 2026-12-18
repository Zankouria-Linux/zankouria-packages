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


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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


class CombinedSourceResyncTest(unittest.TestCase):
    COMMIT = "3775adc7a49bcce0dc9975e6010b95aad1f43ce7"

    def _make_temp_layout(self, temporary_root):
        root = Path(temporary_root)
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
        return root

    def test_resync_with_combined_source_dir_and_provenance(self):
        if shutil.which("makepkg") is None:
            self.skipTest("makepkg no disponible")
        with tempfile.TemporaryDirectory(prefix="zankouria-resync-combined-") as tmp:
            root = self._make_temp_layout(tmp)
            base_profiles = root / "profiles"
            combined = root / "combined-profiles"
            shutil.copytree(
                base_profiles,
                combined,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            base_readme = (base_profiles / "README.md").read_text(encoding="utf-8")
            (combined / "README.md").write_text(
                base_readme + "\n<!-- cambio externo simulado -->\n",
                encoding="utf-8",
            )
            new_path = combined / "ai-ml" / "EXTERNAL_NEW.md"
            new_path.write_text("# archivo externo nuevo\n", encoding="utf-8")
            changes = {
                "README.md": {
                    "agent": "04",
                    "commit": self.COMMIT,
                    "change": "modified",
                    "base_sha256": sha256_bytes(base_readme.encode("utf-8")),
                    "snapshot_sha256": sha256_file(combined / "README.md"),
                },
                "ai-ml/EXTERNAL_NEW.md": {
                    "agent": "05",
                    "commit": "b8ae5ae15bd2dd257f17795bc1fc7769434c4d13",
                    "change": "added",
                    "base_sha256": None,
                    "snapshot_sha256": sha256_file(new_path),
                },
            }
            provenance = {
                "schema_version": 1,
                "base_commit": "5ea69455d2b12e06dc7cd2cdbc0d6fbdeb517785",
                "sources": [
                    {
                        "agent": "04",
                        "repository": "Zankouria-Linux/zankouria-packages",
                        "branch": "next/docs-brand-consistency-profiles-docs",
                        "commit": self.COMMIT,
                        "paths": ["README.md"],
                    },
                    {
                        "agent": "05",
                        "repository": "Zankouria-Linux/zankouria-packages",
                        "branch": "next/profile-ai-ml-maturity",
                        "commit": "b8ae5ae15bd2dd257f17795bc1fc7769434c4d13",
                        "paths": ["ai-ml/EXTERNAL_NEW.md"],
                    },
                ],
                "external_changes": changes,
            }
            prov_path = root / "provenance.json"
            prov_path.write_text(
                json.dumps(provenance, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            script = root / "packages" / "profiles" / "zankouria-profiles" / "resync-snapshot.sh"
            proc = subprocess.run(
                [
                    "bash",
                    str(script),
                    "--source-dir",
                    str(combined),
                    "--provenance",
                    str(prov_path),
                    "--no-verify",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            pkg = root / "packages" / "profiles" / "zankouria-profiles"
            manifest = json.loads(
                (pkg / "snapshot-manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["provenance"], provenance)
            paths = {entry["path"] for entry in manifest["files"]}
            self.assertIn("ai-ml/EXTERNAL_NEW.md", paths)
            self.assertEqual(
                manifest["combined_tree_sha256"],
                __import__("hashlib").sha256(
                    "\n".join(
                        f"{entry['path']}:{entry['mode']}:{entry['sha256']}"
                        for entry in sorted(
                            manifest["files"], key=lambda item: item["path"]
                        )
                    ).encode("utf-8")
                ).hexdigest(),
            )
            # El árbol combinado completo se verifica byte a byte.
            verify = subprocess.run(
                [
                    "python3",
                    str(pkg / "verify-combined-snapshot.py"),
                    "--source-dir",
                    str(combined),
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(verify.returncode, 0, verify.stdout + verify.stderr)
            self.assertTrue(json.loads(verify.stdout)["ok"])
            # Un provenance con hash mentiroso se rechaza fail-closed.
            bad_prov = json.loads(prov_path.read_text(encoding="utf-8"))
            bad_prov["external_changes"]["README.md"]["snapshot_sha256"] = "0" * 64
            bad_path = root / "bad-provenance.json"
            bad_path.write_text(json.dumps(bad_prov), encoding="utf-8")
            bad = subprocess.run(
                [
                    "bash",
                    str(script),
                    "--source-dir",
                    str(combined),
                    "--provenance",
                    str(bad_path),
                    "--no-verify",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad.returncode, 0, bad.stdout + bad.stderr)


if __name__ == "__main__":
    unittest.main()
