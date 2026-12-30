#!/usr/bin/env python3
"""Validador y resolutor central fail-closed del contrato de perfiles Zankouria v1.0.

Única autoridad sobre schema, catálogo verificado, dependencias, conflictos,
licencias/procedencia, hardware, arquitectura, GPU, AUR, opcionales, multilib,
repositorios/firmas y estado/plan. La CLI (`zankouria-cli`) lo consume desde
`/usr/share/zankouria/profiles/validate_profiles.py`; no duplica reglas.

Requiere Python 3 y PyYAML. Cualquier error de schema, licencia, catálogo,
dependencia, composición o estado se rechaza con `ProfileError(code, message)`
y exit 1; nunca se infiere ni completa metadata ausente.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - fail-closed si falta PyYAML
    yaml = None

CONTRACT_VERSION = "1.0"
SUPPORTED_SCHEMA_VERSIONS = frozenset({"1.0"})
DEFAULT_PROFILES_ROOT = "/usr/share/zankouria/profiles"
DEFAULT_STATE_PATH = "/var/lib/zankouria/profiles/state.json"
DEFAULT_SELECTION_PATH = "/etc/zankouria/profile-selection.json"
PROFILE_KINDS = (
    "base",
    "development",
    "ai-ml",
    "data-engineering",
    "local-llm",
    "gaming",
    "gpu-compute",
)
ROLES = ("required", "recommended", "optional")
ROLE_RANK = {"required": 3, "recommended": 2, "optional": 1}
SOURCES = ("core", "extra", "multilib", "zankouria", "AUR revisado", "upstream")
CATALOG_SOURCES = ("core", "extra", "multilib", "zankouria", "upstream")
LICENSE_CLASSES = ("FOSS", "Mixed", "Proprietary", "Unknown")
CATALOG_LICENSE_CLASSES = ("FOSS", "Mixed", "Proprietary")
NONFREE_CLASSES = ("Mixed", "Proprietary")
BASE_NONFREE_EXCEPTIONS = frozenset({"linux-firmware", "intel-ucode", "amd-ucode"})
FIRMWARE_MICROCODE_PACKAGES = BASE_NONFREE_EXCEPTIONS
SYSTEM_DEPENDENCY_PACKAGES = frozenset(
    {"networkmanager", "wpa_supplicant", "bluez", "bluez-utils", "plasma-nm", "bluedevil"}
)
COMPOSITION_SCOPE_NOTE = (
    "Alcance de la composición: solo paquetes declarados en el manifiesto/catálogo; "
    "Base declara explícitamente las dependencias de sistema de zankouria-base, "
    "linux-firmware (Mixed, excepción de firmware FOSS_POLICY) y los microcódigos "
    "condicionales intel-ucode/amd-ucode (Proprietary; máximo uno por CPU en "
    "hardware físico, ninguno en invitados). No resuelve el cierre transitivo de "
    "pacman ni dependencias no declaradas; no etiqueta como FOSS lo Mixed/Proprietary."
)
BASE_COMPOSITION_CAVEAT = (
    "Base declara las dependencias reales de zankouria-base y firefox como "
    "navegador predeterminado: 15 paquetes FOSS y "
    "linux-firmware (Mixed: firmware por fabricante con licencias no libres/WHENCE; "
    "excepción documentada en FOSS_POLICY), y ofrece microcódigos "
    "intel-ucode/amd-ucode (Proprietary, opcionales) condicionados por CPU "
    "(máximo uno en hardware físico; ninguno en invitados). No es un perfil "
    "FOSS-only efectivo."
)
GPU_VENDORS = ("amd", "intel", "nvidia")
COMPUTE_STACKS = ("rocm", "cuda", "oneapi")
GPU_STACKS = {"amd": "rocm", "nvidia": "cuda", "intel": "oneapi"}
PACMAN_SOURCES = ("core", "extra", "multilib", "zankouria")

ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PACKAGE_RE = re.compile(r"^[a-z0-9][a-z0-9@._+-]*$")
ARCH_RE = re.compile(r"^[a-z0-9_]+$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$")

PROFILE_REQUIRED = {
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
PROFILE_OPTIONAL = {"gpu_addon"}
PACKAGE_REQUIRED = {
    "name",
    "source",
    "license_class",
    "role",
    "dependencies",
    "hardware_conditions",
    "justification",
}
HARDWARE_REQUIRED = {
    "architectures",
    "min_ram_gb",
    "min_disk_gb",
    "requires_gpu",
    "gpu_vendors",
    "notes",
}
GPU_ADDON_REQUIRED = {
    "vendor",
    "compute_stack",
    "driver_auto_install",
    "requires_explicit_consent",
    "driver_packages",
}
CATALOG_REQUIRED = {"schema_version", "checked_at", "sources", "packages"}
CATALOG_PACKAGE_REQUIRED = {
    "name",
    "source",
    "license_class",
    "license_raw",
    "version_checked",
    "checked_at",
    "url",
    "installed_size_bytes",
}
CATALOG_PACKAGE_OPTIONAL = {"notes"}
CATALOG_SOURCE_REQUIRED = {"name", "url", "accessed"}
STATE_TOP_REQUIRED = {"schema_version", "kind", "updated_at", "profiles"}
STATE_RECORD_REQUIRED = {
    "status",
    "created_at",
    "updated_at",
    "requested_profile",
    "selection",
    "packages",
    "package_roles",
    "optional_selected",
    "options",
    "consent",
    "transaction",
    "verification",
}
STATE_CONSENT_REQUIRED = {
    "plan_confirmed",
    "mixed_accepted",
    "proprietary_accepted",
    "accepted_at",
    "packages",
}
STATE_TRANSACTION_REQUIRED = {
    "backend",
    "status",
    "returncode",
    "started_at",
    "finished_at",
    "error",
}
STATE_VERIFICATION_REQUIRED = {"checked_at", "present", "missing"}
SELECTION_REQUIRED = {
    "schema_version",
    "kind",
    "status",
    "source",
    "created_at",
    "profiles",
    "options",
    "notes",
}

# Paquetes de driver/acelerador GPU protegidos por vendor. Solo se admiten en
# add-ons kind: gpu-compute del vendor correspondiente (nunca en Base/perfiles
# de software), y dentro del add-on solo del mismo vendor (coherencia M-07).
GPU_PROTECTED_PATTERNS = {
    "nvidia": (
        re.compile(r"^nvidia(?:-|$)"),
        re.compile(r"^lib32-nvidia(?:-|$)"),
        re.compile(r"^cuda(?:-|$)"),
        re.compile(r"^cudnn(?:-|$)"),
        re.compile(r"^cudss(?:-|$)"),
        re.compile(r"^cutensor(?:-|$)"),
        re.compile(r"^tensorrt(?:-|$)"),
        re.compile(r"^opencl-nvidia$"),
        re.compile(r"^lib32-opencl-nvidia$"),
        re.compile(r"^nccl$"),
    ),
    "amd": (
        re.compile(r"^rocm(?:-|$)"),
        re.compile(r"^hip(?:-|$)"),
        re.compile(r"^rocminfo$"),
        re.compile(r"^amdsmi$"),
        re.compile(r"^hsa-rocr$"),
        re.compile(r"^comgr$"),
        re.compile(r"^miopen(?:-|$)"),
        re.compile(r"^rocblas(?:-|$)"),
        re.compile(r"^rocfft(?:-|$)"),
        re.compile(r"^rocsolver(?:-|$)"),
        re.compile(r"^rocsparse(?:-|$)"),
        re.compile(r"^roctracer(?:-|$)"),
        re.compile(r"^rocprofiler(?:-|$)"),
    ),
    "intel": (
        re.compile(r"^intel-compute-runtime(?:-|$)"),
        re.compile(r"^intel-oneapi(?:-|$)"),
        re.compile(r"^level-zero(?:-|$)"),
        re.compile(r"^oneapi(?:-|$)"),
        re.compile(r"^intel-pti(?:-|$)"),
        re.compile(r"^intel-level-zero(?:-|$)"),
        re.compile(r"^intel-opencl(?:-|$)"),
    ),
}


class ProfileError(Exception):
    """Error de contrato; el mensaje siempre indica el código fail-closed."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_nonempty_str(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_keys(obj: dict, required: set[str], optional: set[str], where: str) -> None:
    if not isinstance(obj, dict):
        raise ProfileError("SCHEMA_TYPE", f"{where}: se esperaba un objeto")
    missing = sorted(required - set(obj))
    if missing:
        raise ProfileError("SCHEMA_REQUIRED_FIELD", f"{where}: faltan campos {missing}")
    extra = sorted(set(obj) - required - optional)
    if extra:
        raise ProfileError("SCHEMA_UNKNOWN_FIELD", f"{where}: campos no permitidos {extra}")


def _check_string_list(
    value, where: str, *, code: str = "SCHEMA_TYPE", allow_empty: bool = True
) -> list[str]:
    if not isinstance(value, list):
        raise ProfileError(code, f"{where}: se esperaba una lista")
    if not allow_empty and not value:
        raise ProfileError(code, f"{where}: no puede estar vacía")
    seen = set()
    for item in value:
        if not _is_nonempty_str(item):
            raise ProfileError(code, f"{where}: elementos deben ser strings no vacíos")
        if item in seen:
            raise ProfileError("DUPLICATE_ENTRY", f"{where}: entrada duplicada {item!r}")
        seen.add(item)
    return value


def _check_id_list(value, where: str) -> list[str]:
    items = _check_string_list(value, where)
    for item in items:
        if not ID_RE.fullmatch(item):
            raise ProfileError("INVALID_ID", f"{where}: id inválido {item!r}")
    return items


def _check_date(value, where: str) -> str:
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        raise ProfileError("SCHEMA_TYPE", f"{where}: fecha YYYY-MM-DD inválida")
    return value


def _check_url(value, where: str) -> str:
    if not isinstance(value, str) or not value.startswith("https://"):
        raise ProfileError("SCHEMA_TYPE", f"{where}: se esperaba URL https://")
    return value


def _check_timestamp(value, where: str, *, allow_empty: bool = False) -> str:
    if allow_empty and value == "":
        return value
    if not isinstance(value, str) or not TIMESTAMP_RE.fullmatch(value):
        raise ProfileError("SCHEMA_TYPE", f"{where}: timestamp ISO-8601 UTC inválido")
    return value


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _yaml_load(path: Path):
    if yaml is None:
        raise ProfileError("YAML_UNAVAILABLE", "PyYAML no está instalado; validación fail-closed (instala python-yaml)")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProfileError("FILE_UNREADABLE", f"{path}: {exc}") from exc
    try:
        doc = yaml.safe_load(text)
    except Exception as exc:  # yaml.YAMLError u otro fallo de parseo
        raise ProfileError("YAML_INVALID", f"{path}: {exc}") from exc
    if not isinstance(doc, dict):
        raise ProfileError("SCHEMA_TYPE", f"{path}: la raíz debe ser un objeto YAML")
    return doc


