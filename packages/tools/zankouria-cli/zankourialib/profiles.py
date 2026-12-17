"""Perfiles Zankouria: lectura, validación, resolución, check, plan e instalación seca.

Contrato de perfiles v1.0 (Zankouria packages): manifiestos YAML en
``profiles/<id>/profile.yaml`` (add-ons en ``profiles/addons/<id>/profile.yaml``)
y catálogo verificado en ``profiles/catalog/verified-packages.yaml``.
Consulta y planificación son solo lectura y no requieren root. La aplicación
real de cambios queda detrás de ``StrategicBackend`` (modo seco): nunca ejecuta
pacman ni escribe en el sistema.
"""

from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path

from .util import run

try:
    import yaml
except ImportError:  # pragma: no cover - se prueba con mock
    yaml = None

SCHEMA_VERSION = "1.0"
PROFILE_KINDS = {
    "base",
    "development",
    "ai-ml",
    "data-engineering",
    "local-llm",
    "gaming",
    "gpu-compute",
}
SOURCES = {"core", "extra", "multilib", "zankouria", "AUR revisado", "upstream"}
PACMAN_SOURCES = {"core", "extra", "multilib", "zankouria"}
LICENSE_CLASSES = ("FOSS", "Mixed", "Proprietary", "Unknown")
NONFREE_CLASSES = ("Mixed", "Proprietary")
ROLES = ("required", "recommended", "optional")
ROLE_RANK = {"required": 3, "recommended": 2, "optional": 1}
GPU_VENDORS = {"amd", "intel", "nvidia"}
GPU_STACKS = {"amd": "rocm", "nvidia": "cuda", "intel": "oneapi"}
ZANKOURIA_PROFILE_PACKAGES = {
    "zankouria-base",
    "zankouria-cli",
    "zankouria-branding",
    "zankouria-kde-theme",
    "zankouria-wallpapers",
}
GPU_PROTECTED = {
    "nvidia": (
        "nvidia*",
        "lib32-nvidia*",
        "opencl-nvidia",
        "cuda",
        "cudnn",
        "nccl",
        "cudss",
        "cutensor*",
        "tensorrt*",
    ),
    "amd": (
        "rocm-*",
        "hip-*",
        "rocminfo",
        "amdsmi",
        "hsa-rocr",
        "comgr",
        "miopen*",
        "rocblas*",
        "rocfft*",
        "rocsolver*",
        "rocsparse*",
        "roctracer*",
        "rocprofiler*",
    ),
    "intel": (
        "intel-compute-runtime*",
        "intel-oneapi*",
        "level-zero*",
        "oneapi*",
        "intel-pti*",
        "intel-level-zero*",
        "intel-opencl*",
    ),
}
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
GPU_ADDON_KEYS = {
    "vendor",
    "compute_stack",
    "driver_auto_install",
    "requires_explicit_consent",
    "driver_packages",
}
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class ProfileError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _fail(code: str, message: str) -> None:
    raise ProfileError(code, message)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_str_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _is_nonempty_str_list(value: object) -> bool:
    return _is_str_list(value) and all(item.strip() for item in value)


def _has_duplicates(items: list) -> bool:
    return len(items) != len(set(items))


def default_profiles_dir() -> str:
    env = os.environ.get("ZANKOURIA_PROFILES_DIR")
    if env:
        return env
    candidates = [Path("/usr/share/zankouria/profiles")]
    module = Path(__file__).resolve()
    if len(module.parents) > 4:
        candidates.append(module.parents[4] / "profiles")
    candidates.append(Path.cwd() / "profiles")
    for candidate in candidates:
        if candidate.is_dir():
            return str(candidate)
    return "/usr/share/zankouria/profiles"


def catalog_dir(profiles_dir=None) -> str:
    return str(profiles_dir) if profiles_dir else default_profiles_dir()


def state_dir_path(state_dir=None) -> str:
    if state_dir:
        return str(state_dir)
    return os.environ.get("ZANKOURIA_PROFILE_STATE_DIR", "/var/lib/zankouria/profiles")


_state_dir = state_dir_path


def _load_yaml(path: Path) -> dict:
    if yaml is None:
        _fail("PYYAML_MISSING", "PyYAML no está disponible; instala python-yaml para leer perfiles")
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        _fail("PROFILE_READ_ERROR", f"no se pudo leer {path}: {exc}")
    try:
        data = yaml.safe_load(raw)
    except Exception as exc:  # yaml.YAMLError y errores de parser
        _fail("YAML_INVALID", f"YAML inválido en {path}: {exc}")
    if not isinstance(data, dict):
        _fail("YAML_INVALID", f"{path} no contiene un objeto YAML")
    return data


