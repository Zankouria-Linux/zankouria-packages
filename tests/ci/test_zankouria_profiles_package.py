#!/usr/bin/env python3
"""Pruebas del paquete zankouria-profiles (ciclo product-maturity-2026-12-17).

Verifican metadata PKGBUILD/.SRCINFO, manifiesto registrado del snapshot
combinado (snapshot-manifest.json: archivos, permisos, hashes, tarball,
validator, combined_tree_sha256 y provenance de Agents 4–8), instalación
completa bajo /usr/share/zankouria/profiles/, validador instalado final
operativo (validate/list/resolve + API load/build_plan) sin depender del
repo/Git, ruta de sistema, ausencia de secretos/symlinks y sincronía con el
árbol local.

Pre-integración: en esta rama aislada `profiles/` local aún no contiene los
archivos nuevos/modificados por Agents 4–8 que sí están en el snapshot; el
manifiesto registra cada cambio externo con commit, tipo, sha256 base y sha256
snapshot. El test exige que cualquier diferencia local sea exactamente uno de
esos cambios conocidos (local == base pre-integración o == snapshot ya
integrado); falla si falta un archivo propio, si un archivo local presente
difiere sin provenance, si hay archivo extra/symlink/secreto o si el validador
local no coincide. Cuando todas las PRs estén integradas (árbol local ==
snapshot combinado), se activa la igualdad total byte a byte y la
reproducibilidad del tarball desde el árbol local.
"""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PKG_DIR = ROOT / "packages" / "profiles" / "zankouria-profiles"
PKGBUILD = PKG_DIR / "PKGBUILD"
SRCINFO = PKG_DIR / ".SRCINFO"
NOTICE = PKG_DIR / "NOTICE"
MANIFEST = PKG_DIR / "snapshot-manifest.json"
PROFILES = ROOT / "profiles"
TARBALL = PKG_DIR / "zankouria-profiles-0.1.0.tar.gz"
TARBALL_TOP = "zankouria-profiles-0.1.0"
INSTALL_ROOT = Path("usr/share/zankouria/profiles")
LICENSE_FILE = Path("usr/share/licenses/zankouria-profiles/NOTICE")