def validate_catalog_document(doc: dict) -> dict[str, dict]:
    """Valida el documento de catálogo y devuelve el índice por nombre."""
    _check_keys(doc, CATALOG_REQUIRED, set(), "catalog")
    if doc["schema_version"] != CONTRACT_VERSION:
        raise ProfileError(
            "UNSUPPORTED_SCHEMA_VERSION",
            f"catalog: schema_version {doc['schema_version']!r} no soportada; esperada {CONTRACT_VERSION!r}",
        )
    _check_date(doc["checked_at"], "catalog.checked_at")
    sources = doc["sources"]
    if not isinstance(sources, list) or not sources:
        raise ProfileError("SCHEMA_TYPE", "catalog.sources: lista no vacía requerida")
    for idx, src in enumerate(sources):
        _check_keys(src, CATALOG_SOURCE_REQUIRED, set(), f"catalog.sources[{idx}]")
        if not _is_nonempty_str(src["name"]):
            raise ProfileError("SCHEMA_TYPE", f"catalog.sources[{idx}].name inválido")
        _check_url(src["url"], f"catalog.sources[{idx}].url")
        _check_date(src["accessed"], f"catalog.sources[{idx}].accessed")

    packages = doc["packages"]
    if not isinstance(packages, list) or not packages:
        raise ProfileError("SCHEMA_TYPE", "catalog.packages: lista no vacía requerida")
    entries: dict[str, dict] = {}
    for idx, entry in enumerate(packages):
        where = f"catalog.packages[{idx}]"
        _check_keys(entry, CATALOG_PACKAGE_REQUIRED, CATALOG_PACKAGE_OPTIONAL, where)
        name = entry["name"]
        if not isinstance(name, str) or not PACKAGE_RE.fullmatch(name):
            raise ProfileError("INVALID_PACKAGE_NAME", f"{where}: nombre inválido {name!r}")
        if name in entries:
            raise ProfileError("DUPLICATE_CATALOG_PACKAGE", f"catálogo: paquete duplicado {name!r}")
        if entry["source"] not in CATALOG_SOURCES:
            raise ProfileError(
                "CATALOG_SOURCE_INVALID",
                f"{where} ({name}): source {entry['source']!r} no admitido en catálogo verificado",
            )
        lclass = entry["license_class"]
        if lclass not in CATALOG_LICENSE_CLASSES:
            raise ProfileError(
                "CATALOG_LICENSE_INVALID",
                f"{where} ({name}): license_class debe ser FOSS/Mixed/Proprietary, no {lclass!r}",
            )
        raw = entry["license_raw"]
        if not isinstance(raw, list) or not raw or not all(_is_nonempty_str(x) for x in raw):
            raise ProfileError("SCHEMA_TYPE", f"{where} ({name}): license_raw inválido")
        if not _is_nonempty_str(entry["version_checked"]):
            raise ProfileError("SCHEMA_TYPE", f"{where} ({name}): version_checked inválido")
        _check_date(entry["checked_at"], f"{where}.checked_at")
        _check_url(entry["url"], f"{where}.url")
        size = entry["installed_size_bytes"]
        if size is not None and (
            not isinstance(size, int) or isinstance(size, bool) or size < 0
        ):
            raise ProfileError("SCHEMA_TYPE", f"{where} ({name}): installed_size_bytes inválido")
        notes = entry.get("notes", "")
        if not isinstance(notes, str):
            raise ProfileError("SCHEMA_TYPE", f"{where} ({name}): notes debe ser string")
        entries[name] = entry
    return entries


def load_catalog(path: Path | str) -> dict[str, dict]:
    catalog_path = Path(path)
    if not catalog_path.is_file():
        raise ProfileError(
            "CATALOG_MISSING",
            f"no se encontró catálogo verificado en {catalog_path}; "
            "instala el paquete zankouria-profiles o usa --profiles-root",
        )
    doc = _yaml_load(catalog_path)
    return validate_catalog_document(doc)


def _validate_hardware(hr, where: str) -> None:
    _check_keys(hr, HARDWARE_REQUIRED, set(), where)
    archs = hr["architectures"]
    if not isinstance(archs, list) or not archs:
        raise ProfileError("SCHEMA_TYPE", f"{where}.architectures: lista no vacía requerida")
    seen = set()
    for arch in archs:
        if not isinstance(arch, str) or not ARCH_RE.fullmatch(arch):
            raise ProfileError("SCHEMA_TYPE", f"{where}.architectures: valor inválido {arch!r}")
        if arch in seen:
            raise ProfileError("DUPLICATE_ENTRY", f"{where}.architectures: duplicado {arch!r}")
        seen.add(arch)
    for field in ("min_ram_gb", "min_disk_gb"):
        value = hr[field]
        if not _is_number(value) or value < 0:
            raise ProfileError("SCHEMA_TYPE", f"{where}.{field}: número >= 0 requerido")
    if not isinstance(hr["requires_gpu"], bool):
        raise ProfileError("SCHEMA_TYPE", f"{where}.requires_gpu: bool requerido")
    vendors = _check_string_list(hr["gpu_vendors"], f"{where}.gpu_vendors")
    for vendor in vendors:
        if vendor not in GPU_VENDORS:
            raise ProfileError("SCHEMA_TYPE", f"{where}.gpu_vendors: vendor inválido {vendor!r}")
    if hr["requires_gpu"] and not vendors:
        raise ProfileError("GPU_VENDORS_REQUIRED", f"{where}: requires_gpu=true exige gpu_vendors")
    if not hr["requires_gpu"] and vendors:
        raise ProfileError(
            "GPU_VENDORS_INCONSISTENT", f"{where}: gpu_vendors exige requires_gpu=true"
        )
    _check_string_list(hr["notes"], f"{where}.notes")


def _validate_documentation(value, where: str) -> None:
    items = _check_string_list(value, where, allow_empty=False)
    for item in items:
        if item.startswith("https://"):
            continue
        if item.startswith("/") or ".." in Path(item).parts or item.startswith("\\"):
            raise ProfileError("SCHEMA_TYPE", f"{where}: ruta de documentación no permitida {item!r}")


def _gpu_protected_vendor(name: str) -> str | None:
    for vendor, patterns in GPU_PROTECTED_PATTERNS.items():
        if any(pattern.search(name) for pattern in patterns):
            return vendor
    return None


def _is_gpu_protected(name: str) -> bool:
    return _gpu_protected_vendor(name) is not None


def validate_profile_document(doc: dict, *, directory_name: str | None = None) -> dict:
    """Valida un manifiesto de perfil individual (reglas de schema y licencia)."""
    _check_keys(doc, PROFILE_REQUIRED, PROFILE_OPTIONAL, "profile")
    if doc["schema_version"] not in SUPPORTED_SCHEMA_VERSIONS:
        raise ProfileError(
            "UNSUPPORTED_SCHEMA_VERSION",
            f"schema_version {doc['schema_version']!r} no soportada; soportadas {sorted(SUPPORTED_SCHEMA_VERSIONS)}",
        )
    pid = doc["id"]
    if not isinstance(pid, str) or not ID_RE.fullmatch(pid):
        raise ProfileError("INVALID_ID", f"id inválido {pid!r}")
    if directory_name is not None and pid != directory_name:
        raise ProfileError(
            "ID_DIRECTORY_MISMATCH",
            f"id {pid!r} no coincide con el directorio {directory_name!r}",
        )
    for field in ("name", "description"):
        if not _is_nonempty_str(doc[field]):
            raise ProfileError("SCHEMA_TYPE", f"{field}: string no vacío requerido")
    kind = doc["kind"]
    if kind not in PROFILE_KINDS:
        raise ProfileError("SCHEMA_TYPE", f"kind inválido {kind!r}")
    if not isinstance(doc["default_enabled"], bool):
        raise ProfileError("SCHEMA_TYPE", "default_enabled: bool requerido")
    if pid == "base" and kind != "base":
        raise ProfileError("BASE_ID_INVALID", "el id 'base' exige kind 'base'")
    if kind == "base":
        if pid != "base":
            raise ProfileError("BASE_ID_INVALID", f"el perfil base debe tener id 'base', no {pid!r}")
        if not doc["default_enabled"]:
            raise ProfileError("BASE_DEFAULT_ENABLED_REQUIRED", "base debe tener default_enabled=true")
        if doc["depends_on"] or doc["conflicts_with"]:
            raise ProfileError(
                "BASE_DEPENDENCIES_NOT_ALLOWED", "base no puede declarar depends_on ni conflicts_with"
            )
    else:
        if doc["default_enabled"]:
            raise ProfileError(
                "DEFAULT_ENABLED_FORBIDDEN", f"perfil no-base {pid!r} no puede tener default_enabled=true"
            )

    depends_on = _check_id_list(doc["depends_on"], "depends_on")
    conflicts_with = _check_id_list(doc["conflicts_with"], "conflicts_with")
    for ref in depends_on + conflicts_with:
        if ref == pid:
            raise ProfileError("SELF_REFERENCE", f"{pid!r} no puede referenciarse a sí mismo")
    for ref in depends_on:
        if ref in conflicts_with:
            raise ProfileError(
                "SELF_CONTRADICTION", f"{pid!r} no puede depender y conflictuar con {ref!r}"
            )

    hardware = doc["hardware_requirements"]
    _validate_hardware(hardware, f"{pid}.hardware_requirements")
    _check_string_list(doc["warnings"], f"{pid}.warnings")
    _validate_documentation(doc["documentation"], f"{pid}.documentation")

    packages = doc["packages"]
    if not isinstance(packages, list) or not packages:
        raise ProfileError("SCHEMA_TYPE", f"{pid}.packages: lista no vacía requerida")
    names: set[str] = set()
    non_foss = False
    non_foss_names: set[str] = set()
    special_warning = kind == "gpu-compute"
    has_multilib = False
    for idx, pkg in enumerate(packages):
        where = f"{pid}.packages[{idx}]"
        _check_keys(pkg, PACKAGE_REQUIRED, set(), where)
        pname = pkg["name"]
        if not isinstance(pname, str) or not PACKAGE_RE.fullmatch(pname):
            raise ProfileError("INVALID_PACKAGE_NAME", f"{where}: nombre inválido {pname!r}")
        if pname in names:
            raise ProfileError("DUPLICATE_PACKAGE", f"{pid}: paquete duplicado {pname!r}")
        names.add(pname)
        if pkg["source"] not in SOURCES:
            raise ProfileError("SCHEMA_TYPE", f"{where} ({pname}): source inválido")
        if pkg["source"] == "AUR revisado":
            raise ProfileError(
                "SOURCE_NOT_ADMISSIBLE",
                f"{where} ({pname}): AUR no es fuente de producción según PACKAGE_POLICY",
            )
        if pkg["license_class"] not in LICENSE_CLASSES:
            raise ProfileError("SCHEMA_TYPE", f"{where} ({pname}): license_class inválido")
        if pkg["license_class"] == "Unknown":
            raise ProfileError(
                "LICENSE_UNKNOWN_FORBIDDEN",
                f"{where} ({pname}): Unknown no se admite en perfiles activos",
            )
        if pkg["role"] not in ROLES:
            raise ProfileError("SCHEMA_TYPE", f"{where} ({pname}): role inválido")
        deps = _check_string_list(pkg["dependencies"], f"{where}.dependencies")
        for dep in deps:
            if not PACKAGE_RE.fullmatch(dep):
                raise ProfileError("INVALID_PACKAGE_NAME", f"{where}.dependencies: {dep!r}")
            if dep == pname:
                raise ProfileError("SELF_DEPENDENCY", f"{where} ({pname}): depende de sí mismo")
        _check_string_list(pkg["hardware_conditions"], f"{where}.hardware_conditions")
        if not _is_nonempty_str(pkg["justification"]):
            raise ProfileError("SCHEMA_TYPE", f"{where} ({pname}): justification requerida")
        protected_vendor = _gpu_protected_vendor(pname)
        if kind != "gpu-compute" and protected_vendor:
            raise ProfileError(
                "GPU_PACKAGE_OUTSIDE_ADDON",
                f"{where} ({pname}): paquete GPU/driver solo admitido en kind gpu-compute",
            )
        if pkg["source"] == "upstream" and pkg["role"] == "required":
            raise ProfileError(
                "UPSTREAM_REQUIRED_NOT_ALLOWED",
                f"{where} ({pname}): upstream solo recommended/optional, nunca required",
            )
        if pkg["license_class"] in NONFREE_CLASSES:
            non_foss = True
            non_foss_names.add(pname)
            special_warning = True
        if pkg["source"] in ("multilib", "upstream"):
            special_warning = True
            if pkg["source"] == "multilib":
                has_multilib = True

    if kind == "base":
        disallowed = sorted(non_foss_names - BASE_NONFREE_EXCEPTIONS)
        if disallowed:
            raise ProfileError(
                "BASE_NONFREE_FORBIDDEN",
                f"{pid}: Mixed/Proprietary solo se admite en Base para las excepciones "
                f"de firmware/microcódigo documentadas ({sorted(BASE_NONFREE_EXCEPTIONS)}); "
                f"rechazados {disallowed}",
            )
    if special_warning and not doc["warnings"]:
        raise ProfileError(
            "WARNINGS_REQUIRED",
            f"{pid}: warnings no vacía obligatoria (Mixed/Proprietary/multilib/upstream/gpu-compute)",
        )
    if has_multilib:
        joined = " ".join(doc["warnings"]).lower()
        if "multilib" not in joined or "pacman.conf" not in joined:
            raise ProfileError(
                "MULTILIB_WARNING_REQUIRED",
                f"{pid}: warnings debe indicar habilitar [multilib] en pacman.conf",
            )

    gpu = doc.get("gpu_addon")
    if kind == "gpu-compute":
        if gpu is None:
            raise ProfileError("GPU_ADDON_REQUIRED", f"{pid}: kind gpu-compute exige gpu_addon")
        _check_keys(gpu, GPU_ADDON_REQUIRED, set(), f"{pid}.gpu_addon")
        if gpu["vendor"] not in GPU_VENDORS:
            raise ProfileError("GPU_ADDON_INVALID", f"{pid}.gpu_addon.vendor inválido")
        if gpu["compute_stack"] not in COMPUTE_STACKS:
            raise ProfileError("GPU_ADDON_INVALID", f"{pid}.gpu_addon.compute_stack inválido")
        if gpu["compute_stack"] != GPU_STACKS[gpu["vendor"]]:
            raise ProfileError(
                "GPU_ADDON_INCOHERENT",
                f"{pid}: compute_stack {gpu['compute_stack']!r} incoherente con vendor "
                f"{gpu['vendor']!r} (esperado {GPU_STACKS[gpu['vendor']]!r})",
            )
        if gpu["driver_auto_install"] is not False:
            raise ProfileError(
                "DRIVER_AUTO_INSTALL_FORBIDDEN",
                f"{pid}: gpu_addon.driver_auto_install debe ser false",
            )
        if not isinstance(gpu["requires_explicit_consent"], bool):
            raise ProfileError("GPU_ADDON_INVALID", f"{pid}.gpu_addon.requires_explicit_consent inválido")
        if gpu["requires_explicit_consent"] != non_foss:
            raise ProfileError(
                "CONSENT_FLAG_INCONSISTENT",
                f"{pid}: requires_explicit_consent debe ser {non_foss} según licencias",
            )
        drivers = _check_string_list(gpu["driver_packages"], f"{pid}.gpu_addon.driver_packages")
        for drv in drivers:
            if drv not in names:
                raise ProfileError(
                    "DRIVER_PACKAGE_UNDECLARED",
                    f"{pid}: driver_packages contiene {drv!r} no declarado en packages",
                )
        if not hardware["requires_gpu"]:
            raise ProfileError("GPU_ADDON_REQUIRES_GPU", f"{pid}: gpu_addon exige requires_gpu=true")
        if gpu["vendor"] not in hardware["gpu_vendors"]:
            raise ProfileError(
                "GPU_VENDOR_MISMATCH",
                f"{pid}: vendor {gpu['vendor']!r} ausente en hardware_requirements.gpu_vendors",
            )
        for pkg in packages:
            vendor = _gpu_protected_vendor(pkg["name"])
            if vendor and vendor != gpu["vendor"]:
                raise ProfileError(
                    "GPU_ADDON_INCOHERENT",
                    f"{pid}: paquete {pkg['name']!r} corresponde a {vendor}, no a {gpu['vendor']}",
                )
    elif gpu is not None:
        raise ProfileError("GPU_ADDON_NOT_ALLOWED", f"{pid}: gpu_addon solo para kind gpu-compute")

    return doc


