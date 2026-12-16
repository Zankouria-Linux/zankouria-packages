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
HoldPkg = pacman glibc
CheckSpace
NoProgressBar
VerbosePkgLists
SigLevel = Required DatabaseOptional
LocalFileSigLevel = Required
RemoteFileSigLevel = Required
NoExtract = etc/pacman.conf etc/pacman.d/mirrorlist
GPGDir = /etc/pacman.d/gnupg
DBPath = /var/lib/pacman
CacheDir = /var/cache/pacman/pkg
LogFile = /var/log/pacman.log
HookDir = /etc/pacman.d/hooks

[core]
SigLevel = Required DatabaseOptional
Server = file:///arch-snapshot/repos/$repo/os/$arch

[extra]
SigLevel = Required DatabaseOptional
Server = file:///arch-snapshot/repos/$repo/os/$arch
"""
VALID_ZANKOURIA_SECTION = """
[zankouria]
SigLevel = Required DatabaseRequired
Server = file:///arch-snapshot/repos/$repo/os/$arch
"""
VALID_PACMAN_CONF_ZANKOURIA = VALID_PACMAN_CONF + VALID_ZANKOURIA_SECTION


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    return sha256_bytes(Path(path).read_bytes())


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, sort_keys=True) + "\n", encoding="utf-8")


def report_set(path, value):
    return f"set {path} {json.dumps(value)}"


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
    mode_hash = sha256_bytes(mode.encode("utf-8"))[:12]
    path = root / f"mock-verify-arch-snapshot-{mode_hash}"
    script = '''#!/usr/bin/env python3
import argparse
import datetime
import hashlib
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
mode = __MODE__

if mode == "fail_rc":
    print("mock verifier failure", file=sys.stderr)
    sys.exit(2)
if mode == "no_report":
    sys.exit(0)
if mode == "mutate_lock":
    lock_path = pathlib.Path(args.lock)
    lock_path.write_bytes(lock_path.read_bytes() + b"\\n")

now = datetime.datetime.now(datetime.timezone.utc)

def fresh():
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")

report = {
    "schema_version": 1,
    "result": "pass",
    "scope": "experimental",
    "trust_domain": "upstream-arch",
    "snapshot_id": args.snapshot_id,
    "lock_sha256": hashlib.sha256(pathlib.Path(args.lock).read_bytes()).hexdigest(),
    "generated_at": fresh(),
    "verification": {
        "performed": True,
        "verifier": {
            "name": "verify-arch-snapshot",
            "version": "test-1.0",
            "sha256": hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(),
        },
        "checks": {
            "lock_schema": True,
            "file_hashes": True,
            "package_signatures": True,
            "database_integrity": True,
        },
    },
    "release_ready": False,
    "blockers": ["ZK-030", "ZK-007"],
}

def set_path(obj, path, value):
    parts = path.split(".")
    for key in parts[:-1]:
        obj = obj[key]
    obj[parts[-1]] = value

def del_path(obj, path):
    parts = path.split(".")
    for key in parts[:-1]:
        obj = obj[key]
    del obj[parts[-1]]

if mode.startswith("set "):
    rest = mode[4:]
    path_text, literal = rest.split(" ", 1)
    set_path(report, path_text, json.loads(literal))
elif mode.startswith("del "):
    del_path(report, mode[4:])
elif mode.startswith("ts_delta "):
    delta = int(mode.split(" ", 1)[1])
    report["generated_at"] = (now + datetime.timedelta(seconds=delta)).strftime("%Y-%m-%dT%H:%M:%SZ")

out = pathlib.Path(args.report)
if mode == "invalid_json":
    out.write_text("{not-json", encoding="utf-8")
elif mode == "duplicate_key":
    raw = json.dumps(report)
    out.write_text(raw[:-1] + ', "release_ready": false}', encoding="utf-8")
elif mode == "non_object":
    out.write_text("[]", encoding="utf-8")
elif mode == "bom":
    out.write_text("\\ufeff" + json.dumps(report), encoding="utf-8")
elif mode == "nan":
    out.write_text('{"schema_version": NaN}', encoding="utf-8")
else:
    out.write_text(json.dumps(report), encoding="utf-8")
'''.replace("__MODE__", repr(mode))
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)
    return path, sha256_file(path)


def build_fixture(root, *, snapshot_id=SNAPSHOT_ID, trust_domain=TRUST_DOMAIN,
                  pacman_conf=VALID_PACMAN_CONF, lock_overrides=None, lock_raw=None,
                  skip_repo_dbs=()):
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
    checksum_lines = [
        f"{sha256_file(manifest_path)}  ARCH-SNAPSHOT.json\n",
        f"{sha256_file(pacman_path)}  pacman.conf\n",
    ]
    for repo in ("core", "extra", "zankouria"):
        if repo == "zankouria" and "[zankouria]" not in pacman_conf:
            continue
        if repo in skip_repo_dbs:
            continue
        db_rel = f"repos/{repo}/os/x86_64/{repo}.db"
        db_path = snap / db_rel
        db_path.parent.mkdir(parents=True, exist_ok=True)
        db_path.write_bytes(f"SYNTHETIC-{repo}-DB-NOT-REAL\n".encode("utf-8"))
        checksum_lines.append(f"{sha256_file(db_path)}  {db_rel}\n")
    checksums_path = snap / "checksums.sha256"
    checksums_path.write_text("".join(checksum_lines), encoding="utf-8")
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

    def assert_pacman_rejected(self, prefix, confs):
        for index, conf in enumerate(confs):
            with self.subTest(case=index):
                fixture = build_fixture(self.root / f"{prefix}-{index}", pacman_conf=conf)
                proc = self.run_cli(*self.snapshot_args(fixture, "hashes"))
                self.assert_fails_with(proc, "SNAPSHOT_PACMAN_CONF")
                self.assertNotIn("layer.snapshot_hashes=pass", proc.stdout + proc.stderr)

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

    def test_lock_non_object_and_missing_required_fields_rejected(self):
        fixture = build_fixture(self.root)
        fixture["snapshot_lock"].write_text("[]", encoding="utf-8")
        self.assert_fails_with(self.run_cli(*self.snapshot_args(fixture, "syntax")), "LOCK_JSON")
        for field, code in (
            ("arch_snapshot_id", "LOCK_ID_MISMATCH"),
            ("manifest_sha256", "LOCK_HASH_FORMAT"),
            ("checksums_sha256", "LOCK_HASH_FORMAT"),
            ("trust_domain", "LOCK_DOMAIN_INVALID"),
        ):
            with self.subTest(field=field):
                fixture = build_fixture(self.root)
                lock = json.loads(fixture["snapshot_lock"].read_text(encoding="utf-8"))
                del lock[field]
                write_json(fixture["snapshot_lock"], lock)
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
        self.assertIn("NO se verifico procedencia", proc.stdout)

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
        self.assert_pacman_rejected("bad-pacman-basic", bad_confs)

    def test_pacman_conf_rejects_weak_siglevel_and_invalid_architecture(self):
        def options_sig(value):
            return VALID_PACMAN_CONF.replace(
                "SigLevel = Required DatabaseOptional\nLocalFileSigLevel",
                f"SigLevel = {value}\nLocalFileSigLevel",
                1,
            )

        def core_sig(conf, value):
            return conf.replace(
                "[core]\nSigLevel = Required DatabaseOptional",
                f"[core]\nSigLevel = {value}",
            )

        zankouria_valid = VALID_PACMAN_CONF_ZANKOURIA
        bad_confs = [
            VALID_PACMAN_CONF.replace("Architecture = x86_64", "Architecture = auto"),
            VALID_PACMAN_CONF.replace("Architecture = x86_64", "Architecture = aarch64"),
            VALID_PACMAN_CONF.replace("Architecture = x86_64", "Architecture = X86_64"),
            options_sig("Never"),
            options_sig("Optional"),
            options_sig("Required Optional"),
            options_sig("Required Never"),
            options_sig("Required TrustAll"),
            options_sig("TrustAll"),
            options_sig("Required PackageOptional"),
            options_sig("Required PackageNever"),
            options_sig("Required DatabaseNever"),
            options_sig("Required DatabaseTrustAll"),
            options_sig("Required DatabaseOptional DatabaseOptional"),
            options_sig("Required"),
            options_sig("DatabaseOptional"),
            options_sig("PackageRequired"),
            options_sig("Shiny DatabaseOptional"),
            core_sig(VALID_PACMAN_CONF, "Optional DatabaseOptional"),
            core_sig(VALID_PACMAN_CONF, "Required DatabaseRequired"),
            VALID_PACMAN_CONF.replace(
                "RemoteFileSigLevel = Required", "RemoteFileSigLevel = Never", 1
            ),
            VALID_PACMAN_CONF.replace(
                "LocalFileSigLevel = Required", "LocalFileSigLevel = Optional", 1
            ),
            VALID_PACMAN_CONF.replace(
                "LocalFileSigLevel = Required", "LocalFileSigLevel = PackageRequired", 1
            ),
            VALID_PACMAN_CONF.replace(
                "RemoteFileSigLevel = Required", "RemoteFileSigLevel = Required Required", 1
            ),
            VALID_PACMAN_CONF.replace("CheckSpace\n", "CheckSpace\nTrustAll\n", 1),
            zankouria_valid.replace(
                "[zankouria]\nSigLevel = Required DatabaseRequired",
                "[zankouria]\nSigLevel = Optional DatabaseOptional",
            ),
            zankouria_valid.replace(
                "[zankouria]\nSigLevel = Required DatabaseRequired",
                "[zankouria]\nSigLevel = Required DatabaseOptional",
            ),
            zankouria_valid.replace(
                "[zankouria]\nSigLevel = Required DatabaseRequired",
                "[zankouria]\nSigLevel = Required TrustAll",
            ),
        ]
        self.assert_pacman_rejected("bad-pacman-policy", bad_confs)

    def test_pacman_conf_rejects_unexpected_repos_servers_and_include(self):
        core_extra = VALID_PACMAN_CONF
        zankouria = VALID_PACMAN_CONF_ZANKOURIA
        bad_confs = [
            core_extra + "\n[multilib]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/$repo/os/$arch\n",
            core_extra + "\n[evil]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/$repo/os/$arch\n",
            core_extra.replace(
                """[extra]
