#!/usr/bin/env python3
"""Pruebas del model manager local-llm: metadatos, disponibilidad, confirmacion y hash."""

from __future__ import annotations

import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANAGER_PATH = ROOT / "profiles" / "local-llm" / "tools" / "model-manager.py"
MODELS_DIR = ROOT / "profiles" / "local-llm" / "models"

sys.dont_write_bytecode = True
SPEC = importlib.util.spec_from_file_location("local_llm_model_manager", MANAGER_PATH)
manager = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(manager)

FIXTURE_BYTES = b"contenido de fixture local-llm sin pesos reales\n"
FIXTURE_SHA = hashlib.sha256(FIXTURE_BYTES).hexdigest()


def valid_metadata(**overrides):
    record = {
        "metadata_version": 1,
        "id": "fixture-model",
        "display_name": "Fixture Model",
        "format": "gguf",
        "quantization": "Q4_K_M",
        "architecture": "llama",
        "available": True,
        "source": {
            "publisher": "Fixture Publisher",
            "model_card_url": "https://huggingface.co/fixture/model",
            "revision": "abc123",
            "artifact_url": "https://huggingface.co/fixture/model/resolve/abc123/model.gguf",
        },
        "size_bytes": len(FIXTURE_BYTES),
        "license": {
            "name": "Apache-2.0",
            "spdx": "Apache-2.0",
            "url": "https://www.apache.org/licenses/LICENSE-2.0",
            "redistribution_allowed": True,
            "acceptance_required": True,
        },
        "checksum": {"algorithm": "sha256", "value": FIXTURE_SHA},
        "provenance": {
            "retrieved_from": "https://huggingface.co/fixture/model",
            "retrieved_at": "2026-12-17T00:00:00Z",
            "verification_status": "declared-by-upstream-not-verified-locally",
            "notes": "metadatos sinteticos de prueba",
        },
        "recommended_hardware": {
            "min_ram_gb": 4,
            "min_disk_gb": 4,
            "notes": ["CPU x86_64; fixture de pruebas"],
        },
    }
    record.update(overrides)
    return record


def write_models_dir(base: Path, record) -> Path:
    models_dir = base / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "model.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return models_dir


class FakeTTY(io.StringIO):
    def isatty(self):
        return True


