import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VALIDATOR = ROOT / "profiles" / "validate_profiles.py"
SPEC = importlib.util.spec_from_file_location("validate_profiles_dev_unit", VALIDATOR)
vp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vp)
MANIFEST = ROOT / "profiles" / "development" / "profile.yaml"
CATALOG = ROOT / "profiles" / "catalog" / "verified-packages.yaml"


class TestDevelopmentProfile(unittest.TestCase):
    def test_manifest_schema_and_contract(self):
        profile = vp.load_profile(MANIFEST)
        self.assertEqual(profile["schema_version"], "1.0")
        self.assertEqual(profile["id"], "development")
        self.assertEqual(profile["kind"], "development")
        self.assertFalse(profile["default_enabled"])
        self.assertIn("base", profile["depends_on"])
        self.assertEqual(profile["conflicts_with"], [])
        names = [pkg["name"] for pkg in profile["packages"]]
        self.assertEqual(len(names), len(set(names)))
        for pkg in profile["packages"]:
            self.assertIn(pkg["source"], vp.PACMAN_SOURCES)
            self.assertEqual(pkg["license_class"], "FOSS")
            self.assertIn(pkg["role"], vp.ROLES)
            self.assertTrue(pkg["justification"].strip())
            self.assertNotIn(pkg["name"], pkg["dependencies"])
        self.assertEqual(profile["hardware_requirements"]["architectures"], ["x86_64"])
        self.assertFalse(profile["hardware_requirements"]["requires_gpu"])
        self.assertEqual(profile["hardware_requirements"]["gpu_vendors"], [])
        self.assertTrue(profile["warnings"])
        self.assertIn("profiles/development/README.md", profile["documentation"])

    def test_required_categories_present(self):
        profile = vp.load_profile(MANIFEST)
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

    def test_matches_real_catalog(self):
        self.assertTrue(CATALOG.is_file())
        catalog = vp.load_catalog(CATALOG)
        profile = vp.load_profile(MANIFEST, catalog=catalog)
        for pkg in profile["packages"]:
            entry = catalog[pkg["name"]]
            self.assertEqual(pkg["source"], entry["source"])
            self.assertEqual(pkg["license_class"], entry["license_class"])
            self.assertIn(entry["license_class"], ("FOSS", "Mixed", "Proprietary"))
            self.assertTrue(entry["license_raw"])
            self.assertTrue(entry["url"].startswith("https://"))
            self.assertRegex(entry["checked_at"], r"^\d{4}-\d{2}-\d{2}$")

    def test_default_plan_excludes_optional_by_default(self):
        catalog, profiles = vp.validate_all(ROOT / "profiles", CATALOG)
        plan = vp.resolve_profiles(catalog, profiles, ["development"])
        self.assertIn("base", plan["profiles"])
        self.assertIn("development", plan["profiles"])
        self.assertFalse(plan["requires_explicit_consent"])
        optional = {item["name"] for item in plan["packages"]["optional"]}
        self.assertTrue(optional)
        self.assertEqual(plan["optional_selected"], [])
        self.assertTrue(optional <= set(plan["excluded_optional_names"]))
        for name in optional:
            self.assertNotIn(name, plan["pacman_packages"])


if __name__ == "__main__":
    unittest.main()