def _validate_catalog_entry(entry: object, index: int) -> dict:
    where = f"catálogo entrada #{index}"
    if not isinstance(entry, dict):
        _fail("CATALOG_INVALID", f"{where}: debe ser un objeto")
    name = entry.get("name")
    if not isinstance(name, str) or not name.strip():
        _fail("CATALOG_INVALID", f"{where}: name inválido")
    where = f"catálogo paquete {name}"
    source = entry.get("source")
    if source not in SOURCES:
        _fail("CATALOG_INVALID", f"{where}: source inválido {source!r}")
    license_class = entry.get("license_class")
    if license_class not in ("FOSS", "Mixed", "Proprietary"):
        _fail("CATALOG_INVALID", f"{where}: license_class inválido {license_class!r}")
    license_raw = entry.get("license_raw")
    if not _is_nonempty_str_list(license_raw):
        _fail("CATALOG_INVALID", f"{where}: license_raw debe ser lista de strings no vacía")
    version_checked = entry.get("version_checked")
    if not isinstance(version_checked, str) or not version_checked.strip():
        _fail("CATALOG_INVALID", f"{where}: version_checked inválido")
    checked_at = entry.get("checked_at")
    if not isinstance(checked_at, str) or not DATE_RE.match(checked_at):
        _fail("CATALOG_INVALID", f"{where}: checked_at debe ser YYYY-MM-DD")
    url = entry.get("url")
    if not isinstance(url, str) or not url.startswith("https://"):
        _fail("CATALOG_INVALID", f"{where}: url debe empezar por https://")
    size = entry.get("installed_size_bytes")
    if size is not None and (not isinstance(size, int) or isinstance(size, bool) or size < 0):
        _fail("CATALOG_INVALID", f"{where}: installed_size_bytes debe ser entero >= 0 o null")
    return {
        "name": name,
        "source": source,
        "license_class": license_class,
        "license_raw": list(license_raw),
        "version_checked": version_checked,
        "checked_at": checked_at,
        "url": url,
        "installed_size_bytes": size,
        "notes": entry.get("notes", ""),
    }


def load_catalog(profiles_dir, required: bool = True) -> dict[str, dict] | None:
    path = Path(catalog_dir(profiles_dir)) / "catalog" / "verified-packages.yaml"
    if not path.is_file():
        if required:
            _fail("CATALOG_MISSING", f"no se encontró catálogo verificado en {path}")
        return None
    data = _load_yaml(path)
    if data.get("schema_version") != SCHEMA_VERSION:
        _fail(
            "UNSUPPORTED_SCHEMA_VERSION",
            f"catálogo con schema_version {data.get('schema_version')!r}; se espera {SCHEMA_VERSION!r}",
        )
    entries = data.get("packages")
    if not isinstance(entries, list):
        _fail("CATALOG_INVALID", "catálogo sin lista packages")
    catalog: dict[str, dict] = {}
    for index, entry in enumerate(entries, start=1):
        item = _validate_catalog_entry(entry, index)
        if item["name"] in catalog:
            _fail("CATALOG_INVALID", f"paquete duplicado en catálogo: {item['name']}")
        catalog[item["name"]] = item
    return catalog


