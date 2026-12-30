#!/usr/bin/env python3
"""Contrato estatico del perfil local-llm (contrato comun perfiles v1.0).

Requiere PyYAML (en Arch `python-yaml`; instalado por CI y presente en local).
Autocontenido: no depende de que existan los archivos centrales del contrato
aun no integrados en esta rama. Si `profiles/validate_profiles.py` y el catalogo
central existen, tambien ejecuta esa validacion como prueba de integracion.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIR = ROOT / "profiles" / "local-llm"
PROFILE_FILE = PROFILE_DIR / "profile.yaml"
CATALOG_FILE = PROFILE_DIR / "catalog.yaml"
SUBGROUPS_FILE = PROFILE_DIR / "subgroups.yaml"
MODELS_DIR = PROFILE_DIR / "models"
DOCS_DIR = PROFILE_DIR / "docs"
CENTRAL_VALIDATOR = ROOT / "profiles" / "validate_profiles.py"
CENTRAL_CATALOG = ROOT / "profiles" / "catalog" / "verified-packages.yaml"

PROFILE_KEYS = {
    "schema_version",
    "id",
    "name",
    "description",
    "kind",
    "default_enabled",
    "depends_on",
    "conflicts_with",
    "packages",
    "hardware_requirements",
    "warnings",
    "documentation",
}
PACKAGE_KEYS = {
    "name",
    "source",
    "license_class",
    "role",
    "dependencies",
    "hardware_conditions",
    "justification",
}
HARDWARE_KEYS = {
    "architectures",
    "min_ram_gb",
    "min_disk_gb",
    "requires_gpu",
    "gpu_vendors",
    "notes",
}
OFFICIAL_SOURCES = {"core", "extra", "multilib", "zankouria"}
LICENSE_CLASSES = {"FOSS", "Mixed", "Proprietary", "Unknown"}
ROLES = {"required", "recommended", "optional"}
WEIGHT_SUFFIXES = {".gguf", ".safetensors", ".bin", ".pt", ".pth", ".onnx", ".ckpt", ".pkl"}
ALLOWED_SUFFIXES = {".yaml", ".yml", ".md", ".json", ".py", ".env", ".conf"}
GPU_PROTECTED = (
    r"^nvidia(?:-|$)",
    r"^lib32-nvidia(?:-|$)",
    r"^cuda(?:-|$)",
    r"^cudnn(?:-|$)",
    r"^cudss(?:-|$)",
    r"^cutensor(?:-|$)",
    r"^tensorrt(?:-|$)",
    r"^opencl-nvidia$",
    r"^lib32-opencl-nvidia$",
    r"^rocm(?:-|$)",
    r"^hip(?:-|$)",
    r"^rocminfo$",
    r"^amdsmi$",
    r"^hsa-rocr$",
    r"^comgr$",
    r"^miopen(?:-|$)",
    r"^rocblas(?:-|$)",
    r"^rocfft(?:-|$)",
    r"^rocsolver(?:-|$)",
    r"^rocsparse(?:-|$)",
    r"^roctracer(?:-|$)",
    r"^rocprofiler(?:-|$)",
    r"^intel-compute-runtime(?:-|$)",
    r"^intel-oneapi(?:-|$)",
    r"^level-zero(?:-|$)",
    r"^oneapi(?:-|$)",
    r"^intel-pti(?:-|$)",
    r"^intel-level-zero(?:-|$)",
    r"^intel-opencl(?:-|$)",
)


def load_yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def parse_dropin_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    section = None
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section != "Service":
            raise AssertionError(f"{path}:{lineno}: linea fuera de [Service]: {raw!r}")
        if not (line.startswith("Environment=") and line.endswith('"')):
            raise AssertionError(f"{path}:{lineno}: linea no permitida: {raw!r}")
        assignment = line[len("Environment=") + 1 : -1]
        key, sep, value = assignment.partition("=")
        if not sep or not key or not value or key in values:
            raise AssertionError(f"{path}:{lineno}: asignacion invalida: {raw!r}")
        values[key] = value
    return values


class LocalLlmProfileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = load_yaml(PROFILE_FILE)
        cls.catalog = load_yaml(CATALOG_FILE)
        cls.subgroups = load_yaml(SUBGROUPS_FILE)
        cls.sources = load_yaml(PROFILE_DIR / "sources.yaml")

    def test_profile_contract_fields(self):
        self.assertEqual(self.profile["schema_version"], "1.0")
        self.assertEqual(self.profile["id"], "local-llm")
        self.assertEqual(self.profile["kind"], "local-llm")
        self.assertIs(self.profile["default_enabled"], False)
        self.assertEqual(self.profile["depends_on"], ["base"])
        self.assertEqual(self.profile["conflicts_with"], [])
        self.assertNotIn("gpu_addon", self.profile)
        self.assertEqual(set(self.profile), PROFILE_KEYS)
        self.assertGreaterEqual(len(self.profile["packages"]), 1)

        hardware = self.profile["hardware_requirements"]
        self.assertEqual(set(hardware), HARDWARE_KEYS)
        self.assertEqual(hardware["architectures"], ["x86_64"])
        self.assertIs(hardware["requires_gpu"], False)
        self.assertEqual(hardware["gpu_vendors"], [])
        self.assertGreaterEqual(hardware["min_ram_gb"], 0)
        self.assertGreaterEqual(hardware["min_disk_gb"], 0)
        self.assertTrue(hardware["notes"])
        self.assertTrue(self.profile["warnings"])
        self.assertTrue(all(isinstance(w, str) and w.strip() for w in self.profile["warnings"]))
        self.assertTrue(self.profile["documentation"])

        names = set()
        for pkg in self.profile["packages"]:
            self.assertEqual(set(pkg), PACKAGE_KEYS)
            self.assertNotIn(pkg["name"], names)
            names.add(pkg["name"])
            self.assertIn(pkg["source"], OFFICIAL_SOURCES)
            self.assertIn(pkg["license_class"], {"FOSS", "Mixed", "Proprietary"})
            self.assertIn(pkg["role"], ROLES)
            self.assertNotEqual(pkg["source"], "AUR revisado")
            self.assertIsInstance(pkg["dependencies"], list)
            self.assertIsInstance(pkg["hardware_conditions"], list)
            self.assertTrue(pkg["justification"].strip())
            for pattern in GPU_PROTECTED:
                self.assertIsNone(
                    re.search(pattern, pkg["name"]),
                    f"paquete GPU protegido fuera de gpu-compute: {pkg['name']}",
                )
        self.assertEqual(names, {"llama-cpp", "ollama"})
        self.assertTrue(self.profile["documentation"])
        for doc in self.profile["documentation"]:
            self.assertFalse(doc.startswith("/") or ".." in Path(doc).parts)
            self.assertTrue((ROOT / doc).exists(), f"documentacion inexistente: {doc}")

    def test_active_packages_match_catalog_and_are_foss(self):
        catalog = self.catalog
        by_name = {}
        for entry in catalog["packages"]:
            self.assertNotIn(entry["name"], by_name)
            by_name[entry["name"]] = entry
        self.assertEqual(catalog["checked_at"], "2026-12-17")
        for pkg in self.profile["packages"]:
            entry = by_name.get(pkg["name"])
            self.assertIsNotNone(entry, f"{pkg['name']} ausente del catalogo local")
            self.assertEqual(pkg["source"], entry["source"])
            self.assertEqual(pkg["license_class"], entry["license_class"])
            self.assertEqual(pkg["role"], entry["role"])
            self.assertEqual(entry["license_class"], "FOSS")
            self.assertTrue(entry["in_active_profile"])
            self.assertTrue(entry["license_raw"])
            self.assertRegex(entry["url"], r"^https://archlinux\.org/packages/")
            self.assertEqual(entry["checked_at"], "2026-12-17")
        for name in ("llama-cpp", "ollama"):
            self.assertIn(name, by_name)

    def test_licenses_and_source_provenance_not_invented(self):
        catalog = self.catalog
        self.assertEqual(catalog["schema_version"], "1.0")
        self.assertEqual(catalog["profile_id"], "local-llm")
        self.assertEqual(set(catalog["sources"][0]) >= {"name", "url", "accessed"}, True)
        self.assertIn("2026-12-17", str(self.sources))
        for entry in catalog["packages"]:
            self.assertIn(entry["license_class"], {"FOSS", "Mixed", "Proprietary"})
            self.assertNotIn(entry["license_class"], {"Unknown"})
            self.assertIn(entry["license_class_effective"], {"FOSS", "Mixed", "Proprietary"})
            self.assertTrue(entry["license_raw"])
            self.assertTrue(entry["version_checked"])
            self.assertTrue(entry["url"].startswith("https://"))
            self.assertIsInstance(entry["in_active_profile"], bool)
            if entry["in_active_profile"]:
                self.assertIs(entry.get("role") in ROLES, True)
                self.assertIn(entry["license_class"], {"FOSS", "Mixed", "Proprietary"})
        # Paquetes activos declarados en profile.yaml deben ser los unicos
        # "in_active_profile" con role de seleccion; ggml es dependencia activa.
        active_names = {e["name"] for e in catalog["packages"] if e["in_active_profile"]}
        self.assertTrue({"llama-cpp", "ollama", "ggml"} <= active_names)
        self.assertTrue(active_names <= {"llama-cpp", "ollama", "ggml"})
        for name in ("open-webui", "lmstudio-bin", "python-vllm-cuda"):
            self.assertNotIn(name, active_names)
            aur = next((e for e in catalog["aur_evaluated_not_included"] if e["name"] == name), None)
            self.assertIsNotNone(aur)
            self.assertIs(aur["in_active_profile"], False)
            self.assertNotIn(name, {p["name"] for p in self.profile["packages"]})
        # El catalogo activo no admite AUR ni Unknown.
        for entry in catalog["packages"]:
            self.assertIn(entry["source"], OFFICIAL_SOURCES)
            self.assertNotIn(entry["license_class"], {"Unknown"})

    def test_subgroups_distinguish_cpu_gpu_and_capabilities(self):
        doc = self.subgroups
        self.assertEqual(doc["profile_id"], "local-llm")
        self.assertIs(doc["driver_auto_install"], False)
        self.assertIs(doc["model_auto_download"], False)
        self.assertIs(doc["service_auto_enable"], False)
        ids = []
        for sg in doc["subgroups"]:
            self.assertNotIn(sg["id"], ids)
            ids.append(sg["id"])
        required_capabilities = {
            "cpu-inference",
            "gpu-nvidia",
            "gpu-amd",
            "gpu-intel",
            "gpu-vulkan",
            "quantization-and-evaluation",
            "model-management",
            "local-api",
            "web-ui",
        }
        self.assertEqual({sg["capability"] for sg in doc["subgroups"]}, required_capabilities)
        active = [sg for sg in doc["subgroups"] if sg["in_active_profile"]]
        self.assertTrue(active)
        for sg in active:
            self.assertEqual(sg["status"] in {"active-in-profile", "active-capability"}, True)
            for pkg in sg.get("packages_active", []):
                self.assertIn(pkg, {p["name"] for p in self.profile["packages"]} | {"ggml"})
        gpu = [sg for sg in doc["subgroups"] if sg["capability"].startswith("gpu-")]
        self.assertGreaterEqual(len(gpu), 4)
        for sg in gpu:
            self.assertIs(sg["in_active_profile"], False)
            self.assertIs(sg["driver_auto_install"], False)
            self.assertEqual(sg["packages_active"], [])
            self.assertTrue(sg.get("external_addon") or sg["capability"] == "gpu-vulkan")
            for name in sg.get("packages_prerequisites_manual", []):
                self.assertTrue(any(e["name"] == name for e in self.catalog["packages"]))
        web = next(sg for sg in doc["subgroups"] if sg["capability"] == "web-ui")
        self.assertIs(web["in_active_profile"], False)
        self.assertEqual(web["status"], "not-included")
        self.assertNotIn("open-webui", {p["name"] for p in self.profile["packages"]})
        for sg in doc["subgroups"]:
            for key in ("packages_active", "packages_complement", "packages_complement_pending_catalog"):
                vals = sg.get(key, [])
                self.assertEqual(len(vals), len(set(vals)), f"duplicados en {sg['id']}.{key}")
                for name in vals:
                    self.assertTrue(
                        any(e["name"] == name for e in self.catalog["packages"]),
                        f"{name} no esta en el inventario local",
                    )

    def test_no_weights_no_silent_downloads_and_metadata_schema(self):
        files = [p for p in PROFILE_DIR.rglob("*") if p.is_file()]
        self.assertTrue(files)
        for path in files:
            self.assertNotIn(path.suffix.lower(), WEIGHT_SUFFIXES, f"peso inesperado: {path}")
            self.assertIn(path.suffix.lower(), ALLOWED_SUFFIXES, f"archivo no permitido: {path}")
        schema = json.loads((MODELS_DIR / "model-metadata.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertTrue(schema["$id"].startswith("urn:zankouria:"))
        self.assertIs(schema["additionalProperties"], False)
        required = set(schema["required"])
        self.assertTrue(
            {
                "id",
                "format",
                "quantization",
                "source",
                "size_bytes",
                "license",
                "checksum",
                "provenance",
                "available",
                "recommended_hardware",
            }
            <= required
        )
        props = schema["properties"]
        self.assertIn("gguf", props["format"]["enum"])
        self.assertIn("available", props)
        self.assertIn("recommended_hardware", props)
        self.assertIn("sha256", props["checksum"]["properties"]["algorithm"]["const"])
        self.assertIn("license", props)
        self.assertIn("size_bytes", props)
        example = json.loads((MODELS_DIR / "example-metadata.json").read_text(encoding="utf-8"))
        self.assertTrue(required <= set(example))
        self.assertIs(example["available"], False)
        self.assertTrue(example["unavailable_reason"].strip())
        self.assertEqual(example["checksum"]["algorithm"], "sha256")
        self.assertRegex(example["checksum"]["value"], r"^[0-9a-f]{64}$")
        self.assertIs(example["license"]["redistribution_allowed"], False)
        self.assertNotIn("artifact_url", example["source"])
        self.assertNotIn("model_card_url", example["source"])
        self.assertNotIn("url", example["license"])
        self.assertIn("min_ram_gb", example["recommended_hardware"])
        self.assertNotIn("download", json.dumps(example).lower().replace("model-card", ""))
        # Sin URLs ficticias .invalid en el perfil (ni plantillas ni fixture).
        for profile_file in files:
            if profile_file.suffix.lower() in {".md", ".json", ".yaml", ".yml", ".env"}:
                text = profile_file.read_text(encoding="utf-8")
                self.assertIsNone(
                    re.search(r"https?://[^\"'\s)]*\.invalid", text),
                    f"URL .invalid en {profile_file}",
                )
        docs = "\n".join(
            p.read_text(encoding="utf-8") for p in DOCS_DIR.glob("*.md")
        )
        self.assertIn("no se incluyen pesos", docs.lower())
        self.assertIn("descargas silenciosas", docs.lower())
        self.assertIn("sha256", docs.lower())
        self.assertIn("redistribution_allowed", docs)
        self.assertIn("licencia de los pesos es independiente", docs.lower())

    def test_security_loopback_and_services_not_auto_enabled(self):
        docs = "\n".join(p.read_text(encoding="utf-8") for p in DOCS_DIR.glob("*.md"))
        self.assertIn("127.0.0.1", docs)
        self.assertIn("11434", docs)
        self.assertIn("8080", docs)
        self.assertIn("0.0.0.0", docs)
        self.assertIn("no expone", docs.lower())
        self.assertIn("no habilita", docs.lower())
        self.assertIn("systemctl enable", docs)
        self.assertIn("desactivado por defecto", docs.lower())
        self.assertIn("no se descargan", docs.lower())
        self.assertIn("systemd/ollama.service.d/10-loopback.conf", docs)
        self.assertIn("systemd/llama-server.service.d/10-loopback.conf", docs)
        self.assertIn("OLLAMA_HOST=127.0.0.1:11434", docs)
        self.assertIn("LLAMA_ARG_HOST=127.0.0.1", docs)
        self.assertIn("systemctl show", docs)
        self.assertNotIn("confia en el valor por defecto", docs)
        local_api = next(
            sg for sg in self.subgroups["subgroups"] if sg["capability"] == "local-api"
        )
        self.assertEqual(local_api["defaults"]["bind"], "127.0.0.1")
        self.assertIs(local_api["defaults"]["expose_all_interfaces"], False)
        self.assertIs(local_api["defaults"]["service_auto_enable"], False)
        model_mgmt = next(
            sg for sg in self.subgroups["subgroups"] if sg["capability"] == "model-management"
        )
        self.assertIs(model_mgmt["controls"]["download_automatic"], False)
        self.assertIs(self.profile["default_enabled"], False)
        self.assertIs(self.subgroups["driver_auto_install"], False)

    def test_systemd_dropin_templates_force_loopback(self):
        systemd_dir = PROFILE_DIR / "config" / "systemd"
        expected = {
            "ollama.service.d/10-loopback.conf": {"OLLAMA_HOST": "127.0.0.1:11434"},
            "llama-server.service.d/10-loopback.conf": {
                "LLAMA_ARG_HOST": "127.0.0.1",
                "LLAMA_ARG_PORT": "8080",
            },
        }
        found = {
            path.relative_to(systemd_dir).as_posix(): parse_dropin_env(path)
            for path in sorted(systemd_dir.rglob("*.conf"))
        }
        self.assertEqual(found, expected)
        self.assertEqual(list(PROFILE_DIR.rglob("*.service")), [])
        for rel, assignments in expected.items():
            path = systemd_dir / rel
            text = path.read_text(encoding="utf-8")
            for forbidden in ("[Install]", "WantedBy=", "ExecStart=", "0.0.0.0"):
                self.assertNotIn(forbidden, text, str(path))
            for value in assignments.values():
                self.assertNotIn("0.0.0.0", value)
                self.assertNotIn("::", value)
                self.assertNotIn("*", value)

    def test_no_non_loopback_bind_in_profile_config(self):
        candidates = [
            PROFILE_DIR / "profile.yaml",
            PROFILE_DIR / "subgroups.yaml",
            PROFILE_DIR / "catalog.yaml",
            *sorted((PROFILE_DIR / "config").rglob("*")),
            *sorted((PROFILE_DIR / "tools").glob("*.py")),
        ]
        for path in candidates:
            if not path.is_file() or path.name == "README.md":
                continue
            text = path.read_text(encoding="utf-8")
            for forbidden in (
                "OLLAMA_HOST=0.0.0.0",
                "LLAMA_ARG_HOST=0.0.0.0",
                "--host 0.0.0.0",
                "--host=0.0.0.0",
            ):
                self.assertNotIn(forbidden, text, f"{path}: {forbidden}")

    def test_central_validator_if_integrated(self):
        if not (CENTRAL_VALIDATOR.exists() and CENTRAL_CATALOG.exists()):
            self.skipTest("contrato central aun no integrado en esta rama")
        result = subprocess.run(
            [sys.executable, str(CENTRAL_VALIDATOR), "validate"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
