#!/usr/bin/env python3
"""Pruebas del validador/resolutor central (única autoridad de reglas)."""

import copy
import importlib.util
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profile_support import (  # noqa: E402
    BASE_PACKAGES,
    ROOT,
    ProfileFixture,
    base_profile,
    catalog_entry,
    development_profile,
    hardware,
    make_info,
    pkg,
    repo_data,
)

VALIDATOR = ROOT / "profiles" / "validate_profiles.py"
SPEC = importlib.util.spec_from_file_location("validate_profiles_unit", VALIDATOR)
vp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vp)

REAL_GPU_NVIDIA = make_info().gpus


class ValidatorFixtureMixin:
    def setUp(self):
        self.fixture = ProfileFixture()
        self.addCleanup(self.fixture.cleanup)
        self.fixture.write_base_and_dev()

    def write(self, doc, directory=None):
        self.fixture.write_profile(doc, directory=directory)

    def assert_code(self, code, fn, *args, **kwargs):
        with self.assertRaises(vp.ProfileError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception


class TestDiscoveryAndCatalog(unittest.TestCase):
    def test_installed_system_missing_root_and_catalog_hint(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "no-profiles"
            err = self.assert_code(None, lambda: None) if False else None
            with self.assertRaises(vp.ProfileError) as ctx:
                vp.load_installed_system(missing)
            self.assertEqual(ctx.exception.code, "PROFILES_DIR_MISSING")
            self.assertIn("zankouria-profiles", ctx.exception.message)
            with self.assertRaises(vp.ProfileError) as ctx:
                vp.load_catalog(Path(tmp) / "missing.yaml")
            self.assertEqual(ctx.exception.code, "CATALOG_MISSING")
            self.assertIn("zankouria-profiles", ctx.exception.message)

    def test_real_installed_profiles_validate_and_load(self):
        catalog, profiles = vp.load_installed_system(ROOT / "profiles")
        self.assertIn("base", profiles)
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
            self.assertIn(pid, profiles)
        self.assertGreater(len(catalog), 200)
        # load_profiles(catalog=...) verifica catálogo
        loaded = vp.load_profiles(ROOT / "profiles", catalog=catalog)
        self.assertEqual(sorted(loaded), sorted(profiles))
        # load_profile con catálogo
        doc = vp.load_profile(ROOT / "profiles" / "development" / "profile.yaml", catalog)
        self.assertEqual(doc["id"], "development")

    def test_missing_catalog_in_temp_root_and_no_fallback_to_repo(self):
        fixture = ProfileFixture()
        self.addCleanup(fixture.cleanup)
        fixture.write_base_and_dev()
        catalog_path = fixture.root / "catalog" / "verified-packages.yaml"
        catalog_path.unlink()
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_all(fixture.root, catalog_path)
        self.assertEqual(ctx.exception.code, "CATALOG_MISSING")
        self.assertIn("zankouria-profiles", ctx.exception.message)

    def test_empty_or_corrupt_manifests_fail_closed(self):
        fixture = ProfileFixture()
        self.addCleanup(fixture.cleanup)
        (fixture.root / "broken").mkdir(parents=True)
        (fixture.root / "broken" / "profile.yaml").write_text(":\n  - [", encoding="utf-8")
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.load_profiles(fixture.root)
        self.assertIn(ctx.exception.code, ("YAML_INVALID", "SCHEMA_TYPE"))
        (fixture.root / "broken" / "profile.yaml").write_text("- lista\n", encoding="utf-8")
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.load_profiles(fixture.root)
        self.assertEqual(ctx.exception.code, "SCHEMA_TYPE")
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.load_profiles(fixture.root / "missing")
        self.assertEqual(ctx.exception.code, "PROFILES_DIR_MISSING")
        self.assertIn("zankouria-profiles", ctx.exception.message)

    def test_pyyaml_unavailable_fails_closed(self):
        fixture = ProfileFixture()
        self.addCleanup(fixture.cleanup)
        fixture.write_base_and_dev()
        original = vp.yaml
        try:
            vp.yaml = None
            with self.assertRaises(vp.ProfileError) as ctx:
                vp.validate_all(fixture.root, fixture.root / "catalog" / "verified-packages.yaml")
            self.assertIn(ctx.exception.code, ("YAML_UNAVAILABLE", "PYYAML_MISSING"))
        finally:
            vp.yaml = original


class TestProfileRules(ValidatorFixtureMixin, unittest.TestCase):
    def load(self):
        cat = vp.load_catalog(self.fixture.root / "catalog" / "verified-packages.yaml")
        pros = vp.load_profiles(self.fixture.root)
        return cat, pros

    def test_m07_vendor_stack_and_cross_vendor_coherence(self):
        catalog = vp.load_catalog(self.fixture.root / "catalog" / "verified-packages.yaml")
        addon = {
            **development_profile(),
            "id": "nvidia-gpu-compute",
            "name": "NVIDIA",
            "kind": "gpu-compute",
            "depends_on": ["base"],
            "hardware_requirements": hardware(
                requires_gpu=True, gpu_vendors=["nvidia"], min_disk_gb=20
            ),
            "packages": [
                pkg("nvidia-open-dkms", "extra", "Mixed"),
                pkg("nvidia-utils", "extra", "Proprietary"),
            ],
            "warnings": ["No libre; requiere consentimiento explícito."],
            "gpu_addon": {
                "vendor": "nvidia",
                "compute_stack": "cuda",
                "driver_auto_install": False,
                "requires_explicit_consent": True,
                "driver_packages": ["nvidia-open-dkms", "nvidia-utils"],
            },
        }
        vp.validate_profile_document(addon, directory_name="nvidia-gpu-compute")

        bad = copy.deepcopy(addon)
        bad["gpu_addon"]["compute_stack"] = "rocm"
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="nvidia-gpu-compute")
        self.assertEqual(ctx.exception.code, "GPU_ADDON_INCOHERENT")

        bad = copy.deepcopy(addon)
        bad["packages"].append(pkg("rocm-smi-lib", "extra", role="optional"))
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="nvidia-gpu-compute")
        self.assertEqual(ctx.exception.code, "GPU_ADDON_INCOHERENT")

        # CLI y validator comparten reglas: AUR/Unknown/upstream required.
        bad = copy.deepcopy(addon)
        bad["packages"][0]["source"] = "AUR revisado"
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="nvidia-gpu-compute")
        self.assertEqual(ctx.exception.code, "SOURCE_NOT_ADMISSIBLE")

        bad = copy.deepcopy(addon)
        bad["packages"][0]["license_class"] = "Unknown"
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="nvidia-gpu-compute")
        self.assertEqual(ctx.exception.code, "LICENSE_UNKNOWN_FORBIDDEN")

        bad = copy.deepcopy(addon)
        bad["gpu_addon"]["driver_auto_install"] = True
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="nvidia-gpu-compute")
        self.assertEqual(ctx.exception.code, "DRIVER_AUTO_INSTALL_FORBIDDEN")

        bad = copy.deepcopy(addon)
        bad["gpu_addon"]["requires_explicit_consent"] = False
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="nvidia-gpu-compute")
        self.assertEqual(ctx.exception.code, "CONSENT_FLAG_INCONSISTENT")

        bad = copy.deepcopy(addon)
        bad["gpu_addon"]["driver_packages"].append("no-declarado")
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(bad, directory_name="nvidia-gpu-compute")
        self.assertEqual(ctx.exception.code, "DRIVER_PACKAGE_UNDECLARED")

        # Paquete GPU fuera de add-on.
        outside = development_profile()
        outside["packages"].append(pkg("cuda", "extra", "Proprietary", role="optional"))
        outside["warnings"] = ["Incluye no libre."]
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(outside, directory_name="development")
        self.assertEqual(ctx.exception.code, "GPU_PACKAGE_OUTSIDE_ADDON")

    def test_multilib_warning_must_mention_pacman_conf(self):
        doc = development_profile()
        doc["packages"].append(pkg("multilib-pkg", "multilib", role="optional"))
        doc["warnings"] = ["Paquete de multilib."]
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="development")
        self.assertEqual(ctx.exception.code, "MULTILIB_WARNING_REQUIRED")
        doc["warnings"] = ["Habilita [multilib] en pacman.conf manualmente."]
        vp.validate_profile_document(doc, directory_name="development")

    def test_mixed_warnings_upstream_and_base_foss(self):
        doc = development_profile()
        doc["packages"] = [pkg("mixed-pkg", "extra", "Mixed")]
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(doc, directory_name="development")
        self.assertEqual(ctx.exception.code, "WARNINGS_REQUIRED")
        doc["warnings"] = ["Componente no libre con consentimiento."]
        vp.validate_profile_document(doc, directory_name="development")

        base = base_profile()
        base["packages"].append(pkg("mixed-pkg", "extra", "Mixed"))
        base["warnings"] = ["No libre."]
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(base, directory_name="base")
        self.assertEqual(ctx.exception.code, "BASE_NONFREE_FORBIDDEN")

        # Base solo admite Mixed/Proprietary en las excepciones documentadas de
        # firmware/microcódigo, con warnings obligatorias.
        base_fw = base_profile()
        base_fw["packages"].append(pkg("linux-firmware", "core", "Mixed"))
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(base_fw, directory_name="base")
        self.assertEqual(ctx.exception.code, "WARNINGS_REQUIRED")
        base_fw["warnings"] = ["Firmware Mixed como excepción FOSS_POLICY."]
        vp.validate_profile_document(base_fw, directory_name="base")

        up = development_profile()
        up["packages"] = [pkg("upstream-tool", "upstream", role="required")]
        up["warnings"] = ["Upstream."]
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_document(up, directory_name="development")
        self.assertEqual(ctx.exception.code, "UPSTREAM_REQUIRED_NOT_ALLOWED")

    def test_catalog_mismatch_not_verified_duplicates(self):
        cat, pros = self.load()
        doc = development_profile()
        doc["packages"].append(pkg("inventado", "extra"))
        self.write(doc)
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_all(
                self.fixture.root, self.fixture.root / "catalog" / "verified-packages.yaml"
            )
        self.assertEqual(ctx.exception.code, "PACKAGE_NOT_VERIFIED")

        doc = development_profile()
        doc["packages"] = [pkg("git", "core")]
        self.write(doc)
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_all(
                self.fixture.root, self.fixture.root / "catalog" / "verified-packages.yaml"
            )
        self.assertEqual(ctx.exception.code, "PACKAGE_METADATA_MISMATCH")

        doc = development_profile()
        doc["packages"].append(pkg("git", "extra"))
        self.write(doc)
        self.assert_code("DUPLICATE_PACKAGE", vp.validate_profile_document, doc)

    def test_cycles_unknown_and_conflicts(self):
        cat, pros = self.load()
        profile = vp.resolve_profiles
        self.write({**development_profile(), "id": "a", "depends_on": ["base", "b"]})
        self.write({**development_profile(), "id": "b", "depends_on": ["base", "a"]})
        profiles = vp.load_profiles(self.fixture.root)
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_graph(profiles)
        self.assertEqual(ctx.exception.code, "DEPENDENCY_CYCLE")
        self.write({**development_profile(), "id": "b", "depends_on": ["base"]})

        self.write({**development_profile(), "id": "a", "depends_on": ["base", "fantasma"]})
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_profile_graph(vp.load_profiles(self.fixture.root))
        self.assertEqual(ctx.exception.code, "UNKNOWN_DEPENDENCY")

        self.write({**development_profile(), "id": "a", "depends_on": ["base"]})
        self.write(
            {
                **development_profile(),
                "id": "conflictivo",
                "depends_on": ["base"],
                "conflicts_with": ["development"],
            }
        )
        profiles = vp.load_profiles(self.fixture.root)
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.resolve_profiles(cat, profiles, ["development", "conflictivo"])
        self.assertEqual(ctx.exception.code, "PROFILE_CONFLICT")

    def test_architecture_incompatible(self):
        cat, _ = self.load()
        self.write(
            {
                **development_profile(),
                "id": "arm",
                "hardware_requirements": hardware(architectures=["aarch64"]),
            }
        )
        profiles = vp.load_profiles(self.fixture.root)
        # validate_all resuelve cada perfil y detecta intersección con base.
        with self.assertRaises(vp.ProfileError) as ctx:
            vp.validate_all(
                self.fixture.root, self.fixture.root / "catalog" / "verified-packages.yaml"
            )
        self.assertEqual(ctx.exception.code, "ARCHITECTURE_INCOMPATIBLE")


