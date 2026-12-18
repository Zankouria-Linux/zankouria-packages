#!/usr/bin/env python3
"""Verify the AI/ML workflow templates with real temporary virtual environments.

Default mode is offline: creates each project with `create.sh`, checks venv
isolation and runs syntax/import checks without installing anything.
`--install` explicitly uses the network to install small pinned packages inside
the temporary venvs (never system Python, never PyTorch).
"""

from __future__ import annotations

import argparse
import json
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WORKFLOWS_DIR = Path(__file__).resolve().parent
WORKFLOWS = [
    "python-project",
    "jupyter-notebook",
    "ml-experiment",
    "sklearn-project",
    "pytorch-project",
]


def run(cmd: list[str], cwd: Path | None = None, timeout: int = 900) -> subprocess.CompletedProcess:
    print("+", " ".join(str(part) for part in cmd), flush=True)
    env = os.environ.copy()
    env["PYTHONNOUSERSITE"] = "1"
    proc = subprocess.run(
        [str(part) for part in cmd],
        cwd=str(cwd) if cwd else None,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
    )
    if proc.stdout:
        print(proc.stdout, end="")
    if proc.stderr:
        print(proc.stderr, end="", file=sys.stderr)
    if proc.returncode != 0:
        raise RuntimeError(
            f"command failed rc={proc.returncode}: {' '.join(str(p) for p in cmd)}"
        )
    return proc


def check_isolation(project: Path, allow_system_site: bool = False) -> None:
    code = """
import importlib.util, pathlib, site, sys
project = pathlib.Path(sys.argv[1]).resolve()
prefix = pathlib.Path(sys.prefix).resolve()
assert prefix == (project / ".venv").resolve(), (prefix, project)
assert pathlib.Path(sys.base_prefix).resolve() != prefix
assert not site.ENABLE_USER_SITE, "user site habilitado"
if sys.argv[2] == "0":
    base = pathlib.Path(sys.base_prefix).resolve()
    pyver = f"python{sys.version_info.major}.{sys.version_info.minor}"
    system_dirs = {
        (base / "lib" / pyver / "site-packages").resolve(),
        (base / "lib64" / pyver / "site-packages").resolve(),
    }
    leaked = [p for p in sys.path if p and pathlib.Path(p).resolve() in system_dirs]
    assert not leaked, leaked
    spec = importlib.util.find_spec("numpy")
    if spec is not None:
        origin = pathlib.Path(spec.origin).resolve()
        assert prefix in origin.parents, f"numpy no viene del venv: {origin}"
print("isolation-ok", prefix)
"""
    run(
        [project / ".venv/bin/python", "-c", code, str(project), "1" if allow_system_site else "0"]
    )


def compile_all(project: Path) -> None:
    files = sorted(project.glob("src/**/*.py")) + sorted(project.glob("tests/**/*.py"))
    if not files:
        raise RuntimeError(f"sin archivos Python en {project}")
    for path in files:
        py_compile.compile(str(path), doraise=True)


