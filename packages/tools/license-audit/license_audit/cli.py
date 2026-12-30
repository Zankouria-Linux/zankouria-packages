"""CLI de license-audit (stdlib + PyYAML; sin red)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .catalog import CatalogError, audit_catalog, catalog_to_tsv, load_catalog
from .composition import CompositionError, build_composition
from .gate import run_gate
from .installed import InstalledError, load_installed_fixture, run_pacman_query
from .profiles import (
    ProfileError,
    discover_profiles,
    load_extra_catalog,
    resolve_profiles,
)
from .sbom import (
    SbomValidationError,
    render_sbom,
    to_json_text,
    validate_sbom_structure,
)

TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
DEFAULT_CATALOG = "profiles/catalog/verified-packages.yaml"
DEFAULT_PROFILES_ROOT = "profiles"


def _write_output(text: str, output: str | None) -> None:
    if output:
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def _timestamp(value: str | None) -> str:
    if value:
        if not TIMESTAMP_RE.match(value):
            raise ValueError("timestamp debe tener formato YYYY-MM-DDTHH:MM:SSZ")
        return value
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    if epoch:
        return datetime.fromtimestamp(int(epoch), tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _add_composition_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--catalog", default=DEFAULT_CATALOG)
    parser.add_argument("--profiles-root", default=DEFAULT_PROFILES_ROOT)
    parser.add_argument(
        "--profile",
        action="append",
        default=[],
        help="ID de perfil activo (repetible; Base se añade implícitamente)",
    )
    parser.add_argument(
        "--installed-file",
        help="fixture JSON de paquetes instalados (pacman -Q/JSON normalizado)",
    )
    parser.add_argument(
        "--pacman-q",
        action="store_true",
        help="consulta real de solo lectura pacman -Q/-Qi",
    )
    parser.add_argument(
        "--extra-catalog",
        action="append",
        default=[],
        help="catálogo local auxiliar de perfil para aristas de dependencia (repetible)",
    )


def _build_composition(args) -> dict:
    if args.installed_file and args.pacman_q:
        raise ValueError("--installed-file y --pacman-q son excluyentes")
    catalog_doc, catalog_index, catalog_sha = load_catalog(args.catalog)

    resolution = None
    profiles_requested = list(args.profile or [])
    if profiles_requested:
        profiles = discover_profiles(args.profiles_root)
        resolution, _ = resolve_profiles(profiles, profiles_requested)

    installed = None
    installed_source = None
    if args.installed_file:
        installed = load_installed_fixture(args.installed_file)
        installed_source = f"fixture:{args.installed_file}"
    elif args.pacman_q:
        installed = run_pacman_query()
        installed_source = "pacman -Q/-Qi (live)"

    extra_catalogs = []
    extra_summary = []
    for path in args.extra_catalog or []:
        extra_catalogs.append(load_extra_catalog(path))
        p = Path(path)
        extra_summary.append(
            {
                "path": str(path),
                "sha256": _sha256_file(p) if p.is_file() else None,
            }
        )

    input_summary = {
        "catalog_path": str(args.catalog),
        "catalog_sha256": catalog_sha,
        "profiles_root": str(args.profiles_root) if profiles_requested else None,
        "profiles_requested": profiles_requested,
        "installed_source": installed_source,
        "installed_count": len(installed) if installed is not None else None,
        "extra_catalogs": extra_summary,
    }
    return build_composition(
        catalog_doc=catalog_doc,
        catalog_index=catalog_index,
        catalog_sha256=catalog_sha,
        profile_resolution=resolution,
        installed=installed,
        extra_catalogs=extra_catalogs,
        input_summary=input_summary,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="license-audit",
        description="Auditoría de licencias FOSS y SBOM experimental (offline)",
    )
    parser.add_argument("--version", action="version", version=f"license-audit {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_cat = sub.add_parser("audit-catalog", help="audita el catálogo verificado completo")
    p_cat.add_argument("--catalog", default=DEFAULT_CATALOG)
    p_cat.add_argument("--output", help="JSON de salida (por defecto stdout)")
    p_cat.add_argument("--matrix-tsv", help="ruta opcional para matriz TSV")

    p_comp = sub.add_parser(
        "composition", help="audita perfiles + instalados y dependencias transitivas"
    )
    _add_composition_args(p_comp)
    p_comp.add_argument("--output", help="JSON de salida (por defecto stdout)")

    p_sbom = sub.add_parser("sbom", help="genera SBOM experimental de la composición")
    _add_composition_args(p_sbom)
    p_sbom.add_argument(
        "--format",
        choices=("cyclonedx-1.5", "cyclonedx-1.6", "spdx-2.3"),
        default="cyclonedx-1.5",
    )
    p_sbom.add_argument(
        "--timestamp",
        help="timestamp UTC fijo YYYY-MM-DDTHH:MM:SSZ (o env SOURCE_DATE_EPOCH)",
    )
    p_sbom.add_argument("--output", help="JSON de salida (por defecto stdout)")

    p_gate = sub.add_parser(
        "gate",
        help="gate L-14/SBOM fail-closed reproducible (exit 0/1/3)",
    )
    _add_composition_args(p_gate)
    p_gate.add_argument(
        "--timestamp",
        help="timestamp UTC fijo YYYY-MM-DDTHH:MM:SSZ (o env SOURCE_DATE_EPOCH; obligatorio)",
    )
    p_gate.add_argument(
        "--sbom-dir",
        help="directorio opcional donde escribir los 3 SBOM reproducibles",
    )
    p_gate.add_argument(
        "--allow-open-l14",
        action="store_true",
        help="permitir exit 0 con L-14 abierto (solo seguimiento, no release gate)",
    )
    p_gate.add_argument("--output", help="informe JSON del gate (por defecto stdout)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "audit-catalog":
            report = audit_catalog(args.catalog)
            _write_output(to_json_text(report), args.output)
            if args.matrix_tsv:
                path = Path(args.matrix_tsv)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(catalog_to_tsv(report), encoding="utf-8")
            return 0
        if args.command == "composition":
            composition = _build_composition(args)
            _write_output(to_json_text(composition), args.output)
            if composition["overall"]["status"] == "blocked":
                sys.stderr.write(
                    "composition blocked (fail-closed): "
                    f"{composition['overall']['blocker_count']} blocker(s)\n"
                )
                return 3
            return 0
        if args.command == "sbom":
            composition = _build_composition(args)
            timestamp = _timestamp(args.timestamp)
            doc = render_sbom(composition, args.format, timestamp)
            validate_sbom_structure(doc, args.format)
            _write_output(to_json_text(doc), args.output)
            return 0
        if args.command == "gate":
            if args.timestamp is None and not os.environ.get("SOURCE_DATE_EPOCH"):
                raise ValueError(
                    "gate requiere --timestamp YYYY-MM-DDTHH:MM:SSZ o SOURCE_DATE_EPOCH "
                    "para reproducibilidad"
                )
            timestamp = _timestamp(args.timestamp)
            composition = _build_composition(args)
            report, exit_code = run_gate(
                composition,
                catalog_path=args.catalog,
                timestamp=timestamp,
                sbom_dir=args.sbom_dir,
                allow_open_l14=args.allow_open_l14,
            )
            _write_output(to_json_text(report), args.output)
            if exit_code == 3:
                sys.stderr.write(
                    "gate blocked_l14 (fail-closed): L-14 abierto; "
                    f"catalog_unknown={report['l14']['catalog_unknown_effective_count']} "
                    f"composition_unknown={report['l14']['composition_unknown_count']}\n"
                )
            elif exit_code == 1:
                sys.stderr.write(f"gate failed: {len(report['violations'])} violation(s)\n")
            return exit_code
    except (
        CatalogError,
        ProfileError,
        InstalledError,
        CompositionError,
        SbomValidationError,
        ValueError,
        OSError,
    ) as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