def discover_profile_paths(profiles_dir: Path | str) -> list[Path]:
    root = Path(profiles_dir)
    if not root.is_dir():
        raise ProfileError(
            "PROFILES_DIR_MISSING",
            f"no se encontró directorio de perfiles en {root}; "
            "instala el paquete zankouria-profiles o usa --profiles-root",
        )
    paths = []
    for path in sorted(root.rglob("profile.yaml")):
        rel = path.relative_to(root)
        if rel.parts[0] in {"schema", "catalog", "docs", "examples", "fixtures"}:
            continue
        paths.append(path)
    return paths


def load_profile(path: Path | str, catalog: dict[str, dict] | None = None) -> dict:
    manifest = Path(path)
    doc = _yaml_load(manifest)
    validate_profile_document(doc, directory_name=manifest.parent.name)
    if catalog is not None:
        validate_profile_catalog({doc["id"]: doc}, catalog)
    return doc


def load_profiles(
    profiles_dir: Path | str, catalog: dict[str, dict] | None = None
) -> dict[str, dict]:
    root = Path(profiles_dir)
    profiles: dict[str, dict] = {}
    for path in discover_profile_paths(root):
        doc = _yaml_load(path)
        validate_profile_document(doc, directory_name=path.parent.name)
        pid = doc["id"]
        if pid in profiles:
            raise ProfileError("DUPLICATE_PROFILE", f"id de perfil duplicado {pid!r}")
        profiles[pid] = doc
    if not profiles:
        raise ProfileError("NO_PROFILES", f"{root}: no se encontraron perfiles")
    if catalog is not None:
        validate_profile_catalog(profiles, catalog)
    return profiles


def _dependency_closure(profiles: dict[str, dict], start: str) -> set[str]:
    result: set[str] = set()
    stack = [start]
    while stack:
        current = stack.pop()
        if current in result:
            continue
        result.add(current)
        doc = profiles.get(current)
        if doc is None:
            raise ProfileError("UNKNOWN_DEPENDENCY", f"dependencia inexistente {current!r}")
        stack.extend(doc["depends_on"])
    return result


def validate_profile_graph(profiles: dict[str, dict]) -> None:
    bases = [pid for pid, doc in profiles.items() if doc["kind"] == "base"]
    if bases != ["base"]:
        raise ProfileError(
            "BASE_PROFILE_INVALID",
            f"se requiere exactamente un perfil base con id 'base'; encontrados {bases}",
        )
    for pid, doc in profiles.items():
        for dep in doc["depends_on"]:
            if dep not in profiles:
                raise ProfileError(
                    "UNKNOWN_DEPENDENCY", f"{pid}: depends_on referencia perfil inexistente {dep!r}"
                )
        for conflict in doc["conflicts_with"]:
            if conflict not in profiles:
                raise ProfileError(
                    "UNKNOWN_CONFLICT",
                    f"{pid}: conflicts_with referencia perfil inexistente {conflict!r}",
                )
    # Detección de ciclos con tri-estado.
    state: dict[str, int] = {}

    def visit(node: str, trail: list[str]) -> None:
        if state.get(node) == 1:
            cycle = " -> ".join(trail + [node])
            raise ProfileError("DEPENDENCY_CYCLE", f"dependencia circular: {cycle}")
        if state.get(node) == 2:
            return
        state[node] = 1
        for dep in profiles[node]["depends_on"]:
            visit(dep, trail + [node])
        state[node] = 2

    for pid in sorted(profiles):
        visit(pid, [])

    for pid in sorted(profiles):
        closure = _dependency_closure(profiles, pid)
        for member in closure:
            conflicts = set(profiles[member]["conflicts_with"])
            offending = sorted((closure - {member}) & conflicts)
            if offending:
                raise ProfileError(
                    "PROFILE_DEPENDENCY_CONFLICT",
                    f"{pid}: {member!r} conflictúa con dependencias seleccionadas {offending}",
                )


def validate_profile_catalog(
    profiles: dict[str, dict], catalog: dict[str, dict]
) -> None:
    for pid, doc in profiles.items():
        for pkg in doc["packages"]:
            name = pkg["name"]
            entry = catalog.get(name)
            if entry is None:
                raise ProfileError(
                    "PACKAGE_NOT_VERIFIED",
                    f"{pid}: paquete {name!r} ausente del catálogo verificado",
                )
            if pkg["source"] != entry["source"]:
                raise ProfileError(
                    "PACKAGE_METADATA_MISMATCH",
                    f"{pid}/{name}: source {pkg['source']!r} != catálogo {entry['source']!r}",
                )
            if pkg["license_class"] != entry["license_class"]:
                raise ProfileError(
                    "PACKAGE_METADATA_MISMATCH",
                    f"{pid}/{name}: license_class {pkg['license_class']!r} != catálogo {entry['license_class']!r}",
                )


def validate_all(
    profiles_dir: Path | str, catalog_path: Path | str
) -> tuple[dict[str, dict], dict[str, dict]]:
    catalog = load_catalog(catalog_path)
    profiles = load_profiles(profiles_dir)
    validate_profile_graph(profiles)
    validate_profile_catalog(profiles, catalog)
    # Cada perfil seleccionado individualmente debe poder resolverse con Base.
    for pid in sorted(profiles):
        resolve_profiles(catalog, profiles, [pid])
    return catalog, profiles


def composition_scope_note() -> str:
    """Nota de alcance: la composición no cubre deps de sistema/firmware/microcódigo."""
    return COMPOSITION_SCOPE_NOTE


def catalog_composition(catalog: dict[str, dict]) -> dict[str, int]:
    """Conteo real de clases de licencia del catálogo (clases inválidas → Unknown).

    El catálogo incluye firmware/microcódigo y dependencias de sistema de Base
    con su clase real (Mixed/Proprietary/FOSS): ver COMPOSITION_SCOPE_NOTE.
    """
    counts = {label: 0 for label in LICENSE_CLASSES}
    if not isinstance(catalog, dict):
        return counts
    for entry in catalog.values():
        label = entry.get("license_class") if isinstance(entry, dict) else None
        counts[label if label in counts else "Unknown"] += 1
    return counts


def license_composition(
    profile: dict, catalog: dict[str, dict] | None = None
) -> dict:
    """Composición de licencias de un perfil para diagnóstico (no altera el plan).

    Prefiere la clase del catálogo verificado; si falta o es inválida usa la del
    manifiesto; si tampoco es válida clasifica `Unknown` (nunca FOSS por defecto).
    La composición es solo de paquetes declarados en el manifiesto/catálogo: no
    incluye dependencias del sistema/PKGBUILD, firmware ni microcódigo
    (`scope_note`). `manifest_foss_only` indica si los paquetes declarados son
    todos FOSS; `foss_only` exige además que no haya excepciones conocidas
    (Base depende de linux-firmware vía zankouria-base → `caveats`).
    """
    counts = {label: 0 for label in LICENSE_CLASSES}
    default_counts = {label: 0 for label in LICENSE_CLASSES}
    nonfree_packages: list[dict] = []
    unknown_packages: list[str] = []
    declared_names: list[str] = []
    packages = profile.get("packages") if isinstance(profile, dict) else None
    if not isinstance(packages, list):
        packages = []
    cat = catalog if isinstance(catalog, dict) else {}
    for pkg in packages:
        if not isinstance(pkg, dict):
            continue
        raw_name = pkg.get("name")
        name = raw_name if isinstance(raw_name, str) else str(raw_name or "")
        declared_names.append(name)
        entry = cat.get(name) if isinstance(cat.get(name), dict) else None
        label = entry.get("license_class") if entry is not None else None
        if label not in counts:
            label = pkg.get("license_class")
        if label not in counts:
            label = "Unknown"
        role = pkg.get("role") if isinstance(pkg.get("role"), str) else ""
        source = pkg.get("source") if isinstance(pkg.get("source"), str) else ""
        counts[label] += 1
        if role in ("required", "recommended"):
            default_counts[label] += 1
        if label in NONFREE_CLASSES:
            nonfree_packages.append(
                {
                    "name": name,
                    "license_class": label,
                    "role": role,
                    "source": source,
                }
            )
        elif label == "Unknown":
            unknown_packages.append(name)
    total = sum(counts.values())
    manifest_foss_only = (
        total > 0
        and counts["Mixed"] == 0
        and counts["Proprietary"] == 0
        and counts["Unknown"] == 0
    )
    is_base = isinstance(profile, dict) and (
        profile.get("kind") == "base" or profile.get("id") == "base"
    )
    caveats = [BASE_COMPOSITION_CAVEAT] if is_base else []
    foss_only = manifest_foss_only and not caveats
    parts = [label for label in ("Mixed", "Proprietary", "Unknown") if counts[label]]
    if caveats and manifest_foss_only:
        classification = "FOSS declarado con excepción de firmware/sistema"
    elif foss_only:
        classification = "FOSS-only"
    else:
        classification = "/".join(parts) if parts else "Unknown"
    includes_firmware_microcode = any(
        name in FIRMWARE_MICROCODE_PACKAGES or name.startswith("linux-firmware-")
        for name in declared_names
    )
    includes_system_dependencies = any(
        name in SYSTEM_DEPENDENCY_PACKAGES for name in declared_names
    )
    return {
        "counts": counts,
        "default_counts": default_counts,
        "total": total,
        "manifest_foss_only": manifest_foss_only,
        "foss_only": foss_only,
        "has_nonfree": bool(counts["Mixed"] or counts["Proprietary"]),
        "classification": classification,
        "nonfree_packages": nonfree_packages,
        "unknown_packages": unknown_packages,
        "scope": "manifest-declared",
        "declared_only": True,
        "includes_system_dependencies": includes_system_dependencies,
        "includes_firmware_microcode": includes_firmware_microcode,
        "caveats": caveats,
        "scope_note": COMPOSITION_SCOPE_NOTE,
    }


