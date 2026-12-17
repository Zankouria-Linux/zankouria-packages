#!/usr/bin/env bash
# Regenera el tarball determinista zankouria-calamares-config-0.1.0.tar.gz
# desde files/ y docs/. Imprime el sha256 resultante.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKGVER="0.1.0"
NAME="zankouria-calamares-config-${PKGVER}"
OUT="${1:-$ROOT/${NAME}.tar.gz}"

stage="$(mktemp -d "${TMPDIR:-/tmp}/zankouria-calamares-config.XXXXXX")"
trap 'rm -rf -- "$stage"' EXIT

mkdir -p "$stage/$NAME/usr/share/doc/zankouria-calamares-config"
cp -a "$ROOT/files/etc" "$stage/$NAME/"
cp -a "$ROOT/files/usr/lib" "$stage/$NAME/usr/"
cp -a "$ROOT/docs/README.md" "$ROOT/docs/PRUEBAS.md" \
    "$stage/$NAME/usr/share/doc/zankouria-calamares-config/"

find "$stage/$NAME" -type f -exec chmod 0644 {} +
chmod 0755 "$stage/$NAME/usr/lib/zankouria/calamares/"*.sh

tar --sort=name --mtime='@1767225600' --owner=0 --group=0 --numeric-owner \
    --format=gnu -C "$stage" -cf - "$NAME" | gzip -n -9 > "$OUT"

sha256sum "$OUT"
