"""Estado de repositorios y evaluación de firmas de pacman.conf.

Resuelve `Include` (rutas absolutas/relativas y globs, con detección de ciclos),
evalúa la configuración efectiva (`SigLevel`/`DatabaseSigLevel` por repo u
[options], herencia/overrides, duplicados, contradicciones, opciones
desconocidas, mirrorlists/`Server` y rutas de keyring). No modifica nunca
pacman.conf ni desactiva firmas.
"""

from __future__ import annotations

import glob
import os
from dataclasses import dataclass, field
from pathlib import Path

SIGLEVEL_TOKENS = {
    "required",
    "optional",
    "never",
    "trustall",
    "trustedonly",
    "packagerequired",
    "packageoptional",
    "packagenever",
    "packagetrustall",
    "packagetrustedonly",
    "databaserequired",
    "databaseoptional",
    "databasenever",
    "databasetrustall",
    "databasetrustedonly",
}

KNOWN_OPTIONS = {
    "rootdir",
    "dbpath",
    "cachedir",
    "hookdir",
    "gpgdir",
    "logfile",
    "holdpkg",
    "ignorepkg",
    "ignoregroup",
    "noupgrade",
    "noextract",
    "architecture",
    "xfercommand",
    "usesyslog",
    "color",
    "noprogressbar",
    "checkspace",
    "verbosepkglists",
    "paralleldownloads",
    "disablesandbox",
    "downloaduser",
    "disabledownloadtimeout",
    "ilovecandy",
    "cleanmethod",
    "siglevel",
    "localfilesiglevel",
    "remotefilesiglevel",
    "databasesiglevel",
    "usage",
    "totaldownload",
    "usedelta",
}
KNOWN_BOOL_OPTIONS = {
    "usesyslog",
    "color",
    "noprogressbar",
    "checkspace",
    "verbosepkglists",
    "disablesandbox",
    "disabledownloadtimeout",
    "ilovecandy",
    "totaldownload",
    "usedelta",
}
KNOWN_REPO_KEYS = {
    "server",
    "siglevel",
    "databasesiglevel",
    "usage",
    "cacheserver",
}
# Claves que pueden repetirse legítimamente (p. ej. varios Server/mirrors).
MULTI_KEYS = {
    "server",
    "include",
    "ignorepkg",
    "ignoregroup",
    "noupgrade",
    "noextract",
    "holdpkg",
    "cachedir",
    "cacheserver",
}
SINGLETON_KEYS = (
    (KNOWN_OPTIONS | KNOWN_REPO_KEYS | KNOWN_BOOL_OPTIONS) - MULTI_KEYS
)
MAX_INCLUDE_DEPTH = 64


@dataclass
class RepoEntry:
    name: str
    servers: list[str] = field(default_factory=list)
    siglevel: str = ""
    effective_siglevel: str = ""
    siglevel_source: str = ""
    secure: bool = True
    insecure_reasons: list[str] = field(default_factory=list)
    database_siglevel: str = ""
    effective_database_siglevel: str = ""
    database_siglevel_source: str = ""
    inherited_siglevel: str = ""
    override: str = "none"
    config_issues: list[str] = field(default_factory=list)


def _database_tokens(text: str) -> tuple[str | None, str | None, bool, list[str]]:
    """Parsea el texto de DatabaseSigLevel -> (nivel, confianza, explícito, errores)."""
    reasons: list[str] = []
    level: str | None = None
    trust: str | None = None
    saw_level = False
    if not isinstance(text, str) or not text.strip():
        return None, None, False, ["DatabaseSigLevel vacío o no definido"]
    for raw in text.split():
        token = raw.lower()
        if token in ("required", "databaserequired"):
            level, saw_level = "required", True
        elif token in ("optional", "databaseoptional"):
            level, saw_level = "optional", True
        elif token in ("never", "databasenever"):
            level, saw_level = "never", True
        elif token in ("trustall", "databasetrustall"):
            trust = "trustall"
        elif token in ("trustedonly", "databasetrustedonly"):
            trust = "trustedonly"
        else:
            reasons.append(f"token DatabaseSigLevel desconocido {token!r}")
    return level, trust, saw_level, reasons


