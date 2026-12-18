#!/usr/bin/env python3
"""Contract, composition and workflow checks for the data-engineering profile."""

import ast
import csv
import json
import re
import subprocess
import sys
import tempfile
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
PENDING_CATALOG = PROFILE_DIR / "PENDING_CATALOG.md"
WORKFLOWS = PROFILE_DIR / "workflows"
WORKFLOWS_README = WORKFLOWS / "README.md"
WORKFLOWS_REQUIREMENTS = WORKFLOWS / "requirements-local.txt"
DBT_DIR = WORKFLOWS / "dbt_project"
SPARK_DIR = WORKFLOWS / "spark_local"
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
    "data-science", "data-engineering", "local-processing", "sql-analytics",
    "distributed-processing", "streaming", "data-quality",
}
UPSTREAM_COMPONENT_FIELDS = {
    "name", "related_subprofiles", "role", "source", "license",
    "version_checked", "central_catalog_status", "notes", "documentation",
}
UPSTREAM_REQUIRED = {
    "apache-spark", "dbt-core", "dbt-duckdb", "dbt-postgres",
    "kafka-python", "confluent-kafka", "great-expectations", "pandera",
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
        cls.central_catalog = load_yaml(CENTRAL_CATALOG) if CENTRAL_CATALOG.exists() else {}
        cls.central_by_name = {
            p["name"]: p for p in cls.central_catalog.get("packages", [])
        }
        cls.sub_packages = {}
        for sub in cls.subprofiles["subprofiles"]:
            for pkg in sub["packages"]:
                cls.sub_packages[pkg["name"]] = sub["id"]
        cls.upstream_by_name = {
            item["name"]: item for item in cls.subprofiles["upstream_components"]
        }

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

    def test_profile_packages_foss_verified_central_only_no_aur_no_unknown(self):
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
            if self.central_by_name:
                self.assertIn(name, self.central_by_name, f"{name} ausente del catálogo central")
                central = self.central_by_name[name]
                self.assertEqual(entry["source"], central["source"], name)
                self.assertEqual(entry["license_class"], central["license_class"], name)
            self.assertEqual(entry["central_catalog_status"], "included", name)
            self.assertEqual(entry["source"], pkg["source"], name)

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

    def test_subprofiles_seven_groups_no_duplicates_and_catalog_coherent(self):
        sdoc = self.subprofiles
        self.assertEqual(sdoc["schema_version"], "1.0")
        self.assertEqual(sdoc["profile"], "data-engineering")
        self.assertIs(sdoc["default_enabled"], False)
        self.assertEqual(sdoc["depends_on"], ["base"])
        self.assertEqual(sdoc["conflicts_with"], [])
        subs = sdoc["subprofiles"]
        self.assertEqual({s["id"] for s in subs}, SUBPROFILE_IDS)
        self.assertEqual({s["name"] for s in subs}, {
            "Data Science", "Data Engineering", "SQL and Analytics",
            "Local Processing", "Distributed Processing", "Streaming",
            "Data Quality",
        })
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
            self.assertTrue(sub["packages"], sub["id"])
            pending_in_sub = []
            for pkg in sub["packages"]:
                self.assertEqual(set(pkg), {"name", "role", "dependencies", "hardware_conditions", "justification"})
                name = pkg["name"]
                self.assertNotIn(name, seen_pkg, f"duplicado entre subperfiles: {name} en {seen_pkg.get(name)} y {sub['id']}")
                seen_pkg[name] = sub["id"]
                self.assertIn(name, self.catalog_by_name, f"{name} ausente de catalog.yaml")
                entry = self.catalog_by_name[name]
                self.assertEqual(entry["status"], "official_available", name)
                self.assertNotEqual(entry["source"], "AUR revisado", name)
                self.assertNotEqual(entry["source"], "upstream", f"{name} upstream no puede ser activo en packages")
                self.assertIn(entry["source"], {"core", "extra"}, name)
                self.assertIn(entry["license_class"], {"FOSS"}, name)
                self.assertNotRegex(name, GPU_PACKAGE_RE, name)
                self.assertNotRegex(name, FORBIDDEN_CLOUD_RE, name)
                self.assertIn(pkg["role"], ROLES)
                self.assertIsInstance(pkg["dependencies"], list)
                self.assertEqual(len(pkg["dependencies"]), len(set(pkg["dependencies"])))
                self.assertNotIn(name, pkg["dependencies"])
                self.assertIsInstance(pkg["hardware_conditions"], list)
                self.assertTrue(pkg["justification"].strip())
                if self.central_by_name and name in self.central_by_name:
                    central = self.central_by_name[name]
                    self.assertEqual(entry["source"], central["source"], name)
                    self.assertEqual(entry["license_class"], central["license_class"], name)
                    self.assertEqual(entry["central_catalog_status"], "included", name)
                else:
                    self.assertEqual(entry["central_catalog_status"], "pending_request", name)
                    pending_in_sub.append(name)
                    self.assertIn(f"`{name}`", PENDING_CATALOG.read_text(encoding="utf-8"), f"{name} no propuesto en PENDING_CATALOG.md")
            check_hw(self, sub["hardware_requirements"])
            self.assertFalse(sub["hardware_requirements"]["requires_gpu"])
            self.assertEqual(sub["hardware_requirements"]["gpu_vendors"], [])
            self.assertIsInstance(sub["warnings"], list)
            if pending_in_sub:
                self.assertTrue(sub["warnings"], f"{sub['id']} con pendientes requiere warnings")
                joined_warn = " ".join(sub["warnings"])
                for name in pending_in_sub:
                    self.assertIn(name, joined_warn, f"{sub['id']} warning no menciona {name}")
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
        # every profile.yaml package appears in exactly one subprofile and vice versa coverage
        for pkg in self.profile["packages"]:
            self.assertIn(pkg["name"], self.sub_packages, f"{pkg['name']} no está en subprofiles.yaml")

    def test_upstream_components_optional_documented_not_active(self):
        doc = self.subprofiles
        self.assertIn("upstream_components", doc)
        upstream = doc["upstream_components"]
        self.assertIsInstance(upstream, list)
        self.assertTrue(upstream)
        self.assertTrue(UPSTREAM_REQUIRED.issubset({item["name"] for item in upstream}))
        self.assertNotIn("ydata-profiling", {item["name"] for item in upstream})
        profile_names = {pkg["name"] for pkg in self.profile["packages"]}
        pending_text = PENDING_CATALOG.read_text(encoding="utf-8")
        for item in upstream:
            self.assertEqual(set(item), UPSTREAM_COMPONENT_FIELDS, item.get("name"))
            name = item["name"]
            self.assertEqual(item["role"], "optional", name)
            self.assertEqual(item["source"], "upstream", name)
            self.assertNotEqual(item["role"], "required", name)
            self.assertNotIn(name, profile_names, name)
            self.assertNotIn(name, self.sub_packages, f"{name} upstream no debe estar en packages")
            self.assertIn(name, self.catalog_by_name, f"{name} ausente de catalog.yaml")
            entry = self.catalog_by_name[name]
            self.assertEqual(entry["source"], "upstream", name)
            self.assertEqual(entry["status"], "upstream_available", name)
            self.assertEqual(entry["license_class"], "FOSS", name)
            self.assertEqual(entry["central_catalog_status"], "pending_request", name)
            self.assertEqual(item["central_catalog_status"], "pending_request", name)
            self.assertEqual(item["license"], ", ".join(entry["license_raw"]), name)
            self.assertEqual(item["version_checked"], entry["version_checked"], name)
            self.assertIsInstance(item["related_subprofiles"], list)
            self.assertTrue(item["related_subprofiles"], name)
            for sub_id in item["related_subprofiles"]:
                self.assertIn(sub_id, SUBPROFILE_IDS, name)
            self.assertTrue(item["notes"].strip())
            self.assertIn(f"`{name}`", pending_text, f"{name} no está en PENDING_CATALOG.md")
            self.assertNotRegex(name, GPU_PACKAGE_RE, name)
            self.assertNotRegex(name, FORBIDDEN_CLOUD_RE, name)
            check_docs(self, item["documentation"])

    def test_java_spark_kafka_parquet_and_python_compatibility(self):
        cat = self.catalog_by_name
        self.assertEqual(cat["apache-spark"]["source"], "upstream")
        self.assertEqual(cat["apache-spark"]["status"], "upstream_available")
        self.assertEqual(cat["apache-spark"]["license_class"], "FOSS")
        self.assertEqual(cat["apache-spark"]["license_raw"], ["Apache-2.0"])
        self.assertEqual(cat["apache-spark"]["central_catalog_status"], "pending_request")
        spark_text = " ".join(cat["apache-spark"]["hardware_conditions"] + [cat["apache-spark"]["compatibility_notes"], cat["apache-spark"]["notes"]])
        self.assertIn("561204042", spark_text)
        self.assertIn("Java 17", spark_text)
        self.assertIn("<=17", spark_text)
        self.assertIn("spark", {x["name"] for x in self.catalog["not_admissible_aur"]})
        self.assertIn("apache-spark", self.upstream_by_name)
        self.assertEqual(cat["jre17-openjdk-headless"]["source"], "extra")
        self.assertEqual(cat["jre17-openjdk-headless"]["license_class"], "FOSS")
        self.assertEqual(cat["jre17-openjdk-headless"]["central_catalog_status"], "pending_request")
        self.assertEqual(cat["kafka"]["source"], "extra")
        self.assertEqual(cat["kafka"]["central_catalog_status"], "included")
        self.assertIn("java-runtime>=11", cat["kafka"]["dependencies"])
        self.assertEqual(cat["python-pyarrow"]["license_raw"], ["Apache-2.0"])
        self.assertEqual(cat["arrow"]["license_raw"], ["Apache-2.0"])
        self.assertEqual(cat["python-duckdb"]["license_raw"], ["MIT"])
        self.assertEqual(cat["python-polars"]["license_raw"], ["MIT"])
        self.assertTrue(any("Parquet" in cat[n]["compatibility_notes"] or "Parquet" in cat[n]["notes"] for n in ("python-pyarrow", "python-duckdb", "python-polars", "arrow")))
        for runtime in ("python-polars-runtime-64", "python-polars-runtime-32", "python-polars-runtime-compat"):
            self.assertIn(runtime, cat)
            self.assertEqual(cat[runtime]["central_catalog_status"], "pending_request")
        self.assertEqual(cat["ydata-profiling"]["status"], "incompatible")
        self.assertIn("<3.14", " ".join(cat["ydata-profiling"]["hardware_conditions"] + [cat["ydata-profiling"]["compatibility_notes"]]))
        self.assertEqual(cat["dbt-core"]["source"], "upstream")
        self.assertEqual(cat["dbt-core"]["central_catalog_status"], "pending_request")
        self.assertIn("dbt-core", self.upstream_by_name)
        self.assertIn("dbt-duckdb", self.upstream_by_name)
        # no active package is a paid cloud service/proprietary client
        active = {pkg["name"] for pkg in self.profile["packages"]} | set(self.sub_packages)
        for name in active:
            self.assertNotRegex(name, FORBIDDEN_CLOUD_RE, name)
            self.assertNotIn(name.lower(), {x["name"].lower() for x in self.catalog["excluded_commercial"]})
        for name in active:
            entry = self.catalog_by_name[name]
            self.assertNotEqual(entry["license_class"], "Unknown")
            self.assertNotEqual(entry["license_class"], "Proprietary")
            self.assertNotEqual(entry["license_class"], "Mixed")

    def test_workflows_files_documents_and_fixtures(self):
        expected = [
            WORKFLOWS_README,
            WORKFLOWS_REQUIREMENTS,
            WORKFLOWS / "run_workflows.sh",
            WORKFLOWS / "read_parquet.py",
            WORKFLOWS / "duckdb_query.py",
            WORKFLOWS / "polars_transform.py",
            WORKFLOWS / "local_pipeline.py",
            WORKFLOWS / "data_quality_checks.py",
            WORKFLOWS / "fixtures" / "sales.csv",
            WORKFLOWS / "fixtures" / "customers.csv",
            WORKFLOWS / "fixtures" / "sales_dirty.csv",
            DBT_DIR / "dbt_project.yml",
            DBT_DIR / "profiles.yml",
            DBT_DIR / "README.md",
            DBT_DIR / "run_dbt.sh",
            DBT_DIR / "seeds" / "sales.csv",
            DBT_DIR / "seeds" / "customers.csv",
            DBT_DIR / "models" / "staging" / "stg_sales.sql",
            DBT_DIR / "models" / "staging" / "stg_customers.sql",
            DBT_DIR / "models" / "marts" / "daily_region_revenue.sql",
            DBT_DIR / "models" / "marts" / "schema.yml",
            SPARK_DIR / "spark_local.py",
            SPARK_DIR / "run_spark_local.sh",
            SPARK_DIR / "README.md",
        ]
        for path in expected:
            self.assertTrue(path.is_file(), f"falta {path.relative_to(ROOT)}")
            self.assertTrue(path.read_text(encoding="utf-8").strip())
        # fixtures are small and deterministic
        with (WORKFLOWS / "fixtures" / "sales.csv").open(newline="", encoding="utf-8") as handle:
            sales_rows = list(csv.DictReader(handle))
        self.assertEqual(len(sales_rows), 24)
        self.assertEqual(list(sales_rows[0]), [
            "order_id", "order_date", "customer_id", "product", "region",
            "quantity", "unit_price",
        ])
        with (WORKFLOWS / "fixtures" / "customers.csv").open(newline="", encoding="utf-8") as handle:
            self.assertEqual(len(list(csv.DictReader(handle))), 5)
        self.assertEqual(
            (DBT_DIR / "seeds" / "sales.csv").read_text(encoding="utf-8"),
            (WORKFLOWS / "fixtures" / "sales.csv").read_text(encoding="utf-8"),
        )
        self.assertEqual(
            (DBT_DIR / "seeds" / "customers.csv").read_text(encoding="utf-8"),
            (WORKFLOWS / "fixtures" / "customers.csv").read_text(encoding="utf-8"),
        )
        # every python workflow compiles under the current interpreter
        for script in WORKFLOWS.rglob("*.py"):
            source = script.read_text(encoding="utf-8")
            ast.parse(source, filename=str(script))
            compile(source, str(script), "exec")
        # shell scripts are syntactically valid
        for script in WORKFLOWS.rglob("*.sh"):
            res = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"{script}: {res.stderr}")
        # runner enforces isolated Python
        runner = (WORKFLOWS / "run_workflows.sh").read_text(encoding="utf-8")
        self.assertIn("sys.prefix != sys.base_prefix", runner)
        # requirements pin the observed isolated versions
        reqs = WORKFLOWS_REQUIREMENTS.read_text(encoding="utf-8")
        for pin in ("duckdb==2.0.1", "polars==2.2.0", "pyarrow==26.0.1", "pandas==3.1.2"):
            self.assertIn(pin, reqs)
        # dtype/stack declarations in scripts
        self.assertIn("import pyarrow", (WORKFLOWS / "read_parquet.py").read_text(encoding="utf-8"))
        self.assertIn("import duckdb", (WORKFLOWS / "duckdb_query.py").read_text(encoding="utf-8"))
        self.assertIn("import polars", (WORKFLOWS / "polars_transform.py").read_text(encoding="utf-8"))
        self.assertIn("validate_sales", (WORKFLOWS / "local_pipeline.py").read_text(encoding="utf-8"))
        # dbt project is local DuckDB only, no cloud connector or secret
        profiles_yml = (DBT_DIR / "profiles.yml").read_text(encoding="utf-8")
        self.assertIn("type: duckdb", profiles_yml)
        self.assertNotRegex(profiles_yml, r"(snowflake|bigquery|databricks|postgres|trino)")
        dbt_project = load_yaml(DBT_DIR / "dbt_project.yml")
        self.assertEqual(dbt_project["name"], "zk_data_engineering_demo")
        self.assertEqual(dbt_project["profile"], "zk_data_engineering_demo")
        schema_yml = load_yaml(DBT_DIR / "models" / "marts" / "schema.yml")
        model_names = {model["name"] for model in schema_yml["models"]}
        self.assertTrue({"stg_sales", "daily_region_revenue"} <= model_names)
        # Spark workflow is explicitly optional/not packaged and no auto-download
        spark_readme = (SPARK_DIR / "README.md").read_text(encoding="utf-8")
        spark_script = (SPARK_DIR / "spark_local.py").read_text(encoding="utf-8")
        spark_runner = (SPARK_DIR / "run_spark_local.sh").read_text(encoding="utf-8")
        spark_lower = spark_readme.lower()
        for term in ("no empaquetado", "561.204.042", "535 mib", "jre 17/21/25", "no ejecutado"):
            self.assertIn(term, spark_lower, f"Spark README no menciona {term}")
        self.assertIn("pyspark", spark_script)
        self.assertIn("local[2]", spark_script)
        self.assertNotIn("curl ", spark_runner)
        self.assertNotIn("wget ", spark_runner)
        workflow_doc = WORKFLOWS_README.read_text(encoding="utf-8")
        for term in (
            "venv", "Python 3.14.10", "828.83", "dbt-core 1.12.8",
            "dbt-duckdb 1.12.0", "no ejecutado", "requiere recursos adicionales",
            "dbt", "Spark", "Parquet", "DuckDB", "Polars",
        ):
            self.assertIn(term, workflow_doc, f"workflows/README.md no menciona {term}")
        # dbt docs state upstream optional
        dbt_readme = (DBT_DIR / "README.md").read_text(encoding="utf-8")
        self.assertIn("upstream", dbt_readme)
        dbt_readme_flat = " ".join(dbt_readme.split())
        self.assertIn("No es un componente empaquetado", dbt_readme_flat)

    def test_data_quality_fixture_checks_execute_clean_and_dirty(self):
        script = WORKFLOWS / "data_quality_checks.py"
        with tempfile.TemporaryDirectory(prefix="zk-de-quality-") as tmp:
            clean = subprocess.run(
                [sys.executable, str(script), "--report", str(Path(tmp) / "clean.json")],
                capture_output=True, text=True,
            )
            self.assertEqual(clean.returncode, 0, clean.stderr + clean.stdout)
            clean_json = json.loads(clean.stdout)
            self.assertIs(clean_json["ok"], True)
            self.assertEqual(clean_json["rows"], 24)
            self.assertEqual(clean_json["errors"], [])
            self.assertTrue((Path(tmp) / "clean.json").is_file())
        dirty = subprocess.run(
            [
                sys.executable, str(script),
                "--sales", str(WORKFLOWS / "fixtures" / "sales_dirty.csv"),
            ],
            capture_output=True, text=True,
        )
        self.assertEqual(dirty.returncode, 1, dirty.stderr + dirty.stdout)
        dirty_json = json.loads(dirty.stdout)
        self.assertIs(dirty_json["ok"], False)
        joined = " ".join(dirty_json["errors"])
        for expected in (
            "duplicate order_id S001",
            "unknown customer_id C999",
            "quantity must be a positive integer",
            "unit_price is empty",
        ):
            self.assertIn(expected, joined)
        help_spark = subprocess.run(
            [sys.executable, str(SPARK_DIR / "spark_local.py"), "--help"],
            capture_output=True, text=True,
        )
        self.assertEqual(help_spark.returncode, 0, help_spark.stderr)

    def test_documentation_covers_inventory_and_limits(self):
        readme = README.read_text(encoding="utf-8")
        compat = COMPATIBILITY.read_text(encoding="utf-8")
        lic = LICENSES.read_text(encoding="utf-8")
        pending = PENDING_CATALOG.read_text(encoding="utf-8")
        for text in (readme, compat, lic, pending):
            self.assertTrue(text.strip())
        for term in (
            "JupyterLab", "NumPy", "Pandas", "Polars", "DuckDB", "PyArrow",
            "Spark", "dbt", "SQL", "Parquet", "Java", "AUR", "upstream",
            "subprofiles.yaml", "catalog.yaml", "default_enabled: false",
            "Data Science", "Data Engineering", "SQL and Analytics",
            "Local Processing", "Distributed Processing", "Streaming",
            "Data Quality", "workflows/", "PENDING_CATALOG.md",
        ):
            self.assertIn(term, readme, f"README no menciona {term}")
        for term in (
            "3.14", "x86_64", "venv", "uv", "ABI", "Arrow", "Parquet",
            "JRE 17", "Kafka", "AI/ML", "GPU", "dbt-core 1.12.8",
            "dbt-duckdb 1.12.0", "828.83", "no ejecutado",
        ):
            self.assertIn(term, compat, f"COMPATIBILITY no menciona {term}")
        for term in (
            "FOSS", "Mixed", "Proprietary", "Unknown", "TablePlus",
            "DataGrip", "Snowflake", "BigQuery", "dbt Cloud", "Apache-2.0",
            "fixtures", "sinteticos",
        ):
            self.assertIn(term, lic, f"LICENSES no menciona {term}")
        for term in ("python-polars-runtime-64", "sqlfluff", "dbt-core", "apache-spark", "no modifica"):
            self.assertIn(term, pending, f"PENDING_CATALOG no menciona {term}")
        self.assertIn("pending_request", pending)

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
