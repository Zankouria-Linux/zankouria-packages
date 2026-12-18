"""Bienvenida de primer arranque. Solo lectura, sin root y sin descargas."""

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


def _network_text(interfaces: list[dict[str, str]]) -> str:
    if not interfaces:
        return "sin interfaces de red detectadas"
    return ", ".join(
        f"{item['name']} ({item.get('state', 'unknown')})"
        for item in interfaces
    )


def collect(profiles_dir=None, state_dir=None, selection_file=None) -> dict:
    info = system.collect()
    repo = repo_summary()
    try:
        results = doctor.checks(info=info, repo=repo)
        code = doctor.worst_status(results)
        counts = {
            status: sum(1 for item in results if item.status == status)
            for status in (doctor.OK, doctor.INFO, doctor.WARN, doctor.ERROR)
        }
    except Exception as exc:  # welcome nunca debe romper por diagnóstico
        results = []
        code = 2
        counts = {doctor.OK: 0, doctor.INFO: 0, doctor.WARN: 0, doctor.ERROR: 1}
        diagnostic_error = f"{type(exc).__name__}: {exc}"
    else:
        diagnostic_error = ""
    profiles_error = ""
    pending_error = ""
    statuses: list[dict] = []
    pending = None
    package_available = False
    catalog_path = profiles.profiles_root(profiles_dir)
    installed_packages = profiles._installed_package_names()
    package_available = installed_packages is not None
    loaded = None
    v = None
    try:
        v, pdir, catalog, loaded_profiles = profiles.load_assets(profiles_dir)
        catalog_path = str(pdir)
        loaded = (catalog, loaded_profiles)
        state = profiles.read_state(state_dir=state_dir, root=profiles_dir)
    except profiles.ProfileError as exc:
        profiles_error = f"{exc.code}: {exc.message}"
        state = None
    if loaded is not None:
        catalog, loaded_profiles = loaded
        try:
            pending = profiles.read_pending_selection(
                root=profiles_dir,
                selection_file=selection_file,
                profiles=loaded_profiles,
            )
        except profiles.ProfileError as exc:
            # Un profile-selection inválido se muestra como error sin romper Welcome.
            pending_error = f"{exc.code}: {exc.message}"
            pending = None
        try:
            statuses = profiles._status_rows(
                v,
                loaded_profiles,
                catalog,
                installed_packages,
                (state or {}).get("profiles", {}),
                pending if pending is not None else v.default_pending_selection(),
            )
        except profiles.ProfileError as exc:
            profiles_error = f"{exc.code}: {exc.message}"
            statuses = []
    packages = system.package_state()
    config = system.zankouria_config()
    osr = read_os_release()
    network = system.network_interfaces()
    loaded_map = loaded_profiles if loaded else {}
    profiles_available = [
        {
            "id": item["id"],
            "name": item["name"],
            "description": loaded_map.get(item["id"], {}).get("description", ""),
            "default_enabled": bool(
                loaded_map.get(item["id"], {}).get("default_enabled", False)
            ),
            "kind": loaded_map.get(item["id"], {}).get("kind", item["kind"]),
            "status": item["status"],
            "status_label": item["status_label"],
            "installed": item["installed"],
        }
        for item in statuses
    ]
    profiles_installed = [
        {
            "id": item["id"],
            "name": item["name"],
            "status": item["status"],
            "status_label": item["status_label"],
        }
        for item in statuses
        if item["status"] == "installed"
    ]
    partial = [
        {"id": item["id"], "status_label": item["status_label"]}
        for item in statuses
        if item["status"] in ("partially_installed", "pending", "inconsistent")
    ]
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
            "network": network,
            "network_text": _network_text(network),
        },
        "network": network,
        "profiles_available": profiles_available,
        "profiles_catalog_dir": catalog_path,
        "profiles_error": profiles_error,
        "profiles_package_available": package_available,
        "profiles_installed": profiles_installed,
        "profiles_attention": partial,
        "pending_selection": pending,
        "pending_selection_error": pending_error,
        "updates": {
            "installed": packages.get("installed"),
            "upgradable": packages.get("upgradable"),
            "detail": packages.get("detail", ""),
            "zankouria_repo": bool(repo.get("zankouria_configured")),
            "repo_secure": bool(repo.get("ok", not (repo.get("insecure") or repo.get("parse_errors")))),
            "repo_insecure": list(repo.get("insecure", []) or []),
        },
        "diagnostics": {
            "status": STATUS_LABEL[code],
            "code": code,
            "counts": counts,
            "error": diagnostic_error,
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
                "zankouria profile show ai-ml",
                "zankouria profile plan ai-ml",
            ],
        },
        "welcome_state": {
            "sentinel": "~/.local/state/zankouria/welcome-seen",
            "close": "cierra la ventana con el botón Cerrar/Aceptar o Escape",
            "reset": "rm -f ~/.local/state/zankouria/welcome-seen (o ejecuta zankouria welcome manualmente)",
            "autostart": "/etc/xdg/autostart/zankouria-welcome.desktop (solo sesión de usuario KDE, no SDDM/root)",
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
        f"Identidad: {data['distro']} · ID {data['os_id']} · canal {data['channel']} · "
        f"versión {data.get('version') or 'desconocida'}",
        "Esta bienvenida es solo lectura: no descarga, no instala y no modifica el sistema.",
        "",
        "== Sistema y hardware ==",
        f"Kernel: {sysinfo['kernel']} ({sysinfo['arch']})",
        f"CPU: {sysinfo['cpu']} ({sysinfo['cores']} hilos)",
        f"Memoria: {human_bytes(sysinfo['memory_total'])} total, "
        f"{human_bytes(sysinfo['memory_available'])} disponible",
        f"Almacenamiento: {human_bytes(sysinfo['storage_free'])} libres de "
        f"{human_bytes(sysinfo['storage_total'])}",
        f"Red: {sysinfo.get('network_text') or _network_text(sysinfo.get('network', []))}",
        f"Escritorio: {sysinfo['desktop']} · Sesión: {sysinfo['session']} · "
        f"Plasma: {sysinfo['plasma']}",
        f"GPU: {_gpu_text(sysinfo['gpus'])}",
        f"Paquetes: {sysinfo['pacman']}",
        "",
        "== Perfiles disponibles e instalados ==",
    ]
    available = data["profiles_available"]
    if data.get("profiles_error"):
        lines.append(f"No se pudo leer el catálogo de perfiles: {data['profiles_error']}")
        lines.append(
            "Si el paquete zankouria-profiles no está instalado, instálalo o ejecuta "
            "`zankouria profile list` tras instalarlo; esta ventana se puede cerrar sin cambios."
        )
    elif available:
        lines.append(
            "Los perfiles agrupan herramientas por especialización y nunca se instalan en silencio."
        )
        for item in available:
            default = "por defecto" if item["default_enabled"] else "opcional"
            lines.append(
                f"- {item['id']} ({item['name']}) [{default}] — estado: "
                f"{item.get('status_label', 'desconocido')}: {item['description']}"
            )
        lines.append(
            "Consulta detalles con `zankouria profile show <id>` y el plan con "
            "`zankouria profile plan <id>` (solo lectura)."
        )
    else:
        lines.append(
            "No se encontró catálogo de perfiles en "
            f"{data['profiles_catalog_dir']}. Instala el paquete zankouria-profiles; "
            "los perfiles no están disponibles en este sistema."
        )
    if data.get("pending_selection_error"):
        lines.append(
            "Selección pendiente inválida: " + data["pending_selection_error"] + " (no se ejecutó nada)."
        )
    pending = data.get("pending_selection")
    if pending and pending.get("status") == "pending":
        lines.append(
            "Selección pendiente ("
            + str(pending.get("source", "instalador"))
            + "): "
            + ", ".join(pending.get("profiles", []))
            + " — sugiere planificar: `zankouria profile plan "
            + pending["profiles"][0]
            + "` y confirmar con `install`; no se instala automáticamente."
        )
    installed = data["profiles_installed"]
    if installed:
        lines.append(
            "Perfiles instalados: "
            + ", ".join(f"{item['id']} ({item['status_label']})" for item in installed)
        )
    else:
        lines.append("Perfiles instalados: ninguno verificado por pacman")
    attention = data.get("profiles_attention", [])
    if attention:
        lines.append(
            "Perfiles con estado parcial/pendiente/inconsistente: "
            + ", ".join(f"{item['id']} ({item['status_label']})" for item in attention)
            + " — consulta `zankouria profile installed`."
        )

    lines.extend(["", "== Actualizaciones y repositorios =="])
    repo_state = "configurado" if updates["zankouria_repo"] else "no configurado"
    lines.append(f"Repositorio Zankouria: {repo_state}")
    if updates.get("repo_insecure"):
        lines.append(
            "Firmas de repositorios: INSEGURAS en "
            + ", ".join(updates["repo_insecure"])
            + " — revisa `zankouria repo status` (no se modifican firmas automáticamente)."
        )
    else:
        lines.append("Firmas de repositorios: sin debilidades detectadas en pacman.conf")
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
        ]
    )
    if diag.get("error"):
        lines.append(f"Error de diagnóstico: {diag['error']}")
    lines.extend(
        [
            "Ejecuta `zankouria doctor` para ver el detalle. No se aplican cambios.",
            "",
            "== Acciones no destructivas y documentación ==",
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
    state = data.get("welcome_state", {})
    lines.append(
        "Primer inicio: esta ventana se muestra una vez por usuario en KDE y es cerrable; "
        "marcador de usuario: " + state.get("sentinel", "~/.local/state/zankouria/welcome-seen")
    )
    lines.append(
        "Para volver a mostrarla: " + state.get("reset", "rm -f ~/.local/state/zankouria/welcome-seen")
    )
    lines.append("")
    return "\n".join(lines)
