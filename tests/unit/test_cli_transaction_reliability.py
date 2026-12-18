#!/usr/bin/env python3
"""M-10: robustez transaccional/signales de `zankouria profile install`."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from profile_support import (  # noqa: E402
    ProfileFixture,
    make_fake_runner,
    make_info,
    pkg,
    repo_data,
    run_cli_main,
    development_profile,
)

from zankourialib import profiles, system  # noqa: E402


class TransactionFixture(unittest.TestCase):
    def setUp(self):
        self.fixture = ProfileFixture()
        self.addCleanup(self.fixture.cleanup)
        self.fixture.write_base_and_dev()
        self.root = str(self.fixture.root)
        self.state_dir = str(self.fixture.state_dir)
        self.initial = {"base", "zankouria-base"}
        self.repo = repo_data(names=["core", "extra", "zankouria"])
        self.state_path = self.fixture.state_dir / "state.json"

    def args(self, extra=None):
        base = [
            "profile",
            "install",
            "development",
            "--profiles-root",
            self.root,
            "--state-dir",
            self.state_dir,
        ]
        return base + list(extra or [])

    def read_state(self):
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def validate_state(self):
        v = profiles.load_validator(self.root)
        return v.validate_state_document(self.read_state())


class TestSignalsBeforeAndDuringPacman(TransactionFixture):
    def test_sigint_before_pacman_records_interrupted_without_running_pacman(self):
        """SIGINT dentro de commit tras confirmar y antes de lanzar pacman."""
        calls = {"count": 0}

        def installed():
            calls["count"] += 1
            if calls["count"] == 1:
                os.kill(os.getpid(), signal.SIGINT)
            return set(self.initial)

        runner_calls = []

        def runner(packages):
            runner_calls.append(list(packages))
            return {
                "returncode": 0,
                "stdout": "",
                "stderr": "",
                "interrupted": False,
                "command": [],
                "skipped": True,
            }

        request = {
            "root": self.root,
            "state_dir": self.state_dir,
            "profile_ids": ["development"],
            "include_optional": [],
            "accept_mixed": False,
            "accept_proprietary": False,
        }
        with mock.patch.object(system, "collect", return_value=make_info()), \
                mock.patch.object(profiles, "repo_summary", return_value=self.repo), \
                mock.patch.object(profiles, "_installed_package_names", side_effect=installed):
            result = profiles.commit_install(request, pacman_runner=runner)
        self.assertFalse(result["ok"])
        self.assertEqual(result["exit_code"], 5)
        self.assertEqual(result["error_code"], "TRANSACTION_INTERRUPTED")
        self.assertTrue(result["interrupted"])
        self.assertEqual(result["signal"], signal.SIGINT)
        self.assertEqual(runner_calls, [], "no debe lanzarse pacman si la señal llegó antes")
        doc = self.validate_state()
        rec = doc["profiles"]["development"]
        self.assertEqual(rec["transaction"]["status"], "interrupted")
        self.assertIn("SIGINT", rec["transaction"]["error"])
        self.assertNotEqual(rec["status"], "installed")
        self.assertEqual(rec["status"], "partial")
        self.assertIn("git", rec["verification"]["missing"])

    def test_sigterm_after_confirmation_before_backend_returns_5_no_state(self):
        runner_calls = []

        def runner(packages):
            runner_calls.append(list(packages))
            return {"returncode": 0, "interrupted": False, "skipped": True}

        class SignallingBackend(profiles.PacmanTransactionBackend):
            def execute(self, request, *, confirmed):
                os.kill(os.getpid(), signal.SIGTERM)
                return super().execute(request, confirmed=confirmed)

        code, out, err, _ = run_cli_main(
            self.args(),
            installed=self.initial,
            repo=self.repo,
            inputs=["s\n"],
            backend=SignallingBackend(pacman_runner=runner),
        )
        self.assertEqual(code, 5)
        self.assertIn("TRANSACTION_INTERRUPTED", err)
        self.assertIn("SIGTERM", err)
        self.assertEqual(runner_calls, [])
        self.assertFalse(self.state_path.exists())

    def test_sigterm_during_simulated_pacman_marks_interrupted_partial(self):
        started = threading.Event()
        runner_calls = []

        def runner(packages):
            runner_calls.append(list(packages))
            started.set()
            # El manejador de señal lanza TransactionInterrupt durante esta espera.
            time.sleep(10)
            return {
                "returncode": 0,
                "stdout": "",
                "stderr": "",
                "interrupted": False,
                "command": [],
                "skipped": False,
            }

        def send_signal():
            if started.wait(5):
                os.kill(os.getpid(), signal.SIGTERM)

        before_handler = signal.getsignal(signal.SIGTERM)
        thread = threading.Thread(target=send_signal, daemon=True)
        thread.start()
        try:
            code, out, err, _ = run_cli_main(
                self.args(),
                installed=self.initial,
                repo=self.repo,
                inputs=["s\n"],
                runner_factory=lambda state: runner,
            )
        finally:
            thread.join(timeout=5)
        self.assertEqual(code, 5, out + err)
        self.assertIn("TRANSACTION_INTERRUPTED", err)
        self.assertIn("No hay reversión automática", out + err)
        self.assertEqual(len(runner_calls), 1)
        doc = self.validate_state()
        rec = doc["profiles"]["development"]
        self.assertEqual(rec["transaction"]["status"], "interrupted")
        self.assertIn("SIGTERM", rec["transaction"]["error"])
        self.assertEqual(rec["status"], "partial")
        self.assertNotEqual(rec["status"], "installed")
        # Estado real (pacman) coincide con verificación registrada.
        self.assertIn("git", rec["verification"]["missing"])
        self.assertNotIn("git", rec["verification"]["present"])
        self.assertEqual(signal.getsignal(signal.SIGTERM), before_handler)
        # `profile installed` humana distingue transacción interrumpida.
        code, installed_out, err, _ = run_cli_main(
            [
                "profile", "installed",
                "--profiles-root", self.root,
                "--state-dir", self.state_dir,
                "--selection-file", str(self.fixture.selection_file),
            ],
            installed=self.initial,
            repo=self.repo,
        )
        self.assertEqual(code, 0, err)
        self.assertIn("Partially installed", installed_out)
        self.assertIn("Transacción: interrupted", installed_out)
        self.assertIn("SIGTERM", installed_out)

    def test_sigterm_during_real_pacman_subprocess_forwards_without_kill(self):
        fake_proc = mock.Mock()
        fake_proc.returncode = None
        attempts = {"n": 0}

        def communicate(*args, **kwargs):
            attempts["n"] += 1
            if attempts["n"] == 1:
                os.kill(os.getpid(), signal.SIGTERM)
                raise AssertionError("el manejador debe lanzar TransactionInterrupt")
            raise subprocess.TimeoutExpired(cmd="pacman", timeout=30)

        fake_proc.communicate.side_effect = communicate
        with mock.patch.object(
            profiles.subprocess, "Popen", return_value=fake_proc
        ) as popen:
            with profiles.TransactionSignalGuard():
                result = profiles.PacmanTransactionBackend._run_pacman_subprocess(["git"])
        self.assertTrue(result["interrupted"])
        self.assertEqual(result["signal"], signal.SIGTERM)
        self.assertEqual(result["returncode"], 128 + signal.SIGTERM)
        fake_proc.send_signal.assert_called_once_with(signal.SIGTERM)
        fake_proc.kill.assert_not_called()
        self.assertTrue(popen.call_args.kwargs.get("start_new_session"))
        self.assertFalse(popen.call_args.kwargs.get("shell", False))

    def test_child_pacman_terminated_by_signal_is_interrupted(self):
        fake_proc = mock.Mock()
        fake_proc.communicate.return_value = ("", "")
        fake_proc.returncode = -signal.SIGTERM
        with mock.patch.object(profiles.subprocess, "Popen", return_value=fake_proc):
            result = profiles.PacmanTransactionBackend._run_pacman_subprocess(["git"])
        self.assertTrue(result["interrupted"])
        self.assertEqual(result["signal"], signal.SIGTERM)
        self.assertEqual(result["returncode"], -signal.SIGTERM)
        fake_proc.send_signal.assert_not_called()
        fake_proc.kill.assert_not_called()


class TestConfirmationAndSignalsAtPrompts(TransactionFixture):
    def test_sigint_sigterm_eof_at_confirmation_exit_3_no_changes(self):
        runner = make_fake_runner({"installed": set(self.initial)})

        def signal_input(signum):
            def answer(_prompt):
                os.kill(os.getpid(), signum)
                return "s\n"
            return answer

        for label, inputs in (
            ("eof", [EOFError()]),
            ("n", ["n\n"]),
            ("sigint", signal_input(signal.SIGINT)),
            ("sigterm", signal_input(signal.SIGTERM)),
        ):
            with self.subTest(label=label):
                code, out, err, _ = run_cli_main(
                    self.args(),
                    installed=self.initial,
                    repo=self.repo,
                    inputs=inputs,
                    backend=profiles.PacmanTransactionBackend(pacman_runner=runner),
                )
                self.assertEqual(code, 3, out + err)
                self.assertIn("CONFIRMATION_REQUIRED", err)
                self.assertEqual(runner.calls, [])
                self.assertFalse(self.state_path.exists())

    def test_sigint_sigterm_at_consent_exit_3_no_changes(self):
        doc = development_profile()
        doc["packages"].append(pkg("python-pytorch", "extra", "Mixed", role="optional"))
        doc["warnings"] = ["Incluye Mixed opt-in con consentimiento explícito."]
        self.fixture.write_profile(doc)
        args = self.args(["--include-optional", "python-pytorch"])
        runner = make_fake_runner({"installed": set(self.initial)})
        for signum in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signum=signum):
                def answer(_prompt, signum=signum):
                    os.kill(os.getpid(), signum)
                    return "s\n"

                code, out, err, _ = run_cli_main(
                    args,
                    installed=self.initial,
                    repo=self.repo,
                    inputs=answer,
                    backend=profiles.PacmanTransactionBackend(pacman_runner=runner),
                )
                self.assertEqual(code, 3, out + err)
                self.assertIn("CONSENT_REQUIRED", err)
                self.assertEqual(runner.calls, [])
                self.assertFalse(self.state_path.exists())


class TestFailuresAndRealState(TransactionFixture):
    def test_pacman_nonzero_partial_install_not_completed(self):
        runner = make_fake_runner(
            {"installed": set(self.initial)},
            returncode=1,
            stderr="error: firma inválida",
            install_some=True,
        )
        code, out, err, _ = run_cli_main(
            self.args(),
            installed=self.initial,
            repo=self.repo,
            inputs=["s\n"],
            backend=profiles.PacmanTransactionBackend(pacman_runner=runner),
        )
        self.assertEqual(code, 5)
        self.assertIn("ERROR[PACMAN_FAILED]", err)
        rec = self.validate_state()["profiles"]["development"]
        self.assertEqual(rec["transaction"]["status"], "failed")
        self.assertEqual(rec["transaction"]["returncode"], 1)
        self.assertEqual(rec["status"], "partial")
        self.assertTrue(rec["verification"]["missing"])
        self.assertTrue(rec["verification"]["present"])

    def test_pacman_rc0_but_missing_packages_verification_failed(self):
        def runner(packages):
            return {
                "returncode": 0,
                "stdout": "",
                "stderr": "",
                "interrupted": False,
                "command": ["pacman", "-S", "--needed", "--noconfirm", "--", *packages],
                "skipped": False,
            }

        code, out, err, _ = run_cli_main(
            self.args(),
            installed=self.initial,
            repo=self.repo,
            inputs=["s\n"],
            backend=profiles.PacmanTransactionBackend(pacman_runner=runner),
        )
        self.assertEqual(code, 5)
        self.assertIn("VERIFICATION_FAILED", err)
        rec = self.validate_state()["profiles"]["development"]
        self.assertEqual(rec["transaction"]["status"], "failed")
        self.assertEqual(rec["transaction"]["returncode"], 0)
        self.assertNotEqual(rec["status"], "installed")
        self.assertIn("git", rec["verification"]["missing"])
        self.assertIn("verificación final", rec["transaction"]["error"])

    def test_runner_unexpected_exception_records_failed_not_pending(self):
        def broken_runner(packages):
            raise RuntimeError("hijo inesperado")

        code, out, err, _ = run_cli_main(
            self.args(),
            installed=self.initial,
            repo=self.repo,
            inputs=["s\n"],
            backend=profiles.PacmanTransactionBackend(pacman_runner=broken_runner),
        )
        self.assertEqual(code, 5)
        self.assertIn("PACMAN_FAILED", err)
        self.assertIn("RuntimeError", err)
        rec = self.validate_state()["profiles"]["development"]
        self.assertEqual(rec["transaction"]["status"], "failed")
        self.assertIn("hijo inesperado", rec["transaction"]["error"])
        self.assertNotEqual(rec["status"], "installed")

    def test_pacman_query_unavailable_after_transaction_fails_closed(self):
        calls = {"n": 0}

        def installed():
            calls["n"] += 1
            if calls["n"] == 1:
                return set(self.initial)
            return None

        request = {
            "root": self.root,
            "state_dir": self.state_dir,
            "profile_ids": ["development"],
            "include_optional": [],
            "accept_mixed": False,
            "accept_proprietary": False,
        }
        runner = lambda packages: {
            "returncode": 0,
            "stdout": "",
            "stderr": "",
            "interrupted": False,
            "command": [],
            "skipped": False,
        }
        with mock.patch.object(system, "collect", return_value=make_info()), \
                mock.patch.object(profiles, "repo_summary", return_value=self.repo), \
                mock.patch.object(profiles, "_installed_package_names", side_effect=installed):
            result = profiles.commit_install(request, pacman_runner=runner)
        self.assertFalse(result["ok"])
        self.assertEqual(result["exit_code"], 5)
        self.assertEqual(result["error_code"], "PACKAGE_QUERY_UNAVAILABLE")
        rec = self.validate_state()["profiles"]["development"]
        self.assertEqual(rec["transaction"]["status"], "failed")
        self.assertNotEqual(rec["status"], "installed")

    def test_state_write_failure_before_pacman_blocks_transaction(self):
        self.fixture.state_dir.write_text("no-es-directorio", encoding="utf-8")
        runner = make_fake_runner({"installed": set(self.initial)})
        code, out, err, _ = run_cli_main(
            self.args(),
            installed=self.initial,
            repo=self.repo,
            inputs=["s\n"],
            backend=profiles.PacmanTransactionBackend(pacman_runner=runner),
        )
        self.assertEqual(code, 1, out + err)
        self.assertIn("STATE_INVALID", err)
        self.assertEqual(runner.calls, [])

    def test_corrupt_state_blocks_install_and_does_not_get_overwritten(self):
        self.fixture.write_state_raw("{roto")
        runner = make_fake_runner({"installed": set(self.initial)})
        code, out, err, _ = run_cli_main(
            self.args(),
            installed=self.initial,
            repo=self.repo,
            inputs=["s\n"],
            backend=profiles.PacmanTransactionBackend(pacman_runner=runner),
        )
        self.assertEqual(code, 1, out + err)
        self.assertIn("STATE_INVALID", err)
        self.assertEqual(runner.calls, [])
        self.assertEqual(self.state_path.read_text(encoding="utf-8"), "{roto")

    def test_pacman_real_state_wins_over_persistent_record(self):
        code, out, err, state = run_cli_main(
            self.args(),
            installed=self.initial,
            repo=self.repo,
            inputs=["s\n"],
        )
        self.assertEqual(code, 0, out + err)
        installed_all = set(state["installed"])
        # Registro dice failed, pero pacman tiene todos los paquetes: manda pacman.
        raw = self.read_state()
        raw["profiles"]["development"]["status"] = "failed"
        raw["profiles"]["development"]["transaction"]["status"] = "failed"
        self.state_path.write_text(json.dumps(raw), encoding="utf-8")
        code, out, err, _ = run_cli_main(
            ["profile", "installed", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir, "--selection-file", str(self.fixture.selection_file)],
            installed=installed_all,
            repo=self.repo,
        )
        self.assertEqual(code, 0, err)
        dev = {p["id"]: p for p in json.loads(out)["profiles"]}["development"]
        self.assertEqual(dev["status"], "installed")
        self.assertEqual(dev["missing"], [])
        # Registro installed, pero falta un paquete real -> partial/inconsistent real.
        raw["profiles"]["development"]["status"] = "installed"
        self.state_path.write_text(json.dumps(raw), encoding="utf-8")
        partial = set(installed_all)
        partial.discard("git")
        code, out, err, _ = run_cli_main(
            ["profile", "installed", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir, "--selection-file", str(self.fixture.selection_file)],
            installed=partial,
            repo=self.repo,
        )
        self.assertEqual(code, 0, err)
        dev = {p["id"]: p for p in json.loads(out)["profiles"]}["development"]
        self.assertEqual(dev["status"], "partially_installed")
        self.assertEqual(dev["missing"], ["git"])
        # Ningún paquete real pese a registro installed -> inconsistent.
        code, out, err, _ = run_cli_main(
            ["profile", "installed", "--json", "--profiles-root", self.root,
             "--state-dir", self.state_dir, "--selection-file", str(self.fixture.selection_file)],
            installed=set(),
            repo=self.repo,
        )
        self.assertEqual(code, 0, err)
        dev = {p["id"]: p for p in json.loads(out)["profiles"]}["development"]
        self.assertEqual(dev["status"], "inconsistent")

    def test_interrupted_partial_install_can_be_resumed(self):
        interrupted_runner = make_fake_runner(
            {"installed": set(self.initial)},
            returncode=130,
            interrupted=True,
            install_some=True,
        )
        code, out, err, state = run_cli_main(
            self.args(),
            installed=self.initial,
            repo=self.repo,
            inputs=["s\n"],
            backend=profiles.PacmanTransactionBackend(pacman_runner=interrupted_runner),
        )
        self.assertEqual(code, 5)
        rec = self.validate_state()["profiles"]["development"]
        self.assertEqual(rec["transaction"]["status"], "interrupted")
        self.assertEqual(rec["status"], "partial")
        # Reintento: no es no-op; instala lo que falta y verifica estado real.
        holder = {}

        def factory(st):
            holder["runner"] = make_fake_runner(st)
            return holder["runner"]

        code, out, err, state = run_cli_main(
            self.args(),
            installed=state["installed"],
            repo=self.repo,
            inputs=["s\n"],
            runner_factory=factory,
        )
        self.assertEqual(code, 0, out + err)
        self.assertIn("Transacción completada y verificada", out)
        self.assertTrue(holder["runner"].calls)
        installed_missing = set(state["installed"])
        self.assertTrue(
            {"git", "python", "python-pytest"}.issubset(installed_missing)
        )
        rec = self.validate_state()["profiles"]["development"]
        self.assertEqual(rec["transaction"]["status"], "completed")
        self.assertEqual(rec["status"], "installed")
        self.assertEqual(rec["verification"]["missing"], [])


class TestPrivileges(TransactionFixture):
    def test_privilege_missing_is_exit_4_without_changes(self):
        fixture = ProfileFixture()
        self.addCleanup(fixture.cleanup)
        fixture.write_base_and_dev()

        class DeniedBackend:
            def execute(self, request, *, confirmed):
                raise profiles.ProfileError("PRIVILEGE_REQUIRED", "sin elevación")

        code, out, err, _ = run_cli_main(
            [
                "profile", "install", "development",
                "--profiles-root", str(fixture.root),
                "--state-dir", str(fixture.state_dir),
            ],
            installed=self.initial,
            repo=self.repo,
            inputs=["s\n"],
            backend=DeniedBackend(),
        )
        self.assertEqual(code, 4)
        self.assertIn("PRIVILEGE_REQUIRED", err)
        self.assertFalse((fixture.state_dir / "state.json").exists())

    def test_privilege_prompt_sigterm_is_cancelled_exit_4(self):
        calls = []

        def privilege_runner(cmd):
            calls.append(cmd)
            os.kill(os.getpid(), signal.SIGTERM)
            return 0

        backend = profiles.PacmanTransactionBackend(privilege_runner=privilege_runner)
        with mock.patch.object(backend, "_privileged_command", return_value=["sudo", "--", "x"]), \
                mock.patch.object(profiles.os, "geteuid", return_value=1000):
            with self.assertRaises(profiles.ProfileError) as ctx:
                backend.execute(
                    {
                        "root": self.root,
                        "state_dir": self.state_dir,
                        "profile_ids": ["development"],
                    },
                    confirmed=True,
                )
        self.assertEqual(ctx.exception.code, "PRIVILEGE_REQUIRED")
        self.assertIn("cancelada o falló", ctx.exception.message)
        self.assertEqual(len(calls), 1)
        self.assertFalse(self.state_path.exists())

    def test_privileged_helper_interrupted_state_maps_exit_5(self):
        # Genera un estado válido con un install simulado y lo marca interrumpido.
        holder = {}
        run_cli_main(
            self.args(),
            installed=self.initial,
            repo=self.repo,
            inputs=["s\n"],
            runner_factory=lambda st: holder.setdefault("r", make_fake_runner(st)),
        )
        self.assertTrue(self.state_path.exists())
        raw = self.read_state()
        raw["profiles"]["development"]["status"] = "partial"
        raw["profiles"]["development"]["transaction"]["status"] = "interrupted"

        def helper_writes_state(cmd):
            self.state_path.write_text(json.dumps(raw), encoding="utf-8")
            os.utime(self.state_path, ns=(time.time_ns(), time.time_ns()))
            return 5

        backend = profiles.PacmanTransactionBackend(
            privilege_runner=helper_writes_state
        )
        request = {
            "root": self.root,
            "state_dir": self.state_dir,
            "profile_ids": ["development"],
            "include_optional": [],
            "accept_mixed": False,
            "accept_proprietary": False,
        }
        with mock.patch.object(backend, "_privileged_command", return_value=["sudo", "--", "x"]):
            result = backend._execute_privileged(request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["exit_code"], 5)
        self.assertEqual(result["error_code"], "TRANSACTION_INTERRUPTED")

    def test_privileged_success_without_packages_fails_final_verification(self):
        backend = profiles.PacmanTransactionBackend(privilege_runner=lambda cmd: 0)
        with mock.patch.object(profiles.os, "geteuid", return_value=1000), \
                mock.patch.object(backend, "_privileged_command", return_value=["sudo", "--", "x"]):
            code, out, err, _ = run_cli_main(
                self.args(),
                installed=self.initial,
                repo=self.repo,
                inputs=["s\n"],
                backend=backend,
            )
        # El helper devolvió rc=0 pero pacman -Qq no muestra los paquetes: falla cerrado.
        self.assertEqual(code, 5, out + err)
        self.assertIn("VERIFICATION_FAILED", err)
        self.assertFalse(self.state_path.exists())


if __name__ == "__main__":
    unittest.main()
