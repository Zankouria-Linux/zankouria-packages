#!/usr/bin/env python3
"""Static, self-contained contract checks for the gaming profile (Agent 8)."""

import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIR = ROOT / "profiles" / "gaming"
PROFILE_PATH = PROFILE_DIR / "profile.yaml"
CATALOG_PATH = ROOT / "profiles" / "catalog" / "verified-packages.yaml"

ALLOWED_TOP_LEVEL = {
    "schema_version",
    "id",
    "name",
    "description",
    "kind",
    "default_enabled",
    "depends_on",
    "conflicts_with",
    "packages",
    "hardware_requirements",
    "warnings",
    "documentation",
}
PACKAGE_KEYS = {
    "name",
    "source",
    "license_class",
    "role",
    "dependencies",
    "hardware_conditions",
    "justification",
}
SOURCES = {"core", "extra", "multilib", "zankouria", "AUR revisado", "upstream"}
LICENSE_CLASSES = {"FOSS", "Mixed", "Proprietary", "Unknown"}
ROLES = {"required", "recommended", "optional"}
PACKAGE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9@._+-]*$")
GPU_FORBIDDEN_RE = re.compile(
    r"^(nvidia|lib32-nvidia|cuda|cudnn|nccl|cudss|cutensor|tensorrt|opencl-nvidia|"
    r"rocm-|hip-|rocminfo|amdsmi|hsa-rocr|comgr|miopen|rocblas|rocfft|rocsolver|"
    r"rocsparse|roctracer|rocprofiler|intel-compute-runtime|intel-oneapi|"
    r"level-zero|oneapi|intel-pti|intel-level-zero|intel-opencl)"
)
EXPECTED_DOCS = (
    "README.md",
    "CATALOG.md",
    "SUBPROFILES.md",
    "COMPATIBILITY.md",
    "LICENSES.md",
    "EXECUTION.md",
    "MULTILIB.md",
    "GPU.md",
)
GROUPS = (
    "Gaming base",
    "Steam",
    "Gaming tools",
    "Compatibility layers",
    "GPU-specific gaming",
)
REQUIRED_GAMING_BASE = {
    "vulkan-icd-loader",
    "vulkan-tools",
    "mangohud",
    "gamemode",
}