class FakeResponse:
    def __init__(self, data: bytes, url: str):
        self._stream = io.BytesIO(data)
        self._url = url

    def geturl(self):
        return self._url

    def read(self, size=-1):
        return self._stream.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class ModelManagerValidationTest(unittest.TestCase):
    def test_valid_available_and_repo_fixture(self):
        self.assertEqual(manager.validate_metadata(valid_metadata()), [])
        fixture = json.loads((MODELS_DIR / "example-metadata.json").read_text(encoding="utf-8"))
        self.assertEqual(manager.validate_metadata(fixture), [])
        self.assertIs(fixture["available"], False)
        self.assertNotIn("artifact_url", fixture["source"])
        self.assertIn("unavailable_reason", fixture)

    def test_incomplete_metadata_rejected(self):
        record = valid_metadata()
        del record["display_name"]
        self.assertTrue(any("display_name" in e for e in manager.validate_metadata(record)))
        record = valid_metadata()
        del record["recommended_hardware"]
        self.assertTrue(any("recommended_hardware" in e for e in manager.validate_metadata(record)))
        record = valid_metadata(unexpected="x")
        self.assertTrue(any("no permitidos" in e for e in manager.validate_metadata(record)))

    def test_license_unknown_or_missing_rejected(self):
        record = valid_metadata()
        record["license"]["name"] = "Unknown"
        self.assertTrue(any("Unknown" in e for e in manager.validate_metadata(record)))
        record = valid_metadata()
        record["license"]["spdx"] = "NOASSERTION"
        self.assertTrue(any("ambiguo" in e for e in manager.validate_metadata(record)))
        record = valid_metadata()
        del record["license"]["url"]
        self.assertTrue(any("license.url" in e for e in manager.validate_metadata(record)))
        record = valid_metadata()
        del record["license"]
        self.assertTrue(any("license" in e for e in manager.validate_metadata(record)))

    def test_invalid_hash_rejected(self):
        for bad in ("abc", "A" * 64, "g" * 64, "0" * 63, ""):
            record = valid_metadata()
            record["checksum"]["value"] = bad
            with self.subTest(bad=bad):
                self.assertTrue(any("checksum.value" in e for e in manager.validate_metadata(record)))
        record = valid_metadata()
        record["checksum"]["algorithm"] = "md5"
        self.assertTrue(any("sha256" in e for e in manager.validate_metadata(record)))

    def test_url_schema_rejected(self):
        bad_urls = (
            "http://huggingface.co/fixture/model/resolve/abc/model.gguf",
            "https://example.invalid/model.gguf",
            "https://models.example.com/model.gguf",
            "https://127.0.0.1/model.gguf",
            "https://user:pass@huggingface.co/fixture/model.gguf",
            "https://localhost/model.gguf",
            "https://huggingface.co/model with space.gguf",
        )
        for url in bad_urls:
            with self.subTest(url=url):
                record = valid_metadata()
                record["source"]["artifact_url"] = url
                self.assertTrue(manager.validate_metadata(record))
        record = valid_metadata()
        del record["source"]["artifact_url"]
        self.assertTrue(any("artifact_url" in e for e in manager.validate_metadata(record)))

    def test_redirect_handler_rejects_insecure_or_reserved_urls(self):
        handler = manager._ValidatedRedirectHandler()
        request = manager.urllib.request.Request("https://huggingface.co/fixture/model.gguf")
        for target in (
            "http://huggingface.co/fixture/model.gguf",
            "https://example.invalid/model.gguf",
            "https://127.0.0.1/model.gguf",
        ):
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    handler.redirect_request(request, None, 302, "Found", {}, target)

    def test_unavailable_requires_reason_and_blocks_download(self):
        record = json.loads((MODELS_DIR / "example-metadata.json").read_text(encoding="utf-8"))
        bad = copy.deepcopy(record)
        del bad["unavailable_reason"]
        self.assertTrue(any("unavailable_reason" in e for e in manager.validate_metadata(bad)))
        called = []
        original = manager.download_artifact
        manager.download_artifact = lambda *a, **k: called.append(a)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                out = io.StringIO()
                err = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    rc = manager.cmd_download(
                        MODELS_DIR, "fixture-metadata-only", Path(tmp), confirm_flag=True
                    )
                self.assertEqual(rc, manager.EXIT_UNAVAILABLE)
                self.assertIn("NO DISPONIBLE", out.getvalue())
                self.assertEqual(list(Path(tmp).iterdir()), [])
                self.assertEqual(called, [])
        finally:
            manager.download_artifact = original

    def test_list_and_show_no_network_and_show_fields(self):
        original = manager.open_artifact_url
        manager.open_artifact_url = lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("no debe usar red")
        )
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(manager.main(["--models-dir", str(MODELS_DIR), "list"]), 0)
            text = out.getvalue()
            self.assertIn("fixture-metadata-only", text)
            self.assertIn("NO DISPONIBLE", text)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(
                    manager.main(["--models-dir", str(MODELS_DIR), "show", "fixture-metadata-only"]),
                    0,
                )
            shown = out.getvalue()
            for token in (
                "Nombre:",
                "Origen:",
                "tamano=",
                "formato=",
                "cuantizacion=",
                "Licencia:",
                "Hash:",
                "Hardware recomendado:",
                "NO DISPONIBLE",
            ):
                self.assertIn(token, shown)
        finally:
            manager.open_artifact_url = original


