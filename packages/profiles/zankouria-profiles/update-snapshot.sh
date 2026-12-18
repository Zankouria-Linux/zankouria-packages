#!/usr/bin/env bash
# Regenera de forma determinista el tarball y snapshot-manifest.json de
# zankouria-profiles.
#
# Uso:
#   update-snapshot.sh [--validator RUTA] [--source-dir DIR] [--provenance JSON]
#
# --source-dir DIR: árbol profiles/ combinado a empaquetar (por defecto
#   <repo>/profiles). Útil para pre-integración de ramas de perfiles.
# --provenance JSON: metadatos de procedencia de fuentes externas (commits,
#   cambios por archivo con sha256 base/snapshot); se validan y se incrustan
#   en snapshot-manifest.json.
# Imprime el sha256sum nuevo; resync-snapshot.sh actualiza PKGBUILD/.SRCINFO/test.
set -euo pipefail

export LC_ALL=C
export TZ=UTC
umask 022

validator_override=""
source_dir=""
provenance_file=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --validator)
            [[ $# -ge 2 ]] || { echo "--validator requiere ruta" >&2; exit 2; }
            validator_override=$2
            shift 2
            ;;
        --source-dir)
            [[ $# -ge 2 ]] || { echo "--source-dir requiere directorio" >&2; exit 2; }
            source_dir=$2
            shift 2
            ;;
        --provenance)
            [[ $# -ge 2 ]] || { echo "--provenance requiere archivo JSON" >&2; exit 2; }
            provenance_file=$2
            shift 2
            ;;
        -h|--help)
            sed -n '2,16p' "${BASH_SOURCE[0]}"
            exit 0
            ;;
        *)
            echo "uso: $0 [--validator RUTA] [--source-dir DIR] [--provenance JSON]" >&2
            exit 2
            ;;
    esac
done

pkgdir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
root=$(cd "$pkgdir/../../.." && pwd)
if [[ -n "$source_dir" ]]; then
    if [[ ! -d "$source_dir" || -L "$source_dir" ]]; then
        echo "source-dir no es un directorio regular: $source_dir" >&2
        exit 1
    fi
    profiles=$(cd "$source_dir" && pwd)
else
    profiles="$root/profiles"
fi
if [[ -n "$provenance_file" ]]; then
    if [[ ! -f "$provenance_file" || -L "$provenance_file" ]]; then
        echo "provenance no es un archivo regular: $provenance_file" >&2
        exit 1
    fi
fi
pkgver=$(sed -n 's/^pkgver=//p' "$pkgdir/PKGBUILD")
out="$pkgdir/zankouria-profiles-$pkgver.tar.gz"
manifest="$pkgdir/snapshot-manifest.json"

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/zankouria-profiles-$pkgver"
cp -a "$profiles"/. "$stage/zankouria-profiles-$pkgver/"
if [[ -n "$validator_override" ]]; then
    if [[ ! -f "$validator_override" || -L "$validator_override" ]]; then
        echo "validator override no es archivo regular: $validator_override" >&2
        exit 1
    fi
    cp "$validator_override" "$stage/zankouria-profiles-$pkgver/validate_profiles.py"
fi
find "$stage" -name __pycache__ -type d -prune -exec rm -rf {} +
find "$stage" -name '*.pyc' -type f -delete
# Normaliza permisos de directorios y archivos independientemente del checkout/umask.
find "$stage/zankouria-profiles-$pkgver" -type d -exec chmod 755 {} +
find "$stage/zankouria-profiles-$pkgver" -type f -exec chmod 644 {} +
chmod 755 "$stage/zankouria-profiles-$pkgver/validate_profiles.py"

tar --sort=name --mtime='@1767225600' --owner=0 --group=0 --numeric-owner \
    --format=gnu -C "$stage" -cf - "zankouria-profiles-$pkgver" | gzip -n -9 > "$out"

python3 - "$stage/zankouria-profiles-$pkgver" "$out" "$manifest" "$pkgver" "$provenance_file" <<'PY'
import hashlib
import json
import re
import sys
from pathlib import Path

root, tarball, manifest_path = (Path(arg) for arg in sys.argv[1:4])
pkgver = sys.argv[4]
provenance_path = sys.argv[5] if len(sys.argv) > 5 else ""
HEX64 = re.compile(r"^[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_tree_hash(entries: list[dict]) -> str:
    payload = "\n".join(
        f"{entry['path']}:{entry['mode']}:{entry['sha256']}"
        for entry in sorted(entries, key=lambda item: item["path"])
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


files = []
for path in sorted(item for item in root.rglob("*") if item.is_file()):
    rel = path.relative_to(root).as_posix()
    mode = f"{path.stat().st_mode & 0o777:04o}"
    files.append({"path": rel, "mode": mode, "sha256": sha256(path)})
validator = next(item for item in files if item["path"] == "validate_profiles.py")
entry_map = {entry["path"]: entry for entry in files}


def fail(message: str) -> None:
    raise SystemExit(f"provenance inválida: {message}")


def load_provenance() -> dict:
    if not provenance_path:
        return {
            "schema_version": 1,
            "base_commit": "",
            "sources": [],
            "external_changes": {},
        }
    try:
        prov = json.loads(Path(provenance_path).read_text(encoding="utf-8"))
    except Exception as exc:
        fail(f"no se pudo leer JSON: {exc}")
    if not isinstance(prov, dict):
        fail("debe ser un objeto")
    if set(prov) != {"schema_version", "base_commit", "sources", "external_changes"}:
        fail(f"claves inesperadas: {sorted(prov)}")
    if prov["schema_version"] != 1:
        fail("schema_version debe ser 1")
    base_commit = prov["base_commit"]
    if not isinstance(base_commit, str) or (
        base_commit and not COMMIT_RE.fullmatch(base_commit)
    ):
        fail("base_commit inválido")
    changes = prov["external_changes"]
    if not isinstance(changes, dict):
        fail("external_changes debe ser objeto")
    for rel, change in changes.items():
        if not isinstance(rel, str) or rel not in entry_map:
            fail(f"external_changes referencia archivo ausente del snapshot: {rel!r}")
        if not isinstance(change, dict) or set(change) != {
            "agent",
            "commit",
            "change",
            "base_sha256",
            "snapshot_sha256",
        }:
            fail(f"campos inválidos en external_changes[{rel!r}]")
        if not isinstance(change["agent"], str) or not change["agent"]:
            fail(f"agent inválido en {rel}")
        if not isinstance(change["commit"], str) or not COMMIT_RE.fullmatch(
            change["commit"]
        ):
            fail(f"commit inválido en {rel}")
        if change["change"] not in ("added", "modified"):
            fail(f"change inválido en {rel}")
        if change["snapshot_sha256"] != entry_map[rel]["sha256"]:
            fail(f"snapshot_sha256 no coincide con el archivo empaquetado: {rel}")
        base = change["base_sha256"]
        if change["change"] == "added":
            if base is not None:
                fail(f"archivo añadido con base_sha256 no nulo: {rel}")
        elif not isinstance(base, str) or not HEX64.fullmatch(base):
            fail(f"base_sha256 inválido en {rel}")
    sources = prov["sources"]
    if not isinstance(sources, list):
        fail("sources debe ser lista")
    if not changes and sources:
        fail("sources sin external_changes")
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
            fail(f"fuente inválida: {source!r}")
        for key in ("agent", "branch", "commit"):
            if not isinstance(source.get(key), str) or not source.get(key):
                fail(f"fuente sin {key}")
        if not COMMIT_RE.fullmatch(source["commit"]):
            fail(f"commit inválido en fuente {source.get('agent')}")
        paths = source.get("paths")
        if not isinstance(paths, list) or paths != sorted(set(paths)):
            fail(f"paths de fuente debe ser lista ordenada sin duplicados: {source.get('agent')}")
        for rel in paths:
            if rel not in changes:
                fail(f"fuente referencia cambio ausente: {rel}")
            change = changes[rel]
            if change["agent"] != source["agent"] or change["commit"] != source["commit"]:
                fail(f"cambio {rel} no coincide con su fuente")
            if rel in seen_paths:
                fail(f"ruta externa duplicada entre fuentes: {rel}")
            seen_paths.add(rel)
    if sources and seen_paths != set(changes):
        fail("external_changes contiene rutas no atribuidas a sources")
    return prov


manifest_path.write_text(
    json.dumps(
        {
            "format": 1,
            "package": "zankouria-profiles",
            "pkgver": pkgver,
            "tarball": tarball.name,
            "tarball_sha256": sha256(tarball),
            "validator": {
                "path": validator["path"],
                "mode": validator["mode"],
                "sha256": validator["sha256"],
            },
            "combined_tree_sha256": canonical_tree_hash(files),
            "provenance": load_provenance(),
            "files": files,
        },
        ensure_ascii=False,
        indent=2,
    )
    + "\n",
    encoding="utf-8",
)
PY
sha256sum "$out"
