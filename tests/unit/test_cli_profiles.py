import builtins
import copy
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages/tools/zankouria-cli"))

from zankourialib import cli, profiles, system  # noqa: E402


def make_info(**overrides):
    base = dict(
        distro="Zankouria Linux 0.1 (Alpha)",
        version="0.1.0",
        kernel="7.3.0",
        arch="x86_64",
        cpu="CPU X",
        cores=8,
        memory_total=8 * 1024**3,
        memory_available=4 * 1024**3,
        storage_total=100 * 1024**3,
        storage_free=50 * 1024**3,
        desktop="KDE",
        session="wayland",
        pacman="Pacman v7",
        plasma="plasmashell 6.5",
        gpus=[],
    )
    base.update(overrides)
    return system.SystemInfo(**base)


def catalog_entry(name, source="extra", license_class="FOSS", license_raw=None):
    return {
        "name": name,
        "source": source,
        "license_class": license_class,
        "license_raw": license_raw or ["MIT"],
        "version_checked": "1.0-1",
        "checked_at": "2026-12-17",
        "url": f"https://archlinux.org/packages/{source}/x86_64/{name}/",
        "installed_size_bytes": 1234,
        "notes": "fixture",
    }


def pkg(name, source="extra", license_class="FOSS", role="required", **extra):
    data = {
        "name": name,
        "source": source,
        "license_class": license_class,
        "role": role,
        "dependencies": [],
        "hardware_conditions": [],
        "justification": f"Herramienta de prueba {name}.",
    }
    data.update(extra)
    return data


def hardware(**overrides):
    data = {
        "architectures": ["x86_64"],
        "min_ram_gb": 1,
        "min_disk_gb": 4,
        "requires_gpu": False,
        "gpu_vendors": [],
        "notes": [],
    }
    data.update(overrides)
    return data


def base_profile():
    return {
        "schema_version": "1.0",
        "id": "base",
        "name": "Base",
        "description": "Sistema base mínimo.",
        "kind": "base",
        "default_enabled": True,
        "depends_on": [],
        "conflicts_with": [],
        "packages": [pkg("base", "core")],
        "hardware_requirements": hardware(),
        "warnings": [],
        "documentation": ["profiles/README.md"],
    }


def development_profile():
    return {
        "schema_version": "1.0",
        "id": "development",
        "name": "Development",
        "description": "Herramientas de desarrollo.",
        "kind": "development",
        "default_enabled": False,
        "depends_on": ["base"],
        "conflicts_with": [],
        "packages": [
            pkg("git", "extra", justification="Control de versiones."),
            pkg("python", "core", justification="Intérprete Python."),
            pkg("python-pytest", "extra", role="recommended", justification="Pruebas."),
        ],
        "hardware_requirements": hardware(min_ram_gb=4, min_disk_gb=10),
        "warnings": [],
        "documentation": ["profiles/README.md"],
    }


class ProfileFixture:
    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "profiles"
        (self.root / "catalog").mkdir(parents=True)
        self.write_catalog([])

    def cleanup(self):
        self._tmp.cleanup()

    def write_catalog(self, extra_entries=None):
        entries = [
            catalog_entry("base", "core"),
            catalog_entry("git", "extra"),
            catalog_entry("python", "core"),
            catalog_entry("python-pytest", "extra"),
            catalog_entry("gcc", "extra"),
            catalog_entry("python-pip", "extra"),
            catalog_entry("multilib-pkg", "multilib"),
            catalog_entry("upstream-tool", "upstream"),
            catalog_entry("nvidia-open-dkms", "extra", "Mixed", ["MIT", "GPL-2.0-only"]),
            catalog_entry("nvidia-utils", "extra", "Proprietary", ["LicenseRef-NVIDIA"]),
            catalog_entry("mixed-pkg", "extra", "Mixed", ["MIT", "LicenseRef-NoLibre"]),
            catalog_entry("proprietary-pkg", "extra", "Proprietary", ["LicenseRef-Propietaria"]),
        ]
        if extra_entries:
            entries.extend(extra_entries)
        by_name = {}
        for entry in entries:
            by_name[entry["name"]] = entry
        data = {
            "schema_version": "1.0",
            "checked_at": "2026-12-17",
            "sources": [
                {
                    "name": "fixture",
                    "url": "https://archlinux.org/packages/",
                    "accessed": "2026-12-17",
                }
            ],
            "packages": list(by_name.values()),
        }
        (self.root / "catalog" / "verified-packages.yaml").write_text(
            yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )

    def write_profile(self, data, directory=None):
        target = self.root / (directory or data["id"])
        target.mkdir(parents=True, exist_ok=True)
        (target / "profile.yaml").write_text(
            yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )

    def write_base_and_dev(self):
        self.write_profile(base_profile())
        self.write_profile(development_profile())


