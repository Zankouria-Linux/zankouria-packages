#!/usr/bin/env python3
"""Static, contract and resolver checks for the gaming profile (Agent 8)."""

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIR = ROOT / "profiles" / "gaming"
PROFILE_PATH = PROFILE_DIR / "profile.yaml"
SUBPROFILES_PATH = PROFILE_DIR / "subprofiles.yaml"
PENDING_PATH = PROFILE_DIR / "PENDING_CATALOG.md"
CATALOG_PATH = ROOT / "profiles" / "catalog" / "verified-packages.yaml"
VALIDATOR_PATH = ROOT / "profiles" / "validate_profiles.py"

sys.path.insert(0, str(ROOT / "packages" / "tools" / "zankouria-cli"))
from zankourialib.repo import repo_summary  # noqa: E402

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
    "PENDING_CATALOG.md",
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
SUBPROFILE_IDS = {
    "gaming-base",
    "compat-64",
    "compat-32",
    "steam",
    "tools",
    "gpu-amd",
    "gpu-intel",
    "gpu-nvidia",
}
SUBPROFILE_KEYS = {
    "id",
    "name",
    "description",
    "default_enabled",
    "depends_on",
    "conflicts_with",
    "packages",
    "hardware_requirements",
    "warnings",
    "documentation",
}
SUBPACKAGE_KEYS = {
    "name",
    "role",
    "dependencies",
    "hardware_conditions",
    "justification",
}
MULTILIB_SUBPROFILES = {"compat-32", "steam", "gpu-amd", "gpu-intel", "gpu-nvidia"}
NO_MULTILIB_SUBPROFILES = {"gaming-base", "compat-64", "tools"}
PENDING_AUR_NAMES = {
    "heroic-games-launcher-bin",
    "proton-ge-custom-bin",
    "protonup-qt",
    "dxvk-bin",
    "vkbasalt",
    "input-remapper",
    "xpadneo-dkms",
    "xone-dkms",
    "dualsensectl",
    "game-devices-udev",
    "jstest-gtk-git",
    "xone-dongle-firmware",
    "python-inputs",
    "python-steam",
}
PENDING_OFFICIAL_NAMES = {
    "steam-devices",
    "vulkan-mesa-layers",
    "lib32-vulkan-mesa-layers",
    "umu-launcher",
    "antimicrox",
    "sc-controller",
    "intel-media-driver",
    "libva-intel-driver",
    "lib32-vulkan-nouveau",
    "nvidia-prime",
    "libva-nvidia-driver",
    "ntsync-autoload",
}


