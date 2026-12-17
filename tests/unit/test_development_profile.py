import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages/tools/zankouria-cli"))

from zankourialib import profiles  # noqa: E402

MANIFEST = ROOT / "profiles" / "development" / "profile.yaml"
CATALOG = ROOT / "profiles" / "catalog" / "verified-packages.yaml"
PACKAGE_RE = re.compile(r"^[a-z0-9][a-z0-9@._+-]*$")


class TestDevelopmentProfile(unittest.TestCase):
    def test_manifest_schema_and_contract(self):
        profile = profiles.load_profile(MANIFEST)
        self.assertEqual(profile["schema_version"], "1.0")
        self.assertEqual(profile["id"], "development")
        self.assertEqual(profile["kind"], "development")
        self.assertFalse(profile["default_enabled"])
        self.assertIn("base", profile["depends_on"])
        self.assertEqual(profile["conflicts_with"], [])
        self.assertTrue(profile["packages"])
        names = [pkg["name"] for pkg in profile["packages"]]
        self.assertEqual(len(names), len(set(names)))
        for pkg in profile["packages"]:
            self.assertRegex(pkg["name"], PACKAGE_RE)
            self.assertIn(pkg["source"], profiles.PACMAN_SOURCES)
            self.assertEqual(pkg["license_class"], "FOSS")
            self.assertIn(pkg["role"], profiles.ROLES)
            self.assertTrue(pkg["justification"].strip())
            self.assertNotIn(pkg["name"], pkg["dependencies"])
        self.assertEqual(profile["hardware_requirements"]["architectures"], ["x86_64"])
        self.assertFalse(profile["hardware_requirements"]["requires_gpu"])
        self.assertEqual(profile["hardware_requirements"]["gpu_vendors"], [])
        self.assertTrue(profile["warnings"])
        self.assertIn("profiles/development/README.md", profile["documentation"])

    def test_required_categories_present(self):
        profile = profiles.load_profile(MANIFEST)
        by_name = {pkg["name"]: pkg for pkg in profile["packages"]}
        expected = {
            "git": "Git",
            "shellcheck": "Shell",
            "neovim": "Editores",
            "vim": "Editores",
            "gdb": "Depuración",
            "gcc": "Compilación",
            "clang": "Compilación",
            "cmake": "Compilación",
            "podman": "Contenedores",
            "buildah": "Contenedores",
            "tmux": "Terminal",
            "python": "Python",
            "uv": "Python",
            "python-pytest": "Python",
            "ruff": "Python",
        }
        for name, category in expected.items():
            self.assertIn(name, by_name)
            self.assertIn(f"[{category}]", by_name[name]["justification"])

    def test_matches_real_catalog_when_present(self):
        if not CATALOG.is_file():
            self.skipTest("catálogo verificado de Agente 1 aún no integrado en esta rama")
        catalog = profiles.load_catalog(ROOT / "profiles", required=True)
        profile = profiles.get_profile(ROOT / "profiles", "development", catalog=catalog)
        for pkg in profile["packages"]:
            entry = catalog[pkg["name"]]
            self.assertEqual(pkg["source"], entry["source"])
            self.assertEqual(pkg["license_class"], entry["license_class"])
            self.assertIn(entry["license_class"], ("FOSS", "Mixed", "Proprietary"))
            self.assertTrue(entry["license_raw"])
            self.assertTrue(entry["url"].startswith("https://"))
            self.assertRegex(entry["checked_at"], r"^\d{4}-\d{2}-\d{2}$")


if __name__ == "__main__":
    unittest.main()
