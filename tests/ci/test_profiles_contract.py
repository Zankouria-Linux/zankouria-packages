#!/usr/bin/env python3
"""Pruebas de contrato del catálogo, schema y validador de perfiles v1.0."""

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILES = ROOT / "profiles"
VALIDATOR_PATH = PROFILES / "validate_profiles.py"
CATALOG_PATH = PROFILES / "catalog" / "verified-packages.yaml"
PROFILE_SCHEMA_PATH = PROFILES / "schema" / "profile.schema.json"
CATALOG_SCHEMA_PATH = PROFILES / "schema" / "catalog.schema.json"

SPEC = importlib.util.spec_from_file_location("validate_profiles_contract", VALIDATOR_PATH)
vp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vp)


def load_catalog_doc():
    return yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))


def pkg(entry, role="required", **overrides):
    out = {
        "name": entry["name"],
        "source": entry["source"],
        "license_class": entry["license_class"],
        "role": role,
        "dependencies": [],
        "hardware_conditions": [],
        "justification": "paquete de prueba sintética verificado en catálogo",
    }
    out.update(overrides)
    return out


def make_profile(pid, catalog, *, kind="development", packages=None, **overrides):
    if packages is None:
        packages = [pkg(catalog["python"])]
    base = {
        "schema_version": "1.0",
        "id": pid,
        "name": pid.title(),
        "description": "Perfil sintético de prueba",
        "kind": kind,
        "default_enabled": kind == "base",
        "depends_on": [] if kind == "base" else ["base"],
        "conflicts_with": [],
        "packages": packages,
        "hardware_requirements": {
            "architectures": ["x86_64"],
            "min_ram_gb": 1,
            "min_disk_gb": 2,
            "requires_gpu": False,
            "gpu_vendors": [],
            "notes": [],
        },
        "warnings": [],
        "documentation": ["profiles/README.md"],
    }
    base.update(overrides)
    return base


class TempProfilesMixin:
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="zankouria-profiles-test-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.profiles_dir = self.root / "profiles"
        (self.profiles_dir / "base").mkdir(parents=True)
        self.base_doc = yaml.safe_load((PROFILES / "base" / "profile.yaml").read_text(encoding="utf-8"))
        self.catalog_doc = load_catalog_doc()
        self.catalog = {e["name"]: e for e in self.catalog_doc["packages"]}
        self.write_profile("base", self.base_doc)

    def write_profile(self, pid, doc, subdir=None):
        directory = self.profiles_dir / (subdir or pid)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "profile.yaml").write_text(
            yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )

    def write_catalog(self, doc):
        path = self.root / "catalog.yaml"
        path.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
        return path


