#!/usr/bin/env python3
"""Verifica snapshot zankouria-profiles contra manifest, tarball y árbol fuente.

Comprobaciones:
- `snapshot-manifest.json` regular, `tarball_sha256` coincide con el `.tar.gz`.
- `combined_tree_sha256` recalculado desde archivos/modos/hashes del manifiesto.
- Miembros del tarball exactos al manifiesto: sin symlinks/hardlinks/duplicados,
  directorios 0755, archivos 0644 salvo `validate_profiles.py` 0755, hashes.
- Provenance coherente (cambios externos con hashes base/snapshot y fuentes).
- Con `--source-dir DIR`: igualdad byte a byte del árbol combinado con el
  snapshot (mismos archivos, hashes y sin archivos extra/symlinks; se ignoran
  `__pycache__`/`*.pyc` de checkouts).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tarfile
from pathlib import Path

HEX64 = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


def canonical_tree_hash(entries: list[dict]) -> str:
    payload = "\n".join(
        f"{entry['path']}:{entry['mode']}:{entry['sha256']}"
        for entry in sorted(entries, key=lambda item: item["path"])
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_manifest_and_tarball(pkg_dir: Path) -> tuple[dict, list[str]]:
    errors: list[str] = []
    manifest_path = pkg_dir / "snapshot-manifest.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        return {}, ["snapshot-manifest.json ausente o no regular"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {}, [f"manifest ilegible: {exc}"]
    if not isinstance(manifest, dict):
        return {}, ["manifest no es objeto"]
    if manifest.get("format") != 1:
        errors.append("format != 1")
    if manifest.get("package") != "zankouria-profiles":
        errors.append("package != zankouria-profiles")
    pkgver = manifest.get("pkgver")
    if not isinstance(pkgver, str) or not pkgver:
        errors.append("pkgver inválido")
    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        return manifest, errors + ["files debe ser lista no vacía"]
    by_path: dict[str, dict] = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or set(entry) != {"path", "mode", "sha256"}:
            errors.append(f"entrada de archivo inválida en índice {index}")
            continue
        rel = entry.get("path")
        if not isinstance(rel, str) or not rel or rel.startswith("/") or ".." in Path(rel).parts or "\x00" in rel:
            errors.append(f"ruta inválida en manifiesto: {rel!r}")
            continue
        if rel in by_path:
            errors.append(f"ruta duplicada en manifiesto: {rel}")
            continue
        if entry.get("mode") not in ("0644", "0755"):
            errors.append(f"modo inválido en manifiesto: {rel}={entry.get('mode')!r}")
        if not isinstance(entry.get("sha256"), str) or not HEX64.fullmatch(entry["sha256"]):
            errors.append(f"sha256 inválido en manifiesto: {rel}")
        by_path[rel] = entry
    if [e["path"] for e in entries if isinstance(e, dict) and "path" in e] != sorted(by_path):
        errors.append("files no está ordenado por path o contiene duplicados")
    validator = manifest.get("validator")
    if not isinstance(validator, dict) or validator != {
        "path": "validate_profiles.py",
        "mode": "0755",
        "sha256": by_path.get("validate_profiles.py", {}).get("sha256"),
    }:
        errors.append("validator del manifiesto incoherente")
    for rel, entry in by_path.items():
        if rel == "validate_profiles.py":
            if entry["mode"] != "0755":
                errors.append("validate_profiles.py debe tener modo 0755")
        elif entry["mode"] != "0644":
            errors.append(f"archivo no ejecutable debe ser 0644: {rel}")
    expected_tree = canonical_tree_hash(
        [entry for entry in entries if isinstance(entry, dict) and "path" in entry]
    )
    if manifest.get("combined_tree_sha256") != expected_tree:
        errors.append("combined_tree_sha256 no coincide con files")

    provenance = manifest.get("provenance")
    if not isinstance(provenance, dict):
        errors.append("provenance ausente o no objeto")
    else:
        if set(provenance) != {"schema_version", "base_commit", "sources", "external_changes"}:
            errors.append("provenance con claves inesperadas")
        if provenance.get("schema_version") != 1:
            errors.append("provenance.schema_version != 1")
        base_commit = provenance.get("base_commit")
        if not isinstance(base_commit, str) or (
            base_commit and not COMMIT_RE.fullmatch(base_commit)
        ):
            errors.append("provenance.base_commit inválido")
        changes = provenance.get("external_changes")
        sources = provenance.get("sources")
        if not isinstance(changes, dict):
            errors.append("provenance.external_changes debe ser objeto")
            changes = {}
        if not isinstance(sources, list):
            errors.append("provenance.sources debe ser lista")
            sources = []
        for rel, change in changes.items():
            if rel not in by_path:
                errors.append(f"provenance referencia archivo ausente: {rel}")
                continue
            if not isinstance(change, dict) or set(change) != {
                "agent",
                "commit",
                "change",
                "base_sha256",
                "snapshot_sha256",
            }:
                errors.append(f"cambio con campos inválidos: {rel}")
                continue
            if not isinstance(change.get("agent"), str) or not change["agent"]:
                errors.append(f"cambio con agent inválido: {rel}")
            if not isinstance(change.get("commit"), str) or not COMMIT_RE.fullmatch(change["commit"]):
                errors.append(f"cambio con commit inválido: {rel}")
            if change.get("change") not in ("added", "modified"):
                errors.append(f"cambio con tipo inválido: {rel}")
            if change.get("snapshot_sha256") != by_path[rel]["sha256"]:
                errors.append(f"snapshot_sha256 no coincide con manifest: {rel}")
            base_sha = change.get("base_sha256")
            if change.get("change") == "added":
                if base_sha is not None:
                    errors.append(f"cambio added con base_sha256 no nulo: {rel}")
            elif not isinstance(base_sha, str) or not HEX64.fullmatch(base_sha):
                errors.append(f"cambio modified con base_sha256 inválido: {rel}")
        seen_paths: set[str] = set()
        for source in sources:
            if not isinstance(source, dict) or not {
                "agent",
                "branch",
                "commit",
                "paths",
            } <= set(source) or not set(source) <= {
                "agent",
                "repository",
                "branch",
                "commit",
                "paths",
            }:
                errors.append(f"fuente inválida: {source!r}")
                continue
            for key in ("agent", "branch", "commit"):
                if not isinstance(source.get(key), str) or not source.get(key):
                    errors.append(f"fuente sin {key}")
            if not isinstance(source.get("commit"), str) or not COMMIT_RE.fullmatch(source["commit"]):
                errors.append(f"fuente con commit inválido: {source.get('agent')}")
            paths = source.get("paths")
            if not isinstance(paths, list) or paths != sorted(set(paths)):
                errors.append(f"paths inválidos en fuente: {source.get('agent')}")
                continue
            for rel in paths:
                change = changes.get(rel)
                if not isinstance(change, dict):
                    errors.append(f"fuente referencia cambio ausente: {rel}")
                    continue
                if change.get("agent") != source.get("agent") or change.get("commit") != source.get("commit"):
                    errors.append(f"fuente no coincide con cambio: {rel}")
                if rel in seen_paths:
                    errors.append(f"ruta duplicada entre fuentes: {rel}")
                seen_paths.add(rel)
        if sources and seen_paths != set(changes):
            errors.append("external_changes tiene rutas fuera de sources")
        if not sources and changes:
            errors.append("external_changes sin sources")

    tarball_name = manifest.get("tarball")
    tarball = pkg_dir / str(tarball_name)
    if tarball.is_symlink() or not tarball.is_file():
        return manifest, errors + [f"tarball ausente o no regular: {tarball_name}"]
    actual_tar_sha = sha256_file(tarball)
    if manifest.get("tarball_sha256") != actual_tar_sha:
        errors.append("tarball_sha256 no coincide con el tarball")
    top = f"zankouria-profiles-{pkgver}"
    try:
        with tarfile.open(tarball, "r:gz") as archive:
            members = archive.getmembers()
            seen: set[str] = set()
            for member in members:
                if member.name == top:
                    rel = ""
                elif member.name.startswith(top + "/"):
                    rel = member.name[len(top) + 1 :]
                else:
                    errors.append(f"miembro fuera de {top}: {member.name}")
                    continue
                if member.issym() or member.islnk():
                    errors.append(f"symlink/hardlink no permitido: {member.name}")
                    continue
                if member.isdir():
                    if member.mode & 0o777 != 0o755:
                        errors.append(f"modo de directorio inesperado: {member.name}")
                    continue
                if not member.isfile():
                    errors.append(f"tipo de miembro no permitido: {member.name}")
                    continue
                if rel in seen:
                    errors.append(f"archivo duplicado en tarball: {rel}")
                    continue
                seen.add(rel)
                if rel not in by_path:
                    errors.append(f"archivo extra en tarball no listado: {rel}")
                    continue
                if member.mode & 0o777 != int(by_path[rel]["mode"], 8):
                    errors.append(f"modo en tarball distinto: {rel}")
                data = archive.extractfile(member).read()
                if sha256_bytes(data) != by_path[rel]["sha256"]:
                    errors.append(f"hash en tarball distinto: {rel}")
            missing = sorted(set(by_path) - seen)
            if missing:
                errors.append(f"faltan archivos en tarball: {missing[:5]}")
    except (OSError, tarfile.TarError) as exc:
        errors.append(f"tarball ilegible: {exc}")
    return manifest, errors


def verify_source_dir(manifest: dict, source_dir: Path) -> list[str]:
    errors: list[str] = []
    if source_dir.is_symlink() or not source_dir.is_dir():
        return [f"source-dir no es directorio regular: {source_dir}"]
    entries = manifest.get("files")
    if not isinstance(entries, list):
        return ["manifest sin files"]
    expected = {
        entry["path"]: entry
        for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get("path"), str)
    }
    found: dict[str, Path] = {}
    for path in source_dir.rglob("*"):
        if "__pycache__" in path.parts:
            continue
        if path.is_symlink():
            errors.append(f"symlink en árbol combinado: {path.relative_to(source_dir)}")
            continue
        if path.is_file():
            if path.suffix == ".pyc":
                continue
            found[path.relative_to(source_dir).as_posix()] = path
    extra = sorted(set(found) - set(expected))
    missing = sorted(set(expected) - set(found))
    if extra:
        errors.append(f"archivos extra en árbol combinado: {extra[:10]}")
    if missing:
        errors.append(f"faltan archivos en árbol combinado: {missing[:10]}")
    for rel in sorted(set(found) & set(expected)):
        if sha256_file(found[rel]) != expected[rel].get("sha256"):
            errors.append(f"contenido distinto del snapshot en árbol combinado: {rel}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--package-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="directorio del paquete zankouria-profiles",
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=None,
        help="árbol profiles/ combinado para verificación byte a byte",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    manifest, errors = verify_manifest_and_tarball(args.package_dir)
    if args.source_dir is not None and not errors:
        errors.extend(verify_source_dir(manifest, args.source_dir))
    elif args.source_dir is not None and errors:
        # También reportar diferencias de fuente aunque el empaquetado falle.
        if manifest:
            errors.extend(verify_source_dir(manifest, args.source_dir))
    result = {
        "ok": not errors,
        "package_dir": str(args.package_dir),
        "source_dir": str(args.source_dir) if args.source_dir is not None else None,
        "files": len(manifest.get("files", [])) if isinstance(manifest, dict) else 0,
        "combined_tree_sha256": (
            manifest.get("combined_tree_sha256") if isinstance(manifest, dict) else None
        ),
        "tarball_sha256": (
            manifest.get("tarball_sha256") if isinstance(manifest, dict) else None
        ),
        "errors": errors,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        if errors:
            for error in errors:
                print(f"ERROR: {error}")
        else:
            print(
                f"OK: snapshot zankouria-profiles verificado "
                f"({result['files']} archivos, checker={result['combined_tree_sha256']})"
            )
            if args.source_dir is not None:
                print(f"OK: árbol combinado coincide byte a byte: {args.source_dir}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
