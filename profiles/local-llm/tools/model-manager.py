#!/usr/bin/env python3
"""Gestor de metadatos y descargas explicitas de modelos del perfil local-llm.

Solo biblioteca estandar de Python 3. No descarga nada al listar/mostrar/verificar.
Cada modelo candidato es un JSON en `profiles/local-llm/models/` conforme a
`model-metadata.schema.json`. Un modelo sin fuente oficial verificada se marca
`available: false` y la descarga se bloquea. La descarga exige confirmacion
explicita, valida URL HTTPS (sin dominios reservados/IPs literales/credenciales),
licencia conocida, hash SHA-256 y tamano, y elimina el archivo parcial ante
cualquier discrepancia.
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import re
import shutil
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Iterable

DEFAULT_MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
SCHEMA_FILENAME = "model-metadata.schema.json"
EXIT_OK = 0
EXIT_INVALID = 1
EXIT_UNAVAILABLE = 2
EXIT_NOT_CONFIRMED = 3
EXIT_PRECONDITION = 4
EXIT_HASH_MISMATCH = 5

ALLOWED_TOP_KEYS = {
    "metadata_version",
    "id",
    "display_name",
    "format",
    "quantization",
    "architecture",
    "source",
    "size_bytes",
    "license",
    "checksum",
    "provenance",
    "available",
    "unavailable_reason",
    "recommended_hardware",
}
REQUIRED_TOP = (
    "metadata_version",
    "id",
    "display_name",
    "format",
    "quantization",
    "architecture",
    "source",
    "size_bytes",
    "license",
    "checksum",
    "provenance",
    "available",
    "recommended_hardware",
)
FORMATS = {"gguf", "safetensors", "other"}
VERIFICATION_STATUSES = {
    "declared-by-upstream-not-verified-locally",
    "locally-verified-before-download",
    "locally-verified-after-download",
}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,127}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")
BLOCKED_HOST_SUFFIXES = (".invalid", ".example", ".test", ".localhost", ".local")
BLOCKED_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "example.com",
    "www.example.com",
    "example.org",
    "www.example.org",
    "example.net",
    "www.example.net",
}
UNKNOWN_LICENSE_NAMES = {
    "unknown",
    "desconocida",
    "desconocido",
    "none",
    "n/a",
    "na",
    "unspecified",
    "unlicensed",
    "sin licencia",
}


def _nonempty_str(value: Any, max_len: int = 2000) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= max_len


def validate_url(value: Any, field: str) -> list[str]:
    """Valida una URL de descarga/ficha oficial (HTTPS publica y verificable)."""
    if not isinstance(value, str) or not value:
        return [f"{field}: URL requerida"]
    if len(value) > 2048 or any(ord(ch) < 33 or ch.isspace() for ch in value):
        return [f"{field}: URL con espacios, controles o demasiado larga"]
    try:
        parts = urllib.parse.urlsplit(value)
        _ = parts.port
    except ValueError:
        return [f"{field}: URL mal formada"]
    if parts.scheme != "https":
        return [f"{field}: solo se admite HTTPS (recibido {parts.scheme or 'sin esquema'!r})"]
    if parts.username is not None or parts.password is not None:
        return [f"{field}: URL con credenciales no permitida"]
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or "." not in host:
        return [f"{field}: host ausente o no cualificado"]
    if (
        host in BLOCKED_HOSTS
        or any(host == parent or host.endswith("." + parent) for parent in BLOCKED_HOSTS)
        or any(host.endswith(suffix) for suffix in BLOCKED_HOST_SUFFIXES)
    ):
        return [f"{field}: dominio reservado/ficticio no permitido ({host})"]
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return [f"{field}: no se admiten IPs literales en URLs oficiales"]
    return []


def validate_metadata(record: Any) -> list[str]:
    """Devuelve lista de errores; vacia significa metadatos validos."""
    if not isinstance(record, dict):
        return ["metadatos: se esperaba un objeto JSON"]
    errors: list[str] = []
    unknown = sorted(set(record) - ALLOWED_TOP_KEYS)
    if unknown:
        errors.append(f"metadatos: campos no permitidos {unknown}")
    missing = [key for key in REQUIRED_TOP if key not in record]
    if missing:
        errors.append(f"metadatos: faltan campos obligatorios {missing}")
    if record.get("metadata_version") != 1:
        errors.append("metadata_version: debe ser 1")
    model_id = record.get("id")
    if not isinstance(model_id, str) or not ID_RE.fullmatch(model_id):
        errors.append("id: formato invalido (minusculas, digitos, . _ -)")
    if not _nonempty_str(record.get("display_name"), 200):
        errors.append("display_name: texto no vacio requerido")
    if record.get("format") not in FORMATS:
        errors.append(f"format: debe ser uno de {sorted(FORMATS)}")
    if not _nonempty_str(record.get("quantization"), 64):
        errors.append("quantization: texto no vacio requerido")
    if not _nonempty_str(record.get("architecture"), 100):
        errors.append("architecture: texto no vacio requerido")
    size = record.get("size_bytes")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        errors.append("size_bytes: entero positivo requerido")
    available = record.get("available")
    if not isinstance(available, bool):
        errors.append("available: booleano requerido")
        available = False

    source = record.get("source")
    if not isinstance(source, dict):
        errors.append("source: objeto requerido")
        source = {}
    else:
        extra = sorted(set(source) - {"publisher", "model_card_url", "revision", "artifact_url"})
        if extra:
            errors.append(f"source: campos no permitidos {extra}")
    if not _nonempty_str(source.get("publisher"), 200):
        errors.append("source.publisher: texto no vacio requerido")
    if "model_card_url" in source:
        errors.extend(validate_url(source.get("model_card_url"), "source.model_card_url"))
    if "artifact_url" in source:
        errors.extend(validate_url(source.get("artifact_url"), "source.artifact_url"))
    if "revision" in source and not _nonempty_str(source.get("revision"), 200):
        errors.append("source.revision: texto no vacio requerido")

    lic = record.get("license")
    if not isinstance(lic, dict):
        errors.append("license: objeto requerido")
        lic = {}
    else:
        extra = sorted(set(lic) - {"name", "spdx", "url", "redistribution_allowed", "acceptance_required"})
        if extra:
            errors.append(f"license: campos no permitidos {extra}")
    lic_name = lic.get("name")
    if not _nonempty_str(lic_name, 200):
        errors.append("license.name: texto no vacio requerido")
    else:
        low = lic_name.strip().lower()
        if low in UNKNOWN_LICENSE_NAMES or re.search(r"\bunknown\b|\bdesconocid[ao]\b", low):
            errors.append(f"license.name: licencia Unknown/desconocida no permitida ({lic_name!r})")
    spdx = lic.get("spdx")
    if spdx is not None:
        if not _nonempty_str(spdx, 100):
            errors.append("license.spdx: texto no vacio requerido si se declara")
        elif spdx.strip().upper() in {"NOASSERTION", "NONE", "UNKNOWN"}:
            errors.append(f"license.spdx: valor ambiguo no permitido ({spdx!r})")
    if "url" in lic:
        errors.extend(validate_url(lic.get("url"), "license.url"))
    if not isinstance(lic.get("redistribution_allowed"), bool):
        errors.append("license.redistribution_allowed: booleano requerido")
    if "acceptance_required" in lic and not isinstance(lic.get("acceptance_required"), bool):
        errors.append("license.acceptance_required: booleano requerido si se declara")

    checksum = record.get("checksum")
    if not isinstance(checksum, dict):
        errors.append("checksum: objeto requerido")
        checksum = {}
    else:
        extra = sorted(set(checksum) - {"algorithm", "value"})
        if extra:
            errors.append(f"checksum: campos no permitidos {extra}")
    if checksum.get("algorithm") != "sha256":
        errors.append("checksum.algorithm: debe ser sha256")
    value = checksum.get("value")
    if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
        errors.append("checksum.value: SHA-256 hex lowercase de 64 caracteres requerido")

    prov = record.get("provenance")
    if not isinstance(prov, dict):
        errors.append("provenance: objeto requerido")
        prov = {}
    else:
        extra = sorted(
            set(prov) - {"retrieved_from", "retrieved_at", "verification_status", "notes"}
        )
        if extra:
            errors.append(f"provenance: campos no permitidos {extra}")
    if not _nonempty_str(prov.get("retrieved_from"), 2048):
        errors.append("provenance.retrieved_from: texto no vacio requerido")
    if not isinstance(prov.get("retrieved_at"), str) or not DATETIME_RE.fullmatch(
        prov.get("retrieved_at", "")
    ):
        errors.append("provenance.retrieved_at: fecha ISO-8601 con zona requerida")
    if prov.get("verification_status") not in VERIFICATION_STATUSES:
        errors.append("provenance.verification_status: valor fuera del enum")
    if "notes" in prov and (not isinstance(prov["notes"], str) or len(prov["notes"]) > 1000):
        errors.append("provenance.notes: texto <=1000 caracteres")

    hw = record.get("recommended_hardware")
    if not isinstance(hw, dict):
        errors.append("recommended_hardware: objeto requerido")
        hw = {}
    else:
        extra = sorted(set(hw) - {"min_ram_gb", "min_disk_gb", "notes"})
        if extra:
            errors.append(f"recommended_hardware: campos no permitidos {extra}")
    for key in ("min_ram_gb", "min_disk_gb"):
        val = hw.get(key)
        if not isinstance(val, (int, float)) or isinstance(val, bool) or val < 0:
            errors.append(f"recommended_hardware.{key}: numero >= 0 requerido")
    notes = hw.get("notes")
    if not isinstance(notes, list) or not notes or not all(_nonempty_str(n, 500) for n in notes):
        errors.append("recommended_hardware.notes: lista no vacia de textos requerida")

    if available:
        if "model_card_url" not in source:
            errors.append("source.model_card_url: requerido para modelo disponible")
        if "revision" not in source:
            errors.append("source.revision: requerido para modelo disponible")
        if "artifact_url" not in source:
            errors.append("source.artifact_url: requerido para modelo disponible")
        if "url" not in lic:
            errors.append("license.url: requerida para modelo disponible")
        errors.extend(validate_url(prov.get("retrieved_from"), "provenance.retrieved_from"))
        if isinstance(source.get("artifact_url"), str):
            artifact_path = urllib.parse.urlsplit(source["artifact_url"]).path
            if artifact_path in {"", "/"}:
                errors.append("source.artifact_url: debe apuntar a un archivo")
        if record.get("unavailable_reason"):
            errors.append("unavailable_reason: no debe declararse si available=true")
    else:
        if not _nonempty_str(record.get("unavailable_reason"), 500):
            errors.append("unavailable_reason: texto no vacio requerido si available=false")
    return errors


def load_records(models_dir: Path) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    """Carga metadatos JSON del directorio (excluye el schema)."""
    models_dir = Path(models_dir)
    if not models_dir.is_dir():
        raise FileNotFoundError(f"directorio de modelos inexistente: {models_dir}")
    records: list[dict[str, Any]] = []
    parse_errors: dict[str, list[str]] = {}
    for path in sorted(models_dir.glob("*.json")):
        if path.name == SCHEMA_FILENAME:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            parse_errors[path.name] = [f"JSON invalido: {exc}"]
            continue
        if isinstance(data, dict):
            data = dict(data)
            data["_file"] = path.name
        records.append(data)
    return records, parse_errors


def find_record(models_dir: Path, model_id: str) -> tuple[dict[str, Any] | None, list[str]]:
    records, parse_errors = load_records(models_dir)
    errors: list[str] = []
    for name, errs in parse_errors.items():
        errors.extend(f"{name}: {e}" for e in errs)
    matches = [r for r in records if isinstance(r, dict) and r.get("id") == model_id]
    if not matches:
        errors.append(f"modelo no encontrado: {model_id}")
        return None, errors
    if len(matches) > 1:
        errors.append(f"id duplicado en metadatos: {model_id}")
        return None, errors
    record = dict(matches[0])
    record.pop("_file", None)
    validation = validate_metadata(record)
    if validation:
        return record, validation
    return record, errors


def human_size(num: int) -> str:
    value = float(num)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.2f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{num} B"


def format_metadata(record: dict[str, Any]) -> str:
    source = record.get("source") or {}
    lic = record.get("license") or {}
    checksum = record.get("checksum") or {}
    prov = record.get("provenance") or {}
    hw = record.get("recommended_hardware") or {}
    available = record.get("available") is True
    lines = [
        f"Nombre: {record.get('display_name', '?')} (id: {record.get('id', '?')})",
        "Disponibilidad: "
        + ("DISPONIBLE" if available else f"NO DISPONIBLE - {record.get('unavailable_reason', 'sin fuente verificada')}"),
        f"Origen: publisher={source.get('publisher', '?')} "
        f"ficha={source.get('model_card_url', 'no publicada')} "
        f"revision={source.get('revision', 'no fijada')}",
        f"Artefacto: formato={record.get('format', '?')} "
        f"cuantizacion={record.get('quantization', '?')} "
        f"arquitectura={record.get('architecture', '?')} "
        f"tamano={human_size(record.get('size_bytes', 0))} ({record.get('size_bytes', '?')} bytes)",
        f"URL artefacto: {source.get('artifact_url', 'no disponible')}",
        f"Licencia: {lic.get('name', '?')} "
        f"spdx={lic.get('spdx', 'no declarada')} "
        f"url={lic.get('url', 'no publicada')} "
        f"redistribucion={lic.get('redistribution_allowed', '?')} "
        f"aceptacion_requerida={lic.get('acceptance_required', False)}",
        f"Hash: {checksum.get('algorithm', '?')}:{checksum.get('value', '?')}",
        f"Hardware recomendado: RAM>={hw.get('min_ram_gb', '?')} GB, "
        f"disco>={hw.get('min_disk_gb', '?')} GB; "
        + "; ".join(str(n) for n in (hw.get("notes") or [])),
        f"Procedencia: {prov.get('retrieved_from', '?')} @ {prov.get('retrieved_at', '?')} "
        f"({prov.get('verification_status', '?')})",
    ]
    return "\n".join(lines)


def artifact_filename(record: dict[str, Any]) -> str:
    path = urllib.parse.urlsplit(record["source"]["artifact_url"]).path
    name = Path(urllib.parse.unquote(path)).name
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name).lstrip(".")
    if not name or name in {".", ".."} or len(name) > 200:
        name = f"{record['id']}.{record['format']}"
    return name


class _ValidatedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirect_errors = validate_url(newurl, "URL de redireccion")
        if redirect_errors:
            raise ValueError("; ".join(redirect_errors))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_artifact_url(request: urllib.request.Request, timeout: float = 30):
    opener = urllib.request.build_opener(_ValidatedRedirectHandler())
    return opener.open(request, timeout=timeout)


def download_artifact(url: str, part_path: Path, expected_size: int) -> tuple[int, str]:
    """Descarga HTTPS en streaming a part_path y devuelve (bytes, sha256)."""
    request = urllib.request.Request(
        url, headers={"User-Agent": "zankouria-local-llm-model-manager/1.0"}
    )
    digest = hashlib.sha256()
    total = 0
    with open_artifact_url(request, timeout=30) as response:
        final_url = response.geturl()
        url_errors = validate_url(final_url, "URL final")
        if url_errors:
            raise ValueError("; ".join(url_errors))
        with open(part_path, "wb") as out:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > expected_size:
                    raise ValueError(
                        f"el artefacto excede size_bytes declarado ({expected_size} bytes)"
                    )
                digest.update(chunk)
                out.write(chunk)
    return total, digest.hexdigest()


def confirm_download(model_id: str, stream: Any, output: Any) -> bool:
    phrase = f"descargar {model_id}"
    output.write(f"Escriba '{phrase}' para confirmar la descarga: ")
    output.flush()
    answer = stream.readline()
    return answer.strip().lower() == phrase


def cmd_list(models_dir: Path) -> int:
    records, parse_errors = load_records(models_dir)
    exit_code = EXIT_OK
    for name, errs in sorted(parse_errors.items()):
        print(f"INVALIDO {name}: {'; '.join(errs)}")
        exit_code = EXIT_INVALID
    seen: set[str] = set()
    for record in records:
        clean = {k: v for k, v in record.items() if k != "_file"} if isinstance(record, dict) else record
        errors = validate_metadata(clean)
        model_id = record.get("id", "?") if isinstance(record, dict) else "?"
        if model_id in seen:
            errors.append(f"id duplicado: {model_id}")
        seen.add(str(model_id))
        if errors:
            label = record.get("_file", "?") if isinstance(record, dict) else "?"
            print(f"INVALIDO {model_id} ({label}): {'; '.join(errors)}")
            exit_code = EXIT_INVALID
            continue
        state = "DISPONIBLE" if record["available"] else "NO DISPONIBLE"
        print(
            f"{record['id']} | {record['display_name']} | {state} | "
            f"{record['format']}/{record['quantization']} | {human_size(record['size_bytes'])} | "
            f"licencia={record['license']['name']} | sha256={record['checksum']['value'][:12]}..."
        )
    return exit_code


def cmd_show(models_dir: Path, model_id: str) -> int:
    record, errors = find_record(models_dir, model_id)
    if record is not None:
        print(format_metadata(record))
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return EXIT_INVALID
    return EXIT_OK


def cmd_verify(models_dir: Path, model_id: str, file_path: Path) -> int:
    record, errors = find_record(models_dir, model_id)
    if errors or record is None:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return EXIT_INVALID
    if not file_path.is_file():
        print(f"ERROR: archivo inexistente: {file_path}", file=sys.stderr)
        return EXIT_INVALID
    digest = hashlib.sha256()
    with open(file_path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    expected = record["checksum"]["value"]
    if actual == expected:
        print(f"OK: SHA-256 coincide para {model_id}: {actual}")
        return EXIT_OK
    print(f"ERROR: SHA-256 no coincide para {model_id}: esperado {expected}, actual {actual}", file=sys.stderr)
    return EXIT_HASH_MISMATCH


def cmd_download(
    models_dir: Path,
    model_id: str,
    dest: Path,
    *,
    confirm_flag: bool,
    stream: Any = None,
    output: Any = None,
) -> int:
    record, errors = find_record(models_dir, model_id)
    if errors or record is None:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return EXIT_INVALID
    print(format_metadata(record))
    if not record["available"]:
        print(
            f"NO DISPONIBLE: descarga bloqueada para {model_id}: "
            f"{record.get('unavailable_reason', 'sin fuente oficial verificada')}"
        )
        return EXIT_UNAVAILABLE
    if not confirm_flag:
        if stream is None:
            stream = sys.stdin
            output = sys.stdout
        if not getattr(stream, "isatty", lambda: False)():
            print(
                "ERROR: descarga no confirmada; use terminal interactiva o --confirm-download",
                file=sys.stderr,
            )
            return EXIT_NOT_CONFIRMED
        if not confirm_download(model_id, stream, output):
            print("ERROR: confirmacion no coincide; descarga cancelada", file=sys.stderr)
            return EXIT_NOT_CONFIRMED
    if not dest.is_dir():
        print(f"ERROR: directorio destino inexistente: {dest}", file=sys.stderr)
        return EXIT_PRECONDITION
    free = shutil.disk_usage(dest).free
    if free < record["size_bytes"]:
        print(
            f"ERROR: espacio insuficiente en {dest}: libre={free} requerido={record['size_bytes']}",
            file=sys.stderr,
        )
        return EXIT_PRECONDITION
    target = dest / artifact_filename(record)
    part = dest / (target.name + ".part")
    if target.exists() or target.is_symlink() or part.exists() or part.is_symlink():
        print(f"ERROR: el destino o parcial ya existe, no se sobrescribe: {target}", file=sys.stderr)
        return EXIT_PRECONDITION
    try:
        actual_size, actual_hash = download_artifact(
            record["source"]["artifact_url"], part, record["size_bytes"]
        )
    except Exception as exc:  # noqa: BLE001 - fallo de red/validacion, limpiar parcial
        part.unlink(missing_ok=True)
        print(f"ERROR: descarga fallida: {exc}", file=sys.stderr)
        return EXIT_INVALID
    expected_hash = record["checksum"]["value"]
    if actual_size != record["size_bytes"] or actual_hash != expected_hash:
        part.unlink(missing_ok=True)
        print(
            f"ERROR: verificacion fallida; parcial eliminado (tamano={actual_size}/{record['size_bytes']}, "
            f"sha256={actual_hash}/{expected_hash})",
            file=sys.stderr,
        )
        return EXIT_HASH_MISMATCH
    os.replace(part, target)
    print(f"OK: descargado y verificado {target} sha256={actual_hash}")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Consulta metadatos y descarga modelos locales solo con confirmacion explicita."
    )
    parser.add_argument(
        "--models-dir",
        type=Path,
        default=DEFAULT_MODELS_DIR,
        help="directorio con metadatos JSON (por defecto profiles/local-llm/models)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="lista modelos y disponibilidad sin red")
    show = sub.add_parser("show", help="muestra metadatos completos antes de descargar")
    show.add_argument("model_id")
    verify = sub.add_parser("verify", help="verifica SHA-256 de un archivo local")
    verify.add_argument("model_id")
    verify.add_argument("file", type=Path)
    download = sub.add_parser("download", help="descarga un modelo disponible tras confirmacion")
    download.add_argument("model_id")
    download.add_argument("--dest", type=Path, required=True, help="directorio destino existente")
    download.add_argument(
        "--confirm-download",
        action="store_true",
        help="confirmacion explicita no interactiva (equivale a escribir la frase de confirmacion)",
    )
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    models_dir = args.models_dir
    if args.command == "list":
        return cmd_list(models_dir)
    if args.command == "show":
        return cmd_show(models_dir, args.model_id)
    if args.command == "verify":
        return cmd_verify(models_dir, args.model_id, args.file)
    if args.command == "download":
        return cmd_download(
            models_dir,
            args.model_id,
            args.dest,
            confirm_flag=args.confirm_download,
        )
    return EXIT_INVALID


if __name__ == "__main__":
    sys.exit(main())