class TestSchemaAndCatalog(unittest.TestCase):
    def test_json_schemas_parse_and_expose_contract_fields(self):
        profile_schema = json.loads(PROFILE_SCHEMA_PATH.read_text(encoding="utf-8"))
        catalog_schema = json.loads(CATALOG_SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(profile_schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        required = set(profile_schema["required"])
        for field in (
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
        ):
            self.assertIn(field, required)
        self.assertFalse(profile_schema["additionalProperties"])
        self.assertFalse(profile_schema["$defs"]["package"]["additionalProperties"])
        self.assertEqual(profile_schema["properties"]["schema_version"]["const"], "1.0")
        self.assertIn("gpu_addon", profile_schema["$defs"])
        self.assertEqual(catalog_schema["properties"]["schema_version"]["const"], "1.0")

    def test_catalog_is_real_verified_and_has_no_unknown_aur_or_invented(self):
        catalog = vp.load_catalog(CATALOG_PATH)
        self.assertGreater(len(catalog), 100)
        for name, entry in catalog.items():
            self.assertIn(entry["source"], ("core", "extra", "multilib", "zankouria"))
            self.assertIn(entry["license_class"], ("FOSS", "Mixed", "Proprietary"))
            self.assertTrue(entry["license_raw"])
            self.assertTrue(entry["version_checked"])
            self.assertTrue(entry["url"].startswith("https://"))
        # H-04: paquetes no oficiales/Unknown/licenseRef-None nunca como FOSS activo.
        for excluded in (
            "rocm-hip-sdk",
            "rocm-hip-libraries",
            "rocm-language-runtime",
            "rocm-hip-runtime",
            "nvidia-580xx-dkms",
            "nvidia-580xx-utils",
            "llama.cpp",
            "vllm",
            "open-webui",
            "heroic-games-launcher-bin",
            "redis",
        ):
            self.assertNotIn(excluded, catalog)
        # llama-cpp (con guion) sí es paquete oficial extra verificado.
        self.assertEqual(catalog["llama-cpp"]["source"], "extra")
        self.assertEqual(catalog["llama-cpp"]["license_class"], "FOSS")
        self.assertEqual(catalog["nvidia-open-dkms"]["license_class"], "Mixed")
        self.assertIn("MIT AND GPL-2.0-only", catalog["nvidia-open-dkms"]["license_raw"])
        self.assertEqual(catalog["nvidia-utils"]["license_class"], "Proprietary")
        self.assertIn(
            "LicenseRef-NVIDIA-Driver-License-Agreement", catalog["nvidia-utils"]["license_raw"]
        )
        self.assertEqual(catalog["cuda"]["license_class"], "Proprietary")
        self.assertEqual(catalog["python-pytorch"]["license_class"], "Mixed")
        self.assertEqual(catalog["python-tensorflow"]["license_class"], "Mixed")
        self.assertEqual(catalog["python-numpy"]["license_class"], "FOSS")
        self.assertEqual(catalog["python-numpy"]["license_raw"], ["BSD-3-Clause"])
        for zid in (
            "zankouria-base",
            "zankouria-cli",
            "zankouria-branding",
            "zankouria-kde-theme",
            "zankouria-wallpapers",
        ):
            self.assertEqual(catalog[zid]["source"], "zankouria")
            self.assertEqual(catalog[zid]["license_class"], "FOSS")
        self.assertEqual(catalog["firefox"]["source"], "extra")
        self.assertEqual(catalog["firefox"]["license_class"], "FOSS")
        self.assertEqual(catalog["firefox"]["license_raw"], ["MPL-2.0"])
        self.assertEqual(catalog["firefox"]["version_checked"], "161.0.1-1")
        self.assertEqual(len(catalog), 261)
        self.assertEqual(
            vp.catalog_composition(catalog),
            {"FOSS": 235, "Mixed": 9, "Proprietary": 17, "Unknown": 0},
        )
        self.assertEqual(catalog["intel-ucode"]["license_class"], "Proprietary")
        self.assertEqual(
            catalog["intel-ucode"]["license_raw"], ["LicenseRef-Intel-Microcode"]
        )
        self.assertEqual(catalog["amd-ucode"]["license_class"], "Proprietary")
        self.assertEqual(catalog["amd-ucode"]["license_raw"], ["LicenseRef-amd-ucode"])
        self.assertNotIn("zankouria-keyring", catalog)

    def test_catalog_duplicates_and_unknown_license_rejected(self):
        doc = load_catalog_doc()
        bad = copy.deepcopy(doc)
        bad["packages"].append(copy.deepcopy(bad["packages"][0]))
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_catalog_document(bad)
        self.assertEqual(ctx.exception.code, "DUPLICATE_CATALOG_PACKAGE")

        bad = copy.deepcopy(doc)
        bad["packages"][0]["license_class"] = "Unknown"
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_catalog_document(bad)
        self.assertEqual(ctx.exception.code, "CATALOG_LICENSE_INVALID")

        bad = copy.deepcopy(doc)
        bad["packages"][0]["source"] = "AUR revisado"
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_catalog_document(bad)
        self.assertEqual(ctx.exception.code, "CATALOG_SOURCE_INVALID")

        bad = copy.deepcopy(doc)
        bad["schema_version"] = "2.0"
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_catalog_document(bad)
        self.assertEqual(ctx.exception.code, "UNSUPPORTED_SCHEMA_VERSION")


class TestRealProfiles(unittest.TestCase):
    def test_validate_all_real_catalog_base_and_gpu_addons(self):
        catalog, profiles = vp.validate_all(PROFILES, CATALOG_PATH)
        self.assertIn("base", profiles)
        self.assertIn("amd-gpu-compute", profiles)
        self.assertIn("nvidia-gpu-compute", profiles)
        self.assertIn("intel-gpu-compute", profiles)
        base = profiles["base"]
        self.assertTrue(base["default_enabled"])
        self.assertFalse(base["hardware_requirements"]["requires_gpu"])
        self.assertTrue(base["warnings"])
        for pkg_entry in base["packages"]:
            name = pkg_entry["name"]
            self.assertIn(name, catalog)
            entry = catalog[name]
            self.assertEqual(pkg_entry["source"], entry["source"])
            self.assertEqual(pkg_entry["license_class"], entry["license_class"])
            self.assertNotEqual(pkg_entry["license_class"], "Unknown")
            if name in vp.BASE_NONFREE_EXCEPTIONS:
                self.assertIn(pkg_entry["license_class"], ("Mixed", "Proprietary"))
            else:
                self.assertEqual(pkg_entry["license_class"], "FOSS")
        self.assertEqual(
            {pkg["name"] for pkg in base["packages"] if pkg["license_class"] != "FOSS"},
            {"linux-firmware", "intel-ucode", "amd-ucode"},
        )
        self.assertEqual(catalog["linux-firmware"]["license_class"], "Mixed")
        self.assertEqual(catalog["intel-ucode"]["license_class"], "Proprietary")
        self.assertEqual(catalog["amd-ucode"]["license_class"], "Proprietary")
        base_firefox = next(
            pkg_entry for pkg_entry in base["packages"] if pkg_entry["name"] == "firefox"
        )
        self.assertEqual(base_firefox["source"], "extra")
        self.assertEqual(base_firefox["license_class"], "FOSS")
        self.assertEqual(base_firefox["role"], "required")
        self.assertIn("gtk3", base_firefox["dependencies"])
        self.assertEqual(catalog["firefox"]["license_class"], "FOSS")
        self.assertEqual(catalog["firefox"]["license_raw"], ["MPL-2.0"])
        for pid in ("amd-gpu-compute", "nvidia-gpu-compute", "intel-gpu-compute"):
            doc = profiles[pid]
            self.assertFalse(doc["default_enabled"])
            self.assertEqual(doc["kind"], "gpu-compute")
            self.assertFalse(doc["gpu_addon"]["driver_auto_install"])
            self.assertTrue(doc["hardware_requirements"]["requires_gpu"])
            self.assertTrue(doc["warnings"])
        self.assertTrue(profiles["nvidia-gpu-compute"]["gpu_addon"]["requires_explicit_consent"])
        self.assertFalse(profiles["amd-gpu-compute"]["gpu_addon"]["requires_explicit_consent"])
        self.assertFalse(profiles["intel-gpu-compute"]["gpu_addon"]["requires_explicit_consent"])

    def test_composition_diagnostics_helpers_fail_closed(self):
        catalog, profiles = vp.validate_all(PROFILES, CATALOG_PATH)
        counts = vp.catalog_composition(catalog)
        self.assertEqual(sum(counts.values()), len(catalog))
        self.assertEqual(counts["Unknown"], 0)
        base_comp = vp.license_composition(profiles["base"], catalog)
        self.assertFalse(base_comp["manifest_foss_only"])
        self.assertFalse(base_comp["foss_only"])
        self.assertEqual(base_comp["classification"], "Mixed/Proprietary")
        self.assertTrue(base_comp["caveats"])
        self.assertIn("linux-firmware", " ".join(base_comp["caveats"]))
        self.assertIn("FOSS_POLICY", " ".join(base_comp["caveats"]))
        self.assertIn("linux-firmware", base_comp["scope_note"])
        self.assertTrue(base_comp["includes_system_dependencies"])
        self.assertTrue(base_comp["includes_firmware_microcode"])
        self.assertEqual(base_comp["counts"], {"FOSS": 15, "Mixed": 1, "Proprietary": 2, "Unknown": 0})
        base_doc = yaml.safe_load(
            (PROFILES / "base" / "profile.yaml").read_text(encoding="utf-8")
        )
        self.assertEqual(len(base_doc["packages"]), 18)
        self.assertNotIn("No incluye linux-firmware", str(base_doc))
        self.assertIn("linux-firmware", str(base_doc))
        self.assertIn("FOSS_POLICY", str(base_doc))
        self.assertTrue(base_doc["warnings"])
        for pid in ("ai-ml", "gaming", "nvidia-gpu-compute"):
            comp = vp.license_composition(profiles[pid], catalog)
            self.assertFalse(comp["foss_only"], pid)
            self.assertNotEqual(comp["classification"], "FOSS-only", pid)
            self.assertTrue(comp["has_nonfree"], pid)
        unknown = vp.license_composition(
            {"packages": [{"name": "sin-catalogo", "role": "required"}]}, None
        )
        self.assertEqual(unknown["counts"]["Unknown"], 1)
        self.assertFalse(unknown["foss_only"])
        self.assertEqual(unknown["classification"], "Unknown")

    def test_composition_real_addons_dedup_and_licenses(self):
        catalog, profiles = vp.validate_all(PROFILES, CATALOG_PATH)
        plan = vp.resolve_profiles(
            catalog,
            profiles,
            ["amd-gpu-compute", "intel-gpu-compute", "nvidia-gpu-compute"],
        )
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["profiles"][0], "base")
        self.assertEqual(plan["profiles"][1:], ["amd-gpu-compute", "intel-gpu-compute", "nvidia-gpu-compute"])
        names = []
        for role in ("required", "recommended", "optional"):
            role_names = [item["name"] for item in plan["packages"][role]]
            self.assertEqual(role_names, sorted(role_names))
            names.extend(role_names)
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("nvidia-open-dkms", plan["pacman_packages"])
        self.assertTrue(plan["requires_explicit_consent"])
        self.assertGreater(plan["license_summary"]["Mixed"], 0)
        self.assertGreater(plan["license_summary"]["Proprietary"], 0)
        self.assertEqual(plan["upstream_packages"], [])
        # Base sola no requiere consentimiento opt-in ni GPU, pero inventaría
        # honestamente linux-firmware (Mixed, excepción FOSS_POLICY).
        base_plan = vp.resolve_profiles(catalog, profiles, [])
        self.assertEqual(base_plan["profiles"], ["base"])
        self.assertFalse(base_plan["requires_explicit_consent"])
        self.assertEqual(
            base_plan["license_summary"], {"FOSS": 15, "Mixed": 1, "Proprietary": 0}
        )
        linux_fw = [
            pkg for pkg in base_plan["nonfree_packages"] if pkg["name"] == "linux-firmware"
        ]
        self.assertEqual(len(linux_fw), 1)
        self.assertFalse(linux_fw[0]["consent_required"])
        self.assertNotIn("intel-ucode", base_plan["pacman_packages"])
        self.assertNotIn("amd-ucode", base_plan["pacman_packages"])


class TestProfileValidationFailures(TempProfilesMixin, unittest.TestCase):
    def test_base_schema_rules(self):
        bad = copy.deepcopy(self.base_doc)
        bad["default_enabled"] = False
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="base")
        self.assertEqual(ctx.exception.code, "BASE_DEFAULT_ENABLED_REQUIRED")

        bad = copy.deepcopy(self.base_doc)
        bad["kind"] = "development"
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="base")
        self.assertEqual(ctx.exception.code, "BASE_ID_INVALID")

        bad = copy.deepcopy(self.base_doc)
        bad["schema_version"] = "1.1"
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="base")
        self.assertEqual(ctx.exception.code, "UNSUPPORTED_SCHEMA_VERSION")

        bad = copy.deepcopy(self.base_doc)
        bad["campo_desconocido"] = True
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="base")
        self.assertEqual(ctx.exception.code, "SCHEMA_UNKNOWN_FIELD")

    def test_duplicate_unknown_and_aur_packages_rejected(self):
        catalog = self.catalog
        doc = make_profile("dev", catalog, packages=[pkg(catalog["gcc"]), pkg(catalog["gcc"])])
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="dev")
        self.assertEqual(ctx.exception.code, "DUPLICATE_PACKAGE")

        doc = make_profile("dev", catalog)
        doc["packages"][0]["name"] = "paquete-inventado-xyz"
        self.write_profile("dev", doc)
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_all(self.profiles_dir, CATALOG_PATH)
        self.assertEqual(ctx.exception.code, "PACKAGE_NOT_VERIFIED")

        doc = make_profile("dev", catalog, packages=[pkg(catalog["gcc"], license_class="Unknown")])
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="dev")
        self.assertEqual(ctx.exception.code, "LICENSE_UNKNOWN_FORBIDDEN")

        doc = make_profile("dev", catalog, packages=[pkg(catalog["gcc"], source="AUR revisado")])
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="dev")
        self.assertEqual(ctx.exception.code, "SOURCE_NOT_ADMISSIBLE")

    def test_metadata_must_match_catalog(self):
        catalog = self.catalog
        doc = make_profile("dev", catalog, packages=[pkg(catalog["gcc"], source="extra")])
        self.write_profile("dev", doc)
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_all(self.profiles_dir, CATALOG_PATH)
        self.assertEqual(ctx.exception.code, "PACKAGE_METADATA_MISMATCH")

        doc = make_profile("dev", catalog, packages=[pkg(catalog["python-pytorch"], license_class="FOSS")])
        self.write_profile("dev", doc)
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_all(self.profiles_dir, CATALOG_PATH)
        self.assertEqual(ctx.exception.code, "PACKAGE_METADATA_MISMATCH")

    def test_gpu_driver_packages_and_addon_rules(self):
        catalog = self.catalog
        doc = make_profile("dev", catalog, packages=[pkg(catalog["cuda"])])
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="dev")
        self.assertEqual(ctx.exception.code, "GPU_PACKAGE_OUTSIDE_ADDON")

        doc = make_profile("dev", catalog, packages=[pkg(catalog["nvidia-utils"])])
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="dev")
        self.assertEqual(ctx.exception.code, "GPU_PACKAGE_OUTSIDE_ADDON")

        nvidia = yaml.safe_load(
            (PROFILES / "addons" / "nvidia-gpu-compute" / "profile.yaml").read_text(encoding="utf-8")
        )
        bad = copy.deepcopy(nvidia)
        bad["gpu_addon"]["driver_auto_install"] = True
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="nvidia-gpu-compute")
        self.assertEqual(ctx.exception.code, "DRIVER_AUTO_INSTALL_FORBIDDEN")

        bad = copy.deepcopy(nvidia)
        bad["gpu_addon"]["requires_explicit_consent"] = False
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="nvidia-gpu-compute")
        self.assertEqual(ctx.exception.code, "CONSENT_FLAG_INCONSISTENT")

        bad = copy.deepcopy(nvidia)
        bad["gpu_addon"]["driver_packages"].append("paquete-driver-inexistente")
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="nvidia-gpu-compute")
        self.assertEqual(ctx.exception.code, "DRIVER_PACKAGE_UNDECLARED")

        bad = copy.deepcopy(nvidia)
        del bad["gpu_addon"]
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="nvidia-gpu-compute")
        self.assertEqual(ctx.exception.code, "GPU_ADDON_REQUIRED")

        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(
                make_profile("dev", catalog, kind="gpu-compute", warnings=["aviso de prueba"]),
                directory_name="dev",
            )
        self.assertEqual(ctx.exception.code, "GPU_ADDON_REQUIRED")

    def test_warnings_required_for_mixed_multilib_upstream(self):
        catalog = self.catalog
        doc = make_profile("ml", catalog, packages=[pkg(catalog["python-pytorch"])])
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="ml")
        self.assertEqual(ctx.exception.code, "WARNINGS_REQUIRED")

        doc = make_profile(
            "game", catalog, packages=[pkg(catalog["lib32-mesa"], role="optional")]
        )
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="game")
        self.assertEqual(ctx.exception.code, "WARNINGS_REQUIRED")

        doc = make_profile(
            "up",
            catalog,
            packages=[
                {
                    "name": "herramienta-upstream",
                    "source": "upstream",
                    "license_class": "FOSS",
                    "role": "required",
                    "dependencies": [],
                    "hardware_conditions": [],
                    "justification": "upstream required no permitido",
                }
            ],
            warnings=["Instalación upstream vía venv."],
        )
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="up")
        self.assertEqual(ctx.exception.code, "UPSTREAM_REQUIRED_NOT_ALLOWED")

    def test_upstream_optional_requires_verified_catalog_and_is_separated(self):
        doc = make_profile(
            "llm",
            self.catalog,
            packages=[
                pkg(self.catalog["python"], role="required"),
                {
                    "name": "vllm-upstream-verificado",
                    "source": "upstream",
                    "license_class": "FOSS",
                    "role": "optional",
                    "dependencies": [],
                    "hardware_conditions": [],
                    "justification": "hipotético upstream verificado para probar separación del resolutor",
                },
            ],
            warnings=["Incluye componente upstream instalado fuera de pacman/venv; no automático."],
        )
        self.write_profile("llm", doc)
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_all(self.profiles_dir, CATALOG_PATH)
        self.assertEqual(ctx.exception.code, "PACKAGE_NOT_VERIFIED")
        cat_doc = copy.deepcopy(self.catalog_doc)
        cat_doc["packages"].append(
            {
                "name": "vllm-upstream-verificado",
                "source": "upstream",
                "license_class": "FOSS",
                "license_raw": ["Apache-2.0"],
                "version_checked": "0.0-test",
                "checked_at": "2026-12-17",
                "url": "https://example.invalid/vllm",
                "installed_size_bytes": None,
                "notes": "fixture sintética de prueba, no catálogo publicado",
            }
        )
        cat_path = self.write_catalog(cat_doc)
        catalog, profiles = vp.validate_all(self.profiles_dir, cat_path)
        plan = vp.resolve_profiles(catalog, profiles, ["llm"])
        # Optional no se instala por defecto; upstream queda excluido.
        self.assertEqual(plan["upstream_packages"], [])
        self.assertIn("vllm-upstream-verificado", plan["excluded_optional_names"])
        self.assertNotIn("vllm-upstream-verificado", plan["pacman_packages"])
        selected = vp.resolve_profiles(
            catalog, profiles, ["llm"], include_optional=["vllm-upstream-verificado"]
        )
        self.assertEqual(selected["upstream_packages"], ["vllm-upstream-verificado"])
        self.assertNotIn("vllm-upstream-verificado", selected["pacman_packages"])