def load_yaml(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_validator():
    spec = importlib.util.spec_from_file_location("validate_profiles_gaming_test", VALIDATOR_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_pacman_conf(root: Path, *, with_multilib: bool) -> Path:
    conf = root / "pacman.conf"
    lines = [
        "[options]",
        "Architecture = x86_64",
        "SigLevel = Required DatabaseOptional",
        "",
        "[core]",
        "SigLevel = Required DatabaseOptional",
        "Server = https://mirror.invalid/$repo/os/$arch",
        "",
        "[extra]",
        "SigLevel = Required DatabaseOptional",
        "Server = https://mirror.invalid/$repo/os/$arch",
    ]
    if with_multilib:
        lines += [
            "",
            "[multilib]",
            "SigLevel = Required DatabaseOptional",
            "Server = https://mirror.invalid/$repo/os/$arch",
        ]
    conf.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return conf


def simulate_repo_data(root: Path, *, with_multilib: bool) -> tuple[Path, dict]:
    conf = write_pacman_conf(root, with_multilib=with_multilib)
    return conf, repo_summary(
        str(conf),
        local_repo=str(root / "no-local-repo"),
        keyring=str(root / "no-keyring"),
        dev_key=str(root / "no-dev-key"),
    )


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
        self.assertEqual({p["name"] for p in non_foss}, {"steam"})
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
        self.assertIn("subprofiles.yaml", names)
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

    # --- Subperfiles y composición modular ---------------------------------

    def test_subprofiles_declare_expected_groups_and_are_closed(self):
        subdoc = load_yaml(SUBPROFILES_PATH)
        self.assertEqual(
            set(subdoc),
            {
                "schema_version",
                "profile",
                "contract_schema_version",
                "checked_at",
                "default_enabled",
                "depends_on",
                "conflicts_with",
                "notes",
                "subprofiles",
            },
        )
        self.assertEqual(subdoc["schema_version"], "1.0")
        self.assertEqual(subdoc["profile"], "gaming")
        self.assertEqual(subdoc["contract_schema_version"], "1.0")
        self.assertRegex(subdoc["checked_at"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertIs(subdoc["default_enabled"], False)
        self.assertEqual(subdoc["depends_on"], ["base"])
        self.assertEqual(subdoc["conflicts_with"], [])
        self.assertIsInstance(subdoc["notes"], list)
        self.assertTrue(subdoc["notes"])
        subs = subdoc["subprofiles"]
        self.assertEqual({sub["id"] for sub in subs}, SUBPROFILE_IDS)
        ids = [sub["id"] for sub in subs]
        self.assertEqual(len(ids), len(set(ids)))
        by_id = {sub["id"]: sub for sub in subs}

        for sub in subs:
            with self.subTest(subprofile=sub["id"]):
                self.assertEqual(set(sub), SUBPROFILE_KEYS)
                self.assertTrue(sub["name"].strip())
                self.assertTrue(sub["description"].strip())
                self.assertIs(sub["default_enabled"], False)
                self.assertIsInstance(sub["depends_on"], list)
                self.assertIsInstance(sub["conflicts_with"], list)
                for dep in sub["depends_on"]:
                    self.assertIn(dep, SUBPROFILE_IDS)
                    self.assertNotEqual(dep, sub["id"])
                for conflict in sub["conflicts_with"]:
                    self.assertIn(conflict, SUBPROFILE_IDS)
                    self.assertNotEqual(conflict, sub["id"])
                self.assertIsInstance(sub["warnings"], list)
                self.assertTrue(all(isinstance(w, str) and w.strip() for w in sub["warnings"]))
                self.assertIsInstance(sub["documentation"], list)
                self.assertTrue(sub["documentation"])
                for item in sub["documentation"]:
                    self.assertNotIn("..", Path(item).parts)
                    self.assertFalse(item.startswith("/"))
                    self.assertTrue((ROOT / item).is_file(), f"doc subperfil ausente: {item}")
                hw = sub["hardware_requirements"]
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
                self.assertIs(hw["requires_gpu"], True)
                self.assertTrue(set(hw["gpu_vendors"]) <= {"amd", "intel", "nvidia"})
                self.assertTrue(hw["gpu_vendors"])
                self.assertTrue(all(isinstance(n, str) and n.strip() for n in hw["notes"]))
                self.assertTrue(sub["packages"], "subperfil vacío")
                self.assertEqual(len(sub["packages"]), len({p["name"] for p in sub["packages"]}))

        # Grafo de dependencias acíclico.
        deps = {sub["id"]: set(sub["depends_on"]) for sub in subs}
        visiting, done = set(), set()

        def visit(node):
            self.assertNotIn(node, visiting, f"ciclo en subperfiles: {node}")
            if node in done:
                return
            visiting.add(node)
            for dep in deps[node]:
                visit(dep)
            visiting.remove(node)
            done.add(node)

        for node in deps:
            visit(node)

        # Conflictos GPU simétricos y excluyentes; Steam depende de compat-32.
        gpu_ids = {"gpu-amd", "gpu-intel", "gpu-nvidia"}
        for gid in gpu_ids:
            self.assertEqual(set(by_id[gid]["conflicts_with"]), gpu_ids - {gid})
        self.assertIn("compat-32", by_id["steam"]["depends_on"])
        self.assertFalse(gpu_ids & set().union(*(set(s["conflicts_with"]) for s in subs if s["id"] not in gpu_ids)))

    def test_subprofiles_map_active_packages_and_separate_multilib_gpu_steam(self):
        subdoc = load_yaml(SUBPROFILES_PATH)
        subs = subdoc["subprofiles"]
        by_id = {sub["id"]: sub for sub in subs}
        seen = {}
        for sub in subs:
            for pkg in sub["packages"]:
                with self.subTest(subprofile=sub["id"], package=pkg.get("name")):
                    self.assertEqual(set(pkg), SUBPACKAGE_KEYS)
                    name = pkg["name"]
                    self.assertRegex(name, PACKAGE_NAME_RE)
                    self.assertIn(name, self.by_name, f"{name} no está en profile.yaml")
                    active = self.by_name[name]
                    self.assertEqual(pkg["role"], active["role"])
                    self.assertEqual(pkg["dependencies"], active["dependencies"])
                    self.assertEqual(pkg["hardware_conditions"], active["hardware_conditions"])
                    self.assertEqual(pkg["justification"], active["justification"])
                    self.assertIn(pkg["role"], ROLES)
                    self.assertIsNone(GPU_FORBIDDEN_RE.match(name), f"GPU reservado: {name}")
                    seen.setdefault(name, []).append(sub["id"])
        self.assertEqual(set(seen), set(self.by_name), "mapeo subperfiles != profile.yaml")

        # mesa/lib32-mesa pueden repetirse solo como alternativas GPU excluyentes.
        duplicates = {name: owners for name, owners in seen.items() if len(owners) > 1}
        self.assertEqual(set(duplicates), {"mesa", "lib32-mesa"})
        for owners in duplicates.values():
            self.assertEqual(set(owners), {"gpu-amd", "gpu-intel", "gpu-nvidia"})

        # Base, compat-64 y tools no contienen paquetes multilib/lib32.
        for sid in NO_MULTILIB_SUBPROFILES:
            for pkg in by_id[sid]["packages"]:
                active = self.by_name[pkg["name"]]
                self.assertNotEqual(active["source"], "multilib", f"{pkg['name']} en {sid}")
                self.assertFalse(pkg["name"].startswith("lib32-"), f"{pkg['name']} en {sid}")

        # Todo paquete multilib está en un subperfil que documenta [multilib].
        multilib_names = {p["name"] for p in self.packages if p["source"] == "multilib"}
        for name in multilib_names:
            self.assertTrue(set(seen[name]) <= MULTILIB_SUBPROFILES, f"{name} en {seen[name]}")
        for sid in MULTILIB_SUBPROFILES:
            joined = " ".join(by_id[sid]["warnings"]).lower()
            if any(
                self.by_name[p["name"]]["source"] == "multilib"
                for p in by_id[sid]["packages"]
            ):
                self.assertIn("[multilib]", joined, sid)
                self.assertIn("pacman.conf", joined, sid)

        steam_warnings = " ".join(by_id["steam"]["warnings"]).lower()
        for token in ("steam", "propietario", "consentimiento", "steam subscriber agreement"):
            self.assertIn(token, steam_warnings)
        self.assertIn("steam", {p["name"] for p in by_id["steam"]["packages"]})
        self.assertEqual(
            {p["name"] for p in by_id["gaming-base"]["packages"]},
            REQUIRED_GAMING_BASE,
        )
        # Add-ons GPU FOSS por vendor con paquetes esperados.
        self.assertIn("vulkan-radeon", {p["name"] for p in by_id["gpu-amd"]["packages"]})
        self.assertIn("vulkan-intel", {p["name"] for p in by_id["gpu-intel"]["packages"]})
        self.assertIn("vulkan-nouveau", {p["name"] for p in by_id["gpu-nvidia"]["packages"]})
        for nvidia_pkg in ("nvidia-utils", "nvidia-open", "lib32-nvidia-utils"):
            self.assertNotIn(nvidia_pkg, seen)
        gpu_nvidia_warnings = " ".join(by_id["gpu-nvidia"]["warnings"]).lower()
        self.assertIn("nvidia", gpu_nvidia_warnings)
        self.assertIn("gpu-compute", gpu_nvidia_warnings)

    def test_pending_catalog_not_leaked_into_active_profile_or_subprofiles(self):
        pending = PENDING_PATH.read_text(encoding="utf-8")
        for token in (
            "steam-devices",
            "lib32-vulkan-nouveau",
            "antimicrox",
            "sc-controller",
            "heroic-games-launcher-bin",
            "proton-ge-custom-bin",
            "protonup-qt",
            "dxvk-bin",
            "vkbasalt",
            "xone-dongle-firmware",
            "AUR revisado",
        ):
            self.assertIn(token, pending)
        subdoc = load_yaml(SUBPROFILES_PATH)
        all_names = set(self.by_name)
        for sub in subdoc["subprofiles"]:
            all_names |= {p["name"] for p in sub["packages"]}
        for forbidden in PENDING_AUR_NAMES | PENDING_OFFICIAL_NAMES:
            self.assertNotIn(forbidden, all_names, f"{forbidden} no puede estar en perfil activo")
        self.assertNotIn("nvidia-utils", all_names)
        self.assertNotIn("nvidia-open", all_names)
        self.assertNotIn("lib32-nvidia-utils", all_names)

    def test_docs_cover_composition_flags_consents_and_limits(self):
        readme = self.read_doc("README.md")
        subprofiles = self.read_doc("SUBPROFILES.md")
        execution = self.read_doc("EXECUTION.md")
        multilib = self.read_doc("MULTILIB.md")
        gpu = self.read_doc("GPU.md")
        compat = self.read_doc("COMPATIBILITY.md")
        for token in (
            "subprofiles.yaml",
            "PENDING_CATALOG.md",
            "Gaming base",
            "64-bit",
            "32-bit",
            "multilib",
            "vulkaninfo",
        ):
            self.assertIn(token, readme)
        for sid in SUBPROFILE_IDS:
            self.assertIn(f"`{sid}`", subprofiles)
        for token in (
            "Gaming base",
            "Compatibility layers",
            "Steam",
            "Gaming tools",
            "GPU-specific gaming",
            "Heroic",
            "no requiere",
            "MULTILIB_DISABLED",
            "default_enabled: false",
        ):
            self.assertIn(token, subprofiles)
        for token in (
            "--include-optional",
            "--accept-proprietary",
            "--accept-mixed",
            "CONSENT_REQUIRED",
            "MULTILIB_DISABLED",
            "no modifica",
            "pacman.conf",
            "consentimiento",
            "vulkaninfo",
        ):
            self.assertIn(token, execution)
        for token in (
            "--include-optional",
            "MULTILIB_DISABLED",
            "/etc/pacman.d/mirrorlist",
            "no",
            "automáticamente",
            "gaming-base",
            "compat-64",
            "tools",
        ):
            self.assertIn(token, multilib)
        for token in (
            "gpu-amd",
            "gpu-intel",
            "gpu-nvidia",
            "nvidia-open",
            "gpu-compute",
            "vulkaninfo",
            "no se instalaron",
        ):
            self.assertIn(token.lower(), gpu.lower())
        for token in ("Composición 64-bit, 32-bit y multilib", "compat-64", "compat-32", "gaming-base"):
            self.assertIn(token, compat)

    # --- Resolvedor central y simulación de pacman.conf sin [multilib] ----

    def test_central_validator_accepts_gaming_and_contract_rejects_bad_mutations(self):
        if not VALIDATOR_PATH.is_file() or not CATALOG_PATH.is_file():
            self.skipTest("validador/catálogo central ausente en este checkout")
        proc = subprocess.run(
            [sys.executable, str(VALIDATOR_PATH), "validate", "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertIn("gaming", payload["profiles"])
        proc = subprocess.run(
            [sys.executable, str(VALIDATOR_PATH), "resolve", "--profile", "gaming", "--json"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        plan = json.loads(proc.stdout)
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["selected_packages"], sorted(
            plan["selected_packages"]
        ))
        self.assertIn("gamemode", plan["selected_packages"])
        self.assertEqual(plan["optional_selected"], [])
        self.assertFalse(plan["multilib"]["required"])
        self.assertFalse(plan["requires_explicit_consent"])
        self.assertEqual(
            set(plan["selected_packages"]) & {p["name"] for p in self.packages if p["role"] == "optional"},
            set(),
        )

        vp = load_validator()
        catalog = {e["name"]: e for e in load_yaml(CATALOG_PATH)["packages"]}
        # AUR/Unknown/duplicado fail-closed sobre una copia sintética del perfil.
        bad_aur = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))
        bad_aur["packages"].append(
            {
                "name": "heroic-games-launcher-bin",
                "source": "AUR revisado",
                "license_class": "FOSS",
                "role": "optional",
                "dependencies": [],
                "hardware_conditions": [],
                "justification": "prueba sintética AUR",
            }
        )
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad_aur, directory_name="gaming")
        self.assertEqual(ctx.exception.code, "SOURCE_NOT_ADMISSIBLE")

        bad_unknown = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))
        bad_unknown["packages"][0]["license_class"] = "Unknown"
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad_unknown, directory_name="gaming")
        self.assertEqual(ctx.exception.code, "LICENSE_UNKNOWN_FORBIDDEN")

        bad_dup = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))
        bad_dup["packages"].append(dict(bad_dup["packages"][0]))
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad_dup, directory_name="gaming")
        self.assertEqual(ctx.exception.code, "DUPLICATE_PACKAGE")

    def test_plan_without_multilib_keeps_base_and_64bit_tools_and_excludes_multilib(self):
        if not VALIDATOR_PATH.is_file() or not CATALOG_PATH.is_file():
            self.skipTest("validador/catálogo central ausente en este checkout")
        vp = load_validator()
        catalog, profiles = vp.validate_all(ROOT / "profiles", CATALOG_PATH)
        base_required = {
            p["name"] for p in profiles["base"]["packages"] if p["role"] == "required"
        }
        info = {
            "arch": "x86_64",
            "memory_total": 16 * 1024**3,
            "storage_free": 150 * 1024**3,
            "gpus": [
                {
                    "vendor": "AMD",
                    "vendor_id": "0x1002",
                    "device_id": "0x7550",
                    "driver": "amdgpu",
                    "path": "card1",
                }
            ],
        }
        with tempfile.TemporaryDirectory(prefix="gaming-pacman-") as tmp:
            root = Path(tmp)
            conf, repo = simulate_repo_data(root, with_multilib=False)
            before = conf.read_text(encoding="utf-8")
            self.assertEqual(repo["names"], ["core", "extra"])
            self.assertNotIn("multilib", repo["names"])
            self.assertTrue(repo["ok"], repo)

            # Default: solo Gaming base (required), sin bloqueo por multilib.
            plan = vp.build_plan(
                catalog,
                profiles,
                ["gaming"],
                system_info=info,
                repo_data=repo,
                installed_packages=base_required,
            )
            self.assertTrue(plan["ok"], plan["issues"])
            self.assertNotIn("MULTILIB_DISABLED", {i["code"] for i in plan["issues"]})
            self.assertEqual(plan["to_install"], sorted(REQUIRED_GAMING_BASE))
            self.assertFalse(plan["multilib"]["enabled"])
            self.assertFalse(plan["multilib"]["required"])
            self.assertTrue(plan["multilib"]["packages"])
            self.assertFalse(plan["requires_explicit_consent"])
            excluded_reasons = {
                (e["name"], e["reason"]) for e in plan["excluded_unavailable"]
            }
            self.assertIn(("steam", "multilib_disabled"), excluded_reasons)
            self.assertIn(
                "steam", {e["name"] for e in plan["excluded"] if e["reason"] == "not_selected"}
            )

            # Opcionales 64-bit / tools sin [multilib]: el plan sigue válido.
            non_multilib_optional = [
                "gamescope",
                "goverlay",
                "lutris",
                "wine",
                "vkd3d",
                "winetricks",
                "wine-mono",
                "wine-gecko",
                "mesa",
                "vulkan-radeon",
                "vulkan-intel",
                "vulkan-nouveau",
            ]
            tools_plan = vp.build_plan(
                catalog,
                profiles,
                ["gaming"],
                system_info=info,
                repo_data=repo,
                include_optional=non_multilib_optional,
                installed_packages=base_required,
            )
            self.assertTrue(tools_plan["ok"], tools_plan["issues"])
            self.assertEqual(tools_plan["issues"], [])
            self.assertNotIn("MULTILIB_DISABLED", {i["code"] for i in tools_plan["issues"]})
            self.assertFalse(tools_plan["multilib"]["required"])
            for name in non_multilib_optional:
                self.assertIn(name, tools_plan["to_install"])
            for name in ("steam", "lib32-mangohud", "lib32-vulkan-icd-loader", "lib32-mesa"):
                self.assertNotIn(name, tools_plan["to_install"])
            self.assertFalse(tools_plan["requires_explicit_consent"])

            # Pedir multilib explícito sin [multilib] falla cerrado y no instala.
            for name in (
                "steam",
                "lib32-mangohud",
                "lib32-vulkan-radeon",
                "lib32-mesa",
            ):
                selected = vp.build_plan(
                    catalog,
                    profiles,
                    ["gaming"],
                    system_info=info,
                    repo_data=repo,
                    include_optional=[name],
                    installed_packages=base_required,
                )
                self.assertFalse(selected["ok"], name)
                self.assertIn("MULTILIB_DISABLED", {i["code"] for i in selected["issues"]})
                self.assertNotIn(name, selected["to_install"])
                self.assertTrue(selected["multilib"]["required"])

            # Simulación solo lectura: pacman.conf no fue modificado por el plan.
            self.assertEqual(conf.read_text(encoding="utf-8"), before)

    def test_plan_with_multilib_and_steam_requires_explicit_proprietary_consent(self):
        if not VALIDATOR_PATH.is_file() or not CATALOG_PATH.is_file():
            self.skipTest("validador/catálogo central ausente en este checkout")
        vp = load_validator()
        catalog, profiles = vp.validate_all(ROOT / "profiles", CATALOG_PATH)
        base_required = {
            p["name"] for p in profiles["base"]["packages"] if p["role"] == "required"
        }
        info = {
            "arch": "x86_64",
            "memory_total": 16 * 1024**3,
            "storage_free": 150 * 1024**3,
            "gpus": [
                {
                    "vendor": "AMD",
                    "vendor_id": "0x1002",
                    "device_id": "0x7550",
                    "driver": "amdgpu",
                    "path": "card1",
                }
            ],
        }
        with tempfile.TemporaryDirectory(prefix="gaming-pacman-multilib-") as tmp:
            root = Path(tmp)
            _, repo = simulate_repo_data(root, with_multilib=True)
            self.assertEqual(repo["names"], ["core", "extra", "multilib"])
            self.assertTrue(repo["ok"], repo)
            selected = [
                "steam",
                "lib32-vulkan-icd-loader",
                "lib32-mangohud",
                "lib32-gamemode",
                "lib32-vkd3d",
                "mesa",
                "lib32-mesa",
                "vulkan-radeon",
                "lib32-vulkan-radeon",
            ]
            plan = vp.build_plan(
                catalog,
                profiles,
                ["gaming"],
                system_info=info,
                repo_data=repo,
                include_optional=selected,
                installed_packages=base_required,
            )
            self.assertTrue(plan["ok"], plan["issues"])
            self.assertEqual(plan["issues"], [])
            self.assertTrue(plan["multilib"]["enabled"])
            self.assertTrue(plan["multilib"]["required"])
            self.assertTrue(plan["requires_explicit_consent"])
            self.assertEqual(plan["proprietary_packages"], ["steam"])
            self.assertEqual(plan["mixed_packages"], [])
            self.assertTrue(plan["consent"]["proprietary"])
            self.assertFalse(plan["consent"]["mixed"])
            self.assertTrue(any("steam" in reason for reason in plan["consent_reasons"]))
            for name in selected:
                self.assertIn(name, plan["to_install"])
            # Por defecto (sin include_optional) Steam no se selecciona.
            default_plan = vp.build_plan(
                catalog,
                profiles,
                ["gaming"],
                system_info=info,
                repo_data=repo,
                installed_packages=base_required,
            )
            self.assertTrue(default_plan["ok"], default_plan["issues"])
            self.assertNotIn("steam", default_plan["to_install"])
            self.assertFalse(default_plan["requires_explicit_consent"])
            self.assertIn("steam", default_plan["excluded_optional_names"])


if __name__ == "__main__":
    unittest.main()
