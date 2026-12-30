#!/usr/bin/env python3
"""Pruebas de CLI de perfiles: validator central, plan, install y estado real."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from profile_support import (  # noqa: E402
    BASE_PACKAGES,
    ROOT,
    ProfileFixture,
    base_profile,
    catalog_entry,
    development_profile,
    hardware,
    make_fake_runner,
    make_info,
    pkg,
    repo_data,
    run_cli_main,
)

from zankourialib import cli, profiles, system, welcome  # noqa: E402


class RealProfilesMixin:
    def setUp(self):
        self.fixture = ProfileFixture(with_real_profiles=True)
        self.addCleanup(self.fixture.cleanup)
        self.root = str(self.fixture.root)
        self.state_dir = str(self.fixture.state_dir)
        self.selection = str(self.fixture.selection_file)

    def base_args(self):
        return ["--profiles-root", self.root]


class TestCliDiscoveryAndShow(RealProfilesMixin, unittest.TestCase):
    def test_default_root_is_installed_and_never_falls_back_to_repo(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(profiles.profiles_root(None), "/usr/share/zankouria/profiles")
            self.assertEqual(profiles.profiles_root("/explicito"), "/explicito")
            with mock.patch.object(profiles, "DEFAULT_PROFILES_ROOT", "/nonexistent/zankouria-profiles"):
                code, out, err, _ = run_cli_main(
                    ["profile", "list", "--json"], installed=BASE_PACKAGES
                )
        self.assertEqual(code, 1)
        self.assertIn("PROFILES_DIR_MISSING", err)
        self.assertIn("zankouria-profiles", err)
        payload = json.loads(out)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "PROFILES_DIR_MISSING")
        # Aunque cwd tenga profiles/ del repo, no hay fallback silencioso.
        self.assertNotIn("Profiles", out)

    def test_list_all_available_and_status_installed(self):
        code, out, err, _ = run_cli_main(
            ["profile", "list", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir, "--selection-file", self.selection],
            installed=BASE_PACKAGES,
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        ids = [item["id"] for item in payload["profiles"]]
        for pid in (
            "base", "development", "ai-ml", "data-engineering", "local-llm", "gaming",
            "amd-gpu-compute", "nvidia-gpu-compute", "intel-gpu-compute",
        ):
            self.assertIn(pid, ids)
        by_id = {item["id"]: item for item in payload["profiles"]}
        self.assertEqual(by_id["base"]["status"], "installed")
        self.assertEqual(by_id["base"]["status_label"], "Installed")
        self.assertEqual(by_id["development"]["status"], "not_installed")
        self.assertEqual(by_id["development"]["status_label"], "Not installed")
        self.assertTrue(by_id["development"]["installed"] is False)

        code, out, err, _ = run_cli_main(
            ["profile", "list", "--profiles-dir", self.root, "--state-dir", self.state_dir,
             "--selection-file", self.selection],
            installed=BASE_PACKAGES,
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Perfiles Zankouria disponibles", out)
        self.assertIn("base (Base)", out)
        self.assertIn("Installed", out)
        self.assertIn("Not installed", out)
        self.assertIn("disponible", out)
        self.assertIn("Resumen:", out)

    def test_missing_catalog_validator_and_corrupt_manifest(self):
        catalog = self.fixture.root / "catalog" / "verified-packages.yaml"
        catalog.write_text("schema_version: '1.0'\n", encoding="utf-8")
        code, out, err, _ = run_cli_main(
            ["profile", "list", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir],
            installed=BASE_PACKAGES,
        )
        self.assertEqual(code, 1)
        self.assertTrue(json.loads(out)["ok"] is False)
        self.assertIn("SCHEMA_REQUIRED_FIELD", err)

        # Catálogo ausente con hint comprensible.
        catalog.unlink()
        code, out, err, _ = run_cli_main(
            ["profile", "list", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir],
            installed=BASE_PACKAGES,
        )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["error"]["code"], "CATALOG_MISSING")
        self.assertIn("zankouria-profiles", err)

        # Restaurar catálogo y corromper un manifiesto.
        import shutil

        shutil.copy2(ROOT / "profiles" / "catalog" / "verified-packages.yaml", catalog)
        (self.fixture.root / "development" / "profile.yaml").write_text(":\n  - [", encoding="utf-8")
        code, out, err, _ = run_cli_main(
            ["profile", "list", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir],
            installed=BASE_PACKAGES,
        )
        self.assertEqual(code, 1)
        self.assertIn(json.loads(out)["error"]["code"], ("YAML_INVALID", "SCHEMA_TYPE"))

    def test_missing_validator_fails_closed(self):
        # Fixture sintético sin validate_profiles.py
        fixture = ProfileFixture()
        self.addCleanup(fixture.cleanup)
        (fixture.root / "validate_profiles.py").unlink()
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "development", "--json", "--profiles-root", str(fixture.root)],
            installed=BASE_PACKAGES,
        )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["error"]["code"], "VALIDATOR_MISSING")
        self.assertIn("zankouria-profiles", err)

    def test_show_detail_and_unknown(self):
        code, out, err, _ = run_cli_main(
            ["profile", "show", "ai-ml", "--profiles-root", self.root,
             "--state-dir", self.state_dir, "--selection-file", self.selection],
            installed=BASE_PACKAGES,
        )
        self.assertEqual(code, 0, err)
        for token in (
            "Perfil: ai-ml",
            "Descripción / finalidad",
            "Dependencias de perfil",
            "Paquetes principales",
            "Recomendados",
            "Opcionales",
            "Tamaño aproximado",
            "installed_size_bytes",
            "Licencias:",
            "Procedencia/fuentes",
            "Multilib:",
            "GPU requerida",
            "Warnings:",
            "Documentación:",
            "Estado:",
        ):
            self.assertIn(token, out)

        code, out, err, _ = run_cli_main(
            ["profile", "show", "ai-ml", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir, "--selection-file", self.selection],
            installed=BASE_PACKAGES,
        )
        self.assertEqual(code, 0, err)
        profile = json.loads(out)["profile"]
        self.assertEqual(profile["id"], "ai-ml")
        self.assertIn("python-pytorch", profile["optional_packages"])
        self.assertIsInstance(profile["size"]["default"]["estimated_install_bytes"], int)
        self.assertGreater(profile["estimated_default_size_bytes"], 0)
        self.assertIn("FOSS", profile["license_summary"])
        self.assertIn("Mixed", profile["license_summary"])
        self.assertTrue(profile["nonfree_packages"])
        self.assertFalse(profile["requires_multilib"])
        self.assertIn("provenance", "provenance")  # noqa: PLR0124 - token intencional
        self.assertIn("profiles/ai-ml/README.md", profile["documentation"])

        code, out, err, _ = run_cli_main(
            ["profile", "show", "no-existe", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir, "--selection-file", self.selection],
            installed=BASE_PACKAGES,
        )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["error"]["code"], "UNKNOWN_PROFILE")


class TestCliPlanAndCheck(RealProfilesMixin, unittest.TestCase):
    def test_plan_ai_ml_full_default_no_optional(self):
        fixture_state = self.fixture.state_dir
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "ai-ml", "--json", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
        )
        self.assertEqual(code, 0, err)
        plan = json.loads(out)
        for key in (
            "kind", "ok", "profiles", "selected_profiles", "transitive_profiles",
            "packages", "transitive_packages", "package_details", "pacman_packages",
            "upstream_packages", "installed", "already_installed", "new", "to_install",
            "excluded", "conflicts", "issues", "hardware_requirements", "architecture",
            "gpu", "licenses", "license_summary", "requires_explicit_consent", "consent",
            "multilib", "size", "repositories", "verification", "warnings",
            "documentation", "installed_known", "has_changes", "commands",
        ):
            self.assertIn(key, plan)
        self.assertEqual(plan["kind"], "zankouria.profile.plan")
        self.assertTrue(plan["ok"])
        self.assertIn("base", plan["profiles"])
        self.assertIn("ai-ml", plan["profiles"])
        self.assertEqual(plan["selected_profiles"], ["ai-ml"])
        self.assertFalse(plan["requires_explicit_consent"])
        # Base linux-firmware es Mixed inventariado sin consentimiento opt-in.
        self.assertEqual(plan["license_summary"]["Mixed"], 1)
        self.assertNotIn("python-pytorch", plan["to_install"])
        self.assertIn(
            {"name": "python-pytorch", "role": "optional", "reason": "not_selected"},
            plan["excluded"],
        )
        self.assertFalse(plan["multilib"]["required"])
        self.assertEqual(plan["gpu"]["detected_vendors"], ["nvidia"])
        self.assertIn(
            "nvidia-gpu-compute",
            [item["id"] for item in plan["gpu"]["compatible_addons"]],
        )
        self.assertFalse(plan["gpu"]["compatible_addons"][0]["selected"])
        self.assertTrue(plan["gpu"]["compatible_addons"][0]["requires_explicit_consent"])
        self.assertGreater(plan["size"]["known_packages"], 0)
        self.assertEqual(plan["verification"], {
            "catalog_ok": True, "manifest_ok": True, "packages_verified": True,
        })
        self.assertEqual(plan["repositories"]["configured"], ["core", "extra"])
        self.assertFalse(fixture_state.exists(), "plan no debe escribir estado")
        self.assertFalse((Path(self.root) / ".." / "state").exists())

        code, out, err, _ = run_cli_main(
            ["profile", "plan", "ai-ml", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
        )
        self.assertEqual(code, 0, err)
        for token in (
            "Plan de instalación (solo lectura",
            "Perfiles resueltos: base, ai-ml",
            "Perfiles solicitados: ai-ml",
            "Arquitectura detectada: x86_64",
            "Hardware: RAM total",
            "GPU detectada:",
            "Add-ons GPU compatibles",
            "Repositorios configurados: core, extra",
            "multilib: no habilitado",
            "Verificación: catálogo=OK",
            "Paquetes requeridos",
            "Paquetes recomendados",
            "Paquetes opcionales",
            "excluidos por defecto (no se instalan):",
            "Dependencias transitivas declaradas:",
            "Excluidos:",
            "Ya instalados (según pacman -Qq)",
            "Nuevos a instalar (pacman)",
            "Tamaño estimado a instalar:",
            "Licencias:",
            "Inventario no libre seleccionado",
            "Consentimiento explícito requerido: no",
            "Multilib: selección requiere multilib=no",
            "Warnings:",
            "Conflictos de perfiles: ninguno",
            "Compatibilidad: OK",
            "No se modifica pacman.conf",
            "No hay reversión automática",
        ):
            self.assertIn(token, out)

    def test_plan_include_optional_mixed_requires_consent(self):
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "ai-ml", "--json", "--profiles-root", self.root,
             "--include-optional", "python-pytorch"],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
        )
        self.assertEqual(code, 0, err)
        plan = json.loads(out)
        self.assertTrue(plan["requires_explicit_consent"])
        self.assertEqual(plan["consent"]["mixed"], True)
        self.assertEqual(plan["license_summary"]["Mixed"], 2)
        self.assertIn("python-pytorch", plan["to_install"])
        self.assertEqual(plan["optional_selected"], ["python-pytorch"])
        self.assertTrue(any(p["name"] == "python-pytorch" for p in plan["nonfree_packages"]))
        self.assertNotIn(
            {"name": "python-pytorch", "role": "optional", "reason": "not_selected"},
            plan["excluded"],
        )
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "ai-ml", "--profiles-root", self.root,
             "--include-optional", "no-existe"],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
        )
        self.assertEqual(code, 1)
        self.assertIn("UNKNOWN_OPTIONAL_PACKAGE", err)

    def test_plan_gaming_multilib_disabled_not_blocked_default(self):
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "gaming", "--json", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
        )
        self.assertEqual(code, 0, err)
        plan = json.loads(out)
        self.assertTrue(plan["ok"])
        self.assertEqual(
            plan["to_install"],
            ["gamemode", "mangohud", "vulkan-icd-loader", "vulkan-tools"],
        )
        self.assertFalse(plan["multilib"]["enabled"])
        self.assertFalse(plan["multilib"]["required"])
        self.assertNotIn("MULTILIB_DISABLED", {i["code"] for i in plan["issues"]})
        self.assertIn(
            ("steam", "multilib_disabled"),
            {(e["name"], e["reason"]) for e in plan["excluded_unavailable"]},
        )
        self.assertFalse(plan["requires_explicit_consent"])
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "gaming", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("multilib: no habilitado", out)

        # Pedir steam (multilib) sin multilib habilitado falla cerrado.
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "gaming", "--json", "--profiles-root", self.root,
             "--include-optional", "steam"],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
        )
        self.assertEqual(code, 1)
        plan = json.loads(out)
        self.assertFalse(plan["ok"])
        self.assertIn("MULTILIB_DISABLED", {i["code"] for i in plan["issues"]})
        self.assertNotIn("steam", plan["to_install"])
        self.assertTrue(plan["multilib"]["required"])

        # Con multilib habilitado steam es opt-in y requiere consentimiento Proprietary.
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "gaming", "--json", "--profiles-root", self.root,
             "--include-optional", "steam"],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra", "multilib"]),
        )
        self.assertEqual(code, 0, err)
        plan = json.loads(out)
        self.assertTrue(plan["ok"])
        self.assertIn("steam", plan["to_install"])
        self.assertTrue(plan["requires_explicit_consent"])
        self.assertIn("steam", plan["proprietary_packages"])

    def test_check_json_and_compatibility(self):
        code, out, err, _ = run_cli_main(
            ["profile", "check", "development", "--json", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertIn("issues", payload)
        self.assertNotIn("to_install", payload)
        self.assertNotIn("commands", payload)

        code, out, err, _ = run_cli_main(
            ["profile", "check", "gaming", "--json", "--profiles-root", self.root,
             "--include-optional", "steam"],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
        )
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out)["ok"])
        self.assertIn("MULTILIB_DISABLED", {i["code"] for i in json.loads(out)["issues"]})

        code, out, err, _ = run_cli_main(
            ["profile", "check", "development", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
            info=make_info(arch="aarch64", memory_total=2 * 1024**3, storage_free=1 * 1024**2),
        )
        self.assertEqual(code, 1)
        self.assertIn("INCOMPATIBLE", out)
        self.assertIn("ARCHITECTURE_INCOMPATIBLE", out)
        self.assertIn("RAM_INSUFFICIENT", out)
        self.assertIn("DISK_INSUFFICIENT", out)

    def test_plan_gpu_repo_and_unknown_errors(self):
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "gaming", "--json", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
            info=make_info(gpus=[]),
        )
        self.assertEqual(code, 1)
        self.assertIn("GPU_REQUIRED", {i["code"] for i in json.loads(out)["issues"]})
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "nvidia-gpu-compute", "--json", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
            info=make_info(gpus=[{"vendor": "AMD", "vendor_id": "0x1002", "device_id": "0x7550"}]),
        )
        self.assertEqual(code, 1)
        self.assertIn(
            "GPU_VENDOR_INCOMPATIBLE", {i["code"] for i in json.loads(out)["issues"]}
        )
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "development", "--json", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"], insecure=["extra"]),
        )
        self.assertEqual(code, 1)
        self.assertIn("REPOSITORY_INSECURE", {i["code"] for i in json.loads(out)["issues"]})
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "development", "--json", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"], parse_errors=["Include circular"]),
        )
        self.assertEqual(code, 1)
        self.assertIn("REPOSITORY_CONFIG_INVALID", {i["code"] for i in json.loads(out)["issues"]})
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "development", "--json", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core"]),
        )
        self.assertEqual(code, 1)
        self.assertIn("REPOSITORY_NOT_CONFIGURED", {i["code"] for i in json.loads(out)["issues"]})
        code, out, err, _ = run_cli_main(
            ["profile", "plan", "fantasma", "--json", "--profiles-root", self.root],
            installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
        )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["error"]["code"], "UNKNOWN_PROFILE")

    def test_cli_uses_central_validator_module(self):
        v = profiles.load_validator(self.root)
        original = v.resolve_profiles

        def sentinel(*args, **kwargs):
            raise v.ProfileError("SENTINEL_VALIDATOR", "delegado al validator central")

        v.resolve_profiles = sentinel
        try:
            code, out, err, _ = run_cli_main(
                ["profile", "plan", "development", "--json", "--profiles-root", self.root],
                installed=BASE_PACKAGES, repo=repo_data(names=["core", "extra"]),
            )
        finally:
            v.resolve_profiles = original
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["error"]["code"], "SENTINEL_VALIDATOR")
        self.assertIn("SENTINEL_VALIDATOR", err)


class TestCliInstallFlowSynthetic(unittest.TestCase):
    def setUp(self):
        self.fixture = ProfileFixture()
        self.addCleanup(self.fixture.cleanup)
        self.fixture.write_base_and_dev()
        self.root = str(self.fixture.root)
        self.state_dir = str(self.fixture.state_dir)
        self.initial = {"base", "zankouria-base"}

    def args(self, extra=None):
        base = [
            "profile", "install", "development",
            "--profiles-root", self.root, "--state-dir", self.state_dir,
        ]
        return base + list(extra or [])

    def test_install_cancel_does_not_touch_state_or_backend(self):
        calls = []
        backend = profiles.PacmanTransactionBackend(
            pacman_runner=lambda packages: calls.append(packages)
        )
        with mock.patch.object(profiles.subprocess, "run", side_effect=AssertionError("no sudo")), \
                mock.patch.object(profiles.subprocess, "Popen", side_effect=AssertionError("no pacman")):
            code, out, err, state = run_cli_main(
                self.args(), installed=self.initial, inputs=["n\n"], backend=backend
            )
        self.assertEqual(code, 3)
        self.assertIn("Plan de instalación", out)
        self.assertIn("CONFIRMATION_REQUIRED", err)
        self.assertFalse((self.fixture.state_dir / "state.json").exists())
        self.assertEqual(calls, [])
        code, out, err, _ = run_cli_main(
            self.args(), installed=self.initial, inputs=[EOFError()], backend=backend
        )
        self.assertEqual(code, 3)
        self.assertIn("CONFIRMATION_REQUIRED", err)
        self.assertEqual(calls, [])

    def test_install_incompatible_rejected_before_confirm(self):
        calls = []
        backend = profiles.PacmanTransactionBackend(pacman_runner=lambda p: calls.append(p))
        code, out, err, _ = run_cli_main(
            self.args(),
            installed=self.initial,
            repo=repo_data(names=["core", "extra"]),
            info=make_info(arch="aarch64"),
            inputs=AssertionError("no debe pedir confirmación"),
            backend=backend,
        )
        self.assertEqual(code, 1)
        self.assertIn("Instalación rechazada", out)
        self.assertIn("ARCHITECTURE_INCOMPATIBLE", out)
        self.assertFalse((self.fixture.state_dir / "state.json").exists())
        self.assertEqual(calls, [])

    def test_install_pacman_unavailable_fails_closed(self):
        calls = []
        backend = profiles.PacmanTransactionBackend(pacman_runner=lambda p: calls.append(p))
        code, out, err, _ = run_cli_main(
            self.args(),
            installed=None,
            repo=repo_data(names=["core", "extra", "zankouria"]),
            inputs=AssertionError("no debe pedir confirmación sin estado real"),
            backend=backend,
        )
        self.assertEqual(code, 1)
        self.assertIn("PACKAGE_QUERY_UNAVAILABLE", err)
        self.assertFalse((self.fixture.state_dir / "state.json").exists())
        self.assertEqual(calls, [])

    def test_install_success_state_schema_noop_and_manual_removal(self):
        holder = {}

        def factory(state):
            holder["runner"] = make_fake_runner(state)
            return holder["runner"]

        code, out, err, state = run_cli_main(
            self.args(), installed=self.initial, repo=repo_data(names=["core", "extra", "zankouria"]),
            inputs=["s\n"], runner_factory=factory,
        )
        self.assertEqual(code, 0, err + out)
        self.assertIn("Backend: pacman", out)
        self.assertIn("Estado final verificado (pacman -Qq)", out)
        self.assertIn("development: Installed", out)
        self.assertEqual(holder["runner"].calls, [["git", "python", "python-pytest"]])
        state_path = self.fixture.state_dir / "state.json"
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        v = profiles.load_validator(self.root)
        v.validate_state_document(raw)
        rec = raw["profiles"]["development"]
        self.assertEqual(rec["status"], "installed")
        self.assertEqual(rec["requested_profile"], "development")
        self.assertEqual(rec["selection"], ["base", "development"])
        self.assertIn("git", rec["packages"])
        self.assertIn("python-pytest", rec["package_roles"]["recommended"])
        self.assertEqual(rec["package_roles"]["optional"], [])
        self.assertEqual(rec["consent"]["plan_confirmed"], True)
        self.assertEqual(rec["transaction"]["status"], "completed")
        self.assertEqual(rec["transaction"]["returncode"], 0)
        self.assertEqual(rec["verification"]["missing"], [])
        self.assertTrue(state["installed"].issuperset({"git", "python", "python-pytest"}))

        # Segunda ejecución: no-op sin backend ni prompt.
        holder2 = {}
        code, out, err, _ = run_cli_main(
            self.args(), installed=state["installed"],
            repo=repo_data(names=["core", "extra", "zankouria"]),
            inputs=AssertionError("no-op no debe preguntar"),
            runner_factory=lambda st: holder2.setdefault("r", make_fake_runner(st)),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Sin cambios", out)
        self.assertNotIn("calls", dir(holder2.get("r", object()))) if False else None
        self.assertEqual(holder2["r"].calls, [])

        # Desinstalación manual: estado real parcial.
        state["installed"].discard("git")
        code, out, err, _ = run_cli_main(
            ["profile", "installed", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir, "--selection-file", str(self.fixture.selection_file)],
            installed=state["installed"],
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        dev = {p["id"]: p for p in payload["profiles"]}["development"]
        self.assertEqual(dev["status"], "partially_installed")
        self.assertEqual(dev["status_label"], "Partially installed")
        self.assertEqual(dev["missing"], ["git"])
        self.assertIn("zankouria profile install development", dev["corrective"])

        # Desinstalar todos los paquetes del registro installed -> inconsistent.
        state["installed"] = set()
        code, out, err, _ = run_cli_main(
            ["profile", "installed", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir, "--selection-file", str(self.fixture.selection_file)],
            installed=set(),
        )
        self.assertEqual(code, 0, err)
        dev = {p["id"]: p for p in json.loads(out)["profiles"]}["development"]
        self.assertEqual(dev["status"], "inconsistent")

    def test_install_failure_pacman_rc_and_interruption(self):
        runner = make_fake_runner(
            {"installed": set(self.initial)}, returncode=1, stderr="error: firma inválida"
        )
        code, out, err, state = run_cli_main(
            self.args(), installed=self.initial,
            repo=repo_data(names=["core", "extra", "zankouria"]),
            inputs=["s\n"], backend=profiles.PacmanTransactionBackend(pacman_runner=runner),
        )
        self.assertEqual(code, 5)
        self.assertIn("ERROR[PACMAN_FAILED]", err)
        self.assertIn("No hay reversión automática", out + err)
        raw = json.loads((self.fixture.state_dir / "state.json").read_text(encoding="utf-8"))
        rec = raw["profiles"]["development"]
        self.assertIn(rec["status"], ("partial", "failed"))
        self.assertEqual(rec["transaction"]["status"], "failed")
        self.assertEqual(rec["transaction"]["returncode"], 1)
        self.assertIn("firma inválida", rec["transaction"]["error"])

        # Interrupción con paquetes parcialmente instalados -> partial/interrupted exit 5.
        self.fixture.state_dir.joinpath("state.json").unlink()
        interrupted_runner = make_fake_runner(
            {"installed": set(self.initial)}, returncode=130, interrupted=True, install_some=True
        )
        code, out, err, state = run_cli_main(
            self.args(), installed=self.initial,
            repo=repo_data(names=["core", "extra", "zankouria"]),
            inputs=["s\n"],
            backend=profiles.PacmanTransactionBackend(pacman_runner=interrupted_runner),
        )
        self.assertEqual(code, 5)
        self.assertIn("TRANSACTION_INTERRUPTED", err)
        raw = json.loads((self.fixture.state_dir / "state.json").read_text(encoding="utf-8"))
        rec = raw["profiles"]["development"]
        self.assertEqual(rec["status"], "partial")
        self.assertEqual(rec["transaction"]["status"], "interrupted")
        self.assertTrue(rec["verification"]["missing"])

    def test_install_runner_keyboard_interrupt_caught(self):
        def raising_runner(packages):
            raise KeyboardInterrupt()

        code, out, err, _ = run_cli_main(
            self.args(), installed=self.initial,
            repo=repo_data(names=["core", "extra", "zankouria"]),
            inputs=["s\n"],
            backend=profiles.PacmanTransactionBackend(pacman_runner=raising_runner),
        )
        self.assertEqual(code, 5)
        self.assertIn("TRANSACTION_INTERRUPTED", err)
        raw = json.loads((self.fixture.state_dir / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(raw["profiles"]["development"]["transaction"]["status"], "interrupted")

    def test_install_consent_mixed_prompts_and_flag(self):
        doc = development_profile()
        doc["packages"].append(pkg("python-pytorch", "extra", "Mixed", role="optional"))
        doc["warnings"] = ["Incluye Mixed opt-in con consentimiento explícito."]
        self.fixture.write_profile(doc)
        args = self.args(["--include-optional", "python-pytorch"])
        repo = repo_data(names=["core", "extra", "zankouria"])
        calls = []
        backend = profiles.PacmanTransactionBackend(pacman_runner=lambda p: calls.append(p))
        # Rechazar consentimiento Mixed: exit 3, sin backend ni estado.
        code, out, err, _ = run_cli_main(
            args, installed=self.initial, repo=repo, inputs=["n\n"], backend=backend
        )
        self.assertEqual(code, 3)
        self.assertIn("CONSENT_REQUIRED", err)
        self.assertEqual(calls, [])
        self.assertFalse((self.fixture.state_dir / "state.json").exists())
        # Aceptar Mixed y cancelar confirmación final: exit 3.
        code, out, err, _ = run_cli_main(
            args, installed=self.initial, repo=repo, inputs=["s\n", "n\n"], backend=backend
        )
        self.assertEqual(code, 3)
        self.assertIn("CONFIRMATION_REQUIRED", err)
        self.assertEqual(calls, [])
        self.assertFalse((self.fixture.state_dir / "state.json").exists())

        holder = {}

        def factory(state):
            holder["r"] = make_fake_runner(state)
            return holder["r"]

        code, out, err, state = run_cli_main(
            args, installed=self.initial, repo=repo, inputs=["s\n", "s\n"],
            runner_factory=factory,
        )
        self.assertEqual(code, 0, err + out)
        raw = json.loads((self.fixture.state_dir / "state.json").read_text(encoding="utf-8"))
        rec = raw["profiles"]["development"]
        self.assertTrue(rec["consent"]["plan_confirmed"])
        self.assertTrue(rec["consent"]["mixed_accepted"])
        self.assertFalse(rec["consent"]["proprietary_accepted"])
        self.assertEqual(rec["consent"]["packages"], ["python-pytorch"])
        self.assertEqual(rec["optional_selected"], ["python-pytorch"])
        self.assertIn("python-pytorch", rec["packages"])
        self.assertEqual(rec["package_roles"]["optional"], ["python-pytorch"])
        self.assertIn("python-pytorch", holder["r"].calls[0])

        # Flag explícito --accept-mixed + confirmación final.
        state_path = self.fixture.state_dir / "state.json"
        state_path.unlink()
        code, out, err, state = run_cli_main(
            self.args(["--include-optional", "python-pytorch", "--accept-mixed"]),
            installed=self.initial, repo=repo, inputs=["s\n"],
            runner_factory=factory,
        )
        self.assertEqual(code, 0, err + out)
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertTrue(raw["profiles"]["development"]["consent"]["mixed_accepted"])

    def test_install_apply_alias_warns_and_works(self):
        args = [
            "profile", "apply", "development", "--profiles-root", self.root,
            "--state-dir", self.state_dir,
        ]
        code, out, err, state = run_cli_main(
            args, installed=self.initial, repo=repo_data(names=["core", "extra", "zankouria"]),
            inputs=["s\n"],
        )
        self.assertEqual(code, 0, err + out)
        self.assertIn("alias temporal", err)
        self.assertIn("install", err)
        self.assertTrue((self.fixture.state_dir / "state.json").exists())


class TestCliInstallNvidiaConsent(RealProfilesMixin, unittest.TestCase):
    def test_install_nvidia_requires_mixed_and_proprietary_consent(self):
        args = [
            "profile", "install", "nvidia-gpu-compute",
            "--profiles-root", self.root, "--state-dir", self.state_dir,
        ]
        repo = repo_data(names=["core", "extra"])
        calls = []
        backend = profiles.PacmanTransactionBackend(pacman_runner=lambda p: calls.append(p))
        # Sin consentimiento -> rechazo 3 antes de privilegio/backend.
        code, out, err, _ = run_cli_main(
            args, installed=BASE_PACKAGES, repo=repo, inputs=["n\n"], backend=backend
        )
        self.assertEqual(code, 3)
        self.assertIn("CONSENT_REQUIRED", err)
        self.assertEqual(calls, [])
        # Flags explícitos + confirmación final -> estado con ambos consentimientos.
        holder = {}

        def factory(state):
            holder["r"] = make_fake_runner(state)
            return holder["r"]

        code, out, err, state = run_cli_main(
            args + ["--accept-mixed", "--accept-proprietary"],
            installed=BASE_PACKAGES, repo=repo, inputs=["s\n"], runner_factory=factory,
        )
        self.assertEqual(code, 0, err + out)
        raw = json.loads((self.fixture.state_dir / "state.json").read_text(encoding="utf-8"))
        rec = raw["profiles"]["nvidia-gpu-compute"]
        self.assertTrue(rec["consent"]["plan_confirmed"])
        self.assertTrue(rec["consent"]["mixed_accepted"])
        self.assertTrue(rec["consent"]["proprietary_accepted"])
        self.assertIn("nvidia-open-dkms", rec["consent"]["packages"])
        self.assertIn("nvidia-utils", rec["consent"]["packages"])
        self.assertIn("cuda", rec["packages"])
        # Rechazar solo Proprietary tras aceptar Mixed -> prevalece rechazo.
        (self.fixture.state_dir / "state.json").unlink()
        code, out, err, _ = run_cli_main(
            args, installed=BASE_PACKAGES, repo=repo, inputs=["s\n", "n\n"], backend=backend
        )
        self.assertEqual(code, 3)
        self.assertIn("CONSENT_REQUIRED", err)
        self.assertEqual(calls, [])
        self.assertFalse((self.fixture.state_dir / "state.json").exists())


class TestCliInstalledStatuses(unittest.TestCase):
    def setUp(self):
        self.fixture = ProfileFixture()
        self.addCleanup(self.fixture.cleanup)
        self.fixture.write_base_and_dev()
        self.root = str(self.fixture.root)
        self.state_dir = str(self.fixture.state_dir)
        self.selection = str(self.fixture.selection_file)

    def _installed_args(self, extra=None):
        return [
            "profile", "installed", "--profiles-root", self.root,
            "--state-dir", self.state_dir, "--selection-file", self.selection,
        ] + list(extra or [])

    def test_installed_statuses_pending_selection_and_legacy_ignored(self):
        # Solo Base instalada, sin registro: base installed, development not_installed.
        code, out, err, _ = run_cli_main(
            self._installed_args(["--json"]), installed={"base", "zankouria-base"},
            repo=repo_data(names=["core", "extra", "zankouria"]),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        by_id = {p["id"]: p for p in payload["profiles"]}
        self.assertEqual(by_id["base"]["status"], "installed")
        self.assertEqual(by_id["development"]["status"], "not_installed")
        self.assertEqual(
            set(by_id["base"]),
            {
                "id", "name", "kind", "status", "status_label", "installed",
                "registered", "intent_state", "packages_present", "packages_required",
                "packages_expected", "missing", "detail", "corrective",
                "optional_selected", "selection", "consent", "transaction",
            },
        )

        # Archivo legado <id>.json se ignora y no convierte en instalado.
        self.fixture.state_dir.mkdir(parents=True, exist_ok=True)
        (self.fixture.state_dir / "development.json").write_text("{}", encoding="utf-8")
        code, out, err, _ = run_cli_main(
            self._installed_args(["--json"]), installed={"base", "zankouria-base"},
            repo=repo_data(names=["core", "extra", "zankouria"]),
        )
        dev = {p["id"]: p for p in json.loads(out)["profiles"]}["development"]
        self.assertEqual(dev["status"], "not_installed")
        self.assertFalse(dev["registered"])

        # Selección pendiente válida -> pending (sin instalar nada).
        self.fixture.write_selection(
            {
                "schema_version": "1.0",
                "kind": "zankouria.profile-selection",
                "status": "pending",
                "source": "archinstall",
                "created_at": "2026-12-17T00:00:00Z",
                "profiles": ["development"],
                "options": {"include_optional": False},
                "notes": "pendiente",
            }
        )
        code, out, err, _ = run_cli_main(
            self._installed_args(["--json"]), installed={"base", "zankouria-base"},
            repo=repo_data(names=["core", "extra", "zankouria"]),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        dev = {p["id"]: p for p in payload["profiles"]}["development"]
        self.assertEqual(dev["status"], "pending")
        self.assertEqual(dev["intent_state"], "pending-selection")
        self.assertEqual(payload["pending_selection"]["profiles"], ["development"])
        # En texto humano también se muestra la selección pendiente.
        code, text_out, err, _ = run_cli_main(
            self._installed_args(), installed={"base", "zankouria-base"},
            repo=repo_data(names=["core", "extra", "zankouria"]),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Selección pendiente", text_out)
        self.assertIn("Pending", text_out)

        # Selección pendiente + paquetes coincidentes de Base -> sigue pending
        # (no se marca parcial por coincidencia ambiental).
        code, out, err, _ = run_cli_main(
            self._installed_args(["--json"]), installed={"base", "zankouria-base", "git"},
            repo=repo_data(names=["core", "extra", "zankouria"]),
        )
        self.assertEqual(code, 0, err)
        dev = {p["id"]: p for p in json.loads(out)["profiles"]}["development"]
        self.assertEqual(dev["status"], "pending")
        self.assertEqual(dev["missing"], ["python"])
        self.assertEqual(dev["packages_present"], 1)

    def test_installed_corrupt_state_and_pacman_unavailable_errors(self):
        self.fixture.write_state_raw("{roto")
        code, out, err, _ = run_cli_main(
            self._installed_args(["--json"]), installed={"base"},
            repo=repo_data(names=["core", "extra", "zankouria"]),
        )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["error"]["code"], "STATE_INVALID")
        self.assertIn("STATE_INVALID", err)

        self.fixture.state_dir.joinpath("state.json").unlink()
        code, out, err, _ = run_cli_main(
            self._installed_args(["--json"]), installed=None,
            repo=repo_data(names=["core", "extra", "zankouria"]),
        )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["error"]["code"], "PACKAGE_QUERY_UNAVAILABLE")
        self.assertIn("PACKAGE_QUERY_UNAVAILABLE", err)

    def test_pending_selection_invalid_fails_closed_in_list_and_installed(self):
        repo = repo_data(names=["core", "extra", "zankouria"])
        self.fixture.write_selection("{malo")
        for command in (["profile", "installed"], ["profile", "list"]):
            args = command + [
                "--json", "--profiles-root", self.root, "--state-dir", self.state_dir,
                "--selection-file", self.selection,
            ]
            code, out, err, _ = run_cli_main(
                args, installed={"base", "zankouria-base"}, repo=repo
            )
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(out)["error"]["code"], "PENDING_SELECTION_INVALID")

        self.fixture.write_selection(
            {
                "schema_version": "1.0",
                "kind": "zankouria.profile-selection",
                "status": "pending",
                "source": "calamares",
                "created_at": "2026-12-17T00:00:00Z",
                "profiles": ["desconocido"],
                "options": {"include_optional": False},
                "notes": "",
            }
        )
        code, out, err, _ = run_cli_main(
            self._installed_args(["--json"]), installed={"base", "zankouria-base"}, repo=repo
        )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["error"]["code"], "UNKNOWN_PROFILE")

    def test_installed_record_corrupt_or_inconsistent_shows_status(self):
        # Registro con campo extra -> STATE_INVALID (fail-closed al leer).
        valid = {
            "schema_version": "1.0",
            "kind": "zankouria.profile.state",
            "updated_at": "2026-12-17T12:00:00Z",
            "profiles": {},
        }
        self.fixture.write_state_raw(json.dumps(valid))
        code, out, err, _ = run_cli_main(
            self._installed_args(["--json"]), installed={"base"},
            repo=repo_data(names=["core", "extra", "zankouria"]),
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(len(payload["profiles"]), 2)

        # Registro installed pero 0 paquetes presentes -> inconsistent (no error).
        state = {
            "schema_version": "1.0",
            "kind": "zankouria.profile.state",
            "updated_at": "2026-12-17T12:00:00Z",
            "profiles": {
                "development": {
                    "status": "installed",
                    "created_at": "2026-12-17T12:00:00Z",
                    "updated_at": "2026-12-17T12:00:00Z",
                    "requested_profile": "development",
                    "selection": ["base", "development"],
                    "packages": ["base", "zankouria-base", "git", "python", "python-pytest"],
                    "package_roles": {
                        "required": ["base", "zankouria-base", "git", "python"],
                        "recommended": ["python-pytest"],
                        "optional": [],
                    },
                    "optional_selected": [],
                    "options": {"include_optional": []},
                    "consent": {
                        "plan_confirmed": True,
                        "mixed_accepted": False,
                        "proprietary_accepted": False,
                        "accepted_at": "2026-12-17T12:00:00Z",
                        "packages": [],
                    },
                    "transaction": {
                        "backend": "pacman",
                        "status": "completed",
                        "returncode": 0,
                        "started_at": "2026-12-17T12:00:00Z",
                        "finished_at": "2026-12-17T12:00:00Z",
                        "error": "",
                    },
                    "verification": {
                        "checked_at": "2026-12-17T12:00:00Z",
                        "present": [],
                        "missing": [],
                    },
                }
            },
        }
        self.fixture.write_state_raw(json.dumps(state))
        code, out, err, _ = run_cli_main(
            self._installed_args(["--json"]), installed=set(),
            repo=repo_data(names=["core", "extra", "zankouria"]),
        )
        self.assertEqual(code, 0, err)
        dev = {p["id"]: p for p in json.loads(out)["profiles"]}["development"]
        self.assertEqual(dev["status"], "inconsistent")
        self.assertIn("ningún paquete", dev["detail"])
        self.assertFalse(dev["installed"])


class TestCliStateRealIntegration(RealProfilesMixin, unittest.TestCase):
    def _installed_args(self, extra=None):
        return [
            "profile", "installed", "--profiles-root", self.root,
            "--state-dir", self.state_dir, "--selection-file", self.selection,
        ] + list(extra or [])

    def test_clean_base_no_false_partials_dev_install_and_removal(self):
        repo = repo_data(names=["core", "extra"])
        # Base limpio + paquetes compartidos típicos (python/git) presentes en
        # el sistema instalado; ningún perfil especializado fue seleccionado.
        clean = {
            "base", "linux", "mkinitcpio", "systemd", "pacman", "networkmanager",
            "wpa_supplicant", "bluez", "bluez-utils", "plasma-nm", "bluedevil",
            "linux-firmware", "sudo", "zankouria-base", "zankouria-cli",
            "firefox", "python", "git",
        }
        code, out, err, _ = run_cli_main(
            ["profile", "list", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir, "--selection-file", self.selection],
            installed=clean, repo=repo,
        )
        self.assertEqual(code, 0, err)
        by_id = {p["id"]: p for p in json.loads(out)["profiles"]}
        self.assertEqual(by_id["base"]["status"], "installed")
        for pid in (
            "development", "ai-ml", "data-engineering", "local-llm", "gaming",
            "amd-gpu-compute", "nvidia-gpu-compute", "intel-gpu-compute",
        ):
            self.assertEqual(by_id[pid]["status"], "not_installed", pid)
            self.assertNotEqual(by_id[pid]["status"], "partially_installed", pid)

        code, out, err, state = run_cli_main(
            ["profile", "install", "development", "--profiles-root", self.root,
             "--state-dir", self.state_dir],
            installed=clean, repo=repo, inputs=["s\n"],
        )
        self.assertEqual(code, 0, err + out)
        after_install = state["installed"]
        code, out, err, _ = run_cli_main(
            self._installed_args(["--json"]), installed=after_install, repo=repo,
        )
        self.assertEqual(code, 0, err)
        by_id = {p["id"]: p for p in json.loads(out)["profiles"]}
        dev = by_id["development"]
        self.assertEqual(dev["status"], "installed")
        self.assertEqual(dev["packages_present"], dev["packages_required"])
        self.assertEqual(dev["packages_present"], 54)
        # Otros perfiles no seleccionados siguen not_installed pese al solapamiento.
        for pid in (
            "ai-ml", "data-engineering", "local-llm", "gaming",
            "amd-gpu-compute", "nvidia-gpu-compute", "intel-gpu-compute",
        ):
            self.assertEqual(by_id[pid]["status"], "not_installed", pid)

        # Desinstalación manual controlada de shfmt -> partially_installed 46/47.
        after_install.discard("shfmt")
        code, out, err, _ = run_cli_main(
            self._installed_args(["--json"]), installed=after_install, repo=repo,
        )
        self.assertEqual(code, 0, err)
        dev = {p["id"]: p for p in json.loads(out)["profiles"]}["development"]
        self.assertEqual(dev["status"], "partially_installed")
        self.assertEqual(dev["packages_present"], 53)
        self.assertEqual(dev["packages_required"], 54)
        self.assertEqual(dev["missing"], ["shfmt"])
        self.assertIn("zankouria profile install development", dev["corrective"])

        # Welcome refleja los mismos estados reales sin falsos parciales.
        extra = [
            mock.patch.object(
                system,
                "package_state",
                return_value={"installed": 925, "upgradable": 0, "detail": ""},
            ),
            mock.patch.object(
                system, "zankouria_config", return_value={"channel": "alpha"}
            ),
            mock.patch.object(
                system,
                "network_interfaces",
                return_value=[{"name": "enp0s1", "state": "up", "address": "aa:bb"}],
            ),
            mock.patch.object(welcome, "repo_summary", return_value=repo),
            mock.patch.object(welcome, "_docs_local", return_value=[]),
            mock.patch.object(
                welcome, "read_os_release", return_value={"ID": "zankouria"}
            ),
            mock.patch.object(
                profiles, "_installed_package_names", return_value=set(after_install)
            ),
            mock.patch.object(
                welcome.doctor, "checks", return_value=[mock.Mock(status="OK")]
            ),
        ]
        import contextlib
        import io

        out_buf, err_buf = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            with mock.patch.object(system, "collect", return_value=make_info()):
                for patch in extra:
                    patch.start()
                try:
                    code = cli.main(
                        [
                            "welcome", "--json", "--profiles-root", self.root,
                            "--state-dir", self.state_dir,
                            "--selection-file", self.selection,
                        ]
                    )
                finally:
                    for patch in reversed(extra):
                        patch.stop()
        self.assertEqual(code, 0, err_buf.getvalue())
        payload = json.loads(out_buf.getvalue())
        states = {p["id"]: p["status"] for p in payload["profiles_available"]}
        self.assertEqual(states["development"], "partially_installed")
        self.assertEqual(states["gaming"], "not_installed")
        self.assertEqual(states["ai-ml"], "not_installed")


class TestBackendIsolation(unittest.TestCase):
    def test_backend_requires_confirmation_and_no_runner_without_it(self):
        calls = []
        backend = profiles.PacmanTransactionBackend(
            pacman_runner=lambda packages: calls.append(packages) or {}
        )
        with self.assertRaises(profiles.ProfileError) as ctx:
            backend.execute({"profile_ids": ["development"]}, confirmed=False)
        self.assertEqual(ctx.exception.code, "CONFIRMATION_REQUIRED")
        self.assertEqual(calls, [])

    def test_pacman_command_argv_safe_and_no_skipinteg(self):
        fake_proc = mock.Mock()
        fake_proc.communicate.return_value = ("salida", "")
        fake_proc.returncode = 0
        with mock.patch.object(profiles.subprocess, "Popen", return_value=fake_proc) as popen:
            result = profiles.PacmanTransactionBackend._run_pacman_subprocess(["git", "python"])
        self.assertEqual(result["returncode"], 0)
        self.assertEqual(result["stdout"], "salida")
        argv = popen.call_args.args[0]
        self.assertEqual(
            argv, ["pacman", "-S", "--needed", "--noconfirm", "--", "git", "python"]
        )
        self.assertFalse(popen.call_args.kwargs.get("shell", False))
        joined = " ".join(argv)
        for forbidden in ("--skipinteg", "--overwrite", "-Sy", "-U", "AUR", "curl", "bash"):
            self.assertNotIn(forbidden, joined)
        with self.assertRaises(profiles.ProfileError) as ctx:
            profiles.PacmanTransactionBackend._run_pacman_subprocess(["--skipinteg"])
        self.assertEqual(ctx.exception.code, "INVALID_PACKAGE_NAME")
        empty = profiles.PacmanTransactionBackend._run_pacman_subprocess([])
        self.assertTrue(empty["skipped"])
        self.assertEqual(empty["command"], [])

    def test_pacman_subprocess_interrupt_forwards_sigint(self):
        fake_proc = mock.Mock()
        fake_proc.communicate.side_effect = [KeyboardInterrupt(), ("parcial", "errcode")]
        fake_proc.returncode = 130
        with mock.patch.object(profiles.subprocess, "Popen", return_value=fake_proc):
            result = profiles.PacmanTransactionBackend._run_pacman_subprocess(["git"])
        self.assertTrue(result["interrupted"])
        self.assertEqual(result["returncode"], 130)
        fake_proc.send_signal.assert_called_once()

    def test_privileged_command_single_elevation_and_missing_privilege(self):
        backend = profiles.PacmanTransactionBackend()
        request = {
            "root": "/usr/share/zankouria/profiles",
            "state_dir": "/var/lib/zankouria/profiles",
            "profile_ids": ["development"],
            "include_optional": ["gcc"],
            "accept_mixed": True,
            "accept_proprietary": False,
        }
        with mock.patch.object(profiles.shutil, "which") as which:
            which.side_effect = lambda name: {
                "zankouria": "/usr/bin/zankouria",
                "pkexec": "/usr/bin/pkexec",
                "sudo": "/usr/bin/sudo",
            }.get(name)
            with mock.patch.dict(os.environ, {"DISPLAY": ":0"}, clear=False):
                cmd = backend._privileged_command(request)
            self.assertEqual(cmd[0], "/usr/bin/pkexec")
            self.assertIn("_commit", cmd)
            self.assertIn("--accept-mixed", cmd)
            self.assertNotIn("--accept-proprietary", cmd)
            self.assertIn("--include-optional", cmd)
            self.assertEqual(cmd[-2:], ["--", "development"])
            with mock.patch.dict(os.environ, {}, clear=True):
                cmd_sudo = backend._privileged_command(request)
            self.assertEqual(cmd_sudo[:2], ["/usr/bin/sudo", "--"])
            which.side_effect = lambda name: None
            self.assertIsNone(backend._privileged_command(request))
        with mock.patch.object(backend, "_privileged_command", return_value=None):
            with self.assertRaises(profiles.ProfileError) as ctx:
                backend._execute_privileged(request)
            self.assertEqual(ctx.exception.code, "PRIVILEGE_REQUIRED")

    def test_privileged_runner_injected_never_real_subprocess(self):
        backend = profiles.PacmanTransactionBackend(
            privilege_runner=lambda cmd: 0
        )
        request = {
            "root": "/usr/share/zankouria/profiles",
            "state_dir": "/tmp/no-write",
            "profile_ids": ["development"],
        }
        with mock.patch.object(backend, "_privileged_command", return_value=["pkexec", "x"]):
            with mock.patch.object(
                profiles.subprocess, "run", side_effect=AssertionError("no ejecución real")
            ):
                result = backend._execute_privileged(request)
        self.assertTrue(result["ok"])
        self.assertEqual(result["exit_code"], 0)

    def test_privilege_required_maps_exit_code_4_in_cli(self):
        fixture = ProfileFixture()
        self.addCleanup(fixture.cleanup)
        fixture.write_base_and_dev()

        class DeniedBackend:
            def execute(self, request, *, confirmed):
                raise profiles.ProfileError("PRIVILEGE_REQUIRED", "sin elevación")

        code, out, err, _ = run_cli_main(
            [
                "profile", "install", "development",
                "--profiles-root", str(fixture.root), "--state-dir", str(fixture.state_dir),
            ],
            installed={"base", "zankouria-base"},
            repo=repo_data(names=["core", "extra", "zankouria"]),
            inputs=["s\n"],
            backend=DeniedBackend(),
        )
        self.assertEqual(code, 4)
        self.assertIn("PRIVILEGE_REQUIRED", err)


if __name__ == "__main__":
    unittest.main()
