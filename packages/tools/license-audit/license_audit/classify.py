"""Clasificación conservadora de licencias a partir de `license_raw`.

No se infiere licencia por nombre de paquete ni por repositorio. Solo se
interpretan tokens declarados en `license_raw`; cualquier token desconocido o
ambiguo (`custom`, `LicenseRef-*` no reconocido, vacío) da `Unknown`.
"""

from __future__ import annotations

import re

CLASSES = ("FOSS", "Mixed", "Proprietary", "Unknown")
RANK = {"FOSS": 0, "Mixed": 1, "Proprietary": 2, "Unknown": 3}

# Tokens SPDX/Arch equivalentes a licencias libres conocidas. Lista explícita
# y conservadora: si falta un token, el resultado es Unknown (fail-closed).
FOSS_TOKENS = frozenset(
    {
        "0BSD",
        "AGPL",
        "AGPL-3.0-only",
        "AGPL-3.0-or-later",
        "Apache",
        "Apache-2.0",
        "Artistic-2.0",
        "BSD",
        "BSD-1-Clause",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "BSD-3-Clause-Clear",
        "BSD-3-Clause-Modification",
        "BSD-4-Clause",
        "Bitstream-Vera",
        "CDDL-1.0",
        "CC-BY-4.0",
        "CC-BY-SA-4.0",
        "CC0-1.0",
        "EPL-2.0",
        "FSFAP",
        "GFDL-1.3",
        "GFDL-1.3-only",
        "GFDL-1.3-or-later",
        "GPL",
        "GPL2",
        "GPL3",
        "GPL-1.0-or-later",
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "ISC",
        "LGPL",
        "LGPL-2.0-only",
        "LGPL-2.0-or-later",
        "LGPL-2.1-only",
        "LGPL-2.1-or-later",
        "LGPL-3.0-only",
        "LGPL-3.0-or-later",
        "Linux-OpenIB",
        "MIT",
        "MIT-0",
        "MIT-CMU",
        "MPL-1.1",
        "MPL-2.0",
        "NCSA",
        "OFL-1.1",
        "OpenSSL",
        "PSF-2.0",
        "PostgreSQL",
        "Python-2.0",
        "Ruby",
        "SGI-B-2.0",
        "Unlicense",
        "WTFPL",
        "X11",
        "Zlib",
        "curl",
        "libpng",
        "zlib",
    }
)

# Excepciones SPDX que acompañan a una licencia base; no cambian la clase por
# sí solas y solo son válidas tras `WITH`.
FOSS_EXCEPTIONS = frozenset(
    {
        "Linux-syscall-note",
        "LLVM-exception",
        "GCC-exception-2.0",
        "GCC-exception-3.1",
        "Libtool-exception",
        "Classpath-exception-2.0",
        "Autoconf-exception-2.0",
        "Autoconf-exception-3.0",
        "Font-exception-2.0",
        "Bison-exception-2.2",
    }
)

# Prefijos propietarios verificables por el token (no por nombre de paquete).
PROPRIETARY_PREFIXES = (
    "LicenseRef-NVIDIA",
    "LicenseRef-Intel-EULA",
    "LicenseRef-Intel-Simplified",
    "LicenseRef-steam",
)
PROPRIETARY_EXACT = frozenset(
    {
        "LicenseRef-Proprietary",
        "Proprietary",
        "proprietary",
    }
)

EXPR_KEYWORDS = {"AND", "OR", "WITH"}
TOKEN_SPLIT_RE = re.compile(r"\s+")


def _token_kind(token: str, *, after_with: bool = False) -> str:
    if token in FOSS_TOKENS:
        return "foss"
    if after_with and (token in FOSS_EXCEPTIONS or token in FOSS_TOKENS):
        return "exception"
    if token in PROPRIETARY_EXACT or any(token.startswith(p) for p in PROPRIETARY_PREFIXES):
        return "proprietary"
    if token in FOSS_EXCEPTIONS:
        return "ambiguous"
    return "ambiguous"


def classify_license_raw(license_raw) -> dict:
    """Clasifica una lista de licencias raw. Devuelve clase y detalle por token."""
    tokens = []
    if not isinstance(license_raw, list) or not license_raw:
        return {
            "class": "Unknown",
            "tokens": [],
            "ambiguities": ["license_raw vacío o ausente"],
            "reasons": ["RAW_EMPTY"],
        }

    saw_foss = False
    saw_proprietary = False
    saw_unknown = False
    saw_none = False

    for item in license_raw:
        if not isinstance(item, str) or not item.strip():
            tokens.append({"token": repr(item), "kind": "ambiguous"})
            saw_unknown = True
            continue
        # Una cadena puede ser una expresión ("MIT AND GPL-2.0-only",
        # "GPL-2.0-only WITH Linux-syscall-note"), pero "custom" o
        # "LicenseRef-..." sueltos se conservan como un único token.
        parts = TOKEN_SPLIT_RE.split(item.strip())
        expecting_exception = False
        valid_parts = True
        for part in parts:
            part = part.strip("()")
            if not part:
                continue
            if part in ("AND", "OR"):
                expecting_exception = False
                continue
            if part == "WITH":
                expecting_exception = True
                continue
            kind = _token_kind(part, after_with=expecting_exception)
            expecting_exception = False
            tokens.append({"token": part, "kind": kind})
            if kind == "foss":
                saw_foss = True
            elif kind == "proprietary":
                saw_proprietary = True
            elif kind == "exception":
                pass
            else:
                saw_unknown = True
                # "None" literal no es una licencia; se registra aparte.
                if part.lower() in ("none", "n/a", "noassertion"):
                    saw_none = True
        if not valid_parts:
            saw_unknown = True

    reasons = []
    ambiguities = []
    if saw_unknown or saw_none:
        reasons.append("RAW_AMBIGUOUS_TOKEN")
        for t in tokens:
            if t["kind"] == "ambiguous":
                ambiguities.append(t["token"])
        cls = "Unknown"
    elif saw_foss and saw_proprietary:
        cls = "Mixed"
    elif saw_proprietary:
        cls = "Proprietary"
    elif saw_foss:
        cls = "FOSS"
    else:
        cls = "Unknown"
        reasons.append("RAW_NO_LICENSE_TOKEN")

    return {
        "class": cls,
        "tokens": tokens,
        "ambiguities": sorted(set(ambiguities)),
        "reasons": reasons,
    }


def join_classes(*classes: str | None) -> str:
    """Une clases de forma conservadora: Unknown domina, luego Proprietary, Mixed, FOSS."""
    normalized = []
    for cls in classes:
        if cls is None:
            continue
        if cls not in CLASSES:
            return "Unknown"
        normalized.append(cls)
    if not normalized:
        return "Unknown"
    if "Unknown" in normalized:
        return "Unknown"
    return max(normalized, key=lambda c: RANK[c])


def is_non_foss(cls: str | None) -> bool:
    return cls in ("Mixed", "Proprietary", "Unknown")