class TestProfilesValidation(unittest.TestCase):
    def setUp(self):
        self.fixture = ProfileFixture()
        self.addCleanup(self.fixture.cleanup)

    def _assert_error(self, code, fn, *args, **kwargs):
        with self.assertRaises(profiles.ProfileError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    def test_load_list_and_show(self):
        self.fixture.write_base_and_dev()
        items = profiles.list_profiles(self.fixture.root)
        self.assertEqual([item["id"] for item in items], ["base", "development"])
        dev = profiles.get_profile(self.fixture.root, "development")
        self.assertEqual(dev["kind"], "development")
        self.assertFalse(dev["default_enabled"])
        self.assertEqual(dev["depends_on"], ["base"])
        text = profiles.format_profile_detail(dev)
        self.assertIn("Perfil: development", text)
        self.assertIn("git [required]", text)
        self._assert_error(
            "UNKNOWN_PROFILE",
            profiles.get_profile,
            self.fixture.root,
            "no-existe",
        )

    def test_missing_profiles_dir_and_empty_list(self):
        self.assertEqual(profiles.list_profiles("/nonexistent/profiles"), [])
        self.assertEqual(profiles.installed_profiles("/nonexistent/profiles"), [])
        self._assert_error(
            "PROFILES_DIR_MISSING",
            profiles.resolve_profiles,
            self.fixture.root / "missing",
            ["development"],
        )

    def test_schema_and_identity_errors(self):
        bad = base_profile()
        bad["schema_version"] = "9.9"
        self.fixture.write_profile(bad)
        self._assert_error(
            "UNSUPPORTED_SCHEMA_VERSION", profiles.list_profiles, self.fixture.root
        )
        bad = base_profile()
        bad["id"] = "otro"
        self.fixture.write_profile(bad, directory="base")
        self._assert_error("PROFILE_ID_MISMATCH", profiles.list_profiles, self.fixture.root)
        self.fixture.write_profile(base_profile())
        bad = development_profile()
        bad["default_enabled"] = True
        self.fixture.write_profile(bad)
        self._assert_error("PROFILE_INVALID", profiles.list_profiles, self.fixture.root)

    def test_duplicate_unknown_and_aur_packages(self):
        self.fixture.write_catalog()
        self.fixture.write_profile(base_profile())
        dup = development_profile()
        dup["packages"].append(pkg("git", "extra"))
        self.fixture.write_profile(dup)
        self._assert_error("DUPLICATE_PACKAGE", profiles.list_profiles, self.fixture.root)

        self.fixture.write_profile(
            {
                **development_profile(),
                "packages": [pkg("git", "extra", license_class="Unknown")],
            }
        )
        self._assert_error("LICENSE_UNKNOWN_FORBIDDEN", profiles.list_profiles, self.fixture.root)

        self.fixture.write_profile(
            {
                **development_profile(),
                "packages": [pkg("git", "AUR revisado")],
            }
        )
        self._assert_error("SOURCE_NOT_ADMISSIBLE", profiles.list_profiles, self.fixture.root)

        self.fixture.write_profile(
            {
                **development_profile(),
                "packages": [pkg("upstream-tool", "upstream", role="required")],
                "warnings": ["upstream"],
            }
        )
        self._assert_error("SOURCE_NOT_ADMISSIBLE", profiles.list_profiles, self.fixture.root)

    def test_multilib_and_mixed_proprietary_rules(self):
        self.fixture.write_catalog()
        self.fixture.write_profile(base_profile())
        multi = development_profile()
        multi["packages"] = [pkg("multilib-pkg", "multilib")]
        self.fixture.write_profile(multi)
        self._assert_error("WARNINGS_REQUIRED", profiles.list_profiles, self.fixture.root)
        multi["warnings"] = ["Paquete de multilib."]
        self.fixture.write_profile(multi)
        self._assert_error("MULTILIB_WARNING_REQUIRED", profiles.list_profiles, self.fixture.root)

        multi["warnings"] = ["Debes habilitar [multilib] en pacman.conf antes de instalar."]
        self.fixture.write_profile(multi)
        self.assertEqual(
            profiles.get_profile(self.fixture.root, "development")["packages"][0]["source"],
            "multilib",
        )

        mixed = development_profile()
        mixed["packages"] = [
            pkg("mixed-pkg", "extra", "Mixed"),
            pkg("proprietary-pkg", "extra", "Proprietary"),
        ]
        mixed["warnings"] = []
        self.fixture.write_profile(mixed)
        self._assert_error("WARNINGS_REQUIRED", profiles.list_profiles, self.fixture.root)
        mixed["warnings"] = ["Incluye paquetes no libres; requiere consentimiento explícito."]
        self.fixture.write_profile(mixed)
        resolved = profiles.resolve_profiles(self.fixture.root, ["development"])
        self.assertTrue(resolved["requires_explicit_consent"])
        self.assertEqual(resolved["license_summary"]["Mixed"], 1)
        self.assertEqual(resolved["license_summary"]["Proprietary"], 1)
        self.assertEqual(len(resolved["nonfree_packages"]), 2)

    def test_catalog_missing_and_mismatch(self):
        self.fixture.write_profile(base_profile())
        self.fixture.write_profile(development_profile())
        (self.fixture.root / "catalog" / "verified-packages.yaml").unlink()
        self.assertEqual(
            [item["id"] for item in profiles.list_profiles(self.fixture.root)],
            ["base", "development"],
        )
        self._assert_error(
            "CATALOG_MISSING",
            profiles.resolve_profiles,
            self.fixture.root,
            ["development"],
        )
        self.fixture.write_catalog()
        self.fixture.write_catalog(
            [catalog_entry("git", "core")]  # catálogo dice core, perfil dice extra
        )
        self._assert_error(
            "PACKAGE_METADATA_CONFLICT",
            profiles.resolve_profiles,
            self.fixture.root,
            ["development"],
        )
        self.fixture.write_catalog()
        self.fixture.write_profile(
            {**development_profile(), "packages": [pkg("inventado", "extra")]}
        )
        self._assert_error(
            "PACKAGE_NOT_VERIFIED",
            profiles.resolve_profiles,
            self.fixture.root,
            ["development"],
        )

    def test_gpu_addon_rules(self):
        self.fixture.write_catalog()
        self.fixture.write_profile(base_profile())
        addon = {
            **development_profile(),
            "id": "nvidia-gpu-compute",
            "name": "NVIDIA",
            "kind": "gpu-compute",
            "hardware_requirements": hardware(
                requires_gpu=True, gpu_vendors=["nvidia"], min_disk_gb=20
            ),
            "packages": [
                pkg("nvidia-open-dkms", "extra", "Mixed"),
                pkg("nvidia-utils", "extra", "Proprietary"),
            ],
            "warnings": ["Requiere consentimiento explícito por componentes no libres."],
            "gpu_addon": {
                "vendor": "nvidia",
                "compute_stack": "cuda",
                "driver_auto_install": True,
                "requires_explicit_consent": True,
                "driver_packages": ["nvidia-open-dkms", "nvidia-utils"],
            },
        }
        self.fixture.write_profile(addon, directory="addons/nvidia-gpu-compute")
        self._assert_error("DRIVER_AUTO_INSTALL_FORBIDDEN", profiles.list_profiles, self.fixture.root)
        addon["gpu_addon"]["driver_auto_install"] = False
        self.fixture.write_profile(addon, directory="addons/nvidia-gpu-compute")
        self.assertEqual(
            profiles.get_profile(self.fixture.root, "nvidia-gpu-compute")["kind"],
            "gpu-compute",
        )
        outside = development_profile()
        outside["packages"] = [pkg("nvidia-utils", "extra", "Proprietary")]
        outside["warnings"] = ["No libre."]
        self.fixture.write_profile(outside)
        self._assert_error(
            "GPU_PACKAGE_OUTSIDE_ADDON", profiles.list_profiles, self.fixture.root
        )

    def test_duplicate_profile_id(self):
        self.fixture.write_profile(base_profile())
        self.fixture.write_profile(development_profile())
        self.fixture.write_profile(development_profile(), directory="addons/development")
        self._assert_error("DUPLICATE_PROFILE_ID", profiles.list_profiles, self.fixture.root)

    def test_pyyaml_missing_fails_closed(self):
        self.fixture.write_base_and_dev()
        with mock.patch.object(profiles, "yaml", None):
            self._assert_error("PYYAML_MISSING", profiles.list_profiles, self.fixture.root)


class TestProfilesResolution(unittest.TestCase):
    def setUp(self):
        self.fixture = ProfileFixture()
        self.addCleanup(self.fixture.cleanup)
        self.fixture.write_base_and_dev()

    def test_resolve_includes_base_and_dedups(self):
        self.fixture.write_profile(
            {
                **development_profile(),
                "id": "ai-ml",
                "name": "AI/ML",
                "kind": "ai-ml",
                "depends_on": ["base", "development"],
                "packages": [
                    pkg("git", "extra", role="optional"),
                    pkg("gcc", "extra", role="recommended"),
                ],
                "hardware_requirements": hardware(min_ram_gb=8, min_disk_gb=15),
            }
        )
        resolved = profiles.resolve_profiles(self.fixture.root, ["ai-ml"])
        self.assertEqual(resolved["profiles"], ["base", "ai-ml", "development"])
        self.assertEqual(
            [item["name"] for item in resolved["packages"]["required"]],
            ["base", "git", "python"],
        )
        self.assertEqual(
            [item["name"] for item in resolved["packages"]["recommended"]],
            ["gcc", "python-pytest"],
        )
        self.assertEqual(resolved["packages"]["optional"], [])
        self.assertEqual(resolved["hardware_requirements"]["min_ram_gb"], 8)
        self.assertEqual(resolved["hardware_requirements"]["min_disk_gb"], 15)

    def test_unknown_conflict_cycle_and_arch(self):
        with self.assertRaises(profiles.ProfileError) as ctx:
            profiles.resolve_profiles(self.fixture.root, ["no-existe"])
        self.assertEqual(ctx.exception.code, "UNKNOWN_PROFILE")

        self.fixture.write_profile(
            {
                **development_profile(),
                "id": "gaming",
                "name": "Gaming",
                "kind": "gaming",
                "depends_on": ["base"],
                "conflicts_with": ["development"],
            }
        )
        with self.assertRaises(profiles.ProfileError) as ctx:
            profiles.resolve_profiles(self.fixture.root, ["development", "gaming"])
        self.assertEqual(ctx.exception.code, "PROFILE_CONFLICT")

        self.fixture.write_profile(
            {
                **development_profile(),
                "id": "cycle-a",
                "name": "A",
                "kind": "development",
                "depends_on": ["base", "cycle-b"],
            }
        )
        self.fixture.write_profile(
            {
                **development_profile(),
                "id": "cycle-b",
                "name": "B",
                "kind": "development",
                "depends_on": ["base", "cycle-a"],
            }
        )
        with self.assertRaises(profiles.ProfileError) as ctx:
            profiles.resolve_profiles(self.fixture.root, ["cycle-a"])
        self.assertEqual(ctx.exception.code, "DEPENDENCY_CYCLE")

        self.fixture.write_profile(
            {
                **development_profile(),
                "id": "missing-dep",
                "name": "Missing",
                "kind": "development",
                "depends_on": ["base", "fantasma"],
            }
        )
        with self.assertRaises(profiles.ProfileError) as ctx:
            profiles.resolve_profiles(self.fixture.root, ["missing-dep"])
        self.assertEqual(ctx.exception.code, "UNKNOWN_DEPENDENCY")

        self.fixture.write_profile(
            {
                **development_profile(),
                "id": "arm",
                "name": "ARM",
                "kind": "development",
                "hardware_requirements": hardware(architectures=["aarch64"]),
            }
        )
        with self.assertRaises(profiles.ProfileError) as ctx:
            profiles.resolve_profiles(self.fixture.root, ["arm"])
        self.assertEqual(ctx.exception.code, "ARCHITECTURE_INCOMPATIBLE")

    def test_compatibility_hardware(self):
        info = make_info(memory_total=2 * 1024**3, storage_free=5 * 1024**3)
        result = profiles.check_profiles(self.fixture.root, ["development"], info, {"names": ["core", "extra"]})
        self.assertFalse(result["ok"])
        codes = {issue["code"] for issue in result["issues"]}
        self.assertIn("RAM_INSUFFICIENT", codes)
        self.assertIn("DISK_INSUFFICIENT", codes)
        text = profiles.format_check_result(result)
        self.assertIn("INCOMPATIBLE", text)
        self.assertIn("ERROR[RAM_INSUFFICIENT]", text)

        result = profiles.check_profiles(
            self.fixture.root,
            ["development"],
            make_info(arch="aarch64"),
            {"names": ["core", "extra"]},
        )
        self.assertIn(
            "ARCHITECTURE_INCOMPATIBLE", {issue["code"] for issue in result["issues"]}
        )
        ok = profiles.check_profiles(
            self.fixture.root, ["development"], make_info(), {"names": ["core", "extra"]}
        )
        self.assertTrue(ok["ok"])

    def test_gpu_and_multilib_checks(self):
        gpu_profile = {
            **development_profile(),
            "id": "gpu",
            "name": "GPU",
            "kind": "gpu-compute",
            "hardware_requirements": hardware(
                requires_gpu=True, gpu_vendors=["nvidia"], min_disk_gb=20
            ),
            "packages": [pkg("nvidia-open-dkms", "extra", "Mixed")],
            "warnings": ["No libre; consentimiento explícito."],
            "gpu_addon": {
                "vendor": "nvidia",
                "compute_stack": "cuda",
                "driver_auto_install": False,
                "requires_explicit_consent": True,
                "driver_packages": [],
            },
        }
        self.fixture.write_profile(gpu_profile)
        result = profiles.check_profiles(
            self.fixture.root,
            ["gpu"],
            make_info(gpus=[]),
            {"names": ["core", "extra"]},
        )
        self.assertIn("GPU_REQUIRED", {issue["code"] for issue in result["issues"]})
        result = profiles.check_profiles(
            self.fixture.root,
            ["gpu"],
            make_info(gpus=[{"vendor": "AMD", "vendor_id": "0x1002"}]),
            {"names": ["core", "extra"]},
        )
        self.assertIn(
            "GPU_VENDOR_INCOMPATIBLE", {issue["code"] for issue in result["issues"]}
        )
        ok = profiles.check_profiles(
            self.fixture.root,
            ["gpu"],
            make_info(gpus=[{"vendor": "NVIDIA", "vendor_id": "0x10de"}]),
            {"names": ["core", "extra"]},
        )
        self.assertTrue(ok["ok"])

        multi = development_profile()
        multi["packages"] = [pkg("multilib-pkg", "multilib")]
        multi["warnings"] = ["Habilita [multilib] en pacman.conf manualmente."]
        self.fixture.write_profile(multi)
        blocked = profiles.check_profiles(
            self.fixture.root,
            ["development"],
            make_info(),
            {"names": ["core", "extra"]},
        )
        self.assertIn("MULTILIB_DISABLED", {issue["code"] for issue in blocked["issues"]})
        allowed = profiles.check_profiles(
            self.fixture.root,
            ["development"],
            make_info(),
            {"names": ["core", "extra", "multilib"]},
        )
        self.assertTrue(allowed["ok"])

    def test_plan_diff_and_no_changes(self):
        with mock.patch.object(profiles, "_installed_package_names", return_value={"base", "git"}):
            plan = profiles.plan_profiles(
                self.fixture.root,
                ["development"],
                make_info(),
                {"names": ["core", "extra"]},
            )
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["already_installed"], ["base", "git"])
        self.assertEqual(plan["to_install"], ["python", "python-pytest"])
        self.assertEqual(
            plan["commands"],
            ["sudo pacman -S --needed -- python python-pytest"],
        )
        self.assertTrue(plan["has_changes"])
        text = profiles.format_plan(plan)
        self.assertIn("Se instalarían (pacman): python, python-pytest", text)
        self.assertIn("no se aplican cambios", text)

        with mock.patch.object(
            profiles, "_installed_package_names", return_value={"base", "git", "python", "python-pytest"}
        ):
            unchanged = profiles.plan_profiles(
                self.fixture.root,
                ["development"],
                make_info(),
                {"names": ["core", "extra"]},
            )
        self.assertFalse(unchanged["has_changes"])
        self.assertEqual(unchanged["to_install"], [])
        self.assertEqual(unchanged["commands"], [])
        self.assertIn("Sin cambios de paquetes", profiles.format_plan(unchanged))

        with mock.patch.object(profiles, "_installed_package_names", return_value=None):
            unknown = profiles.plan_profiles(
                self.fixture.root,
                ["development"],
                make_info(),
                {"names": ["core", "extra"]},
            )
        self.assertFalse(unknown["installed_known"])
        self.assertEqual(unknown["to_install"], ["base", "git", "python", "python-pytest"])


