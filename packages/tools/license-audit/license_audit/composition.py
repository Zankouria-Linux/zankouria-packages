"""Composición real/declarada: instalados, perfiles y dependencias transitivas."""

from __future__ import annotations

import collections

from . import AUDIT_SCHEMA_VERSION, __version__
from .classify import CLASSES, classify_license_raw, is_non_foss, join_classes
from .profiles import ROLE_RANK

CATALOG_LICENSE_CLASSES = ("FOSS", "Mixed", "Proprietary", "Unknown")


class CompositionError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


def _norm_class(value) -> str:
    return value if value in CATALOG_LICENSE_CLASSES else "Unknown"


def _merge_extra(extra_catalogs: list[dict]) -> dict[str, dict]:
    merged: dict[str, dict] = {}
    for extra in extra_catalogs:
        for name, entry in extra.items():
            if name not in merged:
                merged[name] = {
                    **entry,
                    "dependencies": list(entry.get("dependencies", [])),
                }
            else:
                merged[name]["dependencies"] = sorted(
                    set(merged[name]["dependencies"]) | set(entry.get("dependencies", []))
                )
    return merged


def build_composition(
    *,
    catalog_doc: dict,
    catalog_index: dict[str, dict],
    catalog_sha256: str,
    profile_resolution: dict | None = None,
    installed: list[dict] | None = None,
    extra_catalogs: list[dict] | None = None,
    input_summary: dict | None = None,
) -> dict:
    resolution = profile_resolution or {
        "profiles": [],
        "declared_packages": {},
        "declared_order": [],
    }
    declared = resolution["declared_packages"]
    installed_by_name = {p["name"]: p for p in (installed or [])}
    extra = _merge_extra(extra_catalogs or [])

    names = set(declared) | set(installed_by_name) | set(extra)
    if not names:
        raise CompositionError(
            "COMPOSITION_EMPTY", "la composición no tiene paquetes instalados ni declarados"
        )

    # Descubrir cierre de dependencias declaradas/instaladas/auxiliares.
    queue = sorted(names)
    discovered = set(names)
    node_dependency_sources: dict[str, dict[str, list[str]]] = {}

    def add_deps(owner: str, source: str, deps: list[str]):
        for dep in deps:
            if not isinstance(dep, str) or not dep:
                continue
            node_dependency_sources.setdefault(owner, {}).setdefault(dep, []).append(source)
            if dep not in discovered:
                discovered.add(dep)
                queue.append(dep)

    while queue:
        name = queue.pop(0)
        if name in declared:
            add_deps(name, "profile", declared[name].get("dependencies", []))
        if name in installed_by_name:
            add_deps(name, "installed", installed_by_name[name].get("depends", []))
        if name in extra:
            add_deps(name, "extra-catalog", extra[name].get("dependencies", []))
        if name in catalog_index:
            cat_deps = catalog_index[name].get("dependencies", [])
            if isinstance(cat_deps, list):
                add_deps(
                    name,
                    "catalog",
                    [d for d in cat_deps if isinstance(d, str)],
                )

    nodes = {}
    for name in sorted(discovered):
        d = declared.get(name)
        i = installed_by_name.get(name)
        x = extra.get(name)
        c = catalog_index.get(name)

        dep_sources = node_dependency_sources.get(name, {})
        dependencies = sorted(dep_sources)
        dependency_provenance = {
            dep: sorted(set(srcs)) for dep, srcs in sorted(dep_sources.items())
        }

        if c is not None:
            catalog_status = "verified"
        elif i is not None or d is not None or x is not None:
            catalog_status = "not_in_catalog"
        else:
            catalog_status = "unresolved"

        provenance = []
        if c is not None:
            provenance.append("catalog")
        if d is not None:
            provenance.append("profile")
        if i is not None:
            provenance.append("installed")
        if x is not None:
            provenance.append("extra-catalog")

        anomalies = []
        details = []

        # Metadatos declarados por perfil frente al catálogo central.
        profile_mismatch = False
        profile_conflict = bool(d and d.get("conflicts"))
        if c is not None and d is not None:
            cat_source = c.get("source")
            cat_class = _norm_class(c.get("license_class"))
            if d.get("source") is not None and d["source"] != cat_source:
                profile_mismatch = True
                details.append(
                    f"source declarado {d['source']!r} != catálogo {cat_source!r}"
                )
            if d.get("license_class") is not None and d["license_class"] != cat_class:
                profile_mismatch = True
                details.append(
                    f"license_class declarada {d['license_class']!r} != catálogo {cat_class!r}"
                )
            # license_class Unknown declarado siempre bloquea.
            if d.get("license_class") == "Unknown":
                profile_mismatch = True
                details.append("perfil declara license_class Unknown")
        if profile_mismatch:
            anomalies.append("PROFILE_METADATA_MISMATCH")
        if profile_conflict:
            anomalies.append("PROFILE_METADATA_CONFLICT")

        # Licencia raw: catálogo central, o fixture instalado/auxiliar (informativo).
        raw = []
        raw_source = "none"
        if c is not None:
            raw = c.get("license_raw") if isinstance(c.get("license_raw"), list) else []
            raw_source = "catalog"
        elif i is not None and i.get("license_raw"):
            raw = i["license_raw"]
            raw_source = "installed"
        elif x is not None and x.get("license_raw"):
            raw = x["license_raw"]
            raw_source = "extra-catalog"
        raw_result = classify_license_raw(raw)
        raw_class = raw_result["class"]

        catalog_class = _norm_class(c.get("license_class")) if c is not None else None
        catalog_class_missing = c is not None and not isinstance(c.get("license_class"), str)

        if c is not None:
            catalog_class = _norm_class(c.get("license_class"))
            if raw_class == "Unknown":
                effective = "Unknown"
            else:
                effective = join_classes(catalog_class, raw_class)
            if catalog_class == "FOSS" and raw_class in ("Mixed", "Proprietary"):
                anomalies.append("RAW_NON_FOSS_CATALOG_DECLARED_FOSS")
                details.append(
                    "license_raw propietario/mixto contradice catalog_license_class=FOSS; fallo cerrado"
                )
                effective = "Unknown"
            if d is not None and d.get("license_class") is not None:
                effective = join_classes(effective, _norm_class(d["license_class"]))
            if profile_mismatch or profile_conflict:
                effective = "Unknown"
        else:
            catalog_class = None
            # Sin entrada en catálogo central no se asume FOSS aunque exista
            # licencia raw en el fixture o en un catálogo local de perfil.
            effective = "Unknown"

        if catalog_status == "not_in_catalog":
            anomalies.append("PACKAGE_NOT_IN_CATALOG")
            details.append("paquete sin entrada en el catálogo central verificado")
        elif catalog_status == "unresolved":
            anomalies.append("UNRESOLVED_DEPENDENCY")
            details.append("dependencia sin metadatos en catálogo, perfil ni fixture instalado")

        if catalog_status == "verified":
            if not raw:
                anomalies.append("RAW_EMPTY")
                details.append("license_raw vacío/missing")
            else:
                if "RAW_INVALID_EXPRESSION" in raw_result["reasons"]:
                    anomalies.append("RAW_INVALID_EXPRESSION")
                    details.append(
                        "expresión de licencia inválida: "
                        + "; ".join(raw_result.get("syntax_errors", []))
                    )
                if "RAW_AMBIGUOUS_TOKEN" in raw_result["reasons"]:
                    anomalies.append("RAW_AMBIGUOUS_TOKEN")
                    details.append(
                        "tokens ambiguos: "
                        + ", ".join(raw_result["ambiguities"] or ["<no-string>"])
                    )
            if catalog_class == "Unknown" or catalog_class_missing:
                anomalies.append("CATALOG_LICENSE_UNKNOWN")
            if raw_class == "FOSS" and catalog_class == "Mixed":
                anomalies.append("MIXED_CLOSURE_NOT_DERIVABLE_FROM_RAW")
            if raw_class == "FOSS" and catalog_class == "Proprietary":
                anomalies.append("PROPRIETARY_CLASS_NOT_DERIVABLE_FROM_RAW")

        # Presencia real vs declarada.
        if i is not None and d is not None:
            presence = "installed+declared"
        elif i is not None:
            presence = "installed"
        elif d is not None:
            presence = "declared"
        elif catalog_status == "unresolved":
            presence = "transitive-unresolved"
        else:
            presence = "transitive"
        if i is not None and d is None:
            anomalies.append("INSTALLED_NOT_DECLARED")
        if d is not None and i is None and installed is not None:
            anomalies.append("DECLARED_NOT_INSTALLED")

        # Versión, origen, hashes y URL.
        catalog_version = c.get("version_checked") if c is not None else None
        installed_version = i.get("version") if i is not None else None
        extra_version = x.get("version") if x is not None else None
        version = installed_version or catalog_version or extra_version
        source = (
            c.get("source")
            if c is not None
            else (i.get("source") if i is not None and i.get("source") else None)
            or (x.get("source") if x is not None else None)
            or "unknown"
        )
        source_url = (
            c.get("url")
            if c is not None
            else (x.get("url") if x is not None else None)
        )
        hashes = list(i.get("hashes", [])) if i is not None else []

        nodes[name] = {
            "name": name,
            "version": version,
            "installed_version": installed_version,
            "catalog_version": catalog_version,
            "source": source,
            "provenance": provenance,
            "catalog_status": catalog_status,
            "presence": presence,
            "installed": i is not None,
            "declared": d is not None,
            "declared_profiles": list(d["profiles"]) if d is not None else [],
            "declared_role": d.get("role") if d is not None else None,
            "declared_source": d.get("source") if d is not None else None,
            "declared_license_class": d.get("license_class") if d is not None else None,
            "profiles_metadata_conflict": profile_conflict,
            "license_raw": list(raw) if isinstance(raw, list) else [],
            "license_raw_source": raw_source,
            "raw_license_class": raw_class,
            "raw_license_reasons": raw_result["reasons"],
            "raw_syntax_errors": raw_result.get("syntax_errors", []),
            "ambiguous_tokens": raw_result["ambiguities"],
            "catalog_license_class": catalog_class,
            "effective_license_class": effective,
            "source_url": source_url,
            "hashes": hashes,
            "hash_available": bool(hashes),
            "dependencies": dependencies,
            "dependency_provenance": dependency_provenance,
            "anomalies": sorted(set(anomalies)),
            "anomaly_details": details,
            "supplemental_license_class": x.get("license_class") if x is not None else None,
        }

    # Cierre transitivo por paquete (con protección de ciclos).
    for name in sorted(nodes):
        seen = set()
        stack = list(nodes[name]["dependencies"])
        while stack:
            dep = stack.pop()
            if dep in seen or dep not in nodes:
                continue
            seen.add(dep)
            stack.extend(nodes[dep]["dependencies"])
        descendants = sorted(seen)
        classes = [nodes[d]["effective_license_class"] for d in descendants]
        unresolved = sorted(
            d
            for d in descendants
            if nodes[d]["catalog_status"] in ("unresolved", "not_in_catalog")
        )
        unknown = sorted(
            d for d in descendants if nodes[d]["effective_license_class"] == "Unknown"
        )
        counts = {c: 0 for c in CLASSES}
        for cls in classes:
            counts[cls] += 1
        node = nodes[name]
        node["transitive_dependencies"] = descendants
        node["transitive_license_class"] = (
            join_classes(*classes) if classes else None
        )
        node["closure_license_class"] = join_classes(
            node["effective_license_class"], *classes
        )
        node["transitive_license_class_counts"] = counts
        node["unresolved_transitive_dependencies"] = unresolved
        node["transitive_unknown_components"] = unknown
        node["mixed_or_proprietary_dependencies"] = sorted(
            d
            for d in descendants
            if nodes[d]["effective_license_class"] in ("Mixed", "Proprietary")
        )

    # Bloqueos fail-closed.
    blockers = []

    def block(pkg: str, code: str, detail: str):
        blockers.append({"package": pkg, "code": code, "detail": detail})

    for name in sorted(nodes):
        node = nodes[name]
        for anomaly in node["anomalies"]:
            if anomaly == "PACKAGE_NOT_IN_CATALOG":
                block(name, "PACKAGE_NOT_IN_CATALOG", "sin entrada verificada en catálogo central")
            elif anomaly == "UNRESOLVED_DEPENDENCY":
                block(name, "UNRESOLVED_DEPENDENCY", "dependencia sin metadatos resolubles")
            elif anomaly == "PROFILE_METADATA_MISMATCH":
                block(
                    name,
                    "PROFILE_METADATA_MISMATCH",
                    "; ".join(node["anomaly_details"]) or "metadatos de perfil no coinciden con catálogo",
                )
            elif anomaly == "PROFILE_METADATA_CONFLICT":
                block(name, "PROFILE_METADATA_CONFLICT", "metadatos divergentes entre perfiles")
        if node["effective_license_class"] == "Unknown":
            reasons = []
            if node["catalog_status"] == "verified":
                if node["catalog_license_class"] == "Unknown":
                    reasons.append("CATALOG_LICENSE_UNKNOWN")
                if node["raw_license_class"] == "Unknown":
                    if not node["license_raw"]:
                        reasons.append("RAW_EMPTY")
                    elif "RAW_INVALID_EXPRESSION" in node.get("raw_license_reasons", []):
                        reasons.append("RAW_LICENSE_INVALID")
                    else:
                        reasons.append("RAW_LICENSE_AMBIGUOUS")
            if not reasons:
                reasons.append("LICENSE_UNKNOWN")
            block(
                name,
                "LICENSE_UNKNOWN_FAIL_CLOSED",
                f"clase efectiva Unknown ({', '.join(sorted(set(reasons)))})",
            )

    # Deduplicar bloqueos idénticos.
    seen_blocks = set()
    unique_blockers = []
    for b in sorted(blockers, key=lambda x: (x["package"], x["code"], x["detail"])):
        key = (b["package"], b["code"], b["detail"])
        if key not in seen_blocks:
            seen_blocks.add(key)
            unique_blockers.append(b)
    blockers = unique_blockers

    all_classes = [nodes[n]["effective_license_class"] for n in sorted(nodes)]
    closure_classes = [nodes[n]["closure_license_class"] for n in sorted(nodes)]
    overall = join_classes(*all_classes)
    overall_closure = join_classes(*closure_classes)
    unknown_components = sorted(
        n for n in nodes if nodes[n]["effective_license_class"] == "Unknown"
    )
    mixed_components = sorted(
        n for n in nodes if nodes[n]["effective_license_class"] == "Mixed"
    )
    proprietary_components = sorted(
        n for n in nodes if nodes[n]["effective_license_class"] == "Proprietary"
    )
    has_non_foss = bool(mixed_components or proprietary_components)
    requires_consent = has_non_foss
    if blockers:
        status = "blocked"
    elif has_non_foss:
        status = "requires_explicit_consent"
    else:
        status = "allowed_foss"

    stats_by_class = {c: 0 for c in CLASSES}
    stats_closure = {c: 0 for c in CLASSES}
    stats_presence = collections.Counter()
    stats_catalog = collections.Counter()
    for node in nodes.values():
        stats_by_class[node["effective_license_class"]] += 1
        stats_closure[node["closure_license_class"]] += 1
        stats_presence[node["presence"]] += 1
        stats_catalog[node["catalog_status"]] += 1

    return {
        "audit_schema_version": AUDIT_SCHEMA_VERSION,
        "tool_version": __version__,
        "catalog": {
            "sha256": catalog_sha256,
            "schema_version": catalog_doc.get("schema_version"),
            "checked_at": catalog_doc.get("checked_at"),
            "package_count": len(catalog_index),
        },
        "inputs": input_summary or {},
        "profiles": resolution["profiles"],
        "policy": {
            "unknown_default": "Unknown",
            "fail_closed": True,
            "non_cataloged_effective_class": "Unknown",
            "requires_explicit_consent_for": ["Mixed", "Proprietary"],
            "auto_inclusion_allowed_only_if_status": "allowed_foss",
        },
        "overall": {
            "status": status,
            "auto_include_allowed": status == "allowed_foss",
            "foss_only_compatible": status == "allowed_foss",
            "requires_explicit_consent": requires_consent,
            "overall_license_class": overall,
            "overall_closure_license_class": overall_closure,
            "blocker_count": len(blockers),
            "blockers": blockers,
        },
        "statistics": {
            "component_count": len(nodes),
            "by_presence": dict(sorted(stats_presence.items())),
            "by_catalog_status": dict(sorted(stats_catalog.items())),
            "by_effective_license_class": stats_by_class,
            "by_closure_license_class": stats_closure,
            "installed_count": sum(1 for n in nodes.values() if n["installed"]),
            "declared_count": sum(1 for n in nodes.values() if n["declared"]),
            "installed_not_declared": sorted(
                n for n in nodes if nodes[n]["installed"] and not nodes[n]["declared"]
            ),
            "declared_not_installed": sorted(
                n
                for n in nodes
                if nodes[n]["declared"]
                and not nodes[n]["installed"]
                and (installed is not None)
            ),
            "transitive_only": sorted(
                n
                for n in nodes
                if not nodes[n]["installed"] and not nodes[n]["declared"]
            ),
            "mixed_components": mixed_components,
            "proprietary_components": proprietary_components,
            "unknown_components": unknown_components,
            "unresolved_components": sorted(
                n for n in nodes if nodes[n]["catalog_status"] == "unresolved"
            ),
            "not_in_catalog_components": sorted(
                n for n in nodes if nodes[n]["catalog_status"] == "not_in_catalog"
            ),
        },
        "components": [nodes[n] for n in sorted(nodes)],
    }