class TestResolutionAndPlan(ValidatorFixtureMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.catalog = vp.load_catalog(self.fixture.root / "catalog" / "verified-packages.yaml")
        self.profiles = vp.load_profiles(self.fixture.root)

    def test_optional_default_excluded_and_explicit_selection(self):
        plan = vp.resolve_profiles(self.catalog, self.profiles, ["development"])
        self.assertEqual(plan["kind"], "zankouria.profile.plan")
        self.assertEqual(plan["profiles"], ["base", "development"])
        self.assertEqual(plan["selected_profiles"], ["development"])
        selected = {p["name"] for p in plan["package_details"] if p["selected"]}
        self.assertIn("git", selected)
        self.assertIn("python-pytest", selected)
        self.assertNotIn("gcc", selected)
        self.assertEqual(
            [e["name"] for e in plan["excluded"] if e["reason"] == "not_selected"],
            ["gcc"],
        )
        self.assertEqual(plan["optional_selected"], [])
        self.assertIn("gcc", plan["excluded_optional_names"])
        self.assertNotIn("gcc", plan["pacman_packages"])
        # Dependencias declaradas de paquetes están ausentes en el fixture base;
        # se comprueba el cierre declarado en el caso sintético siguiente.
        self.assertIsInstance(plan["transitive_packages"], list)

        included = vp.resolve_profiles(
            self.catalog, self.profiles, ["development"], include_optional=["gcc"]
        )
        self.assertEqual(included["optional_selected"], ["gcc"])
        self.assertIn("gcc", included["pacman_packages"])
        self.assertEqual(included["excluded"], [])

        with self.assertRaises(vp.ProfileError) as ctx:
            vp.resolve_profiles(
                self.catalog, self.profiles, ["development"], include_optional=["git"]
            )
        self.assertEqual(ctx.exception.code, "UNKNOWN_OPTIONAL_PACKAGE")

    def test_mixed_proprietary_consent_only_when_selected(self):
        doc = development_profile()
        doc["packages"].append(pkg("python-pytorch", "extra", "Mixed", role="optional"))
        doc["packages"].append(pkg("proprietary-pkg", "extra", "Proprietary", role="optional"))
        doc["packages"].append(
            pkg("python-pip", "extra", role="optional", dependencies=["pip-dep"])
        )
        doc["warnings"] = ["Incluye Mixed/Proprietary opt-in con consentimiento explícito."]
        self.write(doc)
        profiles = vp.load_profiles(self.fixture.root)
        plan = vp.resolve_profiles(self.catalog, profiles, ["development"])
        self.assertFalse(plan["requires_explicit_consent"])
        self.assertEqual(plan["license_summary"]["Mixed"], 0)
        self.assertEqual(plan["license_summary"]["Proprietary"], 0)
        included = vp.resolve_profiles(
            self.catalog,
            profiles,
            ["development"],
            include_optional=["python-pytorch", "proprietary-pkg", "python-pip"],
        )
        self.assertTrue(included["requires_explicit_consent"])
        self.assertEqual(included["consent"]["mixed"], True)
        self.assertEqual(included["consent"]["proprietary"], True)
        self.assertEqual(included["license_summary"]["Mixed"], 1)
        self.assertEqual(included["license_summary"]["Proprietary"], 1)
        self.assertEqual(len(included["nonfree_packages"]), 2)
        self.assertIn("pip-dep", included["transitive_packages"])

    def test_real_ai_ml_default_plan_and_include_optional(self):
        catalog, profiles = vp.load_installed_system(ROOT / "profiles")
        plan = vp.resolve_profiles(catalog, profiles, ["ai-ml"])
        self.assertIn("base", plan["profiles"])
        self.assertIn("ai-ml", plan["profiles"])
        self.assertFalse(plan["requires_explicit_consent"])
        self.assertNotIn("python-pytorch", plan["pacman_packages"])
        self.assertIn("python-pytorch", plan["excluded_optional_names"])
        included = vp.resolve_profiles(
            catalog, profiles, ["ai-ml"], include_optional=["python-pytorch"]
        )
        self.assertTrue(included["requires_explicit_consent"])
        self.assertIn("python-pytorch", included["pacman_packages"])
        # Base linux-firmware (Mixed, excepción sin consentimiento) + PyTorch.
        self.assertEqual(included["license_summary"]["Mixed"], 2)
        # Forzar selección de GPU add-on separado con consentimiento.
        nvidia = vp.resolve_profiles(catalog, profiles, ["nvidia-gpu-compute"])
        self.assertTrue(nvidia["requires_explicit_consent"])
        self.assertGreater(nvidia["license_summary"]["Proprietary"], 0)

    def test_hardware_compat_and_gpu_issues(self):
        info = make_info(
            arch="aarch64", memory_total=512 * 1024**2, storage_free=1 * 1024**2, gpus=[]
        )
        issues = vp.compatibility_issues(
            vp.resolve_profiles(self.catalog, self.profiles, ["development"]),
            info,
            repo_data(),
        )
        codes = {item["code"] for item in issues}
        self.assertIn("ARCHITECTURE_INCOMPATIBLE", codes)
        self.assertIn("RAM_INSUFFICIENT", codes)
        self.assertIn("DISK_INSUFFICIENT", codes)

        catalog, profiles = vp.load_installed_system(ROOT / "profiles")
        hardware_plan = vp.resolve_profiles(catalog, profiles, ["nvidia-gpu-compute"])
        no_gpu = make_info(gpus=[])
        codes = {
            item["code"]
            for item in vp.compatibility_issues(hardware_plan, no_gpu, repo_data())
        }
        self.assertIn("GPU_REQUIRED", codes)
        amd = make_info(gpus=[{"vendor": "AMD", "vendor_id": "0x1002", "device_id": "0x7550"}])
        codes = {
            item["code"]
            for item in vp.compatibility_issues(hardware_plan, amd, repo_data())
        }
        self.assertIn("GPU_VENDOR_INCOMPATIBLE", codes)
        codes = {
            item["code"]
            for item in vp.compatibility_issues(
                hardware_plan, make_info(gpus=REAL_GPU_NVIDIA), repo_data()
            )
        }
        self.assertNotIn("GPU_REQUIRED", codes)
        self.assertNotIn("GPU_VENDOR_INCOMPATIBLE", codes)

    def test_repositories_signatures_and_multilib_exclusion(self):
        vendor_plan = vp.resolve_profiles(self.catalog, self.profiles, ["development"])
        issues = vp.compatibility_issues(
            vendor_plan, make_info(), repo_data(names=["core"], parse_errors=[])
        )
        codes = {item["code"] for item in issues}
        self.assertIn("REPOSITORY_NOT_CONFIGURED", codes)
        issues = vp.compatibility_issues(
            vendor_plan, make_info(), repo_data(names=["core", "extra"], insecure=["extra"])
        )
        self.assertIn("REPOSITORY_INSECURE", {item["code"] for item in issues})
        issues = vp.compatibility_issues(
            vendor_plan, make_info(), repo_data(parse_errors=["Include circular"])
        )
        self.assertIn("REPOSITORY_CONFIG_INVALID", {item["code"] for item in issues})

        # Zankouria ya instalado no exige repo Zankouria de producción.
        catalog, profiles = vp.load_installed_system(ROOT / "profiles")
        plan = vp.build_plan(
            catalog,
            profiles,
            ["ai-ml"],
            system_info=make_info(),
            repo_data=repo_data(names=["core", "extra"]),
            installed_packages=BASE_PACKAGES,
        )
        self.assertTrue(plan["ok"], plan["issues"])
        self.assertEqual(plan["issues"], [])
        # Si falta zankouria-base/cli y no hay repo, falla cerrado.
        plan_missing = vp.build_plan(
            catalog,
            profiles,
            ["ai-ml"],
            system_info=make_info(),
            repo_data=repo_data(names=["core", "extra"]),
            installed_packages=set(),
        )
        self.assertFalse(plan_missing["ok"])
        self.assertIn(
            "REPOSITORY_NOT_CONFIGURED", {i["code"] for i in plan_missing["issues"]}
        )

    def test_gaming_multilib_disabled_does_not_block_default(self):
        catalog, profiles = vp.load_installed_system(ROOT / "profiles")
        info = make_info(gpus=REAL_GPU_NVIDIA)
        plan = vp.build_plan(
            catalog,
            profiles,
            ["gaming"],
            system_info=info,
            repo_data=repo_data(names=["core", "extra"]),
            installed_packages=BASE_PACKAGES,
        )
        self.assertTrue(plan["ok"], plan["issues"])
        self.assertNotIn("MULTILIB_DISABLED", {i["code"] for i in plan["issues"]})
        self.assertEqual(
            plan["to_install"],
            ["gamemode", "mangohud", "vulkan-icd-loader", "vulkan-tools"],
        )
        self.assertFalse(plan["multilib"]["enabled"])
        self.assertFalse(plan["multilib"]["required"])
        self.assertIn("steam", plan["multilib"]["packages"])
        self.assertIn(
            "steam", {e["name"] for e in plan["excluded"] if e["reason"] == "not_selected"}
        )
        self.assertIn(
            ("steam", "multilib_disabled"),
            {(e["name"], e["reason"]) for e in plan["excluded_unavailable"]},
        )
        # Si el usuario pide explícitamente steam sin multilib -> falla cerrado.
        selected = vp.build_plan(
            catalog,
            profiles,
            ["gaming"],
            system_info=info,
            repo_data=repo_data(names=["core", "extra"]),
            include_optional=["steam"],
            installed_packages=BASE_PACKAGES,
        )
        self.assertFalse(selected["ok"])
        self.assertIn("MULTILIB_DISABLED", {i["code"] for i in selected["issues"]})
        self.assertNotIn("steam", selected["to_install"])
        self.assertTrue(selected["multilib"]["required"])
        # Con multilib habilitado, steam opt-in requiere consentimiento Proprietary.
        enabled = vp.build_plan(
            catalog,
            profiles,
            ["gaming"],
            system_info=info,
            repo_data=repo_data(names=["core", "extra", "multilib"]),
            include_optional=["steam"],
            installed_packages=BASE_PACKAGES,
        )
        self.assertTrue(enabled["ok"], enabled["issues"])
        self.assertIn("steam", enabled["to_install"])
        self.assertTrue(enabled["requires_explicit_consent"])
        self.assertIn("steam", enabled["proprietary_packages"])

    def test_plan_canonical_fields_and_optional_excluded(self):
        plan = vp.build_plan(
            self.catalog,
            self.profiles,
            ["development"],
            system_info=make_info(),
            repo_data=repo_data(),
            installed_packages={"base", "git"},
        )
        for key in (
            "schema_version",
            "kind",
            "ok",
            "profiles",
            "selected_profiles",
            "packages",
            "transitive_packages",
            "package_details",
            "pacman_packages",
            "upstream_packages",
            "installed",
            "already_installed",
            "new",
            "to_install",
            "excluded",
            "conflicts",
            "issues",
            "hardware_requirements",
            "architecture",
            "gpu",
            "licenses",
            "license_summary",
            "requires_explicit_consent",
            "consent",
            "multilib",
            "size",
            "repositories",
            "verification",
            "warnings",
            "documentation",
            "installed_known",
            "has_changes",
            "commands",
        ):
            self.assertIn(key, plan)
        self.assertEqual(plan["kind"], "zankouria.profile.plan")
        self.assertTrue(plan["installed_known"])
        self.assertEqual(plan["already_installed"], ["base", "git"])
        self.assertEqual(plan["to_install"], ["python", "python-pytest"])
        self.assertNotIn("gcc", plan["to_install"])
        self.assertEqual(plan["new"], plan["to_install"])
        self.assertFalse(plan["multilib"]["required"])
        self.assertEqual(plan["architecture"]["detected"], "x86_64")
        self.assertTrue(plan["architecture"]["compatible"])
        self.assertTrue(plan["verification"]["catalog_ok"])
        self.assertEqual(plan["size"]["known_packages"], 2)

        unknown = vp.build_plan(
            self.catalog,
            self.profiles,
            ["development"],
            system_info=make_info(),
            repo_data=repo_data(),
            installed_packages=None,
        )
        self.assertFalse(unknown["installed_known"])
        self.assertEqual(unknown["already_installed"], [])
        self.assertEqual(len(unknown["to_install"]), len(unknown["pacman_packages"]))

    def test_upstream_selected_fails_closed(self):
        doc = development_profile()
        doc["packages"].append(pkg("upstream-tool", "upstream", role="optional"))
        doc["warnings"] = ["Incluye upstream opcional."]
        self.write(doc)
        self.fixture.write_catalog(
            [
                catalog_entry("upstream-tool", "upstream"),
            ]
        )
        catalog = vp.load_catalog(self.fixture.root / "catalog" / "verified-packages.yaml")
        profiles = vp.load_profiles(self.fixture.root)
        plan = vp.build_plan(
            catalog,
            profiles,
            ["development"],
            system_info=make_info(),
            repo_data=repo_data(),
            include_optional=["upstream-tool"],
            installed_packages={"base"},
        )
        self.assertFalse(plan["ok"])
        self.assertIn("UPSTREAM_NOT_INSTALLABLE", {i["code"] for i in plan["issues"]})
        self.assertNotIn("upstream-tool", plan["to_install"])
        self.assertEqual(plan["upstream_packages"], [])


class TestStatePendingAndInstalledStatus(ValidatorFixtureMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.catalog = vp.load_catalog(self.fixture.root / "catalog" / "verified-packages.yaml")
        self.profiles = vp.load_profiles(self.fixture.root)

    def test_state_roundtrip_atomic_permissions_and_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "state.json"
            state = vp.empty_state()
            self.assertEqual(state["kind"], "zankouria.profile.state")
            vp.write_state(path, state)
            self.assertEqual(vp.read_state(path), state)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o755)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o644)
            path.write_text("{roto", encoding="utf-8")
            with self.assertRaises(vp.ProfileError) as ctx:
                vp.read_state(path)
            self.assertEqual(ctx.exception.code, "STATE_INVALID")
            bad = dict(state)
            bad["extra"] = True
            with self.assertRaises(vp.ProfileError) as ctx:
                vp.validate_state_document(bad)
            self.assertEqual(ctx.exception.code, "STATE_INVALID")
            missing = vp.read_state(Path(tmp) / "absent.json")
            self.assertEqual(missing["profiles"], {})

    def _record(self, pid="development", status="installed", packages=None, **overrides):
        if packages is None:
            packages = ["base", "zankouria-base", "git", "python", "python-pytest", "gcc"]
        roles = {"required": [], "recommended": [], "optional": []}
        role_by_name = {
            "base": "required",
            "zankouria-base": "required",
            "git": "required",
            "python": "required",
            "python-pytest": "recommended",
            "gcc": "optional",
        }
        for name in packages:
            roles[role_by_name.get(name, "required")].append(name)
        now = "2026-12-17T12:00:00Z"
        record = {
            "status": status,
            "created_at": now,
            "updated_at": now,
            "requested_profile": pid,
            "selection": ["base", pid],
            "packages": list(packages),
            "package_roles": roles,
            "optional_selected": roles["optional"],
            "options": {"include_optional": []},
            "consent": {
                "plan_confirmed": True,
                "mixed_accepted": False,
                "proprietary_accepted": False,
                "accepted_at": now,
                "packages": [],
            },
            "transaction": {
                "backend": "pacman",
                "status": "completed" if status == "installed" else "failed",
                "returncode": 0 if status == "installed" else 1,
                "started_at": now,
                "finished_at": now,
                "error": "",
            },
            "verification": {
                "checked_at": now,
                "present": list(packages),
                "missing": [],
            },
        }
        record.update(overrides)
        return record

    def test_installed_status_canonical_five_states(self):
        installed_all = {"base", "zankouria-base", "git", "python", "python-pytest", "gcc"}
        report = vp.installed_status(
            self.profiles, self.catalog, {"base", "zankouria-base"}, {}
        )
        by_id = {item["id"]: item for item in report}
        self.assertEqual(by_id["base"]["status"], "installed")
        self.assertEqual(by_id["development"]["status"], "not_installed")
        self.assertEqual(by_id["development"]["status_label"], "Not installed")

        # Coincidencia ambiental con paquetes de Base sin registro ni pending:
        # un perfil no-Base no se marca parcial; sigue not_installed.
        report = vp.installed_status(self.profiles, self.catalog, {"base", "git"}, {})
        dev = {item["id"]: item for item in report}["development"]
        self.assertEqual(dev["status"], "not_installed")
        self.assertIn("sin registro de selección", dev["detail"])
        # Base sí se calcula por paquetes reales: parcial si falta un required.
        base_partial = {item["id"]: item for item in report}["base"]
        self.assertEqual(base_partial["status"], "partially_installed")
        self.assertEqual(base_partial["missing"], ["zankouria-base"])

        # Todos los required+recommended sin registro -> inconsistent honesto.
        default_dev = ["git", "python", "python-pytest"]
        report = vp.installed_status(
            self.profiles,
            self.catalog,
            {"base", "zankouria-base", *default_dev},
            {},
        )
        dev = {item["id"]: item for item in report}["development"]
        self.assertEqual(dev["status"], "inconsistent")
        self.assertIn("sin registro", dev["detail"])

        # Registro installed pero faltan todos -> inconsistent.
        record = self._record()
        report = vp.installed_status(
            self.profiles, self.catalog, set(), {"development": record}
        )
        dev = {item["id"]: item for item in report}["development"]
        self.assertEqual(dev["status"], "inconsistent")

        # Desinstalación manual de un paquete -> partially_installed.
        record_installed = self._record()
        report = vp.installed_status(
            self.profiles,
            self.catalog,
            {"base", "zankouria-base", "git", "python", "python-pytest"},
            {"development": record_installed},
        )
        dev = {item["id"]: item for item in report}["development"]
        self.assertEqual(dev["status"], "partially_installed")
        self.assertEqual(dev["missing"], ["gcc"])

        # Registro pending sin paquetes -> pending; con paquetes parciales -> partial.
        pending_record = self._record(status="pending")
        pending_record["transaction"]["status"] = "pending"
        report = vp.installed_status(
            self.profiles, self.catalog, set(), {"development": pending_record}
        )
        dev = {item["id"]: item for item in report}["development"]
        self.assertEqual(dev["status"], "pending")

        pending_partial = self._record(status="pending")
        pending_partial["transaction"]["status"] = "pending"
        report = vp.installed_status(
            self.profiles, self.catalog, {"git"}, {"development": pending_partial}
        )
        dev = {item["id"]: item for item in report}["development"]
        self.assertEqual(dev["status"], "partially_installed")

        # Registro installed completo presente -> installed.
        report = vp.installed_status(
            self.profiles, self.catalog, installed_all, {"development": record_installed}
        )
        dev = {item["id"]: item for item in report}["development"]
        self.assertEqual(dev["status"], "installed")
        self.assertTrue(dev["registered"])
        self.assertEqual(dev["intent_state"], "installed")

        # Registro corrupto (campo extra / paquete desconocido) -> inconsistent.
        corrupt = dict(self._record())
        corrupt["extra"] = True
        report = vp.installed_status(
            self.profiles, self.catalog, installed_all, {"development": corrupt}
        )
        self.assertEqual(
            {item["id"]: item for item in report}["development"]["status"], "inconsistent"
        )
        unknown = self._record(packages=["base", "zankouria-base", "git", "python", "inventado"])
        report = vp.installed_status(
            self.profiles, self.catalog, installed_all, {"development": unknown}
        )
        self.assertEqual(
            {item["id"]: item for item in report}["development"]["status"], "inconsistent"
        )

        # Registro con Mixed sin consentimiento -> inconsistent.
        mixed = development_profile()
        mixed["packages"].append(pkg("mixed-pkg", "extra", "Mixed", role="optional"))
        mixed["warnings"] = ["No libre."]
        self.write(mixed)
        profiles = vp.load_profiles(self.fixture.root)
        mixed_record = self._record(packages=["base", "zankouria-base", "git", "python", "mixed-pkg"])
        report = vp.installed_status(
            profiles, self.catalog, installed_all | {"mixed-pkg"}, {"development": mixed_record}
        )
        self.assertEqual(
            {item["id"]: item for item in report}["development"]["status"], "inconsistent"
        )
        mixed_record["consent"]["mixed_accepted"] = True
        mixed_record["consent"]["packages"] = ["mixed-pkg"]
        report = vp.installed_status(
            profiles, self.catalog, installed_all | {"mixed-pkg"}, {"development": mixed_record}
        )
        self.assertEqual(
            {item["id"]: item for item in report}["development"]["status"], "installed"
        )

        with self.assertRaises(vp.ProfileError) as ctx:
            vp.installed_status(self.profiles, self.catalog, None, {})
        self.assertEqual(ctx.exception.code, "PACKAGE_QUERY_UNAVAILABLE")

    def test_no_record_real_profiles_no_false_partial_from_base_overlap(self):
        catalog, profiles = vp.load_installed_system(ROOT / "profiles")
        # Base limpio + paquetes compartidos típicos (python/git) de otros usos.
        installed = {
            "base", "linux", "mkinitcpio", "systemd", "pacman", "networkmanager",
            "wpa_supplicant", "bluez", "bluez-utils", "plasma-nm", "bluedevil",
            "linux-firmware", "sudo", "zankouria-base", "zankouria-cli",
            "firefox", "python", "git",
        }
        report = vp.installed_status(profiles, catalog, installed, {})
        by_id = {item["id"]: item for item in report}
        self.assertEqual(by_id["base"]["status"], "installed")
        for pid in (
            "development", "ai-ml", "data-engineering", "local-llm", "gaming",
            "amd-gpu-compute", "nvidia-gpu-compute", "intel-gpu-compute",
        ):
            with self.subTest(pid=pid):
                self.assertEqual(by_id[pid]["status"], "not_installed")
                self.assertNotEqual(by_id[pid]["status"], "partially_installed")

        # Add-on GPU sin registro con paquetes coincidentes -> not_installed.
        addon = profiles["nvidia-gpu-compute"]
        coincident = {"base", "linux", "cuda"} | {
            pkg["name"] for pkg in addon["packages"] if pkg["role"] == "required"
        }
        # Aunque falte recommended, presencia de required no equivale a parcial.
        report = vp.installed_status(profiles, catalog, coincident, {})
        nv = {item["id"]: item for item in report}["nvidia-gpu-compute"]
        self.assertEqual(nv["status"], "not_installed")

        # Todos los required+recommended de add-on sin registro -> inconsistent.
        all_default = {
            pkg["name"]
            for pkg in addon["packages"]
            if pkg["role"] in ("required", "recommended")
        } | {"base", "linux"}
        report = vp.installed_status(profiles, catalog, all_default, {})
        nv = {item["id"]: item for item in report}["nvidia-gpu-compute"]
        self.assertEqual(nv["status"], "inconsistent")
        self.assertIn("sin registro", nv["detail"])

        # Selección pendiente + solapamiento de Base -> pending (no partial).
        pending = {
            "schema_version": "1.0",
            "kind": "zankouria.profile-selection",
            "status": "pending",
            "source": "archinstall",
            "created_at": "2026-12-17T00:00:00Z",
            "profiles": ["development"],
            "options": {"include_optional": False},
            "notes": "pendiente",
        }
        report = vp.installed_status(profiles, catalog, installed, {}, pending_selection=pending)
        dev = {item["id"]: item for item in report}["development"]
        self.assertEqual(dev["status"], "pending")
        self.assertEqual(dev["intent_state"], "pending-selection")

    def test_pending_selection_validation_and_pending_status(self):
        valid = {
            "schema_version": "1.0",
            "kind": "zankouria.profile-selection",
            "status": "pending",
            "source": "archinstall",
            "created_at": "2026-12-17T00:00:00Z",
            "profiles": ["development"],
            "options": {"include_optional": False},
            "notes": "pendiente",
        }
        vp.validate_pending_selection_document(valid, self.profiles)
        report = vp.installed_status(
            self.profiles,
            self.catalog,
            {"base", "zankouria-base"},
            {},
            pending_selection=valid,
        )
        dev = {item["id"]: item for item in report}["development"]
        self.assertEqual(dev["status"], "pending")
        self.assertEqual(dev["intent_state"], "pending-selection")

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "selection.json"
            self.assertEqual(vp.read_pending_selection(path, self.profiles)["status"], "empty")
            path.write_text("{malo", encoding="utf-8")
            with self.assertRaises(vp.ProfileError) as ctx:
                vp.read_pending_selection(path, self.profiles)
            self.assertEqual(ctx.exception.code, "PENDING_SELECTION_INVALID")
            path.write_text(json.dumps({**valid, "profiles": ["no-existe"]}), encoding="utf-8")
            with self.assertRaises(vp.ProfileError) as ctx:
                vp.read_pending_selection(path, self.profiles)
            self.assertEqual(ctx.exception.code, "UNKNOWN_PROFILE")
            path.write_text(json.dumps({**valid, "profiles": ["development", "development"]}), encoding="utf-8")
            with self.assertRaises(vp.ProfileError) as ctx:
                vp.read_pending_selection(path, self.profiles)
            self.assertEqual(ctx.exception.code, "PENDING_SELECTION_INVALID")
            path.write_text(json.dumps({**valid, "extra": 1}), encoding="utf-8")
            with self.assertRaises(vp.ProfileError) as ctx:
                vp.read_pending_selection(path, self.profiles)
            self.assertEqual(ctx.exception.code, "PENDING_SELECTION_INVALID")
            path.write_text(json.dumps({**valid, "status": "empty"}), encoding="utf-8")
            with self.assertRaises(vp.ProfileError) as ctx:
                vp.read_pending_selection(path, self.profiles)
            self.assertEqual(ctx.exception.code, "PENDING_SELECTION_INVALID")
            path.write_text(json.dumps(valid), encoding="utf-8")
            loaded = vp.read_pending_selection(path, self.profiles)
            self.assertEqual(loaded["profiles"], ["development"])


