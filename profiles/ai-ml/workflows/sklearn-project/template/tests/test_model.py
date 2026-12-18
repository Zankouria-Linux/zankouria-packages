from sklearn_project.model import evaluate
from sklearn_project.train import main


def test_evaluation_is_reproducible_and_accurate():
    first = evaluate(seed=42)
    second = evaluate(seed=42)
    assert first == second
    assert first.accuracy >= 0.85
    assert first.train_samples + first.test_samples == 300


def test_cli_runs(capsys):
    assert main(["--seed", "7", "--samples", "200"]) == 0
    output = capsys.readouterr().out
    assert "seed=7" in output
    assert "accuracy=" in output
