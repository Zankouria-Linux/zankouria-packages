import contextlib
import importlib.util
import io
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

SPEC = importlib.util.spec_from_file_location("clean_chroot_contract_unit", SCRIPT)
contract = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(contract)


class PacmanConfPolicyTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="zankouria-pacman-unit-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.entries = contract.parse_checksum_entries(CHECKSUMS)
        self._counter = 0

    def temp_config(self, source, transform):
        self._counter += 1
        target = self.root / f"case-{self._counter}.conf"
        target.write_text(transform(source.read_text(encoding="utf-8")), encoding="utf-8")
        return target

    def validate(self, config_path):
        contract.validate_pacman_conf(config_path, SNAPSHOT, self.entries)

    def assert_rejected(self, config_path):
        with self.assertRaises(contract.Stop) as ctx:
            self.validate(config_path)
        self.assertEqual(ctx.exception.code, "SNAPSHOT_PACMAN_CONF")

    def test_upstream_fixture_passes(self):
        self.validate(UPSTREAM_CONF)

    def test_zankouria_fixture_passes(self):
        self.validate(ZANKOURIA_CONF)

    def test_trustall_rejected(self):
        config = self.temp_config(
            ZANKOURIA_CONF,
            lambda text: text.replace(
                "SigLevel = Required DatabaseOptional",
                "SigLevel = TrustAll",
                1,
            ),
        )
        self.assert_rejected(config)

    def test_unexpected_repo_rejected(self):
        config = self.temp_config(
            UPSTREAM_CONF,
            lambda text: text + "\n[multilib]\n"
            "SigLevel = Required DatabaseOptional\n"
            "Server = file:///arch-snapshot/repos/$repo/os/$arch\n",
        )
        self.assert_rejected(config)

    def test_disallowed_path_rejected(self):
        config = self.temp_config(
            UPSTREAM_CONF,
            lambda text: text.replace(
                "GPGDir = /etc/pacman.d/gnupg",
                "GPGDir = /home/carlos/gnupg",
                1,
            ),
        )
        self.assert_rejected(config)

    def test_missing_key_rejected(self):
        missing_gpgdir = self.temp_config(
            UPSTREAM_CONF,
            lambda text: text.replace("GPGDir = /etc/pacman.d/gnupg\n", "", 1),
        )
        self.assert_rejected(missing_gpgdir)

        keydir = self.root / "keyring"
        keydir.mkdir()
        pkgbuild = keydir / "PKGBUILD"
        pkgbuild.write_text(
            "pkgname=zankouria-keyring-fixture\nsource=('missing.gpg')\n"
            f"sha256sums=('{'0' * 64}')\n",
            encoding="utf-8",
        )
        with self.assertRaises(contract.Stop) as ctx:
            contract.validate_keyring_material(pkgbuild)
        self.assertEqual(ctx.exception.code, "TRUST_MATERIAL_MISSING")

    def test_ambiguous_or_contradictory_value_rejected(self):
        cases = (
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
        )
        for transform in cases:
            with self.subTest(transform=transform):
                self.assert_rejected(self.temp_config(UPSTREAM_CONF, transform))

    def test_missing_validator_or_exception_fails_closed(self):
        argv = [
            "validate-pacman-conf",
            "--pacman-conf", str(ZANKOURIA_CONF),
            "--snapshot-dir", str(SNAPSHOT),
            "--checksums", str(CHECKSUMS),
        ]
        original = contract.validate_pacman_conf
        try:
            contract.validate_pacman_conf = None
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = contract.main(argv)
            self.assertEqual(rc, 1)
            self.assertIn("layer.pacman_conf=FAIL", out.getvalue())
            self.assertIn("PACMAN_VALIDATOR_UNAVAILABLE", err.getvalue())

            def boom(*_args, **_kwargs):
                raise RuntimeError("boom")

            contract.validate_pacman_conf = boom
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = contract.main(argv)
            self.assertEqual(rc, 1)
            self.assertIn("layer.pacman_conf=FAIL", out.getvalue())
            self.assertIn("PACMAN_VALIDATOR_ERROR", err.getvalue())
        finally:
            contract.validate_pacman_conf = original


if __name__ == "__main__":
    unittest.main()
