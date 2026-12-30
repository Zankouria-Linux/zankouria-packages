"""Utilidades compartidas por las pruebas unitarias de perfiles/CLI."""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages/tools/zankouria-cli"))

from zankourialib import system  # noqa: E402

BASE_PACKAGES = {
    "base",
    "linux",
    "mkinitcpio",
    "systemd",
    "pacman",
    "networkmanager",
    "wpa_supplicant",
    "bluez",
    "bluez-utils",
    "plasma-nm",
    "bluedevil",
    "sudo",
    "zankouria-base",
    "zankouria-cli",
    "linux-firmware",
    "firefox",
}


def make_info(**overrides):
    base = dict(
        distro="Zankouria Linux 0.1 (Alpha)",
        version="0.1.0",
        kernel="7.3.0",
        arch="x86_64",
        cpu="CPU X",
        cores=8,
        memory_total=16 * 1024**3,
        memory_available=8 * 1024**3,
        storage_total=200 * 1024**3,
        storage_free=150 * 1024**3,
        desktop="KDE",
        session="wayland",
        pacman="Pacman v7",
        plasma="plasmashell 6.5",
        gpus=[
            {
                "vendor": "NVIDIA",
                "vendor_id": "0x10de",
                "device_id": "0x2684",
                "driver": "nvidia",
                "path": "card0",
            }
        ],
    )
    base.update(overrides)
    return system.SystemInfo(**base)


def repo_data(names=None, insecure=None, parse_errors=None, include_repos=True):
    names = list(names if names is not None else ["core", "extra"])
    data = {
        "names": names,
        "insecure": list(insecure or []),
        "insecure_details": {name: ["TrustAll"] for name in (insecure or [])},
        "parse_errors": list(parse_errors or []),
        "includes": [],
        "ok": not (insecure or parse_errors),
        "zankouria_configured": "zankouria" in names,
        "local_repo": False,
        "keyring": True,
        "dev_key": False,
    }
    if include_repos:
        from zankourialib.repo import RepoEntry

        data["repos"] = [
            RepoEntry(
                name=name,
                servers=[f"https://mirror.invalid/{name}"],
                siglevel="Required DatabaseOptional",
                effective_siglevel="Required DatabaseOptional",
                siglevel_source="global",
                secure=name not in (insecure or []),
                insecure_reasons=["TrustAll"] if name in (insecure or []) else [],
            )
            for name in names
        ]
    return data


def catalog_entry(name, source="extra", license_class="FOSS", license_raw=None, size=1024):
    return {
        "name": name,
        "source": source,
        "license_class": license_class,
        "license_raw": license_raw or ["MIT"],
        "version_checked": "1.0-1",
        "checked_at": "2026-12-17",
        "url": f"https://archlinux.org/packages/{source}/x86_64/{name}/",
        "installed_size_bytes": size,
        "notes": "fixture",
    }


def pkg(name, source="extra", license_class="FOSS", role="required", **extra):
    data = {
        "name": name,
        "source": source,
        "license_class": license_class,
        "role": role,
        "dependencies": [],
        "hardware_conditions": [],
        "justification": f"Herramienta de prueba {name}.",
    }
    data.update(extra)
    return data


def hardware(**overrides):
    data = {
        "architectures": ["x86_64"],
        "min_ram_gb": 1,
        "min_disk_gb": 4,
        "requires_gpu": False,
        "gpu_vendors": [],
        "notes": [],
    }
    data.update(overrides)
    return data


def base_profile():
    return {
        "schema_version": "1.0",
        "id": "base",
        "name": "Base",
        "description": "Sistema base mínimo.",
        "kind": "base",
        "default_enabled": True,
        "depends_on": [],
        "conflicts_with": [],
        "packages": [pkg("base", "core"), pkg("zankouria-base", "zankouria")],
        "hardware_requirements": hardware(),
        "warnings": [],
        "documentation": ["profiles/README.md"],
    }


def development_profile():
    return {
        "schema_version": "1.0",
        "id": "development",
        "name": "Development",
        "description": "Herramientas de desarrollo.",
        "kind": "development",
        "default_enabled": False,
        "depends_on": ["base"],
        "conflicts_with": [],
        "packages": [
            pkg("git", "extra", justification="Control de versiones."),
            pkg("python", "core", justification="Intérprete Python."),
            pkg("python-pytest", "extra", role="recommended", justification="Pruebas."),
            pkg("gcc", "extra", role="optional", justification="Compilador opcional."),
        ],
        "hardware_requirements": hardware(min_ram_gb=4, min_disk_gb=10),
        "warnings": [],
        "documentation": ["profiles/README.md"],
    }


