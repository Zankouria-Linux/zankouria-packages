#!/usr/bin/env python3
"""Contrato, subperfiles, workflows y validador central del perfil AI/ML (Agent 5).

Pruebas autocontenidas y offline:
- `profile.yaml` contra el contrato v1.0 y el validador central
  (`profiles/validate_profiles.py`) y catalogo verificado.
- `subprofiles.yaml`: 8 subperfiles sin duplicados, CPU/GPU separados, add-ons
  referenciados sin drivers automaticos y paquetes pendientes fuera del activo.
- `workflows/`: plantillas, pines, scripts ejecutables y verificacion real de
  venvs temporales sin red (`verify_workflows.py`).
"""

import copy
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIR = ROOT / "profiles" / "ai-ml"
PROFILE_PATH = PROFILE_DIR / "profile.yaml"
SUBPROFILES_PATH = PROFILE_DIR / "subprofiles.yaml"
PENDING_PATH = PROFILE_DIR / "PENDING_CATALOG.md"
WORKFLOWS_DIR = PROFILE_DIR / "workflows"
WORKFLOW_SCRIPTS = WORKFLOWS_DIR / "verify_workflows.py"
CATALOG_PATH = ROOT / "profiles" / "catalog" / "verified-packages.yaml"
CENTRAL_VALIDATOR = ROOT / "profiles" / "validate_profiles.py"
ADDONS_DIR = ROOT / "profiles" / "addons"

TOP_KEYS = {
    "schema_version", "id", "name", "description", "kind", "default_enabled",
    "depends_on", "conflicts_with", "packages", "hardware_requirements",
    "warnings", "documentation",
}
PACKAGE_KEYS = {
    "name", "source", "license_class", "role", "dependencies",
    "hardware_conditions", "justification",
}
SOURCES = {"core", "extra", "multilib", "zankouria", "AUR revisado", "upstream"}
LICENSE_CLASSES = {"FOSS", "Mixed", "Proprietary", "Unknown"}
ROLES = {"required", "recommended", "optional"}
HARDWARE_KEYS = {
    "architectures", "min_ram_gb", "min_disk_gb", "requires_gpu",
    "gpu_vendors", "notes",
}
GPU_PREFIXES = (
    "nvidia", "lib32-nvidia", "cuda", "cudnn", "nccl", "cudss", "cutensor",
    "tensorrt", "opencl-nvidia", "rocm-", "hip-", "rocminfo", "amdsmi",
    "hsa-rocr", "comgr", "miopen", "rocblas", "rocfft", "rocsolver",
    "rocsparse", "roctracer", "rocprofiler", "intel-compute-runtime",
    "intel-oneapi", "level-zero", "oneapi", "intel-pti", "intel-level-zero",
    "intel-opencl",
)
WEIGHT_SUFFIXES = {
    ".gguf", ".safetensors", ".pt", ".pth", ".ckpt", ".bin", ".onnx",
    ".h5", ".pkl", ".joblib", ".npy", ".npz", ".pb",
}
ADDON_IDS = ("amd-gpu-compute", "nvidia-gpu-compute", "intel-gpu-compute")
EXPECTED_SUBPROFILES = (
    "ai-base-cpu", "scientific-python", "traditional-ml", "deep-learning",
    "jupyter-research", "gpu-amd", "gpu-nvidia", "gpu-intel",
)
CPU_SUBPROFILES = {"ai-base-cpu", "scientific-python", "traditional-ml",
                   "deep-learning", "jupyter-research"}
GPU_SUBPROFILES = {
    "gpu-amd": ("amd-gpu-compute", "amd", "rocm"),
    "gpu-nvidia": ("nvidia-gpu-compute", "nvidia", "cuda"),
    "gpu-intel": ("intel-gpu-compute", "intel", "oneapi"),
}
WORKFLOWS = {
    "python-project": {
        "files": [".gitignore", "README.md", "pyproject.toml",
                  "requirements.txt", "requirements-dev.txt",
                  "src/example_project/__init__.py",
                  "src/example_project/core.py",
                  "tests/test_example.py"],
        "pins": [],
    },
    "jupyter-notebook": {
        "files": [".gitignore", "README.md", "notebook.ipynb",
                  "requirements.txt", "requirements-dev.txt"],
        "pins": ["requirements.txt", "requirements-dev.txt"],
    },
    "ml-experiment": {
        "files": [".gitignore", "README.md", "pyproject.toml",
                  "requirements.txt", "requirements-dev.txt",
                  "configs/experiment.json",
                  "src/ml_experiment/__init__.py",
                  "src/ml_experiment/__main__.py",
                  "src/ml_experiment/run.py",
                  "tests/test_experiment.py"],
        "pins": ["requirements.txt", "requirements-dev.txt"],
    },
    "sklearn-project": {
        "files": [".gitignore", "README.md", "pyproject.toml",
                  "requirements.txt", "requirements-dev.txt",
                  "src/sklearn_project/__init__.py",
                  "src/sklearn_project/model.py",
                  "src/sklearn_project/train.py",
                  "tests/test_model.py"],
        "pins": ["requirements.txt", "requirements-dev.txt"],
    },
    "pytorch-project": {
        "files": [".gitignore", "README.md", "pyproject.toml",
                  "requirements.txt", "requirements-dev.txt",
                  "requirements-torch-cpu.txt",
                  "src/pytorch_project/__init__.py",
                  "src/pytorch_project/model.py",
                  "tests/test_smoke.py"],
        "pins": ["requirements-dev.txt"],
    },
}


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_gpu_protected(name):
    short = name.rsplit("/", 1)[-1]
    if any(short == prefix or short.startswith(prefix) for prefix in GPU_PREFIXES):
        return True
    return any(short.endswith(suffix) for suffix in ("-cuda", "-rocm", "-xpu"))


