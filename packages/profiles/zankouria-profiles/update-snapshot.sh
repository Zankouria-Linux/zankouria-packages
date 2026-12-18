#!/usr/bin/env bash
# Regenera de forma determinista el tarball y snapshot-manifest.json de
# zankouria-profiles desde profiles/. Uso opcional (pre-integración de PR #8):
#   update-snapshot.sh --validator /ruta/a/validate_profiles.py
# Imprime el sha256sum nuevo; hay que actualizar sha256sums en PKGBUILD y
# regenerar .SRCINFO con: makepkg --printsrcinfo > .SRCINFO
set -euo pipefail

export LC_ALL=C
export TZ=UTC
umask 022

validator_override=""
if [[ $# -gt 0 ]]; then
    if [[ $# -ne 2 || "$1" != "--validator" ]]; then
        echo "uso: $0 [--validator RUTA]" >&2
        exit 2
    fi
    validator_override=$2
fi

pkgdir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
root=$(cd "$pkgdir/../../.." && pwd)
profiles="$root/profiles"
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
# Normaliza permisos de directorios y archivos independientemente del checkout/umask.
find "$stage/zankouria-profiles-$pkgver" -type d -exec chmod 755 {} +
find "$stage/zankouria-profiles-$pkgver" -type f -exec chmod 644 {} +
chmod 755 "$stage/zankouria-profiles-$pkgver/validate_profiles.py"

tar --sort=name --mtime='@1767225600' --owner=0 --group=0 --numeric-owner \
    --format=gnu -C "$stage" -cf - "zankouria-profiles-$pkgver" | gzip -n -9 > "$out"

python3 - "$stage/zankouria-profiles-$pkgver" "$out" "$manifest" "$pkgver" <<'PY'
import hashlib
import json
import sys
from pathlib import Path

root, tarball, manifest_path = (Path(arg) for arg in sys.argv[1:4])
pkgver = sys.argv[4]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


files = []
for path in sorted(item for item in root.rglob("*") if item.is_file()):
    rel = path.relative_to(root).as_posix()
    mode = f"{path.stat().st_mode & 0o777:04o}"
    files.append({"path": rel, "mode": mode, "sha256": sha256(path)})
validator = next(item for item in files if item["path"] == "validate_profiles.py")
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