def _discover_profile_paths(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return sorted(path for path in root.rglob("profile.yaml") if path.is_file())


def _validate_package(entry: object, index: int, profile_id: str) -> dict:
    where = f"perfil {profile_id}, paquete #{index}"
    if not isinstance(entry, dict):
        _fail("PACKAGE_INVALID", f"{where}: debe ser un objeto")
    missing = PACKAGE_KEYS - set(entry)
    if missing:
        _fail("PACKAGE_INVALID", f"{where}: faltan campos {sorted(missing)}")
    extra = set(entry) - PACKAGE_KEYS
    if extra:
        _fail("PACKAGE_INVALID", f"{where}: campos no permitidos {sorted(extra)}")
    name = entry["name"]
    if not isinstance(name, str) or not name.strip():
        _fail("PACKAGE_INVALID", f"{where}: name inválido")
    where = f"perfil {profile_id}, paquete {name}"
    source = entry["source"]
    if source not in SOURCES:
        _fail("PACKAGE_INVALID", f"{where}: source inválido {source!r}")
    license_class = entry["license_class"]
    if license_class not in LICENSE_CLASSES:
        _fail("PACKAGE_INVALID", f"{where}: license_class inválido {license_class!r}")
    if license_class == "Unknown":
        _fail("LICENSE_UNKNOWN_FORBIDDEN", f"{where}: licencia Unknown prohibida")
    role = entry["role"]
    if role not in ROLES:
        _fail("PACKAGE_INVALID", f"{where}: role inválido {role!r}")
    dependencies = entry["dependencies"]
    if not _is_nonempty_str_list(dependencies) and not (isinstance(dependencies, list) and not dependencies):
        _fail("PACKAGE_INVALID", f"{where}: dependencies debe ser lista de strings no vacíos")
    if _has_duplicates(dependencies) or name in dependencies:
        _fail("PACKAGE_INVALID", f"{where}: dependencies duplicadas o autorreferencia")
    hardware_conditions = entry["hardware_conditions"]
    if not isinstance(hardware_conditions, list) or not all(
        isinstance(item, str) for item in hardware_conditions
    ):
        _fail("PACKAGE_INVALID", f"{where}: hardware_conditions debe ser lista de strings")
    justification = entry["justification"]
    if not isinstance(justification, str) or not justification.strip():
        _fail("PACKAGE_INVALID", f"{where}: justification vacía")
    if source == "AUR revisado":
        _fail("SOURCE_NOT_ADMISSIBLE", f"{where}: AUR no es fuente admitida en perfiles activos")
    if source == "upstream" and role == "required":
        _fail("SOURCE_NOT_ADMISSIBLE", f"{where}: upstream solo puede ser recommended/optional")
    if source == "zankouria" and name not in ZANKOURIA_PROFILE_PACKAGES:
        _fail("ZANKOURIA_PACKAGE_NOT_ADMISSIBLE", f"{where}: paquete zankouria no admitido")
    for vendor, patterns in GPU_PROTECTED.items():
        if any(fnmatch.fnmatch(name, pattern) for pattern in patterns):
            entry = dict(entry)
            entry["_gpu_vendor"] = vendor
            break
    return dict(entry)


def _validate_hardware(raw: object, profile_id: str) -> dict:
    where = f"perfil {profile_id}, hardware_requirements"
    if not isinstance(raw, dict):
        _fail("HARDWARE_INVALID", f"{where}: debe ser un objeto")
    if set(raw) != HARDWARE_KEYS:
        _fail(
            "HARDWARE_INVALID",
            f"{where}: campos obligatorios/exactos {sorted(HARDWARE_KEYS)}, recibidos {sorted(raw)}",
        )
    architectures = raw["architectures"]
    if not _is_nonempty_str_list(architectures) or _has_duplicates(architectures):
        _fail("HARDWARE_INVALID", f"{where}: architectures inválido")
    min_ram_gb = raw["min_ram_gb"]
    min_disk_gb = raw["min_disk_gb"]
    if not _is_number(min_ram_gb) or min_ram_gb < 0:
        _fail("HARDWARE_INVALID", f"{where}: min_ram_gb inválido")
    if not _is_number(min_disk_gb) or min_disk_gb < 0:
        _fail("HARDWARE_INVALID", f"{where}: min_disk_gb inválido")
    requires_gpu = raw["requires_gpu"]
    if not isinstance(requires_gpu, bool):
        _fail("HARDWARE_INVALID", f"{where}: requires_gpu debe ser bool")
    gpu_vendors = raw["gpu_vendors"]
    if (
        not _is_str_list(gpu_vendors)
        or _has_duplicates(gpu_vendors)
        or any(vendor not in GPU_VENDORS for vendor in gpu_vendors)
    ):
        _fail("HARDWARE_INVALID", f"{where}: gpu_vendors inválido")
    if requires_gpu and not gpu_vendors:
        _fail("HARDWARE_INVALID", f"{where}: requires_gpu=true exige gpu_vendors no vacío")
    if not requires_gpu and gpu_vendors:
        _fail("HARDWARE_INVALID", f"{where}: requires_gpu=false exige gpu_vendors vacío")
    notes = raw["notes"]
    if not _is_str_list(notes):
        _fail("HARDWARE_INVALID", f"{where}: notes debe ser lista de strings")
    return {
        "architectures": list(architectures),
        "min_ram_gb": min_ram_gb,
        "min_disk_gb": min_disk_gb,
        "requires_gpu": requires_gpu,
        "gpu_vendors": list(gpu_vendors),
        "notes": list(notes),
    }


def _validate_gpu_addon(raw: object, profile: dict) -> dict:
    profile_id = profile["id"]
    where = f"perfil {profile_id}, gpu_addon"
    if not isinstance(raw, dict) or set(raw) != GPU_ADDON_KEYS:
        _fail("GPU_ADDON_INVALID", f"{where}: campos obligatorios/exactos {sorted(GPU_ADDON_KEYS)}")
    vendor = raw["vendor"]
    if vendor not in GPU_VENDORS:
        _fail("GPU_ADDON_INVALID", f"{where}: vendor inválido")
    if raw["compute_stack"] != GPU_STACKS[vendor]:
        _fail("GPU_ADDON_INVALID", f"{where}: compute_stack incoherente con vendor")
    if raw["driver_auto_install"] is not False:
        _fail("DRIVER_AUTO_INSTALL_FORBIDDEN", f"{where}: driver_auto_install debe ser false")
    if not isinstance(raw["requires_explicit_consent"], bool):
        _fail("GPU_ADDON_INVALID", f"{where}: requires_explicit_consent debe ser bool")
    has_nonfree = any(pkg["license_class"] in NONFREE_CLASSES for pkg in profile["packages"])
    if raw["requires_explicit_consent"] != has_nonfree:
        _fail(
            "GPU_ADDON_INVALID",
            f"{where}: requires_explicit_consent debe ser {str(has_nonfree).lower()} según licencias",
        )
    package_names = {pkg["name"] for pkg in profile["packages"]}
    driver_packages = raw["driver_packages"]
    if not _is_str_list(driver_packages) or _has_duplicates(driver_packages):
        _fail("GPU_ADDON_INVALID", f"{where}: driver_packages inválido")
    if any(name not in package_names for name in driver_packages):
        _fail("GPU_ADDON_INVALID", f"{where}: driver_packages debe estar declarado en packages")
    hardware = profile["hardware_requirements"]
    if not hardware["requires_gpu"] or vendor not in hardware["gpu_vendors"]:
        _fail("GPU_ADDON_INVALID", f"{where}: hardware_requirements debe exigir GPU {vendor}")
    for pkg in profile["packages"]:
        protected_vendor = pkg.get("_gpu_vendor")
        if protected_vendor and protected_vendor != vendor:
            _fail(
                "GPU_ADDON_INCOHERENT",
                f"{where}: paquete {pkg['name']} corresponde a {protected_vendor}, no a {vendor}",
            )
    return {
        "vendor": vendor,
        "compute_stack": raw["compute_stack"],
        "driver_auto_install": False,
        "requires_explicit_consent": raw["requires_explicit_consent"],
        "driver_packages": list(driver_packages),
    }


def load_profile(path: Path, catalog: dict[str, dict] | None = None) -> dict:
    raw = _load_yaml(path)
    if raw.get("schema_version") != SCHEMA_VERSION:
        _fail(
            "UNSUPPORTED_SCHEMA_VERSION",
            f"{path}: schema_version {raw.get('schema_version')!r}; se espera {SCHEMA_VERSION!r}",
        )
    missing = PROFILE_KEYS - set(raw)
    if missing:
        _fail("PROFILE_INVALID", f"{path}: faltan campos {sorted(missing)}")
    kind = raw["kind"]
    if kind not in PROFILE_KINDS:
        _fail("PROFILE_INVALID", f"{path}: kind inválido {kind!r}")
    required_keys = set(PROFILE_KEYS) | ({"gpu_addon"} if kind == "gpu-compute" else set())
    if "gpu_addon" in raw and kind != "gpu-compute":
        _fail("GPU_ADDON_FORBIDDEN", f"{path}: gpu_addon solo permitido en kind gpu-compute")
    explored = set(raw)
    if explored != required_keys:
        missing = required_keys - explored
        extra = explored - required_keys
        _fail(
            "PROFILE_INVALID",
            f"{path}: campos incorrectos (faltan {sorted(missing)}, sobran {sorted(extra)})",
        )
    profile_id = raw["id"]
    if not isinstance(profile_id, str) or not ID_RE.match(profile_id):
        _fail("PROFILE_ID_INVALID", f"{path}: id inválido {profile_id!r}")
    if profile_id != path.parent.name:
        _fail(
            "PROFILE_ID_MISMATCH",
            f"{path}: id {profile_id!r} no coincide con directorio {path.parent.name!r}",
        )
    name = raw["name"]
    description = raw["description"]
    if not isinstance(name, str) or not name.strip():
        _fail("PROFILE_INVALID", f"{path}: name vacío")
    if not isinstance(description, str) or not description.strip():
        _fail("PROFILE_INVALID", f"{path}: description vacía")
    default_enabled = raw["default_enabled"]
    if not isinstance(default_enabled, bool):
        _fail("PROFILE_INVALID", f"{path}: default_enabled debe ser bool")
    if kind == "base":
        if profile_id != "base":
            _fail("PROFILE_INVALID", f"{path}: el perfil base debe tener id base")
        if default_enabled is not True:
            _fail("PROFILE_INVALID", f"{path}: el perfil base debe tener default_enabled true")
    elif default_enabled is not False:
        _fail("PROFILE_INVALID", f"{path}: perfil no-base debe tener default_enabled false")
    depends_on = raw["depends_on"]
    conflicts_with = raw["conflicts_with"]
    for field_name, values in (("depends_on", depends_on), ("conflicts_with", conflicts_with)):
        if not _is_nonempty_str_list(values) and not (isinstance(values, list) and not values):
            _fail("PROFILE_INVALID", f"{path}: {field_name} debe ser lista de strings")
        if _has_duplicates(values):
            _fail("PROFILE_INVALID", f"{path}: {field_name} contiene duplicados")
        if profile_id in values:
            _fail("PROFILE_INVALID", f"{path}: {field_name} contiene autorreferencia")
    if kind == "base" and depends_on:
        _fail("PROFILE_INVALID", f"{path}: base no puede depender de otros perfiles")
    packages_raw = raw["packages"]
    if not isinstance(packages_raw, list) or not packages_raw:
        _fail("PROFILE_INVALID", f"{path}: packages debe ser lista no vacía")
    packages = []
    seen = set()
    for index, entry in enumerate(packages_raw, start=1):
        pkg = _validate_package(entry, index, profile_id)
        if pkg["name"] in seen:
            _fail("DUPLICATE_PACKAGE", f"{path}: paquete duplicado {pkg['name']}")
        seen.add(pkg["name"])
        packages.append(pkg)
    warnings = raw["warnings"]
    if not _is_nonempty_str_list(warnings) and not (isinstance(warnings, list) and not warnings):
        _fail("PROFILE_INVALID", f"{path}: warnings debe ser lista de strings")
    documentation = raw["documentation"]
    if not _is_nonempty_str_list(documentation) or not documentation:
        _fail("PROFILE_INVALID", f"{path}: documentation debe ser lista no vacía")
    for doc in documentation:
        if doc.startswith("https://"):
            continue
        if (
            doc.startswith("/")
            or "://" in doc
            or "\n" in doc
            or ".." in doc.split("/")
        ):
            _fail("PROFILE_INVALID", f"{path}: documentación inválida {doc!r}")
    hardware = _validate_hardware(raw["hardware_requirements"], profile_id)
    has_nonfree = any(pkg["license_class"] in NONFREE_CLASSES for pkg in packages)
    needs_warning = (
        has_nonfree
        or any(pkg["source"] in ("multilib", "upstream") for pkg in packages)
        or kind == "gpu-compute"
    )
    if needs_warning and not warnings:
        _fail("WARNINGS_REQUIRED", f"{path}: warnings no puede estar vacío para este perfil")
    if has_nonfree:
        for pkg in packages:
            if pkg["license_class"] in NONFREE_CLASSES and not pkg["justification"].strip():
                _fail("PACKAGE_INVALID", f"{path}: {pkg['name']} requiere justification")
    multilib = [pkg for pkg in packages if pkg["source"] == "multilib"]
    if multilib:
        if not any(
            "multilib" in warning.lower() and "pacman.conf" in warning.lower()
            for warning in warnings
        ):
            _fail(
                "MULTILIB_WARNING_REQUIRED",
                f"{path}: warnings debe indicar habilitar [multilib] en pacman.conf",
            )
    if kind != "gpu-compute":
        for pkg in packages:
            if pkg.get("_gpu_vendor"):
                _fail(
                    "GPU_PACKAGE_OUTSIDE_ADDON",
                    f"{path}: {pkg['name']} es paquete GPU protegido fuera de add-on gpu-compute",
                )
    profile = {
        "schema_version": SCHEMA_VERSION,
        "id": profile_id,
        "name": name,
        "description": description,
        "kind": kind,
        "default_enabled": default_enabled,
        "depends_on": list(depends_on),
        "conflicts_with": list(conflicts_with),
        "packages": packages,
        "hardware_requirements": hardware,
        "warnings": list(warnings),
        "documentation": list(documentation),
    }
    if kind == "gpu-compute":
        profile["gpu_addon"] = _validate_gpu_addon(raw["gpu_addon"], profile)
    for pkg in profile["packages"]:
        pkg.pop("_gpu_vendor", None)
    if catalog is not None:
        _verify_profile_catalog(profile, catalog, str(path))
    return profile


def _verify_profile_catalog(profile: dict, catalog: dict[str, dict], where: str = "") -> None:
    for pkg in profile["packages"]:
        entry = catalog.get(pkg["name"])
        if entry is None:
            _fail(
                "PACKAGE_NOT_VERIFIED",
                f"{where + ': ' if where else ''}paquete {pkg['name']} ausente del catálogo verificado",
            )
        if entry["source"] != pkg["source"] or entry["license_class"] != pkg["license_class"]:
            _fail(
                "PACKAGE_METADATA_CONFLICT",
                f"{where + ': ' if where else ''}paquete {pkg['name']} no coincide con catálogo "
                f"(perfil {pkg['source']}/{pkg['license_class']}, "
                f"catálogo {entry['source']}/{entry['license_class']})",
            )


def load_profiles(profiles_dir=None, catalog: dict[str, dict] | None = None) -> dict[str, dict]:
    root = Path(catalog_dir(profiles_dir))
    if not root.is_dir():
        _fail("PROFILES_DIR_MISSING", f"no se encontró directorio de perfiles en {root}")
    profiles: dict[str, dict] = {}
    for path in _discover_profile_paths(root):
        profile = load_profile(path, catalog=catalog)
        if profile["id"] in profiles:
            _fail("DUPLICATE_PROFILE_ID", f"id de perfil duplicado: {profile['id']}")
        profiles[profile["id"]] = profile
    return profiles


def list_profiles(profiles_dir=None) -> list[dict]:
    root = Path(catalog_dir(profiles_dir))
    if not root.is_dir():
        return []
    catalog = load_catalog(root, required=False)
    profiles = load_profiles(root, catalog=catalog)
    return sorted(profiles.values(), key=lambda item: (item["id"] != "base", item["id"]))


def get_profile(profiles_dir, profile_id: str, catalog=None) -> dict:
    root = Path(catalog_dir(profiles_dir))
    if not root.is_dir():
        _fail("PROFILES_DIR_MISSING", f"no se encontró directorio de perfiles en {root}")
    if catalog is None:
        catalog = load_catalog(root, required=False)
    items = load_profiles(root, catalog=catalog)
    if profile_id not in items:
        _fail("UNKNOWN_PROFILE", f"perfil desconocido: {profile_id}")
    return items[profile_id]


def _installed_package_names() -> set[str] | None:
    code, output = run(["pacman", "-Qq"], timeout=10)
    if code != 0:
        return None
    return {line.strip() for line in output.splitlines() if line.strip()}


def installed_report(profiles_dir=None, state_dir=None, installed_packages=None) -> list[dict]:
    root = Path(catalog_dir(profiles_dir))
    profiles = load_profiles(root, catalog=load_catalog(root, required=False))
    state = Path(_state_dir(state_dir))
    registered_ids = set()
    try:
        if state.is_dir():
            for item in state.iterdir():
                if item.is_file() and item.suffix in (".json", ".yaml", ".yml"):
                    registered_ids.add(item.stem)
    except OSError:
        pass
    installed = installed_packages if installed_packages is not None else _installed_package_names()
    report = []
    for profile in sorted(profiles.values(), key=lambda item: (item["id"] != "base", item["id"])):
        required = [
            pkg["name"]
            for pkg in profile["packages"]
            if pkg["role"] == "required" and pkg["source"] != "upstream"
        ]
        total = len(required)
        present = None
        if installed is not None:
            present = sum(1 for name in required if name in installed)
        registered = profile["id"] in registered_ids
        if registered:
            status = "registered"
        elif present is None:
            status = "unknown"
        elif total > 0 and present == total:
            status = "complete"
        elif present:
            status = "partial"
        else:
            status = "absent"
        report.append(
            {
                "id": profile["id"],
                "name": profile["name"],
                "kind": profile["kind"],
                "registered": registered,
                "status": status,
                "packages_present": present,
                "packages_required": total,
            }
        )
    return report


def installed_profiles(profiles_dir=None) -> list[dict]:
    root = Path(catalog_dir(profiles_dir))
    if not root.is_dir():
        return []
    report = installed_report(root)
    return [
        item for item in report if item["registered"] or item["status"] == "complete"
    ]


def resolve_profiles(
    profiles_dir=None,
    profile_ids=(),
    catalog: dict[str, dict] | None = None,
    require_catalog: bool = True,
) -> dict:
    root = Path(catalog_dir(profiles_dir))
    if not root.is_dir():
        _fail("PROFILES_DIR_MISSING", f"no se encontró directorio de perfiles en {root}")
    if catalog is None:
        catalog = load_catalog(root, required=require_catalog)
    profiles = load_profiles(root, catalog=catalog)
    if "base" not in profiles:
        _fail("BASE_PROFILE_MISSING", "no existe el perfil base en el catálogo")
    requested = list(dict.fromkeys(profile_ids))
    for profile_id in requested:
        if profile_id not in profiles:
            _fail("UNKNOWN_PROFILE", f"perfil desconocido: {profile_id}")
    selected: set[str] = {"base"}
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(profile_id: str, chain: list[str]) -> None:
        if profile_id in visiting:
            cycle = " -> ".join(chain + [profile_id])
            _fail("DEPENDENCY_CYCLE", f"ciclo de dependencias: {cycle}")
        if profile_id in visited:
            return
        if profile_id not in profiles:
            _fail("UNKNOWN_DEPENDENCY", f"dependencia desconocida: {profile_id}")
        visiting.add(profile_id)
        for dep in profiles[profile_id]["depends_on"]:
            if dep not in profiles:
                _fail(
                    "UNKNOWN_DEPENDENCY",
                    f"perfil {profile_id} depende de perfil inexistente {dep}",
                )
            visit(dep, chain + [profile_id])
        visiting.remove(profile_id)
        visited.add(profile_id)
        selected.add(profile_id)

    for profile_id in ["base"] + requested:
        visit(profile_id, [])
    ordered = ["base"] + sorted(item for item in selected if item != "base")
    for profile_id in ordered:
        profile = profiles[profile_id]
        for conflict in profile["conflicts_with"]:
            if conflict not in profiles:
                _fail(
                    "UNKNOWN_PROFILE",
                    f"perfil {profile_id} declara conflicto con perfil inexistente {conflict}",
                )
    for index, left in enumerate(ordered):
        for right in ordered[index + 1 :]:
            if (
                right in profiles[left]["conflicts_with"]
                or left in profiles[right]["conflicts_with"]
            ):
                _fail("PROFILE_CONFLICT", f"conflicto entre perfiles: {left} y {right}")
    combined: dict[str, str] = {}
    merged_packages: dict[str, dict] = {}
    warnings: list[str] = []
    documentation: list[str] = []
    architectures: list[str] | None = None
    min_ram_gb = 0
    min_disk_gb = 0
    requires_gpu = False
    gpu_vendors: set[str] = set()
    notes: list[str] = []
    requires_consent = False
    for profile_id in ordered:
        profile = profiles[profile_id]
        hw = profile["hardware_requirements"]
        combined[profile_id] = profile["kind"]
        if architectures is None:
            architectures = list(hw["architectures"])
        else:
            architectures = [arch for arch in architectures if arch in hw["architectures"]]
        min_ram_gb = max(min_ram_gb, hw["min_ram_gb"])
        min_disk_gb = max(min_disk_gb, hw["min_disk_gb"])
        requires_gpu = requires_gpu or hw["requires_gpu"]
        gpu_vendors.update(hw["gpu_vendors"])
        for note in hw["notes"]:
            if note not in notes:
                notes.append(note)
        for warning in profile["warnings"]:
            if warning not in warnings:
                warnings.append(warning)
        for doc in profile["documentation"]:
            if doc not in documentation:
                documentation.append(doc)
        if profile.get("gpu_addon", {}).get("requires_explicit_consent"):
            requires_consent = True
        for pkg in profile["packages"]:
            if pkg["license_class"] in NONFREE_CLASSES:
                requires_consent = True
            existing = merged_packages.get(pkg["name"])
            if existing is None:
                merged_packages[pkg["name"]] = {**pkg, "profiles": [profile_id]}
                continue
            if existing["source"] != pkg["source"] or existing["license_class"] != pkg["license_class"]:
                _fail(
                    "PACKAGE_METADATA_CONFLICT",
                    f"metadatos contradictorios para {pkg['name']} entre perfiles",
                )
            if ROLE_RANK[pkg["role"]] > ROLE_RANK[existing["role"]]:
                existing["role"] = pkg["role"]
            if profile_id not in existing["profiles"]:
                existing["profiles"].append(profile_id)
            for dep in pkg["dependencies"]:
                if dep not in existing["dependencies"]:
                    existing["dependencies"].append(dep)
            for condition in pkg["hardware_conditions"]:
                if condition not in existing["hardware_conditions"]:
                    existing["hardware_conditions"].append(condition)
    if not architectures:
        _fail("ARCHITECTURE_INCOMPATIBLE", "los perfiles seleccionados no comparten arquitectura")
    details = sorted(merged_packages.values(), key=lambda item: item["name"])
    packages_by_role = {
        role: [pkg for pkg in details if pkg["role"] == role]
        for role in ROLES
    }
    pacman_packages = sorted(pkg["name"] for pkg in details if pkg["source"] != "upstream")
    upstream_packages = sorted(pkg["name"] for pkg in details if pkg["source"] == "upstream")
    license_summary = {
        license_class: sum(1 for pkg in details if pkg["license_class"] == license_class)
        for license_class in ("FOSS", "Mixed", "Proprietary")
    }
    nonfree = [
        {
            "name": pkg["name"],
            "source": pkg["source"],
            "license_class": pkg["license_class"],
            "justification": pkg["justification"],
        }
        for pkg in details
        if pkg["license_class"] in NONFREE_CLASSES
    ]
    return {
        "ok": True,
        "schema_version": SCHEMA_VERSION,
        "profiles": ordered,
        "packages": packages_by_role,
        "package_details": details,
        "pacman_packages": pacman_packages,
        "upstream_packages": upstream_packages,
        "warnings": warnings,
        "hardware_requirements": {
            "architectures": sorted(architectures),
            "min_ram_gb": min_ram_gb,
            "min_disk_gb": min_disk_gb,
            "requires_gpu": requires_gpu,
            "gpu_vendors": sorted(gpu_vendors),
            "notes": notes,
        },
        "license_summary": license_summary,
        "requires_explicit_consent": requires_consent,
        "nonfree_packages": nonfree,
        "documentation": documentation,
    }


def _vendor_of(gpu: dict) -> str:
    vendor = str(gpu.get("vendor", "")).lower()
    if vendor in GPU_VENDORS:
        return vendor
    vendor_id = str(gpu.get("vendor_id", "")).lower()
    return {"0x1002": "amd", "0x8086": "intel", "0x10de": "nvidia"}.get(vendor_id, "")


def compatibility_issues(resolved: dict, info, repo_data=None) -> list[dict]:
    issues: list[dict] = []

    def add(code: str, message: str) -> None:
        issues.append({"code": code, "message": message})

    hw = resolved["hardware_requirements"]
    if info.arch not in hw["architectures"]:
        add(
            "ARCHITECTURE_INCOMPATIBLE",
            f"arquitectura detectada {info.arch or 'desconocida'}; soportadas: "
            f"{', '.join(hw['architectures'])}",
        )
    ram_needed = int(hw["min_ram_gb"] * 1024**3)
    if info.memory_total < ram_needed:
        add(
            "RAM_INSUFFICIENT",
            f"memoria insuficiente: se requieren {hw['min_ram_gb']} GiB y hay "
            f"{info.memory_total / 1024**3:.1f} GiB",
        )
    disk_needed = int(hw["min_disk_gb"] * 1024**3)
    if info.storage_free < disk_needed:
        add(
            "DISK_INSUFFICIENT",
            f"espacio libre insuficiente: se requieren {hw['min_disk_gb']} GiB y hay "
            f"{info.storage_free / 1024**3:.1f} GiB",
        )
    detected_vendors = sorted({vendor for vendor in (_vendor_of(gpu) for gpu in info.gpus) if vendor})
    if hw["requires_gpu"]:
        if not info.gpus:
            add("GPU_REQUIRED", "el perfil requiere GPU y no se detectó ninguna en /sys/class/drm")
        elif hw["gpu_vendors"] and not (set(detected_vendors) & set(hw["gpu_vendors"])):
            add(
                "GPU_VENDOR_INCOMPATIBLE",
                f"GPU requerida {', '.join(hw['gpu_vendors'])}; detectadas: "
                f"{', '.join(detected_vendors) or 'ninguna'}",
            )
    has_multilib = any(pkg["source"] == "multilib" for pkg in resolved["package_details"])
    if has_multilib:
        if repo_data is not None:
            names = (
                repo_data.get("names", [])
                if isinstance(repo_data, dict)
                else list(repo_data)
            )
            if "multilib" not in names:
                add(
                    "MULTILIB_DISABLED",
                    "el perfil usa paquetes de [multilib] y el repositorio no está configurado en "
                    "pacman.conf; habilítalo manualmente (no se modifica pacman.conf)",
                )
    return issues


def check_profiles(profiles_dir, profile_ids, info, repo_data=None, catalog=None) -> dict:
    resolved = resolve_profiles(profiles_dir, profile_ids, catalog=catalog)
    issues = compatibility_issues(resolved, info, repo_data)
    return {"ok": not issues, "resolved": resolved, "issues": issues}


def plan_profiles(
    profiles_dir,
    profile_ids,
    info,
    repo_data=None,
    catalog=None,
    installed_packages=None,
) -> dict:
    resolved = resolve_profiles(profiles_dir, profile_ids, catalog=catalog)
    issues = compatibility_issues(resolved, info, repo_data)
    installed = (
        installed_packages if installed_packages is not None else _installed_package_names()
    )
    pacman_packages = resolved["pacman_packages"]
    if installed is None:
        already_installed: list[str] = []
        to_install = list(pacman_packages)
    else:
        already_installed = [name for name in pacman_packages if name in installed]
        to_install = [name for name in pacman_packages if name not in installed]
    commands = []
    if to_install:
        commands.append("sudo pacman -S --needed -- " + " ".join(to_install))
    return {
        "ok": not issues,
        "resolved": resolved,
        "issues": issues,
        "installed_known": installed is not None,
        "already_installed": already_installed,
        "to_install": to_install,
        "commands": commands,
        "has_changes": bool(to_install),
    }


class StrategicBackend:
    """Backend de ejecución seco/estratégico.

    No ejecuta comandos ni escribe en el sistema: solo calcula la transacción
    prevista tras una confirmación explícita. Un backend real futuro debe
    respetar la misma puerta ``confirmed is True``.
    """

    name = "strategic-dry-run"

    def apply(self, plan: dict, *, confirmed: bool) -> dict:
        if confirmed is not True:
            _fail("CONFIRMATION_REQUIRED", "se requiere confirmación explícita para aplicar el plan")
        return {
            "applied": False,
            "mode": "dry-run",
            "backend": self.name,
            "commands": list(plan.get("commands", [])),
            "message": "Backend estratégico en modo seco: no se ejecutaron cambios.",
        }


def _installed_known(plan: dict) -> str:
    return "sí" if plan["installed_known"] else "no (se asume plan completo)"


def format_profile_list(profiles: list[dict]) -> str:
    if not profiles:
        return "No hay perfiles disponibles en el catálogo."
    lines = ["Perfiles Zankouria disponibles:"]
    for profile in profiles:
        state = "activado" if profile["default_enabled"] else "desactivado"
        lines.append(
            f"- {profile['id']} ({profile['name']}) [{profile['kind']}, {state} por defecto] — "
            f"{profile['description']}"
        )
    return "\n".join(lines)


def format_profile_detail(profile: dict) -> str:
    lines = [
        f"Perfil: {profile['id']} — {profile['name']}",
        f"Schema: {profile['schema_version']} · Kind: {profile['kind']} · "
        f"Default: {'sí' if profile['default_enabled'] else 'no'}",
        f"Descripción: {profile['description']}",
        "Dependencias: " + (", ".join(profile["depends_on"]) or "ninguna"),
        "Conflictos: " + (", ".join(profile["conflicts_with"]) or "ningunos"),
        "Paquetes:",
    ]
    for pkg in profile["packages"]:
        deps = ", ".join(pkg["dependencies"]) or "-"
        conditions = "; ".join(pkg["hardware_conditions"]) or "-"
        lines.append(
            f"- {pkg['name']} [{pkg['role']}] {pkg['source']}/{pkg['license_class']} · "
            f"deps: {deps} · hardware: {conditions} — {pkg['justification']}"
        )
    hw = profile["hardware_requirements"]
    lines.append(
        "Hardware: arquitecturas "
        + ", ".join(hw["architectures"])
        + f"; RAM mínima {hw['min_ram_gb']} GiB; disco mínimo {hw['min_disk_gb']} GiB; "
        f"GPU requerida: {'sí' if hw['requires_gpu'] else 'no'}"
        + (f" ({', '.join(hw['gpu_vendors'])})" if hw["gpu_vendors"] else "")
    )
    if hw["notes"]:
        lines.extend(f"  Nota hardware: {note}" for note in hw["notes"])
    if profile.get("gpu_addon"):
        addon = profile["gpu_addon"]
        lines.append(
            f"gpu_addon: vendor={addon['vendor']} stack={addon['compute_stack']} "
            f"driver_auto_install=false consent={str(addon['requires_explicit_consent']).lower()} "
            f"driver_packages={', '.join(addon['driver_packages']) or 'ninguno'}"
        )
    lines.append("Warnings: " + ("; ".join(profile["warnings"]) or "ninguno"))
    lines.append("Documentación: " + ", ".join(profile["documentation"]))
    return "\n".join(lines)


def format_check_result(result: dict) -> str:
    resolved = result["resolved"]
    lines = [
        "Perfiles seleccionados: " + ", ".join(resolved["profiles"]),
        "Paquetes pacman: " + (", ".join(resolved["pacman_packages"]) or "ninguno"),
        "Paquetes upstream: " + (", ".join(resolved["upstream_packages"]) or "ninguno"),
        "Licencias: "
        + ", ".join(f"{key}={value}" for key, value in resolved["license_summary"].items()),
        "Warnings: " + ("; ".join(resolved["warnings"]) or "ninguno"),
    ]
    if result["issues"]:
        lines.append("Compatibilidad: INCOMPATIBLE")
        for issue in result["issues"]:
            lines.append(f"ERROR[{issue['code']}]: {issue['message']}")
    else:
        lines.append("Compatibilidad: OK")
    return "\n".join(lines)


def format_plan(plan: dict) -> str:
    resolved = plan["resolved"]
    lines = [
        "Plan (solo lectura; no se aplican cambios):",
        "Perfiles incluidos: " + ", ".join(resolved["profiles"]),
        "Licencias: "
        + ", ".join(f"{key}={value}" for key, value in resolved["license_summary"].items()),
    ]
    if resolved["nonfree_packages"]:
        lines.append("Inventario no libre:")
        for item in resolved["nonfree_packages"]:
            lines.append(
                f"- {item['name']} ({item['license_class']}, {item['source']}): {item['justification']}"
            )
    hw = resolved["hardware_requirements"]
    lines.append(
        f"Requisitos hardware: arquitecturas {', '.join(hw['architectures'])}; "
        f"RAM mín. {hw['min_ram_gb']} GiB; disco mín. {hw['min_disk_gb']} GiB; "
        f"GPU: {'sí ' + ','.join(hw['gpu_vendors']) if hw['requires_gpu'] else 'no'}"
    )
    if resolved["warnings"]:
        lines.append("Warnings:")
        lines.extend(f"- {warning}" for warning in resolved["warnings"])
    if resolved["upstream_packages"]:
        lines.append(
            "Paquetes upstream (no instalados por pacman): "
            + ", ".join(resolved["upstream_packages"])
        )
    lines.append(f"Paquetes ya instalados conocidos: {'sí' if plan['installed_known'] else 'no'}")
    lines.append(
        "Ya instalados: " + (", ".join(plan["already_installed"]) or "ninguno")
        if plan["installed_known"]
        else "Ya instalados: desconocido (pacman no disponible)"
    )
    lines.append(
        "Se instalarían (pacman): " + (", ".join(plan["to_install"]) or "ninguno")
    )
    if plan["commands"]:
        lines.append("Comando previsto (no ejecutado): " + plan["commands"][0])
    else:
        lines.append("Sin cambios de paquetes que aplicar.")
    lines.append("No se modifica pacman.conf ni se habilitan repositorios automáticamente.")
    if plan["issues"]:
        lines.append("Compatibilidad: INCOMPATIBLE")
        for issue in plan["issues"]:
            lines.append(f"ERROR[{issue['code']}]: {issue['message']}")
    else:
        lines.append("Compatibilidad: OK")
    return "\n".join(lines)


def format_installed_report(report: list[dict], state_dir: str) -> str:
    if not report:
        return "No hay perfiles en el catálogo para consultar."
    lines = [f"Estado de perfiles (registro: {state_dir}):"]
    for item in report:
        if item["registered"]:
            detail = "registrado en estado local"
        elif item["packages_present"] is None:
            detail = "estado de paquetes no disponible"
        else:
            detail = f"{item['packages_present']}/{item['packages_required']} paquetes requeridos presentes"
        lines.append(f"- {item['id']}: {item['status']} · {detail}")
    return "\n".join(lines)


def format_resolved_json_error(exc: ProfileError) -> dict:
    return {"ok": False, "error": {"code": exc.code, "message": exc.message}}
