import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".github/workflows/scripts/clean_chroot_contract.py"
WORKFLOW_CLEAN = ROOT / ".github/workflows/clean-chroot-build.yml"
WORKFLOW_CI = ROOT / ".github/workflows/ci.yml"

APPROVED_SHA = "a" * 40
OTHER_SHA = "b" * 40
SNAPSHOT_ID = "arch-x86_64-2026-12-10-" + "1" * 64
TRUST_DOMAIN = "zankouria-production"
ALLOWED_DOMAINS = "zankouria-production,zankouria-test"
VALID_PACMAN_CONF = """[options]
Architecture = x86_64
SigLevel = Required DatabaseOptional
LocalFileSigLevel = Required
RemoteFileSigLevel = Required

[core]
Server = file:///arch-snapshot/repos/$repo/os/$arch
"""


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    return sha256_bytes(Path(path).read_bytes())


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, sort_keys=True) + "\n", encoding="utf-8")


def make_keyring(root, *, skip=False, create_key=True, mismatch=False):
    keydir = root / "keyring-fixture"
    keydir.mkdir(parents=True, exist_ok=True)
    keyfile = keydir / "zankouria-key.gpg"
    content = b"TEST-ONLY-FIXTURE-NOT-A-REAL-KEY\n"
    if create_key:
        keyfile.write_bytes(content)
    if skip:
        sums = "SKIP"
    elif mismatch:
        sums = "0" * 64
    else:
        sums = sha256_bytes(content)
    pkgbuild = keydir / "PKGBUILD"
    pkgbuild.write_text(
        "pkgname=zankouria-keyring-fixture\nsource=('zankouria-key.gpg')\n"
        f"sha256sums=('{sums}')\n",
        encoding="utf-8",
    )
    return pkgbuild


def make_anchor(root, *, create=True):
    anchor = root / "anchor.json"
    if create:
        anchor.write_text('{"test_only": true, "domain": "zankouria-test"}\n', encoding="utf-8")
    return anchor


def make_verifier(root, mode="pass"):
    path = root / f"mock-verify-arch-snapshot-{mode}"
    script = f"""#!/usr/bin/env python3
import argparse
import json
import pathlib
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--snapshot-dir")
parser.add_argument("--snapshot-id")
parser.add_argument("--lock")
parser.add_argument("--trust-domain")
parser.add_argument("--report")
args = parser.parse_args()
mode = {mode!r}
if mode == "fail_rc":
    print("mock verifier failure", file=sys.stderr)
    sys.exit(2)
if mode == "no_report":
    sys.exit(0)
if mode == "report_false":
    report = {{"verification": {{"performed": False, "result": "pass"}}}}
elif mode == "report_result_fail":
    report = {{"verification": {{"performed": True, "result": "fail"}}}}
elif mode == "report_domain_wrong":
    report = {{"trust_domain": "other-domain", "verification": {{"performed": True, "result": "pass"}}}}
else:
    report = {{
        "arch_snapshot_id": args.snapshot_id,
        "trust_domain": args.trust_domain,
        "verification": {{"performed": True, "result": "pass"}},
    }}
pathlib.Path(args.report).write_text(json.dumps(report), encoding="utf-8")
"""
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path, sha256_file(path)


def build_fixture(root, *, snapshot_id=SNAPSHOT_ID, trust_domain=TRUST_DOMAIN,
                  pacman_conf=VALID_PACMAN_CONF, lock_overrides=None, lock_raw=None):
    snap = root / "snapshots" / snapshot_id
    snap.mkdir(parents=True, exist_ok=True)
    manifest = {
        "kind": "zankouria.arch-snapshot",
        "schema_version": "1.0",
        "arch_snapshot_id": snapshot_id,
        "verification": {"performed": False, "note": "synthetic fixture"},
    }
    manifest_path = snap / "ARCH-SNAPSHOT.json"
    write_json(manifest_path, manifest)
    pacman_path = snap / "pacman.conf"
    pacman_path.write_text(pacman_conf, encoding="utf-8")
    checksums_path = snap / "checksums.sha256"
    checksums_path.write_text(
        f"{sha256_file(manifest_path)}  ARCH-SNAPSHOT.json\n"
        f"{sha256_file(pacman_path)}  pacman.conf\n",
        encoding="utf-8",
    )
    lock_path = root / "locks" / snapshot_id / "arch-snapshot.lock"
    lock = {
        "schema_version": "1.0",
        "kind": "zankouria.arch-snapshot.lock",
        "architecture": "x86_64",
        "arch_snapshot_id": snapshot_id,
        "manifest_sha256": {"algorithm": "sha256", "value": sha256_file(manifest_path)},
        "checksums_sha256": {"algorithm": "sha256", "value": sha256_file(checksums_path)},
        "manifest_role": "release-manifest",
        "trust_domain": trust_domain,
    }
    if lock_overrides:
        lock.update(lock_overrides)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if lock_raw is not None:
        lock_path.write_text(lock_raw, encoding="utf-8")
    else:
        write_json(lock_path, lock)
    return {
        "root": root,
        "snapshot_dir": snap,
        "snapshot_lock": lock_path,
        "snapshot_id": snapshot_id,
        "trust_domain": trust_domain,
    }


class ContractTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="zankouria-ci-test-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *map(str, args)],
            capture_output=True,
            text=True,
            check=False,
        )

    def assert_fails_with(self, proc, code):
        output = proc.stdout + proc.stderr
        self.assertNotEqual(proc.returncode, 0, output)
        self.assertIn(f"[{code}]", output, output)

    def snapshot_args(self, fixture, stage="syntax", **extra):
        args = [
            "validate-snapshot",
            "--snapshot-dir", fixture["snapshot_dir"],
            "--snapshot-lock", fixture["snapshot_lock"],
            "--snapshot-id", fixture["snapshot_id"],
            "--expected-trust-domain", fixture["trust_domain"],
            "--allowed-trust-domains", ALLOWED_DOMAINS,
            "--stage", stage,
        ]
        for key, value in extra.items():
            if value is not None:
                args.extend([f"--{key.replace('_', '-')}", value])
        return args

    def preflight_args(self, **overrides):
        values = {
            "ref": "refs/heads/main",
            "linux_build_sha": APPROVED_SHA,
            "approved_linux_shas": f"{APPROVED_SHA},{OTHER_SHA}",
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

    def authorized_fixture(self, **fixture_kwargs):
        fixture = build_fixture(self.root, **fixture_kwargs)
        keyring = make_keyring(self.root, skip=False)
        anchor = make_anchor(self.root)
        verifier, verifier_sha = make_verifier(self.root, "pass")
        fixture.update({
            "keyring": keyring,
            "anchor": anchor,
            "verifier": verifier,
            "verifier_sha": verifier_sha,
        })
        return fixture

    # --- Capa 1: sintaxis del lock ---
    def test_valid_lock_syntax_positive_is_explicitly_unverified(self):
        fixture = build_fixture(self.root)
        proc = self.run_cli(*self.snapshot_args(fixture, "syntax"))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("layer.lock_syntax=pass", proc.stdout)
        self.assertIn("layer.provenance_signatures=not-verified", proc.stdout)
        self.assertIn("layer.trust_domain_authorization=not-authorized", proc.stdout)
        self.assertIn("status=syntax-only-unverified-not-authorized", proc.stdout)
        self.assertNotIn("Snapshot D y lock verificados", proc.stdout)

    def test_invalid_lock_json_and_duplicate_keys(self):
        fixture = build_fixture(self.root)
        fixture["snapshot_lock"].write_text("{not-json", encoding="utf-8")
        proc = self.run_cli(*self.snapshot_args(fixture, "syntax"))
        self.assert_fails_with(proc, "LOCK_JSON")

        raw = json.dumps({
            "arch_snapshot_id": SNAPSHOT_ID,
            "manifest_sha256": "0" * 64,
            "checksums_sha256": "0" * 64,
            "trust_domain": TRUST_DOMAIN,
        })
        duplicate = raw[:-1] + f', "trust_domain": "{TRUST_DOMAIN}"' + "}"
        fixture["snapshot_lock"].write_text(duplicate, encoding="utf-8")
        proc = self.run_cli(*self.snapshot_args(fixture, "syntax"))
        self.assert_fails_with(proc, "LOCK_JSON")

    def test_invalid_lock_hashes_fields_and_placeholders(self):
        fixture = build_fixture(self.root, lock_overrides={"manifest_sha256": "abc"})
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "syntax")), "LOCK_HASH_FORMAT")
        fixture = build_fixture(self.root, lock_overrides={"trust_domain": "PENDIENTE"})
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "syntax")), "LOCK_PLACEHOLDER")
        fixture = build_fixture(self.root, lock_overrides={"snapshot_base_url": "@URL@/x"})
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "syntax")), "LOCK_PLACEHOLDER")
        fixture = build_fixture(self.root, lock_overrides={"snapshot_base_url": "<URL_SIN_RENDERIZAR>"})
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "syntax")), "LOCK_PLACEHOLDER")

    def test_forbidden_root_fingerprint_variants_and_unknown_fields(self):
        for extra in (
            {"root_fingerprint": "x"},
            {"rootFingerprint": "x"},
            {"root-fingerprint": "x"},
            {"offline_bundle": {"rootFingerprint": "x"}},
            {"offline_bundle": {"anchor_fingerprint": "x"}},
        ):
            fixture = build_fixture(self.root, lock_overrides=extra)
            proc = self.run_cli(*self.snapshot_args(fixture, "syntax"))
            self.assert_fails_with(proc, "LOCK_FORBIDDEN_FIELD")
        fixture = build_fixture(self.root, lock_overrides={"campo_arbitrario": "x"})
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "syntax")), "LOCK_UNKNOWN_FIELD")

    def test_lock_id_date_metadata_and_mismatch(self):
        fixture = build_fixture(self.root)
        bad_id = "arch-x86_64-9999-99-99-" + "2" * 64
        proc = self.run_cli(*self.snapshot_args({**fixture, "snapshot_id": bad_id}, "syntax"))
        self.assert_fails_with(proc, "SNAPSHOT_ID_INVALID")

        fixture = build_fixture(self.root)
        fixture["snapshot_id"] = "arch-x86_64-2026-12-10-" + "3" * 64
        proc = self.run_cli(*self.snapshot_args(fixture, "syntax"))
        self.assert_fails_with(proc, "LOCK_ID_MISMATCH")

        for overrides, code in (
            ({"architecture": "arm64"}, "LOCK_ARCH"),
            ({"manifest_role": "wrong-role"}, "LOCK_ROLE"),
            ({"kind": "wrong-kind"}, "LOCK_KIND"),
            ({"trust_domain": "dominio_invalido"}, "LOCK_DOMAIN_INVALID"),
        ):
            fixture = build_fixture(self.root, lock_overrides=overrides)
            self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "syntax")), code)

    # --- Capa 2: hashes del snapshot ---
    def test_valid_snapshot_hashes_positive_still_unverified(self):
        fixture = build_fixture(self.root)
        proc = self.run_cli(*self.snapshot_args(fixture, "hashes"))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("layer.snapshot_hashes=pass", proc.stdout)
        self.assertIn("layer.provenance_signatures=not-verified", proc.stdout)
        self.assertIn("layer.trust_domain_authorization=not-authorized", proc.stdout)
        self.assertIn("status=hashes-match-unverified-not-authorized", proc.stdout)
        self.assertNotIn("Snapshot D y lock verificados", proc.stdout)
        self.assertIn("NO verificadas", proc.stdout)

    def test_wrong_manifest_and_checksums_hashes(self):
        fixture = build_fixture(self.root, lock_overrides={"manifest_sha256": "a" * 64})
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "hashes")), "LOCK_MANIFEST_HASH_MISMATCH")
        fixture = build_fixture(self.root, lock_overrides={"checksums_sha256": "b" * 64})
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "hashes")), "LOCK_CHECKSUMS_HASH_MISMATCH")

    def test_tampered_file_and_checksum_list_extra_or_missing(self):
        fixture = build_fixture(self.root)
        with open(fixture["snapshot_dir"] / "pacman.conf", "a", encoding="utf-8") as handle:
            handle.write("# tampered\n")
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "hashes")), "CHECKSUM_MISMATCH")

        fixture = build_fixture(self.root)
        (fixture["snapshot_dir"] / "extra.txt").write_text("extra\n", encoding="utf-8")
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "hashes")), "SNAPSHOT_EXTRA_FILE")

        fixture = build_fixture(self.root)
        checksums_path = fixture["snapshot_dir"] / "checksums.sha256"
        with open(checksums_path, "a", encoding="utf-8") as handle:
            handle.write(f"{'0' * 64}  missing-file\n")
        lock = json.loads(fixture["snapshot_lock"].read_text(encoding="utf-8"))
        lock["checksums_sha256"] = {"algorithm": "sha256", "value": sha256_file(checksums_path)}
        write_json(fixture["snapshot_lock"], lock)
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "hashes")), "SNAPSHOT_INCOMPLETE")

    def test_incomplete_snapshot_missing_required_files(self):
        for name in ("pacman.conf", "ARCH-SNAPSHOT.json", "checksums.sha256"):
            fixture = build_fixture(self.root)
            (fixture["snapshot_dir"] / name).unlink()
            proc = self.run_cli(*self.snapshot_args(fixture, "hashes"))
            self.assert_fails_with(proc, "SNAPSHOT_INCOMPLETE")

    def test_unsafe_or_rolling_pacman_conf_rejected(self):
        bad_confs = [
            VALID_PACMAN_CONF + "TrustAll\n",
            VALID_PACMAN_CONF.replace("Required DatabaseOptional", "Never"),
            VALID_PACMAN_CONF.replace("file:///arch-snapshot/", "https://geo.mirror.pkgbuild.com/"),
            VALID_PACMAN_CONF + "Include = /etc/pacman.d/mirrorlist\n",
            VALID_PACMAN_CONF + "X-Placeholder = @PLACEHOLDER@\n",
        ]
        for index, conf in enumerate(bad_confs):
            root = self.root / f"bad-pacman-{index}"
            fixture = build_fixture(root, pacman_conf=conf)
            proc = self.run_cli(*self.snapshot_args(fixture, "hashes"))
            self.assert_fails_with(proc, "SNAPSHOT_PACMAN_CONF")

    def test_snapshot_symlink_rejected(self):
        fixture = build_fixture(self.root)
        external = self.root / "external.txt"
        external.write_text("x", encoding="utf-8")
        os.symlink(external, fixture["snapshot_dir"] / "link.txt")
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "hashes")), "SNAPSHOT_SYMLINK")

    # --- Dominio y capas superiores fail-closed ---
    def test_domain_not_allowed_and_mismatch(self):
        fixture = build_fixture(self.root)
        proc = self.run_cli(*self.snapshot_args(fixture, "authorized", allowed_trust_domains="zankouria-test"))
        self.assert_fails_with(proc, "DOMAIN_NOT_ALLOWED")
        proc = self.run_cli(*self.snapshot_args(fixture, "authorized", expected_trust_domain="zankouria-test",
                                                allowed_trust_domains="zankouria-test"))
        self.assert_fails_with(proc, "DOMAIN_MISMATCH")
        proc = self.run_cli(*self.snapshot_args(fixture, "authorized", allowed_trust_domains=""))
        self.assert_fails_with(proc, "DOMAIN_LIST_EMPTY")
        fixture = build_fixture(self.root, trust_domain="other-domain")
        proc = self.run_cli(*self.snapshot_args(fixture, "authorized", expected_trust_domain="other-domain",
                                                allowed_trust_domains=ALLOWED_DOMAINS))
        self.assert_fails_with(proc, "DOMAIN_NOT_ALLOWED")

    def test_missing_verifier_never_claims_verified(self):
        fixture = self.authorized_fixture()
        for stage in ("provenance", "authorized"):
            args = self.snapshot_args(
                fixture, stage,
                keyring_pkgbuild=fixture["keyring"],
                trust_anchor=fixture["anchor"],
            )
            proc = self.run_cli(*args)
            self.assert_fails_with(proc, "VERIFIER_UNAVAILABLE")
            output = proc.stdout + proc.stderr
            self.assertIn("layer.provenance_signatures=not-verified/FAIL", output)
            self.assertIn("verification.performed=false", output)
            self.assertNotIn("provenance_signatures=verified", output)
            self.assertNotIn("status=authorized", output)

    def test_keyring_missing_skip_and_hash_mismatch_fail_closed(self):
        fixture = build_fixture(self.root)
        anchor = make_anchor(self.root)
        verifier, verifier_sha = make_verifier(self.root, "pass")
        common = dict(
            stage="authorized",
            trust_anchor=anchor,
            verifier=verifier,
            verifier_sha256=verifier_sha,
        )
        cases = [
            ("SKIP", make_keyring(self.root / "key-skip", skip=True), "TRUST_MATERIAL_SKIP"),
            ("MISSING", make_keyring(self.root / "key-missing", skip=False, create_key=False), "TRUST_MATERIAL_MISSING"),
            ("HASH", make_keyring(self.root / "key-hash", skip=False, mismatch=True), "TRUST_MATERIAL_HASH"),
        ]
        for _, pkgbuild, code in cases:
            proc = self.run_cli(*self.snapshot_args(fixture, keyring_pkgbuild=pkgbuild, **common))
            self.assert_fails_with(proc, code)
        proc = self.run_cli(*self.snapshot_args(fixture, keyring_pkgbuild=None, **common))
        self.assert_fails_with(proc, "TRUST_MATERIAL_MISSING")

        keyring = make_keyring(self.root / "key-good", skip=False)
        missing_anchor = self.root / "missing-anchor.json"
        proc = self.run_cli(*self.snapshot_args(fixture, stage="authorized", keyring_pkgbuild=keyring,
                                                trust_anchor=missing_anchor, verifier=verifier,
                                                verifier_sha256=verifier_sha))
        self.assert_fails_with(proc, "TRUST_ANCHOR_MISSING")

        repo_pkgbuild = ROOT / "packages/keyring/zankouria-keyring/PKGBUILD"
        proc = self.run_cli(*self.snapshot_args(fixture, keyring_pkgbuild=repo_pkgbuild, **common))
        self.assert_fails_with(proc, "TRUST_MATERIAL_SKIP")

    def test_verifier_failures_and_report_requirements(self):
        fixture = build_fixture(self.root)
        keyring = make_keyring(self.root, skip=False)
        anchor = make_anchor(self.root)
        verifier, verifier_sha = make_verifier(self.root, "pass")
        base = self.snapshot_args(fixture, stage="authorized", keyring_pkgbuild=keyring, trust_anchor=anchor)

        proc = self.run_cli(*base, "--verifier", verifier)
        self.assert_fails_with(proc, "VERIFIER_UNPINNED")
        proc = self.run_cli(*base, "--verifier", self.root / "no-existe", "--verifier-sha256", "c" * 64)
        self.assert_fails_with(proc, "VERIFIER_UNAVAILABLE")
        proc = self.run_cli(*base, "--verifier", verifier, "--verifier-sha256", "d" * 64)
        self.assert_fails_with(proc, "VERIFIER_HASH_MISMATCH")

        for mode, code in (
            ("fail_rc", "VERIFIER_FAILED"),
            ("no_report", "VERIFIER_REPORT_INCOMPLETE"),
            ("report_false", "VERIFIER_REPORT_INCOMPLETE"),
            ("report_result_fail", "VERIFIER_REPORT_INCOMPLETE"),
            ("report_domain_wrong", "VERIFIER_REPORT_DOMAIN"),
        ):
            path, digest = make_verifier(self.root, mode)
            proc = self.run_cli(*base, "--verifier", path, "--verifier-sha256", digest)
            self.assert_fails_with(proc, code)

    def test_authorized_positive_requires_all_layers(self):
        fixture = self.authorized_fixture()
        proc = self.run_cli(*self.snapshot_args(
            fixture, "authorized",
            keyring_pkgbuild=fixture["keyring"],
            trust_anchor=fixture["anchor"],
            verifier=fixture["verifier"],
            verifier_sha256=fixture["verifier_sha"],
        ))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("layer.lock_syntax=pass", proc.stdout)
        self.assertIn("layer.snapshot_hashes=pass", proc.stdout)
        self.assertIn("layer.provenance_signatures=verified-by-external-verifier", proc.stdout)
        self.assertIn("verification.performed=true", proc.stdout)
        self.assertIn("layer.trust_domain_authorization=authorized", proc.stdout)
        self.assertIn("status=authorized", proc.stdout)
        self.assertIn("verificador externo fijado por SHA-256", proc.stdout)

    # --- Preflight / allowlist / parámetros ---
    def test_preflight_positive_only_validates_syntax(self):
        proc = self.run_cli(*self.preflight_args())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("layer.input_syntax=pass", proc.stdout)
        self.assertIn("layer.snapshot_hashes=not-run", proc.stdout)
        self.assertIn("layer.provenance_signatures=not-verified", proc.stdout)
        self.assertIn("status=inputs-syntax-ok-unverified", proc.stdout)
        self.assertNotIn("Snapshot D y lock verificados", proc.stdout)

    def test_preflight_rejects_unauthorized_sha_and_bad_params(self):
        cases = [
            ({"linux_build_sha": OTHER_SHA, "approved_linux_shas": APPROVED_SHA}, "SHA_NOT_ALLOWED"),
            ({"linux_build_sha": OTHER_SHA, "approved_linux_shas": ""}, "SHA_ALLOWLIST_EMPTY"),
            ({"linux_build_sha": "abc", "approved_linux_shas": APPROVED_SHA}, "SHA_FORMAT"),
            ({"linux_build_sha": APPROVED_SHA.upper(), "approved_linux_shas": APPROVED_SHA}, "SHA_FORMAT"),
            ({"approved_linux_shas": APPROVED_SHA + ",zzz"}, "SHA_ALLOWLIST_INVALID"),
            ({"ref": "refs/heads/feature/x"}, "REF_NOT_MAIN"),
            ({"snapshot_id": "latest"}, "SNAPSHOT_ID_INVALID"),
            ({"snapshot_id": "arch-x86_64-2026-02-30-" + "1" * 64}, "SNAPSHOT_ID_INVALID"),
            ({"snapshot_dir": str(self.root / "snapshots" / ".." / "escape")}, "PATH_INVALID"),
            ({"snapshot_dir": "relative/path"}, "PATH_INVALID"),
            ({"snapshot_dir": "/outside/root/snapshot"}, "PATH_OUTSIDE_ROOT"),
            ({"snapshot_lock": str(self.root / "locks" / SNAPSHOT_ID / "otro.lock")}, "LOCK_NAME"),
            ({"trust_domain": "other-domain"}, "DOMAIN_NOT_ALLOWED"),
            ({"allowed_trust_domains": ""}, "DOMAIN_LIST_EMPTY"),
            ({"allowed_snapshot_root": ""}, "SNAPSHOT_ROOT_INVALID"),
        ]
        for overrides, code in cases:
            proc = self.run_cli(*self.preflight_args(**overrides))
            self.assert_fails_with(proc, code)

        proc = self.run_cli(*self.preflight_args(), "--parametro-arbitrario", "x")
        self.assertEqual(proc.returncode, 2)

    def test_gate_fails_explicitly_disabled(self):
        proc = self.run_cli("gate", "--build-enabled", "false")
        self.assert_fails_with(proc, "BUILD_DISABLED")
        self.assertIn("no se verifico snapshot ni firmas criptograficas", proc.stderr)
        proc = self.run_cli("gate", "--build-enabled", "true")
        self.assert_fails_with(proc, "BUILD_DISABLED_BY_CONTRACT")

    # --- Config de runner self-hosted (futura, endurecida) ---
    def secure_config(self):
        return {
            "trigger": "workflow_dispatch",
            "ref": "refs/heads/main",
            "self_hosted": True,
            "environment": "zankouria-clean-chroot",
            "environment_requires_review": True,
            "environment_branch_policy_main_only": True,
            "permissions": {"contents": "read"},
            "concurrency": "packages-clean-chroot-main",
            "linux_build_sha": APPROVED_SHA,
            "approved_linux_shas": [APPROVED_SHA],
            "commit_is_ancestor_of_protected_main": True,
            "docker_privileged": False,
            "docker_network_host": False,
            "verifier_path": "/opt/zankouria/bin/verify-arch-snapshot",
            "verifier_sha256": "e" * 64,
            "trust_material_present": True,
            "keyring_skip": False,
            "trust_domain": "zankouria-test",
            "allowed_trust_domains": ["zankouria-test"],
        }

    def validate_config(self, cfg):
        path = self.root / "runner-config.json"
        write_json(path, cfg)
        return self.run_cli("validate-config", "--config", path)

    def test_runner_config_positive_requires_controls(self):
        proc = self.validate_config(self.secure_config())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("status=runner-config-valid-pending-owner-approval", proc.stdout)

        cfg = self.secure_config()
        cfg["self_hosted"] = False
        proc = self.validate_config(cfg)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("status=hosted-stub-disabled", proc.stdout)

    def test_runner_config_rejects_insecure_and_arbitrary(self):
        mutations = [
            ({"trigger": "pull_request"}, "RUNNER_TRIGGER_NOT_DISPATCH"),
            ({"trigger": "push"}, "RUNNER_TRIGGER_NOT_DISPATCH"),
            ({"trigger": "pull_request_target"}, "RUNNER_TRIGGER_NOT_DISPATCH"),
            ({"ref": "refs/heads/dev"}, "RUNNER_REF_NOT_MAIN"),
            ({"environment": ""}, "RUNNER_ENVIRONMENT_MISSING"),
            ({"environment": "nombre invalido!"}, "RUNNER_ENVIRONMENT_MISSING"),
            ({"environment_requires_review": False}, "RUNNER_REVIEW_REQUIRED"),
            ({"environment_branch_policy_main_only": False}, "RUNNER_ENV_BRANCH_POLICY"),
            ({"docker_privileged": True}, "RUNNER_DOCKER_PRIVILEGED"),
            ({"docker_network_host": True}, "RUNNER_NETWORK_HOST"),
            ({"linux_build_sha": OTHER_SHA}, "SHA_NOT_ALLOWED"),
            ({"linux_build_sha": "short"}, "SHA_FORMAT"),
            ({"approved_linux_shas": []}, "SHA_ALLOWLIST_EMPTY"),
            ({"commit_is_ancestor_of_protected_main": False}, "COMMIT_ORIGIN_UNVERIFIED"),
            ({"permissions": {"contents": "write"}}, "RUNNER_PERMISSIONS"),
            ({"permissions": {"contents": "read", "actions": "write"}}, "RUNNER_PERMISSIONS"),
            ({"concurrency": ""}, "RUNNER_CONCURRENCY"),
            ({"verifier_path": ""}, "RUNNER_VERIFIER_MISSING"),
            ({"verifier_path": "relative/verifier"}, "RUNNER_VERIFIER_MISSING"),
            ({"verifier_sha256": "not-a-sha"}, "RUNNER_VERIFIER_UNPINNED"),
            ({"trust_material_present": False}, "TRUST_MATERIAL_MISSING"),
            ({"keyring_skip": True}, "TRUST_MATERIAL_SKIP"),
            ({"trust_domain": "other-domain"}, "DOMAIN_NOT_ALLOWED"),
            ({"allowed_trust_domains": []}, "DOMAIN_LIST_EMPTY"),
            ({"trust_domain": "PENDIENTE"}, "DOMAIN_INVALID"),
            ({"campo_arbitrario": 1}, "UNKNOWN_PARAM"),
        ]
        for mutation, code in mutations:
            cfg = deepcopy(self.secure_config())
            cfg.update(mutation)
            proc = self.validate_config(cfg)
            self.assert_fails_with(proc, code)


