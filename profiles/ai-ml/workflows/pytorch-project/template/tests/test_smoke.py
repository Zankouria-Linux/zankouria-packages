import importlib.util
import pathlib

import pytest


MODEL_PATH = pathlib.Path(__file__).resolve().parents[1] / "src" / "pytorch_project" / "model.py"


def test_model_source_exists_and_compiles():
    source = MODEL_PATH.read_text(encoding="utf-8")
    compile(source, str(MODEL_PATH), "exec")
    assert "TinyMLP" in source


def test_forward_shape_when_torch_installed():
    if importlib.util.find_spec("torch") is None:
        pytest.skip("torch no instalado; instalacion explicita separada (ver README)")
    import torch
    from pytorch_project.model import TinyMLP

    model = TinyMLP()
    output = model(torch.zeros(2, 4))
    assert tuple(output.shape) == (2, 3)
    assert torch.isfinite(output).all()
