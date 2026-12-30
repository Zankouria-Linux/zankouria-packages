#!/usr/bin/env python3
"""Pruebas offline de license-audit y SBOM experimental (Agente 10).

Ejecutan la herramienta real sobre el catálogo actual y sobre fixtures
temporales; no usan red ni requieren pacman.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
TOOL_DIR = ROOT / "packages" / "tools" / "license-audit"
CLI = TOOL_DIR / "license-audit"
CATALOG_PATH = ROOT / "profiles" / "catalog" / "verified-packages.yaml"
EXAMPLE_FIXTURE = TOOL_DIR / "fixtures" / "installed-example.json"

sys.path.insert(0, str(TOOL_DIR))

from license_audit.catalog import (  # noqa: E402
    CatalogError,
    audit_catalog,
    load_catalog,
)
from license_audit.classify import classify_license_raw, join_classes  # noqa: E402
from license_audit.composition import CompositionError, build_composition  # noqa: E402
from license_audit.installed import (  # noqa: E402
    InstalledError,
    load_installed_fixture,
    parse_pacman_q,
    parse_pacman_qi,
)
from license_audit.profiles import ProfileError, discover_profiles, resolve_profiles  # noqa: E402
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


def make_catalog(tmp: Path, packages: list[dict]) -> Path:
    doc = {
        "schema_version": "1.0",
        "checked_at": "2026-12-17",
        "sources": [
            {
                "name": "fixture offline",
                "url": "https://example.invalid/catalog",
                "accessed": "2026-12-17",
            }
        ],
        "packages": packages,
    }
    return write_yaml(tmp / "catalog.yaml", doc)


def cat_pkg(
    name: str,
    license_class: str = "FOSS",
    license_raw=None,
    source: str = "extra",
    version: str = "1.0-1",
    dependencies: list[str] | None = None,
) -> dict:
    entry = {
        "name": name,
        "source": source,
        "license_class": license_class,
        "license_raw": ["MIT"] if license_raw is None else license_raw,
        "version_checked": version,
        "checked_at": "2026-12-17",
        "url": f"https://example.invalid/{name}",
        "installed_size_bytes": 1,
        "notes": "fixture sintético",
    }
    if dependencies is not None:
        entry["dependencies"] = dependencies
    return entry


def write_profile(
    root: Path,
    pid: str,
    packages: list[dict],
    depends_on: list[str] | None = None,
    default_enabled: bool = False,
) -> None:
    doc = {
        "schema_version": "1.0",
        "id": pid,
        "name": pid.title(),
        "description": "perfil fixture",
        "kind": "base" if pid == "base" else "development",
        "default_enabled": default_enabled,
        "depends_on": depends_on or [],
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


def prof_pkg(
    name: str,
    license_class: str = "FOSS",
    source: str = "extra",
    dependencies: list[str] | None = None,
    role: str = "required",
) -> dict:
    return {
        "name": name,
        "source": source,
        "license_class": license_class,
        "role": role,
        "dependencies": dependencies or [],
        "hardware_conditions": [],
        "justification": "fixture",
    }


def write_installed(path: Path, packages: list[dict]) -> Path:
    path.write_text(
        json.dumps({"schema_version": "1.0", "packages": packages}, indent=2),
        encoding="utf-8",
    )
    return path


class TestClassification(unittest.TestCase):
    def test_unknown_empty_custom_and_ambiguous_tokens(self):
        for raw in (
            [],
            None,
            [""],
            ["   "],
            ["custom"],
            ["custom:vim"],
            ["LicenseRef-Unknown-Custom"],
            ["LicenseRef-None"],
            ["None"],
            [123],
            ["MIT", "custom"],
            ["MIT", "LicenseRef-Desconocida"],
        ):
            with self.subTest(raw=raw):
                result = classify_license_raw(raw)
                self.assertEqual(result["class"], "Unknown")

    def test_foss_proprietary_mixed_and_expressions(self):
        self.assertEqual(classify_license_raw(["MIT"])["class"], "FOSS")
        self.assertEqual(classify_license_raw(["MIT AND GPL-2.0-only"])["class"], "FOSS")
        self.assertEqual(
            classify_license_raw(["GPL-2.0-only WITH Linux-syscall-note"])["class"], "FOSS"
        )
        self.assertEqual(
            classify_license_raw(["LGPL-2.0-or-later WITH Libtool-exception"])["class"], "FOSS"
        )
        self.assertEqual(
            classify_license_raw(["(GPL-2.0-only WITH Linux-syscall-note) AND MIT"])["class"],
            "FOSS",
        )
        self.assertEqual(classify_license_raw(["LicenseRef-NVIDIA-CUDA"])["class"], "Proprietary")
        self.assertEqual(
            classify_license_raw(["LicenseRef-Intel-EULA-Developer-Tools AND LicenseRef-Intel-Simplified"])[
                "class"
            ],
            "Proprietary",
        )
        self.assertEqual(
            classify_license_raw(["MIT", "LicenseRef-NVIDIA-CUDA"])["class"], "Mixed"
        )
        self.assertEqual(classify_license_raw(["LicenseRef-amd-ucode"])["class"], "Proprietary")
        self.assertEqual(
            classify_license_raw(["LicenseRef-Intel-Microcode"])["class"], "Proprietary"
        )
        for raw in ("LicenseRef-amd-ucode-extra", "LicenseRef-Intel-Microcode-extra", "custom"):
            with self.subTest(raw=raw):
                self.assertEqual(classify_license_raw([raw])["class"], "Unknown")

    def test_join_classes_is_conservative(self):
        self.assertEqual(join_classes("FOSS", "FOSS"), "FOSS")
        self.assertEqual(join_classes("FOSS", "Mixed"), "Mixed")
        self.assertEqual(join_classes("Mixed", "Proprietary"), "Proprietary")
        self.assertEqual(join_classes("Proprietary", "Unknown"), "Unknown")
        self.assertEqual(join_classes("FOSS", None), "FOSS")
        self.assertEqual(join_classes(None), "Unknown")

    def test_classification_does_not_use_package_name(self):
        import inspect

        sig = inspect.signature(classify_license_raw)
        self.assertEqual(list(sig.parameters), ["license_raw"])
        self.assertEqual(classify_license_raw([])["class"], "Unknown")
        self.assertEqual(classify_license_raw(["MIT"])["class"], "FOSS")


class TestCatalogAudit(unittest.TestCase):
    def test_real_catalog_audit_statistics_and_matrix(self):
        # El catálogo lo normaliza Agent 10: los conteos esperados se derivan
        # del YAML validado (compatible con main 254 y con M-11 260), nunca de
        # constantes fijas; se verifican invariantes fail-closed.
        with tempfile.TemporaryDirectory(prefix="license-audit-") as tmp:
            out = Path(tmp) / "catalog-audit.json"
            tsv = Path(tmp) / "catalog.tsv"
            proc = run_cli("audit-catalog", "--output", str(out), "--matrix-tsv", str(tsv))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(out.read_text(encoding="utf-8"))
            doc = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
            entries = doc["packages"]
            self.assertEqual(report["catalog"]["package_count"], len(entries))
            self.assertEqual(report["catalog"]["schema_version"], doc["schema_version"])
            self.assertEqual(report["catalog"]["checked_at"], doc.get("checked_at"))
            self.assertEqual(report["catalog"]["sha256"], __import__("hashlib").sha256(
                CATALOG_PATH.read_bytes()
            ).hexdigest())
            stats = report["statistics"]
            rows = {r["name"]: r for r in report["packages"]}
            self.assertEqual(set(rows), {e["name"] for e in entries})
            for key in ("by_catalog_license_class", "by_raw_license_class", "by_effective_license_class"):
                self.assertEqual(set(stats[key]), {"FOSS", "Mixed", "Proprietary", "Unknown"})
                self.assertEqual(sum(stats[key].values()), len(entries))
            expected_catalog = Counter(e.get("license_class") for e in entries)
            self.assertEqual(
                stats["by_catalog_license_class"],
                {c: expected_catalog.get(c, 0) for c in ("FOSS", "Mixed", "Proprietary", "Unknown")},
            )
            expected_sources = Counter(e.get("source") for e in entries)
            self.assertEqual(stats["by_source"], dict(sorted(expected_sources.items())))
            self.assertEqual(
                sorted(stats["unknown_effective_packages"]),
                sorted(r["name"] for r in report["packages"]
                       if r["effective_license_class"] == "Unknown"),
            )
            self.assertEqual(
                sorted(stats["mixed_packages"]),
                sorted(r["name"] for r in report["packages"]
                       if r["catalog_license_class"] == "Mixed"),
            )
            self.assertEqual(
                sorted(stats["proprietary_packages"]),
                sorted(r["name"] for r in report["packages"]
                       if r["catalog_license_class"] == "Proprietary"),
            )
            self.assertEqual(
                stats["fail_closed_unknown_count"],
                stats["by_effective_license_class"]["Unknown"],
            )
            for row in report["packages"]:
                if row["raw_license_class"] == "Unknown" and row["catalog_license_class"] != "Unknown":
                    self.assertEqual(row["effective_license_class"], "Unknown")
                    self.assertIn("FAIL_CLOSED_UNKNOWN", row["anomalies"])
                    self.assertTrue(
                        {"RAW_AMBIGUOUS_TOKEN", "RAW_INVALID_EXPRESSION"}
                        & set(row["anomalies"])
                    )
                if row["effective_license_class"] == "FOSS":
                    self.assertEqual(row["catalog_license_class"], "FOSS")
                    self.assertEqual(row["raw_license_class"], "FOSS")
            for name in ("sudo", "python-pytorch", "cuda", "llama-cpp"):
                self.assertIn(name, rows)
            self.assertEqual(rows["cuda"]["effective_license_class"], "Proprietary")
            self.assertEqual(rows["llama-cpp"]["effective_license_class"], "FOSS")
            self.assertFalse(report["rules"]["catalog_class_overrides_applied"])
            self.assertIn("normalization", report["rules"])
            self.assertEqual(len(tsv.read_text(encoding="utf-8").splitlines()), len(entries) + 1)

    def test_catalog_audit_is_reproducible_byte_for_byte(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-repro-") as tmp:
            out1 = Path(tmp) / "a.json"
            out2 = Path(tmp) / "b.json"
            self.assertEqual(run_cli("audit-catalog", "--output", str(out1)).returncode, 0)
            self.assertEqual(run_cli("audit-catalog", "--output", str(out2)).returncode, 0)
            self.assertEqual(out1.read_bytes(), out2.read_bytes())

    def test_synthetic_catalog_unknown_and_anomalies(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-syn-") as tmp:
            tmp = Path(tmp)
            cat = make_catalog(
                tmp,
                [
                    cat_pkg("a-unknown-class", "Unknown", ["MIT"]),
                    cat_pkg("b-empty-raw", "FOSS", []),
                    cat_pkg("c-custom", "FOSS", ["custom"]),
                    cat_pkg("d-prop", "Proprietary", ["LicenseRef-NVIDIA-CUDA"]),
                    cat_pkg("e-mixed", "Mixed", ["MIT"]),
                    cat_pkg("f-foss", "FOSS", ["MIT"]),
                    cat_pkg("g-raw-prop-class-foss", "FOSS", ["LicenseRef-NVIDIA-CUDA"]),
                ],
            )
            report = audit_catalog(cat)
            rows = {r["name"]: r for r in report["packages"]}
            self.assertEqual(rows["a-unknown-class"]["effective_license_class"], "Unknown")
            self.assertIn("CATALOG_LICENSE_CLASS_UNKNOWN", rows["a-unknown-class"]["anomalies"])
            self.assertEqual(rows["b-empty-raw"]["raw_license_class"], "Unknown")
            self.assertEqual(rows["b-empty-raw"]["effective_license_class"], "Unknown")
            self.assertIn("RAW_EMPTY", rows["b-empty-raw"]["anomalies"])
            self.assertEqual(rows["c-custom"]["effective_license_class"], "Unknown")
            self.assertIn("RAW_AMBIGUOUS_TOKEN", rows["c-custom"]["anomalies"])
            self.assertEqual(rows["d-prop"]["effective_license_class"], "Proprietary")
            self.assertEqual(rows["d-prop"]["anomalies"], [])
            self.assertEqual(rows["e-mixed"]["effective_license_class"], "Mixed")
            self.assertIn(
                "MIXED_CLOSURE_NOT_DERIVABLE_FROM_RAW", rows["e-mixed"]["anomalies"]
            )
            self.assertEqual(rows["f-foss"]["effective_license_class"], "FOSS")
            self.assertEqual(rows["g-raw-prop-class-foss"]["effective_license_class"], "Unknown")
            self.assertIn(
                "RAW_NON_FOSS_CATALOG_DECLARED_FOSS", rows["g-raw-prop-class-foss"]["anomalies"]
            )
            # No se sobrescribe la clasificación declarada del catálogo en las filas.
            self.assertEqual(rows["c-custom"]["catalog_license_class"], "FOSS")
            self.assertEqual(report["statistics"]["fail_closed_unknown_count"], 4)

    def test_missing_and_corrupt_catalog_fail_closed(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-bad-") as tmp:
            tmp = Path(tmp)
            missing = tmp / "missing.yaml"
            proc = run_cli("audit-catalog", "--catalog", str(missing))
            self.assertEqual(proc.returncode, 1)
            self.assertIn("CATALOG_MISSING", proc.stderr)

            bad_yaml = tmp / "bad.yaml"
            bad_yaml.write_text("packages: [unterminated\n", encoding="utf-8")
            with self.assertRaises(CatalogError) as ctx:
                audit_catalog(bad_yaml)
            self.assertEqual(ctx.exception.code, "CATALOG_INVALID_YAML")

            cases = [
                ("root-list.yaml", ["not", "dict"], "CATALOG_INVALID_STRUCTURE"),
                ("bad-schema.yaml", {"schema_version": "2.0", "packages": [cat_pkg("x")]},
                 "CATALOG_UNSUPPORTED_SCHEMA"),
                ("no-packages.yaml", {"schema_version": "1.0"}, "CATALOG_INVALID_STRUCTURE"),
                ("empty-packages.yaml", {"schema_version": "1.0", "packages": []},
                 "CATALOG_INVALID_STRUCTURE"),
                ("dup.yaml", {"schema_version": "1.0", "packages": [cat_pkg("x"), cat_pkg("x")]},
                 "CATALOG_DUPLICATE_PACKAGE"),
                ("bad-entry.yaml", {"schema_version": "1.0", "packages": ["x"]},
                 "CATALOG_INVALID_ENTRY"),
                ("bad-source.yaml", {"schema_version": "1.0",
                                     "packages": [cat_pkg("x", source="AUR revisado")]},
                 "CATALOG_INVALID_SOURCE"),
            ]
            for filename, doc, code in cases:
                path = write_yaml(tmp / filename, doc)
                with self.subTest(case=filename):
                    with self.assertRaises(CatalogError) as ctx:
                        audit_catalog(path)
                    self.assertEqual(ctx.exception.code, code)


class TestInstalledAndProfiles(unittest.TestCase):
    def test_pacman_q_parsing(self):
        pkgs = parse_pacman_q("base 3-3\nsudo 1.9.17.p2-7\n")
        self.assertEqual([p["name"] for p in pkgs], ["base", "sudo"])
        self.assertEqual(pkgs[1]["version"], "1.9.17.p2-7")
        with self.assertRaises(InstalledError):
            parse_pacman_q("linea-sin-version\n")
        with self.assertRaises(InstalledError):
            parse_pacman_q("base 3-3\nbase 3-4\n")

    def test_pacman_qi_parsing_dependencies(self):
        text = (
            "Name            : base\n"
            "Version         : 3-3\n"
            "Depends On      : glibc>=2.40  bash  libfoo.so=1-64  None\n"
            "\n"
            "Name            : sudo\n"
            "Version         : 1.9.17.p2-7\n"
            "Depends On      : None\n"
        )
        parsed = parse_pacman_qi(text)
        self.assertEqual(parsed["base"]["depends"], ["bash", "glibc", "libfoo.so"])
        self.assertEqual(parsed["sudo"]["depends"], [])

    def test_installed_fixture_validation(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-fixture-") as tmp:
            tmp = Path(tmp)
            for content, code in (
                ("{no json", "INSTALLED_INVALID_JSON"),
                ("{}", "INSTALLED_INVALID_STRUCTURE"),
                ('{"packages": [{"name": "x"}, {"name": "x"}]}', "INSTALLED_DUPLICATE_PACKAGE"),
                ('{"packages": [{"name": "x", "hashes": [{"algorithm": "sha256"}]}]}',
                 "INSTALLED_INVALID_HASHES"),
                ('{"packages": [{"name": "x", "license_raw": ["MIT", 123]}]}',
                 "INSTALLED_INVALID_ENTRY"),
            ):
                path = tmp / "fixture.json"
                path.write_text(content, encoding="utf-8")
                with self.subTest(content=content):
                    with self.assertRaises(InstalledError) as ctx:
                        load_installed_fixture(path)
                    self.assertEqual(ctx.exception.code, code)
            with self.assertRaises(InstalledError):
                load_installed_fixture(tmp / "missing.json")

    def test_example_fixture_parses(self):
        packages = load_installed_fixture(EXAMPLE_FIXTURE)
        self.assertEqual(
            {p["name"] for p in packages},
            {"base", "sudo", "python-pytorch", "intel-oneapi-mkl", "python", "mesa",
             "steam", "local-example-tool"},
        )
        local = next(p for p in packages if p["name"] == "local-example-tool")
        self.assertEqual(local["hashes"][0]["algorithm"], "sha256")

    def test_profiles_resolution_fail_closed(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-prof-") as tmp:
            root = Path(tmp) / "profiles"
            write_profile(root, "base", [prof_pkg("base", source="core")], default_enabled=True)
            write_profile(root, "demo", [prof_pkg("app")], depends_on=["base"])
            profiles = discover_profiles(root)
            res, _ = resolve_profiles(profiles, ["demo"])
            self.assertEqual(res["profiles"], ["base", "demo"])
            self.assertIn("base", res["declared_packages"])
            self.assertIn("app", res["declared_packages"])
            with self.assertRaises(ProfileError) as ctx:
                resolve_profiles(profiles, ["unknown"])
            self.assertEqual(ctx.exception.code, "UNKNOWN_PROFILE")
            # Ciclo de dependencias.
            write_profile(root, "loop-a", [prof_pkg("x")], depends_on=["loop-b"])
            write_profile(root, "loop-b", [prof_pkg("y")], depends_on=["loop-a"])
            profiles = discover_profiles(root)
            with self.assertRaises(ProfileError) as ctx:
                resolve_profiles(profiles, ["loop-a"])
            self.assertEqual(ctx.exception.code, "PROFILE_DEPENDENCY_CYCLE")
            # Base ausente.
            only = Path(tmp) / "only"
            write_profile(only, "demo", [prof_pkg("app")])
            with self.assertRaises(ProfileError) as ctx:
                resolve_profiles(discover_profiles(only), ["demo"])
            self.assertEqual(ctx.exception.code, "PROFILE_BASE_MISSING")


class TestComposition(unittest.TestCase):
    def _fixture(self, tmp: Path, *, unknown_variant: bool = False):
        catalog = make_catalog(
            tmp,
            [
                cat_pkg("base-pkg"),
                cat_pkg("app"),
                cat_pkg("mixed-mid", "Mixed", ["MIT"], dependencies=["prop-leaf"]),
                cat_pkg("prop-leaf", "Proprietary", ["LicenseRef-NVIDIA-CUDA"]),
                cat_pkg("declared-only"),
                cat_pkg("custom-raw", "FOSS", ["custom"]),
                cat_pkg("unknown-class", "Unknown", ["MIT"]),
            ],
        )
        profiles_root = tmp / "profiles"
        write_profile(
            profiles_root,
            "base",
            [prof_pkg("base-pkg")],
            default_enabled=True,
        )
        packages = [prof_pkg("app", dependencies=["mixed-mid"]), prof_pkg("declared-only")]
        if unknown_variant:
            packages.append(prof_pkg("custom-raw"))
            packages.append(prof_pkg("unknown-class", license_class="Unknown"))
            packages.append(prof_pkg("not-in-catalog"))
        write_profile(profiles_root, "demo", packages, depends_on=["base"])
        installed = write_installed(
            tmp / "installed.json",
            [
                {"name": "base-pkg", "version": "1.0-1", "source": "extra"},
                {"name": "app", "version": "1.0-1", "source": "extra", "depends": ["mixed-mid"]},
                {
                    "name": "installed-only",
                    "version": "2.0-1",
                    "source": "local",
                    "license_raw": ["MIT"],
                    "hashes": [
                        {
                            "algorithm": "sha256",
                            "value": "aa" * 32,
                        }
                    ],
                },
            ],
        )
        return catalog, profiles_root, installed

    def test_mixed_and_proprietary_dependencies_propagate(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-comp-") as tmp:
            tmp = Path(tmp)
            catalog, profiles_root, installed = self._fixture(tmp)
            out = tmp / "composition.json"
            proc = run_cli(
                "composition",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles_root),
                "--profile", "demo",
                "--installed-file", str(installed),
                "--output", str(out),
            )
            # installed-only no catalogado => Unknown => bloqueo fail-closed (rc 3).
            self.assertEqual(proc.returncode, 3, proc.stderr)
            report = json.loads(out.read_text(encoding="utf-8"))
            comps = {c["name"]: c for c in report["components"]}
            self.assertEqual(comps["mixed-mid"]["effective_license_class"], "Mixed")
            self.assertEqual(comps["mixed-mid"]["closure_license_class"], "Proprietary")
            self.assertEqual(comps["prop-leaf"]["effective_license_class"], "Proprietary")
            self.assertEqual(comps["prop-leaf"]["presence"], "transitive")
            self.assertEqual(comps["app"]["effective_license_class"], "FOSS")
            self.assertEqual(comps["app"]["transitive_license_class"], "Proprietary")
            self.assertEqual(comps["app"]["closure_license_class"], "Proprietary")
            self.assertIn("mixed-mid", comps["app"]["transitive_dependencies"])
            self.assertIn("prop-leaf", comps["app"]["transitive_dependencies"])
            self.assertEqual(comps["declared-only"]["presence"], "declared")
            self.assertEqual(comps["base-pkg"]["presence"], "installed+declared")
            self.assertEqual(comps["installed-only"]["presence"], "installed")
            self.assertEqual(comps["installed-only"]["catalog_status"], "not_in_catalog")
            self.assertEqual(comps["installed-only"]["effective_license_class"], "Unknown")
            self.assertEqual(comps["installed-only"]["hashes"][0]["algorithm"], "sha256")
            self.assertIn("installed-only", report["statistics"]["installed_not_declared"])
            self.assertTrue(report["overall"]["requires_explicit_consent"])
            self.assertFalse(report["overall"]["auto_include_allowed"])
            self.assertEqual(report["overall"]["status"], "blocked")
            blocker_codes = {(b["package"], b["code"]) for b in report["overall"]["blockers"]}
            self.assertIn(("installed-only", "PACKAGE_NOT_IN_CATALOG"), blocker_codes)
            self.assertIn(("installed-only", "LICENSE_UNKNOWN_FAIL_CLOSED"), blocker_codes)

    def test_clean_foss_composition_allowed(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-clean-") as tmp:
            tmp = Path(tmp)
            catalog = make_catalog(tmp, [cat_pkg("base-pkg"), cat_pkg("declared-only")])
            profiles_root = tmp / "profiles"
            write_profile(profiles_root, "base", [prof_pkg("base-pkg")], default_enabled=True)
            write_profile(
                profiles_root, "safe", [prof_pkg("declared-only")], depends_on=["base"]
            )
            installed = write_installed(
                tmp / "installed.json",
                [
                    {"name": "base-pkg", "version": "1.0-1"},
                ],
            )
            out = tmp / "composition.json"
            proc = run_cli(
                "composition",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles_root),
                "--profile", "safe",
                "--installed-file", str(installed),
                "--output", str(out),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["overall"]["status"], "allowed_foss")
            self.assertTrue(report["overall"]["auto_include_allowed"])
            self.assertFalse(report["overall"]["requires_explicit_consent"])
            self.assertEqual(report["overall"]["overall_license_class"], "FOSS")
            self.assertEqual(report["overall"]["blockers"], [])

    def test_clean_mixed_proprietary_requires_consent_not_foss_only(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-consent-") as tmp:
            tmp = Path(tmp)
            catalog = make_catalog(
                tmp,
                [
                    cat_pkg("base-pkg"),
                    cat_pkg("mixed-mid", "Mixed", ["MIT"]),
                    cat_pkg("prop-leaf", "Proprietary", ["LicenseRef-NVIDIA-CUDA"]),
                ],
            )
            profiles_root = tmp / "profiles"
            write_profile(profiles_root, "base", [prof_pkg("base-pkg")], default_enabled=True)
            write_profile(
                profiles_root,
                "demo",
                [prof_pkg("mixed-mid", license_class="Mixed")],
                depends_on=["base"],
            )
            installed = write_installed(
                tmp / "installed.json",
                [{"name": "base-pkg", "version": "1.0-1"}],
            )
            out = tmp / "composition.json"
            proc = run_cli(
                "composition",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles_root),
                "--profile", "demo",
                "--installed-file", str(installed),
                "--output", str(out),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["overall"]["status"], "requires_explicit_consent")
            self.assertFalse(report["overall"]["auto_include_allowed"])
            self.assertFalse(report["overall"]["foss_only_compatible"])
            self.assertTrue(report["overall"]["requires_explicit_consent"])
            self.assertEqual(report["overall"]["overall_license_class"], "Mixed")
            self.assertEqual(report["statistics"]["mixed_components"], ["mixed-mid"])
            # prop-leaf no tiene aristas que lo referencien: no debe aparecer.
            self.assertNotIn("prop-leaf", {c["name"] for c in report["components"]})

    def test_unknown_cases_never_default_to_foss(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-unknown-") as tmp:
            tmp = Path(tmp)
            catalog, profiles_root, installed = self._fixture(tmp, unknown_variant=True)
            out = tmp / "composition.json"
            proc = run_cli(
                "composition",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles_root),
                "--profile", "demo",
                "--installed-file", str(installed),
                "--output", str(out),
            )
            self.assertEqual(proc.returncode, 3)
            report = json.loads(out.read_text(encoding="utf-8"))
            comps = {c["name"]: c for c in report["components"]}
            for name in ("custom-raw", "unknown-class", "not-in-catalog", "installed-only"):
                with self.subTest(name=name):
                    self.assertEqual(comps[name]["effective_license_class"], "Unknown")
                    self.assertEqual(comps[name]["closure_license_class"], "Unknown")
                    self.assertIn(
                        "LICENSE_UNKNOWN_FAIL_CLOSED",
                        {
                            b["code"]
                            for b in report["overall"]["blockers"]
                            if b["package"] == name
                        },
                    )
            self.assertEqual(comps["custom-raw"]["catalog_license_class"], "FOSS")
            self.assertEqual(comps["custom-raw"]["raw_license_class"], "Unknown")
            self.assertFalse(report["overall"]["auto_include_allowed"])
            self.assertFalse(report["overall"]["foss_only_compatible"])
            self.assertIn("custom-raw", report["statistics"]["unknown_components"])
            self.assertIn("not-in-catalog", report["statistics"]["unknown_components"])

    def test_unresolved_transitive_dependency_is_unknown_blocker(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-unresolved-") as tmp:
            tmp = Path(tmp)
            catalog = make_catalog(tmp, [cat_pkg("base-pkg"), cat_pkg("app")])
            profiles_root = tmp / "profiles"
            write_profile(profiles_root, "base", [prof_pkg("base-pkg")], default_enabled=True)
            write_profile(
                profiles_root,
                "demo",
                [prof_pkg("app", dependencies=["missing-dep"])],
                depends_on=["base"],
            )
            installed = write_installed(
                tmp / "installed.json", [{"name": "app", "version": "1.0-1"}]
            )
            out = tmp / "composition.json"
            proc = run_cli(
                "composition",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles_root),
                "--profile", "demo",
                "--installed-file", str(installed),
                "--output", str(out),
            )
            self.assertEqual(proc.returncode, 3)
            report = json.loads(out.read_text(encoding="utf-8"))
            comps = {c["name"]: c for c in report["components"]}
            self.assertEqual(comps["app"]["effective_license_class"], "FOSS")
            self.assertEqual(comps["app"]["closure_license_class"], "Unknown")
            self.assertEqual(comps["missing-dep"]["catalog_status"], "unresolved")
            self.assertEqual(comps["missing-dep"]["effective_license_class"], "Unknown")
            self.assertEqual(comps["missing-dep"]["presence"], "transitive-unresolved")
            self.assertIn("UNRESOLVED_DEPENDENCY", comps["missing-dep"]["anomalies"])
            self.assertFalse(report["overall"]["auto_include_allowed"])

    def test_installed_dependency_on_mixed_package(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-instmixed-") as tmp:
            tmp = Path(tmp)
            catalog = make_catalog(
                tmp,
                [cat_pkg("base-pkg"), cat_pkg("mixed-pkg", "Mixed", ["MIT"])],
            )
            profiles_root = tmp / "profiles"
            write_profile(profiles_root, "base", [prof_pkg("base-pkg")], default_enabled=True)
            installed = write_installed(
                tmp / "installed.json",
                [
                    {"name": "base-pkg", "version": "1.0-1", "depends": ["mixed-pkg"]},
                    {"name": "mixed-pkg", "version": "1.0-1"},
                ],
            )
            out = tmp / "composition.json"
            proc = run_cli(
                "composition",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles_root),
                "--profile", "base",
                "--installed-file", str(installed),
                "--output", str(out),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            report = json.loads(out.read_text(encoding="utf-8"))
            comps = {c["name"]: c for c in report["components"]}
            self.assertEqual(comps["base-pkg"]["effective_license_class"], "FOSS")
            self.assertEqual(comps["base-pkg"]["closure_license_class"], "Mixed")
            self.assertEqual(report["overall"]["status"], "requires_explicit_consent")
            self.assertEqual(report["overall"]["overall_license_class"], "Mixed")

    def test_extra_catalog_dependencies_and_non_catalog_entry_unknown(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-extra-") as tmp:
            tmp = Path(tmp)
            catalog = make_catalog(
                tmp,
                [
                    cat_pkg("base-pkg"),
                    cat_pkg("mid", "Mixed", ["MIT"]),
                    cat_pkg("leaf", "Proprietary", ["LicenseRef-NVIDIA-CUDA"]),
                ],
            )
            profiles_root = tmp / "profiles"
            write_profile(profiles_root, "base", [prof_pkg("base-pkg")], default_enabled=True)
            write_profile(
                profiles_root,
                "demo",
                [prof_pkg("extra-only")],
                depends_on=["base"],
            )
            extra = write_yaml(
                tmp / "extra-catalog.yaml",
                {
                    "schema_version": "1.0",
                    "packages": [
                        {"name": "mid", "dependencies": ["leaf"]},
                        {
                            "name": "extra-only",
                            "source": "extra",
                            "license_class": "FOSS",
                            "license_raw": ["MIT"],
                            "dependencies": [],
                        },
                    ],
                },
            )
            installed = write_installed(
                tmp / "installed.json",
                [
                    {"name": "base-pkg", "version": "1.0-1", "depends": ["mid"]},
                    {"name": "mid", "version": "1.0-1"},
                ],
            )
            out = tmp / "composition.json"
            proc = run_cli(
                "composition",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles_root),
                "--profile", "demo",
                "--installed-file", str(installed),
                "--extra-catalog", str(extra),
                "--output", str(out),
            )
            self.assertEqual(proc.returncode, 3)
            report = json.loads(out.read_text(encoding="utf-8"))
            comps = {c["name"]: c for c in report["components"]}
            self.assertEqual(comps["base-pkg"]["dependencies"], ["mid"])
            self.assertEqual(comps["mid"]["dependencies"], ["leaf"])
            self.assertIn("extra-catalog", comps["mid"]["dependency_provenance"]["leaf"])
            self.assertEqual(comps["base-pkg"]["closure_license_class"], "Proprietary")
            self.assertEqual(comps["extra-only"]["catalog_status"], "not_in_catalog")
            self.assertEqual(comps["extra-only"]["effective_license_class"], "Unknown")
            self.assertIn("extra-catalog", comps["extra-only"]["provenance"])
            self.assertEqual(report["inputs"]["extra_catalogs"][0]["path"], str(extra))
            self.assertEqual(len(report["inputs"]["extra_catalogs"][0]["sha256"]), 64)

    def test_profile_metadata_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-mismatch-") as tmp:
            tmp = Path(tmp)
            catalog = make_catalog(tmp, [cat_pkg("base-pkg")])
            profiles_root = tmp / "profiles"
            write_profile(
                profiles_root,
                "base",
                [prof_pkg("base-pkg", license_class="Mixed")],
                default_enabled=True,
            )
            installed = write_installed(
                tmp / "installed.json", [{"name": "base-pkg", "version": "1.0-1"}]
            )
            out = tmp / "composition.json"
            proc = run_cli(
                "composition",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles_root),
                "--profile", "base",
                "--installed-file", str(installed),
                "--output", str(out),
            )
            self.assertEqual(proc.returncode, 3)
            report = json.loads(out.read_text(encoding="utf-8"))
            comp = report["components"][0]
            self.assertIn("PROFILE_METADATA_MISMATCH", comp["anomalies"])
            self.assertEqual(comp["effective_license_class"], "Unknown")
            codes = {(b["package"], b["code"]) for b in report["overall"]["blockers"]}
            self.assertIn(("base-pkg", "PROFILE_METADATA_MISMATCH"), codes)
            self.assertFalse(report["overall"]["auto_include_allowed"])

    def test_real_catalog_base_with_example_fixture(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-real-") as tmp:
            out = Path(tmp) / "composition.json"
            proc = run_cli(
                "composition",
                "--profile", "base",
                "--installed-file", str(EXAMPLE_FIXTURE),
                "--output", str(out),
            )
            self.assertEqual(proc.returncode, 3, proc.stderr)
            report = json.loads(out.read_text(encoding="utf-8"))
            entries = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))["packages"]
            self.assertEqual(report["catalog"]["package_count"], len(entries))
            comps = {c["name"]: c for c in report["components"]}
            self.assertEqual(comps["local-example-tool"]["effective_license_class"], "Unknown")
            self.assertEqual(comps["local-example-tool"]["catalog_status"], "not_in_catalog")
            self.assertIn("local-example-tool", report["statistics"]["installed_not_declared"])
            self.assertFalse(report["overall"]["auto_include_allowed"])
            blockers = {(b["package"], b["code"]) for b in report["overall"]["blockers"]}
            for name, comp in comps.items():
                if comp["raw_license_class"] == "Unknown" and comp["catalog_license_class"] != "Unknown":
                    self.assertEqual(comp["effective_license_class"], "Unknown")
                    self.assertIn((name, "LICENSE_UNKNOWN_FAIL_CLOSED"), blockers)
                if comp["effective_license_class"] == "FOSS":
                    self.assertEqual(comp["raw_license_class"], "FOSS")
                    self.assertEqual(comp["catalog_license_class"], "FOSS")
            for name in ("sudo", "python-pytorch", "intel-oneapi-mkl", "steam"):
                self.assertIn(name, comps)
            if comps["sudo"]["raw_license_class"] == "Unknown":
                self.assertEqual(comps["sudo"]["effective_license_class"], "Unknown")
                self.assertIn(
                    ("sudo", "LICENSE_UNKNOWN_FAIL_CLOSED"),
                    blockers,
                )
            for name in ("intel-ucode", "amd-ucode"):
                self.assertIn(name, comps)
                self.assertEqual(comps[name]["catalog_license_class"], "Proprietary")
                self.assertNotEqual(comps[name]["effective_license_class"], "FOSS")
                if comps[name]["effective_license_class"] == "Unknown":
                    self.assertIn((name, "LICENSE_UNKNOWN_FAIL_CLOSED"), blockers)

    def test_empty_composition_fails(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-empty-") as tmp:
            tmp = Path(tmp)
            catalog = make_catalog(tmp, [cat_pkg("base-pkg")])
            doc, index, sha = load_catalog(catalog)
            with self.assertRaises(CompositionError):
                build_composition(
                    catalog_doc=doc, catalog_index=index, catalog_sha256=sha, installed=[],
                    input_summary={},
                )


class TestSBOM(unittest.TestCase):
    def _sbom_fixture(self, tmp: Path):
        catalog = make_catalog(
            tmp,
            [
                cat_pkg("base-pkg"),
                cat_pkg("app"),
                cat_pkg("mixed-mid", "Mixed", ["MIT"], dependencies=["prop-leaf"]),
                cat_pkg("prop-leaf", "Proprietary", ["LicenseRef-NVIDIA-CUDA"]),
                cat_pkg("declared-only"),
                cat_pkg("custom-raw", "FOSS", ["custom"]),
            ],
        )
        profiles_root = tmp / "profiles"
        write_profile(profiles_root, "base", [prof_pkg("base-pkg")], default_enabled=True)
        write_profile(
            profiles_root,
            "demo",
            [
                prof_pkg("app", dependencies=["mixed-mid"]),
                prof_pkg("declared-only"),
                prof_pkg("custom-raw"),
            ],
            depends_on=["base"],
        )
        installed = write_installed(
            tmp / "installed.json",
            [
                {"name": "base-pkg", "version": "1.0-1"},
                {"name": "app", "version": "1.0-1", "depends": ["mixed-mid"]},
                {
                    "name": "installed-only",
                    "version": "2.0-1",
                    "source": "local",
                    "license_raw": ["MIT"],
                    "hashes": [{"algorithm": "sha256", "value": "bb" * 32}],
                },
            ],
        )
        return catalog, profiles_root, installed

    def test_cyclonedx_and_spdx_outputs_validate_and_preserve_real_composition(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-sbom-") as tmp:
            tmp = Path(tmp)
            catalog, profiles_root, installed = self._sbom_fixture(tmp)
            outputs = {}
            for fmt in ("cyclonedx-1.5", "cyclonedx-1.6", "spdx-2.3"):
                out = tmp / f"sbom-{fmt}.json"
                proc = run_cli(
                    "sbom",
                    "--catalog", str(catalog),
                    "--profiles-root", str(profiles_root),
                    "--profile", "demo",
                    "--installed-file", str(installed),
                    "--format", fmt,
                    "--timestamp", "2026-12-17T00:00:00Z",
                    "--output", str(out),
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                doc = json.loads(out.read_text(encoding="utf-8"))
                self.assertTrue(validate_sbom_structure(doc, fmt))
                outputs[fmt] = doc

            cdx = outputs["cyclonedx-1.5"]
            self.assertEqual(cdx["bomFormat"], "CycloneDX")
            self.assertEqual(cdx["specVersion"], "1.5")
            self.assertEqual(outputs["cyclonedx-1.6"]["specVersion"], "1.6")
            by_name = {c["name"]: c for c in cdx["components"]}
            self.assertEqual(
                {c["name"] for c in cdx["components"]},
                {"base-pkg", "app", "mixed-mid", "prop-leaf", "declared-only",
                 "custom-raw", "installed-only"},
            )
            props = lambda comp: {p["name"]: p["value"] for p in comp["properties"]}
            self.assertEqual(props(by_name["base-pkg"])["zankouria:presence"], "installed+declared")
            self.assertEqual(props(by_name["declared-only"])["zankouria:presence"], "declared")
            self.assertEqual(props(by_name["mixed-mid"])["zankouria:presence"], "transitive")
            self.assertEqual(props(by_name["installed-only"])["zankouria:presence"], "installed")
            self.assertEqual(props(by_name["installed-only"])["zankouria:license-class"], "Unknown")
            self.assertEqual(props(by_name["installed-only"])["zankouria:catalog-status"], "not_in_catalog")
            self.assertEqual(props(by_name["custom-raw"])["zankouria:license-class"], "Unknown")
            self.assertEqual(props(by_name["mixed-mid"])["zankouria:license-class"], "Mixed")
            self.assertEqual(props(by_name["prop-leaf"])["zankouria:license-class"], "Proprietary")
            self.assertEqual(props(by_name["app"])["zankouria:closure-license-class"], "Proprietary")
            self.assertEqual(props(by_name["app"])["zankouria:format-status"], "experimental-not-certified")
            self.assertEqual(by_name["installed-only"]["hashes"][0]["alg"], "SHA-256")
            self.assertNotIn("licenses", by_name["installed-only"])
            self.assertNotIn("licenses", by_name["custom-raw"])
            deps = {d["ref"]: d.get("dependsOn", []) for d in cdx["dependencies"]}
            self.assertIn("pkg:mixed-mid", deps["pkg:app"])
            self.assertIn("pkg:prop-leaf", deps["pkg:mixed-mid"])
            self.assertIn("pkg:installed-only", deps["zankouria-composition"])

            spdx = outputs["spdx-2.3"]
            self.assertEqual(spdx["spdxVersion"], "SPDX-2.3")
            spdx_by_name = {p["name"]: p for p in spdx["packages"]}
            self.assertEqual(
                {p["name"] for p in spdx["packages"]},
                {"zankouria-composition", "base-pkg", "app", "mixed-mid", "prop-leaf",
                 "declared-only", "custom-raw", "installed-only"},
            )
            unknown_comment = json.loads(spdx_by_name["custom-raw"]["comment"])
            self.assertEqual(unknown_comment["license_class"], "Unknown")
            self.assertEqual(spdx_by_name["custom-raw"]["licenseConcluded"], "NOASSERTION")
            self.assertEqual(spdx_by_name["installed-only"]["licenseDeclared"], "NOASSERTION")
            installed_comment = json.loads(spdx_by_name["installed-only"]["comment"])
            self.assertEqual(installed_comment["presence"], "installed")
            self.assertEqual(installed_comment["license_class"], "Unknown")
            self.assertEqual(installed_comment["hashes"][0]["algorithm"], "sha256")

    def test_sbom_deterministic_with_fixed_timestamp_and_source_date_epoch(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-sbom-repro-") as tmp:
            tmp = Path(tmp)
            catalog, profiles_root, installed = self._sbom_fixture(tmp)
            args = [
                "sbom",
                "--catalog", str(catalog),
                "--profiles-root", str(profiles_root),
                "--profile", "demo",
                "--installed-file", str(installed),
                "--format", "cyclonedx-1.5",
            ]
            a = tmp / "a.json"
            b = tmp / "b.json"
            self.assertEqual(
                run_cli(*args, "--timestamp", "2026-12-17T00:00:00Z", "--output", str(a)).returncode,
                0,
            )
            self.assertEqual(
                run_cli(*args, "--timestamp", "2026-12-17T00:00:00Z", "--output", str(b)).returncode,
                0,
            )
            self.assertEqual(a.read_bytes(), b.read_bytes())
            import os

            env = dict(os.environ)
            env["SOURCE_DATE_EPOCH"] = "0"
            c = tmp / "c.json"
            proc = run_cli(*args, "--output", str(c), env=env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            doc = json.loads(c.read_text(encoding="utf-8"))
            self.assertEqual(doc["metadata"]["timestamp"], "1970-01-01T00:00:00Z")

    def test_structural_validators_reject_tampered_documents(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-sbom-tamper-") as tmp:
            tmp = Path(tmp)
            catalog, profiles_root, installed = self._sbom_fixture(tmp)
            # Composición por API para evitar dependencia del CLI en este test.
            catalog_doc, index, sha = load_catalog(catalog)
            profiles = discover_profiles(profiles_root)
            resolution, _ = resolve_profiles(profiles, ["demo"])
            comp = build_composition(
                catalog_doc=catalog_doc,
                catalog_index=index,
                catalog_sha256=sha,
                profile_resolution=resolution,
                installed=load_installed_fixture(installed),
                input_summary={"fixture": True},
            )
            cdx = render_sbom(comp, "cyclonedx-1.5", "2026-12-17T00:00:00Z")
            spdx = render_sbom(comp, "spdx-2.3", "2026-12-17T00:00:00Z")

            tampered = json.loads(json.dumps(cdx))
            del tampered["components"][0]["name"]
            with self.assertRaises(SbomValidationError):
                validate_sbom_structure(tampered, "cyclonedx-1.5")
            tampered = json.loads(json.dumps(cdx))
            tampered["dependencies"][0]["dependsOn"].append("pkg:nonexistent")
            with self.assertRaises(SbomValidationError):
                validate_sbom_structure(tampered, "cyclonedx-1.5")
            tampered = json.loads(json.dumps(cdx))
            tampered["components"][1]["bom-ref"] = tampered["components"][0]["bom-ref"]
            with self.assertRaises(SbomValidationError):
                validate_sbom_structure(tampered, "cyclonedx-1.5")
            tampered = json.loads(json.dumps(cdx))
            tampered["specVersion"] = "1.4"
            with self.assertRaises(SbomValidationError):
                validate_sbom_structure(tampered, "cyclonedx-1.5")

            tampered = json.loads(json.dumps(spdx))
            tampered["packages"][1]["SPDXID"] = tampered["packages"][0]["SPDXID"]
            with self.assertRaises(SbomValidationError):
                validate_sbom_structure(tampered, "spdx-2.3")
            tampered = json.loads(json.dumps(spdx))
            tampered["relationships"].append(
                {
                    "spdxElementId": "SPDXRef-Package-x",
                    "relationshipType": "DEPENDS_ON",
                    "relatedSpdxElement": "SPDXRef-Package-nope",
                }
            )
            with self.assertRaises(SbomValidationError):
                validate_sbom_structure(tampered, "spdx-2.3")
            tampered = json.loads(json.dumps(spdx))
            tampered["relationships"] = [
                r for r in tampered["relationships"] if r["relationshipType"] != "DESCRIBES"
            ]
            with self.assertRaises(SbomValidationError):
                validate_sbom_structure(tampered, "spdx-2.3")


class TestCLIErrors(unittest.TestCase):
    def test_help_and_version(self):
        proc = run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        for sub in ("audit-catalog", "composition", "sbom"):
            self.assertIn(sub, proc.stdout)
        proc = run_cli("--version")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("license-audit", proc.stdout)

    def test_invalid_inputs_return_nonzero(self):
        with tempfile.TemporaryDirectory(prefix="license-audit-cli-") as tmp:
            tmp = Path(tmp)
            proc = run_cli("composition", "--catalog", str(tmp / "missing.yaml"))
            self.assertEqual(proc.returncode, 1)
            self.assertIn("CATALOG_MISSING", proc.stderr)
            catalog = make_catalog(tmp, [cat_pkg("base-pkg")])
            proc = run_cli(
                "composition",
                "--catalog", str(catalog),
                "--profiles-root", str(tmp / "profiles"),
                "--profile", "demo",
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("PROFILES_ROOT_MISSING", proc.stderr)
            proc = run_cli(
                "sbom",
                "--catalog", str(catalog),
                "--installed-file", str(tmp / "missing.json"),
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("INSTALLED_MISSING", proc.stderr)
            proc = run_cli(
                "sbom",
                "--catalog", str(catalog),
                "--installed-file", str(EXAMPLE_FIXTURE),
                "--timestamp", "not-a-timestamp",
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("timestamp", proc.stderr)


if __name__ == "__main__":
    unittest.main()