SigLevel = Required DatabaseOptional
Server = file:///arch-snapshot/repos/$repo/os/$arch
""",
                "",
            ),
            core_extra.replace(
                """[core]
SigLevel = Required DatabaseOptional
Server = file:///arch-snapshot/repos/$repo/os/$arch

""",
                "",
            ),
            core_extra.replace(
                "file:///arch-snapshot/repos/$repo/os/$arch",
                "https://geo.mirror.pkgbuild.com/$repo/os/$arch",
                1,
            ),
            core_extra.replace(
                "file:///arch-snapshot/repos/$repo/os/$arch",
                "http://mirror.local/$repo/os/$arch",
                1,
            ),
            core_extra.replace(
                "file:///arch-snapshot/repos/$repo/os/$arch",
                "file:///etc/pacman.d/mirrorlist",
                1,
            ),
            core_extra.replace(
                "file:///arch-snapshot/repos/$repo/os/$arch",
                "file:///arch-snapshot/repos/extra/os/x86_64",
                1,
            ),
            core_extra.replace(
                "file:///arch-snapshot/repos/$repo/os/$arch",
                "file:///arch-snapshot/repos/$repo/os/$arch/",
                1,
            ),
            core_extra.replace(
                "GPGDir = /etc/pacman.d/gnupg\n",
                "GPGDir = /etc/pacman.d/gnupg\nInclude = /etc/pacman.d/mirrorlist\n",
                1,
            ),
            core_extra.replace(
                "GPGDir = /etc/pacman.d/gnupg\n",
                "GPGDir = /etc/pacman.d/gnupg\nInclude = /etc/pacman.d/custom.conf\n",
                1,
            ),
            core_extra.replace(
                "[core]\nSigLevel = Required DatabaseOptional\n",
                "[core]\nSigLevel = Required DatabaseOptional\nInclude = /etc/pacman.d/mirrorlist\n",
                1,
            ),
            core_extra.replace(
                "[core]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/$repo/os/$arch\n",
                "[core]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/$repo/os/$arch\nServer = file:///arch-snapshot/repos/$repo/os/$arch\n",
                1,
            ),
            core_extra.replace(
                "[extra]\nSigLevel = Required DatabaseOptional\n",
                "[extra]\nSigLevel = Required DatabaseOptional\nSigLevel = Required DatabaseOptional\n",
                1,
            ),
            core_extra.replace(
                "[core]\nSigLevel = Required DatabaseOptional\n",
                "[core]\nSigLevel = Required DatabaseOptional\nUnknownKey = x\n",
                1,
            ),
            zankouria.replace(
                "[zankouria]\nSigLevel = Required DatabaseRequired\nServer = file:///arch-snapshot/repos/$repo/os/$arch",
                "[zankouria]\nSigLevel = Required DatabaseRequired\nServer = https://example.invalid/zankouria/os/$arch",
            ),
        ]
        self.assert_pacman_rejected("bad-pacman-repos", bad_confs)

    def test_pacman_conf_rejects_duplicates_unknown_and_partial_config(self):
        base = VALID_PACMAN_CONF
        bad_confs = [
            base + "\n[core]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/$repo/os/$arch\n",
            base + "\n[options]\nArchitecture = x86_64\n",
            base.replace("Architecture = x86_64\n", "Architecture = x86_64\nArchitecture = auto\n", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg\n", "GPGDir = /etc/pacman.d/gnupg\nGPGDir = /etc/pacman.d/gnupg\n", 1),
            base.replace("CheckSpace\n", "CheckSpace\nCheckSpace\n", 1),
            base.replace(
                "NoExtract = etc/pacman.conf etc/pacman.d/mirrorlist\n",
                "NoExtract = etc/pacman.conf etc/pacman.d/mirrorlist\nNoExtract = etc/pacman.conf\n",
                1,
            ),
            base.replace(
                "GPGDir = /etc/pacman.d/gnupg\n",
                "GPGDir = /etc/pacman.d/gnupg\nUnknownOption = x\n",
                1,
            ),
            base.replace("CheckSpace\n", "CheckSpace\nUnknownFlag\n", 1),
            base.replace(
                "GPGDir = /etc/pacman.d/gnupg\n",
                "GPGDir = /etc/pacman.d/gnupg\nRootDir = /tmp/root\n",
                1,
            ),
            base.replace(
                "GPGDir = /etc/pacman.d/gnupg\n",
                "GPGDir = /etc/pacman.d/gnupg\nXferCommand = /bin/sh\n",
                1,
            ),
            base.replace(
                "GPGDir = /etc/pacman.d/gnupg\n",
                "GPGDir = /etc/pacman.d/gnupg\nCacheServer = http://127.0.0.1\n",
                1,
            ),
            base.replace(
                "NoExtract = etc/pacman.conf etc/pacman.d/mirrorlist\n",
                "NoExtract = etc/passwd\n",
                1,
            ),
            base.replace(
                "NoExtract = etc/pacman.conf etc/pacman.d/mirrorlist\n",
                "NoExtract = *\n",
                1,
            ),
            base.replace(
                "[core]\nSigLevel = Required DatabaseOptional\n",
                "[core]\nSigLevel = Required DatabaseOptional\nBogusFlag\n",
                1,
            ),
            base.replace(
                "[core]\nSigLevel = Required DatabaseOptional\n",
                "[core]\nSigLevel = Required DatabaseOptional\nSigLevel = Required DatabaseOptional\n",
                1,
            ),
            base.replace(
                "SigLevel = Required DatabaseOptional\nLocalFileSigLevel",
                "SigLevel = Required Unknown\nLocalFileSigLevel",
                1,
            ),
            base.replace("Architecture = x86_64", "Architecture =", 1),
            base.replace(
                "[core]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/$repo/os/$arch\n",
                "[core]\nSigLevel = Required DatabaseOptional\n",
                1,
            ),
            base.replace(
                "[core]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/$repo/os/$arch\n",
                "[core]\nServer = file:///arch-snapshot/repos/$repo/os/$arch\n",
                1,
            ),
            "Architecture = x86_64\n" + base,
            base + "\n[]\n",
            "\ufeff" + base,
        ]
        required_lines = [
            "Architecture = x86_64\n",
            "SigLevel = Required DatabaseOptional\n",
            "LocalFileSigLevel = Required\n",
            "RemoteFileSigLevel = Required\n",
            "GPGDir = /etc/pacman.d/gnupg\n",
            "DBPath = /var/lib/pacman\n",
            "CacheDir = /var/cache/pacman/pkg\n",
            "LogFile = /var/log/pacman.log\n",
            "HookDir = /etc/pacman.d/hooks\n",
        ]
        for line in required_lines:
            bad_confs.append(base.replace(line, "", 1))
        bad_confs.append(
            base.replace(
                """[options]
