"""Lectura de manifiestos de perfil y catálogos locales auxiliares."""

from __future__ import annotations

import re
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

ROLES = ("required", "recommended", "optional")
ROLE_RANK = {"required": 3, "recommended": 2, "optional": 1}


class ProfileError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


def _normalize_dep(dep: str) -> str | None:
    if not isinstance(dep, str):
        return None
    value = dep.strip()
    if not value or value.lower() in ("none", "n/a"):
        return None
    value = value.split()[0]
    value = re.split(r"[<>=]", value, maxsplit=1)[0]
    return value or None


def _load_yaml(path: Path, error_code: str):
    if yaml is None:
        raise ProfileError("YAML_UNAVAILABLE", "PyYAML no está instalado")
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ProfileError(error_code, f"{path}: {exc}") from exc
    except Exception as exc:
        raise ProfileError(error_code, f"{path}: {exc}") from exc


def discover_profiles(root: str | Path) -> dict[str, dict]:
    root = Path(root)
    if not root.is_dir():
        raise ProfileError("PROFILES_ROOT_MISSING", f"directorio de perfiles no encontrado: {root}")
    profiles = {}
    for path in sorted(root.glob("**/profile.yaml")):
        doc = _load_yaml(path, "PROFILE_INVALID_YAML")
        if not isinstance(doc, dict):
            raise ProfileError("PROFILE_INVALID_STRUCTURE", f"{path}: raíz no es objeto")
        pid = doc.get("id")
        if not isinstance(pid, str) or not pid:
            raise ProfileError("PROFILE_INVALID_STRUCTURE", f"{path}: falta id")
        if pid in profiles:
            raise ProfileError("PROFILE_DUPLICATE_ID", f"id duplicado: {pid!r}")
        packages_raw = doc.get("packages")
        if not isinstance(packages_raw, list) or not packages_raw:
            raise ProfileError("PROFILE_INVALID_STRUCTURE", f"{path}: packages inválido")
        packages = []
        for idx, pkg in enumerate(packages_raw):
            where = f"{path}:packages[{idx}]"
            if not isinstance(pkg, dict):
                raise ProfileError("PROFILE_INVALID_STRUCTURE", f"{where}: se esperaba objeto")
            name = pkg.get("name")
            if not isinstance(name, str) or not name:
                raise ProfileError("PROFILE_INVALID_STRUCTURE", f"{where}: falta name")
            deps = pkg.get("dependencies", [])
            if deps is None:
                deps = []
            if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
                raise ProfileError("PROFILE_INVALID_STRUCTURE", f"{where}: dependencies inválido")
            role = pkg.get("role", "required")
            if role not in ROLES:
                raise ProfileError("PROFILE_INVALID_STRUCTURE", f"{where}: role inválido")
            packages.append(
                {
                    "name": name,
                    "source": pkg.get("source") if isinstance(pkg.get("source"), str) else None,
                    "license_class": pkg.get("license_class")
                    if isinstance(pkg.get("license_class"), str)
                    else None,
                    "role": role,
                    "dependencies": sorted(
                        {n for n in (_normalize_dep(d) for d in deps) if n}
                    ),
                }
            )
        profiles[pid] = {
            "id": pid,
            "path": str(path),
            "depends_on": [
                d for d in doc.get("depends_on", []) if isinstance(d, str)
            ]
            if isinstance(doc.get("depends_on", []), list)
            else [],
            "packages": packages,
            "default_enabled": bool(doc.get("default_enabled", False)),
        }
    if not profiles:
        raise ProfileError("PROFILES_NONE", f"no se encontraron profile.yaml bajo {root}")
    return profiles


