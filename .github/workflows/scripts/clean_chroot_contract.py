#!/usr/bin/env python3
"""Contrato fail-closed de CI clean-chroot para zankouria-packages.

Capas explicitas (nunca se afirma una capa no ejecutada):
1. lock_syntax: forma/coherencia cerrada de arch-snapshot.lock; no prueba contenido ni firmas.
2. snapshot_hashes: SHA-256 de manifiesto/checksums/archivos coinciden con el lock
   y pacman.conf cumple politica estricta por repositorio (upstream [core]/[extra]
   Required DatabaseOptional con DB fijada en checksums; [zankouria] Required
   DatabaseRequired; Architecture=x86_64; rutas aisladas; sin TrustAll/Never/Optional
   de paquete, Include/RootDir/XferCommand/CacheServer ni Server no local); no prueba
   procedencia, autenticidad ni firmas.
Contrato offline v1.0 (`validate-offline-bundle`): bundle raiz con
OFFLINE-BUNDLE.json (esquema cerrado), arch-snapshot.lock (esquema D estricto,
offline_bundle.bundle_sha256 = SHA-256 de OFFLINE-BUNDLE.json), snapshot/
(membresia exacta checksums.sha256 + checksums.sha256; ARCH-SNAPSHOT.json,
DBs core/extra, keyring fijado, paquetes y .sig; nunca pacman.conf) y config/
(pacman.conf, mirrorlist.conf, keyring.conf y verification.json opcional si
verification_report.used=true), cada archivo de config fijado por SHA-256 en
OFFLINE-BUNDLE.json. Rechaza extras, faltantes, symlinks, duplicados,
contradicciones, dominio invalido y rutas no canonicas; la etapa hashes no
acredita procedencia/firmas ni release. El layout legado con pacman.conf dentro
del snapshot sigue admitido por validate-snapshot para fixtures existentes.

3. provenance_signatures: solo la verifica un verificador externo real
   verify-arch-snapshot fijado por SHA-256, con rc=0 y reporte conforme al contrato
   experimental v1 cerrado: schema_version=1 entero, result=pass, scope=experimental,
   trust_domain=upstream-arch, snapshot_id/lock_sha256 reales, generated_at RFC3339 UTC Z
   fresco, verification.performed=true, los 4 checks true, verifier {name,version,sha256}
   (sha256 contrastado con el SHA real del ejecutable y el pin externo, nunca confiado
   solo por el JSON), release_ready=false y blockers exactamente [ZK-030, ZK-007].
   Cualquier fail/ausencia/keyring/verificador ausente -> fail-closed.
4. trust_domain_authorization: solo tras (1)-(3), dominio de lock Zankouria permitido
   (zankouria-test|zankouria-production) y material de confianza presente: ancla JSON
   regular no vacia sin placeholders y keyring con fuente local y SHA-256 real sin SKIP.
   SKIP nunca es verificacion; esto no autentica criptograficamente el ancla.
   upstream-arch es el dominio del reporte de verificacion upstream, no un dominio
   valido de arch-snapshot.lock.

Este script no implementa criptografia ni inventa claves/fingerprints; el modo
positivo sigue siendo experimental y nunca release (blockers ZK-030/ZK-007).
"""

import argparse
import datetime
import hashlib
import json
import os
import posixpath
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
SNAPSHOT_ID_RE = re.compile(r"^arch-x86_64-([0-9]{4}-[0-9]{2}-[0-9]{2})-([0-9a-f]{64})$")
DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
UTC_Z_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?Z$"
)

LOCK_TRUST_DOMAINS = {"zankouria-test", "zankouria-production"}

REPORT_SCHEMA_VERSION = 1
REPORT_SCOPE = "experimental"
REPORT_TRUST_DOMAIN = "upstream-arch"
REPORT_VERIFIER_NAME = "verify-arch-snapshot"
REPORT_RELEASE_READY = False
REPORT_BLOCKERS = ["ZK-030", "ZK-007"]
REPORT_KEYS = {
    "schema_version",
    "result",
    "scope",
    "trust_domain",
    "snapshot_id",
    "lock_sha256",
    "generated_at",
    "verification",
    "release_ready",
    "blockers",
}
REPORT_VERIFICATION_KEYS = {"performed", "verifier", "checks"}
REPORT_VERIFIER_KEYS = {"name", "version", "sha256"}
REPORT_CHECKS_KEYS = {
    "lock_schema",
    "file_hashes",
    "package_signatures",
    "database_integrity",
}
MAX_REPORT_AGE_SECONDS = 300

LOCK_KEYS = {
    "schema_version",
    "kind",
    "architecture",
    "arch_snapshot_id",
    "manifest_sha256",
    "checksums_sha256",
    "manifest_role",
    "trust_domain",
    "snapshot_base_url",
    "offline_bundle",
    "anchor_descriptor_path",
}

BUNDLE_KEYS = {
    "schema_version",
    "kind",
    "arch_snapshot_id",
    "trust_domain",
    "lock",
    "snapshot",
    "config",
    "provenance",
    "verification_report",
}
BUNDLE_SNAPSHOT_KEYS = {"directory", "manifest", "checksums", "repositories"}
BUNDLE_REPO_KEYS = {"name", "db_path", "db_sha256"}
BUNDLE_CONFIG_KEYS = {"directory", "files"}
BUNDLE_CONFIG_FILE_KEYS = {"path", "role", "sha256"}
BUNDLE_PROVENANCE_KEYS = {
    "source_kind",
    "captured_at_utc",
    "snapshot_base_url",
    "generated_at_utc",
    "generator",
}
BUNDLE_VERIFICATION_REPORT_KEYS = {"used", "path", "sha256"}
BUNDLE_CONFIG_PATHS = {
    "pacman-conf": "config/pacman.conf",
    "mirrorlist": "config/mirrorlist.conf",
    "keyring-config": "config/keyring.conf",
    "verification-report": "config/verification.json",
}
BUNDLE_REQUIRED_CONFIG_ROLES = ("pacman-conf", "mirrorlist", "keyring-config")
BUNDLE_ALLOWED_REPOS = {"core", "extra", "zankouria"}
KEYRING_CONFIG_KEYS = {
    "schema_version",
    "kind",
    "package",
    "version",
    "extracted_directory",
    "gpgdir",
    "policy",
    "files",
}
KEYRING_FILE_KEYS = {"name", "sha256", "size_bytes"}
KEYRING_FILES = {"archlinux.gpg", "archlinux-trusted", "archlinux-revoked"}
ANCHOR_DESCRIPTOR_PATH = "release/trust/zankouria-production-root.json"

CONFIG_KEYS = {
    "trigger",
    "ref",
    "self_hosted",
    "environment",
    "environment_requires_review",
    "environment_branch_policy_main_only",
    "permissions",
    "concurrency",
    "linux_build_sha",
    "approved_linux_shas",
    "commit_is_ancestor_of_protected_main",
    "docker_privileged",
    "docker_network_host",
    "verifier_path",
    "verifier_sha256",
    "trust_material_present",
    "keyring_skip",
    "trust_domain",
    "allowed_trust_domains",
}


