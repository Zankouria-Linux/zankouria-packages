#!/usr/bin/env python3
"""Sentinel `welcome-seen`: 0 bytes/corrupto no debe suprimir Welcome."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "packages" / "tools" / "zankouria-cli" / "zankouria-welcome-autostart"


class WelcomeSentinelTest(unittest.TestCase):
    def _fake_bin(self, tmp, *, kdialog_log, with_mv=False):
        bin_dir = Path(tmp) / "bin"
        bin_dir.mkdir(exist_ok=True)
        for name in ("date", "mktemp", "mkdir", "cat", "rm", "id", "sleep"):
            target = Path("/usr/bin") / name
            if target.exists() and not (bin_dir / name).exists():
                os.symlink(target, bin_dir / name)
        if with_mv and not (bin_dir / "mv").exists():
            os.symlink("/usr/bin/mv", bin_dir / "mv")
        (bin_dir / "kdialog").write_text(
            "#!/bin/sh\n"
            f"printf '%s\\n' \"$*\" >> {kdialog_log}\n"
            "exit 0\n",
            encoding="utf-8",
        )
        (bin_dir / "kdialog").chmod(0o755)
        (bin_dir / "zankouria").write_text(
            "#!/bin/sh\necho 'WELCOME-TEXT-FAKE'\n", encoding="utf-8"
        )
        (bin_dir / "zankouria").chmod(0o755)
        return bin_dir

    def _run(self, tmp, *, with_mv=False, args=()):
        log = Path(tmp) / "kdialog.log"
        bin_dir = self._fake_bin(tmp, kdialog_log=log, with_mv=with_mv)
        env = os.environ.copy()
        env.update(
            {
                "HOME": str(Path(tmp) / "home"),
                "XDG_STATE_HOME": str(Path(tmp) / "state"),
                "XDG_CURRENT_DESKTOP": "KDE",
                "DISPLAY": ":99",
                "PATH": str(bin_dir),
                "ZANKOURIA_WELCOME_DELAY": "0",
            }
        )
        env.pop("WAYLAND_DISPLAY", None)
        result = subprocess.run(
            [shutil.which("bash") or "/bin/bash", str(SCRIPT), *args],
            capture_output=True,
            text=True,
            env=env,
            timeout=20,
            check=False,
        )
        return result, log

    def test_zero_byte_sentinel_does_not_suppress_and_is_rewritten_valid(self):
        if os.geteuid() == 0:
            self.skipTest("script para usuario no-root")
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state" / "zankouria"
            state.mkdir(parents=True)
            sentinel = state / "welcome-seen"
            sentinel.write_bytes(b"")
            result, log = self._run(tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(log.is_file(), "Welcome debe mostrarse con sentinel de 0 bytes")
            self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 1)
            text = sentinel.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("closed_at="), text)
            self.assertEqual(len(text.splitlines()), 1)
            log_text = (state / "autostart.log").read_text(encoding="utf-8")
            self.assertIn("welcome-seen presente pero inválido", log_text)
            # Segundo login con sentinel ya válido: no reaparece.
            result, log = self._run(tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 1)

    def test_corrupt_sentinel_variants_do_not_suppress_welcome(self):
        if os.geteuid() == 0:
            self.skipTest("script para usuario no-root")
        variants = (
            "basura\n",
            "closed_at=\n",
            "closed_at=no-es-fecha\n",
            "closed_at=2026-01-01T00:00:00Z\nextra\n",
            "closed_at=2026-13-99T99:99:99Z\n",
            "  closed_at=2026-01-01T00:00:00Z\n",
        )
        for variant in variants:
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as tmp:
                state = Path(tmp) / "state" / "zankouria"
                state.mkdir(parents=True)
                (state / "welcome-seen").write_text(variant, encoding="utf-8")
                result, log = self._run(tmp)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(log.is_file(), f"sentinel corrupto suprimió Welcome: {variant!r}")
                self.assertIn(
                    "closed_at=",
                    (state / "welcome-seen").read_text(encoding="utf-8"),
                )

    def test_valid_sentinel_suppresses_until_force(self):
        if os.geteuid() == 0:
            self.skipTest("script para usuario no-root")
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state" / "zankouria"
            state.mkdir(parents=True)
            sentinel = state / "welcome-seen"
            sentinel.write_text("closed_at=2026-12-17T12:00:00Z\n", encoding="utf-8")
            result, log = self._run(tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(log.exists(), "sentinel válido debe suprimir Welcome")
            result, log = self._run(tmp, args=("--force",))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(log.read_text(encoding="utf-8").splitlines()), 1)
            self.assertNotEqual(
                sentinel.read_text(encoding="utf-8"),
                "closed_at=2026-12-17T12:00:00Z\n",
            )

    def test_atomic_write_with_and_without_mv_leaves_no_tmp_file(self):
        if os.geteuid() == 0:
            self.skipTest("script para usuario no-root")
        for with_mv in (False, True):
            with self.subTest(with_mv=with_mv), tempfile.TemporaryDirectory() as tmp:
                state = Path(tmp) / "state" / "zankouria"
                state.mkdir(parents=True)
                result, log = self._run(tmp, with_mv=with_mv)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(log.is_file())
                entries = sorted(p.name for p in state.iterdir())
                self.assertIn("welcome-seen", entries)
                self.assertFalse(
                    any(name.startswith(".welcome-seen.tmp.") for name in entries),
                    entries,
                )
                self.assertEqual(
                    (state / "welcome-seen").read_text(encoding="utf-8").splitlines()[0][:10],
                    "closed_at=",
                )

    def test_unreadable_or_directory_sentinel_does_not_suppress(self):
        if os.geteuid() == 0:
            self.skipTest("permisos de lectura requieren usuario no-root")
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state" / "zankouria"
            state.mkdir(parents=True)
            sentinel = state / "welcome-seen"
            sentinel.write_text("closed_at=2026-12-17T12:00:00Z\n", encoding="utf-8")
            sentinel.chmod(0)
            try:
                result, log = self._run(tmp)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(log.is_file())
            finally:
                sentinel.chmod(0o644)
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state" / "zankouria"
            state.mkdir(parents=True)
            target = Path(tmp) / "otro"
            target.write_text("closed_at=2026-12-17T12:00:00Z\n", encoding="utf-8")
            (state / "welcome-seen").symlink_to(target)
            result, log = self._run(tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(log.is_file(), "un symlink no debe considerarse sentinel válido")
            self.assertFalse((state / "welcome-seen").is_symlink())
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state" / "zankouria"
            (state / "welcome-seen").mkdir(parents=True)
            result, log = self._run(tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(log.is_file())


if __name__ == "__main__":
    unittest.main()
