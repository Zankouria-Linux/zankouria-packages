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
            current = RepoEntry(name=line[1:-1])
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


def repo_summary(path: str = "/etc/pacman.conf") -> dict[str, object]:
    repos = parse_pacman_conf(path)
    names = [repo.name for repo in repos]
    zankouria = next((repo for repo in repos if repo.name == "zankouria"), None)
    return {
        "repos": repos,
        "names": names,
        "zankouria_configured": zankouria is not None,
        "zankouria_siglevel": zankouria.siglevel if zankouria else "",
        "local_repo": Path("/opt/zankouria/repo").is_dir(),
        "keyring": Path("/etc/pacman.d/gnupg").is_dir(),
        "dev_key": Path("/usr/share/zankouria/keys/zankouria-dev.gpg").is_file(),
    }
