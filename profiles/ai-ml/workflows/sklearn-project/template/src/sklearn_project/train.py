"""CLI de ejemplo: entrena y evalua el pipeline scikit-learn."""

from __future__ import annotations

import argparse

from .model import evaluate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--samples", type=int, default=300)
    args = parser.parse_args(argv)
    result = evaluate(seed=args.seed, samples=args.samples)
    print(
        f"seed={result.seed} train={result.train_samples} "
        f"test={result.test_samples} accuracy={result.accuracy:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