def validate_profile_doc(doc):
    """Reglas minimas del contrato v1.0 aplicables a un perfil no-base."""
    errors = []
    if not isinstance(doc, dict):
        return ["profile no es un objeto YAML"]
    if set(doc) != TOP_KEYS:
        errors.append("campos superiores no coinciden con el contrato")
    if doc.get("schema_version") != "1.0":
        errors.append("schema_version distinto de 1.0")
    if doc.get("id") != "ai-ml" or doc.get("kind") != "ai-ml":
        errors.append("id/kind deben ser ai-ml")
    if doc.get("default_enabled") is not False:
        errors.append("default_enabled debe ser false")
    if not isinstance(doc.get("name"), str) or not doc["name"].strip():
        errors.append("name vacio")
    if not isinstance(doc.get("description"), str) or not doc["description"].strip():
        errors.append("description vacia")
    deps = doc.get("depends_on")
    if not isinstance(deps, list) or any(not isinstance(x, str) for x in deps):
        errors.append("depends_on invalido")
    elif len(set(deps)) != len(deps) or "ai-ml" in deps:
        errors.append("depends_on duplicado o autodependencia")
    elif "base" not in deps:
        errors.append("depends_on debe declarar base")
    conflicts = doc.get("conflicts_with")
    if not isinstance(conflicts, list) or any(not isinstance(x, str) for x in conflicts):
        errors.append("conflicts_with invalido")
    elif "ai-ml" in conflicts:
        errors.append("autoconflicto")
    if doc.get("kind") == "ai-ml" and "gpu_addon" in doc:
        errors.append("gpu_addon prohibido en perfil no gpu-compute")

    packages = doc.get("packages")
    if not isinstance(packages, list) or not packages:
        errors.append("packages debe ser lista no vacia")
        packages = []
    seen = set()
    has_non_free = False
    for pkg in packages:
        if not isinstance(pkg, dict):
            errors.append("paquete no es objeto")
            continue
        if set(pkg) != PACKAGE_KEYS:
            errors.append(f"campos de paquete invalidos: {pkg.get('name')}")
            continue
        name = pkg["name"]
        if not isinstance(name, str) or not name.strip():
            errors.append("name de paquete vacio")
            continue
        if name in seen:
            errors.append(f"paquete duplicado: {name}")
        seen.add(name)
        if pkg["source"] not in SOURCES:
            errors.append(f"source invalido: {name}")
        if pkg["license_class"] not in LICENSE_CLASSES:
            errors.append(f"license_class invalido: {name}")
        if pkg["license_class"] == "Unknown":
            errors.append(f"Unknown activo prohibido: {name}")
        if pkg["role"] not in ROLES:
            errors.append(f"role invalido: {name}")
        if pkg["license_class"] != "FOSS":
            has_non_free = True
            if pkg["role"] == "required":
                errors.append(f"paquete no FOSS en required: {name}")
        if pkg["source"] in {"AUR revisado", "upstream"}:
            errors.append(f"fuente no admisible en perfil activo: {name}")
        if pkg["source"] == "multilib":
            errors.append(f"multilib imprevisto en perfil AI/ML: {name}")
        if is_gpu_protected(name):
            errors.append(f"paquete GPU fuera de add-on gpu-compute: {name}")
        pdeps = pkg["dependencies"]
        if not isinstance(pdeps, list) or any(not isinstance(x, str) or not x for x in pdeps):
            errors.append(f"dependencies invalidas: {name}")
        elif len(set(pdeps)) != len(pdeps) or name in pdeps:
            errors.append(f"dependencies duplicadas o self: {name}")
        hw = pkg["hardware_conditions"]
        if not isinstance(hw, list) or any(not isinstance(x, str) or not x for x in hw):
            errors.append(f"hardware_conditions invalidas: {name}")
        if not isinstance(pkg["justification"], str) or not pkg["justification"].strip():
            errors.append(f"justification vacia: {name}")
    if not any(p.get("role") == "required" for p in packages if isinstance(p, dict)):
        errors.append("falta al menos un paquete required")
    if not any(p.get("role") in {"recommended", "optional"} for p in packages if isinstance(p, dict)):
        errors.append("falta separacion recommended/optional")
    warnings = doc.get("warnings")
    if not isinstance(warnings, list) or any(not isinstance(x, str) or not x.strip() for x in warnings):
        errors.append("warnings invalida")
    elif (has_non_free or doc.get("kind") == "gpu-compute") and not warnings:
        errors.append("warnings no puede estar vacia con paquetes no FOSS")

    hwreq = doc.get("hardware_requirements")
    if not isinstance(hwreq, dict) or set(hwreq) != HARDWARE_KEYS:
        errors.append("hardware_requirements invalido")
    else:
        archs = hwreq["architectures"]
        if (not isinstance(archs, list) or not archs
                or any(not isinstance(x, str) or not x for x in archs)):
            errors.append("architectures invalida")
        if not is_number(hwreq["min_ram_gb"]) or hwreq["min_ram_gb"] < 0:
            errors.append("min_ram_gb invalido")
        if not is_number(hwreq["min_disk_gb"]) or hwreq["min_disk_gb"] < 0:
            errors.append("min_disk_gb invalido")
        if not isinstance(hwreq["requires_gpu"], bool):
            errors.append("requires_gpu no es bool")
        vendors = hwreq["gpu_vendors"]
        if not isinstance(vendors, list) or any(v not in {"amd", "intel", "nvidia"} for v in vendors):
            errors.append("gpu_vendors invalido")
        if hwreq.get("requires_gpu") and not vendors:
            errors.append("requires_gpu=true exige gpu_vendors")
        if hwreq.get("requires_gpu") is False and vendors:
            errors.append("requires_gpu=false exige gpu_vendors vacio")
        notes = hwreq["notes"]
        if not isinstance(notes, list) or any(not isinstance(x, str) or not x for x in notes):
            errors.append("notes invalida")

    docs = doc.get("documentation")
    if not isinstance(docs, list) or not docs:
        errors.append("documentation vacia")
    else:
        for item in docs:
            if not isinstance(item, str) or not item:
                errors.append("documentation item invalido")
            elif item.startswith("/") or ".." in item.split("/"):
                errors.append(f"documentation ruta invalida: {item}")
            elif not item.startswith("https://") and not (ROOT / item).is_file():
                errors.append(f"documentation no existe: {item}")
    return errors