class TestDependenciesConflictsComposition(TempProfilesMixin, unittest.TestCase):
    def test_dependency_cycle_and_missing(self):
        catalog = self.catalog
        self.write_profile("a", make_profile("a", catalog, depends_on=["base", "b"]))
        self.write_profile("b", make_profile("b", catalog, depends_on=["base", "a"]))
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_all(self.profiles_dir, CATALOG_PATH)
        self.assertEqual(ctx.exception.code, "DEPENDENCY_CYCLE")

        # Rehacer b sin ciclo y probar dependencia inexistente.
        self.write_profile("b", make_profile("b", catalog, depends_on=["base"]))
        self.write_profile("a", make_profile("a", catalog, depends_on=["base", "no-existe"]))
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_all(self.profiles_dir, CATALOG_PATH)
        self.assertEqual(ctx.exception.code, "UNKNOWN_DEPENDENCY")

    def test_conflicts_detected_one_sided_and_with_dependencies(self):
        catalog = self.catalog
        self.write_profile(
            "a", make_profile("a", catalog, conflicts_with=["b"], packages=[pkg(catalog["gcc"])])
        )
        self.write_profile("b", make_profile("b", catalog, packages=[pkg(catalog["python"])]))
        self.write_profile(
            "c", make_profile("c", catalog, depends_on=["base", "b"], packages=[pkg(catalog["uv"])])
        )
        cat, profiles = vp.validate_all(self.profiles_dir, CATALOG_PATH)
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.resolve_profiles(cat, profiles, ["a", "b"])
        self.assertEqual(ctx.exception.code, "PROFILE_CONFLICT")
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.resolve_profiles(cat, profiles, ["a", "c"])
        self.assertEqual(ctx.exception.code, "PROFILE_CONFLICT")

    def test_multiple_selection_dedup_role_merge_and_unknown(self):
        catalog = self.catalog
        self.write_profile(
            "dev",
            make_profile(
                "dev",
                catalog,
                packages=[
                    pkg(catalog["gcc"], role="required"),
                    pkg(catalog["python"], role="optional"),
                ],
            ),
        )
        self.write_profile(
            "ai",
            make_profile(
                "ai",
                catalog,
                depends_on=["base", "dev"],
                packages=[
                    pkg(catalog["python"], role="required"),
                    pkg(catalog["python-numpy"], role="recommended"),
                ],
            ),
        )
        cat, profiles = vp.validate_all(self.profiles_dir, CATALOG_PATH)
        plan = vp.resolve_profiles(cat, profiles, ["dev", "ai"])
        self.assertEqual(plan["profiles"], ["base", "ai", "dev"])
        all_names = [
            item["name"]
            for role in ("required", "recommended", "optional")
            for item in plan["packages"][role]
        ]
        self.assertEqual(len(all_names), len(set(all_names)))
        python_item = next(
            item for item in plan["packages"]["required"] if item["name"] == "python"
        )
        self.assertEqual(python_item["role"], "required")
        self.assertEqual(python_item["profiles"], ["ai", "dev"])
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.resolve_profiles(cat, profiles, ["inexistente"])
        self.assertEqual(ctx.exception.code, "UNKNOWN_PROFILE")

    def test_architecture_incompatible(self):
        catalog = self.catalog
        self.write_profile(
            "alt",
            make_profile(
                "alt",
                catalog,
                hardware_requirements={
                    "architectures": ["aarch64"],
                    "min_ram_gb": 1,
                    "min_disk_gb": 2,
                    "requires_gpu": False,
                    "gpu_vendors": [],
                    "notes": [],
                },
            ),
        )
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_all(self.profiles_dir, CATALOG_PATH)
        self.assertEqual(ctx.exception.code, "ARCHITECTURE_INCOMPATIBLE")

    def test_non_base_default_enabled_and_id_directory_mismatch(self):
        catalog = self.catalog
        doc = make_profile("dev", catalog, default_enabled=True)
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="dev")
        self.assertEqual(ctx.exception.code, "DEFAULT_ENABLED_FORBIDDEN")
        doc = make_profile("dev", catalog)
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="otro")
        self.assertEqual(ctx.exception.code, "ID_DIRECTORY_MISMATCH")


