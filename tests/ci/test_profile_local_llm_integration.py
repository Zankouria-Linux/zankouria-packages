#!/usr/bin/env python3
"""Integracion local-llm: configuracion loopback y backend simulado (sin pesos).

La inferencia real en CPU/GPU no se ejecuta aqui: no hay pesos de modelo
redistribuibles incluidos. El backend simulado devuelve texto fixture y solo
escucha en 127.0.0.1, para comprobar la configuracion y el cliente loopback.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIR = ROOT / "profiles" / "local-llm"
CONFIG_DIR = PROFILE_DIR / "config"
CHECK_TOOL = PROFILE_DIR / "tools" / "local-api-check.py"


def parse_env_file(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, sep, value = stripped.partition("=")
        if not sep:
            raise AssertionError(f"linea invalida en {path}: {line!r}")
        values[key.strip()] = value.strip()
    return values


def parse_dropin_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    section = None
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section != "Service":
            raise AssertionError(f"{path}:{lineno}: linea fuera de [Service]: {raw!r}")
        match = re.fullmatch(r'Environment="([A-Z0-9_]+)=([^"\\]+)"', line)
        if not match:
            raise AssertionError(f"{path}:{lineno}: linea no permitida: {raw!r}")
        key, value = match.groups()
        if key in values:
            raise AssertionError(f"{path}:{lineno}: asignacion duplicada: {key}")
        values[key] = value
    return values


def free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_port(port: int, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise AssertionError(f"backend simulado no escucho en 127.0.0.1:{port}")


class LoopbackConfigTest(unittest.TestCase):
    def test_templates_are_loopback_only_and_no_automatic_services(self):
        ollama = parse_env_file(CONFIG_DIR / "ollama-loopback.env")
        self.assertEqual(ollama, {"OLLAMA_HOST": "127.0.0.1:11434"})
        llama = parse_env_file(CONFIG_DIR / "llama-server-loopback.env")
        self.assertEqual(llama, {"LLAMA_ARG_HOST": "127.0.0.1", "LLAMA_ARG_PORT": "8080"})
        for env_path in CONFIG_DIR.glob("*.env"):
            for key, value in parse_env_file(env_path).items():
                self.assertNotIn("0.0.0.0", value, f"{env_path}:{key}")
                self.assertNotIn("::", value, f"{env_path}:{key}")
                self.assertNotIn("*", value, f"{env_path}:{key}")
        # No hay unidades systemd propias ni scripts que habiliten/inicien servicios
        # o abran puertos en el cortafuegos.
        self.assertEqual(list(PROFILE_DIR.rglob("*.service")), [])
        systemd_dir = CONFIG_DIR / "systemd"
        for path in (
            list((PROFILE_DIR / "tools").glob("*.py"))
            + list(CONFIG_DIR.glob("*.env"))
            + list(systemd_dir.rglob("*.conf"))
        ):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                for forbidden in (
                    "systemctl enable",
                    "systemctl start",
                    "firewall-cmd --add",
                    "ufw allow",
                    "iptables -I",
                ):
                    self.assertNotIn(forbidden, text, f"{path}: {forbidden}")
        readme = " ".join((CONFIG_DIR / "README.md").read_text(encoding="utf-8").lower().split())
        self.assertIn("no abren", readme)
        self.assertIn("no habilitan", readme)

    def test_systemd_dropins_force_loopback_without_enabling_units(self):
        systemd_dir = CONFIG_DIR / "systemd"
        expected = {
            "ollama.service.d/10-loopback.conf": {"OLLAMA_HOST": "127.0.0.1:11434"},
            "llama-server.service.d/10-loopback.conf": {
                "LLAMA_ARG_HOST": "127.0.0.1",
                "LLAMA_ARG_PORT": "8080",
            },
        }
        actual = {
            path.relative_to(systemd_dir).as_posix(): parse_dropin_env(path)
            for path in sorted(systemd_dir.rglob("*.conf"))
        }
        self.assertEqual(actual, expected)
        self.assertEqual(list(systemd_dir.rglob("*.service")), [])
        for rel in expected:
            path = systemd_dir / rel
            self.assertEqual(path.suffix, ".conf")
            text = path.read_text(encoding="utf-8")
            for forbidden in ("0.0.0.0", "[Install]", "WantedBy=", "ExecStart="):
                self.assertNotIn(forbidden, text, str(path))


class SimulatedBackendIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.port = free_loopback_port()
        self._tmp = tempfile.TemporaryDirectory(prefix="zankouria-local-llm-sim-")
        self.addCleanup(self._tmp.cleanup)
        backend_path = Path(self._tmp.name) / "fake_backend.py"
        backend_path.write_text(
            textwrap.dedent(
                """
                import json
                import os
                import sys
                from http.server import BaseHTTPRequestHandler, HTTPServer

                host = os.environ.get("LLAMA_ARG_HOST", "")
                port = int(os.environ.get("LLAMA_ARG_PORT", "0"))
                if host != "127.0.0.1":
                    print("host no loopback rechazado", file=sys.stderr)
                    sys.exit(2)

                class Handler(BaseHTTPRequestHandler):
                    def log_message(self, fmt, *args):
                        return
                    def _send(self, code, payload):
                        body = json.dumps(payload).encode("utf-8")
                        self.send_response(code)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                    def do_GET(self):
                        if self.path == "/health":
                            self._send(200, {"status": "ok", "backend": "simulado"})
                        else:
                            self._send(404, {"error": "no encontrado"})
                    def do_POST(self):
                        length = int(self.headers.get("Content-Length", "0"))
                        raw = self.rfile.read(length) if length else b"{}"
                        try:
                            data = json.loads(raw)
                        except json.JSONDecodeError:
                            self._send(400, {"error": "json invalido"})
                            return
                        if self.path == "/completion":
                            prompt = str(data.get("prompt", ""))
                            self._send(200, {"content": "respuesta fixture: " + prompt, "model": "fixture-texto"})
                        else:
                            self._send(404, {"error": "no encontrado"})

                HTTPServer((host, port), Handler).serve_forever()
                """
            ).strip()
            + "\n",
            encoding="utf-8",
        )
        env = os.environ.copy()
        env.update(parse_env_file(CONFIG_DIR / "llama-server-loopback.env"))
        env["LLAMA_ARG_PORT"] = str(self.port)
        env["PYTHONUNBUFFERED"] = "1"
        self.proc = subprocess.Popen(
            [sys.executable, str(backend_path)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.addCleanup(self._stop_backend)
        wait_for_port(self.port)

    def _stop_backend(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)

    def _run_check(self, *args):
        return subprocess.run(
            [sys.executable, str(CHECK_TOOL), *args],
            capture_output=True,
            text=True,
            timeout=15,
        )

    def test_loopback_health_and_fixture_completion(self):
        result = self._run_check(
            "--url", f"http://127.0.0.1:{self.port}", "--path", "/health"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK HTTP 200", result.stdout)
        self.assertIn("simulado", result.stdout)

        body = json.dumps({"prompt": "hola local"})
        result = self._run_check(
            "--url",
            f"http://127.0.0.1:{self.port}",
            "--path",
            "/completion",
            "--method",
            "POST",
            "--json-body",
            body,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("respuesta fixture: hola local", result.stdout)

    def test_non_loopback_urls_rejected_before_connect(self):
        for url in (
            f"http://0.0.0.0:{self.port}",
            f"http://192.0.2.10:{self.port}",
            "http://localhost:8080",
            "http://example.com",
            f"https://user:pass@127.0.0.1:{self.port}",
        ):
            with self.subTest(url=url):
                result = self._run_check("--url", url, "--path", "/health")
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("ERROR", result.stderr)

    def test_closed_loopback_port_does_not_start_anything(self):
        port = free_loopback_port()
        result = self._run_check("--url", f"http://127.0.0.1:{port}", "--path", "/health")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