class TestLicenseCompositionDiagnostics(unittest.TestCase):
    def test_real_profiles_composition_never_labels_nonfree_as_foss_only(self):
        catalog, profiles = vp.load_installed_system(ROOT / "profiles")
        base = vp.license_composition(profiles["base"], catalog)
        # M-11: Base declara en el manifiesto/catálogo las deps reales de
        # zankouria-base (sistema, linux-firmware Mixed, microcódigos condicionales).
        self.assertFalse(base["manifest_foss_only"])
        self.assertFalse(base["foss_only"])
        self.assertEqual(base["classification"], "Mixed/Proprietary")
        self.assertTrue(base["caveats"])
        caveat = " ".join(base["caveats"])
        self.assertIn("zankouria-base", caveat)
        self.assertIn("linux-firmware", caveat)
        self.assertIn("FOSS_POLICY", caveat)
        self.assertIn("microcódigo", caveat.lower())
        self.assertEqual(base["scope"], "manifest-declared")
        self.assertTrue(base["declared_only"])
        self.assertTrue(base["includes_system_dependencies"])
        self.assertTrue(base["includes_firmware_microcode"])
        self.assertIn("linux-firmware", base["scope_note"])
        self.assertIn("FOSS_POLICY", base["scope_note"])
        self.assertIn("microcódigo", base["scope_note"].lower())
        self.assertEqual(base["counts"]["FOSS"], 15)
        self.assertEqual(base["counts"]["Mixed"], 1)
        self.assertEqual(base["counts"]["Proprietary"], 2)
        self.assertEqual(base["counts"]["Unknown"], 0)
        self.assertEqual(base["total"], len(profiles["base"]["packages"]))
        self.assertEqual(base["default_counts"]["Proprietary"], 0)

        ai_ml = vp.license_composition(profiles["ai-ml"], catalog)
        self.assertFalse(ai_ml["foss_only"])
        self.assertTrue(ai_ml["has_nonfree"])
        self.assertEqual(ai_ml["counts"]["Mixed"], 2)
        self.assertEqual(ai_ml["classification"], "Mixed")
        self.assertIn(
            "python-pytorch",
            {item["name"] for item in ai_ml["nonfree_packages"]},
        )

        nvidia = vp.license_composition(profiles["nvidia-gpu-compute"], catalog)
        self.assertFalse(nvidia["foss_only"])
        self.assertGreater(nvidia["counts"]["Mixed"], 0)
        self.assertGreater(nvidia["counts"]["Proprietary"], 0)
        self.assertEqual(nvidia["classification"], "Mixed/Proprietary")
        self.assertIn("nvidia-utils", {item["name"] for item in nvidia["nonfree_packages"]})

        gaming = vp.license_composition(profiles["gaming"], catalog)
        self.assertFalse(gaming["foss_only"])
        self.assertEqual(gaming["classification"], "Proprietary")
        self.assertGreater(gaming["counts"]["Proprietary"], 0)

        for pid, profile in sorted(profiles.items()):
            with self.subTest(profile=pid):
                comp = vp.license_composition(profile, catalog)
                self.assertEqual(comp["total"], len(profile["packages"]))
                self.assertEqual(sum(comp["counts"].values()), comp["total"])
                expected_manifest_foss_only = (
                    comp["total"] > 0
                    and comp["counts"]["Mixed"] == 0
                    and comp["counts"]["Proprietary"] == 0
                    and comp["counts"]["Unknown"] == 0
                )
                self.assertEqual(
                    comp["manifest_foss_only"], expected_manifest_foss_only
                )
                expected_foss_only = expected_manifest_foss_only and pid != "base"
                self.assertEqual(comp["foss_only"], expected_foss_only)
                self.assertEqual(
                    comp["classification"] == "FOSS-only",
                    expected_foss_only and pid != "base",
                )
                if pid == "base":
                    self.assertFalse(comp["foss_only"])
                    self.assertTrue(comp["caveats"])
                    self.assertNotEqual(comp["classification"], "FOSS-only")
                    self.assertTrue(comp["includes_system_dependencies"])
                    self.assertTrue(comp["includes_firmware_microcode"])
                else:
                    self.assertEqual(comp["caveats"], [])
                    self.assertFalse(comp["includes_system_dependencies"])
                    self.assertFalse(comp["includes_firmware_microcode"])
                self.assertIn("linux-firmware", comp["scope_note"])
                self.assertEqual(
                    sum(comp["counts"].values()),
                    sum(comp["default_counts"].values())
                    + sum(
                        1
                        for pkg in profile["packages"]
                        if pkg["role"] == "optional"
                    ),
                )

    def test_base_scope_caveat_and_manifest_field_are_explicit(self):
        catalog, profiles = vp.load_installed_system(ROOT / "profiles")
        base = vp.license_composition(profiles["base"], catalog)
        self.assertEqual(base["counts"]["FOSS"], 15)
        self.assertEqual(base["caveats"], [vp.BASE_COMPOSITION_CAVEAT])
        self.assertIn("linux-firmware", vp.BASE_COMPOSITION_CAVEAT)
        self.assertIn("zankouria-base", vp.BASE_COMPOSITION_CAVEAT)
        self.assertIn("FOSS_POLICY", vp.BASE_COMPOSITION_CAVEAT)
        self.assertIn("microcódigo", vp.BASE_COMPOSITION_CAVEAT.lower())
        self.assertEqual(vp.composition_scope_note(), vp.COMPOSITION_SCOPE_NOTE)
        self.assertIn("Base declara explícitamente las dependencias de sistema", vp.COMPOSITION_SCOPE_NOTE)
        # Un perfil sintético no-Base todo FOSS conserva FOSS-only de manifiesto
        # pero mantiene la nota de alcance (no cubre firmware/microcódigo).
        synthetic = {
            "kind": "development",
            "id": "synthetic",
            "packages": [
                {"name": "a", "license_class": "FOSS", "role": "required"},
                {"name": "b", "license_class": "FOSS", "role": "recommended"},
            ],
        }
        comp = vp.license_composition(synthetic, None)
        self.assertTrue(comp["foss_only"])
        self.assertEqual(comp["classification"], "FOSS-only")
        self.assertEqual(comp["caveats"], [])
        self.assertIn("FOSS_POLICY", comp["scope_note"])
        # Base sintética sin paquetes nonfree también lleva excepción de firmware.
        synthetic_base = dict(synthetic, kind="base", id="base")
        base_comp = vp.license_composition(synthetic_base, None)
        self.assertTrue(base_comp["manifest_foss_only"])
        self.assertFalse(base_comp["foss_only"])
        self.assertNotEqual(base_comp["classification"], "FOSS-only")
        self.assertTrue(base_comp["caveats"])

    def test_base_profile_manifest_corrects_firmware_contradiction(self):
        catalog, profiles = vp.load_installed_system(ROOT / "profiles")
        base = profiles["base"]
        self.assertTrue(base["default_enabled"])
        self.assertEqual(base["kind"], "base")
        self.assertEqual(len(base["packages"]), 18)
        self.assertEqual(
            sum(1 for pkg in base["packages"] if pkg["license_class"] == "FOSS"), 15
        )
        self.assertEqual(
            {pkg["name"] for pkg in base["packages"] if pkg["license_class"] == "Mixed"},
            {"linux-firmware"},
        )
        self.assertEqual(
            {pkg["name"] for pkg in base["packages"] if pkg["license_class"] == "Proprietary"},
            {"intel-ucode", "amd-ucode"},
        )
        self.assertEqual(
            {pkg["name"] for pkg in base["packages"] if pkg["role"] == "optional"},
            {"intel-ucode", "amd-ucode"},
        )
        doc = yaml.safe_load(
            (ROOT / "profiles" / "base" / "profile.yaml").read_text(encoding="utf-8")
        )
        self.assertEqual(doc["id"], "base")
        self.assertTrue(doc["warnings"])
        blob = " ".join(
            [
                doc["description"],
                *[pkg["justification"] for pkg in doc["packages"]],
                *doc["hardware_requirements"]["notes"],
            ]
        )
        self.assertNotIn("No incluye linux-firmware", blob)
        self.assertNotIn("no incluye linux-firmware", blob.lower())
        self.assertIn("linux-firmware", blob)
        self.assertIn("zankouria-base", blob)
        self.assertIn("FOSS_POLICY", blob)
        self.assertIn("microcódigo", blob.lower())
        self.assertIn("16 paquetes required", blob)
        self.assertIn("15 FOSS", blob)
        for name in (
            "linux-firmware",
            "intel-ucode",
            "amd-ucode",
            "wpa_supplicant",
            "bluez",
            "bluez-utils",
            "plasma-nm",
            "bluedevil",
        ):
            self.assertIn(name, catalog)
        self.assertEqual(catalog["linux-firmware"]["license_class"], "Mixed")
        self.assertEqual(catalog["intel-ucode"]["license_class"], "Proprietary")
        self.assertEqual(catalog["amd-ucode"]["license_class"], "Proprietary")
        vp.validate_profile_document(doc, directory_name="base")
        self.assertEqual(vp.catalog_composition(catalog)["Unknown"], 0)

    def test_composition_unknown_fallback_and_catalog_precedence(self):
        catalog = {
            "good": {"license_class": "Mixed"},
            "bad": {"license_class": "NoExiste"},
        }
        profile = {
            "packages": [
                {"name": "good", "source": "extra", "license_class": "FOSS", "role": "required"},
                {"name": "missing", "source": "extra", "license_class": "FOSS", "role": "optional"},
                {"name": "missing2", "source": "extra", "role": "optional"},
                {"name": "bad", "source": "extra", "license_class": "Proprietary", "role": "recommended"},
            ]
        }
        comp = vp.license_composition(profile, catalog)
        self.assertEqual(
            comp["counts"],
            {"FOSS": 1, "Mixed": 1, "Proprietary": 1, "Unknown": 1},
        )
        self.assertEqual(
            comp["default_counts"],
            {"FOSS": 0, "Mixed": 1, "Proprietary": 1, "Unknown": 0},
        )
        self.assertEqual(comp["unknown_packages"], ["missing2"])
        self.assertEqual(
            {item["name"] for item in comp["nonfree_packages"]},
            {"good", "bad"},
        )
        self.assertFalse(comp["foss_only"])
        self.assertEqual(comp["classification"], "Mixed/Proprietary/Unknown")

        empty = vp.license_composition({"packages": []}, catalog)
        self.assertEqual(empty["total"], 0)
        self.assertFalse(empty["foss_only"])
        self.assertEqual(empty["classification"], "Unknown")
        malformed = vp.license_composition({"packages": "no-lista"}, None)
        self.assertEqual(malformed["total"], 0)
        self.assertFalse(malformed["foss_only"])

        unknown = vp.license_composition(
            {"packages": [{"name": "x", "role": "required"}]}, None
        )
        self.assertEqual(unknown["counts"]["Unknown"], 1)
        self.assertFalse(unknown["foss_only"])
        self.assertEqual(unknown["classification"], "Unknown")
        self.assertEqual(unknown["unknown_packages"], ["x"])
        self.assertEqual(unknown["scope"], "manifest-declared")
        self.assertTrue(unknown["declared_only"])
        self.assertIn("linux-firmware", unknown["scope_note"])

    def test_catalog_composition_real_and_invalid_entries_unknown(self):
        catalog, _ = vp.load_installed_system(ROOT / "profiles")
        counts = vp.catalog_composition(catalog)
        self.assertEqual(sum(counts.values()), len(catalog))
        self.assertEqual(counts["Unknown"], 0)
        self.assertGreater(counts["FOSS"], 0)
        self.assertGreater(counts["Mixed"], 0)
        self.assertGreater(counts["Proprietary"], 0)
        mixed = vp.catalog_composition(
            {
                "a": {"license_class": "FOSS"},
                "b": {"license_class": "Nope"},
                "c": None,
                "d": {"license_class": "Unknown"},
            }
        )
        self.assertEqual(
            mixed, {"FOSS": 1, "Mixed": 0, "Proprietary": 0, "Unknown": 3}
        )


if __name__ == "__main__":
    unittest.main()
