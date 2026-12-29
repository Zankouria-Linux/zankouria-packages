"""Generadores SBOM experimentales (CycloneDX 1.5/1.6 y SPDX 2.3).

No se declara conformidad certificada con los esquemas oficiales completos:
la validación incluida es estructural y propia. Representa la composición real
(instalado, declarado, transitivo) y conserva clase Unknown fail-closed.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid

from . import __version__
from .classify import FOSS_EXCEPTIONS

CYCLONEDX_VERSIONS = ("1.5", "1.6")
SPDX_VERSION = "SPDX-2.3"

SPDX_SAFE_LICENSES = frozenset(
    {
        "0BSD",
        "AGPL-3.0-only",
        "AGPL-3.0-or-later",
        "Apache-2.0",
        "Artistic-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "Bitstream-Vera",
        "CC-BY-4.0",
        "CC-BY-SA-4.0",
        "CC0-1.0",
        "EPL-2.0",
        "FSFAP",
        "GFDL-1.3-only",
        "GFDL-1.3-or-later",
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "ISC",
        "LGPL-2.1-only",
        "LGPL-2.1-or-later",
        "LGPL-3.0-only",
        "LGPL-3.0-or-later",
        "LicenseRef-Public-Domain",
        "MIT",
        "MIT-0",
        "MPL-2.0",
        "NCSA",
        "OFL-1.1",
        "OpenSSL",
        "PSF-2.0",
        "PostgreSQL",
        "Python-2.0",
        "Unlicense",
        "Vim",
        "WTFPL",
        "Zlib",
        "blessing",
    }
)

HASH_ALGORITHMS = {
    "md5": "MD5",
    "sha1": "SHA-1",
    "sha-1": "SHA-1",
    "sha256": "SHA-256",
    "sha-256": "SHA-256",
    "sha384": "SHA-384",
    "sha-384": "SHA-384",
    "sha512": "SHA-512",
    "sha-512": "SHA-512",
    "sha3-256": "SHA3-256",
    "sha3-384": "SHA3-384",
    "sha3-512": "SHA3-512",
    "blake2b-256": "BLAKE2b-256",
    "blake2b-384": "BLAKE2b-384",
    "blake2b-512": "BLAKE2b-512",
    "blake3": "BLAKE3",
}

SPDX_ID_RE = re.compile(r"^SPDXRef-[A-Za-z0-9.-]+$")
UUID_URN_RE = re.compile(r"^urn:uuid:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class SbomValidationError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def _spdx_expression(raw: list[str]) -> str:
    """Expresión SPDX conservadora; NOASSERTION si hay tokens no SPDX/ambiguos."""
    if not raw:
        return "NOASSERTION"
    parts = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            return "NOASSERTION"
        tokens = item.strip().split()
        expect_license = True
        idx = 0
        while idx < len(tokens):
            token = tokens[idx]
            if expect_license:
                if token not in SPDX_SAFE_LICENSES:
                    return "NOASSERTION"
                idx += 1
                if idx < len(tokens) and tokens[idx] == "WITH":
                    if idx + 1 >= len(tokens) or tokens[idx + 1] not in FOSS_EXCEPTIONS:
                        return "NOASSERTION"
                    idx += 2
                expect_license = False
            else:
                if token not in ("AND", "OR"):
                    return "NOASSERTION"
                idx += 1
                expect_license = True
        if expect_license:
            return "NOASSERTION"
        parts.append(item.strip())
    return " AND ".join(parts) if parts else "NOASSERTION"


def _cyclonedx_licenses(component: dict) -> list[dict] | None:
    raw = component.get("license_raw") or []
    if not raw:
        return None
    cls = component["effective_license_class"]
    raw_cls = component["raw_license_class"]
    # Unknown nunca se etiqueta con licencia; Propietario con raw FOSS tampoco
    # (se conserva la evidencia raw en propiedades, sin aparentar FOSS).
    if cls == "Unknown" or (cls == "Proprietary" and raw_cls == "FOSS"):
        return None
    return [{"license": {"name": str(token)}} for token in raw]


def _spdx_license_value(component: dict) -> str:
    cls = component["effective_license_class"]
    if cls not in ("FOSS", "Mixed"):
        return "NOASSERTION"
    return _spdx_expression(component["license_raw"])


def _cyclonedx_hashes(hashes: list[dict]) -> list[dict]:
    out = []
    for h in hashes:
        alg = HASH_ALGORITHMS.get(str(h.get("algorithm", "")).lower())
        if alg and isinstance(h.get("value"), str) and h["value"]:
            out.append({"alg": alg, "content": h["value"]})
    return out


def _component_properties(component: dict, composition: dict) -> list[dict]:
    props = [
        ("zankouria:presence", component["presence"]),
        ("zankouria:catalog-status", component["catalog_status"]),
        ("zankouria:license-class", component["effective_license_class"]),
        ("zankouria:closure-license-class", component["closure_license_class"]),
        ("zankouria:raw-license-class", component["raw_license_class"]),
        ("zankouria:catalog-license-class", component["catalog_license_class"] or "none"),
        ("zankouria:license-raw", " | ".join(str(x) for x in component["license_raw"])),
        ("zankouria:license-raw-source", component["license_raw_source"]),
        ("zankouria:raw-license-reasons", ",".join(component.get("raw_license_reasons", []))),
        ("zankouria:source", str(component["source"])),
        (
            "zankouria:profiles",
            ",".join(component["declared_profiles"]) if component["declared_profiles"] else "",
        ),
        (
            "zankouria:anomalies",
            ",".join(component["anomalies"]) if component["anomalies"] else "",
        ),
        ("zankouria:overall-status", composition["overall"]["status"]),
        ("zankouria:overall-license-class", composition["overall"]["overall_license_class"]),
        ("zankouria:format-status", "experimental-not-certified"),
    ]
    return [{"name": k, "value": str(v)} for k, v in props]


def _ref(name: str) -> str:
    return f"pkg:{name}"


def render_cyclonedx(composition: dict, spec_version: str, timestamp: str) -> dict:
    if spec_version not in CYCLONEDX_VERSIONS:
        raise ValueError(f"versión CycloneDX no soportada: {spec_version}")
    components = composition["components"]
    canonical = hashlib.sha256(
        json.dumps(
            {
                "components": components,
                "specVersion": spec_version,
                "timestamp": timestamp,
            },
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    serial = "urn:uuid:" + str(
        uuid.uuid5(uuid.NAMESPACE_URL, "zankouria:sbom:" + canonical)
    )

    cdx_components = []
    for comp in components:
        entry = {
            "type": "library",
            "bom-ref": _ref(comp["name"]),
            "name": comp["name"],
        }
        if comp.get("version"):
            entry["version"] = str(comp["version"])
        # Si la clase efectiva es Unknown (o Propietario con raw FOSS) no se
        # emite licencia que parezca FOSS; los tokens raw quedan en propiedades.
        licenses = _cyclonedx_licenses(comp)
        if licenses:
            entry["licenses"] = licenses
        hashes = _cyclonedx_hashes(comp.get("hashes", []))
        if hashes:
            entry["hashes"] = hashes
        if comp.get("source_url"):
            entry["externalReferences"] = [
                {"type": "distribution", "url": comp["source_url"]}
            ]
        entry["properties"] = _component_properties(comp, composition)
        cdx_components.append(entry)

    all_refs = {_ref(c["name"]) for c in components}
    top_refs = [
        _ref(c["name"])
        for c in components
        if c["presence"] in ("installed", "declared", "installed+declared")
    ]
    root_ref = "zankouria-composition"
    dependencies = [{"ref": root_ref, "dependsOn": sorted(top_refs)}]
    for comp in components:
        deps = sorted(_ref(d) for d in comp["dependencies"] if _ref(d) in all_refs)
        if deps:
            dependencies.append({"ref": _ref(comp["name"]), "dependsOn": deps})

    return {
        "bomFormat": "CycloneDX",
        "specVersion": spec_version,
        "serialNumber": serial,
        "version": 1,
        "metadata": {
            "timestamp": timestamp,
            "tools": [
                {
                    "vendor": "Zankouria Linux",
                    "name": "license-audit",
                    "version": __version__,
                }
            ],
            "component": {
                "type": "application",
                "bom-ref": root_ref,
                "name": "zankouria-composition",
                "version": "experimental",
                "properties": [
                    {
                        "name": "zankouria:overall-status",
                        "value": composition["overall"]["status"],
                    },
                    {
                        "name": "zankouria:overall-license-class",
                        "value": composition["overall"]["overall_license_class"],
                    },
                    {
                        "name": "zankouria:format-status",
                        "value": "experimental-not-certified",
                    },
                ],
            },
        },
        "components": cdx_components,
        "dependencies": dependencies,
    }


def _spdx_id(name: str, used: set[str]) -> str:
    stem = re.sub(r"[^A-Za-z0-9.-]", "-", name)
    candidate = f"SPDXRef-Package-{stem}"
    if candidate not in used:
        used.add(candidate)
        return candidate
    counter = 2
    while f"{candidate}-{counter}" in used:
        counter += 1
    final = f"{candidate}-{counter}"
    used.add(final)
    return final


def render_spdx(composition: dict, timestamp: str) -> dict:
    components = composition["components"]
    digest = hashlib.sha256(
        json.dumps(
            {"components": components, "spdxVersion": SPDX_VERSION, "timestamp": timestamp},
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    used_ids = {"SPDXRef-DOCUMENT", "SPDXRef-Package-zankouria-composition"}
    id_map = {c["name"]: _spdx_id(c["name"], used_ids) for c in components}
    root_id = "SPDXRef-Package-zankouria-composition"
    root_package = {
        "SPDXID": root_id,
        "name": "zankouria-composition",
        "versionInfo": "experimental",
        "downloadLocation": "NOASSERTION",
        "filesAnalyzed": False,
        "licenseConcluded": "NOASSERTION",
        "licenseDeclared": "NOASSERTION",
        "copyrightText": "NOASSERTION",
        "comment": json.dumps(
            {
                "tool": "license-audit",
                "format_status": "experimental-not-certified",
                "overall_status": composition["overall"]["status"],
                "overall_license_class": composition["overall"]["overall_license_class"],
            },
            sort_keys=True,
            ensure_ascii=False,
        ),
    }
    packages = [root_package]
    relationships = [
        {
            "spdxElementId": "SPDXRef-DOCUMENT",
            "relationshipType": "DESCRIBES",
            "relatedSpdxElement": root_id,
        }
    ]
    for comp in components:
        sid = id_map[comp["name"]]
        comment = {
            "presence": comp["presence"],
            "catalog_status": comp["catalog_status"],
            "source": comp["source"],
            "declared_profiles": comp["declared_profiles"],
            "declared_role": comp["declared_role"],
            "license_class": comp["effective_license_class"],
            "closure_license_class": comp["closure_license_class"],
            "raw_license_class": comp["raw_license_class"],
            "catalog_license_class": comp["catalog_license_class"],
            "license_raw": comp["license_raw"],
            "anomalies": comp["anomalies"],
            "dependencies": comp["dependencies"],
            "hashes": comp["hashes"],
            "format_status": "experimental-not-certified",
        }
        pkg = {
            "SPDXID": sid,
            "name": comp["name"],
            "downloadLocation": comp["source_url"]
            if comp.get("source_url")
            else "NOASSERTION",
            "filesAnalyzed": False,
            "licenseConcluded": _spdx_license_value(comp),
            "licenseDeclared": _spdx_license_value(comp),
            "copyrightText": "NOASSERTION",
            "comment": json.dumps(comment, sort_keys=True, ensure_ascii=False),
        }
        if comp.get("version"):
            pkg["versionInfo"] = str(comp["version"])
        packages.append(pkg)
        relationships.append(
            {
                "spdxElementId": root_id,
                "relationshipType": "CONTAINS",
                "relatedSpdxElement": sid,
            }
        )
        for dep in comp["dependencies"]:
            if dep in id_map:
                relationships.append(
                    {
                        "spdxElementId": sid,
                        "relationshipType": "DEPENDS_ON",
                        "relatedSpdxElement": id_map[dep],
                    }
                )
    return {
        "spdxVersion": SPDX_VERSION,
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": "zankouria-composition-sbom",
        "documentNamespace": f"https://zankouria.invalid/spdx/{digest}",
        "creationInfo": {
            "created": timestamp,
            "creators": [f"Tool: license-audit-{__version__}"],
        },
        "packages": packages,
        "relationships": relationships,
    }


def render_sbom(composition: dict, fmt: str, timestamp: str) -> dict:
    if fmt == "cyclonedx-1.5":
        return render_cyclonedx(composition, "1.5", timestamp)
    if fmt == "cyclonedx-1.6":
        return render_cyclonedx(composition, "1.6", timestamp)
    if fmt == "spdx-2.3":
        return render_spdx(composition, timestamp)
    raise ValueError(f"formato SBOM no soportado: {fmt}")


def to_json_text(doc: dict) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def validate_cyclonedx_structure(doc: dict) -> bool:
    errors = []
    if not isinstance(doc, dict):
        raise SbomValidationError(["raíz no es objeto"])
    if doc.get("bomFormat") != "CycloneDX":
        errors.append("bomFormat debe ser CycloneDX")
    spec = doc.get("specVersion")
    if spec not in CYCLONEDX_VERSIONS:
        errors.append(f"specVersion no soportada: {spec!r}")
    if not isinstance(doc.get("serialNumber"), str) or not UUID_URN_RE.match(
        doc["serialNumber"]
    ):
        errors.append("serialNumber debe ser urn:uuid")
    if not isinstance(doc.get("version"), int) or isinstance(doc.get("version"), bool) or doc["version"] < 1:
        errors.append("version debe ser entero >= 1")
    meta = doc.get("metadata")
    if not isinstance(meta, dict):
        errors.append("falta metadata")
    else:
        if not isinstance(meta.get("timestamp"), str) or not meta["timestamp"]:
            errors.append("metadata.timestamp requerido")
        if not isinstance(meta.get("tools"), list) or not meta["tools"]:
            errors.append("metadata.tools requerido")
        comp = meta.get("component")
        if not isinstance(comp, dict) or not comp.get("bom-ref") or not comp.get("name"):
            errors.append("metadata.component requiere bom-ref y name")
        elif comp["bom-ref"] == "zankouria-composition":
            pass
    components = doc.get("components")
    if not isinstance(components, list) or not components:
        errors.append("components debe ser lista no vacía")
        components = []
    refs = set()
    root_refs = set()
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    if isinstance(meta.get("component"), dict) and meta["component"].get("bom-ref"):
        root_refs.add(meta["component"]["bom-ref"])
    for idx, comp in enumerate(components):
        if not isinstance(comp, dict):
            errors.append(f"components[{idx}] no es objeto")
            continue
        for field in ("type", "bom-ref", "name"):
            if not isinstance(comp.get(field), str) or not comp[field]:
                errors.append(f"components[{idx}] requiere {field}")
        if comp.get("type") not in ("library", "application", "framework", "operating-system", "device", "file", "container", "firmware"):
            errors.append(f"components[{idx}].type inválido")
        ref = comp.get("bom-ref")
        if ref in refs:
            errors.append(f"bom-ref duplicado: {ref}")
        if isinstance(ref, str):
            refs.add(ref)
        if "licenses" in comp:
            lic = comp["licenses"]
            if not isinstance(lic, list):
                errors.append(f"components[{idx}].licenses debe ser lista")
            else:
                for item in lic:
                    if not isinstance(item, dict):
                        errors.append(f"components[{idx}].licenses item inválido")
                        continue
                    if "expression" in item:
                        if not isinstance(item["expression"], str) or not item["expression"]:
                            errors.append(f"components[{idx}] expresión vacía")
                    elif "license" in item:
                        inner = item["license"]
                        if not isinstance(inner, dict) or not (
                            isinstance(inner.get("name"), str) or isinstance(inner.get("id"), str)
                        ):
                            errors.append(f"components[{idx}].licenses.license inválida")
                    else:
                        errors.append(f"components[{idx}].licenses item sin license/expression")
        if "hashes" in comp:
            if not isinstance(comp["hashes"], list):
                errors.append(f"components[{idx}].hashes debe ser lista")
            else:
                for h in comp["hashes"]:
                    if (
                        not isinstance(h, dict)
                        or h.get("alg") not in HASH_ALGORITHMS.values()
                        or not isinstance(h.get("content"), str)
                        or not h["content"]
                    ):
                        errors.append(f"components[{idx}].hashes item inválido")
        prop_map = {}
        if "properties" in comp:
            if not isinstance(comp["properties"], list):
                errors.append(f"components[{idx}].properties debe ser lista")
            else:
                for prop in comp["properties"]:
                    if (
                        not isinstance(prop, dict)
                        or not isinstance(prop.get("name"), str)
                        or not isinstance(prop.get("value"), str)
                    ):
                        errors.append(f"components[{idx}].properties item inválido")
                    else:
                        prop_map[prop["name"]] = prop["value"]
        lic_class = prop_map.get("zankouria:license-class")
        raw_class = prop_map.get("zankouria:raw-license-class")
        if lic_class == "Unknown" and "licenses" in comp:
            errors.append(f"components[{idx}] Unknown no debe emitir licenses")
        if lic_class == "Proprietary" and raw_class == "FOSS" and "licenses" in comp:
            errors.append(f"components[{idx}] Proprietary con raw FOSS no debe emitir licenses FOSS")
    all_refs = refs | root_refs
    deps = doc.get("dependencies")
    if not isinstance(deps, list) or not deps:
        errors.append("dependencies debe ser lista no vacía")
        deps = []
    for entry in deps:
        if not isinstance(entry, dict) or entry.get("ref") not in all_refs:
            errors.append(f"dependencies ref inválido: {entry!r}")
            continue
        depends_on = entry.get("dependsOn", [])
        if not isinstance(depends_on, list):
            errors.append(f"dependencies.dependsOn inválido en {entry.get('ref')}")
            continue
        for ref in depends_on:
            if ref not in all_refs:
                errors.append(f"dependsOn referencia inexistente: {ref!r}")
    if errors:
        raise SbomValidationError(errors)
    return True


def validate_spdx_structure(doc: dict) -> bool:
    errors = []
    if not isinstance(doc, dict):
        raise SbomValidationError(["raíz no es objeto"])
    if doc.get("spdxVersion") != SPDX_VERSION:
        errors.append("spdxVersion debe ser SPDX-2.3")
    if doc.get("dataLicense") != "CC0-1.0":
        errors.append("dataLicense debe ser CC0-1.0")
    if doc.get("SPDXID") != "SPDXRef-DOCUMENT":
        errors.append("SPDXID debe ser SPDXRef-DOCUMENT")
    if not isinstance(doc.get("name"), str) or not doc["name"]:
        errors.append("name requerido")
    if not isinstance(doc.get("documentNamespace"), str) or not doc[
        "documentNamespace"
    ].startswith("https://"):
        errors.append("documentNamespace https requerido")
    ci = doc.get("creationInfo")
    if not isinstance(ci, dict) or not isinstance(ci.get("created"), str) or not ci["created"]:
        errors.append("creationInfo.created requerido")
    elif not isinstance(ci.get("creators"), list) or not ci["creators"]:
        errors.append("creationInfo.creators requerido")
    packages = doc.get("packages")
    if not isinstance(packages, list) or not packages:
        errors.append("packages debe ser lista no vacía")
        packages = []
    ids = set()
    for idx, pkg in enumerate(packages):
        if not isinstance(pkg, dict):
            errors.append(f"packages[{idx}] no es objeto")
            continue
        sid = pkg.get("SPDXID")
        if not isinstance(sid, str) or not SPDX_ID_RE.match(sid):
            errors.append(f"packages[{idx}].SPDXID inválido")
        elif sid in ids:
            errors.append(f"SPDXID duplicado: {sid}")
        else:
            ids.add(sid)
        for field in ("name", "downloadLocation", "licenseConcluded", "licenseDeclared", "copyrightText"):
            if not isinstance(pkg.get(field), str) or not pkg[field]:
                errors.append(f"packages[{idx}] requiere {field}")
        if pkg.get("filesAnalyzed") is not False:
            errors.append(f"packages[{idx}].filesAnalyzed debe ser false")
        comment = pkg.get("comment")
        if isinstance(comment, str) and comment.startswith("{"):
            try:
                meta = json.loads(comment)
            except (TypeError, ValueError):
                meta = None
            if isinstance(meta, dict):
                if meta.get("license_class") == "Unknown" and (
                    pkg.get("licenseConcluded") != "NOASSERTION"
                    or pkg.get("licenseDeclared") != "NOASSERTION"
                ):
                    errors.append(f"packages[{idx}] Unknown debe usar NOASSERTION")
                if (
                    meta.get("license_class") == "Proprietary"
                    and meta.get("raw_license_class") == "FOSS"
                    and (
                        pkg.get("licenseConcluded") != "NOASSERTION"
                        or pkg.get("licenseDeclared") != "NOASSERTION"
                    )
                ):
                    errors.append(
                        f"packages[{idx}] Proprietary con raw FOSS debe usar NOASSERTION"
                    )
    rels = doc.get("relationships")
    if not isinstance(rels, list) or not rels:
        errors.append("relationships debe ser lista no vacía")
        rels = []
    found_describes = False
    for idx, rel in enumerate(rels):
        if not isinstance(rel, dict):
            errors.append(f"relationships[{idx}] no es objeto")
            continue
        for field in ("spdxElementId", "relationshipType", "relatedSpdxElement"):
            if not isinstance(rel.get(field), str) or not rel[field]:
                errors.append(f"relationships[{idx}] requiere {field}")
        if rel.get("relationshipType") == "DESCRIBES":
            found_describes = True
        if rel.get("spdxElementId") not in ids | {"SPDXRef-DOCUMENT"}:
            errors.append(f"relationships[{idx}] spdxElementId inexistente")
        if rel.get("relatedSpdxElement") not in ids:
            errors.append(f"relationships[{idx}] relatedSpdxElement inexistente")
    if not found_describes:
        errors.append("falta relación DESCRIBES")
    if errors:
        raise SbomValidationError(errors)
    return True


def validate_sbom_structure(doc: dict, fmt: str) -> bool:
    if fmt.startswith("cyclonedx"):
        return validate_cyclonedx_structure(doc)
    if fmt == "spdx-2.3":
        return validate_spdx_structure(doc)
    raise ValueError(f"formato no soportado: {fmt}")