Architecture = x86_64
HoldPkg = pacman glibc
CheckSpace
NoProgressBar
VerbosePkgLists
SigLevel = Required DatabaseOptional
LocalFileSigLevel = Required
RemoteFileSigLevel = Required
NoExtract = etc/pacman.conf etc/pacman.d/mirrorlist
GPGDir = /etc/pacman.d/gnupg
DBPath = /var/lib/pacman
CacheDir = /var/cache/pacman/pkg
LogFile = /var/log/pacman.log
HookDir = /etc/pacman.d/hooks

""",
                "",
                1,
            )
        )
        self.assert_pacman_rejected("bad-pacman-structure", bad_confs)

    def test_pacman_conf_rejects_invalid_or_missing_keyring_gpgdir_and_paths(self):
        base = VALID_PACMAN_CONF
        bad_confs = [
            base.replace("GPGDir = /etc/pacman.d/gnupg\n", "", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = relative/gnupg", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = /home/carlos/gnupg", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = /root/gnupg", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = /arch-snapshot/gnupg", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = /sources/gnupg", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = /out/gnupg", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = /keys/gnupg", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = /", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = /etc/../gnupg", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = @PINNED_GPGDIR@", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = /etc/pacman.d/gnupg extra", 1),
            base.replace("GPGDir = /etc/pacman.d/gnupg\n", "GPGDir = /etc/pacman.d/gnupg\nGPGDir = /etc/pacman.d/gnupg\n", 1),
        ]
        for key, value in (
            ("DBPath", "/var/lib/pacman"),
            ("CacheDir", "/var/cache/pacman/pkg"),
            ("LogFile", "/var/log/pacman.log"),
            ("HookDir", "/etc/pacman.d/hooks"),
        ):
            for bad_value in ("relative/path", "/root/x", "/arch-snapshot/x", "/"):
                bad_confs.append(base.replace(f"{key} = {value}", f"{key} = {bad_value}", 1))
        self.assert_pacman_rejected("bad-pacman-paths", bad_confs)

    def test_pacman_conf_positive_policies_upstream_and_zankouria(self):
        literal_servers = VALID_PACMAN_CONF.replace(
            "[core]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/$repo/os/$arch",
            "[core]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/core/os/x86_64",
        ).replace(
            "[extra]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/$repo/os/$arch",
            "[extra]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/extra/os/x86_64",
        )
        global_strict = VALID_PACMAN_CONF.replace(
            "SigLevel = Required DatabaseOptional\nLocalFileSigLevel",
            "SigLevel = Required DatabaseRequired\nLocalFileSigLevel",
            1,
        )
        commented = (
            "# TrustAll SigLevel = Never Include = /etc/pacman.d/mirrorlist\n"
            + VALID_PACMAN_CONF.replace(
                "Architecture = x86_64",
                "Architecture = x86_64 # TrustAll ignorado en comentario",
                1,
            )
        )
        zankouria_own_gpg = VALID_PACMAN_CONF_ZANKOURIA.replace(
            "GPGDir = /etc/pacman.d/gnupg", "GPGDir = /var/lib/zankouria/gnupg", 1
        ).replace(
            "[zankouria]\nSigLevel = Required DatabaseRequired\nServer = file:///arch-snapshot/repos/$repo/os/$arch",
            "[zankouria]\nSigLevel = Required DatabaseRequired\nServer = file:///arch-snapshot/repos/zankouria/os/x86_64",
        )
        positive_confs = [
            VALID_PACMAN_CONF,
            literal_servers,
            global_strict,
            commented,
            VALID_PACMAN_CONF_ZANKOURIA,
            zankouria_own_gpg,
        ]
        for index, conf in enumerate(positive_confs):
            with self.subTest(case=index):
                fixture = build_fixture(self.root / f"good-pacman-{index}", pacman_conf=conf)
                proc = self.run_cli(*self.snapshot_args(fixture, "hashes"))
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertIn("layer.snapshot_hashes=pass", proc.stdout)
                self.assertIn("status=hashes-match-unverified-not-authorized", proc.stdout)

    def test_pacman_conf_requires_snapshot_dbs_for_policy(self):
        for index, (conf, skip) in enumerate((
            (VALID_PACMAN_CONF, ("extra",)),
            (VALID_PACMAN_CONF_ZANKOURIA, ("zankouria",)),
            (VALID_PACMAN_CONF, ("core",)),
        )):
            with self.subTest(case=index):
                fixture = build_fixture(
                    self.root / f"missing-db-{index}",
                    pacman_conf=conf,
                    skip_repo_dbs=skip,
                )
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

    def test_trust_anchor_invalid_json_placeholder_and_empty_rejected(self):
        fixture = build_fixture(self.root)
        keyring = make_keyring(self.root, skip=False)
        verifier, verifier_sha = make_verifier(self.root, "pass")
        for index, raw in enumerate(("{not-json", '{"domain": "PENDIENTE"}', "{}", "[]")):
            with self.subTest(index=index):
                anchor = self.root / f"bad-anchor-{index}.json"
                anchor.write_text(raw, encoding="utf-8")
                proc = self.run_cli(*self.snapshot_args(
                    fixture, "authorized",
                    keyring_pkgbuild=keyring,
                    trust_anchor=anchor,
                    verifier=verifier,
                    verifier_sha256=verifier_sha,
                ))
                self.assert_fails_with(proc, "TRUST_ANCHOR_INVALID")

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
            ("set verification.performed false", "VERIFIER_REPORT_PERFORMED"),
            ("set result \"fail\"", "VERIFIER_REPORT_RESULT_FAIL"),
            ("set trust_domain \"other-domain\"", "VERIFIER_REPORT_DOMAIN"),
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
        self.assertIn("contract=experimental-v1", proc.stdout)
        self.assertIn("layer.lock_syntax=pass", proc.stdout)
        self.assertIn("layer.snapshot_hashes=pass", proc.stdout)
        self.assertIn("layer.provenance_signatures=verified-by-external-verifier", proc.stdout)
        self.assertIn("verification.performed=true", proc.stdout)
        self.assertIn("verification.scope=experimental", proc.stdout)
        self.assertIn("verification.trust_domain=upstream-arch", proc.stdout)
        self.assertIn("verification.result=pass", proc.stdout)
        self.assertIn("verification.checks.lock_schema=true", proc.stdout)
        self.assertIn("verification.checks.file_hashes=true", proc.stdout)
        self.assertIn("verification.checks.package_signatures=true", proc.stdout)
        self.assertIn("verification.checks.database_integrity=true", proc.stdout)
        self.assertIn("verification.release_ready=false", proc.stdout)
        self.assertIn("verification.blockers=ZK-030,ZK-007", proc.stdout)
        self.assertIn("layer.trust_domain_authorization=authorized", proc.stdout)
        self.assertIn("status=experimental-verification-passed-not-release", proc.stdout)
        self.assertIn("release_ready=false", proc.stdout)
        self.assertIn("verificador externo fijado por SHA-256", proc.stdout)
        self.assertNotIn("status=authorized", proc.stdout)
        self.assertNotIn("Snapshot D y lock verificados", proc.stdout)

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

    # --- Contrato experimental v1 de reportes (campos exactos y fail-closed) ---
    def report_negative_args(self):
        fixture = build_fixture(self.root)
        keyring = make_keyring(self.root, skip=False)
        anchor = make_anchor(self.root)
        return self.snapshot_args(
            fixture, "authorized", keyring_pkgbuild=keyring, trust_anchor=anchor,
        )

    def assert_report_modes_rejected(self, cases):
        base = self.report_negative_args()
        for mode, code in cases:
            with self.subTest(mode=mode):
                path, digest = make_verifier(self.root, mode)
                proc = self.run_cli(*base, "--verifier", path, "--verifier-sha256", digest)
                self.assert_fails_with(proc, code)
                output = proc.stdout + proc.stderr
                self.assertNotIn("status=experimental-verification-passed-not-release", output)
                self.assertNotIn("verification.performed=true", output)

    def test_report_json_strict_rejects_invalid_duplicate_bom_nan_non_object(self):
        self.assert_report_modes_rejected([
            ("invalid_json", "VERIFIER_REPORT_JSON"),
            ("duplicate_key", "VERIFIER_REPORT_JSON"),
            ("bom", "VERIFIER_REPORT_JSON"),
            ("nan", "VERIFIER_REPORT_JSON"),
            ("non_object", "VERIFIER_REPORT_SCHEMA"),
        ])

    def test_report_missing_top_level_fields_rejected(self):
        top_fields = (
            "schema_version", "result", "scope", "trust_domain", "snapshot_id",
            "lock_sha256", "generated_at", "verification", "release_ready", "blockers",
        )
        self.assert_report_modes_rejected([
            (f"del {field}", "VERIFIER_REPORT_SCHEMA") for field in top_fields
        ])

    def test_report_extra_top_level_fields_rejected(self):
        self.assert_report_modes_rejected([
            (report_set("extra_field", "x"), "VERIFIER_REPORT_SCHEMA"),
            (report_set("error", None), "VERIFIER_REPORT_SCHEMA"),
        ])

    def test_report_missing_nested_fields_rejected(self):
        paths = (
            "verification",
            "verification.performed",
            "verification.verifier",
            "verification.verifier.name",
            "verification.verifier.version",
            "verification.verifier.sha256",
            "verification.checks",
            "verification.checks.lock_schema",
            "verification.checks.file_hashes",
            "verification.checks.package_signatures",
            "verification.checks.database_integrity",
        )
        self.assert_report_modes_rejected([
            (f"del {path}", "VERIFIER_REPORT_SCHEMA") for path in paths
        ])

    def test_report_extra_nested_fields_rejected(self):
        self.assert_report_modes_rejected([
            (report_set("verification.extra_field", "x"), "VERIFIER_REPORT_SCHEMA"),
            (report_set("verification.verifier.extra_field", "x"), "VERIFIER_REPORT_SCHEMA"),
            (report_set("verification.checks.extra_check", True), "VERIFIER_REPORT_SCHEMA"),
        ])

    def test_report_schema_version_must_be_integer_one(self):
        self.assert_report_modes_rejected([
            (report_set("schema_version", "1"), "VERIFIER_REPORT_SCHEMA_VERSION"),
            (report_set("schema_version", 2), "VERIFIER_REPORT_SCHEMA_VERSION"),
            (report_set("schema_version", True), "VERIFIER_REPORT_SCHEMA_VERSION"),
            (report_set("schema_version", 1.0), "VERIFIER_REPORT_SCHEMA_VERSION"),
            (report_set("schema_version", None), "VERIFIER_REPORT_SCHEMA_VERSION"),
        ])

    def test_report_result_fail_and_unknown_never_positive(self):
        self.assert_report_modes_rejected([
            (report_set("result", "fail"), "VERIFIER_REPORT_RESULT_FAIL"),
            (report_set("result", "pass-experimental-pending-zk-030"), "VERIFIER_REPORT_RESULT_INVALID"),
            (report_set("result", "PASS"), "VERIFIER_REPORT_RESULT_INVALID"),
            (report_set("result", True), "VERIFIER_REPORT_RESULT_INVALID"),
        ])

    def test_report_scope_must_be_experimental(self):
        self.assert_report_modes_rejected([
            (report_set("scope", "production"), "VERIFIER_REPORT_SCOPE"),
            (report_set("scope", "upstream-arch"), "VERIFIER_REPORT_SCOPE"),
            (report_set("scope", ""), "VERIFIER_REPORT_SCOPE"),
        ])

    def test_report_trust_domain_must_be_upstream_arch(self):
        self.assert_report_modes_rejected([
            (report_set("trust_domain", "zankouria-production"), "VERIFIER_REPORT_DOMAIN"),
            (report_set("trust_domain", "zankouria-test"), "VERIFIER_REPORT_DOMAIN"),
            (report_set("trust_domain", "upstream_arch"), "VERIFIER_REPORT_DOMAIN"),
            (report_set("trust_domain", ""), "VERIFIER_REPORT_DOMAIN"),
        ])

    def test_report_snapshot_id_must_match_expected_snapshot(self):
        wrong_id = "arch-x86_64-2026-12-10-" + "9" * 64
        self.assert_report_modes_rejected([
            (report_set("snapshot_id", wrong_id), "VERIFIER_REPORT_ID"),
            (report_set("snapshot_id", "latest"), "VERIFIER_REPORT_ID"),
            (report_set("snapshot_id", ""), "VERIFIER_REPORT_ID"),
            (report_set("snapshot_id", None), "VERIFIER_REPORT_ID"),
        ])

    def test_report_lock_hash_must_match_real_lock(self):
        self.assert_report_modes_rejected([
            (report_set("lock_sha256", "0" * 64), "VERIFIER_REPORT_LOCK_HASH"),
            (report_set("lock_sha256", "abc"), "VERIFIER_REPORT_LOCK_HASH"),
            (report_set("lock_sha256", "A" * 64), "VERIFIER_REPORT_LOCK_HASH"),
            (report_set("lock_sha256", None), "VERIFIER_REPORT_LOCK_HASH"),
        ])

    def test_report_generated_at_format_rejected(self):
        self.assert_report_modes_rejected([
            (report_set("generated_at", "2026-12-15T23:00:00+00:00"), "VERIFIER_REPORT_TIMESTAMP"),
            (report_set("generated_at", "2026-12-15T23:00:00"), "VERIFIER_REPORT_TIMESTAMP"),
            (report_set("generated_at", "2026-12-15 23:00:00Z"), "VERIFIER_REPORT_TIMESTAMP"),
            (report_set("generated_at", "2026-02-30T12:00:00Z"), "VERIFIER_REPORT_TIMESTAMP"),
            (report_set("generated_at", "2026-12-15T25:00:00Z"), "VERIFIER_REPORT_TIMESTAMP"),
            (report_set("generated_at", "2026-12-15T23:00:00z"), "VERIFIER_REPORT_TIMESTAMP"),
            (report_set("generated_at", None), "VERIFIER_REPORT_TIMESTAMP"),
        ])

    def test_report_generated_at_stale_and_future_rejected(self):
        self.assert_report_modes_rejected([
            (report_set("generated_at", "2020-01-01T00:00:00Z"), "VERIFIER_REPORT_STALE"),
            (report_set("generated_at", "2099-01-01T00:00:00Z"), "VERIFIER_REPORT_FUTURE"),
            ("ts_delta -310", "VERIFIER_REPORT_STALE"),
            ("ts_delta 30", "VERIFIER_REPORT_FUTURE"),
        ])

    def test_report_generated_at_fresh_window_300s_accepts_recent(self):
        base = self.report_negative_args()
        path, digest = make_verifier(self.root, "ts_delta -120")
        proc = self.run_cli(*base, "--verifier", path, "--verifier-sha256", digest)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("status=experimental-verification-passed-not-release", proc.stdout)
        self.assertIn("verification.release_ready=false", proc.stdout)

    def test_report_verification_performed_must_be_true(self):
        self.assert_report_modes_rejected([
            (report_set("verification.performed", False), "VERIFIER_REPORT_PERFORMED"),
            (report_set("verification.performed", "true"), "VERIFIER_REPORT_PERFORMED"),
            (report_set("verification.performed", 1), "VERIFIER_REPORT_PERFORMED"),
            (report_set("verification.performed", None), "VERIFIER_REPORT_PERFORMED"),
        ])

    def test_report_all_four_checks_must_be_true(self):
        checks = (
            "lock_schema", "file_hashes", "package_signatures", "database_integrity",
        )
        cases = [
            (report_set(f"verification.checks.{name}", False), "VERIFIER_REPORT_CHECKS")
            for name in checks
        ]
        cases.extend([
            (report_set("verification.checks.file_hashes", 1), "VERIFIER_REPORT_CHECKS"),
            (report_set("verification.checks.database_integrity", "true"), "VERIFIER_REPORT_CHECKS"),
            (report_set("verification.checks.package_signatures", None), "VERIFIER_REPORT_CHECKS"),
        ])
        self.assert_report_modes_rejected(cases)

    def test_report_verifier_name_and_version_validation(self):
        self.assert_report_modes_rejected([
            (report_set("verification.verifier.name", "other-verifier"), "VERIFIER_REPORT_VERIFIER"),
            (report_set("verification.verifier.name", ""), "VERIFIER_REPORT_VERIFIER"),
            (report_set("verification.verifier.version", ""), "VERIFIER_REPORT_VERIFIER"),
            (report_set("verification.verifier.version", "   "), "VERIFIER_REPORT_VERIFIER"),
            (report_set("verification.verifier.version", 1), "VERIFIER_REPORT_VERIFIER"),
            (report_set("verification.verifier.version", None), "VERIFIER_REPORT_VERIFIER"),
        ])

    def test_report_verifier_sha_not_confided_from_json(self):
        self.assert_report_modes_rejected([
            (report_set("verification.verifier.sha256", "0" * 64), "VERIFIER_REPORT_VERIFIER_IDENTITY"),
            (report_set("verification.verifier.sha256", "f" * 64), "VERIFIER_REPORT_VERIFIER_IDENTITY"),
            (report_set("verification.verifier.sha256", "not-a-sha"), "VERIFIER_REPORT_VERIFIER"),
            (report_set("verification.verifier.sha256", "A" * 64), "VERIFIER_REPORT_VERIFIER"),
        ])

    def test_verifier_mutating_lock_fails_closed(self):
        base = self.report_negative_args()
        path, digest = make_verifier(self.root, "mutate_lock")
        proc = self.run_cli(*base, "--verifier", path, "--verifier-sha256", digest)
        self.assert_fails_with(proc, "LOCK_CHANGED_DURING_VERIFICATION")
        output = proc.stdout + proc.stderr
        self.assertNotIn("status=experimental-verification-passed-not-release", output)
        self.assertNotIn("verification.performed=true", output)

    def test_report_release_ready_must_be_false(self):
        self.assert_report_modes_rejected([
            (report_set("release_ready", True), "VERIFIER_REPORT_RELEASE_READY"),
            (report_set("release_ready", "false"), "VERIFIER_REPORT_RELEASE_READY"),
            (report_set("release_ready", 0), "VERIFIER_REPORT_RELEASE_READY"),
            (report_set("release_ready", None), "VERIFIER_REPORT_RELEASE_READY"),
        ])

    def test_report_blockers_must_be_exact_zk030_zk007(self):
        self.assert_report_modes_rejected([
            (report_set("blockers", ["ZK-030"]), "VERIFIER_REPORT_BLOCKERS"),
            (report_set("blockers", ["ZK-007"]), "VERIFIER_REPORT_BLOCKERS"),
            (report_set("blockers", ["ZK-030", "ZK-007", "ZK-032"]), "VERIFIER_REPORT_BLOCKERS"),
            (report_set("blockers", ["ZK-007", "ZK-030"]), "VERIFIER_REPORT_BLOCKERS"),
            (report_set("blockers", ["ZK-030", "ZK-030"]), "VERIFIER_REPORT_BLOCKERS"),
            (report_set("blockers", "ZK-030,ZK-007"), "VERIFIER_REPORT_BLOCKERS"),
            (report_set("blockers", []), "VERIFIER_REPORT_BLOCKERS"),
        ])

    def test_report_positive_fresh_v1_exact_outcome(self):
        fixture = self.authorized_fixture()
        proc = self.run_cli(*self.snapshot_args(
            fixture, "provenance",
            keyring_pkgbuild=fixture["keyring"],
            trust_anchor=fixture["anchor"],
            verifier=fixture["verifier"],
            verifier_sha256=fixture["verifier_sha"],
        ))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("verification.performed=true", proc.stdout)
        self.assertIn("verification.release_ready=false", proc.stdout)
        self.assertIn("status=provenance-experimental-verified-domain-not-authorized", proc.stdout)
        self.assertNotIn("Snapshot D y lock verificados", proc.stdout)

    def test_lock_trust_domain_restricted_to_zankouria_domains(self):
        proc = self.run_cli(*self.preflight_args(
            trust_domain="upstream-arch",
            allowed_trust_domains="upstream-arch",
        ))
        self.assert_fails_with(proc, "DOMAIN_LIST_INVALID")
        proc = self.run_cli(*self.preflight_args(
            trust_domain="upstream-arch",
            allowed_trust_domains="zankouria-production",
        ))
        self.assert_fails_with(proc, "DOMAIN_NOT_ALLOWED")
        fixture = build_fixture(self.root)
        keyring = make_keyring(self.root, skip=False)
        anchor = make_anchor(self.root)
        verifier, verifier_sha = make_verifier(self.root, "pass")
        proc = self.run_cli(*self.snapshot_args(
            fixture, "authorized",
            allowed_trust_domains="zankouria-production,upstream-arch",
            keyring_pkgbuild=keyring,
            trust_anchor=anchor,
            verifier=verifier,
            verifier_sha256=verifier_sha,
        ))
        self.assert_fails_with(proc, "DOMAIN_LIST_INVALID")

    def test_strict_json_lock_rejects_bom_nan_and_infinity(self):
        base = build_fixture(self.root / "lock-json-base")
        valid_text = base["snapshot_lock"].read_text(encoding="utf-8")
        raws = (
            "\ufeff" + valid_text,
            valid_text.replace('"schema_version": "1.0"', '"schema_version": NaN'),
            valid_text.replace('"schema_version": "1.0"', '"schema_version": Infinity'),
        )
        for index, raw in enumerate(raws):
            with self.subTest(index=index):
                fixture = build_fixture(self.root / f"lock-json-{index}", lock_raw=raw)
                proc = self.run_cli(*self.snapshot_args(fixture, "syntax"))
                self.assert_fails_with(proc, "LOCK_JSON")

    def test_syntax_and_hashes_stages_never_claim_verified_or_release(self):
        fixture = build_fixture(self.root)
        syntax = self.run_cli(*self.snapshot_args(fixture, "syntax"))
        self.assertEqual(syntax.returncode, 0, syntax.stdout + syntax.stderr)
        self.assertIn("release_ready=false", syntax.stdout)
        self.assertIn("NO se verifico snapshot/lock", syntax.stdout)
        self.assertNotIn("verification.performed=true", syntax.stdout)
        self.assertNotIn("status=experimental-verification-passed-not-release", syntax.stdout)

        hashes = self.run_cli(*self.snapshot_args(fixture, "hashes"))
        self.assertEqual(hashes.returncode, 0, hashes.stdout + hashes.stderr)
        self.assertIn("release_ready=false", hashes.stdout)
        self.assertIn("NO se verifico procedencia", hashes.stdout)
        self.assertNotIn("verification.performed=true", hashes.stdout)
        self.assertNotIn("status=experimental-verification-passed-not-release", hashes.stdout)

    def test_preflight_never_claims_snapshot_lock_verified(self):
        proc = self.run_cli(*self.preflight_args())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("release_ready=false", proc.stdout)
        self.assertIn("NO se verifico snapshot/lock", proc.stdout)
        self.assertNotIn("Snapshot D y lock verificados", proc.stdout)
        self.assertNotIn("verification.performed=true", proc.stdout)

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

    def test_runner_config_missing_fields_invalid_types_and_json_rejected(self):
        cfg = deepcopy(self.secure_config())
        del cfg["verifier_sha256"]
        self.assert_fails_with(self.validate_config(cfg), "CONFIG_MISSING")
        self.assert_fails_with(self.validate_config(["no-es-objeto"]), "CONFIG_FORMAT")

        cfg = deepcopy(self.secure_config())
        cfg["self_hosted"] = "true"
        self.assert_fails_with(self.validate_config(cfg), "RUNNER_CONFIG_TYPE")

        cfg = deepcopy(self.secure_config())
        cfg["self_hosted"] = False
        cfg["docker_privileged"] = True
        self.assert_fails_with(self.validate_config(cfg), "RUNNER_CONFIG_INSEGURA")

        bad_json = self.root / "runner-config-bad.json"
        bad_json.write_text('{"trigger": "workflow_dispatch", "trigger": "push"}', encoding="utf-8")
        proc = self.run_cli("validate-config", "--config", bad_json)
        self.assert_fails_with(proc, "CONFIG_FORMAT")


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
        self.assertNotIn("continue-on-error", job)
        for step in steps:
            self.assertNotIn("continue-on-error", step)
            self.assertNotIn("if", step)
        self.assertIn("clean_chroot_contract.py gate", steps[-1]["run"])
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

    def test_clean_chroot_workflow_no_event_or_input_bypass(self):
        doc = self.load(WORKFLOW_CLEAN)
        self.assertEqual(list(self.trigger(doc).keys()), ["workflow_dispatch"])
        inputs = self.trigger(doc)["workflow_dispatch"]["inputs"]
        self.assertEqual(set(inputs.keys()), {
            "linux_build_sha", "arch_snapshot_id", "arch_snapshot_dir", "arch_snapshot_lock",
        })
        job = doc["jobs"]["contract-gate"]
        self.assertEqual(job.get("if"), "${{ github.ref == 'refs/heads/main' }}")
        self.assertNotIn("environment", job)
        self.assertEqual(job["env"].get("ZANKOURIA_CLEAN_CHROOT_BUILD_ENABLED"), "false")
        joined = "\n".join(self.walk_strings(doc))
        for token in (
            "github.event", "pull_request_target", "pull_request", "workflow_run",
            "issue_comment", "schedule", "github.actor", "github.head_ref",
            "github.ref_name", "inputs.enable", "inputs.build_enabled",
        ):
            self.assertNotIn(token, joined)
        for step in job["steps"]:
            if "run" in step:
                self.assertNotIn("${{", step["run"], "los inputs no deben interpolarse en shell")
        for key, value in job["env"].items():
            if "inputs." in str(value):
                self.assertRegex(str(value), r"^\$\{\{ inputs\.(linux_build_sha|arch_snapshot_id|arch_snapshot_dir|arch_snapshot_lock) \}\}$")
        for step in job["steps"]:
            for key, value in step.get("env", {}).items():
                if "inputs." in str(value):
                    self.assertRegex(str(value), r"^\$\{\{ inputs\.(linux_build_sha|arch_snapshot_id|arch_snapshot_dir|arch_snapshot_lock) \}\}$")
                    self.assertNotIn("BUILD_ENABLED", key)
                    self.assertNotIn("VERIFIER", key)

    def test_clean_chroot_workflow_no_privileged_docker_network_secrets(self):
        doc = self.load(WORKFLOW_CLEAN)
        job = doc["jobs"]["contract-gate"]
        self.assertEqual(job.get("runs-on"), "ubuntu-latest")
        self.assertNotIn("container", job)
        self.assertNotIn("services", job)
        self.assertNotIn("environment", job)
        joined = "\n".join(self.walk_strings(doc)).lower()
        for token in (
            "self-hosted", "docker", "podman", "--privileged", "--network host",
            "--network=host", "network: host", "secrets", "upload-artifact",
            "download-artifact", "gh release", "gh pr", "git push", "sudo", "curl",
            "wget", "registry", "zankouria-dev-key", "zankouria_dev_key_file",
        ):
            self.assertNotIn(token, joined)
        runs = "\n".join(step.get("run", "") for step in job["steps"])
        for token in ("docker ", "podman ", "sudo ", "curl ", "wget ", "git push", "gh "):
            self.assertNotIn(token, runs)

    def test_clean_chroot_workflow_uses_pinned_action_and_isolated_python(self):
        doc = self.load(WORKFLOW_CLEAN)
        steps = doc["jobs"]["contract-gate"]["steps"]
        uses = [step["uses"] for step in steps if "uses" in step]
        self.assertEqual(len(uses), 1)
        self.assertRegex(uses[0], r"^actions/checkout@[0-9a-f]{40}$")
        checkout = steps[0]
        self.assertEqual(checkout["with"].get("persist-credentials"), False)
        self.assertEqual(checkout["with"].get("fetch-depth"), 1)
        run_blocks = self.run_blocks(doc)
        self.assertEqual(len(run_blocks), 2)
        for block in run_blocks:
            self.assertIn("set -euo pipefail", block)
            self.assertIn("python3 -I .github/workflows/scripts/clean_chroot_contract.py", block)
        self.assertIn("--ref \"$GITHUB_REF\"", run_blocks[0])
        self.assertIn("gate \\", run_blocks[1])
        self.assertIn("--build-enabled \"$BUILD_ENABLED\"", run_blocks[1])

    def test_clean_chroot_workflow_documents_pending_activation_controls(self):
        raw = WORKFLOW_CLEAN.read_text(encoding="utf-8")
        for token in (
            "zankouria-clean-chroot", "Required reviewers", "Prevent self-review",
            "Selected branches", "ZANKOURIA_APPROVED_LINUX_BUILD_SHAS",
            "verify-arch-snapshot", "ZK-032", "ZK-030", "runner",
            "upstream-arch", "generated_at", "blockers", "release_ready=false",
            "ZANKOURIA_VERIFIER_SHA256", "allowlist",
        ):
            self.assertIn(token, raw)

    def test_clean_chroot_workflow_stub_is_disconnected_from_pacman_validator(self):
        doc = self.load(WORKFLOW_CLEAN)
        runs = "\n".join(self.run_blocks(doc))
        self.assertIn("clean_chroot_contract.py preflight", runs)
        self.assertIn("clean_chroot_contract.py gate", runs)
        self.assertNotIn("validate-snapshot", runs)
        self.assertNotIn("validate-config", runs)
        self.assertNotIn("validate_pacman_conf", runs)
        self.assertNotIn("pacman.conf", runs)
        joined = "\n".join(self.walk_strings(doc))
        self.assertNotIn("validate-snapshot", joined)
        self.assertEqual(doc["jobs"]["contract-gate"]["env"]["ZANKOURIA_CLEAN_CHROOT_BUILD_ENABLED"], "false")

    def test_clean_chroot_workflow_no_false_verified_claims_in_commands(self):
        doc = self.load(WORKFLOW_CLEAN)
        job = doc["jobs"]["contract-gate"]
        texts = [step.get("name", "") for step in job["steps"]]
        texts.extend(step.get("run", "") for step in job["steps"])
        joined = "\n".join(texts)
        self.assertIn("NO valida snapshot, lock ni firmas", joined)
        self.assertIn("no release", joined)
        self.assertNotIn("contrato experimental v1", joined)
        self.assertNotIn("Snapshot D y lock verificados", joined)
        self.assertNotIn("snapshot autorizado", joined.lower())
        self.assertNotIn("status=authorized", joined)
        gate_step = [step for step in job["steps"] if "gate" in step.get("run", "")][0]
        self.assertEqual(
            gate_step["env"].get("BUILD_ENABLED"),
            "${{ env.ZANKOURIA_CLEAN_CHROOT_BUILD_ENABLED }}",
        )

    def test_ci_workflow_stays_hosted_validation_only_no_release(self):
        doc = self.load(WORKFLOW_CI)
        self.assertEqual(set(self.trigger(doc).keys()), {"push", "pull_request"})
        self.assertEqual(doc.get("permissions"), {})
        self.assertEqual(list(doc["jobs"].keys()), ["validate-hosted-nonrelease"])
        job = doc["jobs"]["validate-hosted-nonrelease"]
        self.assertEqual(job.get("runs-on"), "ubuntu-latest")
        self.assertEqual(job.get("permissions"), {"contents": "read"})
        self.assertRegex(job["container"]["image"], r"^archlinux@sha256:[0-9a-f]{64}$")
        self.assertNotIn("environment", job)
        joined = "\n".join(self.walk_strings(doc)).lower()
        for token in (
            "self-hosted", "secrets", "--privileged", "--network host",
            "upload-artifact", "download-artifact", "gh release", "publish",
            "workflow_dispatch", "docker run", "podman", "sudo", "zankouria-dev-key",
        ):
            self.assertNotIn(token, joined)

    def test_ci_workflow_runs_all_contract_tests(self):
        doc = self.load(WORKFLOW_CI)
        job = doc["jobs"]["validate-hosted-nonrelease"]
        runs = "\n".join(step.get("run", "") for step in job["steps"])
        for token in (
            "python-yaml", "make test test-coverage", "make validate",
            "python3 -m unittest discover -s tests/ci -v",
        ):
            self.assertIn(token, runs)


if __name__ == "__main__":
    unittest.main()
