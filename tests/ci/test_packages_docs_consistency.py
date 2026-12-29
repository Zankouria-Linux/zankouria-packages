#!/usr/bin/env python3
"""Coherencia documental de los docs de producto de zankouria-packages (M-04).

Valida el estado post-fusión real y evita regresiones: sin etiquetas internas
de ciclo/agentes ni referencias a evidencia externa; README con las herramientas
presentes en main (Calamares, license-audit, hardware-probe) y H-01 sin afirmar
que el resync esté fusionado; docs empaquetados de calamares-config idénticos a
los del tarball versionado.
"""

from __future__ import annotations

import hashlib
import re
import tarfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "packages" / "calamares-config"

OWNED_DOCS = (
    ROOT / "README.md",
    ROOT / "packages" / "calamares" / "README.md",
    ROOT / "packages" / "calamares" / "SECURITY.md",
    ROOT / "packages" / "calamares-config" / "docs" / "README.md",
    ROOT / "packages" / "calamares-config" / "docs" / "PRUEBAS.md",
    ROOT / "packages" / "core" / "zankouria-base" / "HARDWARE_COMPATIBILITY.md",
    ROOT / "packages" / "tools" / "hardware-probe" / "README.md",
    ROOT / "packages" / "tools" / "hardware-probe" / "HARDWARE_MATRIX.md",
)

INTERNAL_LABELS = (
    re.compile(r"\bAgentes?\s+\d+\b"),
    re.compile(r"agent-\d+-evidence"),
    re.compile(r"\.local/share/zankouria"),
    re.compile(r"informe del ciclo"),
    re.compile(r"rama de documentaci[oó]n"),
    re.compile(r"pendientes de integraci[oó]n en `main`"),
)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PackagesDocsConsistencyTests(unittest.TestCase):
    def test_owned_docs_exist_and_resolve(self) -> None:
        for path in OWNED_DOCS:
            self.assertTrue(path.is_file(), path)
            self.assertTrue(read(path).strip(), path)

    def test_no_internal_cycle_labels_or_external_evidence_refs(self) -> None:
        for path in OWNED_DOCS:
            for line in read(path).splitlines():
                for pattern in INTERNAL_LABELS:
                    self.assertIsNone(
                        pattern.search(line),
                        f"{path.relative_to(ROOT)}: etiqueta/referencia interna: {line}",
                    )

    def test_readme_lists_current_tools_and_post_merge_state(self) -> None:
        text = read(ROOT / "README.md")
        for needle in (
            "packages/calamares/",
            "packages/calamares-config/",
            "packages/tools/license-audit/",
            "packages/tools/hardware-probe/",
            "deec668d19775bfd3280bd5792daf405415279e2",
            "H-01",
            "5ea69455d2b12e06dc7cd2cdbc0d6fbdeb517785",
        ):
            self.assertIn(needle, text, needle)
        self.assertNotIn("pendientes de integración en `main`", text)
        self.assertNotIn("cd760de0", text)
        self.assertNotIn("PR #23 esté integrado", text)

    def test_owned_docs_reflect_post_merge_iso_and_qemu_honesty(self) -> None:
        for sub in (
            "packages/calamares-config/docs/README.md",
            "packages/calamares-config/docs/PRUEBAS.md",
            "packages/tools/hardware-probe/HARDWARE_MATRIX.md",
        ):
            lower = read(ROOT / sub).lower()
            self.assertIn("inc-04-01", lower, sub)
            self.assertIn("blocked", lower, sub)
            self.assertIn("ciclo previo", lower, sub)
        matrix = read(ROOT / "packages/tools/hardware-probe/HARDWARE_MATRIX.md")
        for stale_host in (
            "7.3.8-1-cachyos",
            "Ryzen 9 5950X",
            "77.563a6e92.0",
            "2026-12-17",
            "Radeon RX 9070 XT",
            "ASUS ROG STRIX B550-F",
        ):
            self.assertNotIn(stale_host, matrix, f"HARDWARE_MATRIX: dato caducado {stale_host}")
        probe_readme = read(ROOT / "packages/tools/hardware-probe/README.md")
        for needle in ("Name", "Alias", "hostname", "agregado", "limitations"):
            self.assertIn(needle, probe_readme, needle)
        compatibility = read(
            ROOT / "packages/core/zankouria-base/HARDWARE_COMPATIBILITY.md"
        )
        for needle in (
            "referencia fechada",
            "No validado aquí",
            "No se afirma compatibilidad universal",
            "linux-firmware",
            "intel-ucode",
            "amd-ucode",
        ):
            self.assertIn(needle, compatibility, needle)

    def test_calamares_config_packaged_docs_match_tarball(self) -> None:
        tarball = PKG / "zankouria-calamares-config-0.1.0.tar.gz"
        srcinfo = read(PKG / ".SRCINFO")
        pkgbuild = read(PKG / "PKGBUILD")
        digest = sha256(tarball)
        self.assertIn(f"sha256sums = {digest}", srcinfo)
        self.assertIn(f"'{digest}'", pkgbuild)
        with tarfile.open(tarball, "r:gz") as archive:
            for name in ("README.md", "PRUEBAS.md"):
                member = archive.getmember(
                    f"zankouria-calamares-config-0.1.0/usr/share/doc/"
                    f"zankouria-calamares-config/{name}"
                )
                data = archive.extractfile(member).read()
                self.assertEqual(data, (PKG / "docs" / name).read_bytes(), name)
                text = data.decode("utf-8")
                for pattern in INTERNAL_LABELS:
                    self.assertIsNone(pattern.search(text), f"tarball docs/{name}: {pattern.pattern}")


if __name__ == "__main__":
    unittest.main()
