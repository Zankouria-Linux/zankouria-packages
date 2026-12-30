#!/usr/bin/env python3
"""Pruebas offline del gate L-14/SBOM, límites de normalización y fixtures."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
TOOL_DIR = ROOT / "packages" / "tools" / "license-audit"
CLI = TOOL_DIR / "license-audit"
CATALOG_PATH = ROOT / "profiles" / "catalog" / "verified-packages.yaml"
EXAMPLE_FIXTURE = TOOL_DIR / "fixtures" / "installed-example.json"

sys.path.insert(0, str(TOOL_DIR))

from license_audit.catalog import audit_catalog, load_catalog  # noqa: E402
from license_audit.classify import NORMALIZATION_POLICY, classify_license_raw  # noqa: E402
from license_audit.composition import build_composition  # noqa: E402
from license_audit.gate import _sbom_violations, run_gate  # noqa: E402
from license_audit.installed import InstalledError, load_installed_fixture  # noqa: E402
from license_audit.profiles import discover_profiles, resolve_profiles  # noqa: E402
from license_audit.sbom import (  # noqa: E402
    SbomValidationError,
    render_sbom,
    validate_sbom_structure,
)


def run_cli(*args, cwd=ROOT, env=None):
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def write_yaml(path: Path, doc: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def make_catalog(tmp: Path, packages: list[dict], name: str = "catalog.yaml") -> Path:
    doc = {
        "schema_version": "1.0",
        "checked_at": "2026-12-17",
        "sources": [{"name": "fixture offline", "url": "https://example.invalid/catalog", "accessed": "2026-12-17"}],
        "packages": packages,
    }
    return write_yaml(tmp / name, doc)


def cat_pkg(name: str, license_class: str = "FOSS", license_raw=None, dependencies=None) -> dict:
    entry = {
        "name": name,
        "source": "extra",
        "license_class": license_class,
        "license_raw": ["MIT"] if license_raw is None else license_raw,
        "version_checked": "1.0-1",
        "checked_at": "2026-12-17",
        "url": f"https://example.invalid/{name}",
        "installed_size_bytes": 1,
        "notes": "fixture sintético",
    }
    if dependencies is not None:
        entry["dependencies"] = dependencies
    return entry


def write_profile(root: Path, pid: str, packages: list[dict]) -> None:
    doc = {
        "schema_version": "1.0",
        "id": pid,
        "name": pid.title(),
        "description": "perfil fixture",
        "kind": "base",
        "default_enabled": pid == "base",
        "depends_on": [],
        "conflicts_with": [],
        "packages": packages,
        "hardware_requirements": {
            "architectures": ["x86_64"],
            "min_ram_gb": 1,
            "min_disk_gb": 1,
            "requires_gpu": False,
            "gpu_vendors": [],
            "notes": [],
        },
        "warnings": [],
        "documentation": ["profiles/README.md"],
    }
    write_yaml(root / pid / "profile.yaml", doc)


def prof_pkg(name: str, license_class: str = "FOSS", dependencies=None) -> dict:
    return {
        "name": name,
        "source": "extra",
        "license_class": license_class,
        "role": "required",
        "dependencies": dependencies or [],
        "hardware_conditions": [],
        "justification": "fixture",
    }


def write_installed(path: Path, packages: list[dict]) -> Path:
    path.write_text(json.dumps({"schema_version": "1.0", "packages": packages}, indent=2), encoding="utf-8")
    return path


def clean_fixture(tmp: Path):
    catalog = make_catalog(tmp, [cat_pkg("base-pkg"), cat_pkg("app")])
    profiles = tmp / "profiles"
    write_profile(profiles, "base", [prof_pkg("base-pkg")])
    write_profile(profiles, "demo", [prof_pkg("app")])
    installed = write_installed(
        tmp / "installed.json",
        [{"name": "base-pkg", "version": "1.0-1"}, {"name": "app", "version": "1.0-1"}],
    )
    return catalog, profiles, installed


class TestNormalizationBoundaries(unittest.TestCase):
    def test_valid_expressions_and_conservative_or(self):
        cases = {
            "MIT": "FOSS",
            "MIT AND GPL-2.0-only": "FOSS",
            "GPL-2.0-only WITH Linux-syscall-note": "FOSS",
            "BSD-2-Clause AND Apache-2.0 WITH LLVM-exception": "FOSS",
            "(GPL-2.0-only WITH Linux-syscall-note) AND MIT": "FOSS",
            "((MIT OR GPL-2.0-only))": "FOSS",
            "LicenseRef-NVIDIA-CUDA OR MIT": "Mixed",
            "LicenseRef-NVIDIA-CUDA AND LicenseRef-Intel-Simplified": "Proprietary",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(classify_license_raw([raw])["class"], expected)

    def test_malformed_expressions_fail_closed(self):
        malformed = [
            "MIT AND",
            "AND MIT",
            "MIT OR",
            "MIT WITH",
            "MIT WITH Apache-2.0",
            "MIT WITH LLVM-exception WITH GCC-exception-2.0",
            "(MIT",
            "MIT)",
            "()",
            "MIT GPL-2.0-only",
            "MIT, Apache-2.0",
            "MIT && GPL-2.0-only",
        ]
        for raw in malformed:
            with self.subTest(raw=raw):
                result = classify_license_raw([raw])
                self.assertEqual(result["class"], "Unknown")
                self.assertIn("RAW_INVALID_EXPRESSION", result["reasons"])
                self.assertTrue(result["syntax_errors"])

    def test_no_case_folding_or_token_normalization(self):
        for raw in ("mit", "gpl-2.0-only", "GPL-2.0+", "custom:vim", "None", "NOASSERTION"):
            with self.subTest(raw=raw):
                result = classify_license_raw([raw])
                self.assertEqual(result["class"], "Unknown")
                self.assertIn("RAW_AMBIGUOUS_TOKEN", result["reasons"])

    def test_verified_normalized_tokens_and_exact_public_domain_allowlist(self):
        cases = {
            "Vim": "FOSS",
            "blessing": "FOSS",
            "LicenseRef-Public-Domain": "FOSS",
            "GPL-3.0-or-later WITH Autoconf-exception-3.0": "FOSS",
            "GPL-2.0-only WITH Classpath-exception-2.0": "FOSS",
            "ISC AND BSD-3-Clause AND BSD-2-Clause AND Zlib": "FOSS",
            "GPL-2.0-or-later AND GPL-3.0-or-later WITH Autoconf-exception-3.0": "FOSS",
            "LicenseRef-amd-ucode": "Proprietary",
            "LicenseRef-Intel-Microcode": "Proprietary",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(classify_license_raw([raw])["class"], expected)
        self.assertEqual(
            NORMALIZATION_POLICY["foss_license_ref_allowlist"],
            ["LicenseRef-Public-Domain"],
        )
        self.assertEqual(
            NORMALIZATION_POLICY["proprietary_license_ref_allowlist"],
            ["LicenseRef-Intel-Microcode", "LicenseRef-amd-ucode"],
        )
        for raw in ("LicenseRef-amd-ucode-extra", "LicenseRef-Intel-Microcode-extra"):
            with self.subTest(raw=raw):
                self.assertEqual(classify_license_raw([raw])["class"], "Unknown")
        # La allowlist es exacta: otros LicenseRef-* y custom siguen Unknown.
        for raw in (
            "LicenseRef-Otra",
            "LicenseRef-Public-Domain-Extra",
            "custom",
            "custom:vim",
        ):
            with self.subTest(raw=raw):
                result = classify_license_raw([raw])
                self.assertEqual(result["class"], "Unknown")
                self.assertIn("RAW_AMBIGUOUS_TOKEN", result["reasons"])


class TestCatalogNormalization(unittest.TestCase):
    def test_real_catalog_normalized_entries_and_remaining_unknown_fail_closed(self):
        report = audit_catalog(CATALOG_PATH)
        rows = {row["name"]: row for row in report["packages"]}
        normalized = (
            "autoconf",
            "gamescope",
            "jdk-openjdk",
            "jdk17-openjdk",
            "jdk21-openjdk",
            "jupyterlab",
            "neovim",
            "openssh",
            "python-matplotlib",
            "python-numpy",
            "sqlite",
            "sudo",
            "vim",
        )
        for name in normalized:
            with self.subTest(name=name):
                row = rows[name]
                self.assertEqual(row["catalog_license_class"], "FOSS")
                self.assertEqual(row["raw_license_class"], "FOSS")
                self.assertEqual(row["effective_license_class"], "FOSS")
                self.assertEqual(row["anomalies"], [])
                self.assertFalse(row["fail_closed_unknown"])
        # El catálogo combinado M-11 puede conservar ucodes Unknown; nunca se
        # convierten a FOSS y conservan anomalías fail-closed trazables.
        remaining = set(report["statistics"]["unknown_effective_packages"])
        self.assertLessEqual(remaining, {"intel-ucode", "amd-ucode"})
        for name in remaining:
            row = rows[name]
            self.assertEqual(row["effective_license_class"], "Unknown")
            self.assertIn("FAIL_CLOSED_UNKNOWN", row["anomalies"])
            self.assertTrue(
                {"RAW_AMBIGUOUS_TOKEN", "RAW_INVALID_EXPRESSION", "RAW_EMPTY"}
                & set(row["anomalies"])
            )
        for name in ("intel-ucode", "amd-ucode"):
            row = rows[name]
            self.assertEqual(row["catalog_license_class"], "Proprietary")
            self.assertNotEqual(row["effective_license_class"], "FOSS")
            if row["license_raw"] == ["LicenseRef-amd-ucode"]:
                self.assertEqual(row["effective_license_class"], "Proprietary")
            if row["license_raw"] == ["custom"]:
                self.assertEqual(row["effective_license_class"], "Unknown")

    def test_catalog_and_composition_surface_invalid_expression(self):
        with tempfile.TemporaryDirectory(prefix="license-gate-invalid-") as tmp:
            tmp = Path(tmp)
            catalog = make_catalog(
                tmp,
                [cat_pkg("bad", "FOSS", ["MIT AND"]), cat_pkg("ok")],
            )
            report = audit_catalog(catalog)
            row = next(r for r in report["packages"] if r["name"] == "bad")
            self.assertEqual(row["raw_license_class"], "Unknown")
            self.assertEqual(row["effective_license_class"], "Unknown")
            self.assertIn("RAW_INVALID_EXPRESSION", row["anomalies"])
            self.assertIn("FAIL_CLOSED_UNKNOWN", row["anomalies"])
            self.assertTrue(row["raw_syntax_errors"])

            profiles = tmp / "profiles"
            write_profile(profiles, "base", [prof_pkg("bad")])
            installed = write_installed(
                tmp / "installed.json", [{"name": "bad", "version": "1.0-1"}]
            )
            out = tmp / "composition.json"
            proc = run_cli(
                "composition",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles),
                "--profile", "base",
                "--installed-file", str(installed),
                "--output", str(out),
            )
            self.assertEqual(proc.returncode, 3, proc.stderr)
            comp = json.loads(out.read_text(encoding="utf-8"))["components"][0]
            self.assertIn("RAW_INVALID_EXPRESSION", comp["anomalies"])
            self.assertEqual(comp["effective_license_class"], "Unknown")

    def test_fixture_hash_validation_fail_closed(self):
        with tempfile.TemporaryDirectory(prefix="license-gate-hash-") as tmp:
            tmp = Path(tmp)
            for hashes in (
                [{"algorithm": "sha256", "value": "aa" * 31}],
                [{"algorithm": "sha256", "value": "zz" * 32}],
            ):
                path = write_installed(
                    tmp / "bad.json", [{"name": "x", "hashes": hashes}]
                )
                with self.subTest(hashes=hashes):
                    with self.assertRaises(InstalledError) as ctx:
                        load_installed_fixture(path)
                    self.assertEqual(ctx.exception.code, "INSTALLED_INVALID_HASHES")
            # El fixture de ejemplo declara un sha256 sintético de payload vacío.
            packages = load_installed_fixture(EXAMPLE_FIXTURE)
            local = next(p for p in packages if p["name"] == "local-example-tool")
            self.assertEqual(
                local["hashes"][0]["value"], hashlib.sha256(b"").hexdigest()
            )


class TestNormalizedSBOM(unittest.TestCase):
    def test_normalized_spdx_tokens_emit_license_and_are_deterministic(self):
        with tempfile.TemporaryDirectory(prefix="license-gate-normalized-") as tmp:
            tmp = Path(tmp)
            catalog = make_catalog(
                tmp,
                [
                    cat_pkg("base-pkg"),
                    cat_pkg("vim-like", license_raw=["Vim"]),
                    cat_pkg("sqlite-like", license_raw=["blessing"]),
                    cat_pkg("public-domain-like", license_raw=["LicenseRef-Public-Domain"]),
                    cat_pkg(
                        "jdk-like",
                        license_raw=["GPL-2.0-only WITH Classpath-exception-2.0"],
                    ),
                    cat_pkg("sudo-like", license_raw=["ISC", "BSD-3-Clause", "BSD-2-Clause", "Zlib"]),
                ],
            )
            profiles = tmp / "profiles"
            write_profile(
                profiles,
                "base",
                [
                    prof_pkg(name)
                    for name in (
                        "base-pkg",
                        "vim-like",
                        "sqlite-like",
                        "public-domain-like",
                        "jdk-like",
                        "sudo-like",
                    )
                ],
            )
            installed = write_installed(
                tmp / "installed.json",
                [
                    {"name": name, "version": "1.0-1"}
                    for name in (
                        "base-pkg",
                        "vim-like",
                        "sqlite-like",
                        "public-domain-like",
                        "jdk-like",
                        "sudo-like",
                    )
                ],
            )
            doc, index, sha = load_catalog(catalog)
            resolution, _ = resolve_profiles(discover_profiles(profiles), ["base"])
            comp = build_composition(
                catalog_doc=doc,
                catalog_index=index,
                catalog_sha256=sha,
                profile_resolution=resolution,
                installed=load_installed_fixture(installed),
                input_summary={"fixture": True},
            )
            spdx_a = render_sbom(comp, "spdx-2.3", "2026-12-17T00:00:00Z")
            spdx_b = render_sbom(comp, "spdx-2.3", "2026-12-17T00:00:00Z")
            self.assertEqual(spdx_a, spdx_b)
            validate_sbom_structure(spdx_a, "spdx-2.3")
            by_name = {pkg["name"]: pkg for pkg in spdx_a["packages"]}
            self.assertEqual(by_name["vim-like"]["licenseDeclared"], "Vim")
            self.assertEqual(by_name["sqlite-like"]["licenseDeclared"], "blessing")
            self.assertEqual(
                by_name["public-domain-like"]["licenseDeclared"],
                "LicenseRef-Public-Domain",
            )
            self.assertEqual(
                by_name["jdk-like"]["licenseDeclared"],
                "GPL-2.0-only WITH Classpath-exception-2.0",
            )
            self.assertEqual(
                by_name["sudo-like"]["licenseDeclared"],
                "ISC AND BSD-3-Clause AND BSD-2-Clause AND Zlib",
            )
            cdx_a = render_sbom(comp, "cyclonedx-1.6", "2026-12-17T00:00:00Z")
            cdx_b = render_sbom(comp, "cyclonedx-1.6", "2026-12-17T00:00:00Z")
            self.assertEqual(cdx_a, cdx_b)
            validate_sbom_structure(cdx_a, "cyclonedx-1.6")


class TestSBOMLicenseSuppression(unittest.TestCase):
    def _fixture(self, tmp: Path):
        catalog = make_catalog(
            tmp,
            [
                cat_pkg("base-pkg"),
                cat_pkg("mixed-raw", "Mixed", ["MIT"]),
                cat_pkg("prop-foss-raw", "Proprietary", ["MIT"]),
                cat_pkg("prop-raw", "Proprietary", ["LicenseRef-NVIDIA-CUDA"]),
                cat_pkg("custom-raw", "FOSS", ["custom"]),
            ],
        )
        profiles = tmp / "profiles"
        write_profile(
            profiles,
            "base",
            [
                prof_pkg("base-pkg"),
                prof_pkg("mixed-raw", "Mixed"),
                prof_pkg("prop-foss-raw", "Proprietary"),
                prof_pkg("prop-raw", "Proprietary"),
                prof_pkg("custom-raw"),
            ],
        )
        installed = write_installed(
            tmp / "installed.json",
            [
                {
                    "name": "base-pkg",
                    "version": "1.0-1",
                    "hashes": [{"algorithm": "sha256", "value": "cc" * 32}],
                }
            ],
        )
        return catalog, profiles, installed

    def test_unknown_and_proprietary_never_labeled_foss(self):
        with tempfile.TemporaryDirectory(prefix="license-gate-sbom-") as tmp:
            tmp = Path(tmp)
            catalog, profiles, installed = self._fixture(tmp)
            catalog_doc, index, sha = load_catalog(catalog)
            resolution, _ = resolve_profiles(discover_profiles(profiles), ["base"])
            comp = build_composition(
                catalog_doc=catalog_doc,
                catalog_index=index,
                catalog_sha256=sha,
                profile_resolution=resolution,
                installed=load_installed_fixture(installed),
                input_summary={"fixture": True},
            )
            cdx = render_sbom(comp, "cyclonedx-1.6", "2026-12-17T00:00:00Z")
            spdx = render_sbom(comp, "spdx-2.3", "2026-12-17T00:00:00Z")
            validate_sbom_structure(cdx, "cyclonedx-1.6")
            validate_sbom_structure(spdx, "spdx-2.3")
            by_name = {c["name"]: c for c in cdx["components"]}
            props = lambda c: {p["name"]: p["value"] for p in c["properties"]}
            self.assertEqual(props(by_name["custom-raw"])["zankouria:license-class"], "Unknown")
            self.assertNotIn("licenses", by_name["custom-raw"])
            self.assertEqual(props(by_name["prop-foss-raw"])["zankouria:license-class"], "Proprietary")
            self.assertNotIn("licenses", by_name["prop-foss-raw"])
            self.assertEqual(props(by_name["prop-raw"])["zankouria:license-class"], "Proprietary")
            self.assertEqual(
                by_name["prop-raw"]["licenses"][0]["license"]["name"], "LicenseRef-NVIDIA-CUDA"
            )
            self.assertEqual(props(by_name["mixed-raw"])["zankouria:license-class"], "Mixed")
            self.assertEqual(by_name["mixed-raw"]["licenses"][0]["license"]["name"], "MIT")
            self.assertEqual(by_name["base-pkg"]["hashes"][0]["alg"], "SHA-256")

            spdx_by_name = {p["name"]: p for p in spdx["packages"]}
            for name in ("custom-raw", "prop-foss-raw", "prop-raw"):
                with self.subTest(name=name):
                    self.assertEqual(spdx_by_name[name]["licenseConcluded"], "NOASSERTION")
                    self.assertEqual(spdx_by_name[name]["licenseDeclared"], "NOASSERTION")
            self.assertEqual(spdx_by_name["mixed-raw"]["licenseDeclared"], "MIT")

            tampered = json.loads(json.dumps(cdx))
            for comp_entry in tampered["components"]:
                if comp_entry["name"] == "prop-foss-raw":
                    comp_entry["licenses"] = [{"license": {"name": "MIT"}}]
            with self.assertRaises(SbomValidationError):
                validate_sbom_structure(tampered, "cyclonedx-1.6")
            tampered = json.loads(json.dumps(cdx))
            for comp_entry in tampered["components"]:
                if comp_entry["name"] == "custom-raw":
                    comp_entry["licenses"] = [{"license": {"name": "MIT"}}]
            with self.assertRaises(SbomValidationError):
                validate_sbom_structure(tampered, "cyclonedx-1.6")
            tampered = json.loads(json.dumps(spdx))
            for pkg in tampered["packages"]:
                if pkg["name"] == "custom-raw":
                    pkg["licenseDeclared"] = "MIT"
            with self.assertRaises(SbomValidationError):
                validate_sbom_structure(tampered, "spdx-2.3")

    def test_spdx_namespace_depends_on_timestamp_and_is_deterministic(self):
        with tempfile.TemporaryDirectory(prefix="license-gate-spdx-") as tmp:
            tmp = Path(tmp)
            catalog, profiles, installed = self._fixture(tmp)
            catalog_doc, index, sha = load_catalog(catalog)
            resolution, _ = resolve_profiles(discover_profiles(profiles), ["base"])
            comp = build_composition(
                catalog_doc=catalog_doc,
                catalog_index=index,
                catalog_sha256=sha,
                profile_resolution=resolution,
                installed=load_installed_fixture(installed),
                input_summary={"fixture": True},
            )
            a = render_sbom(comp, "spdx-2.3", "2026-12-17T00:00:00Z")
            a2 = render_sbom(comp, "spdx-2.3", "2026-12-17T00:00:00Z")
            b = render_sbom(comp, "spdx-2.3", "2026-12-17T00:00:01Z")
            self.assertEqual(a, a2)
            self.assertNotEqual(a["documentNamespace"], b["documentNamespace"])


class TestGateCLI(unittest.TestCase):
    def test_clean_fixture_gate_passes_and_is_reproducible(self):
        with tempfile.TemporaryDirectory(prefix="license-gate-clean-") as tmp:
            tmp = Path(tmp)
            catalog, profiles, installed = clean_fixture(tmp)
            args = [
                "gate",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles),
                "--profile", "base",
                "--installed-file", str(installed),
                "--timestamp", "2026-12-17T00:00:00Z",
            ]
            out1 = tmp / "gate1.json"
            out2 = tmp / "gate2.json"
            self.assertEqual(run_cli(*args, "--output", str(out1)).returncode, 0)
            self.assertEqual(run_cli(*args, "--output", str(out2)).returncode, 0)
            self.assertEqual(out1.read_bytes(), out2.read_bytes())
            report = json.loads(out1.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "passed")
            self.assertEqual(report["l14"]["status"], "closed")
            self.assertEqual(report["violations"], [])
            self.assertTrue(all(c["status"] == "pass" for c in report["checks"]))

            sbom_dir = tmp / "sbom"
            proc = run_cli(*args, "--sbom-dir", str(sbom_dir), "--output", str(tmp / "gate3.json"))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report3 = json.loads((tmp / "gate3.json").read_text(encoding="utf-8"))
            for fmt, info in report3["sbom"].items():
                path = Path(info["path"])
                self.assertTrue(path.is_file())
                self.assertEqual(
                    hashlib.sha256(path.read_bytes()).hexdigest(), info["sha256"]
                )
                doc = json.loads(path.read_text(encoding="utf-8"))
                self.assertTrue(validate_sbom_structure(doc, fmt))

    def test_unknown_fixture_blocks_by_default_and_allow_flag_is_explicit(self):
        with tempfile.TemporaryDirectory(prefix="license-gate-unknown-") as tmp:
            tmp = Path(tmp)
            catalog = make_catalog(
                tmp, [cat_pkg("base-pkg"), cat_pkg("ambiguous", "FOSS", ["custom"])]
            )
            profiles = tmp / "profiles"
            write_profile(profiles, "base", [prof_pkg("base-pkg"), prof_pkg("ambiguous")])
            installed = write_installed(
                tmp / "installed.json",
                [{"name": "base-pkg", "version": "1.0-1"}, {"name": "ambiguous", "version": "1.0-1"}],
            )
            args = [
                "gate",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles),
                "--profile", "base",
                "--installed-file", str(installed),
                "--timestamp", "2026-12-17T00:00:00Z",
            ]
            out = tmp / "gate.json"
            proc = run_cli(*args, "--output", str(out))
            self.assertEqual(proc.returncode, 3, proc.stderr)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "blocked_l14")
            self.assertEqual(report["violations"], [])
            self.assertIn("ambiguous", report["l14"]["catalog_unknown_effective_packages"])
            self.assertIn("ambiguous", report["l14"]["composition_unknown_components"])

            out2 = tmp / "gate-allow.json"
            proc = run_cli(*args, "--allow-open-l14", "--output", str(out2))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report2 = json.loads(out2.read_text(encoding="utf-8"))
            self.assertEqual(report2["status"], "passed_with_open_l14")
            self.assertEqual(report2["l14"]["status"], "open")
            self.assertTrue(report2["l14"]["allow_open_l14"])

    def test_gate_requires_reproducible_timestamp_and_reports_failures(self):
        with tempfile.TemporaryDirectory(prefix="license-gate-errors-") as tmp:
            tmp = Path(tmp)
            catalog, profiles, installed = clean_fixture(tmp)
            base_args = [
                "gate",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles),
                "--profile", "base",
                "--installed-file", str(installed),
            ]
            proc = run_cli(*base_args)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("timestamp", proc.stderr)
            proc = run_cli(
                "gate",
                "--catalog", str(tmp / "missing.yaml"),
                "--profiles-root", str(profiles),
                "--profile", "base",
                "--timestamp", "2026-12-17T00:00:00Z",
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("CATALOG_MISSING", proc.stderr)

            # Composición manipulada: raw Unknown no puede ser effective FOSS.
            doc, index, sha = load_catalog(catalog)
            resolution, _ = resolve_profiles(discover_profiles(profiles), ["base"])
            comp = build_composition(
                catalog_doc=doc,
                catalog_index=index,
                catalog_sha256=sha,
                profile_resolution=resolution,
                installed=load_installed_fixture(installed),
                input_summary={"fixture": True},
            )
            comp["components"][0]["raw_license_class"] = "Unknown"
            comp["components"][0]["raw_license_reasons"] = ["RAW_AMBIGUOUS_TOKEN"]
            report, rc = run_gate(
                comp,
                catalog_path=catalog,
                timestamp="2026-12-17T00:00:00Z",
            )
            self.assertEqual(rc, 1)
            self.assertEqual(report["status"], "failed")
            self.assertTrue(report["violations"])

    def test_gate_rejects_auto_include_tamper_and_extra_spdx_package(self):
        with tempfile.TemporaryDirectory(prefix="license-gate-tamper-") as tmp:
            tmp = Path(tmp)
            catalog, profiles, installed = clean_fixture(tmp)
            doc, index, sha = load_catalog(catalog)
            resolution, _ = resolve_profiles(discover_profiles(profiles), ["base"])
            comp = build_composition(
                catalog_doc=doc,
                catalog_index=index,
                catalog_sha256=sha,
                profile_resolution=resolution,
                installed=load_installed_fixture(installed),
                input_summary={"fixture": True},
            )
            tampered = json.loads(json.dumps(comp))
            tampered["overall"]["status"] = "requires_explicit_consent"
            tampered["overall"]["auto_include_allowed"] = True
            report, rc = run_gate(
                tampered,
                catalog_path=catalog,
                timestamp="2026-12-17T00:00:00Z",
            )
            self.assertEqual(rc, 1)
            self.assertTrue(
                any("auto_include_allowed" in v for v in report["violations"])
            )
            spdx = render_sbom(comp, "spdx-2.3", "2026-12-17T00:00:00Z")
            spdx["packages"].append(
                {
                    "SPDXID": "SPDXRef-Package-extra",
                    "name": "extra",
                    "downloadLocation": "NOASSERTION",
                    "filesAnalyzed": False,
                    "licenseConcluded": "NOASSERTION",
                    "licenseDeclared": "NOASSERTION",
                    "copyrightText": "NOASSERTION",
                }
            )
            self.assertTrue(
                any("no coinciden" in v for v in _sbom_violations(comp, "spdx-2.3", spdx))
            )

    def test_real_catalog_strict_gate_open_and_allow_open_consistent(self):
        with tempfile.TemporaryDirectory(prefix="license-gate-real-") as tmp:
            tmp = Path(tmp)
            args = [
                "gate",
                "--profile", "base",
                "--installed-file", str(EXAMPLE_FIXTURE),
                "--timestamp", "2026-12-17T00:00:00Z",
            ]
            strict_out = tmp / "strict.json"
            proc = run_cli(*args, "--output", str(strict_out))
            strict = json.loads(strict_out.read_text(encoding="utf-8"))
            l14 = strict["l14"]
            l14_open = (
                l14["catalog_unknown_effective_count"] > 0
                or l14["composition_unknown_count"] > 0
                or strict["composition"]["overall_status"] == "blocked"
            )
            if l14_open:
                self.assertEqual(proc.returncode, 3, proc.stderr)
                self.assertEqual(strict["status"], "blocked_l14")
            else:
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(strict["status"], "passed")
            self.assertEqual(strict["violations"], [])
            audit = audit_catalog(CATALOG_PATH)
            self.assertEqual(
                strict["l14"]["catalog_unknown_effective_count"],
                audit["statistics"]["fail_closed_unknown_count"],
            )

            allow_out = tmp / "allow.json"
            proc = run_cli(*args, "--allow-open-l14", "--output", str(allow_out))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            allow = json.loads(allow_out.read_text(encoding="utf-8"))
            self.assertEqual(allow["violations"], [])
            self.assertIn(allow["status"], ("passed", "passed_with_open_l14"))
            self.assertEqual(
                allow["composition"]["installed_source"],
                f"fixture:{EXAMPLE_FIXTURE}",
            )

    def test_gate_source_epoch_env(self):
        with tempfile.TemporaryDirectory(prefix="license-gate-epoch-") as tmp:
            tmp = Path(tmp)
            catalog, profiles, installed = clean_fixture(tmp)
            env = dict(os.environ)
            env["SOURCE_DATE_EPOCH"] = "0"
            out = tmp / "gate.json"
            proc = run_cli(
                "gate",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles),
                "--profile", "base",
                "--installed-file", str(installed),
                "--output", str(out),
                env=env,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["timestamp"], "1970-01-01T00:00:00Z")


if __name__ == "__main__":
    unittest.main()
