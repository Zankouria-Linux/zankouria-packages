"""Gate L-14/SBOM reproducible y fail-closed (sin red, sin escribir el repo).

Verifica invariantes de clasificación del catálogo y de la composición,
reproducibilidad de la auditoría y de los tres formatos SBOM, validación
estructural y que Unknown/Proprietary nunca se etiqueten como FOSS. Devuelve
un informe JSON determinista y un código de salida:
- 0: `passed` o `passed_with_open_l14` (solo con allow_open_l14=True);
- 1: `failed` (violación de invariante/entrada inválida);
- 3: `blocked_l14` (Unknown efectivo/ composición bloqueada, fail-closed).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from . import __version__
from .catalog import audit_catalog
from .sbom import render_sbom, to_json_text, validate_sbom_structure

GATE_SCHEMA_VERSION = "1.0"
SBOM_FORMATS = ("cyclonedx-1.5", "cyclonedx-1.6", "spdx-2.3")
SBOM_FILENAMES = {
    "cyclonedx-1.5": "sbom.cyclonedx-1.5.json",
    "cyclonedx-1.6": "sbom.cyclonedx-1.6.json",
    "spdx-2.3": "sbom.spdx-2.3.json",
}


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _check(checks: list[dict], name: str, ok: bool, detail: str = "") -> None:
    checks.append({"name": name, "status": "pass" if ok else "fail", "detail": detail})


def _catalog_violations(report: dict) -> list[str]:
    violations = []
    rules = report.get("rules", {})
    if rules.get("catalog_class_overrides_applied") is not False:
        violations.append("catalog_class_overrides_applied debe ser false")
    for row in report["packages"]:
        name = row["name"]
        cls = row["effective_license_class"]
        raw_cls = row["raw_license_class"]
        cat_cls = row["catalog_license_class"]
        anomalies = set(row.get("anomalies", []))
        if cls not in ("FOSS", "Mixed", "Proprietary", "Unknown"):
            violations.append(f"{name}: clase efectiva inválida {cls!r}")
        if cls == "FOSS" and (raw_cls != "FOSS" or cat_cls != "FOSS"):
            violations.append(
                f"{name}: effective FOSS sin catalog/raw FOSS (catalog={cat_cls}, raw={raw_cls})"
            )
        if raw_cls == "Unknown":
            if cls != "Unknown":
                violations.append(f"{name}: raw Unknown no derivó a effective Unknown")
            if cat_cls != "Unknown" and "FAIL_CLOSED_UNKNOWN" not in anomalies:
                violations.append(f"{name}: falta FAIL_CLOSED_UNKNOWN en anomalías")
            if not ({"RAW_EMPTY", "RAW_AMBIGUOUS_TOKEN", "RAW_INVALID_EXPRESSION"} & anomalies):
                violations.append(f"{name}: raw Unknown sin anomalía RAW_* trazable")
        if cat_cls == "FOSS" and raw_cls in ("Mixed", "Proprietary"):
            if cls != "Unknown" or "RAW_NON_FOSS_CATALOG_DECLARED_FOSS" not in anomalies:
                violations.append(f"{name}: contradicción FOSS/raw no derivó a Unknown")
        if row.get("fail_closed_unknown") != (cls == "Unknown"):
            violations.append(f"{name}: fail_closed_unknown inconsistente con effective class")
    stats = report["statistics"]
    total = stats["total_packages"]
    for key in ("by_catalog_license_class", "by_raw_license_class", "by_effective_license_class"):
        if sum(stats[key].values()) != total:
            violations.append(f"statistics.{key} no suma total_packages")
    if stats["fail_closed_unknown_count"] != stats["by_effective_license_class"]["Unknown"]:
        violations.append("fail_closed_unknown_count inconsistente con by_effective_license_class")
    if report["catalog"]["package_count"] != total:
        violations.append("catalog.package_count inconsistente con total_packages")
    return violations


def _composition_violations(composition: dict) -> list[str]:
    violations = []
    comps = composition["components"]
    overall = composition["overall"]
    blockers = overall.get("blockers", [])
    blocker_pairs = {(b["package"], b["code"]) for b in blockers}
    if overall.get("auto_include_allowed") != (overall.get("status") == "allowed_foss"):
        violations.append(
            "auto_include_allowed debe ser true solo con status allowed_foss"
        )
    if bool(blockers) != (overall.get("status") == "blocked"):
        violations.append("status blocked y blockers deben ser coherentes")
    for comp in comps:
        name = comp["name"]
        cls = comp["effective_license_class"]
        if cls == "FOSS":
            if comp["catalog_status"] != "verified":
                violations.append(f"{name}: FOSS sin catálogo verificado")
            if comp.get("catalog_license_class") != "FOSS" or comp["raw_license_class"] != "FOSS":
                violations.append(f"{name}: FOSS sin catalog/raw FOSS")
        if cls == "Unknown" and (name, "LICENSE_UNKNOWN_FAIL_CLOSED") not in blocker_pairs:
            violations.append(f"{name}: Unknown sin blocker LICENSE_UNKNOWN_FAIL_CLOSED")
        if comp["catalog_status"] == "not_in_catalog" and cls != "Unknown":
            violations.append(f"{name}: paquete fuera de catálogo no es Unknown")
    unknown = [c for c in comps if c["effective_license_class"] == "Unknown"]
    if unknown and composition["overall"]["status"] != "blocked":
        violations.append("composición con Unknown debe tener status blocked")
    if composition["overall"]["status"] == "allowed_foss" and any(
        c["effective_license_class"] != "FOSS" for c in comps
    ):
        violations.append("allowed_foss con componentes no FOSS")
    return violations


def _sbom_violations(composition: dict, fmt: str, doc: dict) -> list[str]:
    violations = []
    comps = composition["components"]
    if fmt.startswith("cyclonedx"):
        by_name = {c["name"]: c for c in doc.get("components", [])}
        if set(by_name) != {c["name"] for c in comps}:
            violations.append(f"{fmt}: componentes no coinciden con composición")
        for comp in comps:
            entry = by_name.get(comp["name"])
            if entry is None:
                continue
            cls = comp["effective_license_class"]
            raw_cls = comp["raw_license_class"]
            if cls == "Unknown" and "licenses" in entry:
                violations.append(f"{fmt}: {comp['name']} Unknown emite licenses")
            if cls == "Proprietary" and raw_cls == "FOSS" and "licenses" in entry:
                violations.append(f"{fmt}: {comp['name']} Proprietary/raw FOSS emite licenses")
    else:
        root_id = "SPDXRef-Package-zankouria-composition"
        by_name = {p["name"]: p for p in doc.get("packages", [])}
        sbom_names = {
            p["name"] for p in doc.get("packages", []) if p.get("SPDXID") != root_id
        }
        if sbom_names != {c["name"] for c in comps}:
            violations.append(f"{fmt}: componentes no coinciden con composición")
        for comp in comps:
            pkg = by_name.get(comp["name"])
            if pkg is None:
                continue
            cls = comp["effective_license_class"]
            raw_cls = comp["raw_license_class"]
            noassertion = (
                pkg.get("licenseConcluded") == "NOASSERTION"
                and pkg.get("licenseDeclared") == "NOASSERTION"
            )
            if cls == "Unknown" and not noassertion:
                violations.append(f"{fmt}: {comp['name']} Unknown no usa NOASSERTION")
            if cls == "Proprietary" and raw_cls == "FOSS" and not noassertion:
                violations.append(
                    f"{fmt}: {comp['name']} Proprietary/raw FOSS no usa NOASSERTION"
                )
    return violations


def run_gate(
    composition: dict,
    *,
    catalog_path: str | Path,
    timestamp: str,
    sbom_dir: str | Path | None = None,
    allow_open_l14: bool = False,
) -> tuple[dict, int]:
    """Ejecuta el gate y devuelve (informe, exit_code)."""
    checks: list[dict] = []
    violations: list[str] = []

    catalog_report = audit_catalog(catalog_path)
    catalog_text = to_json_text(catalog_report)
    catalog_text_2 = to_json_text(audit_catalog(catalog_path))
    catalog_repro = catalog_text == catalog_text_2
    _check(
        checks,
        "catalog_audit_reproducible",
        catalog_repro,
        "dos auditorías del mismo catálogo producen JSON idéntico byte a byte",
    )
    if not catalog_repro:
        violations.append("auditoría de catálogo no reproducible")

    catalog_sha = catalog_report["catalog"]["sha256"]
    if catalog_sha != composition["catalog"]["sha256"]:
        violations.append("SHA-256 de catálogo difiere entre auditoría y composición")
    _check(
        checks,
        "catalog_identity",
        catalog_sha == composition["catalog"]["sha256"],
        f"catálogo sha256={catalog_sha}",
    )

    catalog_v = _catalog_violations(catalog_report)
    _check(
        checks,
        "catalog_fail_closed_invariants",
        not catalog_v,
        "; ".join(catalog_v) if catalog_v else "invariantes de clasificación OK",
    )
    violations.extend(f"catalog: {v}" for v in catalog_v)

    comp_v = _composition_violations(composition)
    _check(
        checks,
        "composition_fail_closed_invariants",
        not comp_v,
        "; ".join(comp_v) if comp_v else "invariantes de composición OK",
    )
    violations.extend(f"composition: {v}" for v in comp_v)

    sbom_info = {}
    for fmt in SBOM_FORMATS:
        doc = render_sbom(composition, fmt, timestamp)
        text = to_json_text(doc)
        text_2 = to_json_text(render_sbom(composition, fmt, timestamp))
        reproducible = text == text_2
        format_violations = []
        try:
            validate_sbom_structure(doc, fmt)
            structural_ok = True
        except Exception as exc:  # SbomValidationError u otra validación
            structural_ok = False
            format_violations.append(f"validación estructural: {exc}")
        format_violations.extend(_sbom_violations(composition, fmt, doc))
        if not reproducible:
            format_violations.append("render no reproducible")
        _check(
            checks,
            f"sbom_{fmt}_valid_reproducible",
            structural_ok and reproducible and not format_violations,
            "; ".join(format_violations)
            if format_violations
            else "estructura y determinismo OK",
        )
        violations.extend(f"sbom[{fmt}]: {v}" for v in format_violations)
        path_out = None
        if sbom_dir:
            path = Path(sbom_dir) / SBOM_FILENAMES[fmt]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            path_out = str(path)
        sbom_info[fmt] = {
            "sha256": _sha256_text(text),
            "bytes": len(text.encode("utf-8")),
            "reproducible": reproducible,
            "path": path_out,
        }

    catalog_unknown = catalog_report["statistics"]["fail_closed_unknown_count"]
    comp_unknown = composition["statistics"]["by_effective_license_class"].get("Unknown", 0)
    blocked_composition = composition["overall"]["status"] == "blocked"
    l14_open = catalog_unknown > 0 or comp_unknown > 0 or blocked_composition

    if violations:
        status = "failed"
        exit_code = 1
    elif l14_open and not allow_open_l14:
        status = "blocked_l14"
        exit_code = 3
    elif l14_open:
        status = "passed_with_open_l14"
        exit_code = 0
    else:
        status = "passed"
        exit_code = 0

    report = {
        "gate_schema_version": GATE_SCHEMA_VERSION,
        "tool_version": __version__,
        "timestamp": timestamp,
        "status": status,
        "exit_code": exit_code,
        "checks": checks,
        "violations": violations,
        "l14": {
            "status": "open" if l14_open else "closed",
            "catalog_unknown_effective_count": catalog_unknown,
            "catalog_unknown_effective_packages": catalog_report["statistics"][
                "unknown_effective_packages"
            ],
            "catalog_requires_manual_verification_count": catalog_report["statistics"][
                "requires_manual_verification_count"
            ],
            "composition_unknown_count": comp_unknown,
            "composition_unknown_components": composition["statistics"].get(
                "unknown_components", []
            ),
            "allow_open_l14": allow_open_l14,
        },
        "catalog": {
            "path": str(catalog_path),
            "sha256": catalog_sha,
            "package_count": catalog_report["catalog"]["package_count"],
            "statistics": {
                "by_catalog_license_class": catalog_report["statistics"][
                    "by_catalog_license_class"
                ],
                "by_raw_license_class": catalog_report["statistics"]["by_raw_license_class"],
                "by_effective_license_class": catalog_report["statistics"][
                    "by_effective_license_class"
                ],
                "fail_closed_unknown_count": catalog_unknown,
                "anomaly_counts": catalog_report["statistics"]["anomaly_counts"],
            },
        },
        "composition": {
            "overall_status": composition["overall"]["status"],
            "overall_license_class": composition["overall"]["overall_license_class"],
            "blocker_count": composition["overall"]["blocker_count"],
            "component_count": composition["statistics"]["component_count"],
            "by_effective_license_class": composition["statistics"][
                "by_effective_license_class"
            ],
            "installed_source": composition.get("inputs", {}).get("installed_source"),
            "installed_count": composition.get("inputs", {}).get("installed_count"),
        },
        "sbom": sbom_info,
    }
    return report, exit_code
