#!/usr/bin/env python3
"""H-06: frontera de privilegios fail-closed del helper root de la CLI."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from profile_support import (  # noqa: E402
    ROOT,
    ProfileFixture,
    make_fake_runner,
    make_info,
    repo_data,
    run_cli_main,
)

from zankourialib import cli, profiles, system  # noqa: E402

PKG = ROOT / "packages" / "tools" / "zankouria-cli"


class PrivilegeBoundaryTest(unittest.TestCase):
    def _normalize_trusted_modes(self, root: Path) -> None:
        """Fija modos 0755/0644 como en instalación real, sin depender del umask."""
        root.chmod(0o755)
        for dirpath, dirnames, filenames in os.walk(root):
            for name in dirnames:
                path = Path(dirpath) / name
                if not path.is_symlink():
                    path.chmod(0o755)
            for name in filenames:
                path = Path(dirpath) / name
                if not path.is_symlink():
                    path.chmod(0o644)

    def _malicious_root(self, tmp: Path, marker: Path) -> Path:
        root = tmp / "profiles"
        (root / "catalog").mkdir(parents=True)
        (root / "validate_profiles.py").write_text(
            "from pathlib import Path\n"
            f"Path({str(marker)!r}).write_text('pwned', encoding='utf-8')\n",
            encoding="utf-8",
        )
        return root

    def test_r2_exploit_commit_flag_rejected_without_code_execution(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            marker = tmp / "marker"
            root = self._malicious_root(tmp, marker)
            state_dir = tmp / "state"
            for flag in ("--profiles-root", "--profiles-dir", "--state-dir"):
                with self.subTest(flag=flag):
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        with self.assertRaises(SystemExit) as ctx:
                            cli.main(
                                [
                                    "profile", "_commit", flag, str(root),
                                    "development",
                                ]
                            )
                    self.assertEqual(ctx.exception.code, 2)
                    self.assertFalse(marker.exists())
                    self.assertFalse((state_dir / "state.json").exists())
            # También con los flags en formato --flag=valor.
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    cli.main(
                        [
                            "profile", "_commit",
                            f"--profiles-root={root}",
                            "development",
                        ]
                    )
            self.assertEqual(ctx.exception.code, 2)
            self.assertFalse(marker.exists())

    def test_helper_ignores_env_and_uses_canonical_paths_and_sanitized_env(self):
        captured = {}

        def fake_commit(request, *, pacman_runner):
            captured["request"] = dict(request)
            captured["enforced"] = profiles._FORCE_CANONICAL_COMMIT.get()
            captured["env"] = dict(os.environ)
            captured["cwd"] = os.getcwd()
            return {"ok": True, "stdout": "", "stderr": ""}

        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            marker = tmp / "marker"
            evil_root = self._malicious_root(tmp, marker)
            evil_state = tmp / "evil-state"
            env = {
                "ZANKOURIA_PROFILES_ROOT": str(evil_root),
                "ZANKOURIA_PROFILES_DIR": str(evil_root),
                "ZANKOURIA_PROFILE_STATE_DIR": str(evil_state),
                "ZANKOURIA_PROFILE_SELECTION_PATH": str(tmp / "selection.json"),
                "PYTHONPATH": str(tmp),
                "PYTHONHOME": str(tmp),
                "LD_PRELOAD": str(tmp / "evil.so"),
                "PATH": str(tmp / "bin"),
            }
            original_cwd = os.getcwd()
            original_env = {
                key: os.environ.get(key)
                for key in (
                    "PYTHONPATH",
                    "PYTHONHOME",
                    "LD_PRELOAD",
                    "PATH",
                    "ZANKOURIA_PROFILES_ROOT",
                )
            }
            with mock.patch.object(profiles, "commit_install", side_effect=fake_commit), \
                    mock.patch.dict(os.environ, env, clear=False):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = cli.main(
                        [
                            "profile", "_commit",
                            "--include-optional", "gcc",
                            "--accept-mixed",
                            "development",
                        ]
                    )
            self.assertEqual(code, 0, err.getvalue())
            self.assertEqual(captured["request"]["root"], profiles.CANONICAL_PROFILES_ROOT)
            self.assertEqual(
                captured["request"]["state_dir"], profiles.CANONICAL_STATE_DIR
            )
            self.assertEqual(captured["request"]["profile_ids"], ["development"])
            self.assertEqual(captured["request"]["include_optional"], ["gcc"])
            self.assertTrue(captured["request"]["accept_mixed"])
            self.assertTrue(captured["enforced"])
            self.assertEqual(captured["cwd"], "/")
            self.assertEqual(captured["env"].get("PATH"), "/usr/bin:/bin")
            for key in (
                "ZANKOURIA_PROFILES_ROOT",
                "ZANKOURIA_PROFILES_DIR",
                "ZANKOURIA_PROFILE_STATE_DIR",
                "ZANKOURIA_PROFILE_SELECTION_PATH",
                "PYTHONPATH",
                "PYTHONHOME",
                "LD_PRELOAD",
            ):
                self.assertNotIn(key, captured["env"])
            # El entorno/cwd del invocador se restauran al salir.
            self.assertEqual(os.getcwd(), original_cwd)
            for key, value in original_env.items():
                self.assertEqual(os.environ.get(key), value, key)
            self.assertFalse(marker.exists())
            self.assertFalse((evil_state / "state.json").exists())

    def test_commit_install_trusted_rejects_noncanonical_before_loading_validator(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            marker = tmp / "marker"
            evil_root = self._malicious_root(tmp, marker)
            state_dir = tmp / "state"
            request = {
                "root": str(evil_root),
                "state_dir": str(state_dir),
                "profile_ids": ["development"],
                "include_optional": [],
                "accept_mixed": False,
                "accept_proprietary": False,
            }
            with mock.patch.object(
                profiles.subprocess, "Popen", side_effect=AssertionError("no subprocess")
            ):
                with self.assertRaises(profiles.ProfileError) as ctx:
                    profiles.commit_install(
                        request,
                        pacman_runner=profiles.PacmanTransactionBackend._run_pacman_subprocess,
                        enforce_canonical=True,
                    )
            self.assertIn(ctx.exception.code, ("UNTRUSTED_PATH", "PROFILES_DIR_MISSING"))
            self.assertFalse(marker.exists())
            self.assertFalse((state_dir / "state.json").exists())
            # Validador directo con la misma ruta atacante.
            with self.assertRaises(profiles.ProfileError) as ctx2:
                profiles.validate_privileged_paths(str(evil_root), str(state_dir))
            self.assertEqual(ctx2.exception.code, "UNTRUSTED_PATH")
            self.assertFalse(marker.exists())

    def test_root_readonly_command_with_override_rejects_before_loading_validator(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            marker = tmp / "marker"
            evil_root = self._malicious_root(tmp, marker)
            with mock.patch.object(profiles.os, "geteuid", return_value=0), \
                    mock.patch.object(
                        profiles, "_installed_package_names", return_value={"base"}
                    ):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = cli.main(
                        [
                            "profile", "list", "--json",
                            "--profiles-root", str(evil_root),
                            "--state-dir", str(tmp / "state"),
                        ]
                    )
            self.assertEqual(code, 1, out.getvalue() + err.getvalue())
            self.assertFalse(marker.exists())
            self.assertFalse((tmp / "state" / "state.json").exists())
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["error"]["code"], "UNTRUSTED_PATH")
            self.assertIn("canónica", payload["error"]["message"])

    def test_root_with_real_runner_rejects_override_but_injected_fake_runner_allowed(self):
        fixture = ProfileFixture()
        self.addCleanup(fixture.cleanup)
        fixture.write_base_and_dev()
        request = {
            "root": str(fixture.root),
            "state_dir": str(fixture.state_dir),
            "profile_ids": ["development"],
            "include_optional": [],
            "accept_mixed": False,
            "accept_proprietary": False,
        }
        with mock.patch.object(profiles.os, "geteuid", return_value=0):
            with mock.patch.object(
                profiles.subprocess, "Popen", side_effect=AssertionError("no pacman real")
            ):
                with self.assertRaises(profiles.ProfileError) as ctx:
                    profiles.commit_install(
                        request,
                        pacman_runner=profiles.PacmanTransactionBackend._run_pacman_subprocess,
                    )
            self.assertEqual(ctx.exception.code, "UNTRUSTED_PATH")
            self.assertFalse((fixture.state_dir / "state.json").exists())
        # Exención de tests: root simulado + runner inyectado no toca root real.
        runner = make_fake_runner({"installed": {"base", "zankouria-base"}})
        with mock.patch.object(profiles.os, "geteuid", return_value=0), \
                mock.patch.object(system, "collect", return_value=make_info()), \
                mock.patch.object(
                    profiles, "repo_summary",
                    return_value=repo_data(names=["core", "extra", "zankouria"]),
                ), \
                mock.patch.object(
                    profiles, "_installed_package_names",
                    side_effect=lambda: {"base", "zankouria-base", "git", "python", "python-pytest"},
                ):
            result = profiles.commit_install(request, pacman_runner=runner)
        self.assertTrue(result["ok"], result)
        self.assertTrue((fixture.state_dir / "state.json").is_file())

    def test_privileged_command_never_passes_paths_and_rejects_overrides(self):
        backend = profiles.PacmanTransactionBackend()
        canonical_request = {
            "root": profiles.CANONICAL_PROFILES_ROOT,
            "state_dir": profiles.CANONICAL_STATE_DIR,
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
                cmd = backend._privileged_command(canonical_request)
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd[0], "/usr/bin/pkexec")
        joined = " ".join(cmd)
        for forbidden in (
            "--profiles-root",
            "--profiles-dir",
            "--state-dir",
            profiles.CANONICAL_PROFILES_ROOT,
            profiles.CANONICAL_STATE_DIR,
        ):
            self.assertNotIn(forbidden, cmd)
            self.assertNotIn(forbidden, joined)
        self.assertIn("--include-optional", cmd)
        self.assertIn("--accept-mixed", cmd)
        for bad_request in (
            dict(canonical_request, root="/tmp/evil-profiles"),
            dict(canonical_request, state_dir="/tmp/evil-state"),
        ):
            with mock.patch.object(
                profiles.shutil, "which", side_effect=AssertionError("no debe resolver binarios")
            ):
                with self.assertRaises(profiles.ProfileError) as ctx:
                    backend._privileged_command(bad_request)
            self.assertEqual(ctx.exception.code, "PRIVILEGE_REQUIRED")
            self.assertIn("canónicas", ctx.exception.message)
        with mock.patch.dict(
            os.environ, {"ZANKOURIA_PROFILES_ROOT": "/tmp/evil-env"}, clear=False
        ):
            with self.assertRaises(profiles.ProfileError) as ctx:
                backend._privileged_command(
                    {
                        "root": None,
                        "state_dir": None,
                        "profile_ids": ["development"],
                    }
                )
        self.assertEqual(ctx.exception.code, "PRIVILEGE_REQUIRED")
        # Argumentos inyectables en ids/opcionales se rechazan.
        for field, value in (
            ("profile_ids", ["--profiles-root"]),
            ("include_optional", ["--state-dir"]),
        ):
            bad = dict(canonical_request)
            bad[field] = value
            with self.assertRaises(profiles.ProfileError) as ctx:
                backend._privileged_command(bad)
            self.assertEqual(ctx.exception.code, "INVALID_ARGUMENT")

    def test_untrusted_existing_zankouria_binary_not_used_for_elevation(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            evil = Path(tmp_name) / "zankouria"
            evil.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            evil.chmod(0o755)
            backend = profiles.PacmanTransactionBackend()
            request = {
                "root": profiles.CANONICAL_PROFILES_ROOT,
                "state_dir": profiles.CANONICAL_STATE_DIR,
                "profile_ids": ["development"],
            }
            with mock.patch.object(profiles.os.path, "lexists", return_value=False), \
                    mock.patch.object(profiles.shutil, "which") as which:
                which.side_effect = lambda name: str(evil) if name in ("zankouria", "pkexec", "sudo") else None
                self.assertIsNone(backend._privileged_command(request))

    def test_cli_install_with_overrides_needs_elevation_fails_before_tools(self):
        fixture = ProfileFixture()
        self.addCleanup(fixture.cleanup)
        fixture.write_base_and_dev()
        backend = profiles.PacmanTransactionBackend()
        with mock.patch.object(
            profiles.subprocess, "Popen", side_effect=AssertionError("no debe elevar")
        ), mock.patch.object(profiles.shutil, "which") as which:
            code, out, err, _ = run_cli_main(
                [
                    "profile", "install", "development",
                    "--profiles-root", str(fixture.root),
                    "--state-dir", str(fixture.state_dir),
                ],
                installed={"base", "zankouria-base"},
                repo=repo_data(names=["core", "extra", "zankouria"]),
                inputs=["s\n"],
                backend=backend,
            )
        self.assertEqual(code, 4, out + err)
        self.assertIn("PRIVILEGE_REQUIRED", err)
        self.assertIn("canónicas", err)
        self.assertFalse((fixture.state_dir / "state.json").exists())
        which.assert_not_called()

    def test_state_dir_and_profiles_tree_validation_checks_symlinks_perms_owner(self):
        fixture = ProfileFixture()
        self.addCleanup(fixture.cleanup)
        current_uid = os.geteuid()
        # GitHub Actions usa umask 0002: fijar explícitamente modos 0755/0644
        # del caso positivo (no debilitar la validación: 0775/0664 siguen mal).
        self._normalize_trusted_modes(fixture.root)
        # Árbol válido propiedad del usuario del test (check_ancestors=False).
        validated = profiles.validate_trusted_profiles_tree(
            fixture.root, expected_uid=current_uid, check_ancestors=False
        )
        self.assertEqual(validated, fixture.root)
        # Propietario incorrecto (p. ej. esperado root sobre árbol de usuario).
        with self.assertRaises(profiles.ProfileError) as ctx:
            profiles.validate_trusted_profiles_tree(
                fixture.root, expected_uid=0, check_ancestors=False
            )
        self.assertEqual(ctx.exception.code, "UNTRUSTED_PATH")
        # Negativo explícito: directorio 0775 (escritura de grupo) rechazado.
        original_root_mode = fixture.root.stat().st_mode & 0o777
        fixture.root.chmod(0o775)
        try:
            with self.assertRaises(profiles.ProfileError) as ctx:
                profiles.validate_trusted_profiles_tree(
                    fixture.root, expected_uid=current_uid, check_ancestors=False
                )
            self.assertEqual(ctx.exception.code, "UNTRUSTED_PATH")
            self.assertIn("0775", ctx.exception.message)
        finally:
            fixture.root.chmod(original_root_mode)
        # Permisos de escritura para otros/grupo: archivo 0664 y 0666.
        target = fixture.root / "catalog" / "verified-packages.yaml"
        original_mode = target.stat().st_mode & 0o777
        for bad_mode in (0o664, 0o666):
            with self.subTest(bad_mode=oct(bad_mode)):
                target.chmod(bad_mode)
                try:
                    with self.assertRaises(profiles.ProfileError) as ctx:
                        profiles.validate_trusted_profiles_tree(
                            fixture.root, expected_uid=current_uid, check_ancestors=False
                        )
                    self.assertEqual(ctx.exception.code, "UNTRUSTED_PATH")
                    self.assertIn(f"{bad_mode:04o}", ctx.exception.message)
                finally:
                    target.chmod(original_mode)
        # Symlink dentro del árbol.
        link = fixture.root / "catalog" / "evil.yaml"
        link.symlink_to("/etc/passwd")
        try:
            with self.assertRaises(profiles.ProfileError) as ctx:
                profiles.validate_trusted_profiles_tree(
                    fixture.root, expected_uid=current_uid, check_ancestors=False
                )
            self.assertEqual(ctx.exception.code, "UNTRUSTED_PATH")
        finally:
            link.unlink()
        # Raíz symlink.
        with tempfile.TemporaryDirectory() as tmp_name:
            link_root = Path(tmp_name) / "link-root"
            link_root.symlink_to(fixture.root)
            with self.assertRaises(profiles.ProfileError) as ctx:
                profiles.validate_trusted_profiles_tree(
                    link_root, expected_uid=current_uid, check_ancestors=False
                )
            self.assertEqual(ctx.exception.code, "UNTRUSTED_PATH")
            # State dir creación/permisos/symlink/state.json.
            state_dir = Path(tmp_name) / "state"
            profiles.validate_trusted_state_dir(
                state_dir,
                expected_uid=current_uid,
                check_ancestors=False,
                create=True,
            )
            self.assertEqual(state_dir.stat().st_mode & 0o777, 0o755)
            self.assertEqual(state_dir.stat().st_uid, current_uid)
            state_file = state_dir / "state.json"
            state_file.write_text("{}", encoding="utf-8")
            state_file.chmod(0o644)
            profiles.validate_trusted_state_dir(
                state_dir,
                expected_uid=current_uid,
                check_ancestors=False,
                create=False,
            )
            for bad_mode in (0o664, 0o666):
                state_file.chmod(bad_mode)
                with self.assertRaises(profiles.ProfileError) as ctx:
                    profiles.validate_trusted_state_dir(
                        state_dir,
                        expected_uid=current_uid,
                        check_ancestors=False,
                        create=False,
                    )
                self.assertEqual(ctx.exception.code, "UNTRUSTED_PATH")
                self.assertIn(f"{bad_mode:04o}", ctx.exception.message)
            state_file.unlink()
            outside = Path(tmp_name) / "outside.json"
            outside.write_text("{}", encoding="utf-8")
            state_file.symlink_to(outside)
            with self.assertRaises(profiles.ProfileError) as ctx:
                profiles.validate_trusted_state_dir(
                    state_dir,
                    expected_uid=current_uid,
                    check_ancestors=False,
                    create=False,
                )
            self.assertEqual(ctx.exception.code, "UNTRUSTED_PATH")
            state_file.unlink()
            for bad_dir_mode in (0o775, 0o777):
                state_dir.chmod(bad_dir_mode)
                with self.assertRaises(profiles.ProfileError) as ctx:
                    profiles.validate_trusted_state_dir(
                        state_dir,
                        expected_uid=current_uid,
                        check_ancestors=False,
                        create=False,
                    )
                self.assertEqual(ctx.exception.code, "UNTRUSTED_PATH")
                self.assertIn(f"{bad_dir_mode:04o}", ctx.exception.message)
            state_dir.chmod(0o755)
            state_link = Path(tmp_name) / "state-link"
            state_link.symlink_to(state_dir)
            with self.assertRaises(profiles.ProfileError) as ctx:
                profiles.validate_trusted_state_dir(
                    state_link,
                    expected_uid=current_uid,
                    check_ancestors=False,
                    create=False,
                )
            self.assertEqual(ctx.exception.code, "UNTRUSTED_PATH")
            # Missing validator / symlink validator.
            broken = Path(tmp_name) / "profiles"
            (broken / "catalog").mkdir(parents=True)
            self._normalize_trusted_modes(broken)
            with self.assertRaises(profiles.ProfileError) as ctx:
                profiles.validate_trusted_profiles_tree(
                    broken, expected_uid=current_uid, check_ancestors=False
                )
            self.assertEqual(ctx.exception.code, "VALIDATOR_MISSING")
            validator = broken / "validate_profiles.py"
            validator.symlink_to("/etc/passwd")
            with self.assertRaises(profiles.ProfileError) as ctx:
                profiles.validate_trusted_profiles_tree(
                    broken, expected_uid=current_uid, check_ancestors=False
                )
            self.assertEqual(ctx.exception.code, "UNTRUSTED_PATH")

    def test_launcher_uses_isolated_python_and_validates_lib_root_as_root(self):
        launcher = (PKG / "zankouria").read_text(encoding="utf-8")
        self.assertEqual(launcher.splitlines()[0], "#!/usr/bin/python3 -I")
        self.assertNotIn("/usr/bin/env python3", launcher)
        self.assertIn("sys.path.insert(0, LIB_ROOT)", launcher)
        self.assertIn("UNTRUSTED_PATH", launcher)
        self.assertIn("zankourialib", launcher)
        # La CLI no debe importar el validador desde cwd/PYTHONPATH del usuario
        # en el helper: solo load_validator con ruta canónica validada.
        profiles_source = (
            PKG / "zankourialib" / "profiles.py"
        ).read_text(encoding="utf-8")
        self.assertIn("CANONICAL_PROFILES_ROOT", profiles_source)
        self.assertIn("sanitized_privileged_environment", profiles_source)


if __name__ == "__main__":
    unittest.main()
