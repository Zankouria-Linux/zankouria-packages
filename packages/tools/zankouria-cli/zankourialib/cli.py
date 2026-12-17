"""Punto de entrada de la CLI de Zankouria."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import doctor, gpu, profiles, system, welcome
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
    gpus = ", ".join(
        f"{item['vendor']} {item['device_id']} ({item.get('driver') or 'sin driver'})"
        for item in info.gpus
    ) or "ninguna"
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
        ("Plasma", info.plasma or "no disponible"),
        ("Pacman", info.pacman),
        ("GPUs", gpus),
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


def cmd_welcome(args) -> int:
    try:
        data = welcome.collect(getattr(args, "profiles_dir", None))
    except Exception as exc:  # welcome no debe romper ante entorno ausente
        print(f"No se pudo completar la bienvenida: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(welcome.render(data))
    return 0


def _profile_error(exc: profiles.ProfileError, as_json: bool = False) -> int:
    print(f"ERROR[{exc.code}]: {exc.message}", file=sys.stderr)
    if as_json:
        print(
            json.dumps(
                profiles.format_resolved_json_error(exc),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
    return 1


def cmd_profile_list(args) -> int:
    as_json = getattr(args, "json", False)
    try:
        items = profiles.list_profiles(args.profiles_dir)
    except profiles.ProfileError as exc:
        return _profile_error(exc, as_json)
    if as_json:
        print(json.dumps({"ok": True, "profiles": items}, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(profiles.format_profile_list(items))
    return 0


def cmd_profile_show(args) -> int:
    as_json = getattr(args, "json", False)
    try:
        profile = profiles.get_profile(args.profiles_dir, args.profile_id)
    except profiles.ProfileError as exc:
        return _profile_error(exc, as_json)
    if as_json:
        print(json.dumps({"ok": True, "profile": profile}, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(profiles.format_profile_detail(profile))
    return 0


def cmd_profile_check(args) -> int:
    as_json = getattr(args, "json", False)
    try:
        result = profiles.check_profiles(
            args.profiles_dir,
            args.profile_ids,
            system.collect(),
            repo_data=repo_summary(),
        )
    except profiles.ProfileError as exc:
        return _profile_error(exc, as_json)
    if as_json:
        payload = dict(result["resolved"])
        payload["ok"] = result["ok"]
        payload["issues"] = result["issues"]
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(profiles.format_check_result(result))
    return 0 if result["ok"] else 1


def cmd_profile_plan(args) -> int:
    as_json = getattr(args, "json", False)
    try:
        plan = profiles.plan_profiles(
            args.profiles_dir,
            args.profile_ids,
            system.collect(),
            repo_data=repo_summary(),
        )
    except profiles.ProfileError as exc:
        return _profile_error(exc, as_json)
    if as_json:
        payload = dict(plan["resolved"])
        payload["ok"] = plan["ok"]
        for key in (
            "issues",
            "installed_known",
            "already_installed",
            "to_install",
            "commands",
            "has_changes",
        ):
            payload[key] = plan[key]
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(profiles.format_plan(plan))
    return 0 if plan["ok"] else 1


def cmd_profile_install(args) -> int:
    try:
        plan = profiles.plan_profiles(
            args.profiles_dir,
            args.profile_ids,
            system.collect(),
            repo_data=repo_summary(),
        )
    except profiles.ProfileError as exc:
        return _profile_error(exc, False)
    print(profiles.format_plan(plan))
    if not plan["ok"]:
        print("Instalación rechazada: el perfil no es compatible o tiene errores; no se aplicó ningún cambio.")
        return 1
    if not plan["has_changes"]:
        print("Sin cambios que aplicar: todos los paquetes pacman del plan ya están instalados.")
        return 0
    print()
    try:
        answer = input("¿Aplicar el plan en modo seco/estratégico? [s/N]: ")
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer.strip().lower() not in ("s", "si", "sí"):
        print("Operación cancelada por el usuario; no se realizó ningún cambio.")
        return 1
    backend = profiles.StrategicBackend()
    try:
        result = backend.apply(plan, confirmed=True)
    except profiles.ProfileError as exc:
        print(f"ERROR[{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    print(f"Backend: {result['backend']} · modo: {result['mode']}")
    print(result["message"])
    for command in result["commands"]:
        print(f"Comando previsto (NO ejecutado): {command}")
    print("Cambios aplicados: 0 (no se ejecutaron comandos ni se escribió en el sistema).")
    return 0


def cmd_profile_installed(args) -> int:
    as_json = getattr(args, "json", False)
    try:
        state_dir = profiles.state_dir_path(getattr(args, "state_dir", None))
        report = profiles.installed_report(
            args.profiles_dir, state_dir=state_dir
        )
    except profiles.ProfileError as exc:
        return _profile_error(exc, as_json)
    if as_json:
        print(
            json.dumps(
                {"ok": True, "state_dir": state_dir, "profiles": report},
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
    else:
        print(profiles.format_installed_report(report, state_dir))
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

    welcome_parser = subs.add_parser(
        "welcome", help="bienvenida de primer arranque (solo lectura)"
    )
    welcome_parser.add_argument("--json", action="store_true", help="salida JSON estructurada")
    welcome_parser.add_argument("--profiles-dir", default=None, help="directorio de perfiles")

    profile_parser = subs.add_parser("profile", help="perfiles disponibles y planificación")
    profile_subs = profile_parser.add_subparsers(dest="profile_command")

    p_list = profile_subs.add_parser("list", help="listar perfiles disponibles")
    p_list.add_argument("--json", action="store_true", help="salida JSON")
    p_list.add_argument("--profiles-dir", default=None, help="directorio de perfiles")

    p_show = profile_subs.add_parser("show", help="detalle de un perfil")
    p_show.add_argument("profile_id", help="id del perfil")
    p_show.add_argument("--json", action="store_true", help="salida JSON")
    p_show.add_argument("--profiles-dir", default=None, help="directorio de perfiles")

    p_check = profile_subs.add_parser("check", help="comprobar compatibilidad y conflictos")
    p_check.add_argument("profile_ids", nargs="+", help="ids de perfiles")
    p_check.add_argument("--json", action="store_true", help="salida JSON")
    p_check.add_argument("--profiles-dir", default=None, help="directorio de perfiles")

    p_plan = profile_subs.add_parser("plan", help="previsualizar paquetes y cambios")
    p_plan.add_argument("profile_ids", nargs="+", help="ids de perfiles")
    p_plan.add_argument("--json", action="store_true", help="salida JSON")
    p_plan.add_argument("--profiles-dir", default=None, help="directorio de perfiles")

    p_install = profile_subs.add_parser("install", help="plan con confirmación y backend seco")
    p_install.add_argument("profile_ids", nargs="+", help="ids de perfiles")
    p_install.add_argument("--profiles-dir", default=None, help="directorio de perfiles")

    p_installed = profile_subs.add_parser("installed", help="consultar perfiles instalados")
    p_installed.add_argument("--json", action="store_true", help="salida JSON")
    p_installed.add_argument("--profiles-dir", default=None, help="directorio de perfiles")
    p_installed.add_argument("--state-dir", default=None, help="directorio de estado local")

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
    if args.command == "welcome":
        return cmd_welcome(args)
    if args.command == "profile":
        if args.profile_command == "list":
            return cmd_profile_list(args)
        if args.profile_command == "show":
            return cmd_profile_show(args)
        if args.profile_command == "check":
            return cmd_profile_check(args)
        if args.profile_command == "plan":
            return cmd_profile_plan(args)
        if args.profile_command == "install":
            return cmd_profile_install(args)
        if args.profile_command == "installed":
            return cmd_profile_installed(args)

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
