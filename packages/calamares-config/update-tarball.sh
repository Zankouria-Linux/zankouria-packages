#!/usr/bin/env bash
# Regenera el tarball reproducible zankouria-calamares-config-0.1.0.tar.gz
# desde files/ y docs/. Construye el tar con metadatos explícitos (directorios
# 0755, archivos 0644/0755, uid/gid 0, mtime fijo, orden ordenado) mediante
# Python stdlib y escribe un gzip con bloques stored (sin zlib/gzip externos),
# por lo que el resultado no depende de umask, locale, tar, gzip ni zlib.
# Imprime el sha256 resultante.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PKGVER="0.1.0"
NAME="zankouria-calamares-config-${PKGVER}"
OUT="${1:-$ROOT/${NAME}.tar.gz}"

exec python3 - "$ROOT" "$OUT" "$PKGVER" "$NAME" <<'PY'
import hashlib
import io
import struct
import sys
import tarfile
import zlib
from pathlib import Path

pkg = Path(sys.argv[1])
out = Path(sys.argv[2])
pkgver = sys.argv[3]
top = sys.argv[4]
files_dir = pkg / "files"
docs_dir = pkg / "docs"
fixed_mtime = 1767225600

entries: dict[str, tuple[bool, int, bytes]] = {}


def add_dir(rel: str) -> None:
    if not rel or rel == ".":
        return
    parent = Path(rel).parent.as_posix()
    if parent not in ("", "."):
        add_dir(parent)
    if rel not in entries:
        entries[rel] = (True, 0o755, b"")
    elif not entries[rel][0]:
        raise SystemExit(f"ERROR: ruta es archivo y directorio a la vez: {rel}")


def add_file(rel: str, mode: int, data: bytes) -> None:
    parent = Path(rel).parent.as_posix()
    add_dir(parent)
    if rel in entries:
        raise SystemExit(f"ERROR: entrada duplicada en tarball: {rel}")
    entries[rel] = (False, mode, data)


def source_files(root: Path):
    if not root.is_dir() or root.is_symlink():
        raise SystemExit(f"ERROR: directorio fuente ausente o symlink: {root}")
    for path in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise SystemExit(f"ERROR: symlink no permitido en fuente: {rel}")
        if path.is_dir():
            continue
        if path.is_file():
            yield rel, path
        else:
            raise SystemExit(f"ERROR: entrada no regular en fuente: {rel}")


for rel, path in source_files(files_dir):
    mode = 0o755 if rel.startswith("usr/lib/zankouria/calamares/") and rel.endswith(".sh") else 0o644
    add_file(rel, mode, path.read_bytes())

for name in ("README.md", "PRUEBAS.md"):
    add_file(
        f"usr/share/doc/zankouria-calamares-config/{name}",
        0o644,
        (docs_dir / name).read_bytes(),
    )

tar_buf = io.BytesIO()
with tarfile.open(fileobj=tar_buf, mode="w", format=tarfile.GNU_FORMAT, encoding="utf-8") as archive:
    root_info = tarfile.TarInfo(top)
    root_info.type = tarfile.DIRTYPE
    root_info.mode = 0o755
    root_info.uid = 0
    root_info.gid = 0
    root_info.uname = ""
    root_info.gname = ""
    root_info.mtime = fixed_mtime
    root_info.size = 0
    archive.addfile(root_info)

    for rel in sorted(entries):
        is_dir, mode, data = entries[rel]
        info = tarfile.TarInfo(f"{top}/{rel}")
        info.mode = mode
        info.uid = 0
        info.gid = 0
        info.uname = ""
        info.gname = ""
        info.mtime = fixed_mtime
        if is_dir:
            info.type = tarfile.DIRTYPE
            info.size = 0
            archive.addfile(info)
        else:
            info.type = tarfile.REGTYPE
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
tar_data = tar_buf.getvalue()


def gzip_stored(data: bytes) -> bytes:
    header = b"\x1f\x8b\x08\x00" + struct.pack("<I", 0) + b"\x00\xff"
    blocks = []
    if not data:
        blocks.append(b"\x01\x00\x00\xff\xff")
    else:
        offset = 0
        total = len(data)
        while offset < total:
            chunk = data[offset:offset + 65535]
            offset += len(chunk)
            final = offset == total
            blocks.append(
                bytes([1 if final else 0])
                + struct.pack("<HH", len(chunk), (~len(chunk)) & 0xFFFF)
                + chunk
            )
    trailer = struct.pack(
        "<II", zlib.crc32(data) & 0xFFFFFFFF, len(data) & 0xFFFFFFFF
    )
    return header + b"".join(blocks) + trailer


payload = gzip_stored(tar_data)
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(payload)
print(f"{hashlib.sha256(payload).hexdigest()}  {out}")
PY
