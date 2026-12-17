#!/usr/bin/env python3
"""Validador y resolutor fail-closed del contrato común de perfiles Zankouria v1.0.

Requiere Python 3 y PyYAML (ya presente en CI/local). El schema declarativo vive
en profiles/schema/profile.schema.json y el catálogo verificado en
profiles/catalog/verified-packages.yaml. Cualquier error de schema, licencia,
catálogo, dependencia o composición se rechaza con excepción ProfileError/código
de salida 1; nunca se infiere ni se completa metadata ausente.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - fail-closed si falta PyYAML
    yaml = None

CONTRACT_VERSION = "1.0"
SUPPORTED_SCHEMA_VERSIONS = frozenset({"1.0"})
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
GPU_VENDORS = ("amd", "intel", "nvidia")
COMPUTE_STACKS = ("rocm", "cuda", "oneapi")

ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PACKAGE_RE = re.compile(r"^[a-z0-9][a-z0-9@._+-]*$")
ARCH_RE = re.compile(r"^[a-z0-9_]+$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")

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

# Paquetes de driver/acelerador GPU que solo pueden declararse en add-ons
# kind: gpu-compute (nunca en Base ni en perfiles de software).
GPU_PROTECTED_PATTERNS = (
    re.compile(r"^nvidia(?:-|$)"),
    re.compile(r"^lib32-nvidia(?:-|$)"),
    re.compile(r"^cuda(?:-|$)"),
    re.compile(r"^cudnn(?:-|$)"),
    re.compile(r"^cudss(?:-|$)"),
    re.compile(r"^cutensor(?:-|$)"),
    re.compile(r"^tensorrt(?:-|$)"),
    re.compile(r"^opencl-nvidia$"),
    re.compile(r"^lib32-opencl-nvidia$"),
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
    re.compile(r"^intel-compute-runtime(?:-|$)"),
    re.compile(r"^intel-oneapi(?:-|$)"),
    re.compile(r"^level-zero(?:-|$)"),
    re.compile(r"^oneapi(?:-|$)"),
    re.compile(r"^intel-pti(?:-|$)"),
    re.compile(r"^intel-level-zero(?:-|$)"),
    re.compile(r"^intel-opencl(?:-|$)"),
)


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


def _yaml_load(path: Path):
    if yaml is None:
        raise ProfileError("YAML_UNAVAILABLE", "PyYAML no está instalado; validación fail-closed")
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
    doc = _yaml_load(Path(path))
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


def _is_gpu_protected(name: str) -> bool:
    return any(pattern.search(name) for pattern in GPU_PROTECTED_PATTERNS)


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
    special_warning = kind == "gpu-compute"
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
        if kind != "gpu-compute" and _is_gpu_protected(pname):
            raise ProfileError(
                "GPU_PACKAGE_OUTSIDE_ADDON",
                f"{where} ({pname}): paquete GPU/driver solo admitido en kind gpu-compute",
            )
        if pkg["source"] == "upstream" and pkg["role"] == "required":
            raise ProfileError(
                "UPSTREAM_REQUIRED_NOT_ALLOWED",
                f"{where} ({pname}): upstream solo recommended/optional, nunca required",
            )
        if pkg["license_class"] in ("Mixed", "Proprietary"):
            non_foss = True
            special_warning = True
        if pkg["source"] in ("multilib", "upstream"):
            special_warning = True

    if special_warning and not doc["warnings"]:
        raise ProfileError(
            "WARNINGS_REQUIRED",
            f"{pid}: warnings no vacía obligatoria (Mixed/Proprietary/multilib/upstream/gpu-compute)",
        )

    gpu = doc.get("gpu_addon")
    if kind == "gpu-compute":
        if gpu is None:
            raise ProfileError("GPU_ADDON_REQUIRED", f"{pid}: kind gpu-compute exige gpu_addon")
        _check_keys(gpu, GPU_ADDON_REQUIRED, set(), f"{pid}.gpu_addon")
        if gpu["vendor"] not in GPU_VENDORS:
            raise ProfileError("SCHEMA_TYPE", f"{pid}.gpu_addon.vendor inválido")
        if gpu["compute_stack"] not in COMPUTE_STACKS:
            raise ProfileError("SCHEMA_TYPE", f"{pid}.gpu_addon.compute_stack inválido")
        if gpu["driver_auto_install"] is not False:
            raise ProfileError(
                "DRIVER_AUTO_INSTALL_FORBIDDEN",
                f"{pid}: gpu_addon.driver_auto_install debe ser false",
            )
        if not isinstance(gpu["requires_explicit_consent"], bool):
            raise ProfileError("SCHEMA_TYPE", f"{pid}.gpu_addon.requires_explicit_consent inválido")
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
    elif gpu is not None:
        raise ProfileError("GPU_ADDON_NOT_ALLOWED", f"{pid}: gpu_addon solo para kind gpu-compute")

    return doc


def discover_profile_paths(profiles_dir: Path) -> list[Path]:
    if not profiles_dir.is_dir():
        raise ProfileError("PROFILES_DIR_MISSING", f"{profiles_dir}: directorio inexistente")
    paths = []
    for path in sorted(profiles_dir.rglob("profile.yaml")):
        rel = path.relative_to(profiles_dir)
        if rel.parts[0] in {"schema", "catalog", "docs", "examples", "fixtures"}:
            continue
        paths.append(path)
    return paths


def load_profiles(profiles_dir: Path | str) -> dict[str, dict]:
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


def resolve_profiles(
    catalog: dict[str, dict], profiles: dict[str, dict], selected_ids: list[str]
) -> dict:
    """Resuelve Base + perfiles pedidos + dependencias; deduplica y falla cerrado."""
    for pid in selected_ids:
        if pid not in profiles:
            raise ProfileError("UNKNOWN_PROFILE", f"perfil desconocido {pid!r}")
    bases = [pid for pid, doc in profiles.items() if doc["kind"] == "base"]
    if bases != ["base"]:
        raise ProfileError("BASE_PROFILE_INVALID", f"perfil base inválido: {bases}")
    # Dependencias primero (DFS post-orden) para orden determinista con base al inicio.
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
    for pid in selected_ids:
        add(pid)
    # Base primero y resto en orden determinista.
    ordered = ["base"] + sorted(p for p in ordered if p != "base")

    selected_set = set(ordered)
    for member in ordered:
        conflicts = set(profiles[member]["conflicts_with"]) & selected_set
        if conflicts:
            raise ProfileError(
                "PROFILE_CONFLICT",
                f"{member!r} conflictúa con {sorted(conflicts)} en la selección",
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
    requires_consent = False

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
        if gpu and gpu["requires_explicit_consent"]:
            requires_consent = True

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
            if doc["kind"] != "gpu-compute" and _is_gpu_protected(name):
                raise ProfileError(
                    "GPU_PACKAGE_OUTSIDE_ADDON",
                    f"{pid}/{name}: paquete GPU/driver fuera de add-on gpu-compute",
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
            if pkg["license_class"] in ("Mixed", "Proprietary"):
                requires_consent = True
            if name not in merged:
                merged[name] = {
                    "name": name,
                    "source": pkg["source"],
                    "license_class": pkg["license_class"],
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

    packages_by_role: dict[str, list[dict]] = {role: [] for role in ROLES}
    for name in sorted(merged):
        item = merged[name]
        packages_by_role[item["role"]].append(item)

    license_summary = {"FOSS": 0, "Mixed": 0, "Proprietary": 0}
    for item in merged.values():
        license_summary[item["license_class"]] += 1
    pacman_packages = sorted(
        name for name, item in merged.items() if item["source"] in ("core", "extra", "multilib", "zankouria")
    )
    upstream_packages = sorted(
        name for name, item in merged.items() if item["source"] == "upstream"
    )
    plan = {
        "ok": True,
        "schema_version": CONTRACT_VERSION,
        "profiles": ordered,
        "packages": packages_by_role,
        "pacman_packages": pacman_packages,
        "upstream_packages": upstream_packages,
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
        "requires_explicit_consent": requires_consent,
        "documentation": documentation,
    }
    return plan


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
            plan = resolve_profiles(catalog, profiles, args.profiles)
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
