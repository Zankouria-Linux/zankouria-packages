#!/usr/bin/env bash
# Regenera de forma determinista el tarball de zankouria-profiles desde profiles/.
# Imprime el sha256sum nuevo; hay que actualizar sha256sums en PKGBUILD y
# regenerar .SRCINFO con: makepkg --printsrcinfo > .SRCINFO
set -euo pipefail

pkgdir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
root=$(cd "$pkgdir/../../.." && pwd)
profiles="$root/profiles"
pkgver=$(sed -n 's/^pkgver=//p' "$pkgdir/PKGBUILD")
out="$pkgdir/zankouria-profiles-$pkgver.tar.gz"

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/zankouria-profiles-$pkgver"
cp -a "$profiles"/. "$stage/zankouria-profiles-$pkgver/"
find "$stage" -name __pycache__ -type d -prune -exec rm -rf {} +
find "$stage/zankouria-profiles-$pkgver" -type f -exec chmod 644 {} +
chmod 755 "$stage/zankouria-profiles-$pkgver/validate_profiles.py"

tar --sort=name --mtime='@1767225600' --owner=0 --group=0 --numeric-owner \
    --format=gnu -C "$stage" -cf - "zankouria-profiles-$pkgver" | gzip -n -9 > "$out"
sha256sum "$out"
