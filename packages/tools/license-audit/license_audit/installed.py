"""Entrada de paquetes instalados (fixture JSON/texto pacman o consulta real)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

VERSION_RE = re.compile(r"^[^\s]+$")
HASH_HEX_LENGTHS = {
    "md5": 32,
    "sha1": 40,
    "sha-1": 40,
    "sha256": 64,
    "sha-256": 64,
    "sha384": 96,
    "sha-384": 96,
    "sha512": 128,
    "sha-512": 128,
}


class InstalledError(Exception):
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


def _normalize_hashes(entry: dict, where: str) -> list[dict]:
    hashes = []
    raw_hashes = entry.get("hashes")
    if raw_hashes is not None:
        if not isinstance(raw_hashes, list):
            raise InstalledError("INSTALLED_INVALID_HASHES", f"{where}: hashes debe ser lista")
        for item in raw_hashes:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("algorithm"), str)
                or not isinstance(item.get("value"), str)
                or not item["algorithm"]
                or not item["value"]
            ):
                raise InstalledError(
                    "INSTALLED_INVALID_HASHES", f"{where}: hash debe tener algorithm y value"
                )
            algorithm = item["algorithm"]
            value = item["value"].strip()
            expected_len = HASH_HEX_LENGTHS.get(algorithm.lower())
            if expected_len is not None and (
                len(value) != expected_len or not re.fullmatch(r"[0-9a-fA-F]+", value)
            ):
                raise InstalledError(
                    "INSTALLED_INVALID_HASHES",
                    f"{where}: hash {algorithm} debe ser hexadecimal de {expected_len} caracteres",
                )
            hashes.append({"algorithm": algorithm, "value": value})
    sha256 = entry.get("sha256")
    if sha256 is not None:
        if (
            not isinstance(sha256, str)
            or len(sha256.strip()) != 64
            or not re.fullmatch(r"[0-9a-fA-F]+", sha256.strip())
        ):
            raise InstalledError(
                "INSTALLED_INVALID_HASHES",
                f"{where}: sha256 debe ser hexadecimal de 64 caracteres",
            )
        hashes.append({"algorithm": "SHA-256", "value": sha256.strip()})
    return hashes


def load_installed_fixture(path: str | Path) -> list[dict]:
    path = Path(path)
    if not path.is_file():
        raise InstalledError("INSTALLED_MISSING", f"fixture de instalados no encontrado: {path}")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise InstalledError("INSTALLED_UNREADABLE", f"{path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise InstalledError("INSTALLED_INVALID_JSON", f"{path}: {exc}") from exc
    if isinstance(doc, list):
        raw_packages = doc
    elif isinstance(doc, dict):
        raw_packages = doc.get("packages")
    else:
        raw_packages = None
    if not isinstance(raw_packages, list):
        raise InstalledError(
            "INSTALLED_INVALID_STRUCTURE", f"{path}: packages debe ser una lista"
        )
    packages = []
    seen = set()
    for idx, entry in enumerate(raw_packages):
        where = f"{path}:packages[{idx}]"
        if not isinstance(entry, dict):
            raise InstalledError("INSTALLED_INVALID_ENTRY", f"{where}: se esperaba un objeto")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise InstalledError("INSTALLED_INVALID_ENTRY", f"{where}: falta name válido")
        if name in seen:
            raise InstalledError("INSTALLED_DUPLICATE_PACKAGE", f"paquete duplicado: {name!r}")
        seen.add(name)
        version = entry.get("version")
        if version is not None and not isinstance(version, str):
            raise InstalledError("INSTALLED_INVALID_ENTRY", f"{where}: version inválida")
        depends_raw = entry.get("depends", entry.get("dependencies", []))
        if depends_raw is None:
            depends_raw = []
        if not isinstance(depends_raw, list) or not all(isinstance(d, str) for d in depends_raw):
            raise InstalledError("INSTALLED_INVALID_ENTRY", f"{where}: depends debe ser lista de strings")
        deps = []
        for dep in depends_raw:
            norm = _normalize_dep(dep)
            if norm and norm not in deps:
                deps.append(norm)
        license_raw = entry.get("license_raw", entry.get("licenses", []))
        if license_raw is None:
            license_raw = []
        if not isinstance(license_raw, list):
            raise InstalledError("INSTALLED_INVALID_ENTRY", f"{where}: license_raw debe ser lista")
        if not all(isinstance(x, str) for x in license_raw):
            raise InstalledError(
                "INSTALLED_INVALID_ENTRY", f"{where}: license_raw debe ser lista de strings"
            )
        packages.append(
            {
                "name": name,
                "version": version if isinstance(version, str) else None,
                "source": entry.get("source") if isinstance(entry.get("source"), str) else None,
                "depends": sorted(deps),
                "hashes": _normalize_hashes(entry, where),
                "license_raw": list(license_raw),
                "license_class": entry.get("license_class")
                if isinstance(entry.get("license_class"), str)
                else None,
            }
        )
    return sorted(packages, key=lambda p: p["name"])


def parse_pacman_q(text: str) -> list[dict]:
    """Parsea salida de `pacman -Q` (`nombre version`)."""
    packages = []
    seen = set()
    for lineno, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 2 or not parts[1] or not VERSION_RE.match(parts[1]):
            raise InstalledError(
                "PACMAN_Q_INVALID_LINE", f"línea {lineno} inválida para pacman -Q: {line!r}"
            )
        name, version = parts
        if name in seen:
            raise InstalledError("INSTALLED_DUPLICATE_PACKAGE", f"paquete duplicado: {name!r}")
        seen.add(name)
        packages.append(
            {
                "name": name,
                "version": version,
                "source": None,
                "depends": [],
                "hashes": [],
                "license_raw": [],
                "license_class": None,
            }
        )
    return sorted(packages, key=lambda p: p["name"])


def parse_pacman_qi(text: str) -> dict[str, dict]:
    """Parsea `pacman -Qi`: nombre/versión/dependencias directas."""
    result: dict[str, dict] = {}
    current: dict[str, str] = {}
    data: dict[str, dict] = {}

    def flush():
        nonlocal current
        name = current.get("Name")
        if name:
            deps = []
            for dep in (current.get("Depends On") or "").split():
                norm = _normalize_dep(dep)
                if norm and norm not in deps:
                    deps.append(norm)
            data[name] = {
                "name": name,
                "version": current.get("Version") or None,
                "source": None,
                "depends": sorted(deps),
                "hashes": [],
                "license_raw": [],
                "license_class": None,
            }
        current = {}

    for line in text.splitlines():
        if not line.strip():
            flush()
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        current[key.strip()] = value.strip()
    flush()
    result.update(data)
    return result


def run_pacman_query() -> list[dict]:
    """Consulta real de solo lectura (`pacman -Q` + `pacman -Qi`). Requiere pacman."""
    try:
        q = subprocess.run(
            ["pacman", "-Q"], capture_output=True, text=True, check=False, timeout=60
        )
        qi = subprocess.run(
            ["pacman", "-Qi"], capture_output=True, text=True, check=False, timeout=60
        )
    except FileNotFoundError as exc:
        raise InstalledError("PACMAN_UNAVAILABLE", "pacman no está disponible en PATH") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise InstalledError("PACMAN_QUERY_FAILED", str(exc)) from exc
    if q.returncode != 0:
        raise InstalledError(
            "PACMAN_QUERY_FAILED", f"pacman -Q rc={q.returncode}: {q.stderr.strip()}"
        )
    packages = parse_pacman_q(q.stdout)
    detail = parse_pacman_qi(qi.stdout) if qi.returncode == 0 else {}
    for pkg in packages:
        info = detail.get(pkg["name"])
        if info:
            pkg["depends"] = info["depends"]
            pkg["version"] = pkg["version"] or info["version"]
    return packages
