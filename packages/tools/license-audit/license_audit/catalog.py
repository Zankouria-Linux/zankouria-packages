"""Carga y auditoría reproducible del catálogo verificado."""

from __future__ import annotations

import collections
import hashlib
import re
from pathlib import Path

from . import AUDIT_SCHEMA_VERSION, __version__
from .classify import CLASSES, NORMALIZATION_POLICY, classify_license_raw, join_classes

try:
    import yaml
except ImportError:  # pragma: no cover - fail-closed si falta PyYAML
    yaml = None

CATALOG_SOURCES = ("core", "extra", "multilib", "zankouria", "upstream")
CATALOG_LICENSE_CLASSES = ("FOSS", "Mixed", "Proprietary", "Unknown")
VERIFICATION_NOTE_RE = re.compile(r"(?i)(verificad|upstream|license|licencia)")


class CatalogError(Exception):
    """Error estructural fail-closed del catálogo."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_catalog_document(path: str | Path) -> tuple[dict, str]:
    path = Path(path)
    if yaml is None:
        raise CatalogError("YAML_UNAVAILABLE", "PyYAML no está instalado; auditoría fail-closed")
    if not path.is_file():
        raise CatalogError("CATALOG_MISSING", f"catálogo no encontrado: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CatalogError("CATALOG_UNREADABLE", f"{path}: {exc}") from exc
    try:
        doc = yaml.safe_load(text)
    except Exception as exc:
        raise CatalogError("CATALOG_INVALID_YAML", f"{path}: {exc}") from exc
    if not isinstance(doc, dict):
        raise CatalogError("CATALOG_INVALID_STRUCTURE", f"{path}: la raíz debe ser un objeto YAML")
    if "packages" not in doc or not isinstance(doc["packages"], list) or not doc["packages"]:
        raise CatalogError(
            "CATALOG_INVALID_STRUCTURE", f"{path}: packages debe ser una lista no vacía"
        )
    if doc.get("schema_version") != "1.0":
        raise CatalogError(
            "CATALOG_UNSUPPORTED_SCHEMA", f"{path}: schema_version debe ser '1.0'"
        )
    return doc, _sha256_file(path)


def validate_catalog_document(doc: dict) -> list[dict]:
    """Valida estructura mínima y devuelve las entradas en orden."""
    entries = []
    seen = set()
    for idx, entry in enumerate(doc["packages"]):
        where = f"packages[{idx}]"
        if not isinstance(entry, dict):
            raise CatalogError("CATALOG_INVALID_ENTRY", f"{where}: se esperaba un objeto")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            raise CatalogError("CATALOG_INVALID_ENTRY", f"{where}: falta name válido")
        if name in seen:
            raise CatalogError("CATALOG_DUPLICATE_PACKAGE", f"paquete duplicado: {name!r}")
        seen.add(name)
        source = entry.get("source")
        if not isinstance(source, str) or source not in CATALOG_SOURCES:
            raise CatalogError(
                "CATALOG_INVALID_SOURCE", f"{where} ({name}): source inválido {source!r}"
            )
        if "license_class" in entry and not isinstance(entry["license_class"], str):
            raise CatalogError(
                "CATALOG_INVALID_ENTRY", f"{where} ({name}): license_class debe ser string"
            )
        if "license_raw" in entry and entry["license_raw"] is not None and not isinstance(
            entry["license_raw"], list
        ):
            raise CatalogError(
                "CATALOG_INVALID_ENTRY", f"{where} ({name}): license_raw debe ser lista"
            )
        entries.append(entry)
    return entries


def load_catalog(path: str | Path) -> tuple[dict, dict[str, dict], str]:
    doc, sha256 = load_catalog_document(path)
    entries = validate_catalog_document(doc)
    return doc, {e["name"]: e for e in entries}, sha256


def _audit_entry(entry: dict) -> dict:
    name = entry["name"]
    raw = entry.get("license_raw")
    if not isinstance(raw, list):
        raw = []
    raw_result = classify_license_raw(raw)
    raw_class = raw_result["class"]

    catalog_class = entry.get("license_class")
    anomalies = []
    details = []
    if not isinstance(catalog_class, str) or not catalog_class:
        catalog_class = "Unknown"
        anomalies.append("CATALOG_LICENSE_CLASS_MISSING")
        details.append("license_class ausente; se trata como Unknown")
    elif catalog_class not in CATALOG_LICENSE_CLASSES:
        anomalies.append("CATALOG_LICENSE_CLASS_INVALID")
        details.append(f"license_class no reconocida: {catalog_class!r}")
        catalog_class = "Unknown"
    if catalog_class == "Unknown":
        anomalies.append("CATALOG_LICENSE_CLASS_UNKNOWN")

    if not raw:
        anomalies.append("RAW_EMPTY")
        details.append("license_raw vacío o ausente")
    else:
        if "RAW_INVALID_EXPRESSION" in raw_result["reasons"]:
            anomalies.append("RAW_INVALID_EXPRESSION")
            details.append(
                "expresión de licencia inválida/no normalizable: "
                + "; ".join(raw_result.get("syntax_errors", []))
            )
        if "RAW_AMBIGUOUS_TOKEN" in raw_result["reasons"]:
            anomalies.append("RAW_AMBIGUOUS_TOKEN")
            details.append(
                "tokens ambiguos/no verificables automáticamente: "
                + ", ".join(raw_result["ambiguities"] or ["<no-string>"])
            )

    effective = "Unknown"
    if catalog_class != "Unknown" and raw_class != "Unknown":
        effective = join_classes(catalog_class, raw_class)
    if catalog_class == "FOSS" and raw_class in ("Mixed", "Proprietary"):
        # Contradicción directa: no se resuelve a favor de ninguna parte.
        effective = "Unknown"

    nontrivial = catalog_class in ("FOSS", "Mixed", "Proprietary")
    if nontrivial and raw_class == "Unknown":
        anomalies.append("RAW_UNKNOWN_CATALOG_DECLARED_" + catalog_class)
        details.append(
            f"catalog_license_class={catalog_class} pero license_raw no resuelve a clase FOSS/Propietaria; fallo cerrado a Unknown"
        )
    if catalog_class == "FOSS" and raw_class in ("Mixed", "Proprietary"):
        anomalies.append("RAW_NON_FOSS_CATALOG_DECLARED_FOSS")
    if catalog_class in ("Mixed", "Proprietary") and raw_class == "FOSS":
        if catalog_class == "Mixed":
            anomalies.append("MIXED_CLOSURE_NOT_DERIVABLE_FROM_RAW")
            details.append(
                "clase Mixed declarada por cierre de dependencias; no verificable solo con license_raw"
            )
        else:
            anomalies.append("PROPRIETARY_CLASS_NOT_DERIVABLE_FROM_RAW")
    if catalog_class in ("FOSS", "Mixed", "Proprietary") and effective == "Unknown":
        anomalies.append("FAIL_CLOSED_UNKNOWN")

    notes = entry.get("notes")
    notes = notes if isinstance(notes, str) else ""
    source_url = entry.get("url")
    if not isinstance(source_url, str) or not source_url.startswith("https://"):
        anomalies.append("MISSING_OR_INVALID_SOURCE_URL")
    version = entry.get("version_checked")
    if not isinstance(version, str) or not version:
        anomalies.append("MISSING_VERSION")
    if not isinstance(entry.get("checked_at"), str) or not entry.get("checked_at"):
        anomalies.append("MISSING_CHECKED_AT")

    return {
        "name": name,
        "source": entry.get("source"),
        "version": version if isinstance(version, str) else "",
        "url": source_url if isinstance(source_url, str) else "",
        "installed_size_bytes": entry.get("installed_size_bytes"),
        "license_raw": raw,
        "catalog_license_class": catalog_class,
        "raw_license_class": raw_class,
        "effective_license_class": effective,
        "ambiguous_tokens": raw_result["ambiguities"],
        "raw_syntax_errors": raw_result.get("syntax_errors", []),
        "raw_reasons": raw_result["reasons"],
        "anomalies": sorted(set(anomalies)),
        "anomaly_details": details,
        "notes": notes,
        "notes_mention_verification": bool(notes and VERIFICATION_NOTE_RE.search(notes)),
        "requires_manual_verification": effective == "Unknown" or any(
            a in anomalies
            for a in (
                "RAW_AMBIGUOUS_TOKEN",
                "RAW_INVALID_EXPRESSION",
                "RAW_EMPTY",
                "MIXED_CLOSURE_NOT_DERIVABLE_FROM_RAW",
                "CATALOG_LICENSE_CLASS_UNKNOWN",
            )
        ),
        "fail_closed_unknown": effective == "Unknown",
    }


def audit_catalog(path: str | Path) -> dict:
    """Audita el catálogo completo contra reglas sobre license_raw."""
    doc, sha256 = load_catalog_document(path)
    entries = validate_catalog_document(doc)
    rows = [_audit_entry(e) for e in sorted(entries, key=lambda e: e["name"])]

    by_catalog = collections.Counter(r["catalog_license_class"] for r in rows)
    by_raw = collections.Counter(r["raw_license_class"] for r in rows)
    by_effective = collections.Counter(r["effective_license_class"] for r in rows)
    by_source = collections.Counter(r["source"] for r in rows)
    anomaly_counts = collections.Counter()
    ambiguous_tokens = collections.Counter()
    for row in rows:
        anomaly_counts.update(row["anomalies"])
        for token in row["ambiguous_tokens"]:
            ambiguous_tokens[token] += 1

    def ordered(counter):
        return {k: counter[k] for k in sorted(counter)}

    mixed_rows = [r for r in rows if r["catalog_license_class"] == "Mixed"]
    proprietary_rows = [r for r in rows if r["catalog_license_class"] == "Proprietary"]
    unknown_effective = [r for r in rows if r["effective_license_class"] == "Unknown"]

    return {
        "audit_schema_version": AUDIT_SCHEMA_VERSION,
        "tool_version": __version__,
        "catalog": {
            "path": str(path),
            "sha256": sha256,
            "schema_version": doc.get("schema_version"),
            "checked_at": doc.get("checked_at"),
            "package_count": len(rows),
        },
        "rules": {
            "inference_basis": "license_raw tokens only; no package-name or repository inference",
            "ambiguous_or_unknown_default": "Unknown",
            "unknown_effective_policy": "fail-closed (not auto-includable in active profiles)",
            "catalog_class_overrides_applied": False,
            "normalization": NORMALIZATION_POLICY,
        },
        "statistics": {
            "total_packages": len(rows),
            "by_catalog_license_class": {k: by_catalog.get(k, 0) for k in CLASSES},
            "by_raw_license_class": {k: by_raw.get(k, 0) for k in CLASSES},
            "by_effective_license_class": {k: by_effective.get(k, 0) for k in CLASSES},
            "by_source": ordered(by_source),
            "anomaly_counts": ordered(anomaly_counts),
            "fail_closed_unknown_count": len(unknown_effective),
            "requires_manual_verification_count": sum(
                1 for r in rows if r["requires_manual_verification"]
            ),
            "mixed_packages": [r["name"] for r in mixed_rows],
            "proprietary_packages": [r["name"] for r in proprietary_rows],
            "unknown_effective_packages": [r["name"] for r in unknown_effective],
            "ambiguous_token_counts": ordered(ambiguous_tokens),
        },
        "limitations": [
            "El catálogo central no contiene dependencias; el cierre transitivo no puede derivarse de este archivo.",
            "Token custom/LicenseRef-* no reconocidos y expresiones malformadas se tratan como Unknown fail-closed aunque notes documente verificación upstream; solo la allowlist explícita (LicenseRef-Public-Domain) y los tokens SPDX listados se aceptan.",
            "La auditoría no consulta red ni valida disponibilidad/versión actual en Arch; usa version_checked/checked_at del catálogo.",
            "Las clases Mixed motivadas por cierre de dependencias no son demostrables solo con license_raw.",
        ],
        "packages": rows,
    }


def catalog_to_tsv(report: dict) -> str:
    lines = [
        "name\tsource\tversion\tcatalog_class\traw_class\teffective_class\tlicense_raw\tanomalies\turl"
    ]
    for row in report["packages"]:
        raw = "; ".join(str(x) for x in row["license_raw"])
        lines.append(
            "\t".join(
                [
                    row["name"],
                    str(row["source"]),
                    str(row["version"]),
                    row["catalog_license_class"],
                    row["raw_license_class"],
                    row["effective_license_class"],
                    raw,
                    ",".join(row["anomalies"]),
                    row["url"],
                ]
            )
        )
    return "\n".join(lines) + "\n"
