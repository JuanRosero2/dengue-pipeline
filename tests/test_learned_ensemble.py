"""Learned ensemble: non-negative weights fitted out of time."""

from __future__ import annotations

import importlib.util

import polars as pl
import pytest

from dengue_pipeline import learned_ensemble

HAS_ML = all(importlib.util.find_spec(m) for m in ("numpy", "scipy"))


@pytest.mark.skipif(not HAS_ML, reason="needs the optional 'ml' extra")
def test_weights_recover_the_dominant_model() -> None:
    predictions = pl.DataFrame({"a": [10.0, 20.0, 30.0], "b": [5.0, 25.0, 10.0]})
    actual = pl.Series([10.0, 20.0, 30.0])  # exactly model "a"
    weights = learned_ensemble.fit_weights(predictions, actual)
    assert abs(weights["a"] - 1.0) < 1e-6
    assert abs(weights["b"]) < 1e-6
    assert abs(sum(weights.values()) - 1.0) < 1e-6


@pytest.mark.skipif(not HAS_ML, reason="needs the optional 'ml' extra")
def test_blend_is_the_weighted_average() -> None:
    predictions = pl.DataFrame({"a": [10.0], "b": [20.0]})
    mixed = learned_ensemble.blend(predictions, {"a": 0.25, "b": 0.75})
    assert mixed.to_list() == [pytest.approx(17.5)]


def test_blend_requires_a_weight_per_column() -> None:
    predictions = pl.DataFrame({"a": [1.0], "b": [2.0]})
    with pytest.raises(ValueError, match="weight"):
        learned_ensemble.blend(predictions, {"a": 1.0})
