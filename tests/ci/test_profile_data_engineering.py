#!/usr/bin/env python3
"""Contract and self-contained checks for the data-engineering profile."""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIR = ROOT / "profiles" / "data-engineering"
PROFILE = PROFILE_DIR / "profile.yaml"
CATALOG = PROFILE_DIR / "catalog.yaml"
SUBPROFILES = PROFILE_DIR / "subprofiles.yaml"
README = PROFILE_DIR / "README.md"
COMPATIBILITY = PROFILE_DIR / "COMPATIBILITY.md"
LICENSES = PROFILE_DIR / "LICENSES.md"
CENTRAL_VALIDATOR = ROOT / "profiles" / "validate_profiles.py"
CENTRAL_CATALOG = ROOT / "profiles" / "catalog" / "verified-packages.yaml"

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PKG_RE = re.compile(r"^[a-z0-9][a-z0-9@._+-]*$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")

PROFILE_FIELDS = {
    "schema_version", "id", "name", "description", "kind", "default_enabled",
    "depends_on", "conflicts_with", "packages", "hardware_requirements",
    "warnings", "documentation",
}
PACKAGE_FIELDS = {
    "name", "source", "license_class", "role", "dependencies",
    "hardware_conditions", "justification",
}
HW_FIELDS = {
    "architectures", "min_ram_gb", "min_disk_gb", "requires_gpu",
    "gpu_vendors", "notes",
}
SOURCES = {"core", "extra", "multilib", "zankouria", "AUR revisado", "upstream"}
LICENSE_CLASSES = {"FOSS", "Mixed", "Proprietary", "Unknown"}
ROLES = {"required", "recommended", "optional"}
STATUSES = {
    "official_available", "official_pending_catalog", "upstream_available",
    "aur_proposal", "incompatible",
}
CENTRAL_STATUSES = {
    "included", "expected", "pending_request", "not_admissible", "excluded",
}
SUBPROFILE_IDS = {
    "data-science", "data-engineering-core", "sql-analytics",
    "jvm-runtime", "distributed-processing", "streaming",
    "data-observability",
}
GPU_PACKAGE_RE = re.compile(
    r"^(nvidia|lib32-nvidia|cuda|cudnn|nccl|cudss|cutensor|tensorrt|opencl-nvidia|"
    r"rocm-|hip-|rocminfo|amdsmi|hsa-rocr|comgr|miopen|rocblas|rocfft|rocsolver|"
    r"rocsparse|roctracer|rocprofiler|intel-compute-runtime|intel-oneapi|"
    r"level-zero|oneapi|intel-pti|intel-level-zero|intel-opencl)"
)
FORBIDDEN_CLOUD_RE = re.compile(
    r"(snowflake|bigquery|databricks|tableau|powerbi|power-bi|metabase-pro|"
    r"dbeaver-enterprise|confluent-cloud|gx-cloud|datagrip|navicat|tableplus)"
)


def load_yaml(path):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise AssertionError(f"{path} no es un documento YAML mapping")
    return data


def check_hw(test, hw):
    test.assertEqual(set(hw), HW_FIELDS)
    test.assertIsInstance(hw["architectures"], list)
    test.assertTrue(hw["architectures"])
    test.assertEqual(len(hw["architectures"]), len(set(hw["architectures"])))
    for arch in hw["architectures"]:
        test.assertRegex(arch, r"^[a-z0-9_]+$")
    for key in ("min_ram_gb", "min_disk_gb"):
        test.assertIsInstance(hw[key], (int, float))
        test.assertNotIsInstance(hw[key], bool)
        test.assertGreaterEqual(hw[key], 0)
    test.assertIsInstance(hw["requires_gpu"], bool)
    test.assertIsInstance(hw["gpu_vendors"], list)
    test.assertEqual(len(hw["gpu_vendors"]), len(set(hw["gpu_vendors"])))
    for vendor in hw["gpu_vendors"]:
        test.assertIn(vendor, {"amd", "intel", "nvidia"})
    if hw["requires_gpu"]:
        test.assertTrue(hw["gpu_vendors"])
    else:
        test.assertEqual(hw["gpu_vendors"], [])
    test.assertIsInstance(hw["notes"], list)
    for note in hw["notes"]:
        test.assertIsInstance(note, str)
        test.assertTrue(note.strip())


