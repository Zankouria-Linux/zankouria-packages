"""Punto de entrada de la CLI de Zankouria."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import doctor, gpu, system
from .repo import repo_summary
from .util import human_bytes, read_os_release

VERSION = "0.1.0"


def cmd_info() -> int:
    osr = read_os_release()
    print(f"{osr.get('PRETTY_NAME', 'Zankouria Linux')}")
    print(f"ID: {osr.get('ID', 'zankouria')}  ID_LIKE: {osr.get('ID_LIKE', 'arch')}")
    print("Base: Arch Linux (upstream)")
    print("Estado: alpha de desarrollo")
    return 0


def cmd_system_info() -> int:
    info = system.collect()
    rows = [
        ("Distribución", info.distro),
        ("Versión", info.version or "desconocida"),
        ("Kernel", info.kernel),
        ("Arquitectura", info.arch),
        ("CPU", f"{info.cpu} ({info.cores} hilos)"),
        ("Memoria", f"{human_bytes(info.memory_total)} total"),
        ("Almacenamiento", f"{human_bytes(info.storage_free)} libres de {human_bytes(info.storage_total)}"),
        ("Escritorio", info.desktop),
        ("Sesión", info.session),
        ("Pacman", info.pacman),
        ("GPUs", ", ".join(f"{d['vendor']} {d['device_id']}" for d in info.gpus) or "ninguna"),
    ]
    width = max(len(label) for label, _ in rows)
    for label, value in rows:
        print(f"{label.ljust(width)}  {value}")
    return 0


def cmd_doctor() -> int:
    output, code = doctor.report()
    print(output)
    print()
    print({0: "Estado: OK", 1: "Estado: DEGRADED", 2: "Estado: BROKEN"}[code])
    return code


def cmd_gpu_info() -> int:
    print(gpu.summary())
    return 0


def cmd_repo_status() -> int:
    data = repo_summary()
    print(f"Repositorios: {', '.join(data['names']) or 'ninguno'}")
    for repo in data["repos"]:
        print(f"- {repo.name}: {', '.join(repo.servers) or 'sin servidor'}")
        if repo.siglevel:
            print(f"  SigLevel: {repo.siglevel}")
    print(f"Repositorio local /opt/zankouria/repo: {'presente' if data['local_repo'] else 'ausente'}")
    print(f"Keyring pacman: {'presente' if data['keyring'] else 'ausente'}")
    print(f"Clave dev: {'presente' if data['dev_key'] else 'ausente'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="zankouria", description="Herramientas de Zankouria Linux")
    parser.add_argument("--version", action="version", version=f"zankouria {VERSION}")
    subs = parser.add_subparsers(dest="command")

    subs.add_parser("info", help="identidad de la distribución")

    system_parser = subs.add_parser("system", help="información del sistema")
    system_subs = system_parser.add_subparsers(dest="system_command")
    system_subs.add_parser("info", help="resumen del sistema")

    subs.add_parser("doctor", help="diagnóstico del sistema")

    gpu_parser = subs.add_parser("gpu", help="información de GPU")
    gpu_subs = gpu_parser.add_subparsers(dest="gpu_command")
    gpu_subs.add_parser("info", help="GPUs detectadas")

    repo_parser = subs.add_parser("repo", help="estado de repositorios")
    repo_subs = repo_parser.add_subparsers(dest="repo_command")
    repo_subs.add_parser("status", help="repositorios y firmas")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "info":
        return cmd_info()
    if args.command == "system" and args.system_command == "info":
        return cmd_system_info()
    if args.command == "doctor":
        return cmd_doctor()
    if args.command == "gpu" and args.gpu_command == "info":
        return cmd_gpu_info()
    if args.command == "repo" and args.repo_command == "status":
        return cmd_repo_status()

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
