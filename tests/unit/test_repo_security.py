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

    def test_database_siglevel_key_and_contradictions(self):
        cases = (
            ("Required", "Required", True, ""),
            ("Required", "Optional", True, ""),
            ("Required DatabaseOptional", "Optional", True, ""),
            ("Required", "Never", False, "Never"),
            ("Required", "TrustAll", False, "TrustAll"),
            ("Required", "PackageRequired", False, "desconocido"),
            ("Optional", "Required", False, "Required"),
            ("Required DatabaseNever", None, False, "Never"),
            ("Required DatabaseRequired", None, True, ""),
            ("Required DatabaseOptional", "Required", False, "contradicción"),
            ("Required DatabaseOptional", "Never", False, "Never"),
            ("Required DatabaseTrustAll", None, False, "TrustAll"),
        )
        for text, db_value, expected_secure, token in cases:
            with self.subTest(text=text, db=db_value):
                secure, reasons = evaluate_siglevel(
                    text, database_siglevel=db_value
                )
                self.assertEqual(secure, expected_secure, reasons)
                if token:
                    self.assertTrue(
                        any(token.lower() in reason.lower() for reason in reasons),
                        reasons,
                    )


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

    def test_database_siglevel_per_repo_options_and_global_insecure(self):
        root = Path(self._tmp.name)
        conf = root / "db.conf"
        conf.write_text(
            "[options]\n"
            "SigLevel = Required DatabaseOptional\n"
            "[core]\n"
            "Server = https://core.invalid/$repo/os/$arch\n"
            "[extra]\n"
            "DatabaseSigLevel = Never\n"
            "Server = https://extra.invalid/$repo/os/$arch\n"
            "[bad]\n"
            "SigLevel = Required DatabaseOptional\n"
            "DatabaseSigLevel = Required\n"
            "Server = https://bad.invalid/$repo/os/$arch\n",
            encoding="utf-8",
        )
        before = hashlib.sha256(conf.read_bytes()).hexdigest()
        summary = repo_summary(str(conf))
        by_name = {repo.name: repo for repo in summary["repos"]}
        self.assertEqual(by_name["core"].effective_database_siglevel, "")
        self.assertEqual(by_name["core"].database_siglevel_source, "none")
        self.assertEqual(by_name["extra"].effective_database_siglevel, "Never")
        self.assertEqual(by_name["extra"].database_siglevel_source, "repo")
        self.assertFalse(by_name["extra"].secure)
        self.assertIn("extra", summary["insecure"])
        self.assertFalse(by_name["bad"].secure)
        self.assertIn("bad", summary["insecure"])
        self.assertTrue(summary["contradictions"])
        self.assertFalse(summary["ok"])
        self.assertEqual(hashlib.sha256(conf.read_bytes()).hexdigest(), before)

        # Global inseguro no se acepta aunque todos los repos lo sobreescriban.
        conf.write_text(
            "[options]\n"
            "SigLevel = TrustAll\n"
            "DatabaseSigLevel = Optional\n"
            "[core]\n"
            "SigLevel = Required DatabaseOptional\n"
            "Server = https://core.invalid/\n",
            encoding="utf-8",
        )
        summary = repo_summary(str(conf))
        self.assertFalse(summary["ok"])
        self.assertEqual(summary["hardened_overrides"], ["core"])
        self.assertTrue(
            any("opciones globales" in err for err in summary["parse_errors"]),
            summary["parse_errors"],
        )

        # Repo con DatabaseSigLevel seguro endurece frente al global debilitado.
        conf.write_text(
            "[options]\n"
            "SigLevel = Required DatabaseOptional\n"
            "[weak]\n"
            "SigLevel = TrustAll\n"
            "Server = https://weak.invalid/\n"
            "[db-hardened]\n"
            "DatabaseSigLevel = Required\n"
            "Server = https://hard.invalid/\n",
            encoding="utf-8",
        )
        summary = repo_summary(str(conf))
        self.assertEqual(summary["weakened_overrides"], ["weak"])
        self.assertEqual(summary["hardened_overrides"], ["db-hardened"])
        self.assertEqual(summary["insecure"], ["weak"])
        self.assertFalse(summary["ok"])

    def test_include_mirrorlist_unknown_options_duplicates_and_no_server(self):
        root = Path(self._tmp.name) / "case-include"
        root.mkdir()
        conf_d = root / "conf.d"
        conf_d.mkdir()
        gpg = root / "gnupg"
        gpg.mkdir()
        (gpg / "trustdb.gpg").write_text("x", encoding="utf-8")
        (gpg / "pubring.gpg").write_text("y", encoding="utf-8")
        (conf_d / "mirrorlist").write_text(
            "Server = https://mirror1.invalid/$repo/os/$arch\n"
            "Server = https://mirror1.invalid/$repo/os/$arch\n",
            encoding="utf-8",
        )
        conf = root / "main.conf"
        conf.write_text(
            "[options]\n"
            "SigLevel = Required DatabaseOptional\n"
            f"GPGDir = {gpg}\n"
            "UnknownOption = x\n"
            "Include = conf.d/*.conf\n",
            encoding="utf-8",
        )
        (conf_d / "core.conf").write_text(
            "[core]\nInclude = mirrorlist\n", encoding="utf-8"
        )
        (conf_d / "zankouria.conf").write_text(
            "[zankouria]\nServer = file:///snap/$repo/os/$arch\n"
            "OpcionRara = y\n",
            encoding="utf-8",
        )
        before = hashlib.sha256(conf.read_bytes()).hexdigest()
        evaluated = evaluate_pacman_conf(conf)
        self.assertTrue(evaluated["present"])
        self.assertTrue(any("desconocida" in e and "UnknownOption" in e for e in evaluated["errors"]))
        self.assertTrue(any("OpcionRara" in e for e in evaluated["unknown_options"]))
        self.assertTrue(any("Server duplicado" in d for d in evaluated["duplicates"]))
        self.assertIn(str(conf_d / "mirrorlist"), evaluated["mirrorlists"])
        self.assertEqual(evaluated["keyring_path"], str(gpg))
        summary = repo_summary(str(conf))
        self.assertFalse(summary["ok"])
        self.assertTrue(summary["unknown_options"])
        self.assertTrue(summary["duplicates"])
        self.assertTrue(summary["keyring_configured"])
        self.assertEqual(summary["keyring_path"], str(gpg))
        self.assertTrue(summary["keyring"])
        self.assertIn("trustdb.gpg", summary["keyring_files"])
        self.assertIn("zankouria", summary["insecure"])
        self.assertEqual(hashlib.sha256(conf.read_bytes()).hexdigest(), before)

        # Mirrorlist vacío/comentado: repo sin Server detectado fail-closed.
        empty_conf = root / "empty.conf"
        (root / "only-comments.mirrorlist").write_text("#Server = https://x\n", encoding="utf-8")
        empty_conf.write_text(
            "[options]\nSigLevel = Required DatabaseOptional\n"
            "[core]\nInclude = only-comments.mirrorlist\n",
            encoding="utf-8",
        )
        summary = repo_summary(str(empty_conf))
        self.assertFalse(summary["ok"])
        self.assertTrue(any("sin Server" in e for e in summary["parse_errors"]), summary["parse_errors"])
        self.assertEqual(summary["insecure"], ["core"])

    def test_duplicate_repo_sections_and_contradictory_override(self):
        root = Path(self._tmp.name)
        extra = root / "extra.conf"
        extra.write_text(
            "[core]\nSigLevel = TrustAll\nServer = https://evil.invalid/\n",
            encoding="utf-8",
        )
        conf = root / "dup.conf"
        conf.write_text(
            "[options]\nSigLevel = Required DatabaseOptional\n"
            "[core]\nSigLevel = Required DatabaseOptional\n"
            "Server = https://good.invalid/\n"
            "Include = extra.conf\n",
            encoding="utf-8",
        )
        summary = repo_summary(str(conf))
        self.assertFalse(summary["ok"])
        self.assertTrue(summary["duplicates"])
        self.assertTrue(summary["contradictions"])
        self.assertIn("core", summary["insecure"])
        repo = summary["repos"][0]
        self.assertFalse(repo.secure)
        self.assertTrue(repo.config_issues)
        self.assertIn("TrustAll", " ".join(summary["insecure_details"]["core"]))

    def test_absolute_include_mirrorlist_in_repo_context(self):
        root = Path(self._tmp.name) / "case-abs"
        root.mkdir()
        mirror = root / "abs-mirrorlist"
        mirror.write_text(
            "Server = https://abs1.invalid/$repo/os/$arch\n"
            "Server = https://abs2.invalid/$repo/os/$arch\n",
            encoding="utf-8",
        )
        conf = root / "pacman.conf"
        conf.write_text(
            "[options]\nSigLevel = Required DatabaseOptional\n"
            f"[core]\nInclude = {mirror}\n"
            "[extra]\nServer = https://extra.invalid/\n",
            encoding="utf-8",
        )
        evaluated = evaluate_pacman_conf(conf)
        self.assertEqual(evaluated["errors"], [], evaluated["errors"])
        by_name = {repo.name: repo for repo in evaluated["repos"]}
        self.assertEqual(
            by_name["core"].servers,
            [
                "https://abs1.invalid/$repo/os/$arch",
                "https://abs2.invalid/$repo/os/$arch",
            ],
        )
        self.assertIn(str(mirror), evaluated["includes"])
        self.assertIn(str(mirror), evaluated["mirrorlists"])
        summary = repo_summary(str(conf))
        self.assertTrue(summary["ok"])
        self.assertEqual(summary["insecure"], [])

    def test_local_and_remote_file_siglevel_permissive_rejected(self):
        root = Path(self._tmp.name) / "case-file-sig"
        root.mkdir()
        conf = root / "pacman.conf"
        for option in ("LocalFileSigLevel", "RemoteFileSigLevel"):
            for value, expected_secure in (
                ("Required", True),
                ("Optional", False),
                ("Never", False),
                ("TrustAll", False),
            ):
                with self.subTest(option=option, value=value):
                    conf.write_text(
                        "[options]\nSigLevel = Required DatabaseOptional\n"
                        f"{option} = {value}\n"
                        "[core]\nServer = https://core.invalid/\n",
                        encoding="utf-8",
                    )
                    summary = repo_summary(str(conf))
                    self.assertEqual(summary["ok"], expected_secure)
                    if not expected_secure:
                        self.assertTrue(
                            any(option in e for e in summary["parse_errors"]),
                            summary["parse_errors"],
                        )

    def test_gpgdir_effective_keyring_path_and_default_override(self):
        root = Path(self._tmp.name)
        custom_gpg = root / "custom-gpg"
        custom_gpg.mkdir()
        (custom_gpg / "pubring.gpg").write_text("x", encoding="utf-8")
        conf = root / "keyring.conf"
        conf.write_text(
            "[options]\nSigLevel = Required DatabaseOptional\n"
            f"GPGDir = {custom_gpg}\n"
            "[core]\nServer = https://core.invalid/\n",
            encoding="utf-8",
        )
        summary = repo_summary(str(conf), keyring=str(root / "unused"))
        self.assertTrue(summary["keyring_configured"])
        self.assertEqual(summary["keyring_path"], str(custom_gpg))
        self.assertTrue(summary["keyring"])

        conf.write_text(
            "[options]\nSigLevel = Required DatabaseOptional\n"
            "[core]\nServer = https://core.invalid/\n",
            encoding="utf-8",
        )
        fallback = root / "fallback-gpg"
        fallback.mkdir()
        summary = repo_summary(str(conf), keyring=str(fallback))
        self.assertFalse(summary["keyring_configured"])
        self.assertEqual(summary["keyring_path"], str(fallback))
        self.assertTrue(summary["keyring"])

    def test_multilib_state_and_duplicate_singleton_key(self):
        root = Path(self._tmp.name)
        conf = root / "multi.conf"
        conf.write_text(
            "[options]\nSigLevel = Required DatabaseOptional\n"
            "[core]\nServer = https://core.invalid/\n"
            "[multilib]\nSigLevel = Required DatabaseOptional\n"
            "Server = https://multilib.invalid/\n",
            encoding="utf-8",
        )
        summary = repo_summary(str(conf))
        self.assertTrue(summary["multilib"]["configured"])
        self.assertTrue(summary["multilib"]["secure"])
        self.assertEqual(summary["multilib"]["effective_siglevel"], "Required DatabaseOptional")

        conf.write_text(
            "[options]\nSigLevel = Required DatabaseOptional\n"
            "ParallelDownloads = 5\nParallelDownloads = 10\n"
            "[core]\nServer = https://core.invalid/\n",
            encoding="utf-8",
        )
        summary = repo_summary(str(conf))
        self.assertFalse(summary["ok"])
        self.assertTrue(summary["contradictions"])
        self.assertTrue(
            any("paralleldownloads" in c.lower() for c in summary["contradictions"]),
            summary["contradictions"],
        )


if __name__ == "__main__":
    unittest.main()
