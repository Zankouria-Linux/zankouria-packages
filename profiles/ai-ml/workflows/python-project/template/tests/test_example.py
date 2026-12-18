import pytest

from example_project import normalize_scores


def test_normalize_scores_range():
    assert normalize_scores([2.0, 4.0, 6.0]) == [0.0, 0.5, 1.0]


def test_normalize_constant_values():
    assert normalize_scores([3.0, 3.0]) == [0.0, 0.0]


def test_normalize_empty_rejected():
    with pytest.raises(ValueError):
        normalize_scores([])
