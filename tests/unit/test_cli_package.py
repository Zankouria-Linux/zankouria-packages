#!/usr/bin/env python3
"""Empaquetado reproducible de zankouria-cli, ayuda/completions y docs."""

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profile_support import ROOT  # noqa: E402

from zankourialib import cli  # noqa: E402

PKG = ROOT / "packages" / "tools" / "zankouria-cli"
TARBALL = PKG / "zankouria-cli-0.1.0.tar.gz"
PKGBUILD = PKG / "PKGBUILD"
SRCINFO = PKG / ".SRCINFO"
EXPECTED_MEMBERS = {
    "zankouria-cli-0.1.0/zankouria",
    "zankouria-cli-0.1.0/NOTICE",
    "zankouria-cli-0.1.0/zankouria-welcome-autostart",
    "zankouria-cli-0.1.0/autostart/zankouria-welcome.desktop",
    "zankouria-cli-0.1.0/plasma-welcomerc",
    "zankouria-cli-0.1.0/completions/zankouria.bash",
    "zankouria-cli-0.1.0/completions/_zankouria",
    *{
        f"zankouria-cli-0.1.0/zankourialib/{name}"
        for name in (
            "__init__.py",
            "cli.py",
            "profiles.py",
            "doctor.py",
            "system.py",
            "repo.py",
            "gpu.py",
            "util.py",
            "welcome.py",
        )
    },
}


GENERATOR = PKG / "build-tarball.py"
_SPEC = importlib.util.spec_from_file_location("zankouria_cli_build_tarball", GENERATOR)
_GEN = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_GEN)


def build_tarball(out_path: Path, overlay_dir=None, overlay_revision=None) -> None:
    out_path.write_bytes(
        _GEN.build_tarball_bytes(
            overlay_dir=overlay_dir, overlay_revision=overlay_revision
        )
    )