class WorkflowStaticTest(unittest.TestCase):
    def load(self, path):
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    @staticmethod
    def trigger(doc):
        for key in ("on", True):
            if key in doc:
                return doc[key]
        raise AssertionError("trigger ausente")

    @staticmethod
    def walk_strings(obj):
        if isinstance(obj, str):
            yield obj
        elif isinstance(obj, dict):
            for key, value in obj.items():
                if isinstance(key, str):
                    yield key
                yield from WorkflowStaticTest.walk_strings(value)
        elif isinstance(obj, list):
            for value in obj:
                yield from WorkflowStaticTest.walk_strings(value)

    @staticmethod
    def run_blocks(doc):
        blocks = []
        for job in doc.get("jobs", {}).values():
            for step in job.get("steps", []):
                if "run" in step:
                    blocks.append(step["run"])
        return blocks

    def test_yaml_parse_and_shell_syntax(self):
        with tempfile.TemporaryDirectory(prefix="zankouria-bashn-") as tmp:
            for workflow in (WORKFLOW_CLEAN, WORKFLOW_CI):
                doc = self.load(workflow)
                self.assertIn("jobs", doc)
                for index, block in enumerate(self.run_blocks(doc)):
                    script = Path(tmp) / f"{workflow.stem}-{index}.sh"
                    script.write_text(block, encoding="utf-8")
                    proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
                    self.assertEqual(proc.returncode, 0, f"{workflow.name} bloque {index}: {proc.stderr}")
        source = SCRIPT.read_text(encoding="utf-8")
        compile(source, str(SCRIPT), "exec")

    def test_clean_chroot_workflow_is_disabled_stub_no_self_hosted(self):
        doc = self.load(WORKFLOW_CLEAN)
        self.assertEqual(list(self.trigger(doc).keys()), ["workflow_dispatch"])
        self.assertEqual(doc.get("permissions"), {})
        self.assertIn("concurrency", doc)
        jobs = doc["jobs"]
        self.assertEqual(list(jobs.keys()), ["contract-gate"])
        job = jobs["contract-gate"]
        self.assertEqual(job.get("runs-on"), "ubuntu-latest")
        self.assertEqual(job.get("permissions"), {"contents": "read"})
        self.assertIn("refs/heads/main", str(job.get("if", "")))
        self.assertIn("timeout-minutes", job)
        self.assertLessEqual(job["timeout-minutes"], 15)
        self.assertEqual(job.get("env", {}).get("ZANKOURIA_CLEAN_CHROOT_BUILD_ENABLED"), "false")
        inputs = self.trigger(doc)["workflow_dispatch"]["inputs"]
        self.assertEqual(set(inputs.keys()), {
            "linux_build_sha", "arch_snapshot_id", "arch_snapshot_dir", "arch_snapshot_lock",
        })
        for spec in inputs.values():
            self.assertEqual(spec.get("type"), "string")
            self.assertTrue(spec.get("required"))

        steps = job["steps"]
        self.assertGreaterEqual(len(steps), 3)
        checkout = steps[0]
        self.assertRegex(checkout["uses"], r"^actions/checkout@[0-9a-f]{40}$")
        self.assertEqual(checkout["with"].get("persist-credentials"), False)
        self.assertEqual(checkout["with"].get("fetch-depth"), 1)
        run_text = "\n".join(step["run"] for step in steps if "run" in step)
        self.assertIn("clean_chroot_contract.py preflight", run_text)
        self.assertIn("clean_chroot_contract.py gate", run_text)
        self.assertIn("set -euo pipefail", run_text)

        strings = list(self.walk_strings(doc))
        joined = "\n".join(strings)
        forbidden = (
            'runs-on": "self-hosted', "self-hosted", "${{ secrets.", "secrets.",
            "--privileged", "--network host", "docker run", "zankouria-dev-key",
            "ZANKOURIA_DEV_KEY_FILE", "make build-packages", "make -C", "upload-artifact",
        )
        for item in forbidden:
            self.assertNotIn(item, joined)

    def test_ci_workflow_keeps_hosted_nonrelease_and_runs_contract_tests(self):
        doc = self.load(WORKFLOW_CI)
        self.assertEqual(set(self.trigger(doc).keys()), {"push", "pull_request"})
        self.assertEqual(doc.get("permissions"), {})
        jobs = doc["jobs"]
        self.assertEqual(list(jobs.keys()), ["validate-hosted-nonrelease"])
        job = jobs["validate-hosted-nonrelease"]
        self.assertEqual(job.get("runs-on"), "ubuntu-latest")
        self.assertEqual(job.get("permissions"), {"contents": "read"})
        self.assertIn("timeout-minutes", job)
        image = job["container"]["image"]
        self.assertRegex(image, r"^archlinux@sha256:[0-9a-f]{64}$")
        runs = "\n".join(step.get("run", "") for step in job["steps"])
        self.assertIn("python-yaml", runs)
        self.assertIn("unittest discover -s tests/ci", runs)
        self.assertIn("make test test-coverage", runs)
        self.assertIn("make validate", runs)
        for step in job["steps"]:
            if step.get("uses"):
                self.assertRegex(step["uses"], r"^actions/checkout@[0-9a-f]{40}$")
                self.assertEqual(step.get("with", {}).get("persist-credentials"), False)
        joined = "\n".join(self.walk_strings(doc))
        for item in ("self-hosted", "${{ secrets.", "--privileged", "--network host"):
            self.assertNotIn(item, joined)


if __name__ == "__main__":
    unittest.main()