_DB_TOKEN_NAMES = {
    "databaserequired",
    "databaseoptional",
    "databasenever",
    "databasetrustall",
    "databasetrustedonly",
}


def _strip_database_tokens(text: str) -> str:
    if not isinstance(text, str):
        return ""
    return " ".join(
        token for token in text.split() if token.lower() not in _DB_TOKEN_NAMES
    )


def _db_strength(sig_text: str, db_text: str) -> tuple[int, int]:
    """Fuerza relativa de la política de BD (nivel, confianza) sin lanzar errores."""
    level = None
    trust = None
    for raw in (sig_text or "").split():
        token = raw.lower()
        if token in ("required", "optional", "never"):
            level = token
        elif token == "databaserequired":
            level = "required"
        elif token == "databaseoptional":
            level = "optional"
        elif token == "databasenever":
            level = "never"
        elif token in ("trustall", "databasetrustall"):
            trust = "trustall"
        elif token in ("trustedonly", "databasetrustedonly"):
            trust = "trustedonly"
    if db_text:
        db_level, db_trust, _, _ = _database_tokens(db_text)
        if db_level is not None:
            level = db_level
        if db_trust is not None:
            trust = db_trust
    level_rank = {"required": 2, "optional": 1, "never": 0}.get(level or "optional", 0)
    trust_rank = 1 if (trust or "trustedonly") == "trustedonly" else 0
    return level_rank, trust_rank


def evaluate_siglevel(
    text: str, *, source: str = "repo", database_siglevel: str | None = None
) -> tuple[bool, list[str]]:
    """Evalúa un SigLevel fail-closed. Devuelve (secure, reasons)."""
    reasons: list[str] = []
    if not isinstance(text, str) or not text.strip():
        return False, [
            "SigLevel no definido (el valor por defecto permite paquetes sin firma requerida)"
        ]
    tokens = text.split()
    lowered = [token.lower() for token in tokens]
    for token in lowered:
        if token not in SIGLEVEL_TOKENS:
            reasons.append(f"token SigLevel desconocido {token!r}")
    if any(token in ("trustall", "packagetrustall", "databasetrustall") for token in lowered):
        reasons.append("TrustAll presente (confianza ciega en firmas)")
    if any(token in ("never", "packagenever", "databasenever") for token in lowered):
        reasons.append("Never presente (verificación de firmas desactivada)")

    base_level = None
    base_trust = None
    pkg_level = None
    pkg_trust = None
    db_level = None
    db_trust = None
    for token in lowered:
        if token in ("required", "optional", "never"):
            base_level = token
        elif token in ("trustall", "trustedonly"):
            base_trust = token
        elif token == "packagerequired":
            pkg_level = "required"
        elif token == "packageoptional":
            pkg_level = "optional"
        elif token == "packagenever":
            pkg_level = "never"
        elif token == "packagetrustall":
            pkg_trust = "trustall"
        elif token == "packagetrustedonly":
            pkg_trust = "trustedonly"
        elif token == "databaserequired":
            db_level = "required"
        elif token == "databaseoptional":
            db_level = "optional"
        elif token == "databasenever":
            db_level = "never"
        elif token == "databasetrustall":
            db_trust = "trustall"
        elif token == "databasetrustedonly":
            db_trust = "trustedonly"

    sig_db_level_explicit = db_level
    sig_db_trust_explicit = db_trust

    db_override_level = None
    db_override_trust = None
    if database_siglevel is not None:
        db_override_level, db_override_trust, _, db_reasons = _database_tokens(
            database_siglevel
        )
        reasons.extend(db_reasons)
        if db_override_level is not None and sig_db_level_explicit is not None:
            if db_override_level != sig_db_level_explicit:
                reasons.append(
                    "contradicción entre SigLevel "
                    f"(Database{'Required' if sig_db_level_explicit == 'required' else 'Optional' if sig_db_level_explicit == 'optional' else 'Never'}) "
                    f"y DatabaseSigLevel ({db_override_level})"
                )
        if db_override_trust is not None and sig_db_trust_explicit is not None:
            if db_override_trust != sig_db_trust_explicit:
                reasons.append(
                    "contradicción entre SigLevel (confianza de base de datos) "
                    "y DatabaseSigLevel"
                )
        if db_override_level in ("never",):
            reasons.append("base de datos de repositorio sin verificación (Never)")
        if db_override_trust == "trustall":
            reasons.append("confianza de base de datos TrustAll (se exige TrustedOnly)")

    effective_pkg_level = pkg_level or base_level or "optional"
    effective_pkg_trust = pkg_trust or base_trust or "trustedonly"
    effective_db_level = (
        db_override_level or db_level or base_level or "optional"
    )
    effective_db_trust = (
        db_override_trust or db_trust or base_trust or "trustedonly"
    )

    if effective_pkg_level != "required":
        reasons.append(
            f"nivel de firma de paquetes efectivo {effective_pkg_level!r}; se exige 'Required'"
        )
    if effective_pkg_trust != "trustedonly":
        reasons.append("confianza de paquetes TrustAll (se exige TrustedOnly)")
    if effective_db_level == "never":
        reasons.append("base de datos de repositorio sin verificación (Never)")
    if effective_db_trust != "trustedonly":
        reasons.append("confianza de base de datos TrustAll (se exige TrustedOnly)")

    # Deduplicar preservando orden.
    unique: list[str] = []
    for reason in reasons:
        if reason not in unique:
            unique.append(reason)
    return (not unique), unique