class Stop(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def stop(code, message):
    raise Stop(code, message)


def strict_json(raw, code, label):
    if raw.startswith("\ufeff"):
        stop(code, f"{label} no es JSON valido: BOM UTF-8 no permitido")

    def no_duplicates(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"clave duplicada: {key}")
            result[key] = value
        return result

    def reject_constant(token):
        raise ValueError(f"constante JSON no permitida: {token}")

    try:
        return json.loads(
            raw,
            object_pairs_hook=no_duplicates,
            parse_constant=reject_constant,
        )
    except (ValueError, TypeError) as exc:
        stop(code, f"{label} no es JSON valido: {exc}")


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def reject_placeholders(raw, code, label):
    if re.search(r"PENDIENTE", raw, re.IGNORECASE):
        stop(code, f"{label} contiene marcador PENDIENTE sin resolver")
    if re.search(r"@[^@\s]+@", raw):
        stop(code, f"{label} contiene marcador @...@ sin renderizar")
    if re.search(r"<[A-Z][A-Z0-9_. -]*>", raw):
        stop(code, f"{label} contiene marcador <...> sin renderizar")


def find_forbidden_fingerprint_keys(obj, path=""):
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            norm = re.sub(r"[^a-z0-9]", "", str(key).lower())
            if "fingerprint" in norm or norm in {"rootfp", "rootkey", "anchorfp"}:
                found.append(f"{path}.{key}" if path else str(key))
            found.extend(find_forbidden_fingerprint_keys(value, f"{path}.{key}" if path else str(key)))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            found.extend(find_forbidden_fingerprint_keys(value, f"{path}[{index}]"))
    return found


def validate_snapshot_id(snapshot_id, code="SNAPSHOT_ID_INVALID"):
    if not isinstance(snapshot_id, str):
        stop(code, "arch_snapshot_id debe ser cadena")
    match = SNAPSHOT_ID_RE.fullmatch(snapshot_id)
    if not match:
        stop(code, "arch_snapshot_id debe tener formato arch-x86_64-YYYY-MM-DD-<64 hex minusculas>; no se aceptan latest/rolling/rama/globs")
    date_text = match.group(1)
    try:
        datetime.date.fromisoformat(date_text)
    except ValueError:
        stop(code, f"arch_snapshot_id contiene fecha de calendario invalida: {date_text}")


def normalize_digest_field(lock, field):
    value = lock.get(field)
    if isinstance(value, dict):
        if set(value.keys()) != {"algorithm", "value"}:
            stop("LOCK_HASH_FORMAT", f"{field} debe ser objeto {{algorithm, value}}")
        if value.get("algorithm") != "sha256":
            stop("LOCK_HASH_FORMAT", f"{field}.algorithm debe ser sha256")
        value = value.get("value")
    if not isinstance(value, str) or not HEX64_RE.fullmatch(value):
        stop("LOCK_HASH_FORMAT", f"{field} debe ser SHA-256 hexadecimal minuscula de 64 caracteres")
    return value


def validate_lock_syntax(lock_path, expected_id):
    path = Path(lock_path)
    if os.path.islink(lock_path):
        stop("LOCK_SYMLINK", "arch-snapshot.lock no puede ser symlink")
    if not path.is_file():
        stop("LOCK_MISSING", "arch-snapshot.lock no existe o no es archivo regular")
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        stop("LOCK_READ", f"no se pudo leer arch-snapshot.lock como UTF-8: {exc}")
    reject_placeholders(raw, "LOCK_PLACEHOLDER", "arch-snapshot.lock")
    lock = strict_json(raw, "LOCK_JSON", "arch-snapshot.lock")
    if not isinstance(lock, dict):
        stop("LOCK_JSON", "arch-snapshot.lock debe ser un objeto JSON")
    forbidden = find_forbidden_fingerprint_keys(lock)
    if forbidden:
        stop("LOCK_FORBIDDEN_FIELD", f"arch-snapshot.lock contiene campo de huella/ancla prohibido: {forbidden[0]}")
    unknown = sorted(set(lock.keys()) - LOCK_KEYS)
    if unknown:
        stop("LOCK_UNKNOWN_FIELD", f"arch-snapshot.lock contiene campo no admitido: {unknown[0]}")
    validate_snapshot_id(expected_id)
    if lock.get("arch_snapshot_id") != expected_id:
        stop("LOCK_ID_MISMATCH", "arch_snapshot_id del lock no coincide con el input esperado")
    if "kind" in lock and lock.get("kind") != "zankouria.arch-snapshot.lock":
        stop("LOCK_KIND", f"kind inesperado en lock: {lock.get('kind')!r}")
    if "architecture" in lock and lock.get("architecture") != "x86_64":
        stop("LOCK_ARCH", f"architecture debe ser x86_64: {lock.get('architecture')!r}")
    if "manifest_role" in lock and lock.get("manifest_role") != "release-manifest":
        stop("LOCK_ROLE", f"manifest_role debe ser release-manifest: {lock.get('manifest_role')!r}")
    manifest_sha = normalize_digest_field(lock, "manifest_sha256")
    checksums_sha = normalize_digest_field(lock, "checksums_sha256")
    domain = lock.get("trust_domain")
    if not isinstance(domain, str) or not DOMAIN_RE.fullmatch(domain):
        stop("LOCK_DOMAIN_INVALID", "trust_domain del lock falta, esta vacio o no es un dominio valido")
    if "anchor_descriptor_path" in lock:
        anchor_ref = lock["anchor_descriptor_path"]
        if not isinstance(anchor_ref, str) or not anchor_ref.strip():
            stop("LOCK_ANCHOR_REF", "anchor_descriptor_path debe ser cadena no vacia si existe")
    return {
        "arch_snapshot_id": expected_id,
        "manifest_sha256": manifest_sha,
        "checksums_sha256": checksums_sha,
        "trust_domain": domain,
        "lock_sha256": sha256_file(path),
    }


PACMAN_PLACEHOLDER_RE = re.compile(
    r"<[^<>]*>|@[A-Za-z0-9_./:+-]*[A-Za-z0-9_]@|\bPENDIENTE\b", re.IGNORECASE
)
PACMAN_SECTIONS = ("options", "core", "extra", "zankouria")
PACMAN_REQUIRED_REPOS = ("core", "extra")
PACMAN_REQUIRED_OPTIONS = {
    "architecture",
    "siglevel",
    "localfilesiglevel",
    "remotefilesiglevel",
    "gpgdir",
    "dbpath",
    "cachedir",
    "logfile",
    "hookdir",
}
PACMAN_SENSITIVE_OPTIONS = PACMAN_REQUIRED_OPTIONS
PACMAN_DENIED_OPTIONS = {"include", "rootdir", "xfercommand", "cacheserver"}
PACMAN_BENIGN_FLAGS = {
    "checkspace",
    "color",
    "disabledownloadtimeout",
    "ilovecandy",
    "noprogressbar",
    "totaldownload",
    "usesyslog",
    "verbosepkglists",
}
PACMAN_BENIGN_VALUES = {
    "cleanmethod",
    "downloaduser",
    "holdpkg",
    "noextract",
    "paralleldownloads",
}
PACMAN_FORBIDDEN_SIG = {
    "optional",
    "never",
    "trustall",
    "trustedall",
    "packageoptional",
    "packagenever",
    "packagetrustall",
    "databaseneutral",
    "databasenever",
    "databasetrustall",
}
PACMAN_UPSTREAM_SIG = {"required", "databaseoptional"}
PACMAN_ZANKOURIA_SIG = {"required", "databaserequired"}
PACMAN_HOST_PREFIXES = ("/home/", "/mnt/", "/media/", "/root/", "/Users/")
PACMAN_READONLY_PREFIXES = ("/arch-snapshot", "/sources", "/out", "/keys")
PACMAN_NOEXTRACT_ALLOWED = {"etc/pacman.conf", "etc/pacman.d/mirrorlist"}

REPO_ROOT = Path(__file__).resolve().parents[3]
PACMAN_FIXTURE_DIR = REPO_ROOT / "tests/ci/fixtures/pacman"
DEFAULT_PACMAN_CONF = PACMAN_FIXTURE_DIR / "zankouria.conf"
DEFAULT_PACMAN_SNAPSHOT = PACMAN_FIXTURE_DIR / "snapshot"
DEFAULT_PACMAN_CHECKSUMS = DEFAULT_PACMAN_SNAPSHOT / "checksums.sha256"


def pacman_has_placeholder(value):
    return bool(PACMAN_PLACEHOLDER_RE.search(value))


def split_pacman_siglevel(value, context, repo_name=None):
    tokens = [token.lower() for token in value.split()]
    if not tokens:
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: SigLevel vacio en {context}")
    if any(token in PACMAN_FORBIDDEN_SIG for token in tokens):
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: SigLevel debilitado (Optional/Never/TrustAll) en {context}: {value}")
    if len(set(tokens)) != len(tokens):
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: tokens SigLevel duplicados en {context}: {value}")
    token_set = set(tokens)
    if "required" not in token_set and "packagerequired" not in token_set:
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: SigLevel debe exigir Required en {context}: {value}")
    if context == "options":
        if token_set not in (PACMAN_UPSTREAM_SIG, PACMAN_ZANKOURIA_SIG):
            stop("SNAPSHOT_PACMAN_CONF", "pacman.conf: SigLevel de [options] solo admite Required DatabaseOptional o Required DatabaseRequired")
    elif repo_name in {"core", "extra"}:
        if token_set != PACMAN_UPSTREAM_SIG:
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: [{repo_name}] debe usar exactamente 'SigLevel = Required DatabaseOptional' (DBs Arch sin .sig upstream)")
    elif repo_name == "zankouria":
        if token_set != PACMAN_ZANKOURIA_SIG:
            stop("SNAPSHOT_PACMAN_CONF", "pacman.conf: [zankouria] debe usar exactamente 'SigLevel = Required DatabaseRequired'")
    return token_set


def validate_pacman_path(label, value):
    if pacman_has_placeholder(value):
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {label} contiene marcador sin renderizar")
    if any(ch.isspace() for ch in value) or any(ord(ch) < 32 for ch in value):
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {label} contiene espacios/control: {value!r}")
    if not value.startswith("/"):
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {label} debe ser ruta absoluta: {value!r}")
    if value == "/":
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {label} no puede ser '/'")
    if ".." in value.split("/"):
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {label} no puede contener '..': {value!r}")
    normalized = posixpath.normpath(value)
    if normalized != value.rstrip("/") and normalized != value:
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {label} no esta normalizado: {value!r}")
    if any(value == prefix.rstrip("/") or value.startswith(prefix) for prefix in PACMAN_HOST_PREFIXES):
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {label} apunta a ruta de host no aislada: {value!r}")
    if any(value == prefix or value.startswith(prefix + "/") for prefix in PACMAN_READONLY_PREFIXES):
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {label} debe ser escribible y aislado, no bajo montaje de solo lectura: {value!r}")


def parse_pacman_conf(text):
    sections = {}
    current = None
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        code = re.split(r"\s+#", line, maxsplit=1)[0].strip()
        if not code:
            continue
        if pacman_has_placeholder(code):
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: marcador sin renderizar en linea {lineno}")
        if code.startswith("[") and code.endswith("]"):
            name = code[1:-1].strip()
            if not name:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: seccion vacia en linea {lineno}")
            if name in sections:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: seccion duplicada [{name}]")
            if name not in PACMAN_SECTIONS:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: seccion no permitida [{name}] (solo options, core, extra y zankouria)")
            sections[name] = []
            current = name
            continue
        if current is None:
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: directiva fuera de seccion en linea {lineno}")
        if "=" in code:
            key, value = code.split("=", 1)
            key = key.strip()
            value = value.strip()
            if not key:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: clave vacia en linea {lineno}")
            if not value:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: valor vacio para {key} en linea {lineno}")
            sections[current].append((key.lower(), value, lineno, True))
        else:
            if current != "options":
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: directiva sin '=' fuera de [options] en linea {lineno}: {code}")
            sections[current].append((code.lower(), None, lineno, False))
    if "options" not in sections:
        stop("SNAPSHOT_PACMAN_CONF", "pacman.conf: falta seccion [options]")
    for repo in PACMAN_REQUIRED_REPOS:
        if repo not in sections:
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: falta seccion obligatoria [{repo}]")
    return sections


def validate_pacman_options(sections):
    options = {}
    for key, value, lineno, has_equals in sections["options"]:
        if key in PACMAN_DENIED_OPTIONS:
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: directiva no permitida en [options]: {key}")
        if key in PACMAN_SENSITIVE_OPTIONS:
            if key in options:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: directiva duplicada en [options]: {key}")
            if not has_equals:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {key} requiere valor en linea {lineno}")
            options[key] = value
        elif key in PACMAN_BENIGN_FLAGS:
            if key in options:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: directiva duplicada en [options]: {key}")
            if has_equals:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {key} es flag sin valor en linea {lineno}")
            options[key] = None
        elif key in PACMAN_BENIGN_VALUES:
            if key in options:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: directiva duplicada en [options]: {key}")
            if not has_equals:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {key} requiere valor en linea {lineno}")
            options[key] = value
        else:
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: directiva desconocida en [options]: {key}")
    missing = sorted(PACMAN_REQUIRED_OPTIONS - set(options))
    if missing:
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: faltan opciones obligatorias en [options]: {', '.join(missing)}")
    if options["architecture"] != "x86_64":
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: Architecture debe ser x86_64 (recibido: {options['architecture']!r})")
    for key in ("localfilesiglevel", "remotefilesiglevel"):
        if [token.lower() for token in options[key].split()] != ["required"]:
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: {key} debe ser Required (recibido: {options[key]!r})")
    split_pacman_siglevel(options["siglevel"], "options")
    for key in ("gpgdir", "dbpath", "cachedir", "logfile", "hookdir"):
        validate_pacman_path(key, options[key])
    if "noextract" in options:
        tokens = options["noextract"].split()
        if not tokens or len(set(tokens)) != len(tokens) or any(token not in PACMAN_NOEXTRACT_ALLOWED for token in tokens):
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: NoExtract no permitido (solo etc/pacman.conf y etc/pacman.d/mirrorlist): {options['noextract']!r}")
    if "paralleldownloads" in options:
        if not options["paralleldownloads"].isdigit() or int(options["paralleldownloads"]) <= 0:
            stop("SNAPSHOT_PACMAN_CONF", "pacman.conf: ParallelDownloads debe ser entero positivo")
    if "cleanmethod" in options:
        tokens = [token.lower() for token in options["cleanmethod"].split()]
        if not tokens or any(token not in {"keepinstalled", "keepcurrent"} for token in tokens) or len(set(tokens)) != len(tokens):
            stop("SNAPSHOT_PACMAN_CONF", "pacman.conf: CleanMethod invalido")
    return options


def validate_pacman_repos(sections, snapshot_dir, checksum_entries=None):
    for repo_name, entries in sections.items():
        if repo_name == "options":
            continue
        repo_keys = {}
        for key, value, lineno, has_equals in entries:
            if not has_equals:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: directiva sin '=' en [{repo_name}] linea {lineno}")
            if key in PACMAN_DENIED_OPTIONS:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: directiva no permitida en [{repo_name}]: {key}")
            if key not in {"server", "siglevel"}:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: clave desconocida en [{repo_name}]: {key}")
            if key in repo_keys:
                stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: directiva duplicada en [{repo_name}]: {key}")
            repo_keys[key] = value
        if "siglevel" not in repo_keys:
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: falta SigLevel explicito en [{repo_name}]")
        if "server" not in repo_keys:
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: falta Server explicito en [{repo_name}]")
        split_pacman_siglevel(repo_keys["siglevel"], f"repo [{repo_name}]", repo_name)
        server = repo_keys["server"]
        expected_template = "file:///arch-snapshot/repos/$repo/os/$arch"
        expected_literal = f"file:///arch-snapshot/repos/{repo_name}/os/x86_64"
        if server not in {expected_template, expected_literal}:
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf: Server no autorizado en [{repo_name}]: {server!r}; se exige {expected_template} (snapshot local en /arch-snapshot)")
        repo_dir = Path(snapshot_dir) / "repos" / repo_name / "os" / "x86_64"
        if os.path.islink(repo_dir) or not repo_dir.is_dir():
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf/snapshot: falta directorio de repo regular para [{repo_name}]: repos/{repo_name}/os/x86_64")
        db_rel = f"repos/{repo_name}/os/x86_64/{repo_name}.db"
        db_path = Path(snapshot_dir) / db_rel
        if os.path.islink(db_path) or not db_path.is_file():
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf/snapshot: falta DB {repo_name}.db para [{repo_name}] (necesaria para verificar por checksums)")
        if checksum_entries is not None and db_rel not in checksum_entries:
            stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf/snapshot: DB {db_rel} no esta fijada en checksums.sha256")


def validate_pacman_conf(path, snapshot_dir, checksum_entries=None):
    if not path.is_file() or os.path.islink(path):
        stop("SNAPSHOT_INCOMPLETE", "falta pacman.conf regular del snapshot")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        stop("SNAPSHOT_PACMAN_CONF", f"no se pudo leer pacman.conf: {exc}")
    if raw.startswith(b"\xef\xbb\xbf"):
        stop("SNAPSHOT_PACMAN_CONF", "pacman.conf: BOM UTF-8 no permitido")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        stop("SNAPSHOT_PACMAN_CONF", f"pacman.conf no es UTF-8 valido: {exc}")
    if "\x00" in text:
        stop("SNAPSHOT_PACMAN_CONF", "pacman.conf contiene NUL")
    sections = parse_pacman_conf(text)
    options = validate_pacman_options(sections)
    validate_pacman_repos(sections, snapshot_dir, checksum_entries)
    return {"sections": sections, "options": options}


def parse_checksum_entries(checksums):
    listed = {}
    try:
        lines = checksums.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        stop("CHECKSUMS_READ", f"no se pudo leer checksums.sha256: {exc}")
    for line in lines:
        if not line:
            continue
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match:
            stop("CHECKSUMS_FORMAT", f"linea invalida en checksums.sha256: {line[:120]}")
        digest, rel = match.groups()
        if rel.startswith("/") or ".." in rel.split("/") or "\x00" in rel:
            stop("CHECKSUMS_PATH", f"ruta insegura en checksums.sha256: {rel}")
        if rel in listed:
            stop("CHECKSUMS_DUPLICATE", f"ruta duplicada en checksums.sha256: {rel}")
        listed[rel] = digest
    return listed


def require_pacman_validation(pacman_conf, snapshot_dir, checksum_entries=None):
    validator = globals().get("validate_pacman_conf")
    if not callable(validator):
        stop("PACMAN_VALIDATOR_UNAVAILABLE", "validador validate_pacman_conf ausente; fail-closed")
    try:
        return validator(pacman_conf, snapshot_dir, checksum_entries)
    except Stop:
        raise
    except Exception as exc:
        stop("PACMAN_VALIDATOR_ERROR", f"excepcion en validate_pacman_conf: {exc}")


def validate_pacman_precondition(pacman_conf, snapshot_dir, checksums=None):
    snap = Path(snapshot_dir)
    if os.path.islink(snapshot_dir) or not snap.is_dir():
        stop("SNAPSHOT_MISSING", "snapshot_dir del fixture no existe o no es directorio regular")
    entries = None
    if checksums:
        entries = parse_checksum_entries(Path(checksums))
        for rel, expected in sorted(entries.items()):
            target = snap / rel
            if os.path.islink(target) or not target.is_file():
                stop("SNAPSHOT_INCOMPLETE", f"snapshot incompleto: falta {rel} regular")
            if sha256_file(target) != expected:
                stop("CHECKSUM_MISMATCH", f"checksum SHA-256 no coincide: {rel}")
    require_pacman_validation(Path(pacman_conf), snap, entries)
    return entries


def validate_snapshot_hashes(snapshot_dir, lock_info):
    snap = Path(snapshot_dir)
    if os.path.islink(snapshot_dir):
        stop("SNAPSHOT_SYMLINK", "arch_snapshot_dir no puede ser symlink")
    if not snap.is_dir():
        stop("SNAPSHOT_MISSING", "arch_snapshot_dir no existe o no es directorio")
    manifest = snap / "ARCH-SNAPSHOT.json"
    checksums = snap / "checksums.sha256"
    pacman_conf = snap / "pacman.conf"
    for required in (manifest, checksums, pacman_conf):
        if os.path.islink(required) or not required.is_file():
            stop("SNAPSHOT_INCOMPLETE", f"snapshot incompleto: falta {required.name} regular")
    if sha256_file(manifest) != lock_info["manifest_sha256"]:
        stop("LOCK_MANIFEST_HASH_MISMATCH", "manifest_sha256 del lock no coincide con SHA-256 de ARCH-SNAPSHOT.json")
    if sha256_file(checksums) != lock_info["checksums_sha256"]:
        stop("LOCK_CHECKSUMS_HASH_MISMATCH", "checksums_sha256 del lock no coincide con SHA-256 de checksums.sha256")
    try:
        manifest_raw = manifest.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        stop("SNAPSHOT_MANIFEST", f"no se pudo leer ARCH-SNAPSHOT.json: {exc}")
    manifest_obj = strict_json(manifest_raw, "SNAPSHOT_MANIFEST", "ARCH-SNAPSHOT.json")
    if not isinstance(manifest_obj, dict):
        stop("SNAPSHOT_MANIFEST", "ARCH-SNAPSHOT.json debe ser objeto JSON")
    if manifest_obj.get("kind") != "zankouria.arch-snapshot":
        stop("SNAPSHOT_MANIFEST", "kind inesperado en ARCH-SNAPSHOT.json")
    if manifest_obj.get("arch_snapshot_id") != lock_info["arch_snapshot_id"]:
        stop("SNAPSHOT_ID_MISMATCH", "arch_snapshot_id de ARCH-SNAPSHOT.json no coincide con el lock")

    listed = parse_checksum_entries(checksums)
    if "ARCH-SNAPSHOT.json" not in listed:
        stop("CHECKSUMS_INCOMPLETE", "checksums.sha256 debe incluir ARCH-SNAPSHOT.json")
    actual = set()
    for dirpath, dirnames, filenames in os.walk(snap, followlinks=False):
        for name in list(dirnames) + list(filenames):
            candidate = os.path.join(dirpath, name)
            if os.path.islink(candidate):
                stop("SNAPSHOT_SYMLINK", f"snapshot contiene symlink rechazado: {os.path.relpath(candidate, snap)}")
        for filename in filenames:
            rel = os.path.relpath(os.path.join(dirpath, filename), snap).replace(os.sep, "/")
            actual.add(rel)
    allowed_unlisted = {"checksums.sha256", "checksums.sha256.sig"}
    missing = sorted(set(listed) - actual)
    if missing:
        stop("SNAPSHOT_INCOMPLETE", f"snapshot incompleto: faltan archivos listados en checksums.sha256: {missing[0]}")
    extra = sorted(actual - set(listed) - allowed_unlisted)
    if extra:
        stop("SNAPSHOT_EXTRA_FILE", f"snapshot contiene archivo extra no listado en checksums.sha256: {extra[0]}")
    for rel, expected in sorted(listed.items()):
        target = snap / rel
        if os.path.islink(target) or not target.is_file():
            stop("SNAPSHOT_SYMLINK", f"archivo listado no es regular: {rel}")
        if sha256_file(target) != expected:
            stop("CHECKSUM_MISMATCH", f"checksum SHA-256 no coincide: {rel}")
    require_pacman_validation(pacman_conf, snap, listed)
    return {
        "files": len(listed),
        "manifest_sha256": lock_info["manifest_sha256"],
        "checksums_sha256": lock_info["checksums_sha256"],
    }


# --- Contrato offline bundle v1.0 (snapshot + bundle de configuracion) ---

def require_closed_keys(value, required, optional_keys, missing_code, unknown_code, label):
    if not isinstance(value, dict):
        stop(missing_code, f"{label} debe ser objeto JSON")
    missing = sorted(set(required) - set(value))
    if missing:
        stop(missing_code, f"{label} incompleto: falta {missing[0]}")
    extra = sorted(set(value) - set(required) - set(optional_keys))
    if extra:
        stop(unknown_code, f"{label} contiene campo no admitido: {extra[0]}")


def require_hex64(value, code, label):
    if not isinstance(value, str) or not HEX64_RE.fullmatch(value):
        stop(code, f"{label} debe ser SHA-256 hexadecimal minuscula de 64 caracteres")
    return value


def require_nonempty_str(value, code, label, allow_spaces=False):
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        stop(code, f"{label} debe ser cadena no vacia")
    if any(ord(ch) < 32 for ch in value):
        stop(code, f"{label} contiene caracteres de control")
    if not allow_spaces and any(ch.isspace() for ch in value):
        stop(code, f"{label} no admite espacios")
    return value


def validate_bundle_rel_path(value, label, code="BUNDLE_LAYOUT"):
    if not isinstance(value, str) or not value or value.startswith("/") or "\\" in value:
        stop(code, f"{label} debe ser ruta relativa POSIX no vacia: {value!r}")
    if "\n" in value or "\r" in value or "\x00" in value:
        stop(code, f"{label} contiene caracteres de control")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        stop(code, f"{label} no es ruta relativa normalizada/segura: {value!r}")
    if posixpath.normpath(value) != value:
        stop(code, f"{label} no esta normalizada: {value!r}")
    return value


def bundle_path(root, rel, label, code="BUNDLE_LAYOUT"):
    validate_bundle_rel_path(rel, label, code)
    return Path(root) / rel


def walk_bundle_tree(root):
    files = set()
    root_path = Path(root)
    for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
        current = Path(dirpath)
        for name in list(dirnames) + list(filenames):
            candidate = current / name
            try:
                mode = candidate.lstat().st_mode
            except OSError as exc:
                stop("BUNDLE_MISSING", f"no se pudo inspeccionar el bundle: {exc}")
            if stat.S_ISLNK(mode):
                stop("BUNDLE_SYMLINK", f"bundle contiene symlink rechazado: {candidate.relative_to(root_path).as_posix()}")
        for filename in filenames:
            candidate = current / filename
            try:
                mode = candidate.lstat().st_mode
            except OSError as exc:
                stop("BUNDLE_MISSING", f"no se pudo inspeccionar el bundle: {exc}")
            rel = candidate.relative_to(root_path).as_posix()
            if not stat.S_ISREG(mode):
                stop("BUNDLE_LAYOUT", f"bundle contiene entrada no regular: {rel}")
            files.add(rel)
    return files


def validate_bundle_lock(lock_path, expected_id):
    if os.path.islink(lock_path):
        stop("LOCK_SYMLINK", "arch-snapshot.lock no puede ser symlink")
    path = Path(lock_path)
    if not path.is_file():
        stop("LOCK_MISSING", "arch-snapshot.lock no existe o no es archivo regular")
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        stop("LOCK_JSON", f"no se pudo leer arch-snapshot.lock como UTF-8: {exc}")
    reject_placeholders(raw, "LOCK_PLACEHOLDER", "arch-snapshot.lock")
    lock = strict_json(raw, "LOCK_JSON", "arch-snapshot.lock")
    if not isinstance(lock, dict):
        stop("LOCK_JSON", "arch-snapshot.lock debe ser un objeto JSON")
    forbidden = find_forbidden_fingerprint_keys(lock)
    if forbidden:
        stop("LOCK_FORBIDDEN_FIELD", f"arch-snapshot.lock contiene campo de huella/ancla prohibido: {forbidden[0]}")
    required = {
        "schema_version",
        "kind",
        "architecture",
        "arch_snapshot_id",
        "manifest_sha256",
        "checksums_sha256",
        "manifest_role",
        "trust_domain",
        "offline_bundle",
    }
    optional = {"snapshot_base_url", "anchor_descriptor_path"}
    require_closed_keys(lock, required, optional, "LOCK_MISSING_FIELD", "LOCK_UNKNOWN_FIELD", "arch-snapshot.lock")
    if lock["schema_version"] != "1.0":
        stop("LOCK_SCHEMA_VERSION", "lock.schema_version debe ser '1.0'")
    if lock["kind"] != "zankouria.arch-snapshot.lock":
        stop("LOCK_KIND", f"kind inesperado en lock: {lock['kind']!r}")
    if lock["architecture"] != "x86_64":
        stop("LOCK_ARCH", f"architecture debe ser x86_64: {lock['architecture']!r}")
    validate_snapshot_id(expected_id)
    if lock["arch_snapshot_id"] != expected_id:
        stop("LOCK_ID_MISMATCH", "arch_snapshot_id del lock no coincide con el input esperado")
    hashes = {}
    for field in ("manifest_sha256", "checksums_sha256"):
        value = lock[field]
        require_closed_keys(value, {"algorithm", "value"}, set(), "LOCK_HASH_FORMAT", "LOCK_HASH_FORMAT", f"lock.{field}")
        if value["algorithm"] != "sha256":
            stop("LOCK_HASH_FORMAT", f"{field}.algorithm debe ser sha256")
        hashes[field] = require_hex64(value["value"], "LOCK_HASH_FORMAT", f"lock.{field}.value")
    if lock["manifest_role"] != "release-manifest":
        stop("LOCK_ROLE", f"manifest_role debe ser release-manifest: {lock['manifest_role']!r}")
    domain = lock["trust_domain"]
    if not isinstance(domain, str) or not DOMAIN_RE.fullmatch(domain) or domain not in LOCK_TRUST_DOMAINS:
        stop("LOCK_DOMAIN_INVALID", f"trust_domain del lock invalido: {domain!r} (solo zankouria-test|zankouria-production)")
    offline = lock["offline_bundle"]
    require_closed_keys(
        offline,
        {"available", "includes_package_files", "bundle_sha256"},
        set(),
        "LOCK_MISSING_FIELD",
        "LOCK_UNKNOWN_FIELD",
        "lock.offline_bundle",
    )
    if not isinstance(offline["available"], bool) or not isinstance(offline["includes_package_files"], bool):
        stop("LOCK_HASH_FORMAT", "lock.offline_bundle.available/includes_package_files deben ser booleanos")
    if offline["available"] is False:
        if offline["includes_package_files"] is not False:
            stop("LOCK_HASH_FORMAT", "offline_bundle.includes_package_files=true exige available=true")
        if offline["bundle_sha256"] is not None:
            stop("LOCK_HASH_FORMAT", "offline_bundle.available=false exige bundle_sha256=null")
    else:
        require_hex64(offline["bundle_sha256"], "LOCK_HASH_FORMAT", "lock.offline_bundle.bundle_sha256")
    if "anchor_descriptor_path" in lock and lock["anchor_descriptor_path"] != ANCHOR_DESCRIPTOR_PATH:
        stop("LOCK_ANCHOR_REF", f"anchor_descriptor_path debe ser {ANCHOR_DESCRIPTOR_PATH}")
    base_url = lock.get("snapshot_base_url")
    if base_url is not None:
        if not isinstance(base_url, str) or not base_url.strip() or any(ch.isspace() or ord(ch) < 32 for ch in base_url) or PACMAN_PLACEHOLDER_RE.search(base_url):
            stop("LOCK_BASE_URL", "snapshot_base_url del lock debe ser cadena no vacia sin placeholders")
    return {
        "arch_snapshot_id": expected_id,
        "manifest_sha256": hashes["manifest_sha256"],
        "checksums_sha256": hashes["checksums_sha256"],
        "trust_domain": domain,
        "lock_sha256": sha256_file(path),
        "includes_package_files": offline["includes_package_files"],
        "snapshot_base_url": base_url,
    }


def validate_bundle_manifest(manifest_path, root, expected_id):
    if os.path.islink(manifest_path):
        stop("BUNDLE_SYMLINK", "OFFLINE-BUNDLE.json no puede ser symlink")
    path = Path(manifest_path)
    if not path.is_file():
        stop("BUNDLE_MISSING", "OFFLINE-BUNDLE.json no existe o no es archivo regular")
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        stop("BUNDLE_JSON", f"no se pudo leer OFFLINE-BUNDLE.json como UTF-8: {exc}")
    reject_placeholders(raw, "BUNDLE_PLACEHOLDER", "OFFLINE-BUNDLE.json")
    bundle = strict_json(raw, "BUNDLE_JSON", "OFFLINE-BUNDLE.json")
    if not isinstance(bundle, dict):
        stop("BUNDLE_JSON", "OFFLINE-BUNDLE.json debe ser un objeto JSON")
    forbidden = find_forbidden_fingerprint_keys(bundle)
    if forbidden:
        stop("BUNDLE_UNKNOWN_FIELD", f"OFFLINE-BUNDLE.json contiene campo de huella prohibido: {forbidden[0]}")
    require_closed_keys(bundle, BUNDLE_KEYS, set(), "BUNDLE_MISSING_FIELD", "BUNDLE_UNKNOWN_FIELD", "OFFLINE-BUNDLE.json")
    if bundle["schema_version"] != "1.0":
        stop("BUNDLE_SCHEMA_VERSION", "bundle.schema_version debe ser '1.0'")
    if bundle["kind"] != "zankouria.offline-snapshot-bundle":
        stop("BUNDLE_KIND", f"bundle.kind inesperado: {bundle['kind']!r}")
    validate_snapshot_id(bundle["arch_snapshot_id"])
    if bundle["arch_snapshot_id"] != expected_id:
        stop("BUNDLE_ID_MISMATCH", "arch_snapshot_id del bundle no coincide con el esperado")
    domain = bundle["trust_domain"]
    if not isinstance(domain, str) or not DOMAIN_RE.fullmatch(domain) or domain not in LOCK_TRUST_DOMAINS:
        stop("BUNDLE_DOMAIN_INVALID", f"trust_domain del bundle invalido: {domain!r}")
    lock_obj = bundle["lock"]
    require_closed_keys(lock_obj, {"path", "sha256"}, set(), "BUNDLE_MISSING_FIELD", "BUNDLE_UNKNOWN_FIELD", "bundle.lock")
    validate_bundle_rel_path(lock_obj["path"], "bundle.lock.path")
    if lock_obj["path"] != "arch-snapshot.lock":
        stop("BUNDLE_LAYOUT", "bundle.lock.path debe ser arch-snapshot.lock")
    require_hex64(lock_obj["sha256"], "BUNDLE_CHECKSUM_MISMATCH", "bundle.lock.sha256")
    snapshot = bundle["snapshot"]
    require_closed_keys(snapshot, BUNDLE_SNAPSHOT_KEYS, set(), "BUNDLE_MISSING_FIELD", "BUNDLE_UNKNOWN_FIELD", "bundle.snapshot")
    if snapshot["directory"] != "snapshot":
        stop("BUNDLE_LAYOUT", "bundle.snapshot.directory debe ser 'snapshot'")
    for field, expected_path in (
        ("manifest", "snapshot/ARCH-SNAPSHOT.json"),
        ("checksums", "snapshot/checksums.sha256"),
    ):
        obj = snapshot[field]
        require_closed_keys(obj, {"path", "sha256"}, set(), "BUNDLE_MISSING_FIELD", "BUNDLE_UNKNOWN_FIELD", f"bundle.snapshot.{field}")
        validate_bundle_rel_path(obj["path"], f"bundle.snapshot.{field}.path")
        if obj["path"] != expected_path:
            stop("BUNDLE_LAYOUT", f"bundle.snapshot.{field}.path debe ser {expected_path}")
        require_hex64(obj["sha256"], "BUNDLE_CHECKSUM_MISMATCH", f"bundle.snapshot.{field}.sha256")
    repositories = snapshot["repositories"]
    if not isinstance(repositories, list) or not repositories:
        stop("BUNDLE_INCOMPLETE", "bundle.snapshot.repositories debe ser lista no vacia")
    repos_by_name = {}
    for index, repo in enumerate(repositories):
        label = f"bundle.snapshot.repositories[{index}]"
        require_closed_keys(repo, BUNDLE_REPO_KEYS, set(), "BUNDLE_MISSING_FIELD", "BUNDLE_UNKNOWN_FIELD", label)
        name = require_nonempty_str(repo["name"], "BUNDLE_LAYOUT", f"{label}.name")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name) or name not in BUNDLE_ALLOWED_REPOS:
            stop("BUNDLE_LAYOUT", f"{label}.name no permitido: {name!r}")
        if name in repos_by_name:
            stop("BUNDLE_DUPLICATE", f"repositorio duplicado en bundle: {name}")
        expected_db = f"snapshot/repos/{name}/os/x86_64/{name}.db"
        validate_bundle_rel_path(repo["db_path"], f"{label}.db_path")
        if repo["db_path"] != expected_db:
            stop("BUNDLE_LAYOUT", f"{label}.db_path debe ser {expected_db}")
        require_hex64(repo["db_sha256"], "BUNDLE_CHECKSUM_MISMATCH", f"{label}.db_sha256")
        repos_by_name[name] = {"db_path": repo["db_path"], "db_sha256": repo["db_sha256"]}
    if not {"core", "extra"}.issubset(repos_by_name):
        stop("BUNDLE_INCOMPLETE", "bundle.snapshot.repositories debe incluir core y extra")
    config = bundle["config"]
    require_closed_keys(config, BUNDLE_CONFIG_KEYS, set(), "BUNDLE_MISSING_FIELD", "BUNDLE_UNKNOWN_FIELD", "bundle.config")
    if config["directory"] != "config":
        stop("BUNDLE_LAYOUT", "bundle.config.directory debe ser 'config'")
    files = config["files"]
    if not isinstance(files, list) or not files:
        stop("BUNDLE_INCOMPLETE", "bundle.config.files debe ser lista no vacia")
    config_by_role = {}
    seen_paths = set()
    for index, entry in enumerate(files):
        label = f"bundle.config.files[{index}]"
        require_closed_keys(entry, BUNDLE_CONFIG_FILE_KEYS, set(), "BUNDLE_MISSING_FIELD", "BUNDLE_UNKNOWN_FIELD", label)
        role = require_nonempty_str(entry["role"], "BUNDLE_LAYOUT", f"{label}.role")
        if role not in BUNDLE_CONFIG_PATHS:
            stop("BUNDLE_LAYOUT", f"{label}.role no permitido: {role!r}")
        if role in config_by_role:
            stop("BUNDLE_DUPLICATE", f"rol de config duplicado: {role}")
        validate_bundle_rel_path(entry["path"], f"{label}.path", "CONFIG_MISSING")
        if entry["path"] != BUNDLE_CONFIG_PATHS[role]:
            stop("BUNDLE_LAYOUT", f"{label}.path para {role} debe ser {BUNDLE_CONFIG_PATHS[role]}")
        if entry["path"] in seen_paths:
            stop("BUNDLE_DUPLICATE", f"ruta de config duplicada: {entry['path']}")
        require_hex64(entry["sha256"], "CONFIG_CHECKSUM_MISMATCH", f"{label}.sha256")
        seen_paths.add(entry["path"])
        config_by_role[role] = {"path": entry["path"], "sha256": entry["sha256"]}
    for role in BUNDLE_REQUIRED_CONFIG_ROLES:
        if role not in config_by_role:
            stop("BUNDLE_INCOMPLETE", f"falta archivo de configuracion obligatorio: {role}")
    report = bundle["verification_report"]
    require_closed_keys(report, BUNDLE_VERIFICATION_REPORT_KEYS, set(), "BUNDLE_MISSING_FIELD", "BUNDLE_UNKNOWN_FIELD", "bundle.verification_report")
    if not isinstance(report["used"], bool):
        stop("BUNDLE_CONTRADICTION", "verification_report.used debe ser booleano")
    report_role = config_by_role.get("verification-report")
    if report["used"]:
        if report["path"] != BUNDLE_CONFIG_PATHS["verification-report"]:
            stop("BUNDLE_LAYOUT", "verification_report.path debe ser config/verification.json cuando used=true")
        require_hex64(report["sha256"], "CONFIG_CHECKSUM_MISMATCH", "verification_report.sha256")
        if report_role is None or report_role["path"] != report["path"] or report_role["sha256"] != report["sha256"]:
            stop("BUNDLE_CONTRADICTION", "verification_report usado no coincide con config.files[verification-report]")
    else:
        if report["path"] is not None or report["sha256"] is not None:
            stop("BUNDLE_CONTRADICTION", "verification_report.used=false exige path=null y sha256=null")
        if report_role is not None:
            stop("BUNDLE_CONTRADICTION", "verification_report.used=false no admite rol verification-report")
    provenance = bundle["provenance"]
    require_closed_keys(provenance, BUNDLE_PROVENANCE_KEYS, set(), "BUNDLE_MISSING_FIELD", "BUNDLE_UNKNOWN_FIELD", "bundle.provenance")
    require_nonempty_str(provenance["source_kind"], "BUNDLE_CONTRADICTION", "provenance.source_kind")
    require_nonempty_str(provenance["generator"], "BUNDLE_CONTRADICTION", "provenance.generator", allow_spaces=True)
    try:
        parse_report_generated_at(provenance["captured_at_utc"])
    except Stop as exc:
        stop("BUNDLE_CONTRADICTION", f"provenance.captured_at_utc invalido: {exc.message}")
    try:
        parse_report_generated_at(provenance["generated_at_utc"])
    except Stop as exc:
        stop("BUNDLE_CONTRADICTION", f"provenance.generated_at_utc invalido: {exc.message}")
    base_url = provenance["snapshot_base_url"]
    if not isinstance(base_url, str) or not base_url.strip() or any(ch.isspace() or ord(ch) < 32 for ch in base_url) or PACMAN_PLACEHOLDER_RE.search(base_url):
        stop("BUNDLE_CONTRADICTION", "provenance.snapshot_base_url debe ser cadena no vacia sin placeholders")
    return bundle