def check_template_layout(workflow: str, project: Path) -> None:
    required = {
        "python-project": [
            "pyproject.toml", "requirements.txt", "requirements-dev.txt",
            "src/example_project/__init__.py",
            "src/example_project/core.py", "tests/test_example.py", "README.md",
            ".gitignore",
        ],
        "jupyter-notebook": [
            "notebook.ipynb", "requirements.txt", "requirements-dev.txt", "README.md",
            ".gitignore",
        ],
        "ml-experiment": [
            "pyproject.toml", "requirements.txt", "requirements-dev.txt",
            "configs/experiment.json",
            "src/ml_experiment/__init__.py",
            "src/ml_experiment/__main__.py",
            "src/ml_experiment/run.py",
            "tests/test_experiment.py", "README.md", ".gitignore",
        ],
        "sklearn-project": [
            "pyproject.toml", "requirements.txt", "requirements-dev.txt",
            "src/sklearn_project/__init__.py",
            "src/sklearn_project/model.py", "src/sklearn_project/train.py",
            "tests/test_model.py", "README.md", ".gitignore",
        ],
        "pytorch-project": [
            "pyproject.toml", "requirements.txt", "requirements-dev.txt",
            "requirements-torch-cpu.txt",
            "src/pytorch_project/__init__.py",
            "src/pytorch_project/model.py",
            "tests/test_smoke.py", "README.md", ".gitignore",
        ],
    }[workflow]
    missing = [rel for rel in required if not (project / rel).is_file()]
    if missing:
        raise RuntimeError(f"{workflow}: faltan archivos {missing}")
    script = WORKFLOWS_DIR / workflow / "create.sh"
    if not os.access(script, os.X_OK):
        raise RuntimeError(f"{script} no es ejecutable")
    if not (project / ".venv/bin/python").exists():
        raise RuntimeError(f"{workflow}: no se creo .venv")
    pyproject = project / "pyproject.toml"
    if pyproject.exists():
        import tomllib

        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        if not data.get("project", {}).get("name"):
            raise RuntimeError(f"{workflow}: pyproject sin project.name")
    # Los requirements principales deben fijar versiones exactas (salvo plantillas sin deps).
    req = project / "requirements.txt"
    active = [
        line.strip()
        for line in req.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if workflow in {"jupyter-notebook", "ml-experiment", "sklearn-project"}:
        if not active or any("==" not in line for line in active):
            raise RuntimeError(f"{workflow}: requirements.txt sin pines exactos: {active}")


def offline_checks(workflow: str, project: Path) -> None:
    py = project / ".venv/bin/python"
    if workflow == "python-project":
        code = (
            "import sys; sys.path.insert(0, 'src'); "
            "from example_project import normalize_scores; "
            "assert normalize_scores([2, 4, 6]) == [0.0, 0.5, 1.0]; print('import-ok')"
        )
        run([py, "-c", code], cwd=project)
        compile_all(project)
    elif workflow == "jupyter-notebook":
        notebook = json.loads((project / "notebook.ipynb").read_text(encoding="utf-8"))
        if notebook.get("nbformat") != 4:
            raise RuntimeError("notebook nbformat != 4")
        cells = [cell for cell in notebook.get("cells", []) if cell.get("cell_type") == "code"]
        if not cells:
            raise RuntimeError("notebook sin celdas de codigo")
        for cell in cells:
            source = "".join(cell.get("source", []))
            compile(source, "notebook-cell", "exec")
    elif workflow == "ml-experiment":
        compile_all(project)
        config = json.loads((project / "configs/experiment.json").read_text(encoding="utf-8"))
        for key in ("seed", "samples", "epochs", "learning_rate", "noise_std"):
            if key not in config:
                raise RuntimeError(f"config sin {key}")
    elif workflow == "sklearn-project":
        compile_all(project)
    elif workflow == "pytorch-project":
        compile_all(project)
        source = (project / "src/pytorch_project/model.py").read_text(encoding="utf-8")
        if "TinyMLP" not in source or "torch" not in source:
            raise RuntimeError("modelo PyTorch de ejemplo incompleto")


def installed_checks(workflow: str, project: Path) -> None:
    py = project / ".venv/bin/python"
    if workflow in {"python-project", "ml-experiment", "sklearn-project", "pytorch-project"}:
        run([py, "-m", "pytest", "-q"], cwd=project)
    if workflow == "jupyter-notebook":
        execute_code = r"""
import json, pathlib, sys
import nbformat
from nbclient import NotebookClient
project = pathlib.Path(sys.argv[1]).resolve()
nb_path = project / "notebook.ipynb"
nb = nbformat.read(nb_path, as_version=4)
client = NotebookClient(
    nb, timeout=180, kernel_name="python3",
    resources={"metadata": {"path": str(project)}},
)
client.execute()
streams = []
for cell in nb.cells:
    for output in cell.get("outputs", []):
        if output.get("output_type") == "stream":
            streams.append(output.get("text", ""))
        elif output.get("output_type") == "error":
            raise SystemExit(f"notebook error: {output.get('ename')}: {output.get('evalue')}")
text = "\n".join(streams)
assert "summary:" in text, text
assert str(project / ".venv") in text, text
print("notebook-ok:", text.strip().replace("\n", " | ")[:300])
"""
        run([py, "-c", execute_code, str(project)], cwd=project)
        run([py, "-m", "ipykernel", "--version"], cwd=project)
    if workflow == "ml-experiment":
        output = project / "artifacts/metrics.json"
        run(
            [py, "-m", "ml_experiment", "--config", "configs/experiment.json", "--output", str(output)],
            cwd=project,
        )
        metrics = json.loads(output.read_text(encoding="utf-8"))["metrics"]
        if not (metrics["final_train_loss"] < metrics["initial_loss"] and metrics["val_r2"] > 0.8):
            raise RuntimeError(f"metricas inesperadas: {metrics}")
        first = metrics
        run(
            [py, "-m", "ml_experiment", "--config", "configs/experiment.json", "--output", str(output)],
            cwd=project,
        )
        second = json.loads(output.read_text(encoding="utf-8"))["metrics"]
        if first != second:
            raise RuntimeError("experimento no determinista")
    if workflow == "sklearn-project":
        result = run([py, "-m", "sklearn_project.train", "--seed", "42"], cwd=project)
        if "accuracy=" not in result.stdout:
            raise RuntimeError(f"salida sklearn inesperada: {result.stdout}")
    if workflow == "python-project":
        code = "import pathlib, sys, example_project; print(sys.prefix); print(example_project.__file__); assert pathlib.Path(sys.prefix).resolve() == (pathlib.Path.cwd() / '.venv').resolve()"
        run([py, "-c", code], cwd=project)


def verify(workflow: str, base: Path, manager: str, python_bin: str, install: bool) -> None:
    project = base / workflow
    script = WORKFLOWS_DIR / workflow / "create.sh"
    cmd = [str(script), str(project), "--manager", manager, "--python", python_bin]
    if install:
        cmd.append("--install")
    run(cmd, cwd=WORKFLOWS_DIR)
    check_template_layout(workflow, project)
    check_isolation(project)
    offline_checks(workflow, project)
    if install:
        installed_checks(workflow, project)
    print(f"PASS {workflow} manager={manager} install={install}", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workflows",
        default=",".join(WORKFLOWS),
        help="lista separada por comas (por defecto: todas)",
    )
    parser.add_argument("--manager", choices=["venv", "uv"], default="venv")
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--keep-temp", action="store_true")
    args = parser.parse_args(argv)

    selected = [item.strip() for item in args.workflows.split(",") if item.strip()]
    unknown = [item for item in selected if item not in WORKFLOWS]
    if unknown:
        parser.error(f"workflows desconocidos: {unknown}")
    if args.manager == "uv" and shutil.which("uv") is None:
        print("ERROR: --manager uv requiere uv instalado en PATH", file=sys.stderr)
        return 2

    tmp_root = Path(tempfile.mkdtemp(prefix="zankouria-ai-ml-", dir="/tmp/opencode" if Path("/tmp/opencode").is_dir() else None))
    print(f"tempdir={tmp_root}")
    try:
        for workflow in selected:
            verify(workflow, tmp_root, args.manager, args.python, args.install)
    finally:
        if args.keep_temp:
            print(f"kept tempdir: {tmp_root}")
        else:
            shutil.rmtree(tmp_root, ignore_errors=True)
    print(f"OK: {len(selected)} workflows verificados (manager={args.manager}, install={args.install})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