def load_installed_system(root: Path | str | None = None) -> tuple[dict[str, dict], dict[str, dict]]:
    """Carga el catálogo/manifiestos de la raíz instalada (sin fallback a repo)."""
    base = Path(root) if root is not None else Path(DEFAULT_PROFILES_ROOT)
    if not base.is_dir():
        raise ProfileError(
            "PROFILES_DIR_MISSING",
            f"no se encontró directorio de perfiles instalado en {base}; "
            "instala el paquete zankouria-profiles o usa --profiles-root",
        )
    return validate_all(base, base / "catalog" / "verified-packages.yaml")


def _is_base_consent_exempt(name: str, item: dict) -> bool:
    """Excepción Base FOSS_POLICY: firmware/microcódigo obligatorio de Base.

    Se inventaría como Mixed/Proprietary y no se etiqueta FOSS; no exige el
    consentimiento opt-in de perfiles porque Base siempre se instala. Los
    microcódigos opcionales seleccionados explícitamente sí lo exigen.
    """
    return (
        name in BASE_NONFREE_EXCEPTIONS
        and "base" in (item.get("profiles") or [])
        and item.get("role") in ("required", "recommended")
    )


def resolve_profiles(
    catalog: dict[str, dict],
    profiles: dict[str, dict],
    selected_ids: list[str],
    *,
    include_optional: list[str] | tuple[str, ...] = (),
) -> dict:
    """Resuelve Base + perfiles pedidos + dependencias; fail-closed.

    Selección por defecto: paquetes required y recommended. Los optional se
    muestran en `packages.optional` y `excluded_optional` como excluidos
    (`not_selected`) salvo que se pidan explícitamente en `include_optional`.
    """
    requested = list(selected_ids)
    for pid in requested:
        if pid not in profiles:
            raise ProfileError("UNKNOWN_PROFILE", f"perfil desconocido {pid!r}")
    bases = [pid for pid, doc in profiles.items() if doc["kind"] == "base"]
    if bases != ["base"]:
        raise ProfileError("BASE_PROFILE_INVALID", f"perfil base inválido: {bases}")
    ordered: list[str] = []
    visiting: set[str] = set()
    done: set[str] = set()

    def add(node: str) -> None:
        if node in done:
            return
        if node in visiting:
            raise ProfileError("DEPENDENCY_CYCLE", f"dependencia circular en {node!r}")
        if node not in profiles:
            raise ProfileError("UNKNOWN_DEPENDENCY", f"dependencia inexistente {node!r}")
        visiting.add(node)
        for dep in profiles[node]["depends_on"]:
            add(dep)
        visiting.remove(node)
        done.add(node)
        ordered.append(node)

    add("base")
    for pid in requested:
        add(pid)
    ordered = ["base"] + sorted(p for p in ordered if p != "base")
    selected_set = set(ordered)
    for member in ordered:
        conflicts = set(profiles[member]["conflicts_with"]) & selected_set
        if conflicts:
            raise ProfileError(
                "PROFILE_CONFLICT",
                f"{member!r} conflictúa con {sorted(conflicts)} en la selección",
            )

    explicit_profiles = list(dict.fromkeys(requested))
    transitive_profiles = sorted(
        pid for pid in ordered if pid != "base" and pid not in explicit_profiles
    )

    merged: dict[str, dict] = {}
    warnings: list[str] = []
    notes: list[str] = []
    documentation: list[str] = []
    gpu_vendors: set[str] = set()
    architectures: set[str] | None = None
    min_ram = 0.0
    min_disk = 0.0
    requires_gpu = False
    gpu_addons: list[dict] = []

    for pid in ordered:
        doc = profiles[pid]
        hr = doc["hardware_requirements"]
        archs = set(hr["architectures"])
        architectures = archs if architectures is None else architectures & archs
        if not architectures:
            raise ProfileError(
                "ARCHITECTURE_INCOMPATIBLE", f"arquitecturas incompatibles al combinar {ordered}"
            )
        min_ram = max(min_ram, float(hr["min_ram_gb"]))
        min_disk = max(min_disk, float(hr["min_disk_gb"]))
        requires_gpu = requires_gpu or hr["requires_gpu"]
        gpu_vendors.update(hr["gpu_vendors"])
        for item in doc["warnings"]:
            if item not in warnings:
                warnings.append(item)
        for item in hr["notes"]:
            if item not in notes:
                notes.append(item)
        for item in doc["documentation"]:
            if item not in documentation:
                documentation.append(item)
        gpu = doc.get("gpu_addon")
        if gpu:
            gpu_addons.append(
                {
                    "id": pid,
                    "vendor": gpu["vendor"],
                    "compute_stack": gpu["compute_stack"],
                    "driver_auto_install": False,
                    "requires_explicit_consent": bool(gpu["requires_explicit_consent"]),
                    "driver_packages": list(gpu["driver_packages"]),
                }
            )

        for pkg in doc["packages"]:
            name = pkg["name"]
            if pkg["license_class"] == "Unknown":
                raise ProfileError(
                    "LICENSE_UNKNOWN_FORBIDDEN", f"{pid}/{name}: Unknown en perfil activo"
                )
            if pkg["source"] == "AUR revisado":
                raise ProfileError(
                    "SOURCE_NOT_ADMISSIBLE", f"{pid}/{name}: AUR no admitido en perfil activo"
                )
            protected_vendor = _gpu_protected_vendor(name)
            if doc["kind"] != "gpu-compute" and protected_vendor:
                raise ProfileError(
                    "GPU_PACKAGE_OUTSIDE_ADDON",
                    f"{pid}/{name}: paquete GPU/driver fuera de add-on gpu-compute",
                )
            if doc["kind"] == "gpu-compute" and protected_vendor:
                if protected_vendor != doc["gpu_addon"]["vendor"]:
                    raise ProfileError(
                        "GPU_ADDON_INCOHERENT",
                        f"{pid}/{name}: paquete de {protected_vendor} en add-on {doc['gpu_addon']['vendor']}",
                    )
            entry = catalog.get(name)
            if entry is None:
                raise ProfileError(
                    "PACKAGE_NOT_VERIFIED", f"{pid}/{name}: ausente del catálogo verificado"
                )
            if pkg["source"] != entry["source"] or pkg["license_class"] != entry["license_class"]:
                raise ProfileError(
                    "PACKAGE_METADATA_MISMATCH",
                    f"{pid}/{name}: metadata no coincide con catálogo verificado",
                )
            if pkg["source"] == "upstream" and pkg["role"] == "required":
                raise ProfileError(
                    "UPSTREAM_REQUIRED_NOT_ALLOWED",
                    f"{pid}/{name}: upstream no puede ser required",
                )
            if name not in merged:
                merged[name] = {
                    "name": name,
                    "source": pkg["source"],
                    "license_class": pkg["license_class"],
                    "license_raw": list(entry.get("license_raw", [])),
                    "version_checked": entry.get("version_checked", ""),
                    "checked_at": entry.get("checked_at", ""),
                    "url": entry.get("url", ""),
                    "installed_size_bytes": entry.get("installed_size_bytes"),
                    "notes": entry.get("notes", ""),
                    "role": pkg["role"],
                    "dependencies": list(pkg["dependencies"]),
                    "hardware_conditions": list(pkg["hardware_conditions"]),
                    "justification": pkg["justification"],
                    "profiles": [pid],
                }
            else:
                current = merged[name]
                if (
                    current["source"] != pkg["source"]
                    or current["license_class"] != pkg["license_class"]
                ):
                    raise ProfileError(
                        "PACKAGE_METADATA_CONFLICT",
                        f"paquete {name!r} con metadata contradictoria entre perfiles",
                    )
                if ROLE_RANK[pkg["role"]] > ROLE_RANK[current["role"]]:
                    current["role"] = pkg["role"]
                for dep in pkg["dependencies"]:
                    if dep not in current["dependencies"]:
                        current["dependencies"].append(dep)
                for cond in pkg["hardware_conditions"]:
                    if cond not in current["hardware_conditions"]:
                        current["hardware_conditions"].append(cond)
                if pid not in current["profiles"]:
                    current["profiles"].append(pid)

    optional_names = sorted(
        name for name, item in merged.items() if item["role"] == "optional"
    )
    include_opt = list(dict.fromkeys(include_optional or []))
    optional_set = set(optional_names)
    for name in include_opt:
        if not isinstance(name, str) or not PACKAGE_RE.fullmatch(name):
            raise ProfileError("INVALID_PACKAGE_NAME", f"optional inválido {name!r}")
        if name not in optional_set:
            raise ProfileError(
                "UNKNOWN_OPTIONAL_PACKAGE",
                f"{name!r} no es un paquete opcional del plan {ordered}",
            )
    include_set = set(include_opt)
    for name, item in merged.items():
        item["selected"] = item["role"] in ("required", "recommended") or name in include_set

    package_details = [merged[name] for name in sorted(merged)]
    packages_by_role: dict[str, list[dict]] = {role: [] for role in ROLES}
    for item in package_details:
        packages_by_role[item["role"]].append(item)

    selected_names = sorted(name for name, item in merged.items() if item["selected"])
    pacman_packages = sorted(
        name for name in selected_names if merged[name]["source"] in PACMAN_SOURCES
    )
    upstream_packages = sorted(
        name for name in selected_names if merged[name]["source"] == "upstream"
    )
    excluded_optional_names = sorted(
        name for name in optional_names if name not in include_set
    )
    excluded_optional = [merged[name] for name in excluded_optional_names]
    excluded = [
        {"name": name, "role": "optional", "reason": "not_selected"}
        for name in excluded_optional_names
    ]

    license_summary = {"FOSS": 0, "Mixed": 0, "Proprietary": 0}
    for name in selected_names:
        license_summary[merged[name]["license_class"]] += 1
    nonfree_packages = [
        {
            "name": item["name"],
            "source": item["source"],
            "license_class": item["license_class"],
            "license_raw": item["license_raw"],
            "justification": item["justification"],
            "profiles": item["profiles"],
            "consent_required": not _is_base_consent_exempt(item["name"], item),
        }
        for item in package_details
        if item["selected"] and item["license_class"] in NONFREE_CLASSES
    ]
    consent_packages = [pkg for pkg in nonfree_packages if pkg["consent_required"]]
    consent_reasons: list[str] = []
    if consent_packages:
        consent_reasons.append(
            "paquetes Mixed/Proprietary seleccionados requieren consentimiento explícito: "
            + ", ".join(pkg["name"] for pkg in consent_packages)
        )
    for addon in gpu_addons:
        if addon["requires_explicit_consent"]:
            consent_reasons.append(
                f"add-on GPU {addon['id']} requiere consentimiento explícito"
            )
    requires_consent = bool(consent_packages) or any(
        addon["requires_explicit_consent"] for addon in gpu_addons
    )

    # Dependencias transitivas: depends_on de perfiles ya expandido + nombres de
    # packages[].dependencies de los paquetes seleccionados (cierre declarado).
    transitive_pairs: dict[str, dict] = {}

    def add_transitive(name: str, via: str, profiles_origin: list[str]) -> None:
        info = transitive_pairs.setdefault(
            name,
            {
                "name": name,
                "via": [],
                "profiles": [],
                "in_catalog": name in catalog,
                "dependencies": [],
            },
        )
        if via not in info["via"]:
            info["via"].append(via)
        for pid in profiles_origin:
            if pid not in info["profiles"]:
                info["profiles"].append(pid)
        if name in merged and not info["dependencies"]:
            info["dependencies"] = list(merged[name]["dependencies"])

    for name in selected_names:
        item = merged[name]
        for dep in item["dependencies"]:
            add_transitive(dep, name, item["profiles"])
    for dep in transitive_profiles:
        add_transitive(f"profile:{dep}", dep, [dep])
    # Expandir dependencias declaradas de paquetes que también están en el plan.
    queue = list(transitive_pairs)
    seen: set[str] = set()
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        item = merged.get(name)
        if not item:
            continue
        for dep in item["dependencies"]:
            if dep not in transitive_pairs:
                add_transitive(dep, name, item["profiles"])
                queue.append(dep)
            else:
                if name not in transitive_pairs[dep]["via"]:
                    transitive_pairs[dep]["via"].append(name)
    transitive_details = [transitive_pairs[n] for n in sorted(transitive_pairs)]
    transitive_names = sorted(
        {n for n in transitive_pairs if not n.startswith("profile:")}
        | set(transitive_profiles)
    )

    size_known = 0
    size_unknown: list[str] = []
    for name in selected_names:
        size = merged[name]["installed_size_bytes"]
        if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
            size_known += size
        else:
            size_unknown.append(name)

    multilib_all = sorted(name for name, item in merged.items() if item["source"] == "multilib")
    multilib_selected = sorted(
        name for name in selected_names if merged[name]["source"] == "multilib"
    )

    plan = {
        "ok": True,
        "kind": "zankouria.profile.plan",
        "schema_version": CONTRACT_VERSION,
        "profiles": ordered,
        "selected_profiles": explicit_profiles,
        "transitive_profiles": transitive_profiles,
        "packages": packages_by_role,
        "package_details": package_details,
        "transitive_packages": transitive_names,
        "transitive_package_details": transitive_details,
        "selected_packages": selected_names,
        "optional_selected": sorted(include_opt),
        "excluded_optional_names": excluded_optional_names,
        "excluded_optional": excluded_optional,
        "excluded": excluded,
        "pacman_packages": pacman_packages,
        "upstream_packages": upstream_packages,
        "gpu_addons": gpu_addons,
        "warnings": warnings,
        "hardware_requirements": {
            "architectures": sorted(architectures or set()),
            "min_ram_gb": int(min_ram) if min_ram.is_integer() else min_ram,
            "min_disk_gb": int(min_disk) if min_disk.is_integer() else min_disk,
            "requires_gpu": requires_gpu,
            "gpu_vendors": sorted(gpu_vendors),
            "notes": notes,
        },
        "license_summary": license_summary,
        "licenses": {"summary": license_summary, "nonfree": nonfree_packages},
        "nonfree_packages": nonfree_packages,
        "requires_explicit_consent": requires_consent,
        "consent": {
            "required": requires_consent,
            "mixed": any(pkg["license_class"] == "Mixed" for pkg in consent_packages),
            "proprietary": any(pkg["license_class"] == "Proprietary" for pkg in consent_packages),
            "reasons": consent_reasons,
        },
        "consent_reasons": consent_reasons,
        "multilib": {
            "required": bool(multilib_selected),
            "enabled": None,
            "packages": multilib_all,
        },
        "size": {
            "estimated_install_bytes": size_known if not size_unknown else size_known,
            "known_packages": len(selected_names) - len(size_unknown),
            "unknown_packages": len(size_unknown),
            "note": "estimación desde installed_size_bytes del catálogo; no es tamaño real de disco",
        },
        "estimated_size_bytes": size_known,
        "size_known_packages": len(selected_names) - len(size_unknown),
        "size_unknown_packages": size_unknown,
        "repositories": {
            "pacman": pacman_packages,
            "upstream": upstream_packages,
            "aur": [],
            "zankouria": sorted(
                name
                for name in selected_names
                if merged[name]["source"] == "zankouria"
            ),
            "sources": sorted({merged[name]["source"] for name in selected_names}),
        },
        "documentation": documentation,
    }
    return plan