def validate_bundle_snapshot(bundle, root, lock_info):
    root_path = Path(root)
    snap = root_path / "snapshot"
    if os.path.islink(snap) or not snap.is_dir():
        stop("SNAPSHOT_MISSING", "snapshot/ del bundle no existe o no es directorio regular")
    manifest_path = snap / "ARCH-SNAPSHOT.json"
    checksums_path = snap / "checksums.sha256"
    for required in (manifest_path, checksums_path):
        if os.path.islink(required) or not required.is_file():
            stop("SNAPSHOT_INCOMPLETE", f"snapshot incompleto: falta {required.name} regular")
    actual_manifest_sha = sha256_file(manifest_path)
    actual_checksums_sha = sha256_file(checksums_path)
    if actual_manifest_sha != lock_info["manifest_sha256"]:
        stop("LOCK_MANIFEST_HASH_MISMATCH", "manifest_sha256 del lock no coincide con ARCH-SNAPSHOT.json del snapshot")
    if actual_manifest_sha != bundle["snapshot"]["manifest"]["sha256"]:
        stop("BUNDLE_CONTRADICTION", "snapshot.manifest.sha256 del bundle no coincide con ARCH-SNAPSHOT.json")
    if actual_checksums_sha != lock_info["checksums_sha256"]:
        stop("LOCK_CHECKSUMS_HASH_MISMATCH", "checksums_sha256 del lock no coincide con checksums.sha256 del snapshot")
    if actual_checksums_sha != bundle["snapshot"]["checksums"]["sha256"]:
        stop("BUNDLE_CONTRADICTION", "snapshot.checksums.sha256 del bundle no coincide con checksums.sha256")
    try:
        manifest_raw = manifest_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        stop("SNAPSHOT_MANIFEST", f"no se pudo leer ARCH-SNAPSHOT.json: {exc}")
    manifest_obj = strict_json(manifest_raw, "SNAPSHOT_MANIFEST", "ARCH-SNAPSHOT.json")
    if not isinstance(manifest_obj, dict):
        stop("SNAPSHOT_MANIFEST", "ARCH-SNAPSHOT.json debe ser objeto JSON")
    if manifest_obj.get("kind") != "zankouria.arch-snapshot":
        stop("SNAPSHOT_MANIFEST", "kind inesperado en ARCH-SNAPSHOT.json")
    if manifest_obj.get("schema_version") != "1.0":
        stop("SNAPSHOT_MANIFEST", "schema_version inesperado en ARCH-SNAPSHOT.json")
    if manifest_obj.get("architecture") != "x86_64":
        stop("SNAPSHOT_MANIFEST", "architecture debe ser x86_64 en ARCH-SNAPSHOT.json")
    if manifest_obj.get("arch_snapshot_id") != lock_info["arch_snapshot_id"]:
        stop("SNAPSHOT_ID_MISMATCH", "arch_snapshot_id de ARCH-SNAPSHOT.json no coincide con el lock")
    captured = manifest_obj.get("captured_at_utc")
    try:
        parse_report_generated_at(captured)
    except Stop:
        stop("SNAPSHOT_MANIFEST", "captured_at_utc ausente o invalido en ARCH-SNAPSHOT.json")
    if captured != bundle["provenance"]["captured_at_utc"]:
        stop("BUNDLE_CONTRADICTION", "provenance.captured_at_utc no coincide con ARCH-SNAPSHOT.json")
    source = manifest_obj.get("source")
    if isinstance(source, dict) and "kind" in source and source["kind"] != bundle["provenance"]["source_kind"]:
        stop("BUNDLE_CONTRADICTION", "provenance.source_kind no coincide con ARCH-SNAPSHOT.json")
    if manifest_obj.get("trust_domain") is not None and manifest_obj.get("trust_domain") != lock_info["trust_domain"]:
        stop("BUNDLE_CONTRADICTION", "trust_domain de ARCH-SNAPSHOT.json no coincide con el lock")

    raw_repos = manifest_obj.get("repositories")
    if not isinstance(raw_repos, list) or not raw_repos:
        stop("SNAPSHOT_MANIFEST", "ARCH-SNAPSHOT.json sin repositories")
    manifest_repos = {}
    for index, entry in enumerate(raw_repos):
        if not isinstance(entry, dict):
            stop("SNAPSHOT_MANIFEST", f"repositories[{index}] debe ser objeto")
        name = entry.get("name")
        if not isinstance(name, str) or name not in BUNDLE_ALLOWED_REPOS:
            stop("SNAPSHOT_MANIFEST", f"repositorio no permitido en manifiesto: {name!r}")
        if name in manifest_repos:
            stop("BUNDLE_DUPLICATE", f"repositorio duplicado en ARCH-SNAPSHOT.json: {name}")
        db_filename = entry.get("db_filename")
        if db_filename != f"{name}.db":
            stop("SNAPSHOT_MANIFEST", f"db_filename inesperado en {name}: {db_filename!r}")
        db_sha = require_hex64(entry.get("db_sha256"), "SNAPSHOT_MANIFEST", f"repositories[{name}].db_sha256")
        manifest_repos[name] = db_sha
    if not {"core", "extra"}.issubset(manifest_repos):
        stop("SNAPSHOT_MANIFEST", "ARCH-SNAPSHOT.json debe declarar core y extra")
    bundle_repos = {item["name"]: item["db_sha256"] for item in bundle["snapshot"]["repositories"]}
    if set(manifest_repos) != set(bundle_repos):
        stop("BUNDLE_CONTRADICTION", "repositorios de ARCH-SNAPSHOT.json no coinciden con los del bundle")
    for name, digest in manifest_repos.items():
        if bundle_repos[name] != digest:
            stop("BUNDLE_CONTRADICTION", f"db_sha256 de {name} no coincide entre manifiesto y bundle")

    keyring = manifest_obj.get("keyring")
    if not isinstance(keyring, dict):
        stop("SNAPSHOT_MANIFEST", "ARCH-SNAPSHOT.json sin objeto keyring")
    if keyring.get("package") != "archlinux-keyring":
        stop("SNAPSHOT_MANIFEST", "keyring.package debe ser archlinux-keyring")
    keyring_version = require_nonempty_str(keyring.get("version"), "SNAPSHOT_MANIFEST", "keyring.version")
    keyring_dir = validate_bundle_rel_path(keyring.get("extracted_directory"), "keyring.extracted_directory", "SNAPSHOT_MANIFEST")
    raw_keyring_files = keyring.get("extracted_files")
    if not isinstance(raw_keyring_files, list) or len(raw_keyring_files) != 3:
        stop("SNAPSHOT_MANIFEST", "keyring.extracted_files debe listar exactamente 3 archivos")
    keyring_files = {}
    for item in raw_keyring_files:
        if not isinstance(item, dict):
            stop("SNAPSHOT_MANIFEST", "keyring.extracted_files[] debe ser objeto")
        name = item.get("path")
        if name not in KEYRING_FILES or name in keyring_files:
            stop("SNAPSHOT_MANIFEST", f"archivo de keyring inesperado/duplicado: {name!r}")
        digest = require_hex64(item.get("sha256"), "SNAPSHOT_MANIFEST", f"keyring {name} sha256")
        size = item.get("size_bytes")
        if type(size) is not int or size <= 0:
            stop("SNAPSHOT_MANIFEST", f"keyring {name} size_bytes invalido")
        keyring_files[name] = {"sha256": digest, "size_bytes": size, "rel": f"{keyring_dir}/{name}"}
    if set(keyring_files) != KEYRING_FILES:
        stop("SNAPSHOT_MANIFEST", "keyring.extracted_files incompleto")

    packages = manifest_obj.get("packages")
    if not isinstance(packages, list):
        stop("SNAPSHOT_MANIFEST", "ARCH-SNAPSHOT.json sin lista packages")
    if lock_info["includes_package_files"] and not packages:
        stop("SNAPSHOT_INCOMPLETE", "lock declara includes_package_files=true pero manifest.packages esta vacio")
    if not packages:
        stop("SNAPSHOT_INCOMPLETE", "bundle offline requiere al menos un paquete declarado en manifest.packages")
    package_paths = []
    seen_pkg_paths = set()
    for index, pkg in enumerate(packages):
        if not isinstance(pkg, dict):
            stop("SNAPSHOT_MANIFEST", f"packages[{index}] debe ser objeto")
        repo = pkg.get("repo")
        if repo not in manifest_repos:
            stop("SNAPSHOT_MANIFEST", f"packages[{index}].repo no declarado: {repo!r}")
        require_nonempty_str(pkg.get("name"), "SNAPSHOT_MANIFEST", f"packages[{index}].name")
        require_nonempty_str(pkg.get("version"), "SNAPSHOT_MANIFEST", f"packages[{index}].version")
        arch = pkg.get("arch")
        if arch not in ("x86_64", "any"):
            stop("SNAPSHOT_MANIFEST", f"packages[{index}].arch invalido: {arch!r}")
        filename = pkg.get("filename")
        if not isinstance(filename, str) or not filename or "/" in filename or "\\" in filename or filename in {".", ".."} or not filename.endswith(".pkg.tar.zst"):
            stop("SNAPSHOT_MANIFEST", f"packages[{index}].filename invalido: {filename!r}")
        pkg_sha = require_hex64(pkg.get("sha256"), "SNAPSHOT_MANIFEST", f"packages[{index}].sha256")
        signature = pkg.get("signature")
        if not isinstance(signature, dict):
            stop("SNAPSHOT_MANIFEST", f"packages[{index}].signature requerido para .sig")
        if signature.get("filename") != filename + ".sig":
            stop("SNAPSHOT_MANIFEST", f"packages[{index}].signature.filename debe ser {filename}.sig")
        sig_sha = require_hex64(signature.get("sha256"), "SNAPSHOT_MANIFEST", f"packages[{index}].signature.sha256")
        base_rel = f"repos/{repo}/os/x86_64/{filename}"
        if base_rel in seen_pkg_paths:
            stop("BUNDLE_DUPLICATE", f"paquete duplicado: {base_rel}")
        seen_pkg_paths.add(base_rel)
        package_paths.append((base_rel, pkg_sha))
        package_paths.append((base_rel + ".sig", sig_sha))

    listed = parse_checksum_entries(checksums_path)
    if not listed:
        stop("CHECKSUMS_FORMAT", "checksums.sha256 esta vacio")
    expected = {"ARCH-SNAPSHOT.json"}
    for name in manifest_repos:
        expected.add(f"repos/{name}/os/x86_64/{name}.db")
    for info in keyring_files.values():
        expected.add(info["rel"])
    for rel, _ in package_paths:
        expected.add(rel)
    missing_expected = sorted(expected - set(listed))
    if missing_expected:
        stop("SNAPSHOT_INCOMPLETE", f"checksums.sha256 no declara archivo esperado del manifiesto: {missing_expected[0]}")
    extra_listed = sorted(set(listed) - expected)
    if extra_listed:
        stop("SNAPSHOT_EXTRA_FILE", f"checksums.sha256 declara archivo no derivado del manifiesto: {extra_listed[0]}")
    if "pacman.conf" in listed:
        stop("BUNDLE_CONTRADICTION", "pacman.conf pertenece a config/ y no puede listarse en checksums.sha256 del snapshot")
    for name, entry in manifest_repos.items():
        rel = f"repos/{name}/os/x86_64/{name}.db"
        if listed[rel] != entry:
            stop("CHECKSUM_MISMATCH", f"checksum de DB no coincide con manifiesto: {rel}")
    for name, info in keyring_files.items():
        if listed[info["rel"]] != info["sha256"]:
            stop("CHECKSUM_MISMATCH", f"checksum de keyring no coincide con manifiesto: {info['rel']}")
    for rel, digest in package_paths:
        if listed[rel] != digest:
            stop("CHECKSUM_MISMATCH", f"checksum de paquete/.sig no coincide con manifiesto: {rel}")

    actual = set()
    for dirpath, dirnames, filenames in os.walk(snap, followlinks=False):
        for name in list(dirnames) + list(filenames):
            candidate = Path(dirpath) / name
            if candidate.is_symlink():
                stop("SNAPSHOT_SYMLINK", f"snapshot contiene symlink rechazado: {candidate.relative_to(snap).as_posix()}")
        for filename in filenames:
            candidate = Path(dirpath) / filename
            rel = candidate.relative_to(snap).as_posix()
            try:
                mode = candidate.lstat().st_mode
            except OSError as exc:
                stop("SNAPSHOT_INCOMPLETE", f"no se pudo inspeccionar {rel}: {exc}")
            if not stat.S_ISREG(mode):
                stop("SNAPSHOT_INCOMPLETE", f"entrada no regular en snapshot: {rel}")
            actual.add(rel)
    if "pacman.conf" in actual:
        stop("BUNDLE_CONTRADICTION", "pacman.conf pertenece a config/ y no puede estar dentro de snapshot/")
    allowed = set(listed) | {"checksums.sha256"}
    missing = sorted(set(listed) - actual)
    if missing:
        stop("SNAPSHOT_INCOMPLETE", f"snapshot incompleto: faltan archivos listados en checksums.sha256: {missing[0]}")
    extra = sorted(actual - allowed)
    if extra:
        stop("SNAPSHOT_EXTRA_FILE", f"snapshot contiene archivo extra no listado en checksums.sha256: {extra[0]}")
    for rel, expected_digest in sorted(listed.items()):
        target = snap / rel
        if target.is_symlink() or not target.is_file():
            stop("SNAPSHOT_SYMLINK", f"archivo listado no es regular: {rel}")
        if sha256_file(target) != expected_digest:
            stop("CHECKSUM_MISMATCH", f"checksum SHA-256 no coincide: {rel}")
    return {
        "snapshot_dir": snap,
        "manifest": manifest_obj,
        "checksums": listed,
        "actual_files": actual,
        "repos": manifest_repos,
        "keyring": {
            "version": keyring_version,
            "extracted_directory": keyring_dir,
            "files": keyring_files,
        },
        "package_count": len(packages),
    }


