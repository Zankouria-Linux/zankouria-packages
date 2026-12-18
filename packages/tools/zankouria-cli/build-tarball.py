#!/usr/bin/env python3
"""Genera zankouria-cli-<pkgver>.tar.gz de forma determinista y portable.

No usa los binarios tar/gzip ni la compresión zlib del sistema: escribe un tar
POSIX ustar mínimo y un gzip con bloques deflate almacenados (RFC 1951/1952) y
cabecera fija. Así el archivo resultante es idéntico byte a byte entre locales,
contenedores CI y versiones de tar/gzip/zlib/Python, con orden, mtime, owner,
permisos y contenido normalizados.

Uso: python3 build-tarball.py [SALIDA] [--overlay DIR] [--overlay-rev REV]

`--overlay DIR` (o `ZANKOURIA_CLI_OVERLAY=DIR`) toma de otro checkout de
zankouria-cli solo los módulos de diagnóstico propiedad de Agent 3
(`zankourialib/{doctor,system,repo,gpu}.py` y módulos `*.py` nuevos que no
existan en la base), sin permitir sobrescribir `cli.py`/`profiles.py`/
`welcome.py`/`util.py` ni otros archivos del paquete. Así el tarball final
puede incluir los cambios de diagnóstico sin editar esas fuentes en la rama
de transacción CLI. Cuando se usa overlay se añade
`DIAGNOSTICS-PROVENANCE.json` (hashes SHA-256 de cada módulo superpuesto y
revisión `--overlay-rev`/`ZANKOURIA_CLI_OVERLAY_REV`) para trazabilidad y
verificación de contingencia.
"""

from __future__ import annotations

import binascii
import hashlib
import json
import os
import re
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
DIAGNOSTICS_OWNED = (
    "zankourialib/doctor.py",
    "zankourialib/system.py",
    "zankourialib/repo.py",
    "zankourialib/gpu.py",
)
DIAGNOSTICS_RESERVED = {"cli.py", "profiles.py", "welcome.py", "util.py", "__init__.py"}
MODULE_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]*\.py$")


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


def _overlay_files(overlay_dir: Path) -> dict[str, bytes]:
    """Archivos de diagnóstico permitidos desde un checkout overlay."""
    overlay_pkg = Path(overlay_dir)
    lib_dir = overlay_pkg / "zankourialib"
    if not lib_dir.is_dir():
        raise FileNotFoundError(f"overlay sin zankourialib/: {overlay_pkg}")
    result: dict[str, bytes] = {}
    for rel in DIAGNOSTICS_OWNED:
        path = overlay_pkg / rel
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError(f"overlay sin archivo regular {rel}")
        result[rel] = path.read_bytes()
    for path in sorted(lib_dir.glob("*.py")):
        if path.name in DIAGNOSTICS_RESERVED or not MODULE_NAME_RE.fullmatch(path.name):
            continue
        rel = f"zankourialib/{path.name}"
        if rel in DIAGNOSTICS_OWNED:
            continue
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"módulo overlay inválido: {rel}")
        if (PKG_DIR / rel).exists():
            # No sobrescribir módulos existentes que no son de Agent 3.
            continue
        result[rel] = path.read_bytes()
    return result


def _overlay_manifest(overlay_files: dict[str, bytes], revision: str) -> bytes:
    manifest = {
        "schema_version": "1.0",
        "kind": "zankouria.cli.diagnostics-overlay",
        "source_revision": revision or "unspecified",
        "files": [
            {
                "path": path,
                "sha256": hashlib.sha256(data).hexdigest(),
                "size": len(data),
            }
            for path, data in sorted(overlay_files.items())
        ],
    }
    return (json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode(
        "ascii"
    )


def _collect_entries(
    overlay_dir=None, overlay_revision: str | None = None
) -> list[tuple[str, str, bytes | None, int]]:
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
    if overlay_dir is not None:
        overlay_files = _overlay_files(Path(overlay_dir))
        for rel_path, data in overlay_files.items():
            rel = f"{TOP}/{rel_path}"
            files[rel] = data
            parent = Path(rel).parent.as_posix()
            while parent and parent != ".":
                dirs.add(parent + "/")
                parent = Path(parent).parent.as_posix()
        manifest = _overlay_manifest(overlay_files, overlay_revision or "")
        files[f"{TOP}/DIAGNOSTICS-PROVENANCE.json"] = manifest
    for name in sorted(dirs):
        entries.append((name, "5", None, 0o755))
    for name in sorted(files):
        base = name.rsplit("/", 1)[-1]
        mode = 0o755 if base in EXECUTABLE else 0o644
        entries.append((name, "0", files[name], mode))
    entries.sort(key=lambda item: item[0])
    return entries


def build_tar_bytes(overlay_dir=None, overlay_revision: str | None = None) -> bytes:
    chunks: list[bytes] = []
    for name, typeflag, content, mode in _collect_entries(
        overlay_dir=overlay_dir, overlay_revision=overlay_revision
    ):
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


def build_tarball_bytes(overlay_dir=None, overlay_revision: str | None = None) -> bytes:
    return gzip_stored_bytes(
        build_tar_bytes(overlay_dir=overlay_dir, overlay_revision=overlay_revision)
    )


def _parse_args(argv: list[str]) -> tuple[Path, Path | None, str | None]:
    out = None
    overlay = os.environ.get("ZANKOURIA_CLI_OVERLAY") or None
    revision = os.environ.get("ZANKOURIA_CLI_OVERLAY_REV") or None
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ("-h", "--help"):
            print(__doc__)
            raise SystemExit(0)
        if arg == "--overlay":
            if index + 1 >= len(argv):
                raise SystemExit("--overlay requiere un directorio")
            overlay = argv[index + 1]
            index += 2
            continue
        if arg.startswith("--overlay="):
            overlay = arg.split("=", 1)[1]
            index += 1
            continue
        if arg == "--overlay-rev":
            if index + 1 >= len(argv):
                raise SystemExit("--overlay-rev requiere una revisión")
            revision = argv[index + 1]
            index += 2
            continue
        if arg.startswith("--overlay-rev="):
            revision = arg.split("=", 1)[1]
            index += 1
            continue
        if out is None:
            out = Path(arg)
            index += 1
            continue
        raise SystemExit(f"argumento inesperado: {arg}")
    return (
        out or (PKG_DIR / f"{TOP}.tar.gz"),
        (Path(overlay) if overlay else None),
        revision,
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    out, overlay, revision = _parse_args(args)
    data = build_tarball_bytes(overlay_dir=overlay, overlay_revision=revision)
    out.write_bytes(data)
    print(f"{out} {len(data)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