def _info_get(info, key: str, default=None):
    if isinstance(info, dict):
        return info.get(key, default)
    return getattr(info, key, default)


def _detected_vendors(gpus: list[dict] | None) -> list[str]:
    vendors: set[str] = set()
    for gpu in gpus or []:
        if not isinstance(gpu, dict):
            continue
        vendor = str(gpu.get("vendor", "")).lower()
        if vendor in GPU_VENDORS:
            vendors.add(vendor)
            continue
        vendor_id = str(gpu.get("vendor_id", "")).lower()
        mapping = {"0x1002": "amd", "0x8086": "intel", "0x10de": "nvidia"}
        if vendor_id in mapping:
            vendors.add(mapping[vendor_id])
    return sorted(vendors)


def _normalized_gpus(gpus: list[dict] | None) -> list[dict]:
    result = []
    for gpu in gpus or []:
        if not isinstance(gpu, dict):
            continue
        raw_vendor = str(gpu.get("vendor", "")).lower()
        vendor_id = str(gpu.get("vendor_id", "")).lower()
        mapping = {"0x1002": "amd", "0x8086": "intel", "0x10de": "nvidia"}
        vendor = raw_vendor if raw_vendor in GPU_VENDORS else mapping.get(vendor_id, raw_vendor or vendor_id)
        result.append(
            {
                "vendor": vendor,
                "vendor_id": gpu.get("vendor_id", ""),
                "device_id": gpu.get("device_id", ""),
                "driver": gpu.get("driver", ""),
                "path": gpu.get("path", ""),
            }
        )
    return result


def _repo_names(repo_data: dict | None) -> set[str]:
    if not isinstance(repo_data, dict):
        return set()
    names = repo_data.get("names")
    if isinstance(names, (list, tuple, set)):
        return {str(name) for name in names}
    repos = repo_data.get("repos")
    if isinstance(repos, list):
        result = set()
        for repo in repos:
            if isinstance(repo, dict):
                result.add(str(repo.get("name", "")))
            else:
                result.add(str(getattr(repo, "name", "")))
        result.discard("")
        return result
    return set()


def _repo_insecure(repo_data: dict | None) -> set[str]:
    if not isinstance(repo_data, dict):
        return set()
    insecure = repo_data.get("insecure", [])
    if isinstance(insecure, dict):
        return {str(key) for key, value in insecure.items() if value}
    if isinstance(insecure, (list, tuple, set)):
        return {str(name) for name in insecure}
    return set()


def _evaluate_compatibility(
    plan: dict,
    system_info,
    repo_data: dict | None = None,
    installed_packages: set[str] | list[str] | None = None,
) -> dict:
    issues: list[dict] = []
    excluded_unavailable: list[dict] = []

    def add(code: str, message: str, severity: str = "error") -> None:
        issues.append({"code": code, "message": message, "severity": severity})

    hw = plan["hardware_requirements"]
    arch = str(_info_get(system_info, "arch", "") or "")
    if arch not in hw["architectures"]:
        add(
            "ARCHITECTURE_INCOMPATIBLE",
            f"arquitectura detectada {arch or 'desconocida'}; soportadas: "
            f"{', '.join(hw['architectures'])}",
        )
    memory_total = _info_get(system_info, "memory_total", 0) or 0
    ram_needed = int(hw["min_ram_gb"] * 1024**3)
    if memory_total < ram_needed:
        add(
            "RAM_INSUFFICIENT",
            f"memoria insuficiente: se requieren {hw['min_ram_gb']} GiB y hay "
            f"{memory_total / 1024**3:.1f} GiB",
        )
    storage_free = _info_get(system_info, "storage_free", 0) or 0
    disk_needed = int(hw["min_disk_gb"] * 1024**3)
    if storage_free < disk_needed:
        add(
            "DISK_INSUFFICIENT",
            f"espacio libre insuficiente: se requieren {hw['min_disk_gb']} GiB y hay "
            f"{storage_free / 1024**3:.1f} GiB",
        )
    gpus = _info_get(system_info, "gpus", []) or []
    detected_vendors = _detected_vendors(gpus)
    if hw["requires_gpu"]:
        if not gpus:
            add("GPU_REQUIRED", "el perfil requiere GPU y no se detectó ninguna en /sys/class/drm")
        elif hw["gpu_vendors"] and not (set(detected_vendors) & set(hw["gpu_vendors"])):
            add(
                "GPU_VENDOR_INCOMPATIBLE",
                f"GPU requerida {', '.join(hw['gpu_vendors'])}; detectadas: "
                f"{', '.join(detected_vendors) or 'ninguna'}",
            )
    for addon in plan.get("gpu_addons", []):
        if hw["requires_gpu"] and addon["vendor"] not in detected_vendors:
            add(
                "GPU_VENDOR_INCOMPATIBLE",
                f"add-on {addon['id']} requiere GPU {addon['vendor']}; detectadas: "
                f"{', '.join(detected_vendors) or 'ninguna'}",
            )

    # Repositorios/firmas: no ofrecer/instalar paquetes de repos no configurados
    # o con SigLevel debilitado. Multilib ausente no bloquea el resto si los
    # paquetes multilib no están en la selección; si lo están, MULTILIB_DISABLED.
    repo_names = _repo_names(repo_data) if repo_data is not None else set()
    insecure = _repo_insecure(repo_data)
    installed_lookup = (
        {str(name) for name in installed_packages} if installed_packages is not None else None
    )
    repo_errors: list[str] = []
    if isinstance(repo_data, dict):
        for key in ("parse_errors", "errors"):
            value = repo_data.get(key)
            if value:
                repo_errors.extend(str(item) for item in value)
    if repo_errors:
        add(
            "REPOSITORY_CONFIG_INVALID",
            "configuración de pacman.conf inválida: " + "; ".join(repo_errors),
        )

    available_names: list[str] = []
    upstream_available: list[str] = []
    selected_lookup = {
        item["name"]: item for item in plan.get("package_details", []) if item.get("selected")
    }
    if not selected_lookup:
        selected_lookup = {
            name: item
            for name, item in (
                (entry["name"], entry)
                for role in ROLES
                for entry in plan["packages"].get(role, [])
                if entry.get("selected", True)
            )
        }

    missing_repo_sources: dict[str, list[str]] = {}
    insecure_sources: dict[str, list[str]] = {}
    multilib_excluded: list[str] = []
    upstream_selected: list[str] = []

    for name in plan.get("selected_packages", []):
        item = selected_lookup.get(name)
        if item is None:
            continue
        source = item["source"]
        role = item["role"]
        if source == "upstream":
            upstream_selected.append(name)
            excluded_unavailable.append(
                {
                    "name": name,
                    "reason": "upstream_not_installable",
                    "message": "paquete upstream no instalable por pacman; no se instala automáticamente",
                }
            )
            continue
        if repo_data is None:
            if source in PACMAN_SOURCES:
                available_names.append(name)
            continue
        if source not in repo_names:
            if source == "zankouria" and installed_lookup is not None and name in installed_lookup:
                # Los paquetes Zankouria ya instalados por el instalador no
                # requieren un repositorio Zankouria de producción configurado.
                available_names.append(name)
                continue
            if source == "multilib":
                multilib_excluded.append(name)
                excluded_unavailable.append(
                    {
                        "name": name,
                        "reason": "multilib_disabled",
                        "message": "[multilib] no está habilitado en pacman.conf",
                    }
                )
            else:
                missing_repo_sources.setdefault(source, []).append(name)
                excluded_unavailable.append(
                    {
                        "name": name,
                        "reason": "repository_not_configured",
                        "message": f"repositorio [{source}] no configurado en pacman.conf",
                    }
                )
            continue
        if source in insecure:
            insecure_sources.setdefault(source, []).append(name)
            excluded_unavailable.append(
                {
                    "name": name,
                    "reason": "repository_insecure",
                    "message": f"repositorio [{source}] tiene SigLevel debilitado/TrustAll",
                }
            )
            continue
        available_names.append(name)

    for source, names in sorted(missing_repo_sources.items()):
        add(
            "REPOSITORY_NOT_CONFIGURED",
            f"repositorio [{source}] no configurado en pacman.conf; paquetes no disponibles: "
            f"{', '.join(sorted(names))}",
        )
    for source, names in sorted(insecure_sources.items()):
        add(
            "REPOSITORY_INSECURE",
            f"repositorio [{source}] con firmas debilitadas (TrustAll/Never/Optional); "
            f"no se instala desde él: {', '.join(sorted(names))}",
        )
    if upstream_selected:
        add(
            "UPSTREAM_NOT_INSTALLABLE",
            "paquetes upstream seleccionados no son instalables por pacman: "
            + ", ".join(sorted(upstream_selected)),
        )
    if multilib_excluded:
        required_multilib = sorted(
            name for name in multilib_excluded if selected_lookup.get(name, {}).get("role") == "required"
        )
        if required_multilib:
            add(
                "MULTILIB_DISABLED",
                "la selección requiere paquetes de [multilib] y no está habilitado en "
                f"pacman.conf ({', '.join(required_multilib)}); habilítalo manualmente "
                "o excluye esos paquetes de la selección",
            )
        else:
            add(
                "MULTILIB_DISABLED",
                "la selección incluye paquetes opcionales de [multilib] y no está habilitado "
                f"en pacman.conf ({', '.join(multilib_excluded)}); no se ofrecen/instalan. "
                "Habilita [multilib] manualmente en /etc/pacman.conf o exclúyelos",
            )
    elif repo_data is not None and "multilib" not in repo_names:
        optional_multilib = sorted(
            item["name"]
            for item in plan.get("package_details", [])
            if item["source"] == "multilib" and item["role"] == "optional"
        )
        if optional_multilib:
            # No bloquea el perfil: los optional no se instalan por defecto.
            excluded_unavailable.extend(
                {
                    "name": name,
                    "reason": "multilib_disabled",
                    "message": "opcional de [multilib] no disponible (multilib deshabilitado); no seleccionado por defecto",
                }
                for name in optional_multilib
            )

    if repo_data is not None:
        multilib_enabled = "multilib" in repo_names
    else:
        multilib_enabled = None

    # Deduplicar excluded_unavailable por nombre+reason
    seen_excl: set[tuple[str, str]] = set()
    excluded_unique = []
    for item in excluded_unavailable:
        key = (item["name"], item["reason"])
        if key not in seen_excl:
            seen_excl.add(key)
            excluded_unique.append(item)

    return {
        "issues": issues,
        "excluded_unavailable": excluded_unique,
        "available_packages": sorted(available_names),
        "available_upstream": sorted(upstream_selected),
        "detected_vendors": detected_vendors,
        "multilib_enabled": multilib_enabled,
    }


