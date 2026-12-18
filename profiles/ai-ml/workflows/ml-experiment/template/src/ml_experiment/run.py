"""Experimento sintetico determinista: regresion lineal con descenso de gradiente."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def _load_config(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        config = json.load(handle)
    required = {"seed", "samples", "epochs", "learning_rate", "noise_std"}
    missing = required - set(config)
    if missing:
        raise ValueError(f"faltan claves de configuracion: {sorted(missing)}")
    return config


def run_experiment(config: dict) -> dict:
    """Entrena una regresion lineal simple y devuelve metricas reproducibles."""
    rng = np.random.default_rng(int(config["seed"]))
    samples = int(config["samples"])
    x = rng.uniform(-2.0, 2.0, size=samples)
    noise = rng.normal(0.0, float(config["noise_std"]), size=samples)
    y = 3.0 * x + 1.0 + noise

    x_train = x[: samples // 2]
    y_train = y[: samples // 2]
    x_val = x[samples // 2 :]
    y_val = y[samples // 2 :]

    weight = 0.0
    bias = 0.0
    lr = float(config["learning_rate"])
    loss_history: list[float] = []

    for _ in range(int(config["epochs"])):
        predictions = weight * x_train + bias
        error = predictions - y_train
        loss = float(np.mean(error**2))
        loss_history.append(loss)
        grad_w = float(np.mean(2.0 * error * x_train))
        grad_b = float(np.mean(2.0 * error))
        weight -= lr * grad_w
        bias -= lr * grad_b

    final_train = float(np.mean((weight * x_train + bias - y_train) ** 2))
    val_pred = weight * x_val + bias
    val_mse = float(np.mean((val_pred - y_val) ** 2))
    ss_res = float(np.sum((y_val - val_pred) ** 2))
    ss_tot = float(np.sum((y_val - np.mean(y_val)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot else 0.0

    return {
        "seed": int(config["seed"]),
        "samples": samples,
        "epochs": int(config["epochs"]),
        "learning_rate": lr,
        "weight": round(float(weight), 6),
        "bias": round(float(bias), 6),
        "initial_loss": round(loss_history[0], 6),
        "final_train_loss": round(final_train, 6),
        "val_mse": round(val_mse, 6),
        "val_r2": round(r2, 6),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/experiment.json")
    parser.add_argument("--output", default="artifacts/metrics.json")
    args = parser.parse_args(argv)

    config_path = Path(args.config)
    config = _load_config(config_path)
    metrics = run_experiment(config)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"config": config, "metrics": metrics}
    output_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(metrics, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
