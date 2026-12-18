#!/usr/bin/env python3
"""Genera zankouria-cli-<pkgver>.tar.gz de forma determinista y portable.

No usa los binarios tar/gzip ni la compresión zlib del sistema: escribe un tar
POSIX ustar mínimo y un gzip con bloques deflate almacenados (RFC 1951/1952) y
cabecera fija. Así el archivo resultante es idéntico byte a byte entre locales,
contenedores CI y versiones de tar/gzip/zlib/Python, con orden, mtime, owner,
permisos y contenido normalizados.

Uso: python3 build-tarball.py [SALIDA]
"""

from __future__ import annotations

import binascii
import struct
import sys
from pathlib import Path

PKG_DIR = Path(__file__).resolve().parent
PKGVER = "0.1.0"
TOP = f"zankouria-cli-{PKGVER}"
MTIME = 1767225600  # 2026-01-01T00:00:00Z fijo
INCLUDE = (
    "zankouria",
    "NOTICE",
    "zankourialib",
    "completions",
    "autostart",
    "plasma-welcomerc",
    "zankouria-welcome-autostart",
)
EXECUTABLE = {"zankouria", "zankouria-welcome-autostart"}


def _ustar_header(name: str, mode: int, size: int, typeflag: str) -> bytes:
    name_b = name.encode("ascii")
    if len(name_b) > 100:
        raise ValueError(f"nombre ustar demasiado largo: {name}")
    header = bytearray(512)
    header[0 : len(name_b)] = name_b
    header[100:108] = f"{mode:07o}\0".encode("ascii")
    header[108:116] = b"0000000\0"
    header[116:124] = b"0000000\0"
    header[124:136] = f"{size:011o}\0".encode("ascii")
    header[136:148] = f"{MTIME:011o}\0".encode("ascii")
    header[148:156] = b"        "
    header[156:157] = typeflag.encode("ascii")
    header[257:263] = b"ustar\0"
    header[263:265] = b"00"
    checksum = sum(header)
    header[148:156] = f"{checksum:06o}\0 ".encode("ascii")
    return bytes(header)


def _collect_entries() -> list[tuple[str, str, bytes | None, int]]:
    """Devuelve entradas (ruta tar, tipo, contenido, modo) ordenadas."""
    entries: list[tuple[str, str, bytes | None, int]] = []
    dirs: set[str] = {f"{TOP}/"}
    files: dict[str, bytes] = {}
    for item in INCLUDE:
        src = PKG_DIR / item
        if src.is_file():
            rel = f"{TOP}/{item}"
            files[rel] = src.read_bytes()
        elif src.is_dir():
            for path in sorted(src.rglob("*")):
                if "__pycache__" in path.parts or path.suffix == ".pyc" or not path.is_file():
                    continue
                rel_path = path.relative_to(PKG_DIR).as_posix()
                rel = f"{TOP}/{rel_path}"
                files[rel] = path.read_bytes()
                parent = Path(rel).parent.as_posix()
                while parent and parent != ".":
                    dirs.add(parent + "/")
                    parent = Path(parent).parent.as_posix()
                if rel_path in EXECUTABLE:
                    continue
        else:
            raise FileNotFoundError(src)
    for name in sorted(dirs):
        entries.append((name, "5", None, 0o755))
    for name in sorted(files):
        base = name.rsplit("/", 1)[-1]
        mode = 0o755 if base in EXECUTABLE else 0o644
        entries.append((name, "0", files[name], mode))
    entries.sort(key=lambda item: item[0])
    return entries


def build_tar_bytes() -> bytes:
    chunks: list[bytes] = []
    for name, typeflag, content, mode in _collect_entries():
        data = content or b""
        chunks.append(_ustar_header(name, mode, len(data), typeflag))
        if data:
            chunks.append(data)
            pad = (-len(data)) % 512
            if pad:
                chunks.append(b"\0" * pad)
    chunks.append(b"\0" * 1024)
    return b"".join(chunks)


def gzip_stored_bytes(tar_bytes: bytes) -> bytes:
    """gzip RFC 1952 con deflate almacenado (RFC 1951), sin encoder zlib."""
    header = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\x03"
    blocks: list[bytes] = []
    offset = 0
    total = len(tar_bytes)
    if total == 0:
        blocks.append(struct.pack("<BHH", 0x01, 0, 0xFFFF))
    while offset < total:
        chunk = tar_bytes[offset : offset + 65535]
        offset += len(chunk)
        final = 0x01 if offset >= total else 0x00
        length = len(chunk)
        blocks.append(struct.pack("<BHH", final, length, 0xFFFF ^ length))
        blocks.append(chunk)
    crc = binascii.crc32(tar_bytes) & 0xFFFFFFFF
    trailer = struct.pack("<II", crc, total & 0xFFFFFFFF)
    return header + b"".join(blocks) + trailer


def build_tarball_bytes() -> bytes:
    return gzip_stored_bytes(build_tar_bytes())


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    out = Path(args[0]) if args else PKG_DIR / f"{TOP}.tar.gz"
    data = build_tarball_bytes()
    out.write_bytes(data)
    print(f"{out} {len(data)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