class PackageTest(unittest.TestCase):
    def test_pkgbuild_deps_sources_and_install_layout(self):
        text = PKGBUILD.read_text(encoding="utf-8")
        self.assertIn("pkgname=zankouria-cli", text)
        self.assertIn("depends=('python' 'python-yaml' 'zankouria-profiles' 'kdialog')", text)
        self.assertIn("source=('zankouria-cli-0.1.0.tar.gz')", text)
        match = re.search(r"sha256sums=\('([0-9a-f]{64})'\)", text)
        self.assertIsNotNone(match)
        actual = hashlib.sha256(TARBALL.read_bytes()).hexdigest()
        self.assertEqual(match.group(1), actual)
        for token in (
            "/usr/bin/zankouria",
            "/usr/lib/zankouria/zankourialib",
            "/usr/lib/zankouria/zankouria-welcome-autostart",
            "/etc/xdg/autostart/zankouria-welcome.desktop",
            "/etc/xdg/plasma-welcomerc",
            "/usr/share/licenses/zankouria-cli/NOTICE",
            "/usr/share/bash-completion/completions/zankouria",
            "/usr/share/zsh/site-functions/_zankouria",
        ):
            self.assertIn(token, text)
        self.assertNotIn("replace_me", text.lower())

    def test_tarball_contents_modes_and_reproducible(self):
        with tarfile.open(TARBALL, "r:gz") as archive:
            members = {m.name: m for m in archive.getmembers() if m.isfile()}
            script = archive.extractfile(
                "zankouria-cli-0.1.0/zankouria-welcome-autostart"
            ).read().decode("utf-8")
            launcher = archive.extractfile(
                "zankouria-cli-0.1.0/zankouria"
            ).read().decode("utf-8")
        self.assertTrue(launcher.startswith("#!/usr/bin/python3 -I\n"))
        self.assertNotIn("/usr/bin/env python3", launcher)
        self.assertTrue(EXPECTED_MEMBERS <= set(members))
        self.assertIn('kdialog --title "Zankouria Welcome" --msgbox "$text"', script)
        self.assertNotIn("kdialog --msgbox --title", script)
        self.assertIn("welcome-seen NO se marca", script)
        self.assertIn("autostart.log", script)
        with tarfile.open(TARBALL, "r:gz") as archive:
            welcomerc = archive.extractfile(
                "zankouria-cli-0.1.0/plasma-welcomerc"
            ).read().decode("utf-8")
        self.assertIn("LastSeenVersion=99.0.0", welcomerc)
        self.assertIn("ShowUpdatePage=false", welcomerc)
        self.assertEqual(members["zankouria-cli-0.1.0/zankouria"].mode & 0o777, 0o755)
        self.assertEqual(
            members["zankouria-cli-0.1.0/zankouria-welcome-autostart"].mode & 0o777, 0o755
        )
        self.assertEqual(
            members["zankouria-cli-0.1.0/autostart/zankouria-welcome.desktop"].mode & 0o777,
            0o644,
        )
        self.assertFalse(
            any("__pycache__" in name or name.endswith(".pyc") for name in members)
        )
        # Cabecera gzip fija (mtime=0, OS=Unix, sin nombre): portable.
        self.assertEqual(
            TARBALL.read_bytes()[:10], b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x03"
        )
        self.assertTrue(GENERATOR.is_file())
        self.assertNotIn("zankouria-cli-0.1.0/build-tarball.py", members)
        provenance_name = "zankouria-cli-0.1.0/DIAGNOSTICS-PROVENANCE.json"
        with tempfile.TemporaryDirectory() as tmp:
            if provenance_name not in members:
                rebuilt = Path(tmp) / "rebuilt.tar.gz"
                build_tarball(rebuilt)
                # Dos regeneraciones distintas y el tarball versionado deben ser
                # idénticos byte a byte sin depender de tar/gzip/zlib del sistema.
                second = Path(tmp) / "rebuilt2.tar.gz"
                build_tarball(second)
                self.assertEqual(TARBALL.read_bytes(), rebuilt.read_bytes())
                self.assertEqual(rebuilt.read_bytes(), second.read_bytes())
                self.assertEqual(
                    hashlib.sha256(TARBALL.read_bytes()).hexdigest(),
                    hashlib.sha256(rebuilt.read_bytes()).hexdigest(),
                )
                check_path = rebuilt
            else:
                # Integración cruzada: el tarball incorpora módulos de
                # diagnóstico de Agent 3 vía overlay sin editar esas fuentes en
                # esta rama. Se valida el manifiesto cerrado, los hashes y que
                # una regeneración determinista con el overlay reconstruya el
                # mismo tarball byte a byte.
                with tarfile.open(TARBALL, "r:gz") as archive:
                    manifest = json.loads(
                        archive.extractfile(provenance_name).read().decode("ascii")
                    )
                    packaged_doctor = archive.extractfile(
                        "zankouria-cli-0.1.0/zankourialib/doctor.py"
                    ).read()
                self.assertIn(b"def build_report(", packaged_doctor)
                self.assertIn(b"def checks(", packaged_doctor)
                self.assertEqual(manifest["schema_version"], "1.0")
                self.assertEqual(
                    manifest["kind"], "zankouria.cli.diagnostics-overlay"
                )
                self.assertTrue(manifest["source_revision"])
                self.assertTrue(manifest["files"])
                overlay_tmp = Path(tmp) / "overlay"
                allowed_reserved = {
                    "cli.py",
                    "profiles.py",
                    "welcome.py",
                    "util.py",
                    "__init__.py",
                }
                allowed_owned = {
                    "zankourialib/doctor.py",
                    "zankourialib/system.py",
                    "zankourialib/repo.py",
                    "zankourialib/gpu.py",
                }
                with tarfile.open(TARBALL, "r:gz") as archive:
                    for entry in manifest["files"]:
                        rel = entry["path"]
                        self.assertRegex(
                            rel, r"^zankourialib/[a-z_][a-z0-9_]*\.py$"
                        )
                        self.assertNotIn(rel.split("/")[-1], allowed_reserved)
                        if rel not in allowed_owned:
                            self.assertFalse(
                                (PKG / rel).exists(),
                                "el overlay no puede sobrescribir módulos existentes",
                            )
                        member_name = f"zankouria-cli-0.1.0/{rel}"
                        self.assertIn(member_name, members)
                        data = archive.extractfile(member_name).read()
                        self.assertEqual(
                            hashlib.sha256(data).hexdigest(), entry["sha256"]
                        )
                        self.assertEqual(len(data), entry["size"])
                        target = overlay_tmp / rel
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(data)
                rebuilt = Path(tmp) / "rebuilt.tar.gz"
                build_tarball(
                    rebuilt,
                    overlay_dir=overlay_tmp,
                    overlay_revision=manifest["source_revision"],
                )
                second = Path(tmp) / "rebuilt2.tar.gz"
                build_tarball(
                    second,
                    overlay_dir=overlay_tmp,
                    overlay_revision=manifest["source_revision"],
                )
                self.assertEqual(TARBALL.read_bytes(), rebuilt.read_bytes())
                self.assertEqual(rebuilt.read_bytes(), second.read_bytes())
                check_path = rebuilt
            # El gzip almacenado es válido y extraíble por tarfile estándar.
            with tarfile.open(check_path, "r:gz") as archive:
                extracted = archive.extractfile("zankouria-cli-0.1.0/zankouria")
                self.assertIsNotNone(extracted)
                self.assertEqual(
                    extracted.read(), (PKG / "zankouria").read_bytes()
                )
                self.assertEqual(archive.getmember("zankouria-cli-0.1.0").uid, 0)
                self.assertEqual(
                    archive.getmember("zankouria-cli-0.1.0").mtime, 1767225600
                )

    def test_overlay_includes_only_diagnostics_and_new_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            overlay = Path(tmp) / "overlay-pkg"
            shutil.copytree(PKG, overlay, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            (overlay / "zankourialib" / "doctor.py").write_text(
                "# doctor overlay\n", encoding="utf-8"
            )
            (overlay / "zankourialib" / "ban.py").write_text(
                "# nuevo módulo diagnóstico\n", encoding="utf-8"
            )
            # Módulos de Agent 2 en el overlay no deben entrar ni sobrescribir.
            (overlay / "zankourialib" / "cli.py").write_text(
                "# no debe empaquetarse\n", encoding="utf-8"
            )
            out = Path(tmp) / "with-overlay.tar.gz"
            build_tarball(out, overlay_dir=overlay, overlay_revision="abc1234")
            with tarfile.open(out, "r:gz") as archive:
                members = {m.name: m for m in archive.getmembers() if m.isfile()}
                doctor = archive.extractfile(
                    "zankouria-cli-0.1.0/zankourialib/doctor.py"
                ).read().decode("utf-8")
                new_module = archive.extractfile(
                    "zankouria-cli-0.1.0/zankourialib/ban.py"
                ).read().decode("utf-8")
                cli_text = archive.extractfile(
                    "zankouria-cli-0.1.0/zankourialib/cli.py"
                ).read().decode("utf-8")
                manifest = json.loads(
                    archive.extractfile(
                        "zankouria-cli-0.1.0/DIAGNOSTICS-PROVENANCE.json"
                    ).read().decode("ascii")
                )
            self.assertEqual(doctor, "# doctor overlay\n")
            self.assertEqual(new_module, "# nuevo módulo diagnóstico\n")
            self.assertEqual(cli_text, (PKG / "zankourialib" / "cli.py").read_text(encoding="utf-8"))
            self.assertIn("zankouria-cli-0.1.0/zankourialib/ban.py", members)
            self.assertEqual(manifest["source_revision"], "abc1234")
            self.assertEqual(
                {item["path"] for item in manifest["files"]},
                {
                    "zankourialib/doctor.py",
                    "zankourialib/system.py",
                    "zankourialib/repo.py",
                    "zankourialib/gpu.py",
                    "zankourialib/ban.py",
                },
            )
            second = Path(tmp) / "with-overlay2.tar.gz"
            build_tarball(second, overlay_dir=overlay, overlay_revision="abc1234")
            self.assertEqual(out.read_bytes(), second.read_bytes())
            # Symlink en overlay se rechaza (seguridad de empaquetado).
            bad = Path(tmp) / "bad-overlay"
            shutil.copytree(overlay, bad)
            (bad / "zankourialib" / "gpu.py").unlink()
            (bad / "zankourialib" / "gpu.py").symlink_to("/etc/passwd")
            with self.assertRaises((FileNotFoundError, ValueError)):
                build_tarball(Path(tmp) / "bad.tar.gz", overlay_dir=bad)

    def test_srcinfo_matches_makepkg_when_available(self):
        if shutil.which("makepkg") is None:
            self.skipTest("makepkg no disponible en este entorno")
        result = subprocess.run(
            ["makepkg", "--printsrcinfo"],
            cwd=str(PKG),
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, SRCINFO.read_text(encoding="utf-8"))
        self.assertIn("depends = zankouria-profiles", result.stdout)
        self.assertIn("depends = python-yaml", result.stdout)
        self.assertIn("depends = kdialog", result.stdout)

    def test_help_lists_canonical_commands_and_alias(self):
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                cli.main(["--help"])
        except SystemExit as exc:
            self.assertEqual(exc.code, 0)
        text = out.getvalue()
        for command in ("welcome", "profile", "doctor", "repo", "gpu", "system", "info"):
            self.assertIn(command, text)
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                cli.main(["profile", "--help"])
        except SystemExit as exc:
            self.assertEqual(exc.code, 0)
        profile_help = out.getvalue()
        for command in ("list", "show", "check", "plan", "install", "installed"):
            self.assertIn(command, profile_help)
        self.assertIn("apply", profile_help)
        self.assertIn("alias temporal", profile_help)
        self.assertNotIn("_commit", profile_help)
        # Flags documentados de install.
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                cli.main(["profile", "install", "--help"])
        except SystemExit as exc:
            self.assertEqual(exc.code, 0)
        for flag in (
            "--profiles-root",
            "--profiles-dir",
            "--state-dir",
            "--include-optional",
            "--accept-mixed",
            "--accept-proprietary",
        ):
            self.assertIn(flag, out.getvalue())

    def test_completions_cover_commands_flags_and_bash_syntax(self):
        bash = (PKG / "completions" / "zankouria.bash").read_text(encoding="utf-8")
        zsh = (PKG / "completions" / "_zankouria").read_text(encoding="utf-8")
        for text in (bash, zsh):
            for token in (
                "profile", "list", "show", "check", "plan", "install", "installed",
                "--profiles-root", "--include-optional", "--accept-mixed",
                "--accept-proprietary",
            ):
                self.assertIn(token, text)
            self.assertNotIn("_commit", text)
        syntax = subprocess.run(
            ["bash", "-n", str(PKG / "completions" / "zankouria.bash")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(syntax.returncode, 0, syntax.stderr)
        if shutil.which("zsh") is not None:
            syntax = subprocess.run(
                ["zsh", "-n", str(PKG / "completions" / "_zankouria")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(syntax.returncode, 0, syntax.stderr)

    def test_readme_notice_document_contract(self):
        readme = (PKG / "README.md").read_text(encoding="utf-8")
        for token in (
            "/usr/share/zankouria/profiles/",
            "/var/lib/zankouria/profiles/state.json",
            "/etc/zankouria/profile-selection.json",
            "installed_size_bytes",
            "`required` + `recommended`",
            "`--include-optional PKG`",
            "`--accept-mixed`",
            "`--accept-proprietary`",
            "kdialog",
            '--title "Zankouria Welcome" --msgbox',
            "/etc/xdg/plasma-welcomerc",
            "LastSeenVersion=99.0.0",
            "ShowUpdatePage=false",
            "X-KDE-autostart-after=panel",
            "autostart.log",
            "**no** se marca `welcome-seen`",
            "ZANKOURIA_WELCOME_DELAY",
            "`profile apply`",
            "No existe reversión automática",
            "PacmanTransactionBackend",
            "pkexec",
            "OnlyShowIn=KDE;",
            "welcome-seen",
            "Include",
            "SigLevel",
            "TrustAll",
            "PACKAGE_QUERY_UNAVAILABLE",
            "CONFIRMATION_REQUIRED",
            "TRANSACTION_INTERRUPTED",
        ):
            self.assertIn(token, readme)
        notice = (PKG / "NOTICE").read_text(encoding="utf-8")
        self.assertIn("zankouria-profiles", notice)
        self.assertIn("python-yaml", notice)
        root_readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("zankouria-welcome-autostart", root_readme)
        self.assertIn("build-tarball.py", root_readme)


if __name__ == "__main__":
    unittest.main()