def compatibility_issues(
    plan: dict, system_info: dict, repo_data: dict | None = None
) -> list[dict]:
    return _evaluate_compatibility(plan, system_info, repo_data)["issues"]


def build_plan(
    catalog: dict[str, dict],
    profiles: dict[str, dict],
    selected_ids: list[str],
    *,
    system_info: dict,
    repo_data: dict | None = None,
    include_optional: list[str] | tuple[str, ...] = (),
    installed_packages: set[str] | list[str] | None = None,
    state: dict | None = None,
) -> dict:
    base = resolve_profiles(
        catalog, profiles, selected_ids, include_optional=include_optional
    )
    installed_lookup_build = (
        {str(name) for name in installed_packages} if installed_packages is not None else None
    )
    evaluation = _evaluate_compatibility(
        base, system_info, repo_data, installed_packages=installed_lookup_build
    )
    issues = evaluation["issues"]
    excluded_unavailable = evaluation["excluded_unavailable"]
    excluded_names = {item["name"] for item in excluded_unavailable}
    available_names = set(evaluation["available_packages"])
    # `available_packages` only includes pacman sources available; preserve
    # upstream as not available.
    available_pacman = sorted(
        name for name in base["pacman_packages"] if name in available_names and name not in excluded_names
    )
    selected_available = [
        item
        for item in base["package_details"]
        if item["selected"] and item["name"] in available_names
    ]
    available_set = {item["name"] for item in selected_available}
    selected_names = [item["name"] for item in selected_available]

    if installed_packages is None:
        installed_known = False
        installed_set: set[str] = set()
    else:
        installed_known = True
        installed_set = {str(name) for name in installed_packages}
    already_installed = sorted(name for name in available_pacman if name in installed_set)
    to_install = sorted(name for name in available_pacman if name not in installed_set)

    # Recalcular licencias/consentimiento/tamaño sobre paquetes disponibles seleccionados.
    license_summary = {"FOSS": 0, "Mixed": 0, "Proprietary": 0}
    for item in selected_available:
        license_summary[item["license_class"]] += 1
    nonfree_packages = [
        {
            "name": item["name"],
            "source": item["source"],
            "license_class": item["license_class"],
            "license_raw": item["license_raw"],
            "justification": item["justification"],
            "profiles": item["profiles"],
            "consent_required": not _is_base_consent_exempt(item["name"], item),
        }
        for item in selected_available
        if item["license_class"] in NONFREE_CLASSES
    ]
    consent_packages = [pkg for pkg in nonfree_packages if pkg["consent_required"]]
    active_gpu_addons = [
        addon for addon in base["gpu_addons"] if addon["id"] in base["profiles"]
    ]
    consent_reasons: list[str] = []
    if consent_packages:
        consent_reasons.append(
            "paquetes Mixed/Proprietary seleccionados requieren consentimiento explícito: "
            + ", ".join(pkg["name"] for pkg in consent_packages)
        )
    for addon in active_gpu_addons:
        if addon["requires_explicit_consent"]:
            consent_reasons.append(
                f"add-on GPU {addon['id']} requiere consentimiento explícito"
            )
    requires_consent = bool(consent_packages) or any(
        addon["requires_explicit_consent"] for addon in active_gpu_addons
    )
    mixed_present = any(pkg["license_class"] == "Mixed" for pkg in consent_packages)
    proprietary_present = any(pkg["license_class"] == "Proprietary" for pkg in consent_packages)

    # Tamaño de paquetes a instalar (o del conjunto si installed desconocido).
    target_names = to_install if installed_known else available_pacman
    known_bytes = 0
    known_count = 0
    unknown_names = []
    details_by_name = {item["name"]: item for item in base["package_details"]}
    for name in target_names:
        size = details_by_name.get(name, {}).get("installed_size_bytes")
        if isinstance(size, int) and not isinstance(size, bool) and size >= 0:
            known_bytes += size
            known_count += 1
        else:
            unknown_names.append(name)
    estimated = known_bytes if known_count > 0 else None

    # `excluded` canónico: optional no seleccionados + seleccionados no disponibles.
    excluded = list(base.get("excluded", []))
    selected_intent = set(base.get("selected_packages", []))
    for item in excluded_unavailable:
        if item["name"] not in selected_intent:
            continue
        entry = {
            "name": item["name"],
            "role": details_by_name.get(item["name"], {}).get("role", "optional"),
            "reason": "unavailable",
        }
        if not any(x["name"] == entry["name"] and x["reason"] == entry["reason"] for x in excluded):
            excluded.append(entry)
    excluded.sort(key=lambda item: (item["name"], item["reason"]))

    multilib_all = base["multilib"]["packages"]
    multilib_enabled = evaluation["multilib_enabled"]
    multilib_required = base["multilib"]["required"]

    normalized_gpus = _normalized_gpus(_info_get(system_info, "gpus", []) or [])
    arch = str(_info_get(system_info, "arch", "") or "")
    detected_vendors = evaluation["detected_vendors"]
    compatible_addons = []
    for pid, doc in sorted(profiles.items()):
        if doc["kind"] != "gpu-compute":
            continue
        addon = doc["gpu_addon"]
        if addon["vendor"] in detected_vendors:
            compatible_addons.append(
                {
                    "id": pid,
                    "vendor": addon["vendor"],
                    "compute_stack": addon["compute_stack"],
                    "selected": pid in base["profiles"],
                    "requires_explicit_consent": bool(addon["requires_explicit_consent"]),
                }
            )

    repo_names_list = sorted(_repo_names(repo_data)) if repo_data is not None else []
    repo_insecure_list = sorted(_repo_insecure(repo_data)) if repo_data is not None else []
    selected_sources = sorted({item["source"] for item in selected_available})
    plan = dict(base)
    plan.update(
        {
            "ok": not any(issue.get("severity", "error") == "error" for issue in issues),
            "issues": issues,
            "excluded_unavailable": [
                item for item in excluded_unavailable if item["name"] in selected_names or item["reason"] == "multilib_disabled"
            ],
            "excluded": excluded,
            "available_packages": sorted(available_pacman),
            "pacman_packages": available_pacman,
            "upstream_packages": [],
            "to_install": to_install,
            "new": to_install,
            "already_installed": already_installed,
            "installed": already_installed,
            "installed_known": installed_known,
            "has_changes": bool(to_install),
            "commands": (
                ["pacman -S --needed -- " + " ".join(to_install)] if to_install else []
            ),
            "license_summary": license_summary,
            "licenses": {"summary": license_summary, "nonfree": nonfree_packages},
            "nonfree_packages": nonfree_packages,
            "requires_explicit_consent": requires_consent,
            "consent": {
                "required": requires_consent,
                "mixed": mixed_present,
                "proprietary": proprietary_present,
                "reasons": consent_reasons,
            },
            "consent_reasons": consent_reasons,
            "mixed_packages": sorted(
                pkg["name"] for pkg in consent_packages if pkg["license_class"] == "Mixed"
            ),
            "proprietary_packages": sorted(
                pkg["name"]
                for pkg in consent_packages
                if pkg["license_class"] == "Proprietary"
            ),
            "multilib": {
                "required": multilib_required,
                "enabled": multilib_enabled,
                "packages": multilib_all,
            },
            "size": {
                "estimated_install_bytes": estimated,
                "known_packages": known_count,
                "unknown_packages": len(unknown_names),
                "note": "estimación desde installed_size_bytes del catálogo; no es tamaño real de disco",
            },
            "estimated_size_bytes": estimated,
            "size_unknown_packages": sorted(unknown_names),
            "repositories": {
                "pacman": available_pacman,
                "upstream": [],
                "aur": [],
                "zankouria": sorted(
                    item["name"] for item in selected_available if item["source"] == "zankouria"
                ),
                "sources": selected_sources,
                "configured": repo_names_list,
                "insecure": repo_insecure_list,
            },
            "verification": {
                "catalog_ok": True,
                "manifest_ok": True,
                "packages_verified": True,
            },
            "architecture": {
                "detected": arch,
                "required": base["hardware_requirements"]["architectures"],
                "compatible": arch in base["hardware_requirements"]["architectures"],
            },
            "gpu": {
                "detected": normalized_gpus,
                "required": base["hardware_requirements"]["requires_gpu"],
                "vendors": base["hardware_requirements"]["gpu_vendors"],
                "compatible": not any(
                    issue["code"] in ("GPU_REQUIRED", "GPU_VENDOR_INCOMPATIBLE")
                    for issue in issues
                ),
                "compatible_addons": compatible_addons,
                "detected_vendors": detected_vendors,
            },
            "system": {
                "arch": arch,
                "memory_total": _info_get(system_info, "memory_total", 0) or 0,
                "storage_free": _info_get(system_info, "storage_free", 0) or 0,
                "gpus": normalized_gpus,
                "detected_gpu_vendors": detected_vendors,
                "repositories": repo_names_list,
                "insecure_repositories": repo_insecure_list,
                "multilib_enabled": multilib_enabled,
            },
            "conflicts": [],
        }
    )
    return plan


