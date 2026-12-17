#!/usr/bin/env python3
"""Contract tests for the zankouria offline snapshot bundle v1.0."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".github/workflows/scripts/clean_chroot_contract.py"
FIXTURES = ROOT / "tests" / "ci" / "fixtures"
STATIC_BUNDLE = FIXTURES / "offline-bundle"
STATIC_SNAPSHOT_ID = (
    "arch-x86_64-2026-12-10-"
    "beee807f7670bf1e1965f7bb5f7b8feecb8f5106cf74a4a1efd8f115fa058d3a"
)
TRUST_DOMAIN = "zankouria-test"
ALLOWED_DOMAINS = "zankouria-test,zankouria-production"

PACMAN_CONF = """[options]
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
ZANKOURIA_SECTION = """
[zankouria]
SigLevel = Required DatabaseRequired
Server = file:///arch-snapshot/repos/$repo/os/$arch
"""


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    return sha_bytes(Path(path).read_bytes())


def write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def write_json(path, obj):
    write_bytes(path, (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode())


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def make_bundle(root, *, zankouria=False, verification_used=False):
    root = Path(root)
    snap = root / "snapshot"
    cfg = root / "config"
    snap.mkdir(parents=True)
    cfg.mkdir(parents=True)
    snapshot_id = STATIC_SNAPSHOT_ID
    captured = "2026-12-15T21:55:26Z"
    keyring_dir = "keyring/archlinux-keyring-20261204-1"
    dbs = {
        "core": b"SYNTHETIC-CORE-DB-TEST\n",
        "extra": b"SYNTHETIC-EXTRA-DB-TEST\n",
    }
    repo_names = ["core", "extra"]
    if zankouria:
        dbs["zankouria"] = b"SYNTHETIC-ZANKOURIA-DB-TEST\n"
        repo_names.append("zankouria")
    keyring_files = {
        "archlinux.gpg": b"SYNTHETIC-TEST-KEYRING-NOT-A-REAL-KEY\n",
        "archlinux-trusted": b"0000000000000000000000000000000000000000:1:\n",
        "archlinux-revoked": b"0000000000000000\n",
    }
    pkg_name = "zankouria-fixture-1.0-1-x86_64.pkg.tar.zst"
    pkg_data = b"SYNTHETIC-FIXTURE-PACKAGE-TEST\n"
    sig_data = b"SYNTHETIC-FIXTURE-SIGNATURE-TEST\n"
    for name, data in dbs.items():
        write_bytes(snap / f"repos/{name}/os/x86_64/{name}.db", data)
    for name, data in keyring_files.items():
        write_bytes(snap / keyring_dir / name, data)
    pkg_rel = f"repos/core/os/x86_64/{pkg_name}"
    write_bytes(snap / pkg_rel, pkg_data)
    write_bytes(snap / (pkg_rel + ".sig"), sig_data)
    manifest = {
        "schema_version": "1.0",
        "kind": "zankouria.arch-snapshot",
        "architecture": "x86_64",
        "arch_snapshot_id": snapshot_id,
        "snapshot_date_utc": "2026-12-10",
        "captured_at_utc": captured,
        "source": {"kind": "arch-linux-archive"},
        "repositories": [
            {
                "name": name,
                "db_filename": f"{name}.db",
                "db_sha256": sha_bytes(dbs[name]),
                "db_size_bytes": len(dbs[name]),
            }
            for name in repo_names
        ],
        "keyring": {
            "package": "archlinux-keyring",
            "version": "20261204-1",
            "extracted_directory": keyring_dir,
            "extracted_files": [
                {"path": name, "sha256": sha_bytes(data), "size_bytes": len(data)}
                for name, data in sorted(keyring_files.items())
            ],
        },
        "packages": [
            {
                "repo": "core",
                "name": "zankouria-fixture",
                "version": "1.0-1",
                "arch": "x86_64",
                "filename": pkg_name,
                "sha256": sha_bytes(pkg_data),
                "signature": {"filename": pkg_name + ".sig", "sha256": sha_bytes(sig_data)},
            }
        ],
    }
    write_json(snap / "ARCH-SNAPSHOT.json", manifest)
    checksum_lines = [
        f"{sha_file(snap / 'ARCH-SNAPSHOT.json')}  ARCH-SNAPSHOT.json",
    ]
    for name, data in dbs.items():
        checksum_lines.append(f"{sha_bytes(data)}  repos/{name}/os/x86_64/{name}.db")
    for name, data in sorted(keyring_files.items()):
        checksum_lines.append(f"{sha_bytes(data)}  {keyring_dir}/{name}")
    checksum_lines.append(f"{sha_bytes(pkg_data)}  {pkg_rel}")
    checksum_lines.append(f"{sha_bytes(sig_data)}  {pkg_rel}.sig")
    write_bytes(snap / "checksums.sha256", ("\n".join(checksum_lines) + "\n").encode())

    pacman_conf = PACMAN_CONF + (ZANKOURIA_SECTION if zankouria else "")
    write_bytes(cfg / "pacman.conf", pacman_conf.encode())
    mirror_lines = [
        "# synthetic offline mirrorlist",
        "# Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch",
    ]
    for name in repo_names:
        mirror_lines.append(f"Server = file:///arch-snapshot/repos/{name}/os/x86_64")
    write_bytes(cfg / "mirrorlist.conf", ("\n".join(mirror_lines) + "\n").encode())
    keyring_conf = {
        "schema_version": "1.0",
        "kind": "zankouria.offline-keyring-config",
        "package": "archlinux-keyring",
        "version": "20261204-1",
        "extracted_directory": keyring_dir,
        "gpgdir": "/etc/pacman.d/gnupg",
        "policy": "pinned-snapshot-keyring",
        "files": [
            {"name": name, "sha256": sha_bytes(data), "size_bytes": len(data)}
            for name, data in sorted(keyring_files.items())
        ],
    }
    write_json(cfg / "keyring.conf", keyring_conf)
    lock = {
        "schema_version": "1.0",
        "kind": "zankouria.arch-snapshot.lock",
        "architecture": "x86_64",
        "arch_snapshot_id": snapshot_id,
        "manifest_sha256": {"algorithm": "sha256", "value": sha_file(snap / "ARCH-SNAPSHOT.json")},
        "checksums_sha256": {"algorithm": "sha256", "value": sha_file(snap / "checksums.sha256")},
        "manifest_role": "release-manifest",
        "trust_domain": TRUST_DOMAIN,
        "snapshot_base_url": "https://archive.archlinux.org/repos/2026/12/10/",
        "offline_bundle": {
            "available": False,
            "includes_package_files": False,
            "bundle_sha256": None,
        },
    }
    write_json(root / "arch-snapshot.lock", lock)
    lock_sha = sha_file(root / "arch-snapshot.lock")
    config_files = [
        {"path": "config/pacman.conf", "role": "pacman-conf", "sha256": sha_file(cfg / "pacman.conf")},
        {"path": "config/mirrorlist.conf", "role": "mirrorlist", "sha256": sha_file(cfg / "mirrorlist.conf")},
        {"path": "config/keyring.conf", "role": "keyring-config", "sha256": sha_file(cfg / "keyring.conf")},
    ]
    verification_report = {"used": False, "path": None, "sha256": None}
    if verification_used:
        report = {
            "schema_version": 1,
            "result": "pass",
            "scope": "experimental",
            "trust_domain": "upstream-arch",
            "snapshot_id": snapshot_id,
            "lock_sha256": lock_sha,
            "generated_at": "2026-12-16T21:14:48Z",
            "verification": {
                "performed": True,
                "verifier": {"name": "verify-arch-snapshot", "version": "0.2.0-prototype", "sha256": "2" * 64},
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
        write_json(cfg / "verification.json", report)
        digest = sha_file(cfg / "verification.json")
        config_files.append({"path": "config/verification.json", "role": "verification-report", "sha256": digest})
        verification_report = {"used": True, "path": "config/verification.json", "sha256": digest}
    bundle = {
        "schema_version": "1.0",
        "kind": "zankouria.offline-snapshot-bundle",
        "arch_snapshot_id": snapshot_id,
        "trust_domain": TRUST_DOMAIN,
        "lock": {"path": "arch-snapshot.lock", "sha256": lock_sha},
        "snapshot": {
            "directory": "snapshot",
            "manifest": {
                "path": "snapshot/ARCH-SNAPSHOT.json",
                "sha256": sha_file(snap / "ARCH-SNAPSHOT.json"),
            },
            "checksums": {
                "path": "snapshot/checksums.sha256",
                "sha256": sha_file(snap / "checksums.sha256"),
            },
            "repositories": [
                {
                    "name": name,
                    "db_path": f"snapshot/repos/{name}/os/x86_64/{name}.db",
                    "db_sha256": sha_bytes(dbs[name]),
                }
                for name in repo_names
            ],
        },
        "config": {"directory": "config", "files": config_files},
        "provenance": {
            "source_kind": "arch-linux-archive",
            "captured_at_utc": captured,
            "snapshot_base_url": "https://archive.archlinux.org/repos/2026/12/10/",
            "generated_at_utc": "2026-12-17T09:00:00Z",
            "generator": "tests/ci/test_offline_bundle_contract.py",
        },
        "verification_report": verification_report,
    }
    write_json(root / "OFFLINE-BUNDLE.json", bundle)
    return root


def make_trust_fixture(root):
    root = Path(root)
    keydir = root / "keyring-fixture"
    keydir.mkdir(parents=True, exist_ok=True)
    key_bytes = b"TEST-ONLY-FIXTURE-NOT-A-REAL-KEY\n"
    (keydir / "zankouria-key.gpg").write_bytes(key_bytes)
    pkgbuild = keydir / "PKGBUILD"
    pkgbuild.write_text(
        "pkgname=zankouria-keyring-fixture\n"
        "source=('zankouria-key.gpg')\n"
        f"sha256sums=('{sha_bytes(key_bytes)}')\n",
        encoding="utf-8",
    )
    anchor = root / "anchor.json"
    anchor.write_text('{"test_only": true, "domain": "zankouria-test"}\n', encoding="utf-8")
    verifier = root / "mock-verify-arch-snapshot"
    verifier.write_text(
        "#!/usr/bin/env python3\n"
        "import argparse, datetime, hashlib, json, pathlib\n"
        "p = argparse.ArgumentParser()\n"
        "for name in ('--snapshot-dir', '--snapshot-id', '--lock', '--trust-domain', '--report'):\n"
        "    p.add_argument(name)\n"
        "a = p.parse_args()\n"
        "now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')\n"
        "report = {\n"
        "  'schema_version': 1, 'result': 'pass', 'scope': 'experimental',\n"
        "  'trust_domain': 'upstream-arch', 'snapshot_id': a.snapshot_id,\n"
        "  'lock_sha256': hashlib.sha256(pathlib.Path(a.lock).read_bytes()).hexdigest(),\n"
        "  'generated_at': now,\n"
        "  'verification': {'performed': True,\n"
        "    'verifier': {'name': 'verify-arch-snapshot', 'version': 'test-1.0',\n"
        "                 'sha256': hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()},\n"
        "    'checks': {'lock_schema': True, 'file_hashes': True,\n"
        "               'package_signatures': True, 'database_integrity': True}},\n"
        "  'release_ready': False, 'blockers': ['ZK-030', 'ZK-007'],\n"
        "}\n"
        "pathlib.Path(a.report).write_text(json.dumps(report), encoding='utf-8')\n",
        encoding="utf-8",
    )
    verifier.chmod(0o755)
    return pkgbuild, anchor, verifier, sha_file(verifier)


def update_config_file(root, role, content):
    root = Path(root)
    paths = {
        "pacman-conf": "config/pacman.conf",
        "mirrorlist": "config/mirrorlist.conf",
        "keyring-config": "config/keyring.conf",
        "verification-report": "config/verification.json",
    }
    rel = paths[role]
    target = root / rel
    if isinstance(content, dict):
        write_json(target, content)
    else:
        write_bytes(target, content.encode() if isinstance(content, str) else content)
    bundle_path = root / "OFFLINE-BUNDLE.json"
    bundle = load_json(bundle_path)
    digest = sha_file(target)
    for entry in bundle["config"]["files"]:
        if entry["role"] == role:
            entry["sha256"] = digest
    if role == "verification-report":
        bundle["verification_report"]["sha256"] = digest
    write_json(bundle_path, bundle)


class OfflineBundleContractTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="zankouria-offline-bundle-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self._counter = 0

    def new_dir(self, name):
        self._counter += 1
        path = self.root / f"{name}-{self._counter}"
        path.mkdir(parents=True)
        return path

    def copied_fixture(self):
        target = self.new_dir("fixture")
        shutil.rmtree(target)
        shutil.copytree(STATIC_BUNDLE, target)
        return target

    def run_bundle(self, bundle_dir, **overrides):
        values = {
            "bundle_dir": str(bundle_dir),
            "snapshot_id": STATIC_SNAPSHOT_ID,
            "expected_trust_domain": TRUST_DOMAIN,
            "allowed_trust_domains": ALLOWED_DOMAINS,
            "stage": "hashes",
        }
        values.update(overrides)
        args = ["validate-offline-bundle"]
        for key, value in values.items():
            args.extend([f"--{key.replace('_', '-')}", str(value)])
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )

    def assert_fail(self, proc, code):
        output = proc.stdout + proc.stderr
        self.assertNotEqual(proc.returncode, 0, output)
        self.assertIn(f"[{code}]", output, output)

    def assert_ok(self, proc):
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("status=bundle-hashes-verified-unverified-not-authorized", proc.stdout)
        self.assertIn("release_ready=false", proc.stdout)
        self.assertIn("layer.bundle_hashes=pass", proc.stdout)
        self.assertIn("layer.pacman_conf=pass", proc.stdout)
        self.assertNotIn("verification.performed=true", proc.stdout)

    def test_versioned_fixture_complete_valid_bundle(self):
        proc = self.run_bundle(STATIC_BUNDLE)
        self.assert_ok(proc)
        self.assertIn("contract=offline-snapshot-v1.0", proc.stdout)
        self.assertIn(f"bundle.snapshot_id={STATIC_SNAPSHOT_ID}", proc.stdout)
        self.assertIn("bundle.trust_domain=zankouria-test", proc.stdout)
        self.assertIn("bundle.previous_verification=validated-structural-not-reverified", proc.stdout)
        self.assertIn("bundle.packages=1", proc.stdout)
        self.assertIn("NO se verifico procedencia ni firmas", proc.stdout)
        self.assertNotIn("status=authorized", proc.stdout)

    def test_dynamic_bundle_without_previous_verification(self):
        bundle = make_bundle(self.new_dir("dynamic"), verification_used=False)
        proc = self.run_bundle(bundle)
        self.assert_ok(proc)
        self.assertIn("bundle.previous_verification=not-provided", proc.stdout)

    def test_missing_config_fails(self):
        for rel, role in (
            ("config/pacman.conf", "pacman-conf"),
            ("config/mirrorlist.conf", "mirrorlist"),
            ("config/keyring.conf", "keyring-config"),
        ):
            with self.subTest(role=role):
                bundle = self.copied_fixture()
                (bundle / rel).unlink()
                self.assert_fail(self.run_bundle(bundle), "CONFIG_MISSING")

    def test_modified_config_fails(self):
        bundle = self.copied_fixture()
        with open(bundle / "config/pacman.conf", "a", encoding="utf-8") as handle:
            handle.write("# tampered\n")
        self.assert_fail(self.run_bundle(bundle), "CONFIG_CHECKSUM_MISMATCH")
        bundle = self.copied_fixture()
        (bundle / "config/mirrorlist.conf").write_text("tampered\n", encoding="utf-8")
        self.assert_fail(self.run_bundle(bundle), "CONFIG_CHECKSUM_MISMATCH")

    def test_incorrect_checksum_fails(self):
        bundle = self.copied_fixture()
        with open(bundle / "snapshot/repos/core/os/x86_64/core.db", "ab") as handle:
            handle.write(b"tampered\n")
        self.assert_fail(self.run_bundle(bundle), "CHECKSUM_MISMATCH")
        bundle = self.copied_fixture()
        checksums = bundle / "snapshot/checksums.sha256"
        checksums.write_text(
            checksums.read_text(encoding="utf-8").replace("  ARCH-SNAPSHOT.json\n", "  ARCH-SNAPSHOT.json\n" + "0" * 64 + "  bogus\n"),
            encoding="utf-8",
        )
        self.assert_fail(self.run_bundle(bundle), "LOCK_CHECKSUMS_HASH_MISMATCH")

    def test_incomplete_snapshot_fails(self):
        for rel in (
            "snapshot/ARCH-SNAPSHOT.json",
            "snapshot/checksums.sha256",
            "snapshot/repos/core/os/x86_64/core.db",
            "snapshot/keyring/archlinux-keyring-20261204-1/archlinux.gpg",
            "snapshot/repos/core/os/x86_64/zankouria-fixture-1.0-1-x86_64.pkg.tar.zst.sig",
        ):
            with self.subTest(rel=rel):
                bundle = self.copied_fixture()
                (bundle / rel).unlink()
                self.assert_fail(self.run_bundle(bundle), "SNAPSHOT_INCOMPLETE")

    def test_extra_undeclared_file_fails(self):
        bundle = self.copied_fixture()
        (bundle / "snapshot/extra.txt").write_text("extra\n", encoding="utf-8")
        self.assert_fail(self.run_bundle(bundle), "SNAPSHOT_EXTRA_FILE")

        bundle = self.copied_fixture()
        (bundle / "extra.txt").write_text("extra\n", encoding="utf-8")
        self.assert_fail(self.run_bundle(bundle), "BUNDLE_EXTRA_FILE")

        bundle = self.copied_fixture()
        (bundle / "config/extra.conf").write_text("extra\n", encoding="utf-8")
        self.assert_fail(self.run_bundle(bundle), "BUNDLE_EXTRA_FILE")

        bundle = self.copied_fixture()
        shutil.copy2(bundle / "config/pacman.conf", bundle / "snapshot/pacman.conf")
        self.assert_fail(self.run_bundle(bundle), "BUNDLE_CONTRADICTION")

    def test_wrong_domain_fails(self):
        proc = self.run_bundle(STATIC_BUNDLE, expected_trust_domain="zankouria-production")
        self.assert_fail(proc, "DOMAIN_MISMATCH")
        proc = self.run_bundle(STATIC_BUNDLE, allowed_trust_domains="zankouria-production")
        self.assert_fail(proc, "DOMAIN_NOT_ALLOWED")
        proc = self.run_bundle(STATIC_BUNDLE, allowed_trust_domains="")
        self.assert_fail(proc, "DOMAIN_LIST_EMPTY")
        bundle = self.copied_fixture()
        data = load_json(bundle / "OFFLINE-BUNDLE.json")
        data["trust_domain"] = "upstream-arch"
        write_json(bundle / "OFFLINE-BUNDLE.json", data)
        self.assert_fail(self.run_bundle(bundle), "BUNDLE_DOMAIN_INVALID")

    def test_altered_lock_fails(self):
        bundle = self.copied_fixture()
        with open(bundle / "arch-snapshot.lock", "ab") as handle:
            handle.write(b"\n")
        self.assert_fail(self.run_bundle(bundle), "LOCK_BUNDLE_HASH_MISMATCH")

        bundle = self.copied_fixture()
        lock = load_json(bundle / "arch-snapshot.lock")
        lock["manifest_sha256"]["value"] = "a" * 64
        write_json(bundle / "arch-snapshot.lock", lock)
        data = load_json(bundle / "OFFLINE-BUNDLE.json")
        data["lock"]["sha256"] = sha_file(bundle / "arch-snapshot.lock")
        write_json(bundle / "OFFLINE-BUNDLE.json", data)
        self.assert_fail(self.run_bundle(bundle), "LOCK_MANIFEST_HASH_MISMATCH")

        bundle = self.copied_fixture()
        lock = load_json(bundle / "arch-snapshot.lock")
        lock["checksums_sha256"]["value"] = "b" * 64
        write_json(bundle / "arch-snapshot.lock", lock)
        data = load_json(bundle / "OFFLINE-BUNDLE.json")
        data["lock"]["sha256"] = sha_file(bundle / "arch-snapshot.lock")
        write_json(bundle / "OFFLINE-BUNDLE.json", data)
        self.assert_fail(self.run_bundle(bundle), "LOCK_CHECKSUMS_HASH_MISMATCH")

        bundle = self.copied_fixture()
        (bundle / "arch-snapshot.lock").write_text("{not-json", encoding="utf-8")
        data = load_json(bundle / "OFFLINE-BUNDLE.json")
        data["lock"]["sha256"] = sha_file(bundle / "arch-snapshot.lock")
        write_json(bundle / "OFFLINE-BUNDLE.json", data)
        self.assert_fail(self.run_bundle(bundle), "LOCK_JSON")

        bundle = self.copied_fixture()
        lock = load_json(bundle / "arch-snapshot.lock")
        lock["campo_arbitrario"] = "x"
        write_json(bundle / "arch-snapshot.lock", lock)
        data = load_json(bundle / "OFFLINE-BUNDLE.json")
        data["lock"]["sha256"] = sha_file(bundle / "arch-snapshot.lock")
        write_json(bundle / "OFFLINE-BUNDLE.json", data)
        self.assert_fail(self.run_bundle(bundle), "LOCK_UNKNOWN_FIELD")

        bundle = make_bundle(self.new_dir("lock-available"), verification_used=False)
        lock = load_json(bundle / "arch-snapshot.lock")
        lock["offline_bundle"] = {"available": True, "includes_package_files": True, "bundle_sha256": "c" * 64}
        write_json(bundle / "arch-snapshot.lock", lock)
        data = load_json(bundle / "OFFLINE-BUNDLE.json")
        data["lock"]["sha256"] = sha_file(bundle / "arch-snapshot.lock")
        write_json(bundle / "OFFLINE-BUNDLE.json", data)
        # available=true con hash hex es valido segun esquema D; no fija el manifiesto.
        proc = self.run_bundle(bundle)
        self.assert_ok(proc)

    def test_duplicate_and_contradictory_bundle_fails(self):
        bundle = self.copied_fixture()
        raw = (bundle / "OFFLINE-BUNDLE.json").read_text(encoding="utf-8")
        (bundle / "OFFLINE-BUNDLE.json").write_text(
            raw[:-2] + ', "trust_domain": "zankouria-test"}\n', encoding="utf-8"
        )
        self.assert_fail(self.run_bundle(bundle), "BUNDLE_JSON")

        bundle = self.copied_fixture()
        data = load_json(bundle / "OFFLINE-BUNDLE.json")
        data["config"]["files"].append(deepcopy(data["config"]["files"][0]))
        write_json(bundle / "OFFLINE-BUNDLE.json", data)
        self.assert_fail(self.run_bundle(bundle), "BUNDLE_DUPLICATE")

        bundle = self.copied_fixture()
        data = load_json(bundle / "OFFLINE-BUNDLE.json")
        data["snapshot"]["repositories"].append(deepcopy(data["snapshot"]["repositories"][0]))
        write_json(bundle / "OFFLINE-BUNDLE.json", data)
        self.assert_fail(self.run_bundle(bundle), "BUNDLE_DUPLICATE")

        bundle = self.copied_fixture()
        data = load_json(bundle / "OFFLINE-BUNDLE.json")
        data["config"]["files"].append(
            {"path": "config/pacman.conf", "role": "mirrorlist", "sha256": data["config"]["files"][0]["sha256"]}
        )
        write_json(bundle / "OFFLINE-BUNDLE.json", data)
        self.assert_fail(self.run_bundle(bundle), "BUNDLE_DUPLICATE")

        bundle = self.copied_fixture()
        data = load_json(bundle / "OFFLINE-BUNDLE.json")
        data["verification_report"]["sha256"] = "d" * 64
        write_json(bundle / "OFFLINE-BUNDLE.json", data)
        self.assert_fail(self.run_bundle(bundle), "BUNDLE_CONTRADICTION")

        bundle = self.copied_fixture()
        data = load_json(bundle / "OFFLINE-BUNDLE.json")
        data["verification_report"] = {"used": False, "path": None, "sha256": None}
        data["config"]["files"] = [f for f in data["config"]["files"] if f["role"] != "verification-report"]
        write_json(bundle / "OFFLINE-BUNDLE.json", data)
        self.assert_fail(self.run_bundle(bundle), "BUNDLE_EXTRA_FILE")

        bundle = self.copied_fixture()
        report = load_json(bundle / "config/verification.json")
        report["snapshot_id"] = "arch-x86_64-2026-12-10-" + "9" * 64
        update_config_file(bundle, "verification-report", report)
        self.assert_fail(self.run_bundle(bundle), "VERIFIER_REPORT_ID")

        bundle = self.copied_fixture()
        report = load_json(bundle / "config/verification.json")
        report["lock_sha256"] = "e" * 64
        update_config_file(bundle, "verification-report", report)
        self.assert_fail(self.run_bundle(bundle), "VERIFIER_REPORT_LOCK_HASH")

        bundle = self.copied_fixture()
        keyring = load_json(bundle / "config/keyring.conf")
        keyring["version"] = "20990101-1"
        update_config_file(bundle, "keyring-config", keyring)
        self.assert_fail(self.run_bundle(bundle), "CONFIG_KEYRING")

        bundle = self.copied_fixture()
        keyring = load_json(bundle / "config/keyring.conf")
        keyring["files"][0]["name"] = keyring["files"][1]["name"]
        update_config_file(bundle, "keyring-config", keyring)
        self.assert_fail(self.run_bundle(bundle), "CONFIG_KEYRING")

        bundle = self.copied_fixture()
        conf = load_json(bundle / "OFFLINE-BUNDLE.json")
        conf["arch_snapshot_id"] = "arch-x86_64-2026-12-10-" + "9" * 64
        write_json(bundle / "OFFLINE-BUNDLE.json", conf)
        self.assert_fail(self.run_bundle(bundle), "BUNDLE_ID_MISMATCH")

    def test_pacman_policy_bundle_upstream_and_zankouria(self):
        upstream = make_bundle(self.new_dir("upstream"))
        self.assert_ok(self.run_bundle(upstream))
        zankouria = make_bundle(self.new_dir("zankouria"), zankouria=True)
        self.assert_ok(self.run_bundle(zankouria))

        bad_configs = [
            PACMAN_CONF.replace("SigLevel = Required DatabaseOptional", "SigLevel = TrustAll", 1),
            PACMAN_CONF.replace("LocalFileSigLevel = Required", "LocalFileSigLevel = Optional"),
            PACMAN_CONF.replace("Architecture = x86_64", "Architecture = auto"),
            PACMAN_CONF.replace("GPGDir = /etc/pacman.d/gnupg", "GPGDir = /home/carlos/gnupg"),
            PACMAN_CONF.replace("GPGDir = /etc/pacman.d/gnupg\n", "GPGDir = /etc/pacman.d/gnupg\nInclude = /etc/pacman.d/mirrorlist\n", 1),
            PACMAN_CONF.replace("[core]\n", "[core]\nSigLevel = Required DatabaseOptional\n", 1),
            PACMAN_CONF + "\n[multilib]\nSigLevel = Required DatabaseOptional\nServer = file:///arch-snapshot/repos/$repo/os/$arch\n",
            PACMAN_CONF.replace(
                "Server = file:///arch-snapshot/repos/$repo/os/$arch",
                "Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch",
                1,
            ),
            (PACMAN_CONF + ZANKOURIA_SECTION).replace(
                "[zankouria]\nSigLevel = Required DatabaseRequired",
                "[zankouria]\nSigLevel = Required DatabaseOptional",
            ),
        ]
        for index, conf in enumerate(bad_configs):
            with self.subTest(case=index):
                bundle = make_bundle(self.new_dir(f"bad-pacman-{index}"))
                update_config_file(bundle, "pacman-conf", conf)
                self.assert_fail(self.run_bundle(bundle), "SNAPSHOT_PACMAN_CONF")

        bad_mirrorlists = [
            "Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch\n",
            "Server = file:///arch-snapshot/repos/core/os/x86_64\n",
            "Server = file:///arch-snapshot/repos/$repo/os/$arch\n",
            "Server = file:///arch-snapshot/repos/core/os/x86_64\nServer = file:///arch-snapshot/repos/core/os/x86_64\n",
            "Include = /etc/pacman.d/mirrorlist\n",
        ]
        for index, mirror in enumerate(bad_mirrorlists):
            with self.subTest(mirror=index):
                bundle = make_bundle(self.new_dir(f"bad-mirror-{index}"))
                update_config_file(bundle, "mirrorlist", mirror)
                self.assert_fail(self.run_bundle(bundle), "CONFIG_MIRRORLIST")

        bundle = make_bundle(self.new_dir("bad-keyring-gpgdir"))
        keyring = load_json(bundle / "config/keyring.conf")
        keyring["gpgdir"] = "/var/lib/zankouria/gnupg"
        update_config_file(bundle, "keyring-config", keyring)
        self.assert_fail(self.run_bundle(bundle), "CONFIG_KEYRING")

    def test_provenance_stage_requires_verifier_fail_closed(self):
        bundle = make_bundle(self.new_dir("provenance"), verification_used=False)
        proc = self.run_bundle(bundle, stage="authorized")
        self.assert_fail(proc, "TRUST_MATERIAL_MISSING")
        proc = self.run_bundle(bundle, stage="provenance", keyring_pkgbuild="x")
        self.assert_fail(proc, "TRUST_MATERIAL_MISSING")

    def test_provenance_and_authorized_stages_with_pinned_verifier(self):
        bundle = make_bundle(self.new_dir("authorized"), verification_used=False)
        pkgbuild, anchor, verifier, verifier_sha = make_trust_fixture(self.new_dir("trust"))
        common = dict(
            keyring_pkgbuild=str(pkgbuild),
            trust_anchor=str(anchor),
            verifier=str(verifier),
            verifier_sha256=verifier_sha,
        )
        proc = self.run_bundle(bundle, stage="provenance", **common)
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("verification.performed=true", proc.stdout)
        self.assertIn("status=provenance-experimental-verified-domain-not-authorized", proc.stdout)
        self.assertIn("layer.provenance_signatures=verified-by-external-verifier", proc.stdout)
        self.assertNotIn("status=authorized", proc.stdout)
        proc = self.run_bundle(bundle, stage="authorized", **common)
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("verification.performed=true", proc.stdout)
        self.assertIn("status=experimental-verification-passed-not-release", proc.stdout)
        self.assertIn("layer.trust_domain_authorization=authorized", proc.stdout)
        self.assertIn("release_ready=false", proc.stdout)
        proc = self.run_bundle(bundle, stage="authorized", **{**common, "verifier_sha256": "0" * 64})
        self.assert_fail(proc, "VERIFIER_HASH_MISMATCH")

    def test_makefile_wires_offline_bundle_fixture(self):
        makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
        self.assertIn("validate-offline-bundle", makefile)
        self.assertIn("tests/ci/fixtures/offline-bundle", makefile)
        self.assertIn("validate: validate-pacman validate-offline-bundle", makefile)
        proc = subprocess.run(
            ["make", "validate-offline-bundle"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        output = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 0, output)
        self.assertIn("status=bundle-hashes-verified-unverified-not-authorized", proc.stdout)
        self.assertIn("release_ready=false", proc.stdout)


if __name__ == "__main__":
    unittest.main()