def validate_mirrorlist_conf(path, repo_names, snapshot_dir, checksum_entries):
    if os.path.islink(path) or not Path(path).is_file():
        stop("CONFIG_MISSING", "falta config/mirrorlist.conf regular")
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        stop("CONFIG_MIRRORLIST", f"no se pudo leer mirrorlist.conf: {exc}")
    if raw.startswith(b"\xef\xbb\xbf"):
        stop("CONFIG_MIRRORLIST", "mirrorlist.conf: BOM UTF-8 no permitido")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        stop("CONFIG_MIRRORLIST", f"mirrorlist.conf no es UTF-8 valido: {exc}")
    if "\x00" in text:
        stop("CONFIG_MIRRORLIST", "mirrorlist.conf contiene NUL")
    active = []
    seen = set()
    line_re = re.compile(r"^Server\s*=\s*file:///arch-snapshot/repos/([a-z0-9][a-z0-9._-]*)/os/x86_64$")
    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if pacman_has_placeholder(line):
            stop("CONFIG_MIRRORLIST", f"mirrorlist.conf: placeholder en linea {lineno}")
        match = line_re.fullmatch(line)
        if not match:
            stop("CONFIG_MIRRORLIST", f"mirrorlist.conf: linea no permitida en {lineno}: {line[:120]}")
        repo = match.group(1)
        if repo in seen:
            stop("CONFIG_MIRRORLIST", f"mirrorlist.conf: servidor duplicado para [{repo}]")
        if repo not in repo_names:
            stop("CONFIG_MIRRORLIST", f"mirrorlist.conf: repo [{repo}] no declarado en pacman.conf")
        db_rel = f"repos/{repo}/os/x86_64/{repo}.db"
        db_path = Path(snapshot_dir) / db_rel
        if db_rel not in checksum_entries or os.path.islink(db_path) or not db_path.is_file():
            stop("CONFIG_MIRRORLIST", f"mirrorlist.conf: DB de [{repo}] ausente en snapshot/checksums")
        seen.add(repo)
        active.append(repo)
    if not active:
        stop("CONFIG_MIRRORLIST", "mirrorlist.conf debe declarar al menos un Server local del snapshot")
    if set(seen) != set(repo_names):
        stop("CONFIG_MIRRORLIST", "mirrorlist.conf no cubre exactamente los repos de pacman.conf")
    return {"repos": sorted(seen)}