# ---------------------------------------------------------------------------
# Estado root-owned, selección pendiente y estado efectivo


def _validate_state_record_shape(rec, where: str) -> None:
    _check_keys(rec, STATE_RECORD_REQUIRED, set(), where)
    if rec["status"] not in ("pending", "installed", "partial", "failed"):
        raise ProfileError("STATE_INVALID", f"{where}.status inválido {rec['status']!r}")
    _check_timestamp(rec["created_at"], f"{where}.created_at")
    _check_timestamp(rec["updated_at"], f"{where}.updated_at")
    if not isinstance(rec["requested_profile"], str) or not ID_RE.fullmatch(rec["requested_profile"]):
        raise ProfileError("STATE_INVALID", f"{where}.requested_profile inválido")
    _check_id_list(rec["selection"], f"{where}.selection")
    _check_string_list(rec["packages"], f"{where}.packages")
    roles = rec["package_roles"]
    _check_keys(roles, set(ROLES), set(), f"{where}.package_roles")
    for role in ROLES:
        _check_string_list(roles[role], f"{where}.package_roles.{role}")
    _check_string_list(rec["optional_selected"], f"{where}.optional_selected")
    options = rec["options"]
    _check_keys(options, {"include_optional"}, set(), f"{where}.options")
    _check_string_list(options["include_optional"], f"{where}.options.include_optional")
    consent = rec["consent"]
    _check_keys(consent, STATE_CONSENT_REQUIRED, set(), f"{where}.consent")
    for flag in ("plan_confirmed", "mixed_accepted", "proprietary_accepted"):
        if not isinstance(consent[flag], bool):
            raise ProfileError("STATE_INVALID", f"{where}.consent.{flag} debe ser bool")
    if consent["accepted_at"] is not None:
        _check_timestamp(consent["accepted_at"], f"{where}.consent.accepted_at")
    _check_string_list(consent["packages"], f"{where}.consent.packages")
    transaction = rec["transaction"]
    _check_keys(transaction, STATE_TRANSACTION_REQUIRED, set(), f"{where}.transaction")
    if not _is_nonempty_str(transaction["backend"]):
        raise ProfileError("STATE_INVALID", f"{where}.transaction.backend inválido")
    if transaction["status"] not in ("pending", "completed", "failed", "interrupted"):
        raise ProfileError("STATE_INVALID", f"{where}.transaction.status inválido")
    rc = transaction["returncode"]
    if rc is not None and (not isinstance(rc, int) or isinstance(rc, bool)):
        raise ProfileError("STATE_INVALID", f"{where}.transaction.returncode inválido")
    _check_timestamp(transaction["started_at"], f"{where}.transaction.started_at")
    if transaction["finished_at"] is not None:
        _check_timestamp(transaction["finished_at"], f"{where}.transaction.finished_at")
    if not isinstance(transaction["error"], str):
        raise ProfileError("STATE_INVALID", f"{where}.transaction.error inválido")
    verification = rec["verification"]
    _check_keys(verification, STATE_VERIFICATION_REQUIRED, set(), f"{where}.verification")
    if verification["checked_at"] is not None:
        _check_timestamp(verification["checked_at"], f"{where}.verification.checked_at")
    _check_string_list(verification["present"], f"{where}.verification.present")
    _check_string_list(verification["missing"], f"{where}.verification.missing")


def _validate_state_document_inner(doc: dict) -> dict:
    if not isinstance(doc, dict):
        raise ProfileError("STATE_INVALID", "state.json debe ser un objeto JSON")
    _check_keys(doc, STATE_TOP_REQUIRED, set(), "state")
    if doc["schema_version"] != CONTRACT_VERSION:
        raise ProfileError(
            "STATE_INVALID",
            f"state.schema_version {doc['schema_version']!r} no soportada; esperada {CONTRACT_VERSION!r}",
        )
    if doc["kind"] != "zankouria.profile.state":
        raise ProfileError("STATE_INVALID", f"state.kind inválido {doc['kind']!r}")
    _check_timestamp(doc["updated_at"], "state.updated_at")
    profiles = doc["profiles"]
    if not isinstance(profiles, dict):
        raise ProfileError("STATE_INVALID", "state.profiles debe ser un objeto")
    for pid, record in profiles.items():
        if not isinstance(pid, str) or not ID_RE.fullmatch(pid):
            raise ProfileError("STATE_INVALID", f"state.profiles: id inválido {pid!r}")
        _validate_state_record_shape(record, f"state.profiles.{pid}")
        if record["requested_profile"] != pid:
            raise ProfileError(
                "STATE_INVALID",
                f"state.profiles.{pid}.requested_profile {record['requested_profile']!r} incoherente",
            )
    return doc


def validate_state_document(doc: dict) -> dict:
    try:
        return _validate_state_document_inner(doc)
    except ProfileError as exc:
        if exc.code == "STATE_INVALID":
            raise
        raise ProfileError("STATE_INVALID", exc.message) from exc


def empty_state() -> dict:
    return {
        "schema_version": CONTRACT_VERSION,
        "kind": "zankouria.profile.state",
        "updated_at": "1970-01-01T00:00:00Z",
        "profiles": {},
    }


def read_state(path: Path | str) -> dict:
    state_path = Path(path)
    if not state_path.exists():
        return empty_state()
    if not state_path.is_file():
        raise ProfileError("STATE_INVALID", f"{state_path}: no es un archivo regular")
    try:
        text = state_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProfileError("STATE_INVALID", f"no se pudo leer {state_path}: {exc}") from exc
    try:
        doc = json.loads(text)
    except Exception as exc:
        raise ProfileError("STATE_INVALID", f"state.json inválido en {state_path}: {exc}") from exc
    try:
        return validate_state_document(doc)
    except ProfileError as exc:
        raise ProfileError("STATE_INVALID", f"{state_path}: {exc.message}") from exc