def resolve_profiles(
    profiles: dict[str, dict], requested: list[str]
) -> tuple[dict, list[dict]]:
    """Resuelve selección con Base implícita, depends_on y deduplicación por rol."""
    if not profiles:
        return {"profiles": [], "declared_packages": {}, "declared_order": []}, []
    if "base" not in profiles:
        raise ProfileError("PROFILE_BASE_MISSING", "perfil base ausente en el árbol de perfiles")
    order = []
    errors = []
    visiting = set()
    visited = set()

    def visit(pid: str, chain: list[str]):
        if pid in visiting:
            raise ProfileError("PROFILE_DEPENDENCY_CYCLE", "ciclo: " + " -> ".join(chain + [pid]))
        if pid in visited:
            return
        if pid not in profiles:
            raise ProfileError("UNKNOWN_PROFILE", f"perfil desconocido: {pid!r}")
        visiting.add(pid)
        for dep in profiles[pid]["depends_on"]:
            visit(dep, chain + [pid])
        visiting.remove(pid)
        visited.add(pid)
        order.append(pid)

    # Base siempre se incluye en selecciones de perfiles activos.
    visit("base", [])
    for pid in requested:
        visit(pid, [])
    # Base primero, resto orden estable de resolución.
    if "base" in order:
        order.remove("base")
        order.insert(0, "base")

    declared = {}
    for pid in order:
        for pkg in profiles[pid]["packages"]:
            name = pkg["name"]
            existing = declared.get(name)
            if existing is None:
                declared[name] = {
                    "name": name,
                    "source": pkg["source"],
                    "license_class": pkg["license_class"],
                    "role": pkg["role"],
                    "dependencies": list(pkg["dependencies"]),
                    "profiles": [pid],
                    "conflicts": [],
                }
                continue
            # Dedupe por rol más fuerte; metadata divergente es bloqueo fail-closed.
            if ROLE_RANK[pkg["role"]] > ROLE_RANK[existing["role"]]:
                existing["role"] = pkg["role"]
            if (pkg["source"], pkg["license_class"]) != (
                existing["source"],
                existing["license_class"],
            ):
                existing["conflicts"].append(
                    {
                        "profiles": [existing["profiles"][0], pid],
                        "source": [existing["source"], pkg["source"]],
                        "license_class": [existing["license_class"], pkg["license_class"]],
                    }
                )
            if pid not in existing["profiles"]:
                existing["profiles"].append(pid)
            for dep in pkg["dependencies"]:
                if dep not in existing["dependencies"]:
                    existing["dependencies"].append(dep)
            existing["dependencies"].sort()

    return {
        "profiles": order,
        "declared_packages": declared,
        "declared_order": sorted(declared),
    }, errors


def load_extra_catalog(path: str | Path) -> dict[str, dict]:
    """Carga dependencias/versiones auxiliares de catálogos locales de perfil.

    No modifica clasificaciones centrales; solo aporta aristas de dependencia y
    metadatos informativos para paquetes que el catálogo central no incluye.
    """
    path = Path(path)
    if not path.is_file():
        raise ProfileError("EXTRA_CATALOG_MISSING", f"catálogo auxiliar no encontrado: {path}")
    doc = _load_yaml(path, "EXTRA_CATALOG_INVALID_YAML")
    if not isinstance(doc, dict) or not isinstance(doc.get("packages"), list):
        raise ProfileError(
            "EXTRA_CATALOG_INVALID_STRUCTURE", f"{path}: packages debe ser lista"
        )
    extra = {}
    for idx, entry in enumerate(doc["packages"]):
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            raise ProfileError(
                "EXTRA_CATALOG_INVALID_ENTRY", f"{path}:packages[{idx}]: entrada inválida"
            )
        deps_raw = entry.get("dependencies", entry.get("depends", []))
        if not isinstance(deps_raw, list):
            deps_raw = []
        deps = sorted({n for n in (_normalize_dep(d) for d in deps_raw if isinstance(d, str)) if n})
        extra[entry["name"]] = {
            "name": entry["name"],
            "version": entry.get("version_checked")
            if isinstance(entry.get("version_checked"), str)
            else None,
            "source": entry.get("source") if isinstance(entry.get("source"), str) else None,
            "license_class": entry.get("license_class")
            if isinstance(entry.get("license_class"), str)
            else None,
            "license_raw": entry.get("license_raw")
            if isinstance(entry.get("license_raw"), list)
            else [],
            "url": entry.get("url") if isinstance(entry.get("url"), str) else None,
            "dependencies": deps,
            "catalog": str(path),
        }
    return extra