def validate_keyring_config(path, snapshot_info, snapshot_dir, checksum_entries, pacman_gpgdir):
    if os.path.islink(path) or not Path(path).is_file():
        stop("CONFIG_MISSING", "falta config/keyring.conf regular")
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        stop("CONFIG_JSON", f"no se pudo leer keyring.conf como UTF-8: {exc}")
    reject_placeholders(raw, "CONFIG_JSON", "keyring.conf")
    cfg = strict_json(raw, "CONFIG_JSON", "keyring.conf")
    if not isinstance(cfg, dict):
        stop("CONFIG_JSON", "keyring.conf debe ser objeto JSON")
    require_closed_keys(cfg, KEYRING_CONFIG_KEYS, set(), "CONFIG_MISSING_FIELD", "CONFIG_UNKNOWN_FIELD", "keyring.conf")
    if cfg["schema_version"] != "1.0":
        stop("CONFIG_KEYRING", "keyring.conf schema_version debe ser '1.0'")
    if cfg["kind"] != "zankouria.offline-keyring-config":
        stop("CONFIG_KEYRING", "keyring.conf kind inesperado")
    if cfg["package"] != "archlinux-keyring":
        stop("CONFIG_KEYRING", "keyring.conf package debe ser archlinux-keyring")
    policy = cfg["policy"]
    if policy != "pinned-snapshot-keyring":
        stop("CONFIG_KEYRING", f"keyring.conf policy no permitida: {policy!r}")
    manifest_keyring = snapshot_info["keyring"]
    if cfg["version"] != manifest_keyring["version"]:
        stop("CONFIG_KEYRING", "keyring.conf version no coincide con ARCH-SNAPSHOT.json")
    if cfg["extracted_directory"] != manifest_keyring["extracted_directory"]:
        stop("CONFIG_KEYRING", "keyring.conf extracted_directory no coincide con ARCH-SNAPSHOT.json")
    gpgdir = cfg["gpgdir"]
    if not isinstance(gpgdir, str):
        stop("CONFIG_KEYRING", "keyring.conf gpgdir debe ser ruta absoluta")
    try:
        validate_pacman_path("keyring.gpgdir", gpgdir)
    except Stop as exc:
        stop("CONFIG_KEYRING", f"keyring.conf gpgdir invalido: {exc.message}")
    if gpgdir != pacman_gpgdir:
        stop("CONFIG_KEYRING", "keyring.conf gpgdir no coincide con GPGDir de pacman.conf")
    files = cfg["files"]
    if not isinstance(files, list) or len(files) != 3:
        stop("CONFIG_KEYRING", "keyring.conf files debe listar exactamente 3 archivos")
    configured = {}
    for item in files:
        require_closed_keys(item, KEYRING_FILE_KEYS, set(), "CONFIG_MISSING_FIELD", "CONFIG_UNKNOWN_FIELD", "keyring.conf.files[]")
        name = item["name"]
        if name not in KEYRING_FILES or name in configured:
            stop("CONFIG_KEYRING", f"keyring.conf archivo inesperado/duplicado: {name!r}")
        digest = require_hex64(item["sha256"], "CONFIG_KEYRING", f"keyring.conf {name}.sha256")
        size = item["size_bytes"]
        if type(size) is not int or size <= 0:
            stop("CONFIG_KEYRING", f"keyring.conf {name}.size_bytes invalido")
        configured[name] = {"sha256": digest, "size_bytes": size}
    if set(configured) != KEYRING_FILES:
        stop("CONFIG_KEYRING", "keyring.conf files incompleto")
    for name, expected in manifest_keyring["files"].items():
        got = configured[name]
        if got["sha256"] != expected["sha256"] or got["size_bytes"] != expected["size_bytes"]:
            stop("CONFIG_KEYRING", f"keyring.conf {name} no coincide con ARCH-SNAPSHOT.json")
        rel = expected["rel"]
        if checksum_entries.get(rel) != expected["sha256"]:
            stop("CONFIG_KEYRING", f"keyring {rel} no esta fijado en checksums.sha256 con el hash esperado")
        full = Path(snapshot_dir) / rel
        if os.path.islink(full) or not full.is_file():
            stop("CONFIG_KEYRING", f"falta archivo de keyring regular en snapshot: {rel}")
        if full.stat().st_size != expected["size_bytes"]:
            stop("CONFIG_KEYRING", f"tamano de keyring no coincide: {rel}")
    return {"gpgdir": gpgdir, "files": len(configured)}