def validate_subprofiles_doc(doc, profile_doc, catalog_entries):
    """Valida estructura, duplicados, DAG, separacion CPU/GPU y add-ons."""
    errors = []
    top_keys = {
        "schema_version", "profile", "contract_schema_version", "checked_at",
        "default_enabled", "depends_on", "conflicts_with", "notes",
        "subprofiles",
    }
    if not isinstance(doc, dict) or set(doc) != top_keys:
        return ["subprofiles.yaml: campos superiores invalidos"]
    if doc["schema_version"] != "1.0" or doc["profile"] != "ai-ml":
        errors.append("subprofiles.yaml: schema/profile invalidos")
    if doc["default_enabled"] is not False:
        errors.append("subprofiles.yaml: default_enabled debe ser false")
    subs = doc.get("subprofiles")
    if not isinstance(subs, list):
        return errors + ["subprofiles.yaml: subprofiles no es lista"]
    ids = [s.get("id") for s in subs]
    if ids != list(EXPECTED_SUBPROFILES):
        errors.append(f"subperfiles inesperados: {ids}")
    if len(ids) != len(set(ids)):
        errors.append("ids de subperfil duplicados")

    profile_pkgs = {p["name"]: p for p in profile_doc["packages"]}
    seen_pkg = {}
    deps = {}
    for sub in subs:
        sid = sub.get("id")
        if sub.get("default_enabled") is not False:
            errors.append(f"{sid}: default_enabled debe ser false")
        if not isinstance(sub.get("name"), str) or not sub["name"].strip():
            errors.append(f"{sid}: name vacio")
        if not isinstance(sub.get("description"), str) or not sub["description"].strip():
            errors.append(f"{sid}: description vacia")
        sub_deps = sub.get("depends_on")
        if not isinstance(sub_deps, list) or any(d not in ids for d in sub_deps) or sid in sub_deps:
            errors.append(f"{sid}: depends_on invalido")
        else:
            deps[sid] = set(sub_deps)
        if not isinstance(sub.get("conflicts_with"), list):
            errors.append(f"{sid}: conflicts_with invalido")
        hw = sub.get("hardware_requirements")
        if not isinstance(hw, dict) or set(hw) != HARDWARE_KEYS:
            errors.append(f"{sid}: hardware_requirements invalido")
            hw = {}
        warnings = sub.get("warnings")
        if not isinstance(warnings, list) or any(not isinstance(w, str) or not w.strip() for w in warnings):
            errors.append(f"{sid}: warnings invalidas")
        docs = sub.get("documentation")
        if not isinstance(docs, list) or not docs:
            errors.append(f"{sid}: documentation vacia")
        else:
            for item in docs:
                if not isinstance(item, str) or item.startswith("/") or ".." in item.split("/"):
                    errors.append(f"{sid}: documentation invalida {item!r}")
                elif not item.startswith("https://") and not (ROOT / item).is_file():
                    errors.append(f"{sid}: documentation inexistente {item}")

        if sid in CPU_SUBPROFILES:
            if sub.get("kind") != "cpu":
                errors.append(f"{sid}: kind cpu esperado")
            if hw:
                if hw.get("requires_gpu") is not False or hw.get("gpu_vendors") != []:
                    errors.append(f"{sid}: CPU no puede requerir GPU")
                if set(hw) != HARDWARE_KEYS:
                    errors.append(f"{sid}: hardware_requirements invalido")
            pkgs = sub.get("packages")
            if not isinstance(pkgs, list) or not pkgs:
                errors.append(f"{sid}: packages CPU vacio")
                continue
            for pkg in pkgs:
                if set(pkg) != {"name", "role", "dependencies", "hardware_conditions", "justification"}:
                    errors.append(f"{sid}: campos de paquete invalidos")
                    continue
                name = pkg["name"]
                if name in seen_pkg:
                    errors.append(f"paquete duplicado entre subperfiles: {name} ({seen_pkg[name]} y {sid})")
                seen_pkg[name] = sid
                if name not in profile_pkgs:
                    errors.append(f"{sid}: {name} no esta en profile.yaml")
                    continue
                if name in catalog_entries:
                    if catalog_entries[name]["license_class"] == "Unknown":
                        errors.append(f"{sid}: Unknown activo {name}")
                else:
                    errors.append(f"{sid}: {name} ausente del catalogo central")
                if is_gpu_protected(name):
                    errors.append(f"{sid}: paquete GPU en subperfil CPU {name}")
                if pkg["role"] != profile_pkgs[name]["role"]:
                    errors.append(f"{sid}: rol distinto al de profile.yaml para {name}")
                if not isinstance(pkg["dependencies"], list) or len(pkg["dependencies"]) != len(set(pkg["dependencies"])):
                    errors.append(f"{sid}: dependencias invalidas {name}")
                if name in pkg["dependencies"]:
                    errors.append(f"{sid}: autodependencia {name}")
                if not isinstance(pkg["hardware_conditions"], list):
                    errors.append(f"{sid}: hardware_conditions invalidas {name}")
                if not isinstance(pkg["justification"], str) or not pkg["justification"].strip():
                    errors.append(f"{sid}: justificacion vacia {name}")
        elif sid in GPU_SUBPROFILES:
            addon, vendor, stack = GPU_SUBPROFILES[sid]
            if sub.get("kind") != "gpu-addon":
                errors.append(f"{sid}: kind gpu-addon esperado")
            if sub.get("packages") != []:
                errors.append(f"{sid}: packages activo debe estar vacio")
            for key, expected in (
                ("external_addon", addon),
                ("vendor", vendor),
                ("compute_stack", stack),
                ("explicit_selection_required", True),
                ("driver_auto_install", False),
                ("requires_hardware_validation", True),
            ):
                if sub.get(key) != expected:
                    errors.append(f"{sid}: {key} debe ser {expected!r}")
            if not isinstance(sub.get("requires_explicit_consent"), bool):
                errors.append(f"{sid}: requires_explicit_consent debe ser bool")
            if vendor == "nvidia" and sub.get("requires_explicit_consent") is not True:
                errors.append(f"{sid}: NVIDIA exige consentimiento explicito")
            if hw and (hw.get("requires_gpu") is not True or hw.get("gpu_vendors") != [vendor]):
                errors.append(f"{sid}: hardware GPU incoherente")
            addon_file = ADDONS_DIR / addon / "profile.yaml"
            if not addon_file.is_file():
                errors.append(f"{sid}: add-on inexistente {addon_file}")
            else:
                addon_doc = yaml.safe_load(addon_file.read_text(encoding="utf-8"))
                if addon_doc.get("kind") != "gpu-compute":
                    errors.append(f"{sid}: add-on {addon} no es gpu-compute")
                meta = addon_doc.get("gpu_addon", {})
                if meta.get("vendor") != vendor or meta.get("compute_stack") != stack:
                    errors.append(f"{sid}: metadatos de add-on no coinciden")
                if meta.get("driver_auto_install") is not False:
                    errors.append(f"{sid}: add-on instala driver automaticamente")
                addon_names = {p["name"] for p in addon_doc.get("packages", [])}
                if set(sub.get("external_addon_packages", [])) != addon_names:
                    errors.append(f"{sid}: external_addon_packages no coincide con {addon}")
            ext = sub.get("external_addon_packages", [])
            if not isinstance(ext, list) or not ext:
                errors.append(f"{sid}: external_addon_packages vacio")
            for name in ext:
                if name not in catalog_entries:
                    errors.append(f"{sid}: add-on package fuera de catalogo {name}")
            pending = sub.get("pending_catalog_packages")
            if not isinstance(pending, list) or not pending:
                errors.append(f"{sid}: pending_catalog_packages vacio")
            else:
                for item in pending:
                    if set(item) != {"name", "source", "license_class", "reason"}:
                        errors.append(f"{sid}: entrada pending con campos invalidos")
                        continue
                    if not isinstance(item["name"], str) or not item["name"].strip():
                        errors.append(f"{sid}: pending sin nombre")
                        continue
                    if item["name"] in catalog_entries:
                        errors.append(f"{sid}: pending ya verificado en catalogo: {item['name']}")
                    if item["name"] in profile_pkgs:
                        errors.append(f"{sid}: pending activo en profile.yaml: {item['name']}")
                    if item["source"] in {"AUR revisado", "upstream", "multilib"}:
                        errors.append(f"{sid}: pending con fuente no admisible: {item['name']}")
                    if item["license_class"] not in LICENSE_CLASSES:
                        errors.append(f"{sid}: pending license_class invalida")
                    if not isinstance(item["reason"], str) or not item["reason"].strip():
                        errors.append(f"{sid}: pending sin razon")
                    if item["name"] not in PENDING_PATH.read_text(encoding="utf-8"):
                        errors.append(f"{sid}: pending no documentado en PENDING_CATALOG.md: {item['name']}")
            for token in ("consentimiento", "driver", "no"):
                if not any(token in w.lower() for w in warnings):
                    errors.append(f"{sid}: warnings sin {token!r}")
        else:
            errors.append(f"subperfil desconocido: {sid}")

    if set(seen_pkg) != set(profile_pkgs):
        errors.append(
            f"paquetes de profile.yaml y subperfiles CPU no coinciden: "
            f"faltan={sorted(set(profile_pkgs) - set(seen_pkg))} "
            f"sobran={sorted(set(seen_pkg) - set(profile_pkgs))}"
        )
    # DAG sin ciclos y dependencias esperadas
    visiting, done = set(), set()

    def visit(node):
        if node in done:
            return
        if node in visiting:
            errors.append(f"ciclo en subperfiles: {node}")
            return
        visiting.add(node)
        for dep in deps.get(node, set()):
            visit(dep)
        visiting.remove(node)
        done.add(node)

    for node in deps:
        visit(node)
    if deps.get("scientific-python") != {"ai-base-cpu"}:
        errors.append("scientific-python debe depender de ai-base-cpu")
    for sid in ("traditional-ml", "deep-learning", "jupyter-research"):
        if deps.get(sid) != {"scientific-python"}:
            errors.append(f"{sid} debe depender de scientific-python")
    return errors


class ProfileAiMlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = PROFILE_PATH.read_text(encoding="utf-8")
        cls.doc = yaml.safe_load(cls.raw)
        cls.by_name = {p["name"]: p for p in cls.doc["packages"]}
        cls.subprofiles = yaml.safe_load(SUBPROFILES_PATH.read_text(encoding="utf-8")) if SUBPROFILES_PATH.is_file() else None
        cls.catalog = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8")) if CATALOG_PATH.is_file() else {"packages": []}
        cls.catalog_entries = {p["name"]: p for p in cls.catalog.get("packages", [])}

    def run_central(self, *args):
        self.assertTrue(CENTRAL_VALIDATOR.is_file(), "validador central ausente en main")
        return subprocess.run(
            [sys.executable, str(CENTRAL_VALIDATOR), *args],
            cwd=ROOT, capture_output=True, text=True, timeout=120,
        )

    def test_central_validator_and_resolution(self):
        validate = self.run_central("validate", "--json")
        self.assertEqual(validate.returncode, 0, validate.stderr + validate.stdout)
        data = json.loads(validate.stdout)
        self.assertIs(data.get("ok"), True)
        self.assertIn("ai-ml", data.get("profiles", []))
        self.assertIn("base", data.get("profiles", []))

        resolve = self.run_central("resolve", "--profile", "ai-ml", "--json")
        self.assertEqual(resolve.returncode, 0, resolve.stderr + resolve.stdout)
        resolved = json.loads(resolve.stdout)
        self.assertIs(resolved.get("ok"), True)
        self.assertIn("ai-ml", resolved.get("profiles", []))
        self.assertIs(resolved["consent"]["required"], False)
        required = {p["name"] for p in resolved["packages"]["required"]}
        for name in ("python", "python-pip", "python-virtualenv", "python-numpy",
                     "python-scipy", "python-pandas", "python-scikit-learn"):
            self.assertIn(name, required)
        selected_names = set(resolved["selected_packages"])
        for name in ("python", "python-numpy", "python-scikit-learn", "uv", "jupyterlab"):
            self.assertIn(name, selected_names)
        for forbidden in ("python-pytorch", "python-tensorflow", "cuda", "rocm-core",
                          "nvidia-utils", "intel-compute-runtime", "python-pytorch-rocm"):
            self.assertNotIn(forbidden, selected_names)
        self.assertNotIn("python-pytorch", resolved["packages"]["required"])
        self.assertNotIn("python-pytorch", resolved["packages"]["recommended"])
        excluded_optional = {p["name"] for p in resolved.get("excluded_optional", [])}
        self.assertIn("python-pytorch", excluded_optional)
        self.assertIn("python-tensorflow", excluded_optional)
        gpu_addons = resolved.get("gpu_addons", [])
        if isinstance(gpu_addons, list):
            for addon in gpu_addons:
                self.assertNotIn("cuda", str(addon.get("name", "")))
        else:
            self.assertFalse(gpu_addons.get("selected", False))

        # Frameworks Mixed solo con opt-in explicito requieren consentimiento
        mixed = self.run_central("resolve", "--profile", "ai-ml", "--include-optional", "python-pytorch", "--json")
        self.assertEqual(mixed.returncode, 0, mixed.stderr + mixed.stdout)
        mixed_doc = json.loads(mixed.stdout)
        self.assertIs(mixed_doc["consent"]["required"], True)
        self.assertIs(mixed_doc["consent"]["mixed"], True)
        self.assertTrue(any("python-pytorch" in reason for reason in mixed_doc["consent"]["reasons"]))

    def test_profile_is_valid_under_contract_rules(self):
        self.assertEqual(validate_profile_doc(self.doc), [])

    def test_identity_default_false_and_no_gpu_addon_field(self):
        self.assertEqual(self.doc["schema_version"], "1.0")
        self.assertEqual(self.doc["id"], PROFILE_DIR.name)
        self.assertEqual(self.doc["kind"], "ai-ml")
        self.assertIs(self.doc["default_enabled"], False)
        self.assertIn("base", self.doc["depends_on"])
        self.assertNotIn("gpu_addon", self.doc)
        self.assertNotIn("gpu-compute", {self.doc["kind"]})

    def test_packages_have_unique_names_and_exact_fields(self):
        names = [p["name"] for p in self.doc["packages"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(names), 42)
        for pkg in self.doc["packages"]:
            self.assertEqual(set(pkg), PACKAGE_KEYS)
            self.assertIn(pkg["source"], {"core", "extra", "multilib", "zankouria"})
            self.assertIn(pkg["license_class"], {"FOSS", "Mixed", "Proprietary"})
            self.assertIn(pkg["role"], ROLES)
            self.assertNotIn(pkg["name"], pkg["dependencies"])
            self.assertEqual(len(pkg["dependencies"]), len(set(pkg["dependencies"])))
            self.assertTrue(pkg["justification"].strip())

    def test_foss_first_required_and_tiered_opt_in_groups(self):
        required = [p for p in self.doc["packages"] if p["role"] == "required"]
        recommended = [p for p in self.doc["packages"] if p["role"] == "recommended"]
        optional = [p for p in self.doc["packages"] if p["role"] == "optional"]
        self.assertTrue(required)
        self.assertTrue(recommended)
        self.assertTrue(optional)
        self.assertLessEqual(len(required), 12, "grupo obligatorio demasiado grande")
        self.assertTrue(all(p["license_class"] == "FOSS" for p in required))
        for name in ("python-pytorch", "python-tensorflow"):
            self.assertIn(name, self.by_name)
            self.assertEqual(self.by_name[name]["role"], "optional")
            self.assertEqual(self.by_name[name]["license_class"], "Mixed")
            self.assertIn("intel-oneapi", self.by_name[name]["justification"])

    def test_no_unknown_no_aur_no_upstream_no_gpu_drivers(self):
        for pkg in self.doc["packages"]:
            self.assertNotEqual(pkg["license_class"], "Unknown")
            self.assertNotIn(pkg["source"], {"AUR revisado", "upstream", "multilib"})
            self.assertFalse(is_gpu_protected(pkg["name"]), pkg["name"])
        joined = "\n".join(p["name"] for p in self.doc["packages"])
        for forbidden in ("cuda", "cudnn", "rocm", "nvidia", "intel-oneapi",
                          "level-zero", "intel-compute-runtime", "nccl"):
            self.assertNotIn(forbidden, joined)

    def test_gpu_requirements_are_separate_and_cpu_only_profile(self):
        hw = self.doc["hardware_requirements"]
        self.assertEqual(set(hw), HARDWARE_KEYS)
        self.assertIn("x86_64", hw["architectures"])
        self.assertIs(hw["requires_gpu"], False)
        self.assertEqual(hw["gpu_vendors"], [])
        self.assertGreater(hw["min_ram_gb"], 0)
        self.assertGreater(hw["min_disk_gb"], 0)
        readme = (PROFILE_DIR / "README.md").read_text(encoding="utf-8")
        compat = (PROFILE_DIR / "COMPATIBILITY.md").read_text(encoding="utf-8")
        for addon in ADDON_IDS:
            self.assertIn(addon, readme)
        self.assertIn("driver_auto_install", readme + compat)
        self.assertIn("no instala", (readme + compat).lower())

    def test_no_model_weights_or_binary_artifacts(self):
        for path in PROFILE_DIR.rglob("*"):
            if not path.is_file():
                continue
            self.assertNotIn(path.suffix.lower(), WEIGHT_SUFFIXES, str(path))
            self.assertLess(path.stat().st_size, 512 * 1024, f"archivo sospechoso: {path}")
        self.assertIn("No se incluyen pesos", "\n".join(self.doc["warnings"]))
        for pkg in self.doc["packages"]:
            self.assertNotRegex(pkg["name"], r"(^|[-_])(weights?|checkpoint|model)([-_]|$)")

    def test_documentation_and_python_gpu_compatibility_notes(self):
        docs = self.doc["documentation"]
        for expected in (
            "profiles/ai-ml/README.md",
            "profiles/ai-ml/COMPATIBILITY.md",
            "profiles/ai-ml/LICENSES.md",
            "profiles/ai-ml/subprofiles.yaml",
            "profiles/ai-ml/PENDING_CATALOG.md",
            "profiles/ai-ml/workflows/README.md",
        ):
            self.assertIn(expected, docs)
        compat = (PROFILE_DIR / "COMPATIBILITY.md").read_text(encoding="utf-8")
        flat_compat = " ".join(compat.lower().split())
        lic = (PROFILE_DIR / "LICENSES.md").read_text(encoding="utf-8")
        readme = (PROFILE_DIR / "README.md").read_text(encoding="utf-8")
        for token in ("3.14.10", "venv", "uv", "pixi", "contenedores",
                      "cp314", "PyPI", "JAX", "AUR", "ROCm", "CUDA", "Intel",
                      "Turing", "gfx", "Sonda read-only"):
            self.assertIn(token, compat)
        self.assertIn("no se verifico empiricamente en hardware gpu", flat_compat)
        for token in ("FOSS", "Mixed", "Proprietary", "Unknown",
                      "intel-oneapi", "redistribucion", "PENDING_CATALOG"):
            self.assertIn(token, lic)
        for group in ("ai-base-cpu", "scientific-python", "traditional-ml",
                      "deep-learning", "jupyter-research", "gpu-amd",
                      "gpu-nvidia", "gpu-intel", "workflows/"):
            self.assertIn(group, readme)

    def test_warnings_required_for_mixed_packages(self):
        mixed = [p for p in self.doc["packages"] if p["license_class"] == "Mixed"]
        self.assertTrue(mixed, "se esperaba al menos un paquete Mixed opt-in")
        warnings = "\n".join(self.doc["warnings"]).lower()
        self.assertTrue(warnings.strip())
        self.assertIn("consentimiento", warnings)
        self.assertIn("propietari", warnings)
        self.assertIn("no se verifico ejecucion de frameworks en hardware gpu", warnings)

    def test_negative_mutations_are_rejected(self):
        cases = []
        bad = copy.deepcopy(self.doc)
        bad["default_enabled"] = True
        cases.append(("default true", bad))
        bad = copy.deepcopy(self.doc)
        bad["packages"].append(copy.deepcopy(bad["packages"][0]))
        cases.append(("duplicado", bad))
        bad = copy.deepcopy(self.doc)
        bad["packages"][0]["license_class"] = "Unknown"
        cases.append(("unknown", bad))
        bad = copy.deepcopy(self.doc)
        bad["packages"][0]["license_class"] = "Mixed"
        bad["packages"][0]["role"] = "required"
        cases.append(("mixed required", bad))
        bad = copy.deepcopy(self.doc)
        bad["packages"].append({
            "name": "rocm-hip-sdk", "source": "extra", "license_class": "FOSS",
            "role": "optional", "dependencies": [], "hardware_conditions": [],
            "justification": "gpu fuera de addon",
        })
        cases.append(("gpu fuera de addon", bad))
        bad = copy.deepcopy(self.doc)
        bad["gpu_addon"] = {"vendor": "amd", "compute_stack": "rocm",
                            "driver_auto_install": False,
                            "requires_explicit_consent": False,
                            "driver_packages": []}
        cases.append(("gpu_addon en ai-ml", bad))
        bad = copy.deepcopy(self.doc)
        bad["hardware_requirements"]["requires_gpu"] = True
        cases.append(("requires_gpu true sin vendors", bad))
        bad = copy.deepcopy(self.doc)
        bad["warnings"] = []
        cases.append(("mixed sin warnings", bad))
        bad = copy.deepcopy(self.doc)
        bad["packages"][0]["name"] = "python-pytorch-cuda"
        cases.append(("variante cuda activa", bad))
        for label, mutated in cases:
            with self.subTest(case=label):
                self.assertTrue(validate_profile_doc(mutated), label)

    def test_cross_check_verified_catalog_when_present(self):
        self.assertTrue(CATALOG_PATH.is_file(), "catalogo verificado central ausente")
        entries = self.catalog_entries
        for pkg in self.doc["packages"]:
            self.assertIn(pkg["name"], entries, f"no verificado en catalogo: {pkg['name']}")
            entry = entries[pkg["name"]]
            self.assertEqual(entry["source"], pkg["source"])
            self.assertEqual(entry["license_class"], pkg["license_class"])
            self.assertNotEqual(entry["license_class"], "Unknown")

    def test_subprofiles_modular_cpu_gpu_separation(self):
        self.assertIsNotNone(self.subprofiles, "falta profiles/ai-ml/subprofiles.yaml")
        self.assertEqual(PENDING_PATH.is_file(), True)
        errors = validate_subprofiles_doc(self.subprofiles, self.doc, self.catalog_entries)
        self.assertEqual(errors, [])
        by_id = {s["id"]: s for s in self.subprofiles["subprofiles"]}
        self.assertEqual(len(by_id), 8)
        # CPU sin paquetes GPU ni drivers; GPU sin paquetes activos y sin driver automatico
        for sid in CPU_SUBPROFILES:
            for pkg in by_id[sid]["packages"]:
                self.assertFalse(is_gpu_protected(pkg["name"]), pkg["name"])
        for sid in GPU_SUBPROFILES:
            self.assertEqual(by_id[sid]["packages"], [])
            self.assertIs(by_id[sid]["driver_auto_install"], False)
            self.assertIs(by_id[sid]["requires_hardware_validation"], True)
        self.assertIn("consentimiento", " ".join(by_id["deep-learning"]["warnings"]).lower())
        self.assertIn("GPU", " ".join(by_id["deep-learning"]["warnings"]))
        self.assertIn("consentimiento", " ".join(by_id["gpu-nvidia"]["warnings"]).lower())

    def test_subprofile_negative_mutations_are_rejected(self):
        base = self.subprofiles
        self.assertEqual(validate_subprofiles_doc(base, self.doc, self.catalog_entries), [])
        errors_cases = []

        bad = copy.deepcopy(base)
        bad["subprofiles"][0]["default_enabled"] = True
        errors_cases.append(("default true", bad))

        bad = copy.deepcopy(base)
        bad["subprofiles"][1]["packages"].append(copy.deepcopy(bad["subprofiles"][0]["packages"][0]))
        errors_cases.append(("paquete duplicado", bad))

        bad = copy.deepcopy(base)
        bad["subprofiles"][0]["packages"].append({
            "name": "hip-runtime-amd", "role": "optional", "dependencies": [],
            "hardware_conditions": [], "justification": "gpu en CPU",
        })
        errors_cases.append(("gpu en CPU", bad))

        bad = copy.deepcopy(base)
        bad["subprofiles"][5]["driver_auto_install"] = True
        errors_cases.append(("driver automatico", bad))

        bad = copy.deepcopy(base)
        bad["subprofiles"][5]["packages"] = [{
            "name": "hip-runtime-amd", "role": "required", "dependencies": [],
            "hardware_conditions": [], "justification": "activo en gpu",
        }]
        errors_cases.append(("paquete activo en GPU", bad))

        bad = copy.deepcopy(base)
        bad["subprofiles"][6]["requires_explicit_consent"] = False
        errors_cases.append(("nvidia sin consentimiento", bad))

        bad = copy.deepcopy(base)
        bad["subprofiles"][5]["pending_catalog_packages"].append({
            "name": "python-numpy", "source": "extra", "license_class": "FOSS",
            "reason": "ya verificado",
        })
        errors_cases.append(("pending ya en catalogo", bad))

        bad = copy.deepcopy(base)
        bad["subprofiles"][5]["external_addon"] = "nvidia-gpu-compute"
        errors_cases.append(("addon cruzado", bad))

        for label, mutated in errors_cases:
            with self.subTest(case=label):
                self.assertTrue(validate_subprofiles_doc(mutated, self.doc, self.catalog_entries), label)

    def test_workflows_templates_scripts_and_policy(self):
        self.assertTrue((WORKFLOWS_DIR / "README.md").is_file())
        self.assertTrue((WORKFLOWS_DIR / "lib" / "common.sh").is_file())
        self.assertTrue(WORKFLOW_SCRIPTS.is_file())
        os.access(WORKFLOW_SCRIPTS, os.X_OK) or self.fail("verify_workflows.py no es ejecutable")
        os.access(WORKFLOWS_DIR / "lib" / "common.sh", os.X_OK) or self.fail("common.sh no es ejecutable")
        common = (WORKFLOWS_DIR / "lib" / "common.sh").read_text(encoding="utf-8")
        for token in ("PYTHONNOUSERSITE", "ai_ml_check_not_root", "sys.prefix", "uv venv", "-m venv"):
            self.assertIn(token, common)
        for workflow, spec in WORKFLOWS.items():
            wdir = WORKFLOWS_DIR / workflow
            script = wdir / "create.sh"
            self.assertTrue(script.is_file(), workflow)
            self.assertTrue(os.access(script, os.X_OK), f"{script} no ejecutable")
            script_text = script.read_text(encoding="utf-8")
            for forbidden in ("sudo", "pacman -S", "curl ", "| sh", "| bash"):
                self.assertNotIn(forbidden, script_text, f"comando prohibido en {script}")
            template = wdir / "template"
            actual_files = {
                p.relative_to(template).as_posix()
                for p in template.rglob("*")
                if p.is_file()
            }
            self.assertEqual(
                actual_files, set(spec["files"]),
                f"{workflow}: archivos de plantilla ausentes o inesperados",
            )
            for rel in spec["files"]:
                path = template / rel
                self.assertTrue(path.is_file(), f"{workflow}: falta {rel}")
                self.assertGreater(path.stat().st_size, 0, f"{workflow}: {rel} vacio")
            readme = (template / "README.md").read_text(encoding="utf-8")
            self.assertIn("source .venv/bin/activate", readme)
            self.assertIn("deactivate", readme)
            self.assertTrue("venv" in readme.lower())
            for req_name in spec["pins"]:
                lines = [
                    ln.strip() for ln in (template / req_name).read_text(encoding="utf-8").splitlines()
                    if ln.strip() and not ln.lstrip().startswith("#")
                ]
                self.assertTrue(lines, f"{workflow}: {req_name} sin pines")
                for line in lines:
                    self.assertIn("==", line, f"{workflow}: {req_name} sin pin exacto: {line}")
            if (template / "pyproject.toml").is_file():
                import tomllib

                project = tomllib.loads((template / "pyproject.toml").read_text(encoding="utf-8"))
                self.assertIn("project", project)
                self.assertTrue(project["project"].get("name"))
            if workflow == "jupyter-notebook":
                notebook = json.loads((template / "notebook.ipynb").read_text(encoding="utf-8"))
                self.assertEqual(notebook.get("nbformat"), 4)
                code_cells = [c for c in notebook.get("cells", []) if c.get("cell_type") == "code"]
                self.assertGreaterEqual(len(code_cells), 2)
                joined = "\n".join("".join(c.get("source", [])) for c in code_cells)
                self.assertIn("numpy", joined)
                self.assertIn("default_rng(42)", joined)
            if workflow == "pytorch-project":
                torch_req = (template / "requirements-torch-cpu.txt").read_text(encoding="utf-8")
                self.assertIn("--extra-index-url https://download.pytorch.org/whl/cpu", torch_req)
                self.assertIn("NO instala PyTorch", script_text)
                self.assertIn("Mixed", readme)
                self.assertIn("GPU", readme)
                self.assertIn("consentimiento", readme.lower())
                self.assertIn("pytest.skip", (template / "tests" / "test_smoke.py").read_text(encoding="utf-8"))

        workflows_readme = (WORKFLOWS_DIR / "README.md").read_text(encoding="utf-8")
        for token in (
            "Proyecto Python", "Notebook Jupyter", "Experimento ML",
            "Proyecto PyTorch", "Proyecto Scikit-learn", "uv", "venv",
            "source .venv/bin/activate", "Mixed", "consentimiento",
            "GPU", "--manager uv", "verify_workflows.py",
        ):
            self.assertIn(token, workflows_readme)
        self.assertIn("no se afirma", workflows_readme.lower())

    def test_workflow_template_sources_are_tracked_in_git(self):
        git = shutil.which("git")
        if not git or not (ROOT / ".git").exists():
            self.skipTest("sin checkout git; no se puede comprobar tracking")
        probe = subprocess.run(
            [git, "-C", str(ROOT), "rev-parse", "--is-inside-work-tree"],
            capture_output=True, text=True,
        )
        if probe.returncode != 0:
            self.skipTest("no es arbol de trabajo git")
        expected = []
        for workflow, spec in WORKFLOWS.items():
            expected.extend(
                f"profiles/ai-ml/workflows/{workflow}/template/{rel}"
                for rel in spec["files"]
            )
        tracked = subprocess.run(
            [git, "-C", str(ROOT), "ls-files", "--", *expected],
            capture_output=True, text=True,
        )
        self.assertEqual(tracked.returncode, 0, tracked.stderr)
        tracked_files = set(tracked.stdout.splitlines())
        missing = sorted(set(expected) - tracked_files)
        self.assertEqual(
            missing, [],
            f"archivos de plantillas no versionados (revisar .gitignore src/): {missing}",
        )
        for rel in expected:
            path = ROOT / rel
            self.assertTrue(path.is_file(), rel)
            self.assertGreater(path.stat().st_size, 0, rel)

    def test_no_generated_or_ignored_artifacts_in_profile(self):
        for path in PROFILE_DIR.rglob("*"):
            self.assertNotIn(path.name, {"__pycache__", ".venv", ".pytest_cache"})
            self.assertNotIn(path.suffix.lower(), {".pyc", ".pyo", ".pkg.tar.zst"})

    def test_workflows_verify_real_temp_venvs_offline(self):
        proc = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPTS)],
            cwd=ROOT, capture_output=True, text=True, timeout=180,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for workflow in WORKFLOWS:
            self.assertIn(f"PASS {workflow} manager=venv install=False", proc.stdout)
        self.assertIn("OK: 5 workflows verificados", proc.stdout)
        self.assertIn("isolation-ok", proc.stdout)

    def test_pending_catalog_documents_out_of_catalog_proposals(self):
        text = PENDING_PATH.read_text(encoding="utf-8")
        for token in ("pending_request", "not_admissible_unknown", "not_admissible_aur",
                      "python-pytorch-rocm", "python-pytorch-cuda", "python-pytorch-xpu",
                      "rocm-hip-sdk", "python-jax", "anaconda", "pendientes"):
            self.assertIn(token, text)
        for name in ("python-pytorch-rocm", "python-pytorch-cuda", "python-pytorch-xpu"):
            self.assertNotIn(name, self.by_name)
            self.assertNotIn(name, self.catalog_entries)


if __name__ == "__main__":
    unittest.main()
