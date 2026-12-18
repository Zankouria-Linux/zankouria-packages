"""Estado de repositorios y evaluación de firmas de pacman.conf.

Resuelve `Include` (rutas absolutas/relativas y globs, con detección de ciclos)
y evalúa `SigLevel` efectivo por repositorio (repo o [options]). No modifica
nunca pacman.conf ni desactiva firmas.
"""

from __future__ import annotations

import glob
import os
from dataclasses import dataclass, field
from pathlib import Path

from .util import read_text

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
    "databasenevery",
    "databasetrustall",
    "databasetrustedonly",
}


@dataclass
class RepoEntry:
    name: str
    servers: list[str] = field(default_factory=list)
    siglevel: str = ""
    effective_siglevel: str = ""
    siglevel_source: str = ""
    secure: bool = True
    insecure_reasons: list[str] = field(default_factory=list)


def evaluate_siglevel(text: str, *, source: str = "repo") -> tuple[bool, list[str]]:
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
    if any(token in ("never", "packagenever", "databasenevery") for token in lowered):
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
        elif token == "databasenevery":
            db_level = "never"
        elif token == "databasetrustall":
            db_trust = "trustall"
        elif token == "databasetrustedonly":
            db_trust = "trustedonly"

    effective_pkg_level = pkg_level or base_level or "optional"
    effective_pkg_trust = pkg_trust or base_trust or "trustedonly"
    effective_db_level = db_level or base_level or "optional"
    effective_db_trust = db_trust or base_trust or "trustedonly"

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
    """Parsea pacman.conf (incluyendo Include) y evalúa firmas por repo."""
    conf_path = Path(path)
    result: dict = {
        "path": str(conf_path),
        "present": False,
        "repos": [],
        "options": {"siglevel": "", "localfilesiglevel": "", "remotefilesiglevel": ""},
        "includes": [],
        "errors": [],
    }
    if not conf_path.is_file():
        result["errors"].append(f"no se pudo leer pacman.conf en {conf_path}")
        return result
    result["present"] = True
    repos: list[RepoEntry] = []
    options: dict[str, str] = result["options"]
    includes: list[str] = []
    errors: list[str] = result["errors"]
    current_repo: RepoEntry | None = None
    in_options = False

    def parse_file(file_path: Path, stack: tuple[str, ...]) -> None:
        nonlocal current_repo, in_options
        resolved = str(file_path.resolve())
        if resolved in stack:
            errors.append(f"Include circular detectado: {' -> '.join(stack + (resolved,))}")
            return
        try:
            text = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            errors.append(f"no se pudo leer Include {file_path}: {exc}")
            return
        new_stack = stack + (resolved,)
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("[") and line.endswith("]"):
                name = line[1:-1].strip()
                if name.lower() == "options":
                    in_options = True
                    current_repo = None
                else:
                    in_options = False
                    current_repo = RepoEntry(name=name)
                    repos.append(current_repo)
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key_lower = key.strip().lower()
            value = value.strip()
            if key_lower == "include":
                targets = _expand_include(value, file_path.parent)
                if not targets:
                    errors.append(f"Include sin coincidencias en {file_path}: {value}")
                    continue
                for target in targets:
                    if not target.is_file():
                        errors.append(f"Include inexistente: {target}")
                        continue
                    includes.append(str(target))
                    parse_file(target, new_stack)
                continue
            if in_options:
                if key_lower == "siglevel":
                    options["siglevel"] = value
                elif key_lower == "localfilesiglevel":
                    options["localfilesiglevel"] = value
                elif key_lower == "remotefilesiglevel":
                    options["remotefilesiglevel"] = value
                continue
            if current_repo is None:
                continue
            if key_lower == "server":
                current_repo.servers.append(value)
            elif key_lower == "siglevel":
                current_repo.siglevel = value

    parse_file(conf_path, ())
    global_sig = options.get("siglevel", "")
    for repo in repos:
        if repo.siglevel:
            repo.effective_siglevel = repo.siglevel
            repo.siglevel_source = "repo"
        elif global_sig:
            repo.effective_siglevel = global_sig
            repo.siglevel_source = "global"
        else:
            repo.effective_siglevel = ""
            repo.siglevel_source = "default"
        secure, reasons = evaluate_siglevel(repo.effective_siglevel, source=repo.siglevel_source)
        repo.secure = secure
        repo.insecure_reasons = reasons
    result["repos"] = repos
    result["includes"] = includes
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
    insecure = [repo.name for repo in repos if not repo.secure]
    insecure_details = {repo.name: list(repo.insecure_reasons) for repo in repos if not repo.secure}
    errors = list(evaluated["errors"])
    return {
        "repos": repos,
        "names": names,
        "present": evaluated["present"],
        "includes": evaluated["includes"],
        "parse_errors": errors,
        "insecure": insecure,
        "insecure_details": insecure_details,
        "ok": bool(evaluated["present"] and not errors and not insecure),
        "zankouria_configured": zankouria is not None,
        "zankouria_siglevel": zankouria.effective_siglevel if zankouria else "",
        "local_repo": Path(local_repo).is_dir(),
        "keyring": Path(keyring).is_dir(),
        "dev_key": Path(dev_key).is_file(),
    }