def _expand_include(value: str, base_dir: Path) -> list[Path]:
    raw = value.strip()
    if not raw:
        return []
    pattern = raw if os.path.isabs(raw) else str(base_dir / raw)
    matches = sorted(glob.glob(pattern))
    return [Path(match) for match in matches]


def evaluate_pacman_conf(path: str | os.PathLike = "/etc/pacman.conf") -> dict:
    """Parsea pacman.conf (incluyendo Include) y evalúa firmas/estructura por repo."""
    conf_path = Path(path)
    result: dict = {
        "path": str(conf_path),
        "present": False,
        "repos": [],
        "options": {
            "siglevel": "",
            "localfilesiglevel": "",
            "remotefilesiglevel": "",
            "databasesiglevel": "",
            "gpgdir": "",
        },
        "includes": [],
        "mirrorlists": [],
        "errors": [],
        "warnings": [],
        "duplicates": [],
        "contradictions": [],
        "unknown_options": [],
        "hardened_overrides": [],
        "weakened_overrides": [],
        "keyring_path": "",
    }
    if not conf_path.is_file():
        result["errors"].append(f"no se pudo leer pacman.conf en {conf_path}")
        return result
    result["present"] = True
    repos: list[RepoEntry] = []
    repo_by_name: dict[str, RepoEntry] = {}
    options: dict[str, str] = result["options"]
    includes: list[str] = result["includes"]
    mirrorlists: list[str] = result["mirrorlists"]
    errors: list[str] = result["errors"]
    warnings: list[str] = result["warnings"]
    duplicates: list[str] = result["duplicates"]
    contradictions: list[str] = result["contradictions"]
    unknown_options: list[str] = result["unknown_options"]
    seen_values: dict[str, dict[str, str]] = {}

    def note_issue(kind: str, message: str, repo: RepoEntry | None = None) -> None:
        errors.append(message)
        if kind == "duplicate":
            duplicates.append(message)
        elif kind == "contradiction":
            contradictions.append(message)
        elif kind == "unknown":
            unknown_options.append(message)
        if repo is not None:
            repo.config_issues.append(message)

    def store_singleton(
        context_key: str,
        key: str,
        value: str,
        where: str,
        repo: RepoEntry | None = None,
    ) -> bool:
        """Registra clave singleton; devuelve True si es la primera aparición."""
        bucket = seen_values.setdefault(context_key, {})
        if key not in bucket:
            bucket[key] = value
            return True
        previous = bucket[key]
        if previous == value:
            note_issue(
                "duplicate",
                f"clave {key!r} duplicada con el mismo valor en {where}: {value!r}",
                repo,
            )
        else:
            note_issue(
                "contradiction",
                f"clave {key!r} contradictoria en {where}: {previous!r} vs {value!r}",
                repo,
            )
        return False

    def parse_file(file_path: Path, stack: tuple[str, ...], incoming_section) -> None:
        resolved = str(file_path.resolve())
        if resolved in stack:
            errors.append(
                f"Include circular detectado: {' -> '.join(stack + (resolved,))}"
            )
            return
        if len(stack) >= MAX_INCLUDE_DEPTH:
            errors.append(f"Include demasiado profundo en {file_path} (límite {MAX_INCLUDE_DEPTH})")
            return
        try:
            text = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            errors.append(f"no se pudo leer Include {file_path}: {exc}")
            return
        new_stack = stack + (resolved,)
        current = incoming_section
        for line_no, raw_line in enumerate(text.splitlines(), start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            where = f"{file_path}:{line_no}"
            if line.startswith("[") and line.endswith("]"):
                name = line[1:-1].strip()
                if not name:
                    note_issue("unknown", f"sección vacía en {where}")
                    continue
                if name.lower() == "options":
                    current = ("options", None)
                    continue
                if name in repo_by_name:
                    entry = repo_by_name[name]
                    note_issue(
                        "duplicate",
                        f"sección [{name}] duplicada en {where}",
                        entry,
                    )
                    current = ("repo", entry)
                    continue
                entry = RepoEntry(name=name)
                repos.append(entry)
                repo_by_name[name] = entry
                current = ("repo", entry)
                continue
            if "=" not in line:
                key_lower = line.lower()
                if current is not None and current[0] == "options":
                    if key_lower in KNOWN_BOOL_OPTIONS:
                        store_singleton("options", key_lower, "true", where)
                    else:
                        note_issue(
                            "unknown",
                            f"opción desconocida en [options] ({where}): {line!r}",
                        )
                    continue
                if current is not None and current[0] == "repo":
                    note_issue(
                        "unknown",
                        f"directiva sin valor u opción desconocida en [{current[1].name}] "
                        f"({where}): {line!r}",
                        current[1],
                    )
                else:
                    note_issue(
                        "unknown",
                        f"directiva fuera de sección o desconocida ({where}): {line!r}",
                    )
                continue
            key, value = line.split("=", 1)
            key_lower = key.strip().lower()
            value = value.strip()
            if not key_lower:
                note_issue("unknown", f"directiva sin clave en {where}")
                continue
            if key_lower == "include":
                targets = _expand_include(value, file_path.parent)
                if not targets:
                    errors.append(
                        f"Include sin coincidencias en {file_path}: {value}"
                    )
                    continue
                for target in targets:
                    if not target.is_file():
                        errors.append(f"Include inexistente: {target}")
                        continue
                    includes.append(str(target))
                    if current is not None and current[0] == "repo":
                        if str(target) not in mirrorlists:
                            mirrorlists.append(str(target))
                    parse_file(target, new_stack, current)
                continue
            if current is None:
                note_issue(
                    "unknown",
                    f"directiva fuera de sección ({where}): {key.strip()!r}",
                )
                continue
            if current[0] == "options":
                if key_lower not in KNOWN_OPTIONS:
                    note_issue(
                        "unknown",
                        f"opción desconocida en [options] ({where}): {key.strip()!r}={value!r}",
                    )
                    continue
                if not value:
                    errors.append(f"valor vacío para {key_lower} en {where}")
                first = store_singleton("options", key_lower, value, where)
                if first:
                    if key_lower in (
                        "siglevel",
                        "localfilesiglevel",
                        "remotefilesiglevel",
                        "databasesiglevel",
                        "gpgdir",
                    ):
                        options[key_lower] = value
                continue
            # Sección de repositorio.
            entry: RepoEntry = current[1]
            if key_lower not in KNOWN_REPO_KEYS:
                note_issue(
                    "unknown",
                    f"opción desconocida en [{entry.name}] ({where}): "
                    f"{key.strip()!r}={value!r}",
                    entry,
                )
                continue
            context_key = f"repo:{entry.name}"
            if key_lower == "server":
                if not value:
                    note_issue(
                        "contradiction",
                        f"[{entry.name}]: Server vacío en {where}",
                        entry,
                    )
                    continue
                if value in entry.servers:
                    note_issue(
                        "duplicate",
                        f"[{entry.name}]: Server duplicado {value!r} en {where}",
                        entry,
                    )
                    continue
                entry.servers.append(value)
                continue
            if key_lower in ("siglevel", "databasesiglevel"):
                if not value:
                    note_issue(
                        "contradiction",
                        f"[{entry.name}]: {key.strip()} vacío en {where}",
                        entry,
                    )
                    continue
                first = store_singleton(context_key, key_lower, value, where, entry)
                if first:
                    if key_lower == "siglevel":
                        entry.siglevel = value
                    else:
                        entry.database_siglevel = value
                continue
            # Usage/CacheServer: singleton validado y detectado si se duplica/contradice.
            store_singleton(context_key, key_lower, value, where, entry)

    parse_file(conf_path, (), None)

    global_sig = options.get("siglevel", "")
    global_db = options.get("databasesiglevel", "")
    global_secure, global_reasons = evaluate_siglevel(
        global_sig, source="global", database_siglevel=global_db or None
    )
    if (global_sig or global_db) and not global_secure:
        message = (
            "opciones globales [options] SigLevel/DatabaseSigLevel inseguras: "
            + "; ".join(global_reasons)
        )
        if message not in errors:
            errors.append(message)
    for option_key, label in (
        ("localfilesiglevel", "LocalFileSigLevel"),
        ("remotefilesiglevel", "RemoteFileSigLevel"),
    ):
        option_value = options.get(option_key, "")
        if not option_value:
            continue
        option_secure, option_reasons = evaluate_siglevel(option_value)
        if not option_secure:
            message = (
                f"[options] {label} inseguro/inválido: "
                + "; ".join(option_reasons)
            )
            if message not in errors:
                errors.append(message)
    hardened: list[str] = result["hardened_overrides"]
    weakened: list[str] = result["weakened_overrides"]
    for repo in repos:
        own_sig = repo.siglevel
        own_db = repo.database_siglevel
        effective_sig = own_sig or global_sig
        sig_source = (
            "repo" if own_sig else "global" if global_sig else "default"
        )
        effective_db = own_db or global_db
        db_source = (
            "repo" if own_db else "global" if global_db else "none"
        )
        repo.inherited_siglevel = global_sig
        repo.effective_siglevel = effective_sig
        repo.siglevel_source = sig_source
        repo.effective_database_siglevel = effective_db
        repo.database_siglevel_source = db_source
        eval_sig = effective_sig
        if own_db and not own_sig:
            # DatabaseSigLevel propio del repo sustituye la parte de BD heredada
            # de [options]; las contradicciones solo aplican al mismo ámbito.
            eval_sig = _strip_database_tokens(effective_sig)
        secure, reasons = evaluate_siglevel(
            eval_sig,
            source=sig_source,
            database_siglevel=effective_db or None,
        )
        if not repo.servers:
            message = f"[{repo.name}]: sin Server declarado (revisa Include/mirrorlist)"
            errors.append(message)
            if message not in repo.config_issues:
                repo.config_issues.append(message)
        for reason in reasons:
            if "contradicción" in reason.lower():
                message = f"[{repo.name}]: {reason}"
                if message not in contradictions:
                    contradictions.append(message)
                if message not in errors:
                    errors.append(message)
        for issue in repo.config_issues:
            reason = f"configuración inválida/contradictoria: {issue}"
            if reason not in reasons:
                reasons.append(reason)
        repo.secure = bool(secure and not repo.config_issues)
        repo.insecure_reasons = reasons
        override = "none"
        if own_sig or own_db:
            if secure and not global_secure:
                override = "hardened"
            elif not secure and global_secure:
                override = "weakened"
            elif own_db:
                own_strength = _db_strength(eval_sig, own_db)
                global_strength = _db_strength(global_sig, global_db)
                if secure and own_strength > global_strength:
                    override = "hardened"
                elif own_strength < global_strength:
                    override = "weakened"
                else:
                    override = "unchanged"
            else:
                override = "unchanged"
            if override == "hardened":
                hardened.append(repo.name)
            elif override == "weakened":
                weakened.append(repo.name)
        repo.override = override

    result["repos"] = repos
    result["includes"] = includes
    result["mirrorlists"] = mirrorlists
    result["options"] = options
    result["keyring_path"] = options.get("gpgdir", "")
    return result


def parse_pacman_conf(path: str = "/etc/pacman.conf") -> list[RepoEntry]:
    return evaluate_pacman_conf(path)["repos"]


def repo_summary(
    pacman_conf: str = "/etc/pacman.conf",
    local_repo: str = "/opt/zankouria/repo",
    keyring: str = "/etc/pacman.d/gnupg",
    dev_key: str = "/usr/share/zankouria/keys/zankouria-dev.gpg",
) -> dict[str, object]:
    evaluated = evaluate_pacman_conf(pacman_conf)
    repos: list[RepoEntry] = evaluated["repos"]
    names = [repo.name for repo in repos]
    zankouria = next((repo for repo in repos if repo.name == "zankouria"), None)
    multilib_repo = next((repo for repo in repos if repo.name == "multilib"), None)
    insecure = [repo.name for repo in repos if not repo.secure]
    insecure_details = {
        repo.name: list(repo.insecure_reasons)
        for repo in repos
        if not repo.secure
    }
    errors = list(evaluated["errors"])
    conf_keyring = str(evaluated.get("keyring_path") or "")
    keyring_path = conf_keyring or keyring
    keyring_dir = Path(keyring_path)
    keyring_present = keyring_dir.is_dir()
    try:
        keyring_files = (
            sorted(item.name for item in keyring_dir.iterdir())
            if keyring_present
            else []
        )
    except OSError:
        keyring_files = []
    multilib = {
        "configured": multilib_repo is not None,
        "secure": multilib_repo.secure if multilib_repo is not None else None,
        "effective_siglevel": (
            multilib_repo.effective_siglevel if multilib_repo is not None else ""
        ),
        "siglevel_source": (
            multilib_repo.siglevel_source if multilib_repo is not None else ""
        ),
    }
    return {
        "repos": repos,
        "names": names,
        "present": evaluated["present"],
        "includes": evaluated["includes"],
        "mirrorlists": evaluated.get("mirrorlists", []),
        "parse_errors": errors,
        "warnings": evaluated.get("warnings", []),
        "duplicates": evaluated.get("duplicates", []),
        "contradictions": evaluated.get("contradictions", []),
        "unknown_options": evaluated.get("unknown_options", []),
        "hardened_overrides": evaluated.get("hardened_overrides", []),
        "weakened_overrides": evaluated.get("weakened_overrides", []),
        "insecure": insecure,
        "insecure_details": insecure_details,
        "ok": bool(
            evaluated["present"] and not errors and not insecure
        ),
        "zankouria_configured": zankouria is not None,
        "zankouria_siglevel": (
            zankouria.effective_siglevel if zankouria else ""
        ),
        "options": evaluated["options"],
        "keyring_path": keyring_path,
        "keyring_configured": bool(conf_keyring),
        "keyring_files": keyring_files,
        "multilib": multilib,
        "local_repo": Path(local_repo).is_dir(),
        "local_repo_path": str(local_repo),
        "keyring": keyring_present,
        "dev_key": Path(dev_key).is_file(),
    }