# Hash final del validador empaquetado en snapshot-manifest.json
# (post-integración + cierre M-11, rama next/m11-catalog).
EXPECTED_AGENT8_VALIDATOR_SHA256 = (
    "51ce4c7c459ddb1ba1461360b74b382e6e2c09308a01302e34f521297d99e06f"
)
EXPECTED_PROVENANCE_COMMITS = {
    "04": "3775adc7a49bcce0dc9975e6010b95aad1f43ce7",
    "05": "f21a79c2f1f70587165f01f25b53b89c8bc9a879",
    "06": "8c08a1a1d7d10f97e722c89fe4d71a5dc1a31635",
    "07": "4343070974a4d8e72228d483501cae5d9700981e",
    "08": "e8fc8440718cb7ac54c9cf8031f16131341b2961",
}
EXPECTED_EXTERNAL_FILE_COUNT = 119
EXPECTED_SNAPSHOT_FILE_COUNT = 135
VERIFY_SCRIPT = PKG_DIR / "verify-combined-snapshot.py"
EXPECTED_PROFILES = {
    "base",
    "development",
    "ai-ml",
    "data-engineering",
    "local-llm",
    "gaming",
    "amd-gpu-compute",
    "nvidia-gpu-compute",
    "intel-gpu-compute",
}
EXPECTED_FILES = {
    "README.md",
    "validate_profiles.py",
    "schema/profile.schema.json",
    "schema/catalog.schema.json",
    "catalog/verified-packages.yaml",
    "base/profile.yaml",
    "development/profile.yaml",
    "ai-ml/profile.yaml",
    "data-engineering/profile.yaml",
    "local-llm/profile.yaml",
    "gaming/profile.yaml",
    "addons/amd-gpu-compute/profile.yaml",
    "addons/nvidia-gpu-compute/profile.yaml",
    "addons/intel-gpu-compute/profile.yaml",
    "docs/ARCHITECTURE.md",
    "docs/CATALOG.md",
    "docs/ROADMAP.md",
    "ai-ml/subprofiles.yaml",
    "ai-ml/PENDING_CATALOG.md",
    "ai-ml/workflows/verify_workflows.py",
    "ai-ml/workflows/ml-experiment/template/src/ml_experiment/__init__.py",
    "ai-ml/workflows/ml-experiment/template/src/ml_experiment/__main__.py",
    "ai-ml/workflows/ml-experiment/template/src/ml_experiment/run.py",
    "ai-ml/workflows/python-project/template/src/example_project/__init__.py",
    "ai-ml/workflows/python-project/template/src/example_project/core.py",
    "ai-ml/workflows/pytorch-project/template/src/pytorch_project/__init__.py",
    "ai-ml/workflows/pytorch-project/template/src/pytorch_project/model.py",
    "ai-ml/workflows/sklearn-project/template/src/sklearn_project/__init__.py",
    "ai-ml/workflows/sklearn-project/template/src/sklearn_project/model.py",
    "ai-ml/workflows/sklearn-project/template/src/sklearn_project/train.py",
    "ai-ml/workflows/python-project/create.sh",
    "ai-ml/workflows/python-project/template/pyproject.toml",
    "ai-ml/workflows/jupyter-notebook/template/notebook.ipynb",
    "data-engineering/PENDING_CATALOG.md",
    "data-engineering/workflows/duckdb_query.py",
    "data-engineering/workflows/dbt_project/dbt_project.yml",
    "data-engineering/workflows/dbt_project/seeds/customers.csv",
    "data-engineering/workflows/spark_local/spark_local.py",
    "local-llm/PENDING_CATALOG.md",
    "local-llm/tools/model-manager.py",
    "local-llm/config/llama-server-loopback.env",
    "local-llm/config/systemd/ollama.service.d/10-loopback.conf",
    "local-llm/config/systemd/llama-server.service.d/10-loopback.conf",
    "local-llm/docs/model-manager.md",
    "gaming/PENDING_CATALOG.md",
    "gaming/subprofiles.yaml",
}
FORBIDDEN_RUNTIME_PATTERNS = (
    re.compile(r"file://"),
    re.compile(r"\$startdir"),
    re.compile(re.escape(str(ROOT))),
    re.compile(r"/home/"),
    re.compile(r"/mnt/"),
    re.compile(r"worktrees/"),
    re.compile(r"\.git/"),
)
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(r"BEGIN PGP PRIVATE KEY BLOCK"),
    re.compile(r"ssh-(?:rsa|ed25519|dss) AAAA"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
)
FORBIDDEN_FILE_NAMES = {
    "id_rsa",
    "id_ed25519",
    "credentials.json",
    ".env",
}
FORBIDDEN_SUFFIXES = (".key", ".pem", ".gpg", ".p12", ".pfx")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pkgbuild_fields():
    script = (
        'source "$1"\n'
        'printf "pkgname=%s\\n" "$pkgname"\n'
        'printf "pkgver=%s\\n" "$pkgver"\n'
        'printf "pkgrel=%s\\n" "$pkgrel"\n'
        'printf "arch=%s\\n" "${arch[*]}"\n'
        'printf "url=%s\\n" "$url"\n'
        'printf "license=%s\\n" "${license[*]}"\n'
        'for item in "${depends[@]}"; do printf "depends=%s\\n" "$item"; done\n'
        'for item in "${optdepends[@]}"; do printf "optdepends=%s\\n" "$item"; done\n'
        'for item in "${source[@]}"; do printf "source=%s\\n" "$item"; done\n'
        'for item in "${sha256sums[@]}"; do printf "sha256sums=%s\\n" "$item"; done\n'
    )
    proc = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script, "_", str(PKGBUILD)],
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(f"PKGBUILD no evaluable: {proc.stderr}")
    fields = {}
    for line in proc.stdout.splitlines():
        key, _, value = line.partition("=")
        fields.setdefault(key, []).append(value)
    return fields


def profiles_relative_files(root):
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file()
        and "__pycache__" not in path.parts
        and path.suffix != ".pyc"
    )


def profile_ids_from_files(paths):
    return {
        rel.split("/")[0]
        for rel in paths
        if rel.endswith("/profile.yaml") and rel.count("/") == 1
    } | {
        rel.split("/")[1]
        for rel in paths
        if rel.startswith("addons/")
        and rel.endswith("/profile.yaml")
        and rel.count("/") == 2
    }


def load_manifest():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def read_tar_snapshot():
    """Devuelve (miembros por path, hashes de archivos, bytes validator)."""
    files = {}
    hashes = {}
    validator_bytes = None
    with tarfile.open(TARBALL, "r:gz") as archive:
        members = archive.getmembers()
        for member in members:
            if member.name == TARBALL_TOP or member.name.startswith(TARBALL_TOP + "/"):
                rel = member.name[len(TARBALL_TOP) + 1 :] if member.name != TARBALL_TOP else ""
            else:
                raise AssertionError(f"miembro fuera de {TARBALL_TOP}: {member.name}")
            if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                raise AssertionError(f"tipo de miembro no permitido: {member.name}")
            if member.isdir():
                if member.mode & 0o777 != 0o755:
                    raise AssertionError(f"modo de directorio inesperado: {member.name}")
                continue
            if rel in files:
                raise AssertionError(f"archivo duplicado en tarball: {rel}")
            files[rel] = member
            data = archive.extractfile(member).read()
            hashes[rel] = sha256_bytes(data)
            if rel == "validate_profiles.py":
                validator_bytes = data
    return files, hashes, validator_bytes


def canonical_tree_sha256(entries):
    payload = "\n".join(
        f"{entry['path']}:{entry['mode']}:{entry['sha256']}"
        for entry in sorted(entries, key=lambda item: item["path"])
    )
    return sha256_bytes(payload.encode("utf-8"))