def load_yaml(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


class GamingProfileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load_yaml(PROFILE_PATH)
        cls.packages = cls.doc["packages"]
        cls.by_name = {pkg["name"]: pkg for pkg in cls.packages}
        cls.warnings = "\n".join(cls.doc["warnings"])

    def read_doc(self, name):
        return (PROFILE_DIR / name).read_text(encoding="utf-8")

    def test_manifest_top_level_and_default_disabled(self):
        doc = self.doc
        self.assertEqual(set(doc), ALLOWED_TOP_LEVEL)
        self.assertEqual(doc["schema_version"], "1.0")
        self.assertEqual(doc["id"], "gaming")
        self.assertEqual(doc["kind"], "gaming")
        self.assertIs(doc["default_enabled"], False)
        self.assertEqual(doc["depends_on"], ["base"])
        self.assertEqual(doc["conflicts_with"], [])
        self.assertNotIn("gpu_addon", doc)
        self.assertTrue(doc["name"].strip())
        self.assertTrue(doc["description"].strip())
        self.assertIsInstance(doc["packages"], list)
        self.assertGreater(len(doc["packages"]), 0)
        self.assertIsInstance(doc["warnings"], list)
        self.assertGreater(len(doc["warnings"]), 0)
        self.assertTrue(all(isinstance(w, str) and w.strip() for w in doc["warnings"]))

    def test_hardware_requirements_closed_contract(self):
        hw = self.doc["hardware_requirements"]
        self.assertEqual(
            set(hw),
            {
                "architectures",
                "min_ram_gb",
                "min_disk_gb",
                "requires_gpu",
                "gpu_vendors",
                "notes",
            },
        )
        self.assertIn("x86_64", hw["architectures"])
        self.assertEqual(len(hw["architectures"]), len(set(hw["architectures"])))
        for key in ("min_ram_gb", "min_disk_gb"):
            self.assertNotIsInstance(hw[key], bool)
            self.assertIsInstance(hw[key], (int, float))
            self.assertGreaterEqual(hw[key], 0)
        self.assertIs(hw["requires_gpu"], True)
        self.assertTrue(hw["gpu_vendors"])
        self.assertTrue(set(hw["gpu_vendors"]) <= {"amd", "intel", "nvidia"})
        self.assertEqual(len(hw["gpu_vendors"]), len(set(hw["gpu_vendors"])))
        self.assertIsInstance(hw["notes"], list)
        self.assertTrue(all(isinstance(n, str) and n.strip() for n in hw["notes"]))

    def test_package_entries_schema_duplicates_and_unknown(self):
        names = []
        for pkg in self.packages:
            with self.subTest(package=pkg.get("name")):
                self.assertEqual(set(pkg), PACKAGE_KEYS)
                self.assertRegex(pkg["name"], PACKAGE_NAME_RE)
                self.assertIn(pkg["source"], SOURCES)
                self.assertIn(pkg["license_class"], LICENSE_CLASSES)
                self.assertIn(pkg["role"], ROLES)
                self.assertTrue(pkg["justification"].strip())
                deps = pkg["dependencies"]
                self.assertIsInstance(deps, list)
                self.assertEqual(len(deps), len(set(deps)))
                for dep in deps:
                    self.assertRegex(dep, PACKAGE_NAME_RE)
                    self.assertNotEqual(dep, pkg["name"])
                self.assertIsInstance(pkg["hardware_conditions"], list)
                self.assertTrue(
                    all(isinstance(h, str) and h.strip() for h in pkg["hardware_conditions"])
                )
                names.append(pkg["name"])
        self.assertEqual(len(names), len(set(names)), "nombres de paquete duplicados")

    def test_active_profile_rejects_aur_upstream_and_unknown(self):
        for pkg in self.packages:
            self.assertNotIn(pkg["source"], {"AUR revisado", "upstream"})
            self.assertNotEqual(pkg["license_class"], "Unknown")

    def test_proprietary_is_explicit_and_opt_in(self):
        steam = self.by_name.get("steam")
        self.assertIsNotNone(steam, "Steam debe estar inventariado en el perfil")
        self.assertEqual(steam["license_class"], "Proprietary")
        self.assertEqual(steam["role"], "optional")
        self.assertEqual(steam["source"], "multilib")
        for dep in ("steam-devices", "vulkan-driver", "lib32-vulkan-driver"):
            self.assertIn(dep, steam["dependencies"])
        non_foss = [
            p
            for p in self.packages
            if p["license_class"] in {"Proprietary", "Mixed"}
        ]
        self.assertTrue(non_foss, "debe existir inventario explicito no FOSS")
        for pkg in non_foss:
            self.assertEqual(pkg["role"], "optional")
        lowered = self.warnings.lower()
        self.assertIn("steam", lowered)
        self.assertIn("propietario", lowered)
        self.assertIn("consentimiento", lowered)
        self.assertIn("steam subscriber agreement", lowered)

    def test_multilib_is_explicit_and_does_not_touch_pacman(self):
        multilib = [p for p in self.packages if p["source"] == "multilib"]
        self.assertGreater(len(multilib), 0)
        self.assertIn("steam", {p["name"] for p in multilib})
        for pkg in self.packages:
            if pkg["name"].startswith("lib32-"):
                self.assertEqual(pkg["source"], "multilib")
                self.assertEqual(pkg["role"], "optional")
        for pkg in multilib:
            self.assertEqual(pkg["role"], "optional")
        self.assertIn("[multilib]", self.warnings)
        self.assertIn("pacman.conf", self.warnings)
        self.assertIn("habilite", self.warnings.lower())
        multilib_doc = self.read_doc("MULTILIB.md").lower()
        for token in ("[multilib]", "pacman.conf", "consentimiento", "explícito"):
            self.assertIn(token, multilib_doc)
        self.assertIn("no", multilib_doc)
        self.assertIn("automáticamente", multilib_doc)

    def test_no_installer_or_script_files_in_profile_directory(self):
        files = sorted(p for p in PROFILE_DIR.rglob("*") if p.is_file())
        names = {p.name for p in files}
        for expected in EXPECTED_DOCS:
            self.assertIn(expected, names)
        for path in files:
            self.assertIn(path.suffix, {".yaml", ".md"}, f"archivo no permitido: {path}")
            self.assertFalse(path.is_symlink(), f"symlink no permitido: {path}")
            self.assertFalse(path.stat().st_mode & 0o111, f"ejecutable no permitido: {path}")
        self.assertFalse(any("pacman" in p.name for p in files))

    def test_no_automatic_gpu_driver_or_nvidia_package_in_gaming(self):
        required = {p["name"] for p in self.packages if p["role"] == "required"}
        self.assertEqual(required, REQUIRED_GAMING_BASE)
        gpu_drivers = {
            "mesa",
            "lib32-mesa",
            "vulkan-radeon",
            "lib32-vulkan-radeon",
            "vulkan-intel",
            "lib32-vulkan-intel",
            "vulkan-nouveau",
            "lib32-vulkan-nouveau",
            "lib32-vulkan-icd-loader",
            "gamescope",
        }
        for pkg in self.packages:
            with self.subTest(package=pkg["name"]):
                self.assertIsNone(
                    GPU_FORBIDDEN_RE.match(pkg["name"]),
                    "paquete GPU reservado a gpu-compute no puede ir en gaming",
                )
                if pkg["source"] == "multilib" or pkg["name"] in gpu_drivers:
                    self.assertEqual(pkg["role"], "optional")
        gpu_doc = self.read_doc("GPU.md")
        for token in (
            "AMD",
            "Intel",
            "NVIDIA",
            "Turing",
            "nvidia-open",
            "optional",
            "consentimiento",
            "automáticamente",
        ):
            self.assertIn(token, gpu_doc)
        self.assertNotIn("driver_auto_install", PROFILE_PATH.read_text(encoding="utf-8"))

    def test_launchers_and_optional_packages_are_not_automatic(self):
        for name in ("steam", "lutris", "gamescope", "wine", "wine-staging"):
            self.assertIn(name, self.by_name)
            self.assertEqual(self.by_name[name]["role"], "optional")
        self.assertNotIn("heroic-games-launcher-bin", self.by_name)
        self.assertNotIn("proton-ge-custom-bin", self.by_name)
        self.assertNotIn("dxvk-bin", self.by_name)
        groups_doc = self.read_doc("SUBPROFILES.md")
        for group in GROUPS:
            self.assertIn(group, groups_doc)
        self.assertIn("Heroic", groups_doc)

    def test_documentation_paths_exist_and_catalog_inventory_matches(self):
        docs = self.doc["documentation"]
        self.assertGreater(len(docs), 0)
        for item in docs:
            self.assertNotIn("..", item)
            if item.startswith("https://"):
                continue
            self.assertFalse(item.startswith("/"))
            self.assertTrue((ROOT / item).is_file(), f"documentacion ausente: {item}")
        catalog_doc = self.read_doc("CATALOG.md")
        for pkg in self.packages:
            self.assertIn(f"`{pkg['name']}`", catalog_doc)
        for token in (
            "2026-12-17",
            "AUR revisado",
            "LicenseRef-steam-subscriber-agreement",
            "LicenseRef-NVIDIA-Driver-License-Agreement",
            "proton-ge-custom-bin",
            "heroic-games-launcher-bin",
        ):
            self.assertIn(token, catalog_doc)
        compat = self.read_doc("COMPATIBILITY.md")
        for token in ("x86_64", "Steam", "Proton", "aarch64", "No se incluyen juegos"):
            self.assertIn(token, compat)
        licenses_doc = self.read_doc("LICENSES.md")
        for token in ("FOSS", "Mixed", "Proprietary", "Unknown", "redistribu"):
            self.assertIn(token, licenses_doc)
        self.assertIn("No se incluyen juegos comerciales", compat)

    def test_if_central_catalog_exists_entries_match(self):
        if not CATALOG_PATH.is_file():
            self.skipTest("catalogo central de Agente 1 aun no publicado en esta rama")
        catalog = load_yaml(CATALOG_PATH)
        entries = {pkg["name"]: pkg for pkg in catalog["packages"]}
        for pkg in self.packages:
            self.assertIn(pkg["name"], entries)
            self.assertEqual(entries[pkg["name"]]["source"], pkg["source"])
            self.assertEqual(
                entries[pkg["name"]]["license_class"], pkg["license_class"]
            )


if __name__ == "__main__":
    unittest.main()