def check_docs(test, docs):
    test.assertIsInstance(docs, list)
    test.assertTrue(docs)
    for doc in docs:
        test.assertIsInstance(doc, str)
        test.assertTrue(doc.strip())
        if doc.startswith("https://"):
            continue
        test.assertFalse(doc.startswith("/"), doc)
        test.assertNotIn("..", Path(doc).parts, doc)
        test.assertTrue((ROOT / doc).exists(), f"documentación inexistente: {doc}")


class DataEngineeringProfileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = load_yaml(PROFILE)
        cls.catalog = load_yaml(CATALOG)
        cls.subprofiles = load_yaml(SUBPROFILES)
        cls.catalog_by_name = {p["name"]: p for p in cls.catalog["packages"]}
        cls.sub_packages = {}
        for sub in cls.subprofiles["subprofiles"]:
            for pkg in sub["packages"]:
                cls.sub_packages[pkg["name"]] = sub["id"]

    def test_profile_fields_exact_and_default_false(self):
        p = self.profile
        self.assertEqual(set(p), PROFILE_FIELDS)
        self.assertNotIn("gpu_addon", p)
        self.assertEqual(p["schema_version"], "1.0")
        self.assertEqual(p["id"], "data-engineering")
        self.assertRegex(p["id"], SLUG_RE)
        self.assertEqual(p["kind"], "data-engineering")
        self.assertIs(p["default_enabled"], False)
        self.assertEqual(p["depends_on"], ["base"])
        self.assertEqual(p["conflicts_with"], [])
        self.assertTrue(isinstance(p["name"], str) and p["name"].strip())
        self.assertTrue(isinstance(p["description"], str) and p["description"].strip())
        self.assertTrue(p["packages"])
        check_hw(self, p["hardware_requirements"])
        self.assertIn("x86_64", p["hardware_requirements"]["architectures"])
        self.assertFalse(p["hardware_requirements"]["requires_gpu"])
        self.assertEqual(p["hardware_requirements"]["gpu_vendors"], [])
        self.assertIsInstance(p["warnings"], list)
        self.assertTrue(p["warnings"])
        for warning in p["warnings"]:
            self.assertIsInstance(warning, str)
            self.assertTrue(warning.strip())
        check_docs(self, p["documentation"])

    def test_profile_packages_foss_verified_no_aur_no_unknown_no_gpu_no_cloud(self):
        seen = set()
        for pkg in self.profile["packages"]:
            self.assertEqual(set(pkg), PACKAGE_FIELDS, pkg.get("name"))
            name = pkg["name"]
            self.assertRegex(name, PKG_RE)
            self.assertNotIn(name, seen, f"duplicado en profile.yaml: {name}")
            seen.add(name)
            self.assertIn(pkg["source"], SOURCES)
            self.assertIn(pkg["license_class"], LICENSE_CLASSES)
            self.assertNotEqual(pkg["license_class"], "Unknown")
            self.assertIn(pkg["role"], ROLES)
            self.assertNotEqual(pkg["source"], "AUR revisado", name)
            if pkg["source"] == "upstream":
                self.assertIn(pkg["role"], {"recommended", "optional"})
            self.assertEqual(pkg["license_class"], "FOSS", name)
            self.assertNotRegex(name, GPU_PACKAGE_RE, name)
            self.assertNotRegex(name, FORBIDDEN_CLOUD_RE, name)
            self.assertIsInstance(pkg["dependencies"], list)
            self.assertEqual(len(pkg["dependencies"]), len(set(pkg["dependencies"])))
            self.assertNotIn(name, pkg["dependencies"])
            for dep in pkg["dependencies"]:
                self.assertRegex(dep, PKG_RE)
            self.assertIsInstance(pkg["hardware_conditions"], list)
            for cond in pkg["hardware_conditions"]:
                self.assertIsInstance(cond, str)
                self.assertTrue(cond.strip())
            self.assertIsInstance(pkg["justification"], str)
            self.assertTrue(pkg["justification"].strip())
            self.assertIn(name, self.catalog_by_name, f"{name} ausente del catálogo propio")
            entry = self.catalog_by_name[name]
            self.assertEqual(entry["source"], pkg["source"], name)
            self.assertEqual(entry["license_class"], pkg["license_class"], name)
            self.assertNotEqual(entry["source"], "AUR revisado", name)

    def test_catalog_well_formed_and_no_unknown(self):
        c = self.catalog
        self.assertEqual(c["schema_version"], "1.0")
        self.assertEqual(c["profile"], "data-engineering")
        self.assertRegex(c["checked_at"], DATE_RE)
        self.assertTrue(c["sources"])
        for source in c["sources"]:
            self.assertTrue(source["name"].strip())
            self.assertRegex(source["url"], r"^https://")
            self.assertRegex(source["checked_at"], DATE_RE)
        names = set()
        for entry in c["packages"]:
            name = entry["name"]
            self.assertRegex(name, PKG_RE)
            self.assertNotIn(name, names, f"duplicado en catalog.yaml: {name}")
            names.add(name)
            self.assertIn(entry["source"], SOURCES)
            self.assertIn(entry["status"], STATUSES)
            self.assertIn(entry["central_catalog_status"], CENTRAL_STATUSES)
            self.assertIn(entry["license_class"], {"FOSS", "Mixed", "Proprietary"})
            self.assertNotEqual(entry["license_class"], "Unknown")
            self.assertIsInstance(entry["license_raw"], list)
            self.assertTrue(entry["license_raw"])
            for lic in entry["license_raw"]:
                self.assertIsInstance(lic, str)
                self.assertTrue(lic.strip())
                self.assertNotIn("unknown", lic.lower())
            self.assertTrue(entry["version_checked"].strip())
            self.assertRegex(entry["checked_at"], DATE_RE)
            self.assertRegex(entry["url"], r"^https://")
            size = entry["installed_size_bytes"]
            self.assertTrue(size is None or (isinstance(size, int) and not isinstance(size, bool) and size >= 0))
            self.assertIsInstance(entry["dependencies"], list)
            self.assertIsInstance(entry["hardware_conditions"], list)
            self.assertIsInstance(entry["compatibility_notes"], str)
            self.assertIsInstance(entry["notes"], str)
            self.assertIsInstance(entry["catalog_only"], bool)
        self.assertTrue(c["excluded_commercial"])
        for excluded in c["excluded_commercial"]:
            self.assertEqual(excluded["license_class"], "Proprietary")
            self.assertTrue(excluded["reason"].strip())
        self.assertTrue(c["not_admissible_aur"])
        self.assertTrue(any(x["name"] == "spark" for x in c["not_admissible_aur"]))

    def test_subprofiles_modular_no_duplicates_dependencies_and_warnings(self):
        sdoc = self.subprofiles
        self.assertEqual(sdoc["schema_version"], "1.0")
        self.assertEqual(sdoc["profile"], "data-engineering")
        self.assertIs(sdoc["default_enabled"], False)
        self.assertEqual(sdoc["depends_on"], ["base"])
        self.assertEqual(sdoc["conflicts_with"], [])
        subs = sdoc["subprofiles"]
        self.assertEqual({s["id"] for s in subs}, SUBPROFILE_IDS)
        ids = [s["id"] for s in subs]
        self.assertEqual(len(ids), len(set(ids)))
        seen_pkg = {}
        for sub in subs:
            self.assertRegex(sub["id"], SLUG_RE)
            self.assertIs(sub["default_enabled"], False, sub["id"])
            self.assertIsInstance(sub["depends_on"], list)
            self.assertIsInstance(sub["conflicts_with"], list)
            for dep in sub["depends_on"]:
                self.assertIn(dep, ids, f"{sub['id']} depende de {dep}")
                self.assertNotEqual(dep, sub["id"])
            for conflict in sub["conflicts_with"]:
                self.assertIn(conflict, ids)
                self.assertNotEqual(conflict, sub["id"])
            self.assertTrue(sub["packages"])
            has_upstream = False
            for pkg in sub["packages"]:
                self.assertEqual(set(pkg), {"name", "role", "dependencies", "hardware_conditions", "justification"})
                name = pkg["name"]
                self.assertNotIn(name, seen_pkg, f"duplicado entre subperfiles: {name} en {seen_pkg.get(name)} y {sub['id']}")
                seen_pkg[name] = sub["id"]
                self.assertIn(name, self.catalog_by_name, f"{name} ausente de catalog.yaml")
                entry = self.catalog_by_name[name]
                self.assertIn(entry["status"], {"official_available", "official_pending_catalog", "upstream_available"}, name)
                self.assertNotIn(entry["status"], {"aur_proposal", "incompatible"}, name)
                self.assertNotEqual(entry["source"], "AUR revisado", name)
                self.assertNotRegex(name, GPU_PACKAGE_RE, name)
                self.assertNotRegex(name, FORBIDDEN_CLOUD_RE, name)
                self.assertIn(pkg["role"], ROLES)
                self.assertIsInstance(pkg["dependencies"], list)
                self.assertEqual(len(pkg["dependencies"]), len(set(pkg["dependencies"])))
                self.assertNotIn(name, pkg["dependencies"])
                self.assertIsInstance(pkg["hardware_conditions"], list)
                self.assertTrue(pkg["justification"].strip())
                if entry["source"] == "upstream":
                    has_upstream = True
                if entry["license_class"] in {"Mixed", "Proprietary"}:
                    has_upstream = True
            check_hw(self, sub["hardware_requirements"])
            self.assertFalse(sub["hardware_requirements"]["requires_gpu"])
            self.assertEqual(sub["hardware_requirements"]["gpu_vendors"], [])
            self.assertIsInstance(sub["warnings"], list)
            if has_upstream:
                self.assertTrue(sub["warnings"], f"{sub['id']} requiere warnings")
            check_docs(self, sub["documentation"])
        # dependency graph acyclic
        deps = {s["id"]: set(s["depends_on"]) for s in subs}
        visiting, done = set(), set()

        def visit(node):
            if node in done:
                return
            self.assertNotIn(node, visiting, f"ciclo en subperfiles: {node}")
            visiting.add(node)
            for dep in deps[node]:
                visit(dep)
            visiting.remove(node)
            done.add(node)

        for node in deps:
            visit(node)
        self.assertIn("jvm-runtime", deps["distributed-processing"])
        self.assertIn("jvm-runtime", deps["streaming"])
        # every profile.yaml package appears in a subprofile and vice versa for catalog active entries
        for pkg in self.profile["packages"]:
            self.assertIn(pkg["name"], self.sub_packages, f"{pkg['name']} no está en subprofiles.yaml")

    def test_java_spark_kafka_parquet_and_python_compatibility(self):
        cat = self.catalog_by_name
        self.assertEqual(cat["apache-spark"]["source"], "upstream")
        self.assertEqual(cat["apache-spark"]["status"], "upstream_available")
        self.assertEqual(cat["apache-spark"]["license_class"], "FOSS")
        self.assertEqual(cat["apache-spark"]["license_raw"], ["Apache-2.0"])
        spark_text = " ".join(cat["apache-spark"]["hardware_conditions"] + [cat["apache-spark"]["compatibility_notes"], cat["apache-spark"]["notes"]])
        self.assertIn("561204042", spark_text)
        self.assertIn("Java 17", spark_text)
        self.assertIn("<=17", spark_text)
        self.assertIn("spark", {x["name"] for x in self.catalog["not_admissible_aur"]})
        self.assertEqual(cat["jre17-openjdk-headless"]["source"], "extra")
        self.assertEqual(cat["jre17-openjdk-headless"]["license_class"], "FOSS")
        self.assertEqual(cat["kafka"]["source"], "extra")
        self.assertIn("java-runtime>=11", cat["kafka"]["dependencies"])
        self.assertEqual(cat["python-pyarrow"]["license_raw"], ["Apache-2.0"])
        self.assertEqual(cat["arrow"]["license_raw"], ["Apache-2.0"])
        self.assertEqual(cat["python-duckdb"]["license_raw"], ["MIT"])
        self.assertEqual(cat["python-polars"]["license_raw"], ["MIT"])
        self.assertTrue(any("Parquet" in cat[n]["compatibility_notes"] or "Parquet" in cat[n]["notes"] for n in ("python-pyarrow", "python-duckdb", "python-polars", "arrow")))
        self.assertIn("python-polars-runtime-64", cat)
        self.assertIn("python-polars-runtime-compat", cat)
        self.assertEqual(cat["ydata-profiling"]["status"], "incompatible")
        self.assertIn("<3.14", " ".join(cat["ydata-profiling"]["hardware_conditions"] + [cat["ydata-profiling"]["compatibility_notes"]]))
        # no active package is a paid cloud service/proprietary client
        active = set(self.profile["packages"][i]["name"] for i in range(len(self.profile["packages"])))
        active |= set(seen for seen in self.sub_packages)
        for name in active:
            self.assertNotRegex(name, FORBIDDEN_CLOUD_RE, name)
            self.assertNotIn(name, {x["name"].lower() for x in self.catalog["excluded_commercial"]})
        for name in active:
            entry = self.catalog_by_name[name]
            self.assertNotEqual(entry["license_class"], "Unknown")
            self.assertNotEqual(entry["license_class"], "Proprietary")

    def test_documentation_covers_inventory_and_limits(self):
        readme = README.read_text(encoding="utf-8")
        compat = COMPATIBILITY.read_text(encoding="utf-8")
        lic = LICENSES.read_text(encoding="utf-8")
        for text in (readme, compat, lic):
            self.assertTrue(text.strip())
        for term in (
            "JupyterLab", "NumPy", "Pandas", "Polars", "DuckDB", "PyArrow",
            "Spark", "dbt", "SQL", "Parquet", "Java", "AUR", "upstream",
            "subprofiles.yaml", "catalog.yaml", "default_enabled: false",
        ):
            self.assertIn(term, readme, f"README no menciona {term}")
        for term in ("3.14", "x86_64", "venv", "uv", "ABI", "Arrow", "Parquet", "JRE 17", "Kafka", "AI/ML", "GPU"):
            self.assertIn(term, compat, f"COMPATIBILITY no menciona {term}")
        for term in ("FOSS", "Mixed", "Proprietary", "Unknown", "TablePlus", "DataGrip", "Snowflake", "BigQuery", "dbt Cloud", "Apache-2.0"):
            self.assertIn(term, lic, f"LICENSES no menciona {term}")

    def test_central_validator_if_integrated(self):
        if not (CENTRAL_VALIDATOR.exists() and CENTRAL_CATALOG.exists()):
            self.skipTest("contrato central de Agente 1 aún no integrado en este checkout")
        validate = subprocess.run(
            [sys.executable, str(CENTRAL_VALIDATOR), "validate"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(validate.returncode, 0, validate.stderr + validate.stdout)
        resolve = subprocess.run(
            [sys.executable, str(CENTRAL_VALIDATOR), "resolve", "--profile", "data-engineering", "--json"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(resolve.returncode, 0, resolve.stderr + resolve.stdout)
        data = json.loads(resolve.stdout)
        self.assertIs(data.get("ok"), True)
        self.assertIn("data-engineering", data.get("profiles", []))


if __name__ == "__main__":
    unittest.main()
