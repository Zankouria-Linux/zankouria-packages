#!/usr/bin/env python3
"""Comprueba un endpoint de inferencia local exclusivamente en loopback.

Rechaza antes de cualquier conexion URLs cuyo host no sea una IP de loopback
(127.0.0.0/8 o ::1), prohibe redirecciones y limita la respuesta leida. No
arranca servicios, no abre puertos y no necesita root.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Iterable

MAX_RESPONSE_BYTES = 65536


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        raise urllib.error.HTTPError(req.full_url, code, f"redireccion rechazada hacia {newurl}", headers, fp)


def validate_loopback_url(url: str) -> str | None:
    try:
        parts = urllib.parse.urlsplit(url)
        _ = parts.port
    except ValueError:
        return "URL mal formada"
    if parts.scheme not in {"http", "https"}:
        return "solo se admite http/https"
    if parts.username is not None or parts.password is not None:
        return "URL con credenciales no permitida"
    host = (parts.hostname or "").lower()
    if not host:
        return "host ausente"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return f"host no es una IP de loopback literal: {host!r}"
    if not ip.is_loopback:
        return f"host no es loopback: {host!r}"
    return None


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prueba un endpoint local en loopback.")
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--path", default="/health")
    parser.add_argument("--method", choices=("GET", "POST"), default="GET")
    parser.add_argument("--json-body", default=None, help="cuerpo JSON para POST")
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args(list(argv) if argv is not None else None)

    if not args.path.startswith("/"):
        print("ERROR: --path debe comenzar por /", file=sys.stderr)
        return 2
    full_url = args.url.rstrip("/") + args.path
    error = validate_loopback_url(full_url)
    if error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    data = None
    headers = {"User-Agent": "zankouria-local-llm-api-check/1.0"}
    if args.json_body is not None:
        if args.method != "POST":
            print("ERROR: --json-body requiere --method POST", file=sys.stderr)
            return 2
        try:
            json.loads(args.json_body)
        except json.JSONDecodeError as exc:
            print(f"ERROR: JSON invalido: {exc}", file=sys.stderr)
            return 2
        data = args.json_body.encode("utf-8")
        headers["Content-Type"] = "application/json"
    if args.method == "POST" and data is None:
        data = b"{}"
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(full_url, data=data, headers=headers, method=args.method)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=args.timeout) as response:
            body = response.read(MAX_RESPONSE_BYTES)
            status = response.status
    except urllib.error.HTTPError as exc:
        print(f"ERROR HTTP {exc.code} en {full_url}: {exc.reason}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"ERROR: sin respuesta en {full_url}: {exc}", file=sys.stderr)
        return 1
    if not (200 <= status < 300):
        print(f"ERROR HTTP {status} en {full_url}", file=sys.stderr)
        return 1
    print(f"OK HTTP {status} {full_url}")
    text = body.decode("utf-8", errors="replace").strip()
    if text:
        print(text[:MAX_RESPONSE_BYTES])
    return 0


if __name__ == "__main__":
    sys.exit(main())
