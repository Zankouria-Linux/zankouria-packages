#!/usr/bin/env python3
"""Pruebas M-03: Include de pacman.conf y evaluación SigLevel/TrustAll."""

import contextlib
import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import profile_support  # noqa: E402,F401

from zankourialib import cli  # noqa: E402
from zankourialib.repo import (  # noqa: E402
    evaluate_pacman_conf,
    evaluate_siglevel,
    parse_pacman_conf,
    repo_summary,
)


class TestSigLevelEvaluation(unittest.TestCase):
    def test_secure_policies(self):
        for value in (
            "Required DatabaseOptional",
            "Required",
            "Required TrustedOnly",
            "Required DatabaseOptional TrustedOnly",
            "Required PackageRequired DatabaseOptional",
        ):
            with self.subTest(value=value):
                secure, reasons = evaluate_siglevel(value)
                self.assertTrue(secure, reasons)
                self.assertEqual(reasons, [])

    def test_insecure_policies_fail_closed(self):
        for value, token in (
            ("TrustAll", "TrustAll"),
            ("Required TrustAll", "TrustAll"),
            ("Required DatabaseTrustAll", "TrustAll"),
            ("Never", "Never"),
            ("Required DatabaseNever", "Never"),
            ("Optional", "Required"),
            ("Required PackageOptional", "Required"),
            ("", "SigLevel no definido"),
            ("Required TokenRaro", "desconocido"),
            ("Required DatabaseNever TrustAll", "TrustAll"),
        ):
            with self.subTest(value=value):
                secure, reasons = evaluate_siglevel(value)
                self.assertFalse(secure)
                self.assertTrue(any(token.lower() in r.lower() for r in reasons), reasons)