def validate_previous_verification_report(report, expected_snapshot_id, expected_lock_sha256):
    require_exact_keys(report, REPORT_KEYS, "VERIFIER_REPORT_SCHEMA", "reporte de verificacion previa")
    if type(report["schema_version"]) is not int or report["schema_version"] != 1:
        stop("VERIFIER_REPORT_SCHEMA_VERSION", "schema_version del reporte previo debe ser el entero 1")
    if report["result"] != "pass":
        stop("VERIFIER_REPORT_RESULT_FAIL", "reporte previo con result distinto de pass no acreditable")
    if report["scope"] != REPORT_SCOPE:
        stop("VERIFIER_REPORT_SCOPE", "scope del reporte previo debe ser experimental")
    if report["trust_domain"] != REPORT_TRUST_DOMAIN:
        stop("VERIFIER_REPORT_DOMAIN", "trust_domain del reporte previo debe ser upstream-arch")
    if report["snapshot_id"] != expected_snapshot_id:
        stop("VERIFIER_REPORT_ID", "snapshot_id del reporte previo no coincide")
    lock_sha = report["lock_sha256"]
    if not isinstance(lock_sha, str) or not HEX64_RE.fullmatch(lock_sha) or lock_sha != expected_lock_sha256:
        stop("VERIFIER_REPORT_LOCK_HASH", "lock_sha256 del reporte previo no coincide con el lock real")
    parse_report_generated_at(report["generated_at"])
    if report["release_ready"] is not False:
        stop("VERIFIER_REPORT_RELEASE_READY", "release_ready del reporte previo debe ser false")
    if report["blockers"] != REPORT_BLOCKERS:
        stop("VERIFIER_REPORT_BLOCKERS", "blockers del reporte previo debe ser exactamente [ZK-030, ZK-007]")
    verification = report["verification"]
    require_exact_keys(verification, REPORT_VERIFICATION_KEYS, "VERIFIER_REPORT_SCHEMA", "verification")
    if verification["performed"] is not True:
        stop("VERIFIER_REPORT_PERFORMED", "verification.performed del reporte previo debe ser true")
    verifier = verification["verifier"]
    require_exact_keys(verifier, REPORT_VERIFIER_KEYS, "VERIFIER_REPORT_SCHEMA", "verification.verifier")
    if verifier["name"] != REPORT_VERIFIER_NAME:
        stop("VERIFIER_REPORT_VERIFIER", "verification.verifier.name inesperado en reporte previo")
    require_nonempty_str(verifier["version"], "VERIFIER_REPORT_VERIFIER", "reporte previo verification.verifier.version", allow_spaces=True)
    require_hex64(verifier["sha256"], "VERIFIER_REPORT_VERIFIER", "reporte previo verification.verifier.sha256")
    checks = verification["checks"]
    require_exact_keys(checks, REPORT_CHECKS_KEYS, "VERIFIER_REPORT_SCHEMA", "verification.checks")
    for name in sorted(REPORT_CHECKS_KEYS):
        if checks[name] is not True:
            stop("VERIFIER_REPORT_CHECKS", f"verification.checks.{name} del reporte previo debe ser true")
    return {"generated_at": report["generated_at"], "verifier_version": verifier["version"]}


def validate_offline_bundle_hashes(bundle_dir, expected_snapshot_id, expected_trust_domain):
    root = Path(bundle_dir)
    if os.path.islink(bundle_dir):
        stop("BUNDLE_SYMLINK", "bundle-dir no puede ser symlink")
    if not root.is_dir():
        stop("BUNDLE_MISSING", "bundle-dir no existe o no es directorio")
    manifest_path = root / "OFFLINE-BUNDLE.json"
    bundle = validate_bundle_manifest(manifest_path, root, expected_snapshot_id)
    bundle_sha256 = sha256_file(manifest_path)
    lock_path = bundle_path(root, bundle["lock"]["path"], "bundle.lock.path")
    if os.path.islink(lock_path) or not lock_path.is_file():
        stop("LOCK_MISSING", "arch-snapshot.lock no existe o no es archivo regular")
    if sha256_file(lock_path) != bundle["lock"]["sha256"]:
        stop("LOCK_BUNDLE_HASH_MISMATCH", "sha256 de bundle.lock no coincide con arch-snapshot.lock")
    lock_info = validate_bundle_lock(lock_path, expected_snapshot_id)
    if lock_info["trust_domain"] != expected_trust_domain:
        stop("DOMAIN_MISMATCH", "trust_domain del lock no coincide con el esperado")
    if bundle["trust_domain"] != lock_info["trust_domain"]:
        stop("BUNDLE_DOMAIN_MISMATCH", "trust_domain del bundle no coincide con el lock")
    if lock_info["snapshot_base_url"] is not None and bundle["provenance"]["snapshot_base_url"] != lock_info["snapshot_base_url"]:
        stop("BUNDLE_CONTRADICTION", "provenance.snapshot_base_url no coincide con snapshot_base_url del lock")
    snapshot_info = validate_bundle_snapshot(bundle, root, lock_info)
    config_files = {}
    for entry in bundle["config"]["files"]:
        path = bundle_path(root, entry["path"], f"config path {entry['path']}", "CONFIG_MISSING")
        if os.path.islink(path) or not path.is_file():
            stop("CONFIG_MISSING", f"falta archivo de configuracion regular: {entry['path']}")
        if sha256_file(path) != entry["sha256"]:
            stop("CONFIG_CHECKSUM_MISMATCH", f"checksum de configuracion no coincide: {entry['path']}")
        config_files[entry["role"]] = {"path": entry["path"], "sha256": entry["sha256"], "full": path}
    actual_bundle_files = walk_bundle_tree(root)
    expected_bundle_files = {"OFFLINE-BUNDLE.json", "arch-snapshot.lock"}
    expected_bundle_files |= {f"snapshot/{rel}" for rel in snapshot_info["actual_files"]}
    expected_bundle_files |= {entry["path"] for entry in bundle["config"]["files"]}
    missing_files = sorted(expected_bundle_files - actual_bundle_files)
    if missing_files:
        stop("BUNDLE_INCOMPLETE", f"falta archivo declarado en el bundle: {missing_files[0]}")
    extra_files = sorted(actual_bundle_files - expected_bundle_files)
    if extra_files:
        stop("BUNDLE_EXTRA_FILE", f"bundle contiene archivo extra no declarado: {extra_files[0]}")

    pacman_path = config_files["pacman-conf"]["full"]
    pacman_result = require_pacman_validation(pacman_path, snapshot_info["snapshot_dir"], snapshot_info["checksums"])
    if not isinstance(pacman_result, dict) or "options" not in pacman_result:
        stop("PACMAN_VALIDATOR_ERROR", "validador pacman no devolvio options/sections")
    repo_names = [name for name in pacman_result["sections"] if name != "options"]
    mirror = validate_mirrorlist_conf(
        config_files["mirrorlist"]["full"],
        repo_names,
        snapshot_info["snapshot_dir"],
        snapshot_info["checksums"],
    )
    keyring = validate_keyring_config(
        config_files["keyring-config"]["full"],
        snapshot_info,
        snapshot_info["snapshot_dir"],
        snapshot_info["checksums"],
        pacman_result["options"]["gpgdir"],
    )
    previous = "not-provided"
    if bundle["verification_report"]["used"]:
        report_path = config_files["verification-report"]["full"]
        try:
            report_raw = report_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            stop("CONFIG_JSON", f"no se pudo leer verification.json: {exc}")
        report_obj = strict_json(report_raw, "CONFIG_JSON", "verification.json")
        validate_previous_verification_report(report_obj, lock_info["arch_snapshot_id"], lock_info["lock_sha256"])
        previous = "validated-structural-not-reverified"
    return {
        "bundle": bundle,
        "bundle_sha256": bundle_sha256,
        "lock_info": lock_info,
        "snapshot": snapshot_info,
        "config_files": config_files,
        "mirror": mirror,
        "keyring": keyring,
        "previous_verification": previous,
    }


def cmd_validate_offline_bundle(args):
    print("contract=offline-snapshot-v1.0")
    print("verification.performed=false")
    try:
        validate_snapshot_id(args.snapshot_id)
        validate_domain_config(args.expected_trust_domain, args.allowed_trust_domains)
        info = validate_offline_bundle_hashes(args.bundle_dir, args.snapshot_id, args.expected_trust_domain)
        print(f"bundle.schema_version={info['bundle']['schema_version']}")
        print(f"bundle.snapshot_id={info['lock_info']['arch_snapshot_id']}")
        print(f"bundle.trust_domain={info['lock_info']['trust_domain']}")
        print(f"bundle.lock_sha256={info['lock_info']['lock_sha256']}")
        print(f"bundle.manifest_sha256={info['lock_info']['manifest_sha256']}")
        print(f"bundle.checksums_sha256={info['lock_info']['checksums_sha256']}")
        print(f"bundle.bundle_sha256={info['bundle_sha256']}")
        print(f"bundle.snapshot_files={len(info['snapshot']['actual_files'])}")
        print(f"bundle.config_files={len(info['config_files'])}")
        print(f"bundle.packages={info['snapshot']['package_count']}")
        print(f"bundle.pacman_conf_sha256={info['config_files']['pacman-conf']['sha256']}")
        print(f"bundle.mirrorlist_sha256={info['config_files']['mirrorlist']['sha256']}")
        print(f"bundle.keyring_config_sha256={info['config_files']['keyring-config']['sha256']}")
        print(f"bundle.previous_verification={info['previous_verification']}")
        print("layer.lock_syntax=pass")
        print("layer.bundle_hashes=pass")
        print("layer.pacman_conf=pass")
    except Stop:
        print("layer.bundle_hashes=FAIL")
        raise
    if args.stage == "hashes":
        print("verification.performed=false")
        print("layer.provenance_signatures=not-verified")
        print("layer.trust_domain_authorization=not-authorized")
        print("status=bundle-hashes-verified-unverified-not-authorized")
        print("NOTA: membresia, hashes SHA-256, dominio y politica pacman/mirrorlist/keyring del bundle coinciden; NO se verifico procedencia ni firmas criptograficas; reporte previo (si existe) solo estructural; snapshot NO autorizado; release_ready=false.")
        print("release_ready=false")
        return
    snapshot_dir = info["snapshot"]["snapshot_dir"]
    lock_path = bundle_path(Path(args.bundle_dir), info["bundle"]["lock"]["path"], "bundle.lock.path")
    try:
        validate_keyring_material(args.keyring_pkgbuild)
        validate_trust_anchor(args.trust_anchor)
        verifier = run_real_verifier(
            args.verifier,
            args.verifier_sha256,
            snapshot_dir,
            args.snapshot_id,
            lock_path,
            args.expected_trust_domain,
            info["lock_info"]["lock_sha256"],
        )
        print("verification.contract=experimental-v1")
        print("verification.scope=experimental")
        print("verification.trust_domain=upstream-arch")
        print("verification.result=pass")
        print("verification.release_ready=false")
        print("verification.blockers=ZK-030,ZK-007")
        print(f"verification.generated_at={verifier['generated_at']}")
        print(f"verification.verifier.name={verifier['name']}")
        print(f"verification.verifier.version={verifier['version']}")
        print(f"verifier.sha256={verifier['sha256']}")
        for check_name in sorted(verifier["checks"]):
            print(f"verification.checks.{check_name}=true")
        print("layer.provenance_signatures=verified-by-external-verifier")
        print("verification.performed=true")
    except Stop:
        print("layer.provenance_signatures=not-verified/FAIL")
        print("layer.trust_domain_authorization=not-authorized")
        raise
    if args.stage == "provenance":
        print("layer.trust_domain_authorization=not-checked")
        print("status=provenance-experimental-verified-domain-not-authorized")
        print("NOTA: verificacion experimental upstream acreditada por verificador externo; release_ready=false; dominio no autorizado en esta etapa.")
        return
    print("layer.trust_domain_authorization=authorized")
    print("status=experimental-verification-passed-not-release")
    print("OK: bundle offline con verificacion experimental (trust_domain=upstream-arch) acreditada por verificador externo fijado por SHA-256 y dominio de lock permitido; hashes coincidentes; release_ready=false (blockers ZK-030/ZK-007); NO es release ni snapshot autorizado para produccion.")


def parse_bash_array(text, name, code):
    match = re.search(rf"{re.escape(name)}=\(([^)]*)\)", text, re.DOTALL)
    if not match:
        stop(code, f"no se encontro {name}=() en PKGBUILD de keyring")
    tokens = []
    for item in re.finditer(r"'([^']*)'|\"([^\"]*)\"|(\S+)", match.group(1)):
        tokens.append(item.group(1) if item.group(1) is not None else item.group(2) if item.group(2) is not None else item.group(3))
    return tokens


def validate_keyring_material(pkgbuild_path):
    if not pkgbuild_path:
        stop("TRUST_MATERIAL_MISSING", "material de keyring no proporcionado; ausencia de confianza -> fail-closed")
    path = Path(pkgbuild_path)
    if os.path.islink(pkgbuild_path) or not path.is_file():
        stop("TRUST_MATERIAL_MISSING", "PKGBUILD de keyring no existe o no es regular")
    text = path.read_text(encoding="utf-8")
    sources = parse_bash_array(text, "source", "TRUST_MATERIAL_MISSING")
    sums = parse_bash_array(text, "sha256sums", "TRUST_MATERIAL_MISSING")
    if not sources or not sums or len(sources) != len(sums):
        stop("TRUST_MATERIAL_MISSING", "source/sha256sums del keyring vacios o desalineados")
    if any(item.strip().upper() == "SKIP" for item in sums):
        stop("TRUST_MATERIAL_SKIP", "sha256sums=('SKIP') no es verificacion; falta clave publica de confianza (ZK-030 pendiente)")
    for source, expected in zip(sources, sums):
        if source.startswith(("http://", "https://", "git+", "ssh+")) or "/" in source or "\\" in source or source in {".", ".."}:
            stop("TRUST_MATERIAL_SOURCE", f"material de keyring debe ser archivo local simple: {source}")
        if not HEX64_RE.fullmatch(expected):
            stop("TRUST_MATERIAL_HASH", f"sha256sums del keyring debe ser SHA-256 real, no {expected!r}")
        keyfile = path.parent / source
        if os.path.islink(keyfile) or not keyfile.is_file():
            stop("TRUST_MATERIAL_MISSING", f"falta archivo de clave publica de confianza: {source}")
        if sha256_file(keyfile) != expected:
            stop("TRUST_MATERIAL_HASH", f"SHA-256 de material de confianza no coincide: {source}")
    return {"present": True, "sources": len(sources)}


def validate_trust_anchor(anchor_path):
    if not anchor_path:
        stop("TRUST_ANCHOR_MISSING", "ancla de confianza (descriptor de ancla Linux/E v2) ausente; no se inventan claves")
    path = Path(anchor_path)
    if os.path.islink(anchor_path) or not path.is_file() or path.stat().st_size == 0:
        stop("TRUST_ANCHOR_MISSING", "ancla de confianza ausente, vacia o no regular")
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        stop("TRUST_ANCHOR_MISSING", f"no se pudo leer ancla de confianza: {exc}")
    reject_placeholders(raw, "TRUST_ANCHOR_INVALID", "ancla de confianza")
    anchor = strict_json(raw, "TRUST_ANCHOR_INVALID", "ancla de confianza")
    if not isinstance(anchor, dict) or not anchor:
        stop("TRUST_ANCHOR_INVALID", "ancla de confianza debe ser objeto JSON no vacio")
    return {"present": True}


