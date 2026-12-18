#!/usr/bin/env bash
# Resincroniza completamente el snapshot zankouria-profiles desde profiles/ o
# un árbol combinado: tarball determinista, snapshot-manifest.json (con
# provenance opcional), sha256sums de PKGBUILD, .SRCINFO y hash esperado del
# validador en tests/ci/test_zankouria_profiles_package.py.
#
# Uso (desde cualquier cwd):
#   packages/profiles/zankouria-profiles/resync-snapshot.sh \
#     [--validator RUTA] [--source-dir DIR] [--provenance JSON] [--no-verify]
#
# Sin --source-dir usa <repo>/profiles (flujo post-integración normal).
# Con --source-dir empaqueta un árbol combinado externo y verifica byte a byte
# con verify-combined-snapshot.py. No hace push/commit.
set -euo pipefail

export LC_ALL=C
export TZ=UTC
umask 022

pkgdir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
root=$(cd "$pkgdir/../../.." && pwd)
pkgbuild="$pkgdir/PKGBUILD"
srcinfo="$pkgdir/.SRCINFO"
manifest="$pkgdir/snapshot-manifest.json"
snapshot_test="$root/tests/ci/test_zankouria_profiles_package.py"
verify=1
source_dir=""
update_args=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-verify)
            verify=0
            shift
            ;;
        --validator)
            [[ $# -ge 2 ]] || { echo "--validator requiere ruta" >&2; exit 2; }
            update_args+=("$1" "$2")
            shift 2
            ;;
        --source-dir)
            [[ $# -ge 2 ]] || { echo "--source-dir requiere directorio" >&2; exit 2; }
            update_args+=("$1" "$2")
            source_dir=$2
            shift 2
            ;;
        --provenance)
            [[ $# -ge 2 ]] || { echo "--provenance requiere archivo JSON" >&2; exit 2; }
            update_args+=("$1" "$2")
            shift 2
            ;;
        -h|--help)
            sed -n '2,15p' "${BASH_SOURCE[0]}"
            exit 0
            ;;
        *)
            echo "argumento desconocido: $1 (uso: [--validator RUTA] [--source-dir DIR] [--provenance JSON] [--no-verify])" >&2
            exit 2
            ;;
    esac
done

bash "$pkgdir/update-snapshot.sh" "${update_args[@]}" >/dev/null

tarball_sha=$(sha256sum "$pkgdir/zankouria-profiles-0.1.0.tar.gz" | awk '{print $1}')
notice_sha=$(sha256sum "$pkgdir/NOTICE" | awk '{print $1}')
validator_sha=$(python3 - "$manifest" <<'PY'
import json, sys
manifest = json.load(open(sys.argv[1], encoding="utf-8"))
print(manifest["validator"]["sha256"])
PY
)

python3 - "$pkgbuild" "$tarball_sha" "$notice_sha" <<'PY'
import re
import sys
from pathlib import Path

pkgbuild = Path(sys.argv[1])
tarball_sha, notice_sha = sys.argv[2], sys.argv[3]
text = pkgbuild.read_text(encoding="utf-8")
replacement = f"sha256sums=('{tarball_sha}' '{notice_sha}')"
updated, count = re.subn(r"sha256sums=\([^)]*\)", replacement, text, count=1)
if count != 1:
    raise SystemExit("no se encontró sha256sums= en PKGBUILD")
pkgbuild.write_text(updated, encoding="utf-8")
PY

if command -v makepkg >/dev/null 2>&1; then
    tmp_srcinfo=$(mktemp "$pkgdir/.SRCINFO.XXXXXX")
    trap 'rm -f "$tmp_srcinfo"' EXIT
    (cd "$pkgdir" && makepkg --printsrcinfo >"$tmp_srcinfo")
    mv "$tmp_srcinfo" "$srcinfo"
    trap - EXIT
else
    echo "ERROR: makepkg no disponible; no se puede regenerar .SRCINFO verificable" >&2
    exit 1
fi

python3 - "$snapshot_test" "$validator_sha" <<'PY'
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
validator_sha = sys.argv[2]
text = path.read_text(encoding="utf-8")
pattern = re.compile(
    r'(EXPECTED_AGENT8_VALIDATOR_SHA256\s*=\s*\(\s*\n\s*")([0-9a-f]{64})(")'
)
updated, count = pattern.subn(rf"\g<1>{validator_sha}\g<3>", text)
if count != 1:
    raise SystemExit("no se pudo actualizar EXPECTED_AGENT8_VALIDATOR_SHA256")
path.write_text(updated, encoding="utf-8")
PY

if [[ -n "$source_dir" ]]; then
    python3 "$pkgdir/verify-combined-snapshot.py" --source-dir "$source_dir"
fi

echo "tarball_sha256=$tarball_sha"
echo "validator_sha256=$validator_sha"
echo "notice_sha256=$notice_sha"

if [[ "$verify" -eq 1 ]]; then
    (cd "$root" && python3 -m unittest discover -s tests/ci -p 'test_zankouria_profiles_package.py' -v)
fi