def write_state(path: Path | str, state: dict) -> None:
    state_path = Path(path)
    validate_state_document(state)
    parent = state_path.parent
    created = False
    try:
        if not parent.exists():
            parent.mkdir(parents=True, mode=0o755)
            created = True
        if created:
            os.chmod(parent, 0o755)
    except OSError as exc:
        raise ProfileError("STATE_INVALID", f"no se pudo crear directorio de estado {parent}: {exc}") from exc
    tmp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(parent),
            prefix=".state.json.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_name = handle.name
            json.dump(state, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, state_path)
        tmp_name = None
        try:
            dir_fd = os.open(str(parent), os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    except OSError as exc:
        raise ProfileError("STATE_INVALID", f"no se pudo escribir {state_path}: {exc}") from exc
    finally:
        if tmp_name:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


# Selección pendiente §5 ----------------------------------------------------


def default_pending_selection() -> dict:
    return {
        "schema_version": CONTRACT_VERSION,
        "kind": "zankouria.profile-selection",
        "status": "empty",
        "source": "archinstall",
        "created_at": "1970-01-01T00:00:00Z",
        "profiles": [],
        "options": {"include_optional": False},
        "notes": "",
    }


def validate_pending_selection_document(
    doc: dict, profiles: dict[str, dict] | None = None
) -> dict:
    if not isinstance(doc, dict):
        raise ProfileError("PENDING_SELECTION_INVALID", "profile-selection.json debe ser un objeto JSON")
    try:
        _check_keys(doc, SELECTION_REQUIRED, set(), "profile-selection")
    except ProfileError as exc:
        raise ProfileError("PENDING_SELECTION_INVALID", exc.message) from exc
    if doc["schema_version"] != CONTRACT_VERSION:
        raise ProfileError(
            "PENDING_SELECTION_INVALID",
            f"profile-selection.schema_version {doc['schema_version']!r} no soportada",
        )
    if doc["kind"] != "zankouria.profile-selection":
        raise ProfileError("PENDING_SELECTION_INVALID", f"profile-selection.kind inválido {doc['kind']!r}")
    if doc["status"] not in ("empty", "pending"):
        raise ProfileError(
            "PENDING_SELECTION_INVALID",
            f"profile-selection.status inválido {doc['status']!r}",
        )
    if doc["source"] not in ("archinstall", "calamares"):
        raise ProfileError(
            "PENDING_SELECTION_INVALID",
            f"profile-selection.source inválido {doc['source']!r}",
        )
    if not isinstance(doc["created_at"], str) or not doc["created_at"].strip():
        raise ProfileError("PENDING_SELECTION_INVALID", "profile-selection.created_at inválido")
    profiles_list = doc["profiles"]
    if not isinstance(profiles_list, list) or not all(
        isinstance(item, str) and ID_RE.fullmatch(item) for item in profiles_list
    ):
        raise ProfileError(
            "PENDING_SELECTION_INVALID",
            "profile-selection.profiles debe ser lista de IDs válidos",
        )
    if len(set(profiles_list)) != len(profiles_list):
        raise ProfileError("PENDING_SELECTION_INVALID", "profile-selection.profiles contiene duplicados")
    options = doc["options"]
    try:
        _check_keys(options, {"include_optional"}, set(), "profile-selection.options")
    except ProfileError as exc:
        raise ProfileError("PENDING_SELECTION_INVALID", exc.message) from exc
    if not isinstance(options["include_optional"], bool):
        raise ProfileError(
            "PENDING_SELECTION_INVALID",
            "profile-selection.options.include_optional debe ser bool",
        )
    if not isinstance(doc["notes"], str):
        raise ProfileError("PENDING_SELECTION_INVALID", "profile-selection.notes debe ser string")
    if doc["status"] == "empty" and profiles_list:
        raise ProfileError(
            "PENDING_SELECTION_INVALID",
            "profile-selection.status=empty exige profiles vacío",
        )
    if doc["status"] == "pending" and not profiles_list:
        raise ProfileError(
            "PENDING_SELECTION_INVALID",
            "profile-selection.status=pending exige profiles no vacío",
        )
    if profiles is not None:
        for pid in profiles_list:
            if pid not in profiles:
                raise ProfileError("UNKNOWN_PROFILE", f"selección pendiente referencia perfil desconocido {pid!r}")
    return doc


def read_pending_selection(
    path: Path | str | None = None, profiles: dict[str, dict] | None = None
) -> dict:
    sel_path = Path(path) if path is not None else Path(DEFAULT_SELECTION_PATH)
    if not sel_path.exists():
        return default_pending_selection()
    if not sel_path.is_file():
        raise ProfileError("PENDING_SELECTION_INVALID", f"{sel_path}: no es un archivo regular")
    try:
        text = sel_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProfileError("PENDING_SELECTION_INVALID", f"no se pudo leer {sel_path}: {exc}") from exc
    try:
        doc = json.loads(text)
    except Exception as exc:
        raise ProfileError("PENDING_SELECTION_INVALID", f"JSON inválido en {sel_path}: {exc}") from exc
    return validate_pending_selection_document(doc, profiles)


# Estado efectivo ----------------------------------------------------------


def _record_problem(record, pid: str, profile: dict, catalog: dict[str, dict]) -> str | None:
    if not isinstance(record, dict):
        return "registro no es un objeto"
    try:
        _validate_state_record_shape(record, f"state.profiles.{pid}")
    except ProfileError as exc:
        return f"registro inválido: {exc.message}"
    if record["requested_profile"] != pid:
        return f"requested_profile {record['requested_profile']!r} no coincide con {pid!r}"
    declared = {pkg["name"] for pkg in profile["packages"]}
    required = {
        pkg["name"] for pkg in profile["packages"] if pkg["role"] == "required"
    }
    packages = list(record["packages"])
    for name in packages:
        if name not in catalog:
            return f"paquete {name!r} desconocido en el catálogo"
    missing_required = sorted(required - set(packages))
    if missing_required:
        return f"registro no incluye paquetes required del perfil: {missing_required}"
    # Debe incluir al menos los paquetes declarados por el perfil que estén en
    # la selección resuelta; los de Base/dependencias también son válidos.
    unknown_to_profile = [name for name in packages if name not in declared]
    # Permitir paquetes de base/dependencias conocidos del catálogo.
    if unknown_to_profile and not required:
        return f"registro con paquetes ajenos al perfil: {unknown_to_profile}"
    roles = record["package_roles"]
    role_names = [n for role in ROLES for n in roles[role]]
    if sorted(role_names) != sorted(packages):
        return "package_roles no coincide con packages"
    for role in ROLES:
        for name in roles[role]:
            if name not in packages:
                return f"package_roles.{role} contiene {name!r} ausente de packages"
    role_of = {n: role for role in ROLES for n in roles[role]}
    for name in packages:
        entry = catalog.get(name)
        if entry is None:
            continue
        if name in BASE_NONFREE_EXCEPTIONS and role_of.get(name) in (
            "required",
            "recommended",
        ):
            continue
        if entry["license_class"] == "Mixed" and not record["consent"]["mixed_accepted"]:
            return f"paquete Mixed {name!r} sin consentimiento mixed_accepted"
        if entry["license_class"] == "Proprietary" and not record["consent"]["proprietary_accepted"]:
            return f"paquete Proprietary {name!r} sin consentimiento proprietary_accepted"
    if record["status"] == "installed" and not record["consent"]["plan_confirmed"]:
        return "registro installed sin plan_confirmed"
    return None


def installed_status(
    profiles: dict[str, dict],
    catalog: dict[str, dict] | None = None,
    installed_packages: set[str] | list[str] | None = None,
    records: dict | None = None,
    pending_selection: dict | None = None,
) -> list[dict]:
    """Estado efectivo por perfil; verifica paquetes reales (pacman -Qq)."""
    if installed_packages is None:
        raise ProfileError(
            "PACKAGE_QUERY_UNAVAILABLE",
            "no se pudo consultar pacman -Qq; no se puede verificar el estado real",
        )
    if catalog is None:
        catalog = {}
    installed = {str(name) for name in installed_packages}
    records_map = records if isinstance(records, dict) else {}
    if isinstance(records_map, dict) and "profiles" in records_map and isinstance(records_map["profiles"], dict):
        records_map = records_map["profiles"]
    pending_ids: set[str] = set()
    pending_source = ""
    if isinstance(pending_selection, dict) and pending_selection.get("status") == "pending":
        pending_ids = set(pending_selection.get("profiles", []))
        pending_source = str(pending_selection.get("source", ""))

    labels = {
        "installed": "Installed",
        "partially_installed": "Partially installed",
        "pending": "Pending",
        "not_installed": "Not installed",
        "inconsistent": "Inconsistent",
    }
    report: list[dict] = []
    for pid in sorted(profiles, key=lambda p: (p != "base", p)):
        profile = profiles[pid]
        required_names = sorted(
            pkg["name"] for pkg in profile["packages"] if pkg["role"] == "required"
        )
        record = records_map.get(pid)
        registered = record is not None
        intent_state = "none"
        if pid in pending_ids:
            intent_state = "pending-selection"
        if registered and isinstance(record, dict) and isinstance(record.get("status"), str):
            intent_state = str(record["status"])
        status = ""
        detail = ""
        expected: list[str] = required_names
        missing: list[str] = []
        present_count = 0
        record_problem = None
        if registered:
            record_problem = _record_problem(record, pid, profile, catalog)
        if record_problem:
            status = "inconsistent"
            detail = record_problem
            if isinstance(record, dict) and isinstance(record.get("packages"), list):
                expected = [x for x in record["packages"] if isinstance(x, str)]
            present_count = sum(1 for name in expected if name in installed)
            missing = [name for name in expected if name not in installed]
        elif registered:
            expected = list(record["packages"])
            missing = sorted(name for name in expected if name not in installed)
            present_count = len(expected) - len(missing)
            rstatus = record["status"]
            if not missing:
                status = "installed"
                detail = "paquetes esperados presentes según pacman"
                if rstatus == "pending":
                    detail = "paquetes presentes según pacman (registro pending reconciliable)"
            elif present_count == 0:
                if rstatus == "pending":
                    status = "pending"
                    detail = "selección pendiente; ningún paquete esperado instalado aún"
                elif rstatus == "installed":
                    status = "inconsistent"
                    detail = "registro installed pero ningún paquete esperado está presente"
                else:
                    status = "not_installed"
                    detail = f"último intento {rstatus} sin paquetes esperados presentes"
            elif present_count == len(expected):
                status = "installed"
                detail = "paquetes esperados presentes según pacman"
            else:
                status = "partially_installed"
                if rstatus == "installed":
                    detail = f"faltan paquetes tras desinstalación/estado parcial: {', '.join(missing)}"
                else:
                    detail = f"transacción {rstatus}; faltan: {', '.join(missing)}"
        else:
            # Sin registro: la intención manda en perfiles no-Base. Solo Base
            # (default_enabled/kind base) se deduce de paquetes reales; un
            # perfil especializado o add-on GPU no seleccionado nunca se marca
            # parcial por paquetes compartidos con Base u otros perfiles.
            default_names = sorted(
                pkg["name"]
                for pkg in profile["packages"]
                if pkg["role"] in ("required", "recommended")
            )
            is_base = profile["kind"] == "base"
            if pid in pending_ids:
                expected = required_names
                missing = sorted(name for name in expected if name not in installed)
                present_count = len(expected) - len(missing)
                status = "pending"
                detail = (
                    f"selección pendiente ({pending_source or 'instalador'}); "
                    "no instalada automáticamente; ejecuta zankouria profile plan/install"
                )
                if not missing:
                    detail = (
                        f"selección pendiente ({pending_source or 'instalador'}); "
                        "paquetes required presentes pero sin transacción registrada; "
                        "ejecuta zankouria profile install para confirmar/registrar"
                    )
            elif is_base:
                expected = required_names
                missing = sorted(name for name in expected if name not in installed)
                present_count = len(expected) - len(missing)
                if not missing:
                    status = "installed"
                    detail = "todos los paquetes required presentes según pacman (Base, sin registro previo)"
                elif present_count == 0:
                    status = "not_installed"
                    detail = "ningún paquete required de Base instalado"
                else:
                    status = "partially_installed"
                    detail = f"faltan paquetes required de Base: {', '.join(missing)}"
            else:
                all_default_present = bool(default_names) and all(
                    name in installed for name in default_names
                )
                if all_default_present:
                    expected = default_names
                    missing = []
                    present_count = len(default_names)
                    status = "inconsistent"
                    detail = (
                        "todos los paquetes required+recommended están presentes sin registro "
                        f"de selección; ejecuta zankouria profile install {pid} para "
                        "registrar/verificar la intención"
                    )
                else:
                    expected = required_names
                    missing = sorted(name for name in expected if name not in installed)
                    present_count = len(expected) - len(missing)
                    status = "not_installed"
                    detail = (
                        "sin registro de selección ni selección pendiente; no se infiere "
                        "instalación por paquetes coincidentes con Base u otros perfiles"
                    )
                    if present_count:
                        detail += (
                            f" ({present_count}/{len(expected)} paquetes required "
                            "coincidentes ignorados como intención)"
                        )

        corrective = ""
        if status in ("partially_installed", "inconsistent"):
            corrective = f"zankouria profile install {pid}"
        elif status == "pending":
            corrective = f"zankouria profile plan {pid} && zankouria profile install {pid}"
        elif status == "not_installed":
            corrective = f"zankouria profile install {pid}"
        report.append(
            {
                "id": pid,
                "name": profile["name"],
                "kind": profile["kind"],
                "status": status,
                "status_label": labels[status],
                "installed": status == "installed",
                "registered": registered,
                "intent_state": intent_state,
                "packages_present": present_count,
                "packages_required": len(expected),
                "packages_expected": expected,
                "missing": missing,
                "detail": detail,
                "corrective": corrective,
                "optional_selected": (
                    list(record.get("optional_selected", [])) if isinstance(record, dict) else []
                ),
                "selection": (
                    list(record.get("selection", [])) if isinstance(record, dict) else []
                ),
                "consent": (
                    dict(record.get("consent", {})) if isinstance(record, dict) else {}
                ),
                "transaction": (
                    dict(record.get("transaction", {})) if isinstance(record, dict) else {}
                ),
            }
        )
    return report


# ---------------------------------------------------------------------------
# CLI del validador (interfaz de subproceso estable)


def _default_paths() -> tuple[Path, Path]:
    base = Path(__file__).resolve().parent
    return base, base / "catalog" / "verified-packages.yaml"


def _emit_error(exc: ProfileError, as_json: bool) -> None:
    if as_json:
        print(
            json.dumps(
                {"ok": False, "error": {"code": exc.code, "message": exc.message}},
                ensure_ascii=False,
                sort_keys=True,
            )
        )
    else:
        print(f"ERROR[{exc.code}]: {exc.message}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    default_profiles, default_catalog = _default_paths()
    parser = argparse.ArgumentParser(
        prog="validate_profiles.py",
        description="Validador/resolutor del contrato de perfiles Zankouria v1.0",
    )
    subs = parser.add_subparsers(dest="command", required=True)

    for name in ("validate", "list"):
        sub = subs.add_parser(name)
        sub.add_argument("--profiles-dir", type=Path, default=default_profiles)
        sub.add_argument("--catalog", type=Path, default=default_catalog)
        sub.add_argument("--json", action="store_true")

    res = subs.add_parser("resolve")
    res.add_argument("--profiles-dir", type=Path, default=default_profiles)
    res.add_argument("--catalog", type=Path, default=default_catalog)
    res.add_argument("--profile", action="append", default=[], dest="profiles")
    res.add_argument("--include-optional", action="append", default=[])
    res.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    as_json = bool(getattr(args, "json", False))
    try:
        catalog, profiles = validate_all(args.profiles_dir, args.catalog)
        if args.command == "validate":
            payload = {
                "ok": True,
                "schema_version": CONTRACT_VERSION,
                "profiles": sorted(profiles),
                "catalog_packages": len(catalog),
            }
            if as_json:
                print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
            else:
                print(
                    f"OK: {len(profiles)} perfiles y {len(catalog)} paquetes verificados "
                    f"(contrato v{CONTRACT_VERSION})"
                )
            return 0
        if args.command == "list":
            rows = [
                {
                    "id": pid,
                    "kind": profiles[pid]["kind"],
                    "default_enabled": profiles[pid]["default_enabled"],
                    "name": profiles[pid]["name"],
                }
                for pid in sorted(profiles)
            ]
            if as_json:
                print(json.dumps({"ok": True, "profiles": rows}, ensure_ascii=False, sort_keys=True))
            else:
                for row in rows:
                    flag = "default" if row["default_enabled"] else "opcional"
                    print(f"{row['id']}\t{row['kind']}\t{flag}\t{row['name']}")
            return 0
        if args.command == "resolve":
            plan = resolve_profiles(
                catalog, profiles, args.profiles, include_optional=args.include_optional
            )
            if as_json:
                print(json.dumps(plan, ensure_ascii=False, sort_keys=True))
            else:
                print(f"Perfiles: {', '.join(plan['profiles'])}")
                print(
                    "Paquetes: "
                    + ", ".join(f"{role}={len(items)}" for role, items in plan["packages"].items())
                )
                print(
                    "Licencias: "
                    + ", ".join(f"{k}={v}" for k, v in sorted(plan["license_summary"].items()))
                )
                if plan["warnings"]:
                    print("Avisos:")
                    for warning in plan["warnings"]:
                        print(f"- {warning}")
            return 0
        parser.print_help()
        return 2
    except ProfileError as exc:
        _emit_error(exc, as_json)
        return 1
    except Exception as exc:  # fail-closed ante errores inesperados
        _emit_error(ProfileError("INTERNAL_ERROR", f"{type(exc).__name__}: {exc}"), as_json)
        return 1


if __name__ == "__main__":
    sys.exit(main())