def require_exact_keys(value, expected_keys, code, label):
    if not isinstance(value, dict):
        stop(code, f"{label} debe ser objeto JSON")
    missing = sorted(set(expected_keys) - set(value.keys()))
    if missing:
        stop(code, f"{label} incompleto: falta {missing[0]}")
    extra = sorted(set(value.keys()) - set(expected_keys))
    if extra:
        stop(code, f"{label} contiene campo no admitido: {extra[0]}")


def parse_report_generated_at(value):
    if not isinstance(value, str):
        stop("VERIFIER_REPORT_TIMESTAMP", "generated_at debe ser cadena RFC3339 UTC Z")
    match = UTC_Z_RE.fullmatch(value)
    if not match:
        stop("VERIFIER_REPORT_TIMESTAMP", "generated_at debe tener formato RFC3339 UTC con sufijo Z")
    year, month, day, hour, minute, second, fraction = match.groups()
    try:
        return datetime.datetime(
            int(year), int(month), int(day), int(hour), int(minute), int(second),
            int((fraction or "0").ljust(6, "0")),
            tzinfo=datetime.timezone.utc,
        )
    except ValueError as exc:
        stop("VERIFIER_REPORT_TIMESTAMP", f"generated_at no es fecha/hora real: {exc}")


def validate_report_generated_at(value, now=None):
    generated = parse_report_generated_at(value)
    current = now if now is not None else datetime.datetime.now(datetime.timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=datetime.timezone.utc)
    age = (current - generated).total_seconds()
    if age < 0:
        stop("VERIFIER_REPORT_FUTURE", "generated_at del reporte esta en el futuro; reporte no fresco")
    if age > MAX_REPORT_AGE_SECONDS:
        stop("VERIFIER_REPORT_STALE", "generated_at del reporte es demasiado antiguo (>5 min); regenerar reporte con verificador real")
    return generated


def validate_verifier_report(report, expected_snapshot_id, expected_lock_sha256,
                             actual_verifier_sha256, expected_verifier_pin, now=None):
    require_exact_keys(report, REPORT_KEYS, "VERIFIER_REPORT_SCHEMA", "reporte del verificador")
    schema_version = report["schema_version"]
    if type(schema_version) is not int or schema_version != REPORT_SCHEMA_VERSION:
        stop("VERIFIER_REPORT_SCHEMA_VERSION", "schema_version del reporte debe ser el entero 1")
    result = report["result"]
    if not isinstance(result, str) or result not in {"pass", "fail"}:
        stop("VERIFIER_REPORT_RESULT_INVALID", "result del reporte debe ser pass o fail")
    if result != "pass":
        stop("VERIFIER_REPORT_RESULT_FAIL", "result=fail nunca acredita verificacion positiva")
    if report["scope"] != REPORT_SCOPE:
        stop("VERIFIER_REPORT_SCOPE", "scope del reporte debe ser experimental")
    if report["trust_domain"] != REPORT_TRUST_DOMAIN:
        stop("VERIFIER_REPORT_DOMAIN", "trust_domain del reporte debe ser upstream-arch")
    snapshot_id = report["snapshot_id"]
    if not isinstance(snapshot_id, str) or snapshot_id != expected_snapshot_id:
        stop("VERIFIER_REPORT_ID", "snapshot_id del reporte no coincide con el snapshot esperado")
    lock_sha = report["lock_sha256"]
    if not isinstance(lock_sha, str) or not HEX64_RE.fullmatch(lock_sha) or lock_sha != expected_lock_sha256:
        stop("VERIFIER_REPORT_LOCK_HASH", "lock_sha256 del reporte debe ser el SHA-256 real del arch-snapshot.lock")
    validate_report_generated_at(report["generated_at"], now)
    if report["release_ready"] is not REPORT_RELEASE_READY:
        stop("VERIFIER_REPORT_RELEASE_READY", "release_ready del reporte debe ser false; este contrato experimental nunca es release")
    blockers = report["blockers"]
    if not isinstance(blockers, list) or blockers != REPORT_BLOCKERS:
        stop("VERIFIER_REPORT_BLOCKERS", "blockers del reporte debe ser exactamente [ZK-030, ZK-007]")
    verification = report["verification"]
    require_exact_keys(verification, REPORT_VERIFICATION_KEYS, "VERIFIER_REPORT_SCHEMA", "verification")
    if verification["performed"] is not True:
        stop("VERIFIER_REPORT_PERFORMED", "verification.performed debe ser true para result=pass")
    verifier = verification["verifier"]
    require_exact_keys(verifier, REPORT_VERIFIER_KEYS, "VERIFIER_REPORT_SCHEMA", "verification.verifier")
    if verifier["name"] != REPORT_VERIFIER_NAME:
        stop("VERIFIER_REPORT_VERIFIER", "verification.verifier.name debe ser verify-arch-snapshot")
    version = verifier["version"]
    if not isinstance(version, str) or not version.strip() or "\x00" in version:
        stop("VERIFIER_REPORT_VERIFIER", "verification.verifier.version debe ser cadena no vacia")
    report_sha = verifier["sha256"]
    if not isinstance(report_sha, str) or not HEX64_RE.fullmatch(report_sha):
        stop("VERIFIER_REPORT_VERIFIER", "verification.verifier.sha256 debe ser SHA-256 de 64 hex minusculas")
    if report_sha != actual_verifier_sha256 or report_sha != expected_verifier_pin:
        stop("VERIFIER_REPORT_VERIFIER_IDENTITY", "verification.verifier.sha256 no coincide con el SHA-256 real del ejecutable fijado; no se confia en hash autodeclarado")
    checks = verification["checks"]
    require_exact_keys(checks, REPORT_CHECKS_KEYS, "VERIFIER_REPORT_SCHEMA", "verification.checks")
    for name in sorted(REPORT_CHECKS_KEYS):
        if checks[name] is not True:
            stop("VERIFIER_REPORT_CHECKS", f"verification.checks.{name} debe ser true para result=pass")
    return {
        "name": verifier["name"],
        "version": version,
        "sha256": report_sha,
        "generated_at": report["generated_at"],
        "checks": checks,
    }