class ProfileFixture:
    """Raíz temporal de perfiles con copia real del validador central."""

    def __init__(self, *, with_real_profiles=False):
        self._tmp = tempfile.TemporaryDirectory(prefix="zankouria-cli-test-")
        self.base = Path(self._tmp.name)
        self.root = self.base / "profiles"
        if with_real_profiles:
            shutil.copytree(ROOT / "profiles", self.root)
        else:
            (self.root / "catalog").mkdir(parents=True)
            shutil.copy2(
                ROOT / "profiles" / "validate_profiles.py",
                self.root / "validate_profiles.py",
            )
            self.write_catalog()

    def cleanup(self):
        self._tmp.cleanup()

    @property
    def state_dir(self):
        path = self.base / "state"
        return path

    @property
    def selection_file(self):
        return self.base / "profile-selection.json"

    def write_catalog(self, extra_entries=None, replace=None):
        entries = [
            catalog_entry("base", "core"),
            catalog_entry("zankouria-base", "zankouria"),
            catalog_entry("git", "extra"),
            catalog_entry("python", "core"),
            catalog_entry("python-pytest", "extra"),
            catalog_entry("gcc", "extra"),
            catalog_entry("python-pip", "extra"),
            catalog_entry("multilib-pkg", "multilib"),
            catalog_entry("lib32-tool", "multilib"),
            catalog_entry("upstream-tool", "upstream"),
            catalog_entry("nvidia-open-dkms", "extra", "Mixed", ["MIT", "GPL-2.0-only"]),
            catalog_entry("nvidia-utils", "extra", "Proprietary", ["LicenseRef-NVIDIA"]),
            catalog_entry("cuda", "extra", "Proprietary", ["LicenseRef-NVIDIA"]),
            catalog_entry("mixed-pkg", "extra", "Mixed", ["MIT", "LicenseRef-NoLibre"]),
            catalog_entry("proprietary-pkg", "extra", "Proprietary", ["LicenseRef-Propietaria"]),
            catalog_entry("python-pytorch", "extra", "Mixed", ["MIT", "LicenseRef-Intel"]),
            catalog_entry("steam", "multilib", "Proprietary", ["LicenseRef-Steam"]),
        ]
        by_name = {}
        for entry in entries:
            by_name[entry["name"]] = entry
        if replace:
            for entry in replace:
                by_name[entry["name"]] = entry
        if extra_entries:
            for entry in extra_entries:
                by_name[entry["name"]] = entry
        data = {
            "schema_version": "1.0",
            "checked_at": "2026-12-17",
            "sources": [
                {
                    "name": "fixture",
                    "url": "https://archlinux.org/packages/",
                    "accessed": "2026-12-17",
                }
            ],
            "packages": list(by_name.values()),
        }
        (self.root / "catalog" / "verified-packages.yaml").write_text(
            yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )

    def write_profile(self, data, directory=None):
        target = self.root / (directory or data["id"])
        target.mkdir(parents=True, exist_ok=True)
        (target / "profile.yaml").write_text(
            yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8"
        )

    def write_base_and_dev(self):
        self.write_profile(base_profile())
        self.write_profile(development_profile())

    def write_state_raw(self, text):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        (self.state_dir / "state.json").write_text(text, encoding="utf-8")

    def write_selection(self, data):
        self.selection_file.write_text(
            json.dumps(data, ensure_ascii=False, indent=2)
            if not isinstance(data, str)
            else data,
            encoding="utf-8",
        )


def run_cli_main(argv, *, info=None, repo=None, installed=None, inputs=None,
                 backend=None, extra_patches=None, runner_factory=None):
    """Ejecuta cli.main con mocks de sistema/pacman/backend (sin sudo real)."""
    import builtins
    import contextlib
    import io
    from unittest import mock

    from zankourialib import cli, profiles

    info = info if info is not None else make_info()
    repo = repo if repo is not None else repo_data()
    state = {"installed": set(installed) if installed is not None else None}

    def fake_installed():
        if state["installed"] is None:
            return None
        return set(state["installed"])

    out, err = io.StringIO(), io.StringIO()
    if backend is None:
        if runner_factory is not None:
            runner = runner_factory(state)
        else:
            def runner(packages):
                if state["installed"] is not None:
                    state["installed"].update(packages)
                return {
                    "returncode": 0,
                    "stdout": "",
                    "stderr": "",
                    "interrupted": False,
                    "command": ["pacman", "-S", "--needed", "--noconfirm", "--", *packages],
                    "skipped": not packages,
                }
        backend = profiles.PacmanTransactionBackend(pacman_runner=runner)
    patches = [
        mock.patch.object(system, "collect", return_value=info),
        mock.patch.object(cli, "repo_summary", return_value=repo),
        mock.patch.object(profiles, "repo_summary", return_value=repo),
        mock.patch.object(profiles, "_installed_package_names", side_effect=fake_installed),
        mock.patch.object(profiles, "transaction_backend", return_value=backend),
    ]
    if extra_patches:
        patches.extend(extra_patches)
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        for patch in patches:
            patch.start()
        try:
            if inputs is not None:
                with mock.patch.object(builtins, "input", side_effect=inputs):
                    code = cli.main(argv)
            else:
                code = cli.main(argv)
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 2
        finally:
            for patch in reversed(patches):
                patch.stop()
    return code, out.getvalue(), err.getvalue(), state


def make_fake_runner(installed_state, *, returncode=0, stderr="", interrupted=False,
                     install_some=False):
    """Devuelve un runner pacman falso; registra llamadas en lista aparte."""
    calls = []

    def runner(packages):
        calls.append(list(packages))
        if install_some and packages:
            installed_state["installed"].update(packages[: max(1, len(packages) // 2)])
        elif returncode == 0 and not interrupted:
            installed_state["installed"].update(packages)
        return {
            "returncode": returncode,
            "stdout": "",
            "stderr": stderr,
            "interrupted": interrupted,
            "command": ["pacman", "-S", "--needed", "--noconfirm", "--", *packages],
            "skipped": not packages,
        }

    runner.calls = calls
    return runner
