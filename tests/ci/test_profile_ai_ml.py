#!/usr/bin/env python3
"""Contrato autocontenido del perfil AI/ML (Agent 5) para zankouria-packages.

No depende del validador central de Agente 1: replica las reglas del contrato
v1.0 que aplican a profiles/ai-ml/profile.yaml y sus documentos. Si el catalogo
verificado o el validador central ya existen en el checkout, tambien verifica
coherencia con el catalogo.
"""

import copy
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIR = ROOT / "profiles" / "ai-ml"
PROFILE_PATH = PROFILE_DIR / "profile.yaml"
CATALOG_PATH = ROOT / "profiles" / "catalog" / "verified-packages.yaml"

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


class ProfileAiMlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = PROFILE_PATH.read_text(encoding="utf-8")
        cls.doc = yaml.safe_load(cls.raw)
        cls.by_name = {p["name"]: p for p in cls.doc["packages"]}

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
        self.assertGreaterEqual(len(names), 10)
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
        self.assertTrue(any("profiles/ai-ml/README.md" == d for d in docs))
        self.assertTrue(any("profiles/ai-ml/COMPATIBILITY.md" == d for d in docs))
        self.assertTrue(any("profiles/ai-ml/LICENSES.md" == d for d in docs))
        compat = (PROFILE_DIR / "COMPATIBILITY.md").read_text(encoding="utf-8")
        lic = (PROFILE_DIR / "LICENSES.md").read_text(encoding="utf-8")
        readme = (PROFILE_DIR / "README.md").read_text(encoding="utf-8")
        for token in ("3.14.10", "venv", "uv", "pixi", "contenedores",
                      "3.9-3.12", "JAX", "AUR", "ROCm", "CUDA", "Intel",
                      "Turing", "gfx"):
            self.assertIn(token, compat)
        for token in ("FOSS", "Mixed", "Proprietary", "Unknown",
                      "intel-oneapi", "redistribucion"):
            self.assertIn(token, lic)
        for group in ("ai-base-cpu", "ml-frameworks", "deep-learning",
                      "ai-research-tools", "ai-dev-toolchain"):
            self.assertIn(group, readme)
        flat_compat = " ".join(compat.lower().split())
        self.assertIn("no se verifico empiricamente en hardware gpu", flat_compat)

    def test_warnings_required_for_mixed_packages(self):
        mixed = [p for p in self.doc["packages"] if p["license_class"] == "Mixed"]
        self.assertTrue(mixed, "se esperaba al menos un paquete Mixed opt-in")
        warnings = "\n".join(self.doc["warnings"]).lower()
        self.assertTrue(warnings.strip())
        self.assertIn("consentimiento", warnings)
        self.assertIn("propietari", warnings)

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
        if not CATALOG_PATH.is_file():
            return
        catalog = yaml.safe_load(CATALOG_PATH.read_text(encoding="utf-8"))
        entries = {p["name"]: p for p in catalog.get("packages", [])}
        for pkg in self.doc["packages"]:
            self.assertIn(pkg["name"], entries, f"no verificado en catalogo: {pkg['name']}")
            entry = entries[pkg["name"]]
            self.assertEqual(entry["source"], pkg["source"])
            self.assertEqual(entry["license_class"], pkg["license_class"])


if __name__ == "__main__":
    unittest.main()
