"""Punto de entrada de la CLI de Zankouria."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import doctor, gpu, profiles, system, welcome
from .repo import repo_summary
from .util import human_bytes, read_os_release

VERSION = "0.1.0"


def _profile_error(exc: profiles.ProfileError, as_json: bool = False, exit_code: int = 1) -> int:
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
    return exit_code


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
    network = system.network_interfaces()
    network_text = ", ".join(
        f"{item['name']} ({item.get('state', 'unknown')})" for item in network
    ) or "ninguna"
    rows = [
        ("Distribución", info.distro),
        ("Versión", info.version or "desconocida"),
        ("Kernel", info.kernel),
        ("Arquitectura", info.arch),
        ("CPU", f"{info.cpu} ({info.cores} hilos)"),
        ("Memoria", f"{human_bytes(info.memory_total)} total"),
        ("Almacenamiento", f"{human_bytes(info.storage_free)} libres de {human_bytes(info.storage_total)}"),
        ("Red", network_text),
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


def _fallback_doctor_report() -> dict:
    results = doctor.checks()
    code = doctor.worst_status(results)
    summary = {"OK": 0, "INFO": 0, "WARN": 0, "ERROR": 0}
    checks = []
    for index, item in enumerate(results):
        summary[item.status] = summary.get(item.status, 0) + 1
        checks.append(
            {
                "id": f"check-{index}",
                "name": item.name,
                "status": item.status,
                "detail": item.detail,
            }
        )
    return {
        "schema_version": "1.0",
        "status": {0: "OK", 1: "DEGRADED", 2: "BROKEN"}[code],
        "code": code,
        "summary": summary,
        "checks": checks,
    }


def cmd_doctor(args=None) -> int:
    as_json = bool(getattr(args, "json", False))
    if as_json:
        try:
            build_report = getattr(doctor, "build_report", None)
            report = build_report() if callable(build_report) else _fallback_doctor_report()
        except Exception as exc:
            report = {
                "schema_version": "1.0",
                "status": "BROKEN",
                "code": 2,
                "summary": {"OK": 0, "INFO": 0, "WARN": 0, "ERROR": 1},
                "checks": [],
                "error": f"{type(exc).__name__}: {exc}",
            }
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
        return int(report.get("code", 2))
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
    if data.get("includes"):
        print("Includes resueltos: " + ", ".join(data["includes"]))
    for repo in data["repos"]:
        print(f"- {repo.name}: {', '.join(repo.servers) or 'sin servidor'}")
        sig = repo.effective_siglevel or repo.siglevel or "(sin SigLevel)"
        state = "OK" if repo.secure else "INSEGURA"
        print(f"  SigLevel efectivo ({repo.siglevel_source or 'config'}): {sig} — firmas: {state}")
        for reason in repo.insecure_reasons:
            print(f"    - {reason}")
    for error in data.get("parse_errors", []):
        print(f"ERROR de configuración pacman.conf: {error}", file=sys.stderr)
    print(f"Repositorio local /opt/zankouria/repo: {'presente' if data['local_repo'] else 'ausente'}")
    print(f"Keyring pacman: {'presente' if data['keyring'] else 'ausente'}")
    print(f"Clave dev: {'presente (solo desarrollo; no ancla de producción)' if data['dev_key'] else 'ausente'}")
    if data.get("parse_errors") or data.get("insecure"):
        print("Estado de repositorios/firmas: INSEGURO o inválido; no se asume verificación correcta.")
        return 1
    print("Estado de repositorios/firmas: OK")
    return 0


def cmd_welcome(args) -> int:
    try:
        data = welcome.collect(
            getattr(args, "profiles_root", None),
            state_dir=getattr(args, "state_dir", None),
            selection_file=getattr(args, "selection_file", None),
        )
    except profiles.ProfileError as exc:
        return _profile_error(exc, bool(getattr(args, "json", False)))
    except Exception as exc:  # welcome no debe romper ante entorno ausente
        print(f"No se pudo completar la bienvenida: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(welcome.render(data))
    return 0


def cmd_profile_list(args) -> int:
    as_json = getattr(args, "json", False)
    root = getattr(args, "profiles_root", None)
    state_dir = getattr(args, "state_dir", None)
    selection_file = getattr(args, "selection_file", None)
    try:
        items = profiles.list_profiles(
            root=root,
            state_dir=state_dir,
            installed_packages=profiles._installed_package_names(),
            selection_file=selection_file,
        )
        v, pdir, catalog, profile_map = profiles.load_assets(root)
        pending = profiles.read_pending_selection(
            root=root, selection_file=selection_file, profiles=profile_map
        )
    except profiles.ProfileError as exc:
        return _profile_error(exc, as_json)
    if as_json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "profiles_root": str(pdir),
                    "profiles": items,
                    "pending_selection": pending,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
    else:
        print(profiles.format_profile_list(items, str(pdir), pending=pending))
    return 0


def cmd_profile_show(args) -> int:
    as_json = getattr(args, "json", False)
    root = getattr(args, "profiles_root", None)
    try:
        profile = profiles.get_profile(
            root=root,
            profile_id=args.profile_id,
            state_dir=getattr(args, "state_dir", None),
            installed_packages=profiles._installed_package_names(),
            selection_file=getattr(args, "selection_file", None),
        )
    except profiles.ProfileError as exc:
        return _profile_error(exc, as_json)
    if as_json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "profiles_root": profiles.profiles_root(root),
                    "profile": profile,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
    else:
        print(profiles.format_profile_detail(profile))
    return 0


def _build_plan_for_cli(args, *, installed: bool = True, include_optional=None):
    root = getattr(args, "profiles_root", None)
    if include_optional is None:
        include_optional = getattr(args, "include_optional", []) or []
    info = system.collect()
    repo_data = repo_summary()
    installed_packages = (
        profiles._installed_package_names() if installed else None
    )
    return profiles.build_plan(
        root=root,
        profile_ids=list(args.profile_ids),
        info=info,
        repo_data=repo_data,
        include_optional=include_optional,
        installed_packages=installed_packages,
    )


def cmd_profile_check(args) -> int:
    as_json = getattr(args, "json", False)
    try:
        plan = _build_plan_for_cli(args, installed=True)
    except profiles.ProfileError as exc:
        return _profile_error(exc, as_json)
    if as_json:
        payload = dict(plan)
        for key in (
            "to_install",
            "new",
            "already_installed",
            "installed",
            "installed_known",
            "has_changes",
            "commands",
        ):
            payload.pop(key, None)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(profiles.format_check_result(plan))
    return 0 if plan["ok"] else 1


def cmd_profile_plan(args) -> int:
    as_json = getattr(args, "json", False)
    try:
        plan = _build_plan_for_cli(args, installed=True)
    except profiles.ProfileError as exc:
        return _profile_error(exc, as_json)
    if as_json:
        print(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(profiles.format_plan(plan))
    return 0 if plan["ok"] else 1


def _consent_prompt(label: str, packages: list[str]) -> bool:
    print(
        f"Consentimiento explícito requerido para paquetes {label}: {', '.join(packages)}"
    )
    try:
        answer = input(f"¿Aceptas explícitamente instalar paquetes {label}? [s/N]: ")
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer.strip().lower() in ("s", "si", "sí")


def cmd_profile_install(args, *, alias: bool = False) -> int:
    root = getattr(args, "profiles_root", None)
    state_dir = getattr(args, "state_dir", None)
    include_optional = list(getattr(args, "include_optional", []) or [])
    if alias:
        print(
            "AVISO: `zankouria profile apply` es un alias temporal obsoleto; "
            "usa `zankouria profile install`.",
            file=sys.stderr,
        )
    try:
        plan = _build_plan_for_cli(args, installed=True, include_optional=include_optional)
    except profiles.ProfileError as exc:
        return _profile_error(exc, False)
    print(profiles.format_plan(plan))
    if not plan["ok"]:
        print()
        print(
            "Instalación rechazada: el plan no es compatible o tiene errores; "
            "no se solicitó privilegio ni se aplicó ningún cambio."
        )
        return 1
    if not plan.get("installed_known"):
        print()
        print(
            "ERROR[PACKAGE_QUERY_UNAVAILABLE]: pacman -Qq no disponible; no se puede "
            "verificar el estado real y la instalación falla cerrado sin tocar el sistema.",
            file=sys.stderr,
        )
        return 1

    # No-op real: paquetes ya presentes y registro coincidente/consentido.
    requested_ids = list(dict.fromkeys(args.profile_ids))
    all_recorded = False
    if plan.get("installed_known") and not plan["to_install"]:
        try:
            state = profiles.read_state(state_dir=state_dir, root=root)
        except profiles.ProfileError as exc:
            return _profile_error(exc, False)
        all_recorded = True
        for pid in requested_ids:
            rec = state.get("profiles", {}).get(pid)
            if not isinstance(rec, dict) or rec.get("status") != "installed":
                all_recorded = False
                break
            if sorted(rec.get("packages", [])) != sorted(plan["pacman_packages"]):
                all_recorded = False
                break
            if sorted(rec.get("options", {}).get("include_optional", [])) != sorted(include_optional):
                all_recorded = False
                break
            consent_rec = rec.get("consent", {})
            if not consent_rec.get("plan_confirmed"):
                all_recorded = False
                break
            if plan.get("mixed_packages") and not consent_rec.get("mixed_accepted"):
                all_recorded = False
                break
            if plan.get("proprietary_packages") and not consent_rec.get("proprietary_accepted"):
                all_recorded = False
                break
    if all_recorded:
        print()
        print(
            "Sin cambios: los paquetes del perfil ya están instalados y registrados; "
            "no se ejecutó ninguna transacción."
        )
        return 0

    mixed_pkgs = list(plan.get("mixed_packages", []))
    proprietary_pkgs = list(plan.get("proprietary_packages", []))
    mixed_accepted = False
    proprietary_accepted = False
    with profiles.TransactionSignalGuard() as signal_guard:
        try:
            if mixed_pkgs:
                if getattr(args, "accept_mixed", False):
                    mixed_accepted = True
                    print("Consentimiento Mixed aceptado explícitamente por --accept-mixed.")
                else:
                    if not _consent_prompt("Mixed", mixed_pkgs):
                        print("ERROR[CONSENT_REQUIRED]: consentimiento Mixed rechazado o cancelado; "
                              "no se aplicó ningún cambio.", file=sys.stderr)
                        return 3
                    mixed_accepted = True
            if proprietary_pkgs:
                if getattr(args, "accept_proprietary", False):
                    proprietary_accepted = True
                    print(
                        "Consentimiento Proprietary aceptado explícitamente por --accept-proprietary."
                    )
                else:
                    if not _consent_prompt("Proprietary", proprietary_pkgs):
                        print(
                            "ERROR[CONSENT_REQUIRED]: consentimiento Proprietary rechazado o cancelado; "
                            "no se aplicó ningún cambio.",
                            file=sys.stderr,
                        )
                        return 3
                    proprietary_accepted = True
            if plan.get("requires_explicit_consent") and not mixed_pkgs and not proprietary_pkgs:
                # Add-on con requires_explicit_consent sin clases no libres: consentimiento específico.
                if not (getattr(args, "accept_mixed", False) or getattr(args, "accept_proprietary", False)):
                    if not _consent_prompt("del add-on GPU", [pid for pid in plan["profiles"]]):
                        print(
                            "ERROR[CONSENT_REQUIRED]: consentimiento del add-on rechazado; "
                            "no se aplicó ningún cambio.",
                            file=sys.stderr,
                        )
                        return 3

            print()
            try:
                answer = input("¿Aplicar el plan definitivo y ejecutar la transacción? [s/N]: ")
            except (EOFError, KeyboardInterrupt):
                print()
                answer = ""
            if answer.strip().lower() not in ("s", "si", "sí"):
                print(
                    "ERROR[CONFIRMATION_REQUIRED]: operación cancelada por el usuario; "
                    "no se solicitó privilegio ni se realizó ningún cambio.",
                    file=sys.stderr,
                )
                return 3

            request = {
                "root": profiles.profiles_root(root),
                "state_dir": profiles.state_dir_path(state_dir),
                "profile_ids": requested_ids,
                "include_optional": include_optional,
                "accept_mixed": mixed_accepted,
                "accept_proprietary": proprietary_accepted,
            }
            if signal_guard.interrupted:
                raise profiles.TransactionInterrupt(signal_guard.signum)
            backend = profiles.transaction_backend()
            try:
                result = backend.execute(request, confirmed=True)
            except profiles.ProfileError as exc:
                code = 4 if exc.code == "PRIVILEGE_REQUIRED" else 3 if exc.code in (
                    "CONFIRMATION_REQUIRED",
                    "CONSENT_REQUIRED",
                ) else 1
                return _profile_error(exc, False, code)
            except profiles.TransactionInterrupt as exc:
                print(
                    f"ERROR[TRANSACTION_INTERRUPTED]: interrupción por señal "
                    f"{profiles.signal_name(exc.signum)} durante la transacción; "
                    "revisa `zankouria profile installed` (sin reversión automática).",
                    file=sys.stderr,
                )
                return 5
            except KeyboardInterrupt:
                print(
                    "ERROR[TRANSACTION_INTERRUPTED]: interrupción durante la transacción; "
                    "revisa `zankouria profile installed` (sin reversión automática).",
                    file=sys.stderr,
                )
                return 5
            with signal_guard.defer_raise():
                print(
                    f"Backend: {result.get('backend', 'pacman')} · modo: {result.get('mode', 'pacman')} · "
                    f"código pacman: {result.get('returncode')}"
                )
                if result.get("command"):
                    print(
                        "Comando pacman (argv sin shell): "
                        + " ".join(str(x) for x in result["command"])
                    )
                if result.get("skipped"):
                    print(
                        "Sin paquetes nuevos que pacman deba instalar; se registró la selección/estado."
                    )
                if result.get("stdout"):
                    print(result["stdout"].rstrip())
                if result.get("stderr"):
                    print(result["stderr"].rstrip(), file=sys.stderr)
                if not result.get("ok"):
                    code = result.get("error_code") or "PACMAN_FAILED"
                    message = result.get("error_message") or "la transacción pacman falló"
                    print(f"ERROR[{code}]: {message}", file=sys.stderr)
                    print(
                        "No hay reversión automática; el estado real/parcial quedó registrado y pacman "
                        "conserva lo instalado. Revisa `zankouria profile installed`."
                    )
                    return int(result.get("exit_code", 5) or 5)
                # Comprobación final real con pacman -Qq (no confiar solo en el backend/registro).
                try:
                    report = profiles.installed_report(
                        root=root,
                        state_dir=state_dir,
                        installed_packages=profiles._installed_package_names(),
                    )
                except profiles.ProfileError as exc:
                    return _profile_error(exc, False, 5)
                by_id = {item["id"]: item for item in report}
                print("Estado final verificado (pacman -Qq):")
                failed = False
                for pid in requested_ids:
                    item = by_id.get(pid)
                    if item is None:
                        continue
                    print(
                        f"- {pid}: {item['status_label']} · paquetes {item['packages_present']}/"
                        f"{item['packages_required']}"
                        + (f" · faltan: {', '.join(item['missing'])}" if item.get("missing") else "")
                    )
                    if item["status"] != "installed":
                        failed = True
                if failed:
                    print(
                        "ERROR[VERIFICATION_FAILED]: la verificación final no muestra el perfil instalado; "
                        "revisa `zankouria profile installed`.",
                        file=sys.stderr,
                    )
                    return 5
                print("Transacción completada y verificada. No hay reversión automática.")
                return 0
        except profiles.TransactionInterrupt as exc:
            print(
                f"ERROR[TRANSACTION_INTERRUPTED]: interrupción por señal "
                f"{profiles.signal_name(exc.signum)} antes de completar la transacción; "
                "no se registró como completada; revisa `zankouria profile installed` "
                "(sin reversión automática).",
                file=sys.stderr,
            )
            return 5


def cmd_profile_installed(args) -> int:
    as_json = getattr(args, "json", False)
    root = getattr(args, "profiles_root", None)
    state_dir = getattr(args, "state_dir", None)
    selection_file = getattr(args, "selection_file", None)
    try:
        report = profiles.installed_report(
            root=root,
            state_dir=state_dir,
            installed_packages=profiles._installed_package_names(),
            selection_file=selection_file,
            allow_unknown_packages=False,
        )
        v, pdir, catalog, profile_map = profiles.load_assets(root)
        pending = profiles.read_pending_selection(
            root=root, selection_file=selection_file, profiles=profile_map
        )
        state_path = str(profiles.state_file_path(state_dir))
    except profiles.ProfileError as exc:
        return _profile_error(exc, as_json)
    if as_json:
        print(
            json.dumps(
                {
                    "ok": True,
                    "profiles_root": str(pdir),
                    "state_file": state_path,
                    "profiles": report,
                    "pending_selection": pending,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
    else:
        print(profiles.format_installed_report(report, state_path, pending=pending))
    return 0


def cmd_profile_commit(args) -> int:
    """Helper interno privilegiado: revalida y ejecuta la transacción real.

    H-06: ignora cualquier override/environment del invocador y usa solo las
    rutas canónicas del sistema; el parser además rechaza --profiles-root,
    --state-dir y alias.
    """
    request = {
        "root": profiles.CANONICAL_PROFILES_ROOT,
        "state_dir": profiles.CANONICAL_STATE_DIR,
        "profile_ids": list(args.profile_ids),
        "include_optional": list(getattr(args, "include_optional", []) or []),
        "accept_mixed": bool(getattr(args, "accept_mixed", False)),
        "accept_proprietary": bool(getattr(args, "accept_proprietary", False)),
    }
    try:
        with profiles.sanitized_privileged_environment(), profiles.require_canonical_commit():
            result = profiles.commit_install(
                request,
                pacman_runner=profiles.PacmanTransactionBackend._run_pacman_subprocess,
            )
    except profiles.ProfileError as exc:
        print(f"ERROR[{exc.code}]: {exc.message}", file=sys.stderr)
        return 4 if exc.code == "PRIVILEGE_REQUIRED" else 3 if exc.code in ("CONSENT_REQUIRED", "CONFIRMATION_REQUIRED") else 1
    except profiles.TransactionInterrupt as exc:
        print(
            f"ERROR[TRANSACTION_INTERRUPTED]: interrupción por señal "
            f"{profiles.signal_name(exc.signum)} durante la transacción; "
            "estado real no marcado como completado.",
            file=sys.stderr,
        )
        return 5
    except KeyboardInterrupt:
        print(
            "ERROR[TRANSACTION_INTERRUPTED]: interrupción durante la transacción; "
            "estado real no marcado como completado.",
            file=sys.stderr,
        )
        return 5
    if result.get("stdout"):
        print(result["stdout"], end="" if result["stdout"].endswith("\n") else "\n")
    if result.get("stderr"):
        print(result["stderr"], end="" if result["stderr"].endswith("\n") else "\n", file=sys.stderr)
    if not result.get("ok"):
        print(
            f"ERROR[{result.get('error_code', 'PACMAN_FAILED')}]: "
            f"{result.get('error_message', 'transacción fallida')}",
            file=sys.stderr,
        )
        return int(result.get("exit_code", 5) or 5)
    print("Transacción pacman completada y verificada (helper privilegiado).")
    return 0


def _add_profiles_root(parser) -> None:
    parser.add_argument(
        "--profiles-root",
        "--profiles-dir",
        dest="profiles_root",
        default=None,
        help="raíz de perfiles (por defecto /usr/share/zankouria/profiles; override explícito)",
    )


def _add_state(parser) -> None:
    parser.add_argument(
        "--state-dir",
        default=None,
        help="directorio del registro state.json (por defecto /var/lib/zankouria/profiles)",
    )


def _add_selection(parser) -> None:
    parser.add_argument(
        "--selection-file",
        default=None,
        help="ruta de profile-selection.json (por defecto /etc/zankouria/profile-selection.json)",
    )


def _add_optional(parser) -> None:
    parser.add_argument(
        "--include-optional",
        action="append",
        default=[],
        metavar="PKG",
        help="incluir explícitamente un paquete opcional del plan (repetible; por defecto ninguno)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="zankouria", description="Herramientas de Zankouria Linux")
    parser.add_argument("--version", action="version", version=f"zankouria {VERSION}")
    subs = parser.add_subparsers(dest="command")

    subs.add_parser("info", help="identidad de la distribución")

    system_parser = subs.add_parser("system", help="información del sistema")
    system_subs = system_parser.add_subparsers(dest="system_command")
    system_subs.add_parser("info", help="resumen del sistema")

    doctor_parser = subs.add_parser("doctor", help="diagnóstico del sistema")
    doctor_parser.add_argument("--json", action="store_true", help="salida JSON estructurada")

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
    _add_profiles_root(welcome_parser)
    _add_state(welcome_parser)
    _add_selection(welcome_parser)

    profile_parser = subs.add_parser("profile", help="perfiles disponibles y planificación")
    profile_subs = profile_parser.add_subparsers(dest="profile_command")

    p_list = profile_subs.add_parser("list", help="listar perfiles disponibles e instalados")
    p_list.add_argument("--json", action="store_true", help="salida JSON")
    _add_profiles_root(p_list)
    _add_state(p_list)
    _add_selection(p_list)

    p_show = profile_subs.add_parser("show", help="detalle de un perfil")
    p_show.add_argument("profile_id", help="id del perfil")
    p_show.add_argument("--json", action="store_true", help="salida JSON")
    _add_profiles_root(p_show)
    _add_state(p_show)
    _add_selection(p_show)

    p_check = profile_subs.add_parser("check", help="comprobar compatibilidad y conflictos")
    p_check.add_argument("profile_ids", nargs="+", help="ids de perfiles")
    p_check.add_argument("--json", action="store_true", help="salida JSON")
    _add_profiles_root(p_check)
    _add_optional(p_check)

    p_plan = profile_subs.add_parser("plan", help="plan completo (solo lectura)")
    p_plan.add_argument("profile_ids", nargs="+", help="ids de perfiles")
    p_plan.add_argument("--json", action="store_true", help="salida JSON")
    _add_profiles_root(p_plan)
    _add_optional(p_plan)

    def add_install_parser(name, *, help_text=None, hidden=False):
        p = profile_subs.add_parser(
            name,
            help=help_text,
            description=(
                "Alias temporal obsoleto de `install`; mismo flujo y advertencia."
                if name == "apply"
                else help_text
            ),
        )
        p.add_argument("profile_ids", nargs="+", help="ids de perfiles")
        _add_profiles_root(p)
        _add_state(p)
        _add_optional(p)
        p.add_argument(
            "--accept-mixed",
            action="store_true",
            help="aceptar explícitamente paquetes Mixed del inventario no libre",
        )
        p.add_argument(
            "--accept-proprietary",
            action="store_true",
            help="aceptar explícitamente paquetes Proprietary del inventario no libre",
        )
        return p

    add_install_parser(
        "install", help_text="revalidar plan, confirmar y ejecutar transacción pacman segura"
    )
    add_install_parser("apply", help_text="alias temporal obsoleto de install")

    p_installed = profile_subs.add_parser("installed", help="consultar estado real de perfiles")
    p_installed.add_argument("--json", action="store_true", help="salida JSON")
    _add_profiles_root(p_installed)
    _add_state(p_installed)
    _add_selection(p_installed)

    return parser


def _build_commit_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zankouria profile _commit",
        allow_abbrev=False,
        add_help=False,
    )
    _add_optional(parser)
    parser.add_argument("--accept-mixed", action="store_true")
    parser.add_argument("--accept-proprietary", action="store_true")
    parser.add_argument("profile_ids", nargs="+")
    return parser


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    # Helper interno privilegiado (no anunciado en help/completions).
    if raw[:2] == ["profile", "_commit"]:
        args = _build_commit_parser().parse_args(raw[2:])
        return cmd_profile_commit(args)
    parser = build_parser()
    args = parser.parse_args(raw)

    if args.command == "info":
        return cmd_info()
    if args.command == "system" and args.system_command == "info":
        return cmd_system_info()
    if args.command == "doctor":
        return cmd_doctor(args)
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
            return cmd_profile_install(args, alias=False)
        if args.profile_command == "apply":
            return cmd_profile_install(args, alias=True)
        if args.profile_command == "installed":
            return cmd_profile_installed(args)

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
