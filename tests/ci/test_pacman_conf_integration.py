import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".github/workflows/scripts/clean_chroot_contract.py"
FIXTURES = ROOT / "tests/ci/fixtures/pacman"
UPSTREAM_CONF = FIXTURES / "upstream.conf"
ZANKOURIA_CONF = FIXTURES / "zankouria.conf"
SNAPSHOT = FIXTURES / "snapshot"
CHECKSUMS = SNAPSHOT / "checksums.sha256"

APPROVED_SHA = "a" * 40
SNAPSHOT_ID = "arch-x86_64-2026-12-10-" + "1" * 64
TRUST_DOMAIN = "zankouria-production"
ALLOWED_DOMAINS = "zankouria-production,zankouria-test"


class PacmanConfIntegrationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="zankouria-pacman-it-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self._counter = 0

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), *map(str, args)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def validate_config(self, config_path, checksums=CHECKSUMS):
        args = [
            "validate-pacman-conf",
            "--pacman-conf", config_path,
            "--snapshot-dir", SNAPSHOT,
        ]
        if checksums is not None:
            args.extend(["--checksums", checksums])
        return self.run_cli(*args)

    def temp_config(self, source, transform):
        self._counter += 1
        target = self.root / f"case-{self._counter}.conf"
        target.write_text(transform(source.read_text(encoding="utf-8")), encoding="utf-8")
        return target

    def assert_rejected(self, config_path):
        proc = self.validate_config(config_path)
        output = proc.stdout + proc.stderr
        self.assertNotEqual(proc.returncode, 0, output)
        self.assertIn("[SNAPSHOT_PACMAN_CONF]", output)
        self.assertIn("layer.pacman_conf=FAIL", proc.stdout)
        self.assertNotIn("layer.pacman_conf=pass", output)

    def preflight_args(self, **overrides):
        values = {
            "ref": "refs/heads/main",
            "linux_build_sha": APPROVED_SHA,
            "approved_linux_shas": APPROVED_SHA,
            "snapshot_id": SNAPSHOT_ID,
            "snapshot_dir": str(self.root / "snapshots" / SNAPSHOT_ID),
            "snapshot_lock": str(self.root / "locks" / SNAPSHOT_ID / "arch-snapshot.lock"),
            "allowed_snapshot_root": str(self.root),
            "trust_domain": TRUST_DOMAIN,
            "allowed_trust_domains": ALLOWED_DOMAINS,
        }
        values.update(overrides)
        args = ["preflight"]
        for key, value in values.items():
            args.extend([f"--{key.replace('_', '-')}", value])
        return args

    def test_versioned_upstream_fixture_passes(self):
        proc = self.validate_config(UPSTREAM_CONF)
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("layer.pacman_conf=pass", proc.stdout)
        self.assertIn("status=pacman-conf-policy-ok-unverified", proc.stdout)
        self.assertIn("release_ready=false", proc.stdout)
        self.assertIn("NO verifica snapshot real", proc.stdout)

    def test_versioned_zankouria_fixture_passes(self):
        proc = self.validate_config(ZANKOURIA_CONF)
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("layer.pacman_conf=pass", proc.stdout)
        self.assertIn("release_ready=false", proc.stdout)

    def test_trustall_fixture_fails(self):
        config = self.temp_config(
            ZANKOURIA_CONF,
            lambda text: text.replace(
                "SigLevel = Required DatabaseOptional",
                "SigLevel = TrustAll",
                1,
            ),
        )
        self.assert_rejected(config)

    def test_unexpected_repo_fixture_fails(self):
        config = self.temp_config(
            UPSTREAM_CONF,
            lambda text: text + "\n[multilib]\n"
            "SigLevel = Required DatabaseOptional\n"
            "Server = file:///arch-snapshot/repos/$repo/os/$arch\n",
        )
        self.assert_rejected(config)

    def test_disallowed_path_fixture_fails(self):
        config = self.temp_config(
            UPSTREAM_CONF,
            lambda text: text.replace(
                "GPGDir = /etc/pacman.d/gnupg",
                "GPGDir = /home/carlos/gnupg",
                1,
            ),
        )
        self.assert_rejected(config)

    def test_missing_keyring_or_required_key_fails(self):
        for transform in (
            lambda text: text.replace("GPGDir = /etc/pacman.d/gnupg\n", "", 1),
            lambda text: text.replace(
                "[core]\nSigLevel = Required DatabaseOptional\n",
                "[core]\n",
                1,
            ),
        ):
            with self.subTest(transform=transform):
                self.assert_rejected(self.temp_config(UPSTREAM_CONF, transform))

    def test_ambiguous_or_contradictory_fixture_fails(self):
        for transform in (
            lambda text: text.replace(
                "Architecture = x86_64\n",
                "Architecture = x86_64\nArchitecture = auto\n",
                1,
            ),
            lambda text: text.replace(
                "SigLevel = Required DatabaseOptional\nLocalFileSigLevel",
                "SigLevel = Required DatabaseOptional DatabaseOptional\nLocalFileSigLevel",
                1,
            ),
            lambda text: text.replace(
                "Architecture = x86_64",
                "Architecture = x86_64 auto",
                1,
            ),
        ):
            with self.subTest(transform=transform):
                self.assert_rejected(self.temp_config(UPSTREAM_CONF, transform))

    def test_preflight_runs_pacman_validator_on_versioned_fixture(self):
        proc = self.run_cli(*self.preflight_args())
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("layer.pacman_conf=pass", proc.stdout)
        self.assertIn("pacman_conf.scope=versioned-fixture-only", proc.stdout)
        self.assertIn("layer.snapshot_hashes=not-run", proc.stdout)
        self.assertIn("release_ready=false", proc.stdout)
        self.assertNotIn("Snapshot D y lock verificados", proc.stdout)

    def test_preflight_rejects_trustall_fixture(self):
        config = self.temp_config(
            ZANKOURIA_CONF,
            lambda text: text.replace(
                "SigLevel = Required DatabaseOptional",
                "SigLevel = TrustAll",
                1,
            ),
        )
        proc = self.run_cli(*self.preflight_args(), "--pacman-conf", config)
        output = proc.stdout + proc.stderr
        self.assertNotEqual(proc.returncode, 0, output)
        self.assertIn("[SNAPSHOT_PACMAN_CONF]", output)
        self.assertIn("layer.pacman_conf=FAIL", proc.stdout)
        self.assertNotIn("layer.pacman_conf=pass", output)
        self.assertNotIn("layer.snapshot_hashes=pass", output)

    def test_makefile_and_ci_wire_real_pacman_target(self):
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("validate: validate-pacman", makefile)
        self.assertIn("validate-pacman-conf", makefile)
        self.assertIn("tests/ci/fixtures/pacman/upstream.conf", makefile)
        self.assertIn("tests/ci/fixtures/pacman/zankouria.conf", makefile)
        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertIn("make validate", ci)

    def test_make_validate_pacman_target_executes_validator(self):
        proc = subprocess.run(
            ["make", "validate-pacman"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("== pacman.conf policy: tests/ci/fixtures/pacman/upstream.conf", proc.stdout)
        self.assertIn("== pacman.conf policy: tests/ci/fixtures/pacman/zankouria.conf", proc.stdout)
        self.assertIn("layer.pacman_conf=pass", proc.stdout)
        self.assertIn("release_ready=false", proc.stdout)


if __name__ == "__main__":
    unittest.main()
