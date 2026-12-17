"""Experiencia de bienvenida de primer arranque. Solo lectura y sin root."""

from __future__ import annotations

import os

from . import doctor, profiles, system
from .repo import repo_summary
from .util import human_bytes, read_os_release

DOC_DIRS = ("/usr/share/doc/zankouria", "/usr/share/doc/zankouria-linux")
STATUS_LABEL = {0: "OK", 1: "DEGRADED", 2: "BROKEN"}


def _docs_local() -> list[str]:
    return [path for path in DOC_DIRS if os.path.isdir(path)]


def _gpu_text(gpus: list[dict[str, str]]) -> str:
    if not gpus:
        return "ninguna detectada"
    parts = []
    for gpu in gpus:
        driver = gpu.get("driver") or "sin driver"
        parts.append(f"{gpu.get('vendor', '?')} {gpu.get('device_id', '?')} ({driver})")
    return ", ".join(parts)


def collect(profiles_dir=None) -> dict:
    info = system.collect()
    repo = repo_summary()
    results = doctor.checks(info=info, repo=repo)
    code = doctor.worst_status(results)
    counts = {
        status: sum(1 for item in results if item.status == status)
        for status in (doctor.OK, doctor.INFO, doctor.WARN, doctor.ERROR)
    }
    profiles_error = ""
    try:
        catalog = profiles.list_profiles(profiles_dir)
        installed = profiles.installed_profiles(profiles_dir)
    except profiles.ProfileError as exc:
        catalog = []
        installed = []
        profiles_error = f"{exc.code}: {exc.message}"
    packages = system.package_state()
    config = system.zankouria_config()
    osr = read_os_release()
    return {
        "distro": info.distro,
        "version": info.version,
        "os_id": osr.get("ID", "zankouria"),
        "channel": config.get("channel") or "desconocido",
        "system": {
            "kernel": info.kernel,
            "arch": info.arch,
            "cpu": info.cpu,
            "cores": info.cores,
            "memory_total": info.memory_total,
            "memory_available": info.memory_available,
            "storage_total": info.storage_total,
            "storage_free": info.storage_free,
            "desktop": info.desktop,
            "session": info.session,
            "plasma": info.plasma or "no disponible",
            "pacman": info.pacman,
            "gpus": info.gpus,
        },
        "profiles_available": [
            {
                "id": item["id"],
                "name": item.get("name", item["id"]),
                "description": item.get("description", ""),
                "default_enabled": bool(item.get("default_enabled", False)),
            }
            for item in catalog
        ],
        "profiles_catalog_dir": profiles.catalog_dir(profiles_dir),
        "profiles_error": profiles_error,
        "profiles_installed": [
            {"id": item["id"], "name": item.get("name", item["id"])}
            for item in installed
        ],
        "updates": {
            "installed": packages.get("installed"),
            "upgradable": packages.get("upgradable"),
            "detail": packages.get("detail", ""),
            "zankouria_repo": bool(repo.get("zankouria_configured")),
        },
        "diagnostics": {
            "status": STATUS_LABEL[code],
            "code": code,
            "counts": counts,
        },
        "documentation": {
            "local_dirs": _docs_local(),
            "repo_docs": "docs/ (repositorio zankouria-linux)",
            "commands": [
                "zankouria --help",
                "zankouria info",
                "zankouria doctor",
                "zankouria repo status",
                "zankouria profile list",
            ],
        },
    }


def render(data: dict) -> str:
    sysinfo = data["system"]
    updates = data["updates"]
    diag = data["diagnostics"]
    docs = data["documentation"]

    lines = [
        f"{data['distro']} — Bienvenida",
        "=" * 60,
        "",
        "== Conoce Zankouria ==",
        "Zankouria Linux es una distribución basada en Arch Linux (alpha de desarrollo).",
        f"Identidad: {data['distro']} · ID {data['os_id']} · canal {data['channel']}",
        "Esta bienvenida es solo lectura: no descarga, no instala y no modifica el sistema.",
        "",
        "== Sistema y hardware ==",
        f"Kernel: {sysinfo['kernel']} ({sysinfo['arch']})",
        f"CPU: {sysinfo['cpu']} ({sysinfo['cores']} hilos)",
        f"Memoria: {human_bytes(sysinfo['memory_total'])} total, "
        f"{human_bytes(sysinfo['memory_available'])} disponible",
        f"Almacenamiento: {human_bytes(sysinfo['storage_free'])} libres de "
        f"{human_bytes(sysinfo['storage_total'])}",
        f"Escritorio: {sysinfo['desktop']} · Sesión: {sysinfo['session']} · "
        f"Plasma: {sysinfo['plasma']}",
        f"GPU: {_gpu_text(sysinfo['gpus'])}",
        f"Paquetes: {sysinfo['pacman']}",
        "",
        "== Perfiles disponibles ==",
    ]
    available = data["profiles_available"]
    if data.get("profiles_error"):
        lines.append(f"No se pudo leer el catálogo de perfiles: {data['profiles_error']}")
    elif available:
        lines.append(
            "Los perfiles agrupan herramientas por especialización y nunca se instalan en silencio."
        )
        for item in available:
            state = "activado" if item["default_enabled"] else "desactivado"
            lines.append(
                f"- {item['id']} ({item['name']}) [{state} por defecto]: {item['description']}"
            )
        lines.append("Consulta detalles con `zankouria profile show <id>` y el plan con "
                     "`zankouria profile plan <id>`.")
    else:
        lines.append(
            "No se encontró catálogo de perfiles en "
            f"{data['profiles_catalog_dir']}. Los perfiles no están instalados en este sistema."
        )
    installed = data["profiles_installed"]
    if installed:
        lines.append("Perfiles instalados: " + ", ".join(item["id"] for item in installed))
    else:
        lines.append("Perfiles instalados: ninguno registrado")

    lines.extend(["", "== Actualizaciones y repositorios =="])
    repo_state = "configurado" if updates["zankouria_repo"] else "no configurado"
    lines.append(f"Repositorio Zankouria: {repo_state}")
    if updates["installed"] is None:
        lines.append(f"Paquetes: {updates['detail'] or 'estado no disponible'}")
    elif updates["upgradable"] is None:
        lines.append(
            f"Paquetes: {updates['installed']} instalados; "
            f"{updates['detail'] or 'actualizaciones no disponibles'}"
        )
    else:
        lines.append(
            f"Paquetes: {updates['installed']} instalados, "
            f"{updates['upgradable']} actualizables"
        )
    lines.append("No se sincronizan bases de datos ni se aplican actualizaciones desde la bienvenida.")

    counts = diag["counts"]
    lines.extend(
        [
            "",
            "== Diagnóstico ==",
            f"Estado: {diag['status']} "
            f"(OK={counts.get(doctor.OK, 0)}, INFO={counts.get(doctor.INFO, 0)}, "
            f"WARN={counts.get(doctor.WARN, 0)}, ERROR={counts.get(doctor.ERROR, 0)})",
            "Ejecuta `zankouria doctor` para ver el detalle. No se aplican cambios.",
            "",
            "== Documentación ==",
        ]
    )
    if docs["local_dirs"]:
        lines.append("Documentación local: " + ", ".join(docs["local_dirs"]))
    else:
        lines.append(
            "No hay documentación local instalada en /usr/share/doc/zankouria; "
            f"consulta {docs['repo_docs']}."
        )
    lines.append("Comandos de consulta: " + ", ".join(f"`{cmd}`" for cmd in docs["commands"]))
    lines.append("")
    return "\n".join(lines)