class ModelManagerDownloadTest(unittest.TestCase):
    def test_confirmation_helpers_and_non_tty_refusal(self):
        self.assertFalse(manager.confirm_download("fixture-model", io.StringIO("no\n"), io.StringIO()))
        self.assertTrue(
            manager.confirm_download("fixture-model", io.StringIO("descargar fixture-model\n"), io.StringIO())
        )
        called = []
        original = manager.download_artifact
        manager.download_artifact = lambda *a, **k: called.append(a)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                models_dir = write_models_dir(Path(tmp), valid_metadata())
                dest = Path(tmp) / "dest"
                dest.mkdir()
                err = io.StringIO()
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                    rc = manager.cmd_download(
                        models_dir,
                        "fixture-model",
                        dest,
                        confirm_flag=False,
                        stream=io.StringIO("descargar fixture-model\n"),
                        output=io.StringIO(),
                    )
                self.assertEqual(rc, manager.EXIT_NOT_CONFIRMED)
                self.assertEqual(called, [])
                # TTY con frase incorrecta tambien se rechaza.
                with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                    rc = manager.cmd_download(
                        models_dir,
                        "fixture-model",
                        dest,
                        confirm_flag=False,
                        stream=FakeTTY("no\n"),
                        output=io.StringIO(),
                    )
                self.assertEqual(rc, manager.EXIT_NOT_CONFIRMED)
                self.assertEqual(called, [])
        finally:
            manager.download_artifact = original

    def test_download_success_confirmation_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            models_dir = write_models_dir(Path(tmp), valid_metadata())
            dest = Path(tmp) / "dest"
            dest.mkdir()

            def fake_download(url, part_path, expected_size):
                Path(part_path).write_bytes(FIXTURE_BYTES)
                return len(FIXTURE_BYTES), FIXTURE_SHA

            original = manager.download_artifact
            manager.download_artifact = fake_download
            try:
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = manager.cmd_download(
                        models_dir,
                        "fixture-model",
                        dest,
                        confirm_flag=False,
                        stream=FakeTTY("descargar fixture-model\n"),
                        output=io.StringIO(),
                    )
                self.assertEqual(rc, 0, out.getvalue())
                target = dest / "model.gguf"
                self.assertEqual(target.read_bytes(), FIXTURE_BYTES)
                self.assertFalse((dest / "model.gguf.part").exists())
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        manager.cmd_verify(models_dir, "fixture-model", target), 0
                    )
                bad = dest / "bad.gguf"
                bad.write_bytes(b"otro contenido")
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        manager.cmd_verify(models_dir, "fixture-model", bad),
                        manager.EXIT_HASH_MISMATCH,
                    )
            finally:
                manager.download_artifact = original

    def test_confirm_flag_uses_urllib_and_hash_mismatch_removes_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            models_dir = write_models_dir(Path(tmp), valid_metadata())
            dest = Path(tmp) / "dest"
            dest.mkdir()
            original = manager.open_artifact_url
            manager.open_artifact_url = lambda req, timeout=30: FakeResponse(
                FIXTURE_BYTES, req.full_url
            )
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    rc = manager.main(
                        [
                            "--models-dir",
                            str(models_dir),
                            "download",
                            "fixture-model",
                            "--dest",
                            str(dest),
                            "--confirm-download",
                        ]
                    )
                self.assertEqual(rc, 0)
                self.assertEqual((dest / "model.gguf").read_bytes(), FIXTURE_BYTES)
            finally:
                manager.open_artifact_url = original

            bad_dir = Path(tmp) / "bad"
            bad_dir.mkdir()
            bad_record = valid_metadata()
            bad_record["checksum"]["value"] = "f" * 64
            bad_models = Path(tmp) / "bad-models"
            bad_models.mkdir()
            (bad_models / "model.json").write_text(
                json.dumps(bad_record, indent=2), encoding="utf-8"
            )
            manager.open_artifact_url = lambda req, timeout=30: FakeResponse(
                FIXTURE_BYTES, req.full_url
            )
            try:
                err = io.StringIO()
                with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                    rc = manager.main(
                        [
                            "--models-dir",
                            str(bad_models),
                            "download",
                            "fixture-model",
                            "--dest",
                            str(bad_dir),
                            "--confirm-download",
                        ]
                    )
                self.assertEqual(rc, manager.EXIT_HASH_MISMATCH)
                self.assertEqual(list(bad_dir.iterdir()), [])
                self.assertIn("verificacion fallida", err.getvalue())
            finally:
                manager.open_artifact_url = original

    def test_network_error_leaves_no_partial_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            models_dir = write_models_dir(Path(tmp), valid_metadata())
            dest = Path(tmp) / "dest"
            dest.mkdir()
            original = manager.open_artifact_url
            manager.open_artifact_url = lambda *a, **k: (_ for _ in ()).throw(
                OSError("red simulada caida")
            )
            try:
                with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                    rc = manager.main(
                        [
                            "--models-dir",
                            str(models_dir),
                            "download",
                            "fixture-model",
                            "--dest",
                            str(dest),
                            "--confirm-download",
                        ]
                    )
                self.assertEqual(rc, manager.EXIT_INVALID)
                self.assertEqual(list(dest.iterdir()), [])
            finally:
                manager.open_artifact_url = original


if __name__ == "__main__":
    unittest.main()
