"""Estado de repositorios y firmas de pacman."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .util import read_text


@dataclass
class RepoEntry:
    name: str
    servers: list[str] = field(default_factory=list)
    siglevel: str = ""


def parse_pacman_conf(path: str = "/etc/pacman.conf") -> list[RepoEntry]:
    repos: list[RepoEntry] = []
    current: RepoEntry | None = None
    for raw in read_text(path).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1]
            # [options] no es un repositorio: no tiene servidores.
            current = None if name.lower() == "options" else RepoEntry(name=name)
            if current is not None:
                repos.append(current)
            continue
        if current is None:
            continue
        if line.lower().startswith("server"):
            _, value = line.split("=", 1)
            current.servers.append(value.strip())
        elif line.lower().startswith("siglevel"):
            _, value = line.split("=", 1)
            current.siglevel = value.strip()
    return repos


def repo_summary(
    pacman_conf: str = "/etc/pacman.conf",
    local_repo: str = "/opt/zankouria/repo",
    keyring: str = "/etc/pacman.d/gnupg",
    dev_key: str = "/usr/share/zankouria/keys/zankouria-dev.gpg",
) -> dict[str, object]:
    repos = parse_pacman_conf(pacman_conf)
    names = [repo.name for repo in repos]
    zankouria = next((repo for repo in repos if repo.name == "zankouria"), None)
    return {
        "repos": repos,
        "names": names,
        "zankouria_configured": zankouria is not None,
        "zankouria_siglevel": zankouria.siglevel if zankouria else "",
        "local_repo": Path(local_repo).is_dir(),
        "keyring": Path(keyring).is_dir(),
        "dev_key": Path(dev_key).is_file(),
    }