def run_real_verifier(verifier_path, verifier_sha, snapshot_dir, snapshot_id, lock_path, trust_domain,
                      expected_lock_sha256):
    if not verifier_path:
        stop("VERIFIER_UNAVAILABLE", "verificador real verify-arch-snapshot ausente; procedencia/firmas upstream NO verificadas")
    if not verifier_sha or not HEX64_RE.fullmatch(verifier_sha):
        stop("VERIFIER_UNPINNED", "verificador real requiere SHA-256 fijado (64 hex minusculas)")
    path = Path(verifier_path)
    if os.path.islink(verifier_path) or not path.is_file() or not os.access(verifier_path, os.X_OK):
        stop("VERIFIER_UNAVAILABLE", "verificador real verify-arch-snapshot no existe o no es ejecutable; procedencia/firmas NO verificadas")
    # verifier_sha es un pin externo (configuracion/allowlist versionada), nunca el hash del reporte JSON.
    actual_sha = sha256_file(path)
    if actual_sha != verifier_sha:
        stop("VERIFIER_HASH_MISMATCH", "SHA-256 del verificador no coincide con el pin aprobado")
    with tempfile.TemporaryDirectory(prefix="zankouria-verify-") as tmp:
        report = Path(tmp) / "arch-snapshot-verification.json"
        cmd = [
            verifier_path,
            "--snapshot-dir", str(snapshot_dir),
            "--snapshot-id", snapshot_id,
            "--lock", str(lock_path),
            "--trust-domain", trust_domain,
            "--report", str(report),
        ]
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "TMPDIR": tmp, "LC_ALL": "C.UTF-8"}
        try:
            proc = subprocess.run(cmd, cwd=tmp, env=env, text=True, capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            stop("VERIFIER_FAILED", "verificador real excedio timeout; procedencia/firmas NO verificadas")
        except OSError as exc:
            stop("VERIFIER_FAILED", f"no se pudo ejecutar verificador real: {exc}")
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            detail_text = detail[-1][:240] if detail else "sin salida"
            stop("VERIFIER_FAILED", f"verificador real devolvio rc={proc.returncode}: {detail_text}")
        if sha256_file(lock_path) != expected_lock_sha256:
            stop("LOCK_CHANGED_DURING_VERIFICATION", "arch-snapshot.lock cambio durante la verificacion; verificacion NO acreditada")
        if not report.is_file() or os.path.islink(report):
            stop("VERIFIER_REPORT_INCOMPLETE", "verificador real no genero reporte; verificacion NO acreditada")
        try:
            report_obj = strict_json(report.read_text(encoding="utf-8"), "VERIFIER_REPORT_JSON", "reporte del verificador")
        except (OSError, UnicodeDecodeError) as exc:
            stop("VERIFIER_REPORT_INCOMPLETE", f"no se pudo leer reporte del verificador: {exc}")
        return validate_verifier_report(
            report_obj,
            snapshot_id,
            expected_lock_sha256,
            actual_sha,
            verifier_sha,
        )


def parse_domain_list(value):
    if value is None:
        return []
    parts = [item.strip() for item in re.split(r"[\s,]+", value) if item.strip()]
    for part in parts:
        if not DOMAIN_RE.fullmatch(part):
            stop("DOMAIN_LIST_INVALID", f"dominio permitido invalido en configuracion: {part!r}")
    return parts


def validate_domain_config(trust_domain, allowed_domains_raw):
    if not isinstance(trust_domain, str) or not DOMAIN_RE.fullmatch(trust_domain):
        stop("DOMAIN_INVALID", "trust_domain esperado falta o no es dominio valido")
    allowed = parse_domain_list(allowed_domains_raw)
    if not allowed:
        stop("DOMAIN_LIST_EMPTY", "lista de dominios de confianza permitidos vacia; fail-closed")
    for item in allowed:
        if item not in LOCK_TRUST_DOMAINS:
            stop("DOMAIN_LIST_INVALID", f"dominio permitido no soportado para lock Zankouria: {item!r} (solo zankouria-test|zankouria-production)")
    if trust_domain not in allowed:
        stop("DOMAIN_NOT_ALLOWED", f"trust_domain {trust_domain!r} no esta permitido por la configuracion")
    if trust_domain not in LOCK_TRUST_DOMAINS:
        stop("DOMAIN_NOT_SUPPORTED", f"trust_domain {trust_domain!r} no es un dominio valido de arch-snapshot.lock; upstream-arch solo pertenece al reporte de verificacion upstream")
    return trust_domain


def validate_clean_path(value, label, code_prefix="PATH_INVALID", basename=None):
    if not isinstance(value, str) or not value or "\n" in value or "\r" in value or "\x00" in value:
        stop(code_prefix, f"{label} vacio o con caracteres de control")
    if not os.path.isabs(value):
        stop(code_prefix, f"{label} debe ser ruta absoluta")
    if value != os.path.normpath(value) or "/../" in value or value.endswith("/.."):
        stop(code_prefix, f"{label} debe estar normalizada sin '..' ni componentes raros")
    if any(ch in value for ch in "*?[]"):
        stop(code_prefix, f"{label} no admite globs")
    if basename and os.path.basename(value) != basename:
        stop(code_prefix, f"{label} debe llamarse {basename}")
    return value


def validate_under_root(path, root, label):
    validate_clean_path(path, label)
    validate_clean_path(root, f"raiz permitida para {label}", "SNAPSHOT_ROOT_INVALID")
    try:
        common = os.path.commonpath([root, path])
    except ValueError:
        stop("PATH_OUTSIDE_ROOT", f"{label} fuera de la raiz permitida")
    if common != root:
        stop("PATH_OUTSIDE_ROOT", f"{label} fuera de la raiz permitida del snapshot")
    return path


def cmd_preflight(args):
    if args.ref != "refs/heads/main":
        stop("REF_NOT_MAIN", "clean-chroot solo se acepta por workflow_dispatch desde refs/heads/main")
    if not args.linux_build_sha or not HEX40_RE.fullmatch(args.linux_build_sha):
        stop("SHA_FORMAT", "linux_build_sha debe ser SHA completo de 40 hex minusculas")
    approved_raw = args.approved_linux_shas or ""
    approved = [item.strip() for item in re.split(r"[\s,]+", approved_raw) if item.strip()]
    if not approved:
        stop("SHA_ALLOWLIST_EMPTY", "allowlist de linux_build_sha aprobada vacia o no configurada; se rechaza SHA arbitrario")
    for item in approved:
        if not HEX40_RE.fullmatch(item):
            stop("SHA_ALLOWLIST_INVALID", "allowlist contiene entrada que no es SHA de 40 hex minusculas")
    if args.linux_build_sha not in approved:
        stop("SHA_NOT_ALLOWED", "linux_build_sha no esta en la allowlist aprobada del repositorio")
    validate_snapshot_id(args.snapshot_id)
    validate_under_root(args.snapshot_dir, args.allowed_snapshot_root, "arch_snapshot_dir")
    validate_under_root(args.snapshot_lock, args.allowed_snapshot_root, "arch_snapshot_lock")
    if os.path.basename(args.snapshot_lock) != "arch-snapshot.lock":
        stop("LOCK_NAME", "arch_snapshot_lock debe apuntar a arch-snapshot.lock")
    validate_domain_config(args.trust_domain, args.allowed_trust_domains)
    print("layer.input_syntax=pass")
    try:
        validate_pacman_precondition(
            args.pacman_conf,
            args.pacman_snapshot_dir,
            args.pacman_checksums,
        )
    except Stop:
        print("layer.pacman_conf=FAIL")
        raise
    print("layer.pacman_conf=pass")
    print("pacman_conf.scope=versioned-fixture-only (NO valida pacman.conf del snapshot real)")
    print("layer.lock_syntax=not-run (hosted no lee arch-snapshot.lock local)")
    print("layer.snapshot_hashes=not-run")
    print("layer.provenance_signatures=not-verified")
    print("layer.trust_domain_authorization=not-checked")
    print("status=inputs-syntax-ok-unverified")
    print("release_ready=false")
    print("NOTA: solo sintaxis de inputs/allowlist y politica de pacman.conf sobre fixture representativo versionado; NO se verifico snapshot/lock ni firmas/procedencia; no afirmar snapshot o lock verificados; build NO autorizado y release_ready=false.")


def cmd_validate_pacman_conf(args):
    try:
        validate_pacman_precondition(
            args.pacman_conf,
            args.snapshot_dir,
            args.checksums,
        )
    except Stop:
        print("layer.pacman_conf=FAIL")
        raise
    print("layer.pacman_conf=pass")
    print("pacman_conf.scope=hosted-policy-fixture-only")
    print("status=pacman-conf-policy-ok-unverified")
    print("release_ready=false")
    print("NOTA: valida politica de pacman.conf sobre fixture representativo; NO verifica snapshot real, lock, firmas ni procedencia; NO es build ni release; release_ready=false.")


def cmd_gate(args):
    if args.build_enabled != "false":
        stop("BUILD_DISABLED_BY_CONTRACT", "clean-chroot build permanece deshabilitado: no existe verificador real ZK-032, material de confianza ZK-030 ni runner/environment aprobados; requiere PR revisada")
    stop("BUILD_DISABLED", "clean-chroot build DESHABILITADO (stub fail-closed); no se ejecuto build, no se verifico snapshot ni firmas criptograficas; release_ready=false (blockers ZK-030/ZK-007/ZK-032)")


def cmd_validate_snapshot(args):
    print("verification.performed=false")
    try:
        validate_snapshot_id(args.snapshot_id)
        lock_info = validate_lock_syntax(args.snapshot_lock, args.snapshot_id)
        print("layer.lock_syntax=pass")
    except Stop:
        print("layer.lock_syntax=FAIL")
        raise
    if args.stage == "syntax":
        print("layer.snapshot_hashes=not-checked")
        print("layer.provenance_signatures=not-verified")
        print("layer.trust_domain_authorization=not-authorized")
        print("status=syntax-only-unverified-not-authorized")
        print("NOTA: solo sintaxis/forma del lock; NO se verifico snapshot/lock, hashes, procedencia ni firmas; snapshot NO autorizado; release_ready=false.")
        return
    try:
        hashes = validate_snapshot_hashes(args.snapshot_dir, lock_info)
        print("layer.snapshot_hashes=pass")
        print(f"snapshot.files={hashes['files']}")
    except Stop:
        print("layer.snapshot_hashes=FAIL")
        raise
    if args.stage == "hashes":
        print("layer.provenance_signatures=not-verified")
        print("layer.trust_domain_authorization=not-authorized")
        print("status=hashes-match-unverified-not-authorized")
        print("NOTA: hashes coinciden con el lock; NO se verifico procedencia ni firmas criptograficas; snapshot NO autorizado; release_ready=false.")
        return
    try:
        if args.stage == "authorized":
            validate_domain_config(args.expected_trust_domain, args.allowed_trust_domains)
            if lock_info["trust_domain"] != args.expected_trust_domain:
                stop("DOMAIN_MISMATCH", "trust_domain del lock no coincide con ZANKOURIA_TRUST_DOMAIN esperado")
        else:
            if not args.expected_trust_domain or lock_info["trust_domain"] != args.expected_trust_domain:
                stop("DOMAIN_MISMATCH", "trust_domain del lock no coincide con ZANKOURIA_TRUST_DOMAIN esperado")
        validate_keyring_material(args.keyring_pkgbuild)
        validate_trust_anchor(args.trust_anchor)
        verifier = run_real_verifier(
            args.verifier,
            args.verifier_sha256,
            args.snapshot_dir,
            args.snapshot_id,
            args.snapshot_lock,
            args.expected_trust_domain,
            lock_info["lock_sha256"],
        )
        print("contract=experimental-v1")
        print("verification.scope=experimental")
        print("verification.trust_domain=upstream-arch")
        print("verification.result=pass")
        print("verification.release_ready=false")
        print("verification.blockers=ZK-030,ZK-007")
        print(f"verification.generated_at={verifier['generated_at']}")
        print(f"verification.verifier.name={verifier['name']}")
        print(f"verification.verifier.version={verifier['version']}")
        print(f"verifier.sha256={verifier['sha256']}")
        for check_name in sorted(verifier["checks"]):
            print(f"verification.checks.{check_name}=true")
        print("layer.provenance_signatures=verified-by-external-verifier")
        print("verification.performed=true")
    except Stop:
        print("layer.provenance_signatures=not-verified/FAIL")
        print("layer.trust_domain_authorization=not-authorized")
        raise
    if args.stage == "provenance":
        print("layer.trust_domain_authorization=not-checked")
        print("status=provenance-experimental-verified-domain-not-authorized")
        print("NOTA: verificacion experimental upstream acreditada por verificador externo; release_ready=false; dominio no autorizado en esta etapa.")
        return
    print("layer.trust_domain_authorization=authorized")
    print("status=experimental-verification-passed-not-release")
    print("OK: verificacion experimental (trust_domain=upstream-arch) acreditada por verificador externo fijado por SHA-256 y dominio de lock permitido; hashes coincidentes; release_ready=false (blockers ZK-030/ZK-007); NO es release ni snapshot autorizado para produccion.")


def validate_runner_config(cfg):
    if not isinstance(cfg, dict):
        stop("CONFIG_FORMAT", "config debe ser objeto JSON")
    unknown = sorted(set(cfg.keys()) - CONFIG_KEYS)
    if unknown:
        stop("UNKNOWN_PARAM", f"config contiene parametro no admitido: {unknown[0]}")
    missing = sorted(CONFIG_KEYS - set(cfg.keys()))
    if missing:
        stop("CONFIG_MISSING", f"config incompleta: falta {missing[0]}")
    if cfg["trigger"] != "workflow_dispatch":
        stop("RUNNER_TRIGGER_NOT_DISPATCH", "job self-hosted solo puede usar workflow_dispatch; sin PR/push no confiables")
    if cfg["ref"] != "refs/heads/main":
        stop("RUNNER_REF_NOT_MAIN", "job self-hosted solo puede ejecutarse desde refs/heads/main")
    if not isinstance(cfg["approved_linux_shas"], list) or not cfg["approved_linux_shas"]:
        stop("SHA_ALLOWLIST_EMPTY", "allowlist aprobada de linux_build_sha vacia")
    for item in cfg["approved_linux_shas"]:
        if not isinstance(item, str) or not HEX40_RE.fullmatch(item):
            stop("SHA_ALLOWLIST_INVALID", "entrada de allowlist no es SHA de 40 hex minusculas")
    if not isinstance(cfg["linux_build_sha"], str) or not HEX40_RE.fullmatch(cfg["linux_build_sha"]):
        stop("SHA_FORMAT", "linux_build_sha invalido")
    if cfg["linux_build_sha"] not in cfg["approved_linux_shas"]:
        stop("SHA_NOT_ALLOWED", "linux_build_sha no esta en la allowlist aprobada")
    if cfg["commit_is_ancestor_of_protected_main"] is not True:
        stop("COMMIT_ORIGIN_UNVERIFIED", "origen del commit Linux no verificado como ancestro de main protegido")
    permissions = cfg["permissions"]
    if permissions != {"contents": "read"}:
        stop("RUNNER_PERMISSIONS", "permisos del job deben ser minimos: {'contents': 'read'}")
    if not isinstance(cfg["concurrency"], str) or not cfg["concurrency"].strip():
        stop("RUNNER_CONCURRENCY", "falta concurrencia del workflow/job")
    trust_domain = cfg["trust_domain"]
    if not isinstance(trust_domain, str) or not DOMAIN_RE.fullmatch(trust_domain):
        stop("DOMAIN_INVALID", "trust_domain invalido")
    allowed = cfg["allowed_trust_domains"]
    if not isinstance(allowed, list) or not allowed:
        stop("DOMAIN_LIST_EMPTY", "lista de dominios permitidos vacia")
    for item in allowed:
        if not isinstance(item, str) or not DOMAIN_RE.fullmatch(item):
            stop("DOMAIN_LIST_INVALID", "dominio permitido invalido")
        if item not in LOCK_TRUST_DOMAINS:
            stop("DOMAIN_LIST_INVALID", f"dominio permitido no soportado para lock Zankouria: {item!r} (solo zankouria-test|zankouria-production)")
    if trust_domain not in allowed:
        stop("DOMAIN_NOT_ALLOWED", "trust_domain no permitido por configuracion")
    if trust_domain not in LOCK_TRUST_DOMAINS:
        stop("DOMAIN_NOT_SUPPORTED", "trust_domain no es un dominio valido de arch-snapshot.lock; upstream-arch solo pertenece al reporte de verificacion upstream")
    if not isinstance(cfg["self_hosted"], bool):
        stop("RUNNER_CONFIG_TYPE", "self_hosted debe ser booleano")
    if cfg["self_hosted"]:
        environment = cfg["environment"]
        if not isinstance(environment, str) or not DOMAIN_RE.fullmatch(environment):
            stop("RUNNER_ENVIRONMENT_MISSING", "job self-hosted requiere GitHub Environment con nombre valido")
        if cfg["environment_requires_review"] is not True:
            stop("RUNNER_REVIEW_REQUIRED", "GitHub Environment debe exigir revisores aprobados")
        if cfg["environment_branch_policy_main_only"] is not True:
            stop("RUNNER_ENV_BRANCH_POLICY", "Environment debe restringir deployment branches a main")
        if cfg["docker_privileged"] is not False:
            stop("RUNNER_DOCKER_PRIVILEGED", "job self-hosted rechaza Docker --privileged")
        if cfg["docker_network_host"] is not False:
            stop("RUNNER_NETWORK_HOST", "job self-hosted rechaza Docker --network host")
        if not isinstance(cfg["verifier_path"], str) or not cfg["verifier_path"].strip():
            stop("RUNNER_VERIFIER_MISSING", "job self-hosted requiere verificador real verify-arch-snapshot")
        validate_clean_path(cfg["verifier_path"], "verifier_path", "RUNNER_VERIFIER_MISSING")
        if not isinstance(cfg["verifier_sha256"], str) or not HEX64_RE.fullmatch(cfg["verifier_sha256"]):
            stop("RUNNER_VERIFIER_UNPINNED", "verificador debe estar fijado por SHA-256")
        if cfg["trust_material_present"] is not True:
            stop("TRUST_MATERIAL_MISSING", "material de confianza ausente; fail-closed")
        if cfg["keyring_skip"] is not False:
            stop("TRUST_MATERIAL_SKIP", "sha256sums=SKIP no es verificacion ni material de confianza")
    else:
        if cfg["docker_privileged"] is not False or cfg["docker_network_host"] is not False:
            stop("RUNNER_CONFIG_INSEGURA", "config declara privilegios Docker no permitidos")
    return "runner-config-valid-pending-owner-approval" if cfg["self_hosted"] else "hosted-stub-disabled"


def cmd_validate_config(args):
    try:
        raw = Path(args.config).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        stop("CONFIG_READ", f"no se pudo leer config: {exc}")
    cfg = strict_json(raw, "CONFIG_FORMAT", "config")
    status = validate_runner_config(cfg)
    print(f"status={status}")
    if status != "hosted-stub-disabled":
        print("NOTA: config valida para revision; NO registra runner ni autoriza ejecucion de build por si sola; el pin del verificador debe provenir de configuracion/allowlist versionada, nunca del reporte JSON.")


def build_parser():
    parser = argparse.ArgumentParser(description="Contrato fail-closed clean-chroot Zankouria")
    sub = parser.add_subparsers(dest="command", required=True)

    preflight = sub.add_parser("preflight")
    preflight.add_argument("--ref", required=True)
    preflight.add_argument("--linux-build-sha", required=True)
    preflight.add_argument("--approved-linux-shas", default="")
    preflight.add_argument("--snapshot-id", required=True)
    preflight.add_argument("--snapshot-dir", required=True)
    preflight.add_argument("--snapshot-lock", required=True)
    preflight.add_argument("--allowed-snapshot-root", required=True)
    preflight.add_argument("--trust-domain", required=True)
    preflight.add_argument("--allowed-trust-domains", default="")
    preflight.add_argument("--pacman-conf", default=str(DEFAULT_PACMAN_CONF))
    preflight.add_argument("--pacman-snapshot-dir", default=str(DEFAULT_PACMAN_SNAPSHOT))
    preflight.add_argument("--pacman-checksums", default=str(DEFAULT_PACMAN_CHECKSUMS))
    preflight.set_defaults(func=cmd_preflight)

    pacman = sub.add_parser("validate-pacman-conf")
    pacman.add_argument("--pacman-conf", required=True)
    pacman.add_argument("--snapshot-dir", required=True)
    pacman.add_argument("--checksums")
    pacman.set_defaults(func=cmd_validate_pacman_conf)

    gate = sub.add_parser("gate")
    gate.add_argument("--build-enabled", required=True)
    gate.set_defaults(func=cmd_gate)

    snapshot = sub.add_parser("validate-snapshot")
    snapshot.add_argument("--snapshot-dir", required=True)
    snapshot.add_argument("--snapshot-lock", required=True)
    snapshot.add_argument("--snapshot-id", required=True)
    snapshot.add_argument("--expected-trust-domain", required=True)
    snapshot.add_argument("--allowed-trust-domains", default="")
    snapshot.add_argument("--stage", choices=["syntax", "hashes", "provenance", "authorized"], default="authorized")
    snapshot.add_argument("--verifier")
    snapshot.add_argument("--verifier-sha256")
    snapshot.add_argument("--trust-anchor")
    snapshot.add_argument("--keyring-pkgbuild")
    snapshot.set_defaults(func=cmd_validate_snapshot)

    bundle = sub.add_parser("validate-offline-bundle")
    bundle.add_argument("--bundle-dir", required=True)
    bundle.add_argument("--snapshot-id", "--expected-snapshot-id", dest="snapshot_id", required=True)
    bundle.add_argument("--trust-domain", "--expected-trust-domain", dest="expected_trust_domain", required=True)
    bundle.add_argument("--allowed-trust-domains", required=True)
    bundle.add_argument("--stage", choices=["hashes", "provenance", "authorized"], default="hashes")
    bundle.add_argument("--verifier")
    bundle.add_argument("--verifier-sha256")
    bundle.add_argument("--trust-anchor")
    bundle.add_argument("--keyring-pkgbuild")
    bundle.set_defaults(func=cmd_validate_offline_bundle)

    config = sub.add_parser("validate-config")
    config.add_argument("--config", required=True)
    config.set_defaults(func=cmd_validate_config)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except Stop as exc:
        print(f"STOP [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