class TestCLI(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(VALIDATOR_PATH), *args],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )

    def test_validate_list_and_resolve_json(self):
        result = self.run_cli("validate", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["schema_version"], "1.0")
        self.assertIn("base", payload["profiles"])

        result = self.run_cli("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("base", result.stdout)
        self.assertIn("nvidia-gpu-compute", result.stdout)

        result = self.run_cli("resolve", "--profile", "nvidia-gpu-compute", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads(result.stdout)
        self.assertTrue(plan["ok"])
        self.assertTrue(plan["requires_explicit_consent"])
        self.assertIn("nvidia-open-dkms", plan["pacman_packages"])

    def test_cli_fail_closed_unknown_profile_and_missing_dir(self):
        result = self.run_cli("resolve", "--profile", "desconocido", "--json")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "UNKNOWN_PROFILE")

        with tempfile.TemporaryDirectory() as tmp:
            result = self.run_cli("validate", "--profiles-dir", tmp, "--json")
            self.assertEqual(result.returncode, 1)
            payload = json.loads(result.stdout)
            self.assertFalse(payload["ok"])
            self.assertIn(payload["error"]["code"], ("NO_PROFILES", "PROFILES_DIR_MISSING"))


class TestInstalledStatusIntentContract(unittest.TestCase):
    """Sin registro/pending, solo Base se calcula por paquetes reales."""

    @classmethod
    def setUpClass(cls):
        cls.catalog, cls.profiles = vp.validate_all(PROFILES, CATALOG_PATH)

    def test_clean_base_with_shared_packages_has_no_false_partials(self):
        base_required = {
            pkg["name"]
            for pkg in self.profiles["base"]["packages"]
            if pkg["role"] == "required"
        }
        installed = base_required | {"python", "git"}
        report = vp.installed_status(self.profiles, self.catalog, installed, {})
        by_id = {item["id"]: item for item in report}
        self.assertEqual(by_id["base"]["status"], "installed")
        for pid in (
            "development",
            "ai-ml",
            "data-engineering",
            "local-llm",
            "gaming",
            "amd-gpu-compute",
            "nvidia-gpu-compute",
            "intel-gpu-compute",
        ):
            self.assertEqual(by_id[pid]["status"], "not_installed", pid)
            self.assertNotEqual(by_id[pid]["status"], "partially_installed", pid)

    def test_all_default_packages_without_registry_is_inconsistent(self):
        dev = self.profiles["development"]
        default_pkgs = {
            pkg["name"]
            for pkg in dev["packages"]
            if pkg["role"] in ("required", "recommended")
        }
        report = vp.installed_status(self.profiles, self.catalog, default_pkgs, {})
        dev_status = {item["id"]: item for item in report}["development"]
        self.assertEqual(dev_status["status"], "inconsistent")
        self.assertIn("sin registro", dev_status["detail"])


if __name__ == "__main__":
    unittest.main()