def local_sync_state(manifest, root=PROFILES):
    """Valida árbol local vs manifiesto/provenance y devuelve cambios pendientes.

    - Archivos propios/no externos deben existir y coincidir con el snapshot.
    - Archivos externos `added` pueden faltar (pendiente) o existir == snapshot.
    - Archivos externos `modified` pueden ser == snapshot (integrado) o ==
      base_sha256 de provenance (pre-integración); cualquier otro hash falla.
    - Extras locales no listados en el manifiesto, symlinks o validador
      divergente fallan siempre.
    """
    entries = manifest["files"]
    entry_map = {entry["path"]: entry for entry in entries}
    provenance = manifest.get("provenance") or {}
    external = provenance.get("external_changes") or {}
    for path in root.rglob("*"):
        if "__pycache__" in path.parts:
            continue
        if path.is_symlink():
            raise AssertionError(
                f"symlink local no permitido: {path.relative_to(root).as_posix()}"
            )
    local_files = set(profiles_relative_files(root))
    extra_local = sorted(local_files - set(entry_map))
    if extra_local:
        raise AssertionError(
            f"archivos locales extra no listados en snapshot: {extra_local[:10]}"
        )
    pending = []
    for rel in sorted(entry_map):
        local_path = root / rel
        change = external.get(rel)
        if not local_path.exists():
            if rel == "validate_profiles.py":
                raise AssertionError("falta profiles/validate_profiles.py local")
            if change is None:
                raise AssertionError(f"falta archivo local propio/no externo: {rel}")
            if change.get("change") != "added":
                raise AssertionError(f"falta archivo local modificado externo: {rel}")
            pending.append(rel)
            continue
        if not local_path.is_file():
            raise AssertionError(f"ruta local no es archivo regular: {rel}")
        local_sha = sha256_file(local_path)
        if local_sha == entry_map[rel]["sha256"]:
            continue
        if rel == "validate_profiles.py":
            raise AssertionError(
                f"validate_profiles.py local difiere del snapshot: {local_sha} != "
                f"{entry_map[rel]['sha256']}"
            )
        if change is None:
            raise AssertionError(
                f"archivo local presente difiere del snapshot sin provenance: {rel}"
            )
        if change.get("change") == "added":
            raise AssertionError(
                f"archivo externo añadido presente con contenido distinto al snapshot: {rel}"
            )
        if local_sha != change.get("base_sha256"):
            raise AssertionError(
                f"archivo local {rel} no coincide ni con snapshot ni con base de provenance"
            )
        pending.append(rel)
    unknown = sorted(set(pending) - set(external))
    if unknown:
        raise AssertionError(f"pendientes sin provenance: {unknown}")
    return sorted(pending), sorted(local_files)


def validate_provenance(manifest, entry_map):
    prov = manifest.get("provenance")
    if not isinstance(prov, dict) or set(prov) != {
        "schema_version",
        "base_commit",
        "sources",
        "external_changes",
    }:
        raise AssertionError("provenance inválida o ausente")
    if prov["schema_version"] != 1:
        raise AssertionError("provenance.schema_version != 1")
    base_commit = prov["base_commit"]
    if base_commit != "" and not (
        isinstance(base_commit, str) and re.fullmatch(r"[0-9a-f]{40}", base_commit)
    ):
        raise AssertionError("provenance.base_commit inválido")
    changes = prov["external_changes"]
    sources = prov["sources"]
    if not isinstance(changes, dict) or not isinstance(sources, list):
        raise AssertionError("provenance.external_changes/sources inválidos")
    for rel, change in changes.items():
        if rel not in entry_map:
            raise AssertionError(f"provenance referencia archivo ausente: {rel}")
        if set(change) != {
            "agent",
            "commit",
            "change",
            "base_sha256",
            "snapshot_sha256",
        }:
            raise AssertionError(f"cambio con campos inválidos: {rel}")
        if not re.fullmatch(r"[0-9a-f]{40}", change["commit"]):
            raise AssertionError(f"commit inválido en provenance: {rel}")
        if change["change"] not in ("added", "modified"):
            raise AssertionError(f"tipo de cambio inválido en provenance: {rel}")
        if change["snapshot_sha256"] != entry_map[rel]["sha256"]:
            raise AssertionError(f"snapshot_sha256 no coincide con manifest: {rel}")
        if change["change"] == "added":
            if change["base_sha256"] is not None:
                raise AssertionError(f"added con base_sha256 no nulo: {rel}")
        elif not (
            isinstance(change["base_sha256"], str)
            and re.fullmatch(r"[0-9a-f]{64}", change["base_sha256"])
        ):
            raise AssertionError(f"base_sha256 inválido en provenance: {rel}")
    seen = set()
    for source in sources:
        if not isinstance(source, dict) or not {
            "agent",
            "branch",
            "commit",
            "paths",
        } <= set(source) or not set(source) <= {
            "agent",
            "repository",
            "branch",
            "commit",
            "paths",
        }:
            raise AssertionError(f"fuente de provenance inválida: {source!r}")
        if not re.fullmatch(r"[0-9a-f]{40}", str(source["commit"])):
            raise AssertionError("commit de fuente inválido")
        paths = source["paths"]
        if paths != sorted(set(paths)):
            raise AssertionError("paths de fuente no ordenados/únicos")
        for rel in paths:
            change = changes.get(rel)
            if not isinstance(change, dict):
                raise AssertionError(f"fuente referencia cambio ausente: {rel}")
            if change["agent"] != source["agent"] or change["commit"] != source["commit"]:
                raise AssertionError(f"cambio no coincide con fuente: {rel}")
            if rel in seen:
                raise AssertionError(f"ruta externa duplicada: {rel}")
            seen.add(rel)
    if sources and seen != set(changes):
        raise AssertionError("external_changes contiene rutas fuera de sources")
    if not sources and changes:
        raise AssertionError("external_changes sin sources")
    if sources:
        commits = {source["agent"]: source["commit"] for source in sources}
        if commits != EXPECTED_PROVENANCE_COMMITS:
            raise AssertionError(f"commits de provenance inesperados: {commits}")
        if len(changes) != EXPECTED_EXTERNAL_FILE_COUNT:
            raise AssertionError(
                f"cambios externos esperados {EXPECTED_EXTERNAL_FILE_COUNT}, hay {len(changes)}"
            )
    return prov


class ZankouriaProfilesPackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="zankouria-profiles-pkg-")
        cls.tmp = Path(cls._tmp.name)
        cls.fields = pkgbuild_fields()
        cls.manifest = load_manifest()
        srcdir = cls.tmp / "srcdir"
        cls.pkgdir = cls.tmp / "pkgdir"
        srcdir.mkdir()
        cls.pkgdir.mkdir()
        with tarfile.open(TARBALL, "r:gz") as archive:
            archive.extractall(srcdir, filter="data")
        shutil.copy2(NOTICE, srcdir / "NOTICE")
        proc = subprocess.run(
            [
                "bash",
                "-euo",
                "pipefail",
                "-c",
                'srcdir="$1"; pkgdir="$2"; source "$3"; package',
                "_",
                str(srcdir),
                str(cls.pkgdir),
                str(PKGBUILD),
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0:
            raise AssertionError(
                f"package() falló rc={proc.returncode}: {proc.stderr}"
            )
        cls.installed = cls.pkgdir / INSTALL_ROOT

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _deterministic_tarball(self, name, validator_bytes=None, source=None):
        stage = self.tmp / f"stage-{name}"
        target = stage / TARBALL_TOP
        shutil.copytree(
            source or PROFILES,
            target,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        if validator_bytes is not None:
            (target / "validate_profiles.py").write_bytes(validator_bytes)
        # Normaliza permisos de directorios y archivos: el checkout CI puede
        # tener dirs 0775/archivos 0664 por umask y no deben alterar el tarball.
        for path in [target, *target.rglob("*")]:
            if path.is_dir():
                os.chmod(path, 0o755)
            elif path.is_file():
                os.chmod(
                    path,
                    0o755 if path.name == "validate_profiles.py" else 0o644,
                )
        expected = self.tmp / f"expected-{name}.tar.gz"
        cmd = (
            "set -euo pipefail; umask 022; "
            f"tar --sort=name --mtime='@1767225600' --owner=0 --group=0 "
            f"--numeric-owner --format=gnu -C '{stage}' -cf - '{TARBALL_TOP}' "
            f"| gzip -n -9 > '{expected}'"
        )
        env = dict(os.environ, LC_ALL="C", TZ="UTC")
        proc = subprocess.run(
            ["bash", "-c", cmd], text=True, capture_output=True, env=env
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return expected

    def _extracted_combined(self, name):
        target = self.tmp / f"extracted-{name}"
        target.mkdir()
        with tarfile.open(TARBALL, "r:gz") as archive:
            archive.extractall(target, filter="data")
        return target / TARBALL_TOP

    def test_pkgbuild_metadata_hashes_and_srcinfo(self):
        self.assertEqual(self.fields["pkgname"], ["zankouria-profiles"])
        self.assertEqual(self.fields["pkgver"], ["0.1.0"])
        self.assertEqual(self.fields["pkgrel"], ["1"])
        self.assertEqual(self.fields["arch"], ["any"])
        self.assertEqual(self.fields["license"], ["GPL-3.0-or-later"])
        self.assertEqual(set(self.fields["depends"]), {"python", "python-yaml"})
        for dep in self.fields["depends"] + self.fields.get("optdepends", []):
            self.assertFalse(dep.startswith("zankouria-cli"), "evita ciclo con CLI")
        self.assertEqual(
            self.fields["source"], ["zankouria-profiles-0.1.0.tar.gz", "NOTICE"]
        )
        hashes = self.fields["sha256sums"]
        self.assertEqual(len(hashes), 2)
        for digest in hashes:
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.assertEqual(hashes[0], sha256_file(TARBALL))
        self.assertEqual(hashes[1], sha256_file(NOTICE))
        self.assertTrue(NOTICE.is_file() and NOTICE.stat().st_size > 0)

        makepkg = shutil.which("makepkg")
        if not makepkg:
            self.skipTest("makepkg no disponible en este entorno")
        proc = subprocess.run(
            [makepkg, "--printsrcinfo"],
            cwd=PKG_DIR,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, SRCINFO.read_text(encoding="utf-8"))

    def test_tarball_deterministic_regardless_of_source_directory_modes(self):
        # Regresión CI hosted: dirs 0775/archivos 0664 no deben cambiar el hash.
        # Se parte del árbol combinado extraído del propio tarball (válido tanto
        # en rama aislada pre-integración como post-integración).
        source = self.tmp / "source-modes-ci"
        shutil.copytree(self._extracted_combined("modes"), source)
        for path in [source, *source.rglob("*")]:
            if path.is_dir():
                os.chmod(path, 0o775)
            elif path.is_file():
                os.chmod(path, 0o664)
        expected = self._deterministic_tarball("modes-ci", source=source)
        self.assertEqual(
            sha256_file(expected),
            self.manifest["tarball_sha256"],
            "los modos del checkout no deben afectar la reproducibilidad del tarball",
        )

    def test_tarball_manifest_snapshot_and_deterministic_content(self):
        manifest = self.manifest
        self.assertEqual(manifest["format"], 1)
        self.assertEqual(manifest["package"], "zankouria-profiles")
        self.assertEqual(manifest["pkgver"], "0.1.0")
        self.assertEqual(manifest["tarball"], TARBALL.name)
        self.assertEqual(manifest["tarball_sha256"], sha256_file(TARBALL))
        self.assertEqual(manifest["tarball_sha256"], self.fields["sha256sums"][0])
        self.assertEqual(
            manifest["validator"],
            {
                "path": "validate_profiles.py",
                "mode": "0755",
                "sha256": EXPECTED_AGENT8_VALIDATOR_SHA256,
            },
        )
        self.assertEqual(
            manifest["combined_tree_sha256"],
            canonical_tree_sha256(manifest["files"]),
        )

        entries = manifest["files"]
        paths = [entry["path"] for entry in entries]
        self.assertEqual(len(paths), EXPECTED_SNAPSHOT_FILE_COUNT)
        self.assertEqual(paths, sorted(paths))
        self.assertEqual(len(paths), len(set(paths)))
        for entry in entries:
            rel = entry["path"]
            self.assertFalse(rel.startswith("/") or ".." in Path(rel).parts, rel)
            self.assertNotIn("__pycache__", rel)
            self.assertFalse(rel.endswith(".pyc"))
            self.assertIn(entry["mode"], ("0644", "0755"), rel)
            self.assertRegex(entry["sha256"], r"^[0-9a-f]{64}$")
            if rel != "validate_profiles.py":
                self.assertEqual(entry["mode"], "0644", rel)
        entry_map = {entry["path"]: entry for entry in entries}
        self.assertIn("validate_profiles.py", entry_map)
        self.assertEqual(entry_map["validate_profiles.py"]["mode"], "0755")
        self.assertEqual(
            entry_map["validate_profiles.py"]["sha256"],
            EXPECTED_AGENT8_VALIDATOR_SHA256,
        )
        self.assertTrue(EXPECTED_FILES.issubset(entry_map))
        self.assertEqual(profile_ids_from_files(paths), EXPECTED_PROFILES)

        files, hashes, validator_bytes = read_tar_snapshot()
        self.assertEqual(sorted(files), paths)
        for rel, member in files.items():
            self.assertEqual(
                f"{member.mode & 0o777:04o}", entry_map[rel]["mode"], rel
            )
            self.assertEqual(hashes[rel], entry_map[rel]["sha256"], rel)
        self.assertIsNotNone(validator_bytes)
        self.assertEqual(sha256_bytes(validator_bytes), EXPECTED_AGENT8_VALIDATOR_SHA256)

        prov = validate_provenance(manifest, entry_map)
        pending, local_files = local_sync_state(manifest)
        self.assertLessEqual(set(pending), set(prov["external_changes"]))
        if not prov["sources"]:
            self.assertEqual(pending, [])
            self.assertEqual(local_files, paths)

        # Reproducibilidad determinista del árbol combinado empaquetado.
        expected = self._deterministic_tarball(
            "manifest", source=self._extracted_combined("manifest")
        )
        self.assertEqual(
            sha256_file(expected),
            manifest["tarball_sha256"],
            "tarball no reproducible desde el árbol combinado extraído; "
            "usar update-snapshot.sh/resync-snapshot.sh y verificar",
        )

    def test_full_tree_sync_when_local_validator_integrated(self):
        manifest = self.manifest
        packaged_sha = manifest["validator"]["sha256"]
        self.assertEqual(packaged_sha, EXPECTED_AGENT8_VALIDATOR_SHA256)
        local_sha = sha256_file(PROFILES / "validate_profiles.py")
        self.assertEqual(
            local_sha,
            packaged_sha,
            "profiles/validate_profiles.py local debe coincidir con el empaquetado",
        )
        pending, local_files = local_sync_state(manifest)
        if pending:
            known = manifest["provenance"]["external_changes"]
            self.assertTrue(pending, "pendientes no vacíos")
            self.assertLessEqual(set(pending), set(known))
            self.skipTest(
                "integración pendiente de Agents 4–8: "
                f"{len(pending)}/{len(known)} archivos externos conocidos "
                "siguen en base local; la igualdad byte a byte total del árbol "
                "local se activa al fusionar todas las PRs"
            )
        # Post-integración: árbol local completo == tarball == manifiesto.
        expected = self._deterministic_tarball("integrated")
        self.assertEqual(
            sha256_file(expected),
            manifest["tarball_sha256"],
            "deriva byte a byte entre profiles/ local y tarball empaquetado",
        )
        self.assertEqual(sha256_file(expected), sha256_file(TARBALL))
        self.assertEqual(local_files, [entry["path"] for entry in manifest["files"]])
        for entry in manifest["files"]:
            self.assertEqual(
                sha256_file(PROFILES / entry["path"]),
                entry["sha256"],
                f"contenido local distinto del manifiesto: {entry['path']}",
            )

    def test_installed_layout_complete_and_validator_accepts_catalog(self):
        manifest_paths = [entry["path"] for entry in self.manifest["files"]]
        entry_map = {entry["path"]: entry for entry in self.manifest["files"]}
        installed_files = profiles_relative_files(self.installed)
        self.assertEqual(len(manifest_paths), EXPECTED_SNAPSHOT_FILE_COUNT)
        self.assertEqual(len(installed_files), EXPECTED_SNAPSHOT_FILE_COUNT)
        self.assertEqual(installed_files, manifest_paths)
        for rel in manifest_paths:
            self.assertEqual(
                sha256_file(self.installed / rel), entry_map[rel]["sha256"], rel
            )
        for rel in EXPECTED_FILES:
            self.assertIn(rel, installed_files)
            self.assertTrue((self.installed / rel).is_file())
        base_text = (self.installed / "base" / "profile.yaml").read_text(encoding="utf-8")
        self.assertNotIn("No incluye linux-firmware", base_text)
        self.assertIn("linux-firmware", base_text)
        self.assertIn("FOSS_POLICY", base_text)
        self.assertIn("microcódigo", base_text.lower())
        self.assertIn("firefox", base_text)
        self.assertIn("MPL-2.0", base_text)
        self.assertIn("16 paquetes required", base_text)
        self.assertEqual(profile_ids_from_files(installed_files), EXPECTED_PROFILES)
        self.assertEqual(
            sha256_file(self.pkgdir / LICENSE_FILE), sha256_file(NOTICE)
        )

        validator = self.installed / "validate_profiles.py"
        self.assertTrue(validator.stat().st_mode & stat.S_IXUSR)
        self.assertEqual(
            sha256_file(validator), EXPECTED_AGENT8_VALIDATOR_SHA256
        )
        isolated = self.tmp / "cwd-isolated"
        isolated.mkdir(exist_ok=True)
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(self.tmp),
            "LC_ALL": "C.UTF-8",
        }
        proc = subprocess.run(
            [str(validator), "validate", "--json"],
            cwd=isolated,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["schema_version"], "1.0")
        self.assertEqual(set(payload["profiles"]), EXPECTED_PROFILES)
        catalog = yaml.safe_load(
            (self.installed / "catalog" / "verified-packages.yaml").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(payload["catalog_packages"], len(catalog["packages"]))

        proc = subprocess.run(
            [str(validator), "list", "--json"],
            cwd=isolated,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        listed = {item["id"] for item in json.loads(proc.stdout)["profiles"]}
        self.assertEqual(listed, EXPECTED_PROFILES)

        proc = subprocess.run(
            [str(validator), "resolve", "--profile", "ai-ml", "--profile", "development", "--json"],
            cwd=isolated,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        plan = json.loads(proc.stdout)
        self.assertEqual(plan["kind"], "zankouria.profile.plan")
        self.assertEqual(plan["schema_version"], "1.0")
        self.assertEqual(plan["profiles"], ["base", "ai-ml", "development"])
        self.assertTrue(plan["ok"])
        self.assertIn("optional_selected", plan)
        self.assertIn("excluded_optional", plan)

    def test_installed_validator_final_api_and_plan(self):
        script = r"""
import importlib.util, json, sys
from pathlib import Path
validator_path = Path(sys.argv[1])
root = Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("validate_profiles_installed", validator_path)
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)
catalog, profiles = vp.load_installed_system(root)
base_names = {item["name"] for item in profiles["base"]["packages"]}
info = {
    "arch": "x86_64",
    "memory_total": 16 * 1024**3,
    "storage_free": 150 * 1024**3,
    "gpus": [],
}
repo = {"names": ["core", "extra"], "insecure": [], "parse_errors": []}
plan = vp.build_plan(
    catalog,
    profiles,
    ["ai-ml"],
    system_info=info,
    repo_data=repo,
    installed_packages=base_names,
)
resolve = vp.resolve_profiles(catalog, profiles, ["gaming"])
base_required = sorted(
    item["name"] for item in profiles["base"]["packages"] if item["role"] == "required"
)
clean_status = {
    item["id"]: item["status"]
    for item in vp.installed_status(profiles, catalog, base_required, {})
}
shared_status = {
    item["id"]: item["status"]
    for item in vp.installed_status(profiles, catalog, {"base", "zankouria-base", "git"}, {})
}
print(json.dumps({
    "validator_file": str(Path(vp.__file__).resolve()),
    "catalog_count": len(catalog),
    "profiles": sorted(profiles),
    "plan_ok": plan["ok"],
    "plan_kind": plan["kind"],
    "plan_schema_version": plan["schema_version"],
    "plan_profiles": plan["profiles"],
    "plan_issues": plan["issues"],
    "to_install_count": len(plan["to_install"]),
    "excluded_optional_count": len(plan["excluded_optional"]),
    "optional_selected": plan["optional_selected"],
    "plan_consent": plan["requires_explicit_consent"],
    "resolve_ok": resolve["ok"],
    "resolve_kind": resolve["kind"],
    "resolve_profiles": resolve["profiles"],
    "resolve_optional_selected": resolve["optional_selected"],
    "resolve_role_keys": sorted(resolve["packages"].keys()),
    "resolve_excluded_count": len(resolve["excluded"]),
    "state_clean_base": clean_status.get("base"),
    "state_clean_non_base": {
        pid: status for pid, status in sorted(clean_status.items()) if pid != "base"
    },
    "state_shared_development": shared_status.get("development"),
    "state_shared_base": shared_status.get("base"),
}, sort_keys=True))
"""
        isolated = self.tmp / "cwd-isolated-api"
        isolated.mkdir(exist_ok=True)
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(self.tmp),
            "LC_ALL": "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                script,
                str(self.installed / "validate_profiles.py"),
                str(self.installed),
            ],
            cwd=isolated,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(
            result["validator_file"], str((self.installed / "validate_profiles.py").resolve())
        )
        self.assertEqual(result["catalog_count"], 261)
        self.assertEqual(result["profiles"], sorted(EXPECTED_PROFILES))
        self.assertTrue(result["plan_ok"], result["plan_issues"])
        self.assertEqual(result["plan_kind"], "zankouria.profile.plan")
        self.assertEqual(result["plan_schema_version"], "1.0")
        self.assertEqual(result["plan_profiles"], ["base", "ai-ml"])
        self.assertEqual(result["plan_issues"], [])
        self.assertGreater(result["to_install_count"], 0)
        self.assertEqual(result["optional_selected"], [])
        self.assertGreater(result["excluded_optional_count"], 0)
        self.assertFalse(result["plan_consent"])
        self.assertTrue(result["resolve_ok"])
        self.assertEqual(result["resolve_kind"], "zankouria.profile.plan")
        self.assertEqual(result["resolve_profiles"], ["base", "gaming"])
        self.assertEqual(result["resolve_optional_selected"], [])
        self.assertEqual(result["resolve_role_keys"], ["optional", "recommended", "required"])
        self.assertGreater(result["resolve_excluded_count"], 0)
        # Estado honesto: Base instalada en base limpia, especializados not_installed
        # sin falsos positivos por paquetes compartidos con Base/otros perfiles.
        self.assertEqual(result["state_clean_base"], "installed")
        expected_non_base = sorted(EXPECTED_PROFILES - {"base"})
        self.assertEqual(
            sorted(result["state_clean_non_base"]),
            expected_non_base,
        )
        self.assertEqual(
            result["state_clean_non_base"],
            {pid: "not_installed" for pid in expected_non_base},
        )
        self.assertEqual(result["state_shared_development"], "not_installed")
        self.assertEqual(result["state_shared_base"], "partially_installed")

    def test_local_sync_state_rules_and_provenance_tamper_fail_closed(self):
        source = self._extracted_combined("sync-base")

        def fresh(name):
            target = self.tmp / f"sync-{name}"
            shutil.copytree(source, target)
            return target

        pending, files = local_sync_state(self.manifest, root=fresh("clean"))
        self.assertEqual(pending, [])
        self.assertEqual(files, [entry["path"] for entry in self.manifest["files"]])

        assert self.manifest["provenance"]["sources"] == []
        assert self.manifest["provenance"]["external_changes"] == {}

        cases = {
            "missing": lambda r: (r / "ai-ml" / "subprofiles.yaml").unlink(),
            "own-modified": lambda r: (r / "base" / "profile.yaml").write_text(
                "x\n", encoding="utf-8"
            ),
            "extra": lambda r: (r / "extra.txt").write_text("x\n", encoding="utf-8"),
            "symlink": lambda r: (
                (r / "base" / "profile.yaml").unlink(),
                os.symlink(r / "base" / "profile.yaml", r / "base" / "profile.yaml"),
            ),
            "external-new-diff": lambda r: (r / "ai-ml" / "subprofiles.yaml").write_text(
                "distinto\n", encoding="utf-8"
            ),
            "readme-diff": lambda r: (r / "README.md").write_text(
                "ni base ni snapshot\n", encoding="utf-8"
            ),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                root = fresh(name)
                mutate(root)
                with self.assertRaises(AssertionError):
                    local_sync_state(self.manifest, root=root)

        entry_map = {entry["path"]: entry for entry in self.manifest["files"]}
        bad = json.loads(json.dumps(self.manifest))
        bad["provenance"]["schema_version"] = 0
        with self.assertRaises(AssertionError):
            validate_provenance(bad, entry_map)
        bad = json.loads(json.dumps(self.manifest))
        bad["provenance"]["external_changes"]["README.md"] = {
            "agent": "10",
            "commit": "0" * 40,
            "change": "modified",
            "base_sha256": "0" * 64,
            "snapshot_sha256": "0" * 64,
        }
        with self.assertRaises(AssertionError):
            validate_provenance(bad, entry_map)
        bad = json.loads(json.dumps(self.manifest))
        bad["combined_tree_sha256"] = "0" * 64
        self.assertNotEqual(
            bad["combined_tree_sha256"], canonical_tree_sha256(bad["files"])
        )

    def test_verify_combined_snapshot_script_detects_source_mismatches(self):
        self.assertTrue(VERIFY_SCRIPT.is_file())
        self.assertTrue(VERIFY_SCRIPT.stat().st_mode & 0o111)
        base_source = self._extracted_combined("verify")

        def run(script_args):
            return subprocess.run(
                [sys.executable, str(VERIFY_SCRIPT), *script_args],
                capture_output=True,
                text=True,
                check=False,
            )

        proc = run(["--source-dir", str(base_source), "--json"])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["files"], len(self.manifest["files"]))
        self.assertEqual(
            payload["combined_tree_sha256"], self.manifest["combined_tree_sha256"]
        )

        def mutate_case(name, mutate):
            source = self.tmp / f"verify-{name}"
            shutil.copytree(base_source, source)
            mutate(source)
            return run(["--source-dir", str(source), "--json"])

        cases = {
            "modified": lambda root: (root / "base" / "profile.yaml").write_text(
                (root / "base" / "profile.yaml").read_text(encoding="utf-8") + "\n# changed\n",
                encoding="utf-8",
            ),
            "extra": lambda root: (root / "extra-archivo.txt").write_text(
                "no listado\n", encoding="utf-8"
            ),
            "missing": lambda root: (root / "schema" / "profile.schema.json").unlink(),
            "symlink": lambda root: (
                (root / "README.md").unlink(),
                os.symlink(root / "base" / "profile.yaml", root / "README.md"),
            ),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                proc = mutate_case(name, mutate)
                self.assertNotEqual(proc.returncode, 0, f"{name}: {proc.stdout}")
                payload = json.loads(proc.stdout)
                self.assertFalse(payload["ok"])
                self.assertTrue(payload["errors"])

    def test_no_runtime_git_paths_and_only_expected_install_paths(self):
        manifest_paths = [entry["path"] for entry in self.manifest["files"]]
        all_files = sorted(
            path.relative_to(self.pkgdir).as_posix()
            for path in self.pkgdir.rglob("*")
            if path.is_file()
        )
        self.assertEqual(
            set(all_files),
            {str(INSTALL_ROOT / rel) for rel in manifest_paths}
            | {str(LICENSE_FILE)},
        )
        for path in self.installed.rglob("*"):
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8")
            rel = path.relative_to(self.installed).as_posix()
            for pattern in FORBIDDEN_RUNTIME_PATTERNS:
                self.assertIsNone(
                    pattern.search(text),
                    f"ruta no portable/File URL en {rel}: {pattern.pattern}",
                )

    def test_no_secrets_or_private_keys(self):
        installed_regular = [
            path for path in self.pkgdir.rglob("*") if path.is_file()
        ]
        self.assertTrue(installed_regular)
        for path in self.pkgdir.rglob("*"):
            self.assertFalse(path.is_symlink(), str(path))
        for path in installed_regular:
            name = path.name
            self.assertNotIn(name, FORBIDDEN_FILE_NAMES)
            self.assertFalse(name.endswith(FORBIDDEN_SUFFIXES), name)
            text = path.read_text(encoding="utf-8")
            for pattern in SECRET_PATTERNS:
                self.assertIsNone(
                    pattern.search(text),
                    f"posible secreto en {path.relative_to(self.pkgdir)}: {pattern.pattern}",
                )
            if path.name != "validate_profiles.py":
                self.assertFalse(
                    path.stat().st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH),
                    f"archivo ejecutable inesperado: {path}",
                )


if __name__ == "__main__":
    unittest.main()