class TestProfileCLI(unittest.TestCase):
    def setUp(self):
        self.fixture = ProfileFixture()
        self.addCleanup(self.fixture.cleanup)
        self.fixture.write_base_and_dev()

    def _run_cli(self, argv, info=None, repo_names=None, installed=None, input_side_effect=None):
        info = info or make_info()
        repo = {"names": repo_names or ["core", "extra"]}
        out, err = io.StringIO(), io.StringIO()
        patches = [
            mock.patch.object(cli.system, "collect", return_value=info),
            mock.patch.object(cli, "repo_summary", return_value=repo),
            mock.patch.object(profiles, "_installed_package_names", return_value=installed),
        ]
        if input_side_effect is not None:
            patches.append(mock.patch.object(builtins, "input", side_effect=input_side_effect))
        with redirect_stdout(out), redirect_stderr(err):
            for patch in patches:
                patch.start()
            try:
                code = cli.main(argv)
            finally:
                for patch in reversed(patches):
                    patch.stop()
        return code, out.getvalue(), err.getvalue()

    def test_list_show_json_and_unknown(self):
        code, out, err = self._run_cli(
            ["profile", "list", "--profiles-dir", str(self.fixture.root)]
        )
        self.assertEqual(code, 0)
        self.assertIn("base (Base)", out)
        self.assertIn("development (Development)", out)
        code, out, err = self._run_cli(
            ["profile", "list", "--json", "--profiles-dir", str(self.fixture.root)]
        )
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertEqual([item["id"] for item in payload["profiles"]], ["base", "development"])

        code, out, err = self._run_cli(
            ["profile", "show", "development", "--profiles-dir", str(self.fixture.root)]
        )
        self.assertEqual(code, 0)
        self.assertIn("Perfil: development", out)
        code, out, err = self._run_cli(
            ["profile", "show", "desconocido", "--json", "--profiles-dir", str(self.fixture.root)]
        )
        self.assertEqual(code, 1)
        self.assertIn("ERROR[UNKNOWN_PROFILE]", err)
        self.assertEqual(json.loads(out)["error"]["code"], "UNKNOWN_PROFILE")

    def test_check_plan_and_errors_json(self):
        code, out, err = self._run_cli(
            [
                "profile",
                "check",
                "development",
                "--profiles-dir",
                str(self.fixture.root),
            ],
            repo_names=["core", "extra"],
        )
        self.assertEqual(code, 0)
        self.assertIn("Compatibilidad: OK", out)

        code, out, err = self._run_cli(
            [
                "profile",
                "check",
                "development",
                "--profiles-dir",
                str(self.fixture.root),
            ],
            info=make_info(memory_total=512 * 1024**2),
        )
        self.assertEqual(code, 1)
        self.assertIn("INCOMPATIBLE", out)
        self.assertIn("RAM_INSUFFICIENT", out)

        code, out, err = self._run_cli(
            [
                "profile",
                "plan",
                "development",
                "--json",
                "--profiles-dir",
                str(self.fixture.root),
            ],
            installed={"base", "git"},
        )
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["to_install"], ["python", "python-pytest"])
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["schema_version"], "1.0")
        self.assertEqual(payload["profiles"], ["base", "development"])
        self.assertIsInstance(payload["packages"]["required"], list)
        self.assertIn("name", payload["packages"]["required"][0])
        self.assertIn("FOSS", payload["license_summary"])

        code, out, err = self._run_cli(
            [
                "profile",
                "plan",
                "fantasma",
                "--json",
                "--profiles-dir",
                str(self.fixture.root),
            ]
        )
        self.assertEqual(code, 1)
        self.assertIn("UNKNOWN_PROFILE", err)
        self.assertFalse(json.loads(out)["ok"])

    def test_install_confirmation_yes_and_no(self):
        from zankourialib import profiles as profile_module

        calls = []
        real_apply = profile_module.StrategicBackend.apply

        def spy(self, plan, *, confirmed):
            calls.append(confirmed)
            return real_apply(self, plan, confirmed=confirmed)

        with mock.patch.object(profile_module.StrategicBackend, "apply", spy):
            code, out, err = self._run_cli(
                [
                    "profile",
                    "install",
                    "development",
                    "--profiles-dir",
                    str(self.fixture.root),
                ],
                installed={"base", "git"},
                input_side_effect=["s\n"],
            )
        self.assertEqual(code, 0)
        self.assertEqual(calls, [True])
        self.assertIn("Backend: strategic-dry-run · modo: dry-run", out)
        self.assertIn("no se ejecutaron cambios", out)
        self.assertIn("Comando previsto (NO ejecutado)", out)
        self.assertIn("Cambios aplicados: 0", out)
        self.assertIn("python", out)

        calls.clear()
        with mock.patch.object(profile_module.StrategicBackend, "apply", spy):
            code, out, err = self._run_cli(
                [
                    "profile",
                    "install",
                    "development",
                    "--profiles-dir",
                    str(self.fixture.root),
                ],
                installed={"base", "git"},
                input_side_effect=["n\n"],
            )
        self.assertEqual(code, 1)
        self.assertEqual(calls, [])
        self.assertIn("Operación cancelada", out)
        self.assertNotIn("Comando previsto (NO ejecutado)", out)

        with mock.patch.object(profile_module.StrategicBackend, "apply", spy):
            code, out, err = self._run_cli(
                [
                    "profile",
                    "install",
                    "development",
                    "--profiles-dir",
                    str(self.fixture.root),
                ],
                installed={"base", "git"},
                input_side_effect=EOFError(),
            )
        self.assertEqual(code, 1)
        self.assertIn("Operación cancelada", out)
        self.assertEqual(calls, [])

    def test_install_no_changes_and_incompatible(self):
        from zankourialib import profiles as profile_module

        calls = []
        real_apply = profile_module.StrategicBackend.apply

        def spy(self, plan, *, confirmed):
            calls.append(confirmed)
            return real_apply(self, plan, confirmed=confirmed)

        with mock.patch.object(profile_module.StrategicBackend, "apply", spy):
            code, out, err = self._run_cli(
                [
                    "profile",
                    "install",
                    "development",
                    "--profiles-dir",
                    str(self.fixture.root),
                ],
                installed={"base", "git", "python", "python-pytest"},
                input_side_effect=AssertionError("no debe pedir confirmación sin cambios"),
            )
        self.assertEqual(code, 0)
        self.assertIn("Sin cambios que aplicar", out)
        self.assertEqual(calls, [])

        with mock.patch.object(profile_module.StrategicBackend, "apply", spy):
            code, out, err = self._run_cli(
                [
                    "profile",
                    "install",
                    "development",
                    "--profiles-dir",
                    str(self.fixture.root),
                ],
                info=make_info(arch="aarch64"),
                installed={"base", "git"},
                input_side_effect=AssertionError("no debe pedir confirmación incompatible"),
            )
        self.assertEqual(code, 1)
        self.assertIn("Instalación rechazada", out)
        self.assertIn("ARCHITECTURE_INCOMPATIBLE", out)
        self.assertEqual(calls, [])

    def test_backend_refuses_without_confirmation(self):
        backend = profiles.StrategicBackend()
        with self.assertRaises(profiles.ProfileError) as ctx:
            backend.apply({"commands": ["sudo pacman -S x"]}, confirmed=False)
        self.assertEqual(ctx.exception.code, "CONFIRMATION_REQUIRED")
        result = backend.apply({"commands": ["sudo pacman -S x"]}, confirmed=True)
        self.assertFalse(result["applied"])
        self.assertEqual(result["mode"], "dry-run")
        self.assertEqual(result["commands"], ["sudo pacman -S x"])

    def test_installed_report_and_command(self):
        state = Path(self.fixture._tmp.name) / "state"
        state.mkdir()
        (state / "development.json").write_text("{}", encoding="utf-8")
        report = profiles.installed_report(
            self.fixture.root, state_dir=state, installed_packages={"base", "git"}
        )
        by_id = {item["id"]: item for item in report}
        self.assertEqual(by_id["base"]["status"], "complete")
        self.assertEqual(by_id["development"]["status"], "registered")
        self.assertTrue(by_id["development"]["registered"])
        self.assertEqual(by_id["development"]["packages_present"], 1)
        self.assertEqual(by_id["development"]["packages_required"], 2)
        text = profiles.format_installed_report(report, str(state))
        self.assertIn("development: registered", text)

        partial = profiles.installed_report(
            self.fixture.root, state_dir=state, installed_packages={"base", "git"}
        )[1]
        self.assertEqual(partial["status"], "registered")
        (state / "development.json").unlink()
        partial = profiles.installed_report(
            self.fixture.root, state_dir=state, installed_packages={"base", "git"}
        )[1]
        self.assertEqual(partial["status"], "partial")
        absent = profiles.installed_report(
            self.fixture.root, state_dir=state, installed_packages={"base"}
        )[1]
        self.assertEqual(absent["status"], "absent")

        code, out, err = self._run_cli(
            [
                "profile",
                "installed",
                "--json",
                "--profiles-dir",
                str(self.fixture.root),
                "--state-dir",
                str(state),
            ],
            installed={"base", "git", "python", "python-pytest"},
        )
        self.assertEqual(code, 0)
        payload = json.loads(out)
        by_id = {item["id"]: item for item in payload["profiles"]}
        self.assertEqual(by_id["development"]["status"], "complete")
        with mock.patch.object(
            profiles,
            "_installed_package_names",
            return_value={"base", "git", "python", "python-pytest"},
        ):
            detected = [item["id"] for item in profiles.installed_profiles(self.fixture.root)]
        self.assertIn("base", detected)
        self.assertIn("development", detected)

    def test_parser_profile_commands(self):
        parser = cli.build_parser()
        self.assertEqual(parser.parse_args(["profile", "list"]).profile_command, "list")
        self.assertEqual(
            parser.parse_args(["profile", "install", "development"]).profile_ids,
            ["development"],
        )
        self.assertEqual(parser.parse_args(["profile"]).profile_command, None)


if __name__ == "__main__":
    unittest.main()