class TestIncludeAndRepoSummary(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="zankouria-repo-test-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.conf = self.root / "pacman.conf"
        conf_d = self.root / "conf.d"
        repos_d = conf_d / "repos"
        repos_d.mkdir(parents=True)
        (repos_d / "core.conf").write_text(
            "[core]\nServer = https://core.invalid/$repo/os/$arch\n", encoding="utf-8"
        )
        (conf_d / "mirror-extra").write_text(
            "Server = https://mirror1.invalid/extra\n"
            "Server = https://mirror2.invalid/extra\n",
            encoding="utf-8",
        )
        (repos_d / "extra.conf").write_text(
            "[extra]\nSigLevel = Required DatabaseOptional\nInclude = ../mirror-extra\n",
            encoding="utf-8",
        )
        (conf_d / "zankouria.conf").write_text(
            "[zankouria]\nInclude = zankouria-mirrors\n", encoding="utf-8"
        )
        (conf_d / "zankouria-mirrors").write_text(
            "Server = file:///arch-snapshot/repos/$repo/os/$arch\n", encoding="utf-8"
        )
        self.conf.write_text(
            "# comentario\n"
            "[options]\n"
            "Architecture = x86_64\n"
            "SigLevel = Required DatabaseOptional\n"
            "LocalFileSigLevel = Required\n"
            "RemoteFileSigLevel = Required\n"
            "Include = conf.d/repos/*.conf\n"
            "Include = conf.d/zankouria.conf\n",
            encoding="utf-8",
        )

    def test_include_glob_relative_nested_and_mirrorlist(self):
        evaluated = evaluate_pacman_conf(self.conf)
        self.assertTrue(evaluated["present"])
        self.assertEqual(evaluated["errors"], [])
        repos = {repo.name: repo for repo in evaluated["repos"]}
        self.assertEqual(sorted(repos), ["core", "extra", "zankouria"])
        self.assertEqual(repos["core"].servers, ["https://core.invalid/$repo/os/$arch"])
        self.assertEqual(
            repos["extra"].servers,
            ["https://mirror1.invalid/extra", "https://mirror2.invalid/extra"],
        )
        self.assertEqual(repos["zankouria"].servers, ["file:///arch-snapshot/repos/$repo/os/$arch"])
        self.assertEqual(repos["core"].siglevel_source, "global")
        self.assertEqual(repos["core"].effective_siglevel, "Required DatabaseOptional")
        self.assertEqual(repos["extra"].siglevel_source, "repo")
        self.assertEqual(repos["zankouria"].siglevel_source, "global")
        self.assertEqual(len(evaluated["includes"]), 5)
        self.assertTrue(all(repo.secure for repo in evaluated["repos"]))

        summary = repo_summary(str(self.conf), str(self.root / "repo"), str(self.root / "gpg"), str(self.root / "dev.gpg"))
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["insecure"], [])
        self.assertEqual(summary["parse_errors"], [])
        self.assertEqual(summary["names"], ["core", "extra", "zankouria"])
        self.assertEqual(summary["zankouria_siglevel"], "Required DatabaseOptional")
        self.assertIn("Include", self.conf.read_text(encoding="utf-8"))

    def test_repo_override_trustall_detected_without_modifying_file(self):
        before = hashlib.sha256(self.conf.read_bytes()).hexdigest()
        (self.root / "conf.d" / "repos" / "extra.conf").write_text(
            "[extra]\nSigLevel = TrustAll\nServer = https://extra.invalid/$repo/os/$arch\n",
            encoding="utf-8",
        )
        summary = repo_summary(str(self.conf))
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["insecure"], ["extra"])
        self.assertIn("TrustAll", " ".join(summary["insecure_details"]["extra"]))
        with mock.patch.object(cli, "repo_summary", return_value=summary):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = cli.cmd_repo_status()
        self.assertEqual(rc, 1)
        self.assertIn("INSEGURA", out.getvalue())
        self.assertIn("TrustAll", out.getvalue())
        self.assertIn("INSEGURO", out.getvalue())
        # No se modifica pacman.conf.
        self.assertEqual(hashlib.sha256(self.conf.read_bytes()).hexdigest(), before)

    def test_missing_include_glob_and_cycle_fail_closed(self):
        self.conf.write_text(
            "[options]\nSigLevel = Required DatabaseOptional\nInclude = no-existe/*.conf\n",
            encoding="utf-8",
        )
        summary = repo_summary(str(self.conf))
        self.assertFalse(summary["ok"])
        self.assertTrue(any("Include sin coincidencias" in e for e in summary["parse_errors"]))
        with mock.patch.object(cli, "repo_summary", return_value=summary):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(cli.cmd_repo_status(), 1)
        self.assertIn("Include sin coincidencias", err.getvalue())

        a = self.root / "a.conf"
        b = self.root / "b.conf"
        a.write_text(
            "[options]\nSigLevel = Required DatabaseOptional\n[core]\nInclude = b.conf\n",
            encoding="utf-8",
        )
        b.write_text("Include = a.conf\n", encoding="utf-8")
        evaluated = evaluate_pacman_conf(a)
        self.assertTrue(any("circular" in e for e in evaluated["errors"]))
        summary = repo_summary(str(a))
        self.assertFalse(summary["ok"])

    def test_missing_pacman_conf_and_effective_override(self):
        missing = repo_summary(str(self.root / "no-existe.conf"))
        self.assertFalse(missing["ok"])
        self.assertFalse(missing["present"])
        self.assertEqual(missing["names"], [])
        self.assertTrue(missing["parse_errors"])

        # Repo con SigLevel inseguro propio frente a global seguro.
        (self.root / "conf.d" / "repos" / "extra.conf").write_text(
            "[extra]\nSigLevel = Required PackageOptional\nServer = https://x\n",
            encoding="utf-8",
        )
        summary = repo_summary(str(self.conf))
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["insecure"], ["extra"])
        self.assertIn("optional", " ".join(summary["insecure_details"]["extra"]).lower())

        # Global TrustAll afecta a repos sin override (core/zankouria).
        self.conf.write_text(
            "[options]\nSigLevel = TrustAll\nInclude = conf.d/repos/core.conf\n",
            encoding="utf-8",
        )
        summary = repo_summary(str(self.conf))
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["insecure"], ["core"])

    def test_legacy_parse_pacman_conf_returns_entries(self):
        repos = parse_pacman_conf(str(self.conf))
        self.assertEqual([r.name for r in repos], ["core", "extra", "zankouria"])
        self.assertEqual(repos[1].siglevel, "Required DatabaseOptional")

    def test_repo_status_secure_returns_zero(self):
        summary = repo_summary(str(self.conf))
        self.assertTrue(summary["ok"])
        with mock.patch.object(cli, "repo_summary", return_value=summary):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = cli.cmd_repo_status()
        self.assertEqual(rc, 0, out.getvalue())
        self.assertIn("Estado de repositorios/firmas: OK", out.getvalue())
        self.assertIn("Includes resueltos", out.getvalue())


if __name__ == "__main__":
    unittest.main()
