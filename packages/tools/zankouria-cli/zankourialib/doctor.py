"""Diagnóstico del sistema en solo lectura. No certifica hardware ni frameworks.

`checks()` devuelve la lista histórica de checks; `build_report()` expone el
JSON estructurado estable (`schema_version: 1.0`) consumido por la CLI. Ambos
son tolerantes a ausencias y errores: nunca inventan estado ni requieren root.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import system
from .repo import repo_summary
from .util import human_bytes

OK = "OK"
INFO = "INFO"
WARN = "WARN"
ERROR = "ERROR"

STATUS_LABELS = {0: "OK", 1: "DEGRADED", 2: "BROKEN"}
_UNSET = object()
_FIRMWARE_MICROCODE_PACKAGES = frozenset({"linux-firmware", "intel-ucode", "amd-ucode"})
_SYSTEM_DEPENDENCY_PACKAGES = frozenset(
    {"networkmanager", "wpa_supplicant", "bluez", "bluez-utils", "plasma-nm", "bluedevil"}
)
_COMPOSITION_SCOPE_NOTE = (
    "Alcance de la composición: solo paquetes declarados en el manifiesto/catálogo; "
    "Base declara explícitamente las dependencias de sistema de zankouria-base, "
    "linux-firmware (Mixed, excepción de firmware FOSS_POLICY) y los microcódigos "
    "condicionales intel-ucode/amd-ucode (Proprietary; máximo uno por CPU en "
    "hardware físico, ninguno en invitados). No resuelve el cierre transitivo de "
    "pacman ni dependencias no declaradas; no etiqueta como FOSS lo Mixed/Proprietary."
)
_BASE_COMPOSITION_CAVEAT = (
    "Base declara las dependencias reales de zankouria-base y firefox como "
    "navegador predeterminado: 15 paquetes FOSS y "
    "linux-firmware (Mixed: firmware por fabricante con licencias no libres/WHENCE; "
    "excepción documentada en FOSS_POLICY), y ofrece microcódigos "
    "intel-ucode/amd-ucode (Proprietary, opcionales) condicionados por CPU "
    "(máximo uno en hardware físico; ninguno en invitados). No es un perfil "
    "FOSS-only efectivo."
)


@dataclass
class Check:
    name: str
    status: str
    detail: str
    id: str = ""


def _firmware_present(path: str = "/usr/lib/firmware") -> bool:
    try:
        return any(Path(path).iterdir())
    except OSError:
        return False


def _as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _check(name: str, status: str, detail: str, check_id: str) -> Check:
    return Check(name, status, detail, id=check_id)


# ---------------------------------------------------------------------------
# Perfiles: estado real y composición de licencias


def _fallback_composition(profile: dict, catalog: dict | None = None) -> dict:
    """Clasificación local fail-closed si el validador instalado es antiguo."""
    counts = {"FOSS": 0, "Mixed": 0, "Proprietary": 0, "Unknown": 0}
    default_counts = {"FOSS": 0, "Mixed": 0, "Proprietary": 0, "Unknown": 0}
    nonfree: list[dict] = []
    unknown: list[str] = []
    declared_names: list[str] = []
    packages = profile.get("packages") if isinstance(profile, dict) else None
    if not isinstance(packages, list):
        packages = []
    catalog = catalog if isinstance(catalog, dict) else {}
    for pkg in packages:
        if not isinstance(pkg, dict):
            continue
        name = str(pkg.get("name", ""))
        declared_names.append(name)
        entry = catalog.get(name) if isinstance(catalog.get(name), dict) else None
        cls = entry.get("license_class") if entry else None
        if cls not in counts:
            cls = pkg.get("license_class")
        if cls not in counts:
            cls = "Unknown"
        counts[cls] += 1
        if pkg.get("role") in ("required", "recommended"):
            default_counts[cls] += 1
        if cls in ("Mixed", "Proprietary"):
            nonfree.append(
                {
                    "name": name,
                    "license_class": cls,
                    "role": str(pkg.get("role", "")),
                }
            )
        elif cls == "Unknown":
            unknown.append(name)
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
    caveats = [_BASE_COMPOSITION_CAVEAT] if is_base else []
    foss_only = manifest_foss_only and not caveats
    parts = [label for label in ("Mixed", "Proprietary", "Unknown") if counts[label]]
    if caveats and manifest_foss_only:
        classification = "FOSS declarado con excepción de firmware/sistema"
    elif foss_only:
        classification = "FOSS-only"
    else:
        classification = "/".join(parts) or "Unknown"
    includes_firmware_microcode = any(
        name in _FIRMWARE_MICROCODE_PACKAGES or name.startswith("linux-firmware-")
        for name in declared_names
    )
    includes_system_dependencies = any(
        name in _SYSTEM_DEPENDENCY_PACKAGES for name in declared_names
    )
    return {
        "counts": counts,
        "default_counts": default_counts,
        "nonfree_packages": nonfree,
        "unknown_packages": unknown,
        "total": total,
        "manifest_foss_only": manifest_foss_only,
        "foss_only": foss_only,
        "has_nonfree": bool(counts["Mixed"] or counts["Proprietary"]),
        "classification": classification,
        "scope": "manifest-declared",
        "declared_only": True,
        "includes_system_dependencies": includes_system_dependencies,
        "includes_firmware_microcode": includes_firmware_microcode,
        "caveats": list(caveats),
        "scope_note": _COMPOSITION_SCOPE_NOTE,
    }


def _catalog_composition(validator_mod, catalog: dict) -> dict:
    fn = getattr(validator_mod, "catalog_composition", None)
    if callable(fn):
        try:
            result = fn(catalog)
            if isinstance(result, dict):
                return {
                    key: int(result.get(key, 0))
                    for key in ("FOSS", "Mixed", "Proprietary", "Unknown")
                }
        except Exception:
            pass
    counts = {"FOSS": 0, "Mixed": 0, "Proprietary": 0, "Unknown": 0}
    for entry in (catalog or {}).values():
        cls = entry.get("license_class") if isinstance(entry, dict) else None
        counts[cls if cls in counts else "Unknown"] += 1
    return counts


def _normalize_composition(profile: dict, comp: dict) -> dict:
    counts = {
        key: int((comp.get("counts") or {}).get(key, 0))
        for key in ("FOSS", "Mixed", "Proprietary", "Unknown")
    }
    defaults = comp.get("default_counts")
    if not isinstance(defaults, dict):
        defaults = counts
    default_counts = {
        key: int(defaults.get(key, 0))
        for key in ("FOSS", "Mixed", "Proprietary", "Unknown")
    }
    total = int(comp.get("total", sum(counts.values())))
    manifest_foss_only = comp.get("manifest_foss_only")
    if not isinstance(manifest_foss_only, bool):
        manifest_foss_only = bool(comp.get("foss_only"))
    caveats = [str(item) for item in (comp.get("caveats") or [])]
    is_base = isinstance(profile, dict) and (
        profile.get("kind") == "base" or profile.get("id") == "base"
    )
    if is_base and not any(
        "linux-firmware" in item and "FOSS_POLICY" in item for item in caveats
    ):
        caveats.append(_BASE_COMPOSITION_CAVEAT)
    if is_base:
        foss_only = False
    else:
        foss_only = bool(manifest_foss_only and not caveats)
    classification = str(comp.get("classification") or "")
    if is_base and manifest_foss_only:
        if not classification or "FOSS-only" in classification:
            classification = "FOSS declarado con excepción de firmware/sistema"
    elif not classification:
        if foss_only:
            classification = "FOSS-only"
        else:
            parts = [label for label in ("Mixed", "Proprietary", "Unknown") if counts[label]]
            classification = "/".join(parts) or "Unknown"
    packages = profile.get("packages") if isinstance(profile, dict) else None
    declared_names = [
        str(pkg.get("name", ""))
        for pkg in (packages if isinstance(packages, list) else [])
        if isinstance(pkg, dict)
    ]
    includes_firmware_microcode = comp.get("includes_firmware_microcode")
    if not isinstance(includes_firmware_microcode, bool):
        includes_firmware_microcode = any(
            name in _FIRMWARE_MICROCODE_PACKAGES or name.startswith("linux-firmware-")
            for name in declared_names
        )
    includes_system_dependencies = comp.get("includes_system_dependencies")
    if not isinstance(includes_system_dependencies, bool):
        includes_system_dependencies = any(
            name in _SYSTEM_DEPENDENCY_PACKAGES for name in declared_names
        )
    return {
        "counts": counts,
        "default_counts": default_counts,
        "nonfree_packages": list(comp.get("nonfree_packages") or []),
        "unknown_packages": list(comp.get("unknown_packages") or []),
        "total": total,
        "manifest_foss_only": bool(manifest_foss_only),
        "foss_only": foss_only,
        "has_nonfree": bool(comp.get("has_nonfree", counts["Mixed"] or counts["Proprietary"])),
        "classification": classification,
        "scope": str(comp.get("scope") or "manifest-declared"),
        "declared_only": True,
        "includes_system_dependencies": includes_system_dependencies,
        "includes_firmware_microcode": includes_firmware_microcode,
        "caveats": caveats,
        "scope_note": str(comp.get("scope_note") or _COMPOSITION_SCOPE_NOTE),
    }


def _profile_composition(validator_mod, profile: dict, catalog: dict) -> dict:
    fn = getattr(validator_mod, "license_composition", None)
    if callable(fn):
        try:
            result = fn(profile, catalog)
            if isinstance(result, dict) and isinstance(result.get("counts"), dict):
                return _normalize_composition(profile, result)
        except Exception:
            pass
    return _normalize_composition(profile, _fallback_composition(profile, catalog))


def _profiles_report(
    *,
    profiles_root=None,
    state_dir=None,
    selection_file=None,
    installed_packages=None,
) -> dict:
    report: dict = {
        "available": False,
        "ok": False,
        "error": "",
        "status_error": "",
        "root": "",
        "catalog_packages": 0,
        "profile_count": 0,
        "profiles": [],
        "catalog_composition": {
            "FOSS": 0,
            "Mixed": 0,
            "Proprietary": 0,
            "Unknown": 0,
        },
        "installed_composition": None,
        "statuses": {},
        "foss_only_profiles": [],
        "manifest_foss_only_profiles": [],
        "caveat_profiles": [],
        "composition_scope_note": _COMPOSITION_SCOPE_NOTE,
        "nonfree_profiles": [],
        "unknown_profiles": [],
    }
    try:
        from . import profiles as cli_profiles
    except Exception as exc:  # pragma: no cover - módulo presente en la CLI
        report["error"] = f"{type(exc).__name__}: {exc}"
        return report
    try:
        root = cli_profiles.profiles_root(profiles_root)
        pdir = Path(root)
        validator_mod = cli_profiles.load_validator(profiles_root)
        catalog, profiles_map = validator_mod.validate_all(
            pdir, pdir / "catalog" / "verified-packages.yaml"
        )
    except Exception as exc:
        code = getattr(exc, "code", type(exc).__name__)
        message = getattr(exc, "message", str(exc))
        report["root"] = str(profiles_root or "")
        report["error"] = f"{code}: {message}"
        return report
    rows_by_id: dict[str, dict] = {}
    status_error = ""
    try:
        rows = cli_profiles.status_report(
            profiles_dir=profiles_root,
            state_dir=state_dir,
            installed_packages=installed_packages,
            selection_file=selection_file,
            allow_unknown_packages=True,
        )
        rows_by_id = {
            str(row.get("id")): row for row in rows if isinstance(row, dict)
        }
    except Exception as exc:
        code = getattr(exc, "code", type(exc).__name__)
        message = getattr(exc, "message", str(exc))
        status_error = f"{code}: {message}"
    catalog_comp = _catalog_composition(validator_mod, catalog)
    scope_note_fn = getattr(validator_mod, "composition_scope_note", None)
    scope_note = (
        str(scope_note_fn())
        if callable(scope_note_fn)
        else str(
            getattr(validator_mod, "COMPOSITION_SCOPE_NOTE", _COMPOSITION_SCOPE_NOTE)
        )
    )
    profiles_info: list[dict] = []
    status_counts: dict[str, int] = {}
    foss_only_ids: list[str] = []
    manifest_foss_ids: list[str] = []
    caveat_profiles: list[dict] = []
    nonfree_profiles: list[dict] = []
    unknown_profiles: list[dict] = []
    for pid in sorted(profiles_map):
        doc = profiles_map[pid]
        comp = _profile_composition(validator_mod, doc, catalog)
        row = rows_by_id.get(pid, {})
        status = str(row.get("status", "unknown")) if row else "unknown"
        status_counts[status] = status_counts.get(status, 0) + 1
        counts = comp["counts"]
        info = {
            "id": pid,
            "name": doc.get("name", pid) if isinstance(doc, dict) else pid,
            "kind": doc.get("kind", "") if isinstance(doc, dict) else "",
            "status": status,
            "status_label": str(row.get("status_label", "Unknown")) if row else "Unknown",
            "registered": bool(row.get("registered", False)) if row else False,
            "composition": dict(counts),
            "default_composition": dict(comp["default_counts"]),
            "manifest_foss_only": bool(comp.get("manifest_foss_only")),
            "foss_only": bool(comp["foss_only"]),
            "has_nonfree": bool(comp["has_nonfree"]),
            "classification": str(comp["classification"]),
            "includes_system_dependencies": bool(
                comp.get("includes_system_dependencies")
            ),
            "includes_firmware_microcode": bool(
                comp.get("includes_firmware_microcode")
            ),
            "caveats": list(comp.get("caveats") or []),
            "scope_note": str(comp.get("scope_note") or scope_note),
            "nonfree_packages": list(comp["nonfree_packages"]),
            "unknown_packages": list(comp["unknown_packages"]),
        }
        profiles_info.append(info)
        if info["foss_only"]:
            foss_only_ids.append(pid)
        if info["manifest_foss_only"]:
            manifest_foss_ids.append(pid)
        if info["caveats"]:
            caveat_profiles.append(
                {
                    "id": pid,
                    "classification": info["classification"],
                    "caveats": list(info["caveats"]),
                }
            )
        if info["has_nonfree"]:
            nonfree_profiles.append(
                {
                    "id": pid,
                    "Mixed": counts["Mixed"],
                    "Proprietary": counts["Proprietary"],
                    "classification": info["classification"],
                }
            )
        if counts["Unknown"] or info["classification"] == "Unknown":
            unknown_profiles.append(
                {"id": pid, "Unknown": counts["Unknown"]}
            )
    installed_comp = None
    if installed_packages is not None:
        installed_comp = {
            "FOSS": 0,
            "Mixed": 0,
            "Proprietary": 0,
            "Unknown": 0,
            "unmapped": 0,
        }
        for name in sorted(str(item) for item in installed_packages):
            entry = catalog.get(name) if isinstance(catalog.get(name), dict) else None
            cls = entry.get("license_class") if entry else None
            if cls not in ("FOSS", "Mixed", "Proprietary"):
                cls = "Unknown"
                installed_comp["unmapped"] += 1
            installed_comp[cls] += 1
    report.update(
        {
            "available": True,
            "ok": not status_error,
            "root": str(pdir),
            "catalog_packages": len(catalog),
            "profile_count": len(profiles_info),
            "profiles": profiles_info,
            "statuses": status_counts,
            "status_error": status_error,
            "catalog_composition": catalog_comp,
            "installed_composition": installed_comp,
            "foss_only_profiles": foss_only_ids,
            "manifest_foss_only_profiles": manifest_foss_ids,
            "caveat_profiles": caveat_profiles,
            "composition_scope_note": scope_note,
            "nonfree_profiles": nonfree_profiles,
            "unknown_profiles": unknown_profiles,
        }
    )
    return report


# ---------------------------------------------------------------------------
# Recolección de contexto


def _gather(
    info=None,
    repo=None,
    *,
    packages=None,
    config=None,
    installed_packages=_UNSET,
    probes=None,
    profiles_state=None,
    firmware_present=None,
    profiles_root=None,
    state_dir=None,
    selection_file=None,
) -> dict:
    info = info if info is not None else system.collect()
    repo = repo if repo is not None else repo_summary()
    packages = packages if packages is not None else system.package_state()
    config = config if config is not None else system.zankouria_config()
    if firmware_present is None:
        firmware_present = _firmware_present()
    if installed_packages is _UNSET:
        try:
            installed = system.installed_package_names()
        except Exception:
            installed = None
    else:
        installed = installed_packages
    if probes is None:
        try:
            probes = system.hardware_probes()
        except Exception as exc:
            probes = {"error": f"{type(exc).__name__}: {exc}"}
    probes = _as_dict(probes)
    if profiles_state is None:
        try:
            profiles_state = _profiles_report(
                profiles_root=profiles_root,
                state_dir=state_dir,
                selection_file=selection_file,
                installed_packages=installed,
            )
        except Exception as exc:
            profiles_state = {
                "available": False,
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "profiles": [],
            }
    return {
        "info": info,
        "repo": _as_dict(repo),
        "packages": _as_dict(packages),
        "config": _as_dict(config),
        "firmware_present": bool(firmware_present),
        "installed_packages": installed,
        "probes": probes,
        "profiles": _as_dict(profiles_state),
    }


# ---------------------------------------------------------------------------
# Check builders


def _build_checks(ctx: dict) -> list[Check]:
    info = ctx["info"]
    repo = ctx["repo"]
    packages = ctx["packages"]
    config = ctx["config"]
    probes = ctx["probes"]
    installed = ctx["installed_packages"]
    profiles_state = ctx["profiles"]
    results: list[Check] = []

    results.append(
        _check(
            "Distribución",
            OK if str(getattr(info, "distro", "")).startswith("Zankouria") else WARN,
            getattr(info, "distro", "desconocida"),
            "distribution",
        )
    )
    results.append(_check("Kernel", OK, getattr(info, "kernel", ""), "kernel"))
    results.append(
        _check(
            "Arquitectura",
            OK if getattr(info, "arch", "") == "x86_64" else WARN,
            getattr(info, "arch", ""),
            "arch",
        )
    )
    cpu_probe = _as_dict(probes.get("cpu"))
    cpu_vendor = str(cpu_probe.get("vendor", "") or "")
    micro = _as_dict(probes.get("microcode"))
    micro_rev = str(micro.get("revision", "") or cpu_probe.get("microcode", "") or "")
    cpu_detail = f"{getattr(info, 'cpu', 'desconocida')} ({getattr(info, 'cores', 0)} hilos)"
    if cpu_vendor and cpu_vendor != "desconocido":
        cpu_detail += f"; {cpu_vendor}"
    if micro_rev:
        cpu_detail += f"; microcódigo {micro_rev}"
    results.append(_check("CPU", OK, cpu_detail, "cpu"))
    results.append(
        _check(
            "Memoria",
            OK if getattr(info, "memory_total", 0) >= 2 * 1024**3 else WARN,
            f"{human_bytes(getattr(info, 'memory_total', 0))} total, "
            f"{human_bytes(getattr(info, 'memory_available', 0))} disponible",
            "memory",
        )
    )
    results.append(
        _check(
            "Almacenamiento",
            OK if getattr(info, "storage_free", 0) >= 2 * 1024**3 else WARN,
            f"{human_bytes(getattr(info, 'storage_free', 0))} libres de "
            f"{human_bytes(getattr(info, 'storage_total', 0))}",
            "storage",
        )
    )
    results.append(
        _check(
            "Gestor de paquetes",
            OK if "Pacman" in str(getattr(info, "pacman", "")) else WARN,
            getattr(info, "pacman", ""),
            "pacman",
        )
    )
    results.append(
        _check(
            "Escritorio",
            OK if getattr(info, "desktop", "") != "ninguno" else WARN,
            getattr(info, "desktop", ""),
            "desktop",
        )
    )
    results.append(
        _check(
            "Sesión",
            OK if getattr(info, "session", "") == "wayland" else INFO,
            getattr(info, "session", ""),
            "session",
        )
    )

    virt = _as_dict(probes.get("virtualization"))
    if virt.get("error"):
        virt_status = INFO
        virt_detail = f"no verificable: {virt.get('error')}"
    else:
        hardware = str(virt.get("hardware", "unknown"))
        virt_detail = str(virt.get("detail") or "sin detalle de virtualización")
        if hardware == "physical":
            virt_status = OK
        else:
            virt_status = INFO
            if hardware in ("vm", "container"):
                virt_detail += "; detección de entorno, no certifica hardware físico/runtime"
    results.append(_check("Virtualización", virt_status, virt_detail, "virtualization"))

    names = repo.get("names") or []
    base_repos_ok = "core" in names and "extra" in names
    results.append(
        _check(
            "Repositorios base",
            OK if base_repos_ok else WARN,
            ", ".join(names)
            if base_repos_ok
            else f"faltan core/extra (configurados: {', '.join(names) or 'ninguno'})",
            "repos",
        )
    )
    results.append(
        _check(
            "Repositorio Zankouria",
            OK if repo.get("zankouria_configured") else WARN,
            "configurado" if repo.get("zankouria_configured") else "no configurado",
            "zankouria_repo",
        )
    )

    parse_errors = list(repo.get("parse_errors") or [])
    for key in ("duplicates", "contradictions", "unknown_options"):
        for item in repo.get(key) or []:
            if item not in parse_errors:
                parse_errors.append(item)
    insecure = list(repo.get("insecure") or [])
    insecure_details = _as_dict(repo.get("insecure_details"))
    if parse_errors:
        results.append(
            _check(
                "Firmas de pacman",
                WARN,
                "pacman.conf con errores/Include inválido: "
                + "; ".join(str(e) for e in parse_errors),
                "pacman_signatures",
            )
        )
    elif insecure:
        details = []
        for name in insecure:
            reasons = insecure_details.get(name) or []
            details.append(
                f"{name}: " + ("; ".join(reasons) if reasons else "SigLevel debilitado")
            )
        results.append(
            _check(
                "Firmas de pacman",
                WARN,
                "INSEGURA — " + " | ".join(details),
                "pacman_signatures",
            )
        )
    elif "repos" in repo:
        detail = "todos los repositorios exigen firmas de paquetes (Required/TrustedOnly)"
        hardened = repo.get("hardened_overrides") or []
        weakened = repo.get("weakened_overrides") or []
        if hardened:
            detail += f"; overrides endurecidos detectados: {', '.join(hardened)}"
        if weakened:
            detail += f"; overrides debilitados detectados: {', '.join(weakened)}"
        results.append(
            _check("Firmas de pacman", OK, detail, "pacman_signatures")
        )
    else:
        results.append(
            _check(
                "Firmas de pacman",
                WARN,
                "estado de firmas no disponible (no se asume OK)",
                "pacman_signatures",
            )
        )
    results.append(
        _check(
            "Firmas de desarrollo",
            INFO,
            (
                "clave dev presente (solo desarrollo; no es ancla de producción)"
                if repo.get("dev_key")
                else "sin clave dev"
            ),
            "dev_key",
        )
    )

    keyring = repo.get("keyring")
    keyring_path = str(repo.get("keyring_path") or "/etc/pacman.d/gnupg")
    if keyring is True:
        keyring_files = repo.get("keyring_files") or []
        extra = f" ({len(keyring_files)} entradas)" if keyring_files else ""
        results.append(
            _check(
                "Keyring pacman",
                OK,
                f"presente en {keyring_path}{extra}; confianza de firmas depende de claves importadas",
                "keyring_pacman",
            )
        )
    elif keyring is False:
        results.append(
            _check(
                "Keyring pacman",
                WARN,
                f"ausente en {keyring_path}; no se asume verificación de firmas operativa",
                "keyring_pacman",
            )
        )
    else:
        results.append(
            _check(
                "Keyring pacman",
                INFO,
                f"estado no verificable en {keyring_path}",
                "keyring_pacman",
            )
        )

    multilib_info = _as_dict(repo.get("multilib"))
    if multilib_info:
        multilib_configured = bool(multilib_info.get("configured"))
        multilib_secure = multilib_info.get("secure")
        multilib_sig = str(multilib_info.get("effective_siglevel") or "")
    else:
        multilib_entry = next(
            (
                entry
                for entry in (repo.get("repos") or [])
                if getattr(entry, "name", None) == "multilib"
            ),
            None,
        )
        multilib_configured = "multilib" in names or multilib_entry is not None
        multilib_secure = getattr(multilib_entry, "secure", None) if multilib_entry else None
        multilib_sig = getattr(multilib_entry, "effective_siglevel", "") if multilib_entry else ""
    if not multilib_configured:
        results.append(
            _check(
                "Multilib",
                INFO,
                "no habilitado en pacman.conf (opcional; no se modifica pacman.conf)",
                "multilib",
            )
        )
    elif multilib_secure is False:
        results.append(
            _check(
                "Multilib",
                WARN,
                f"Multilib configurado pero con firmas debilitadas ({multilib_sig or 'sin SigLevel seguro'})",
                "multilib",
            )
        )
    elif multilib_secure is True:
        results.append(
            _check(
                "Multilib",
                OK,
                f"Multilib configurado con firmas seguras ({multilib_sig or 'Required'})",
                "multilib",
            )
        )
    else:
        results.append(
            _check(
                "Multilib",
                INFO,
                "configurado; estado de firmas no verificado",
                "multilib",
            )
        )

    firmware_ok = ctx["firmware_present"]
    firmware_detail = (
        "presente en /usr/lib/firmware (presencia no certifica carga ni soporte efectivo)"
        if firmware_ok
        else "ausente en /usr/lib/firmware (no se asume soporte de firmware)"
    )
    if installed is not None:
        pkg_installed = "linux-firmware" in installed
        firmware_detail += (
            f"; paquete linux-firmware: {'instalado' if pkg_installed else 'ausente'}"
        )
    results.append(
        _check(
            "Firmware",
            OK if firmware_ok else WARN,
            firmware_detail,
            "firmware",
        )
    )

    vendor = str(micro.get("vendor") or cpu_vendor or "desconocido")
    revision = str(micro.get("revision") or micro_rev or "")
    expected_ucode = str(micro.get("expected_package") or "")
    virt_hardware = str(virt.get("hardware", "unknown"))
    if micro.get("error"):
        results.append(
            _check(
                "Microcódigo",
                INFO,
                f"no verificable: {micro.get('error')}",
                "microcode",
            )
        )
    elif virt_hardware in ("vm", "container"):
        results.append(
            _check(
                "Microcódigo",
                INFO,
                f"entorno {virt_hardware} ({virt.get('type', 'desconocido')}): "
                f"vendor {vendor}, revisión {revision or 'no expuesta'}; "
                "no certifica microcódigo del hardware físico",
                "microcode",
            )
        )
    elif not expected_ucode:
        results.append(
            _check(
                "Microcódigo",
                INFO,
                f"vendor {vendor}: sin paquete de microcódigo esperado conocido "
                f"(revisión {revision or 'no expuesta'})",
                "microcode",
            )
        )
    else:
        pkg_ok = (expected_ucode in installed) if installed is not None else None
        if pkg_ok is False:
            results.append(
                _check(
                    "Microcódigo",
                    WARN,
                    f"{vendor}: revisión {revision or 'no expuesta'}; "
                    f"paquete {expected_ucode} ausente",
                    "microcode",
                )
            )
        elif pkg_ok is True:
            if revision:
                results.append(
                    _check(
                        "Microcódigo",
                        OK,
                        f"{vendor}: revisión {revision} visible en "
                        f"{micro.get('source') or '/proc/cpuinfo'}; paquete "
                        f"{expected_ucode} instalado (no certifica última versión del fabricante)",
                        "microcode",
                    )
                )
            else:
                results.append(
                    _check(
                        "Microcódigo",
                        WARN,
                        f"{vendor}: paquete {expected_ucode} instalado pero revisión "
                        "no visible en /proc/cpuinfo ni sysfs",
                        "microcode",
                    )
                )
        else:
            results.append(
                _check(
                    "Microcódigo",
                    INFO,
                    f"{vendor}: revisión {revision or 'no expuesta'}; paquete "
                    f"{expected_ucode} no verificable (pacman -Qq no disponible)",
                    "microcode",
                )
            )

    wifi = _as_dict(probes.get("wifi"))
    if wifi.get("error"):
        results.append(
            _check("Wi-Fi", INFO, f"no verificable: {wifi.get('error')}", "wifi")
        )
    else:
        wifi_ifaces = wifi.get("interfaces") or []
        wifi_rfkill = wifi.get("rfkill") or []
        if not wifi.get("hardware_present") and not wifi_ifaces and not wifi_rfkill:
            results.append(
                _check(
                    "Wi-Fi",
                    INFO,
                    "sin interfaz/adaptador Wi-Fi detectado en /sys/class/net ni rfkill",
                    "wifi",
                )
            )
        else:
            parts = []
            for item in wifi_ifaces:
                if not isinstance(item, dict):
                    continue
                extra = f", driver {item.get('driver')}" if item.get("driver") else ""
                parts.append(
                    f"{item.get('name', '?')} ({item.get('state', 'unknown')}{extra})"
                )
            if not parts:
                parts.append("sin interfaz de red Wi-Fi registrada")
            rk = []
            for item in wifi_rfkill:
                if isinstance(item, dict):
                    rk.append(
                        f"{item.get('name', '?')}: soft={item.get('soft_blocked')} hard={item.get('hard_blocked')}"
                    )
            detail = "detectado: " + ", ".join(parts)
            if rk:
                detail += "; rfkill " + ", ".join(rk)
            else:
                detail += "; sin entrada rfkill wlan"
            if wifi.get("blocked"):
                detail += "; bloqueado por rfkill"
            detail += "; sin prueba de asociación/conectividad"
            results.append(
                _check(
                    "Wi-Fi",
                    WARN if wifi.get("blocked") else OK,
                    detail,
                    "wifi",
                )
            )

    bt = _as_dict(probes.get("bluetooth"))
    if bt.get("error"):
        results.append(
            _check("Bluetooth", INFO, f"no verificable: {bt.get('error')}", "bluetooth")
        )
    else:
        adapters = bt.get("adapters") or []
        bt_rfkill = bt.get("rfkill") or []
        if not bt.get("hardware_present") and not adapters and not bt_rfkill:
            results.append(
                _check(
                    "Bluetooth",
                    INFO,
                    "sin adaptador Bluetooth detectado en /sys/class/bluetooth ni rfkill",
                    "bluetooth",
                )
            )
        else:
            adapter_text = ", ".join(
                str(item.get("name", "?"))
                for item in adapters
                if isinstance(item, dict)
            ) or "sin adaptador hci registrado"
            service = _as_dict(services_map(probes).get("bluetooth"))
            service_state = str(service.get("state", "unknown"))
            rk = ", ".join(
                str(item.get("name", "?"))
                for item in bt_rfkill
                if isinstance(item, dict)
            )
            detail = (
                f"adaptador(es): {adapter_text}; bluez bluetooth.service={service_state}"
                + (f"; rfkill {rk}" if rk else "")
            )
            if bt.get("blocked"):
                detail += "; bloqueado por rfkill"
            detail += "; sin prueba de emparejamiento/A2DP"
            if bt.get("blocked"):
                status = WARN
            elif service_state == "active":
                status = OK
            elif service_state in ("inactive", "failed"):
                status = WARN
            else:
                status = INFO
            results.append(_check("Bluetooth", status, detail, "bluetooth"))

    nm = _as_dict(probes.get("networkmanager"))
    if nm.get("error"):
        results.append(
            _check(
                "NetworkManager",
                INFO,
                f"no verificable: {nm.get('error')}",
                "networkmanager",
            )
        )
    else:
        nm_service = _as_dict(nm.get("service"))
        nm_state = str(nm_service.get("state", "unknown"))
        nm_pkg_ok = ("networkmanager" in installed) if installed is not None else None
        pkg_text = (
            "instalado"
            if nm_pkg_ok is True
            else "ausente"
            if nm_pkg_ok is False
            else "no verificable"
        )
        detail = (
            f"servicio={nm_state}; config={'presente' if nm.get('config_present') else 'ausente'}; "
            f"paquete networkmanager={pkg_text}; sin prueba de conectividad"
        )
        if nm_state == "active":
            status = OK
        elif nm_state in ("inactive", "failed"):
            status = INFO if nm_pkg_ok is False else WARN
        else:
            status = INFO
        results.append(_check("NetworkManager", status, detail, "networkmanager"))

    gpus = list(getattr(info, "gpus", []) or [])
    if gpus:
        gpu_parts = []
        for gpu in gpus:
            if isinstance(gpu, dict):
                gpu_parts.append(
                    f"{gpu.get('vendor', '?')} {gpu.get('device_id', '?')} "
                    f"({gpu.get('path', '?')})"
                )
        results.append(
            _check(
                "GPU",
                INFO,
                "; ".join(gpu_parts) + "; detección sysfs, no certifica render/cómputo",
                "gpu",
            )
        )
        driver_parts = []
        missing_driver = False
        for gpu in gpus:
            if not isinstance(gpu, dict):
                continue
            driver = str(gpu.get("driver") or "")
            label = f"{gpu.get('vendor', '?')} {gpu.get('device_id', '?')}"
            if driver:
                driver_parts.append(f"{label}: {driver}")
            else:
                missing_driver = True
                driver_parts.append(f"{label}: sin driver vinculado en sysfs")
        results.append(
            _check(
                "Driver GPU",
                WARN if missing_driver else OK,
                "; ".join(driver_parts),
                "gpu_driver",
            )
        )
        if any(
            isinstance(gpu, dict) and gpu.get("vendor") == "NVIDIA"
            for gpu in gpus
        ):
            results.append(
                _check(
                    "NVIDIA",
                    INFO,
                    "detectada; la integración oficial no está incluida en Zankouria 0.1",
                    "nvidia",
                )
            )
    else:
        results.append(
            _check("GPU", INFO, "no detectada por /sys/class/drm", "gpu")
        )
        results.append(
            _check(
                "Driver GPU",
                INFO,
                "no aplica (sin GPU detectada en /sys/class/drm)",
                "gpu_driver",
            )
        )

    vulkan = _as_dict(probes.get("vulkan"))
    if vulkan.get("error"):
        results.append(
            _check("Vulkan", INFO, f"no verificable: {vulkan.get('error')}", "vulkan")
        )
    else:
        icds = vulkan.get("icds") or []
        errors = vulkan.get("errors") or []
        if not icds:
            detail = "sin manifiestos ICD Vulkan legibles en /usr/share/vulkan/icd.d, /etc/vulkan/icd.d ni /usr/local/share/vulkan/icd.d"
            if errors:
                detail += f"; errores: {'; '.join(str(e) for e in errors)}"
            results.append(_check("Vulkan", INFO, detail, "vulkan"))
        else:
            icd_parts = []
            missing_lib = False
            for item in icds:
                if not isinstance(item, dict):
                    continue
                lib_state = "librería presente" if item.get("library_present") else "librería ausente"
                if not item.get("library_present"):
                    missing_lib = True
                icd_parts.append(
                    f"{item.get('name', '?')} ({item.get('library') or 'sin library_path'}: {lib_state})"
                )
            detail = (
                "ICD(s) Vulkan: " + "; ".join(icd_parts)
                + "; detección de manifiestos/librerías, sin prueba de render/cómputo"
            )
            if errors:
                detail += f"; errores: {'; '.join(str(e) for e in errors)}"
            results.append(
                _check(
                    "Vulkan",
                    WARN if missing_lib else OK,
                    detail,
                    "vulkan",
                )
            )

    plasma = getattr(info, "plasma", "") or "no disponible"
    kdesktop = any(
        token in str(getattr(info, "desktop", "")).lower() for token in ("kde", "plasma")
    )
    kde_package_text = ""
    if installed is not None:
        wanted = ("plasma-desktop", "plasma-workspace", "kwin", "sddm")
        present = [name for name in wanted if name in installed]
        absent = [name for name in wanted if name not in installed]
        kde_package_text = (
            f"; paquetes KDE: presentes={present or 'ninguno'}, ausentes={absent or 'ninguno'}"
        )
    if kdesktop:
        results.append(
            _check(
                "Plasma",
                OK if plasma != "no disponible" else WARN,
                (
                    plasma
                    if plasma != "no disponible"
                    else "sesión KDE sin plasmashell disponible"
                )
                + kde_package_text,
                "plasma",
            )
        )
    else:
        results.append(
            _check(
                "Plasma",
                INFO,
                f"sesión no KDE/Plasma; {plasma}" + kde_package_text,
                "plasma",
            )
        )

    sddm = _as_dict(probes.get("sddm"))
    if sddm.get("error"):
        results.append(
            _check("SDDM", INFO, f"no verificable: {sddm.get('error')}", "sddm")
        )
    else:
        sddm_service = _as_dict(sddm.get("service"))
        sddm_state_name = str(sddm_service.get("state", "unknown"))
        dm = _as_dict(sddm.get("display_manager"))
        dm_target = str(dm.get("target") or "")
        config_files = sddm.get("config_files") or []
        sddm_pkg_ok = ("sddm" in installed) if installed is not None else None
        pkg_text = (
            "instalado"
            if sddm_pkg_ok is True
            else "ausente"
            if sddm_pkg_ok is False
            else "no verificable"
        )
        detail = (
            f"servicio={sddm_state_name}; display-manager="
            f"{dm_target or ('presente' if dm.get('present') else 'no configurado')}; "
            f"config={len(config_files)} archivo(s); paquete sddm={pkg_text}; "
            "sin prueba de login gráfico"
        )
        if sddm_state_name == "active" or dm_target == "sddm.service":
            status = OK if sddm_state_name in ("active", "unknown") else WARN
        elif sddm_pkg_ok is True and sddm_state_name in ("inactive", "failed"):
            status = WARN
        elif sddm_pkg_ok is False:
            status = INFO
        else:
            status = INFO
        results.append(_check("SDDM", status, detail, "sddm"))

    services_map_dict = services_map(probes)
    services_obj = _as_dict(services_map_dict)
    if not services_obj:
        results.append(
            _check(
                "Servicios",
                INFO,
                "systemd/servicios no verificables en este entorno",
                "services",
            )
        )
    else:
        parts = []
        states: list[str] = []
        inactive_present = False
        for name in sorted(services_obj):
            item = _as_dict(services_obj.get(name))
            state = str(item.get("state", "unknown"))
            states.append(state)
            if state == "inactive" and item.get("unit_present"):
                inactive_present = True
            detail_parts = [state]
            if item.get("detail"):
                detail_parts.append(str(item.get("detail")))
            parts.append(f"{name}={'/'.join(detail_parts)}")
        if all(state == "active" for state in states):
            status = OK
        elif any(state == "failed" for state in states):
            status = WARN
        elif inactive_present:
            status = WARN
        else:
            status = INFO
        results.append(
            _check(
                "Servicios",
                status,
                "; ".join(parts) + "; systemctl is-active (solo lectura, sin root)",
                "services",
            )
        )

    if packages.get("installed") is None:
        results.append(
            _check(
                "Paquetes",
                WARN,
                str(packages.get("detail") or "pacman no disponible"),
                "packages",
            )
        )
    elif packages.get("upgradable") is None:
        results.append(
            _check(
                "Paquetes",
                WARN,
                f"{packages['installed']} instalados; "
                f"{packages.get('detail') or 'actualizaciones no disponibles'}",
                "packages",
            )
        )
    else:
        results.append(
            _check(
                "Paquetes",
                OK,
                f"{packages['installed']} instalados, {packages['upgradable']} actualizables",
                "packages",
            )
        )

    if config.get("present") and config.get("version"):
        detail = (
            f"versión {config['version']} canal {config.get('channel') or 'desconocido'}"
        )
        results.append(_check("Configuración Zankouria", OK, detail, "config"))
    else:
        results.append(
            _check(
                "Configuración Zankouria",
                WARN,
                f"ausente o incompleta en {config.get('path', '/etc/zankouria')}",
                "config",
            )
        )

    if not profiles_state.get("available"):
        results.append(
            _check(
                "Perfiles",
                WARN,
                f"catálogo/validador de perfiles no disponible: "
                f"{profiles_state.get('error') or 'sin detalle'}; instala zankouria-profiles",
                "profiles",
            )
        )
        results.append(
            _check(
                "Composición FOSS",
                WARN,
                "no verificable sin catálogo/manifiestos de perfiles instalados "
                f"({profiles_state.get('error') or 'sin detalle'})",
                "composition",
            )
        )
    else:
        statuses = profiles_state.get("statuses") or {}
        status_text = ", ".join(
            f"{key}={value}" for key, value in sorted(statuses.items())
        ) or "sin estados"
        pdetail = (
            f"{profiles_state.get('profile_count', 0)} perfiles en "
            f"{profiles_state.get('root', '?')}: {status_text}"
        )
        status_error = str(profiles_state.get("status_error") or "")
        if status_error:
            pdetail += f"; error de estado: {status_error}"
        any_unknown = bool(statuses) and all(
            key == "unknown" for key in statuses
        )
        if status_error or statuses.get("inconsistent"):
            pstatus = WARN
        elif any_unknown:
            pstatus = INFO
        else:
            pstatus = OK
        results.append(_check("Perfiles", pstatus, pdetail, "profiles"))

        catalog_comp = _as_dict(profiles_state.get("catalog_composition"))
        foss_only = profiles_state.get("foss_only_profiles") or []
        caveat_profiles = profiles_state.get("caveat_profiles") or []
        nonfree = profiles_state.get("nonfree_profiles") or []
        unknown_profiles = profiles_state.get("unknown_profiles") or []
        scope_note = str(
            profiles_state.get("composition_scope_note")
            or _COMPOSITION_SCOPE_NOTE
        )
        caveat_text = "; ".join(
            f"{item.get('id')} ({item.get('classification', 'excepción')})"
            for item in caveat_profiles
            if isinstance(item, dict)
        ) or "ninguno"
        caveat_details = []
        for item in caveat_profiles:
            if not isinstance(item, dict):
                continue
            notes = item.get("caveats") or []
            if notes:
                caveat_details.append(f"{item.get('id')}: {notes[0]}")
        nonfree_text = "; ".join(
            f"{item.get('id')} (Mixed={item.get('Mixed', 0)}, "
            f"Proprietary={item.get('Proprietary', 0)})"
            for item in nonfree
            if isinstance(item, dict)
        ) or "ninguno"
        unknown_text = "; ".join(
            f"{item.get('id')} (Unknown={item.get('Unknown', 0)})"
            for item in unknown_profiles
            if isinstance(item, dict)
        ) or "ninguno"
        cdetail = (
            f"Catálogo ({profiles_state.get('catalog_packages', 0)} paquetes): "
            f"FOSS={catalog_comp.get('FOSS', 0)}, "
            f"Mixed={catalog_comp.get('Mixed', 0)}, "
            f"Proprietary={catalog_comp.get('Proprietary', 0)}, "
            f"Unknown={catalog_comp.get('Unknown', 0)}; "
            f"perfiles FOSS declarados sin excepción conocida (manifiesto)="
            f"{', '.join(foss_only) or 'ninguno'}; "
            f"perfiles con excepción de firmware/sistema={caveat_text}; "
            f"perfiles con Mixed/Proprietary={nonfree_text}; "
            f"perfiles con Unknown={unknown_text}"
        )
        if caveat_details:
            cdetail += "; detalle de excepciones: " + " | ".join(caveat_details)
        installed_comp = profiles_state.get("installed_composition")
        if isinstance(installed_comp, dict):
            cdetail += (
                f"; paquetes instalados catalogados: FOSS={installed_comp.get('FOSS', 0)}, "
                f"Mixed={installed_comp.get('Mixed', 0)}, "
                f"Proprietary={installed_comp.get('Proprietary', 0)}, "
                f"Unknown/no catalogados={installed_comp.get('Unknown', 0)} "
                f"(no catalogados={installed_comp.get('unmapped', 0)})"
            )
        else:
            cdetail += "; composición de instalados no verificable (pacman -Qq no disponible)"
        cdetail += f"; advertencia/alcance: {scope_note}"
        cstatus = (
            WARN
            if catalog_comp.get("Unknown", 0) or unknown_profiles
            else INFO
        )
        results.append(
            _check("Composición FOSS", cstatus, cdetail, "composition")
        )

    results.append(
        _check(
            "Frameworks AI",
            INFO,
            "no incluidos en Zankouria 0.1; sin verificación de backend",
            "frameworks",
        )
    )
    return results


def services_map(probes: dict) -> dict:
    services = probes.get("services") if isinstance(probes, dict) else None
    return services if isinstance(services, dict) else {}


# ---------------------------------------------------------------------------
# API histórica + JSON estable


def checks(
    info=None,
    repo=None,
    *,
    packages=None,
    config=None,
    installed_packages=_UNSET,
    probes=None,
    profiles_state=None,
    firmware_present=None,
    profiles_root=None,
    state_dir=None,
    selection_file=None,
) -> list[Check]:
    ctx = _gather(
        info=info,
        repo=repo,
        packages=packages,
        config=config,
        installed_packages=installed_packages,
        probes=probes,
        profiles_state=profiles_state,
        firmware_present=firmware_present,
        profiles_root=profiles_root,
        state_dir=state_dir,
        selection_file=selection_file,
    )
    return _build_checks(ctx)


def worst_status(results: list[Check]) -> int:
    if any(item.status == ERROR for item in results):
        return 2
    if any(item.status == WARN for item in results):
        return 1
    return 0


def format_results(results: list[Check]) -> str:
    width = max(len(item.name) for item in results) + 2
    lines = []
    for item in results:
        dots = "." * max(2, width - len(item.name))
        lines.append(f"{item.name} {dots} [{item.status}] {item.detail}")
    return "\n".join(lines)


def build_report(
    info=None,
    repo=None,
    *,
    packages=None,
    config=None,
    installed_packages=_UNSET,
    probes=None,
    profiles_state=None,
    firmware_present=None,
    profiles_root=None,
    state_dir=None,
    selection_file=None,
) -> dict:
    ctx = _gather(
        info=info,
        repo=repo,
        packages=packages,
        config=config,
        installed_packages=installed_packages,
        probes=probes,
        profiles_state=profiles_state,
        firmware_present=firmware_present,
        profiles_root=profiles_root,
        state_dir=state_dir,
        selection_file=selection_file,
    )
    results = _build_checks(ctx)
    code = worst_status(results)
    summary = {OK: 0, INFO: 0, WARN: 0, ERROR: 0}
    checks_payload = []
    for index, item in enumerate(results):
        if item.status in summary:
            summary[item.status] += 1
        checks_payload.append(
            {
                "id": item.id or f"check-{index}",
                "name": item.name,
                "status": item.status,
                "detail": item.detail,
            }
        )
    return {
        "schema_version": "1.0",
        "status": STATUS_LABELS[code],
        "code": code,
        "summary": summary,
        "checks": checks_payload,
    }


def report(as_json: bool = False) -> tuple[str, int]:
    if as_json:
        payload = build_report()
        return (
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True),
            int(payload["code"]),
        )
    results = checks()
    return format_results(results), worst_status(results)
