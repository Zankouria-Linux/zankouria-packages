"""Pipeline scikit-learn minimo y reproducible sobre datos sinteticos."""

from __future__ import annotations

from dataclasses import dataclass

from sklearn.datasets import make_classification
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


@dataclass(frozen=True)
class Evaluation:
    accuracy: float
    train_samples: int
    test_samples: int
    seed: int


def build_pipeline(seed: int = 42) -> Pipeline:
    return Pipeline(
        steps=[
            ("scale", StandardScaler()),
            ("classifier", LogisticRegression(max_iter=1000, random_state=seed)),
        ]
    )


def evaluate(seed: int = 42, samples: int = 300) -> Evaluation:
    features, labels = make_classification(
        n_samples=samples,
        n_features=6,
        n_informative=4,
        n_redundant=0,
        class_sep=2.0,
        random_state=seed,
    )
    x_train, x_test, y_train, y_test = train_test_split(
        features, labels, test_size=0.25, random_state=seed, stratify=labels
    )
    pipeline = build_pipeline(seed)
    pipeline.fit(x_train, y_train)
    predictions = pipeline.predict(x_test)
    return Evaluation(
        accuracy=round(float(accuracy_score(y_test, predictions)), 4),
        train_samples=int(len(y_train)),
        test_samples=int(len(y_test)),
        seed=seed,
    )
