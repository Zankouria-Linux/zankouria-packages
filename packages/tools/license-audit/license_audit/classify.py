"""Clasificación conservadora de licencias a partir de `license_raw`.

No se infiere licencia por nombre de paquete ni por repositorio. Solo se
interpretan tokens declarados en `license_raw`; cualquier token desconocido,
expresión malformada o ambigua (`custom`, `LicenseRef-*` no reconocido, vacío,
`custom:vim`, `None`) da `Unknown`.

Límites de normalización (deliberadamente mínimos y fail-closed):
- se divide por espacios y se agrupan paréntesis balanceados;
- operadores `AND`/`OR`/`WITH` en mayúsculas y `WITH` seguido solo de una
  excepción conocida de `FOSS_EXCEPTIONS`;
- sin plegado de mayúsculas/minúsculas, sin comas, sin normalizar guiones,
  signos `+` ni alias fuera de `FOSS_TOKENS`; `notes`, nombre y URL no se leen.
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
        "Vim",
        "WTFPL",
        "X11",
        "Zlib",
        "blessing",
        "curl",
        "libpng",
        "zlib",
        # Dedicatoria explícita a dominio público verificada upstream
        # (OpenSSH LICENCE sección 4 Rijndael; matplotlib LICENSE_FREETYPE MD5).
        "LicenseRef-Public-Domain",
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
# Reference a licencias propietarias verificadas upstream (texto de licencia
# propietaria binaria, no FOSS); coincidencia exacta, sin prefijos amplios.
EVIDENCED_PROPRIETARY_LICENSE_REFS = frozenset(
    {
        "LicenseRef-amd-ucode",
        "LicenseRef-Intel-Microcode",
    }
)
PROPRIETARY_EXACT = frozenset(
    {
        "LicenseRef-Proprietary",
        "Proprietary",
        "proprietary",
    }
) | EVIDENCED_PROPRIETARY_LICENSE_REFS

EXPR_KEYWORDS = {"AND", "OR", "WITH"}
TOKEN_SPLIT_RE = re.compile(r"\(|\)|[^\s()]+")

NORMALIZATION_POLICY = {
    "input": "license_raw: lista explícita de strings; notes/nombre/URL no se interpretan",
    "tokenization": "espacios y paréntesis balanceados; sin comas ni puntuación",
    "case_sensitive": True,
    "operators": ["AND", "OR", "WITH"],
    "with_exceptions": sorted(FOSS_EXCEPTIONS),
    "foss_license_ref_allowlist": ["LicenseRef-Public-Domain"],
    "proprietary_license_ref_allowlist": sorted(EVIDENCED_PROPRIETARY_LICENSE_REFS),
    "unknown_token_default": "Unknown",
    "malformed_expression_default": "Unknown",
    "or_semantics": "unión conservadora: FOSS OR Proprietary se clasifica Mixed",
}


class _ExpressionSyntaxError(Exception):
    pass


def _token_kind(token: str) -> str:
    if token in FOSS_TOKENS:
        return "foss"
    if token in PROPRIETARY_EXACT or any(token.startswith(p) for p in PROPRIETARY_PREFIXES):
        return "proprietary"
    return "ambiguous"


def _parse_expression(item: str) -> list[dict]:
    """Parsea una expresión booleana SPDX-like mínima; lanza si es inválida."""
    parts = TOKEN_SPLIT_RE.findall(item)
    if not parts:
        raise _ExpressionSyntaxError("expresión vacía")
    parsed: list[dict] = []
    idx = 0

    def parse_expr():
        nonlocal idx
        parse_term()
        while idx < len(parts) and parts[idx] in ("AND", "OR"):
            idx += 1
            parse_term()

    def parse_term():
        nonlocal idx
        if idx >= len(parts):
            raise _ExpressionSyntaxError("fin inesperado")
        token = parts[idx]
        if token == "(":
            idx += 1
            if idx >= len(parts) or parts[idx] == ")":
                raise _ExpressionSyntaxError("grupo vacío")
            parse_expr()
            if idx >= len(parts) or parts[idx] != ")":
                raise _ExpressionSyntaxError("paréntesis sin cerrar")
            idx += 1
        elif token == ")":
            raise _ExpressionSyntaxError("paréntesis inesperado")
        elif token in ("AND", "OR", "WITH"):
            raise _ExpressionSyntaxError(f"operador inesperado: {token}")
        else:
            parsed.append({"token": token, "kind": _token_kind(token)})
            idx += 1
        if idx < len(parts) and parts[idx] == "WITH":
            idx += 1
            if idx >= len(parts) or parts[idx] in ("(", ")", "AND", "OR", "WITH"):
                raise _ExpressionSyntaxError("WITH sin excepción")
            exception = parts[idx]
            if exception not in FOSS_EXCEPTIONS:
                raise _ExpressionSyntaxError(f"excepción WITH no reconocida: {exception}")
            parsed.append({"token": exception, "kind": "exception"})
            idx += 1

    parse_expr()
    if idx != len(parts):
        raise _ExpressionSyntaxError(f"token inesperado: {parts[idx]}")
    return parsed


def classify_license_raw(license_raw) -> dict:
    """Clasifica una lista de licencias raw. Devuelve clase y detalle por token."""
    tokens = []
    if not isinstance(license_raw, list) or not license_raw:
        return {
            "class": "Unknown",
            "tokens": [],
            "ambiguities": ["license_raw vacío o ausente"],
            "syntax_errors": [],
            "reasons": ["RAW_EMPTY"],
        }

    saw_foss = False
    saw_proprietary = False
    saw_unknown = False
    ambiguities: list[str] = []
    syntax_errors: list[str] = []

    for item in license_raw:
        if not isinstance(item, str) or not item.strip():
            tokens.append({"token": repr(item), "kind": "ambiguous"})
            ambiguities.append(repr(item))
            saw_unknown = True
            continue
        try:
            parsed = _parse_expression(item.strip())
        except _ExpressionSyntaxError as exc:
            syntax_errors.append(f"{item!r}: {exc}")
            saw_unknown = True
            continue
        for entry in parsed:
            tokens.append(entry)
            kind = entry["kind"]
            if kind == "foss":
                saw_foss = True
            elif kind == "proprietary":
                saw_proprietary = True
            elif kind == "ambiguous":
                saw_unknown = True
                ambiguities.append(entry["token"])

    reasons = []
    if saw_unknown:
        if syntax_errors:
            reasons.append("RAW_INVALID_EXPRESSION")
        if ambiguities:
            reasons.append("RAW_AMBIGUOUS_TOKEN")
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
        "syntax_errors": syntax_errors,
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
