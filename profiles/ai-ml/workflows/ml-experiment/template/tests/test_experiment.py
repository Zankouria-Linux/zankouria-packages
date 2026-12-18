import json

from ml_experiment import run_experiment
from ml_experiment.run import main


CONFIG = {
    "seed": 42,
    "samples": 120,
    "epochs": 80,
    "learning_rate": 0.05,
    "noise_std": 0.2,
}


def test_experiment_is_deterministic_and_learns():
    first = run_experiment(CONFIG)
    second = run_experiment(CONFIG)
    assert first == second
    assert first["final_train_loss"] < first["initial_loss"]
    assert first["val_r2"] > 0.8


def test_cli_writes_metrics(tmp_path):
    config_path = tmp_path / "experiment.json"
    output_path = tmp_path / "metrics.json"
    config_path.write_text(json.dumps(CONFIG), encoding="utf-8")
    code = main(["--config", str(config_path), "--output", str(output_path)])
    assert code == 0
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["metrics"]["seed"] == 42
    assert payload["metrics"]["val_r2"] > 0.8
