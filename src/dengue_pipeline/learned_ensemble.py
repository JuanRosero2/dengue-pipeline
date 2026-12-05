"""Learned ensemble of forecasts (phase 2): non-negative weights per horizon.

A simple mean of Poisson and LightGBM is already in ``forecast_entities.add_ensembles``.
This module learns the weights instead. The rule is the same as the rest of the project: the
weights are fitted on an earlier, out-of-time window (evaluation A or the tuning window),
never on the months being scored.

Scipy is part of the optional ``ml`` extra; the caller only imports this module when it is
available.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import polars as pl


def fit_weights(predictions: pl.DataFrame, actual: pl.Series) -> dict[str, float]:
    """Non-negative least-squares weight of each model column (they sum to one).

    ``predictions`` has one column per base model (forecast values on the validation window)
    and ``actual`` holds the observed values on the same rows. If every weight is zero the
    fit falls back to equal weights, which is safer than an empty ensemble.
    """
    from scipy.optimize import nnls  # type: ignore[import-untyped,import-not-found,unused-ignore]

    names = list(predictions.columns)
    matrix: Any = predictions.to_numpy().astype(float)
    target: Any = actual.to_numpy().astype(float)
    weights, _ = nnls(matrix, target)
    total = float(weights.sum())
    if total <= 0:
        return {name: 1.0 / len(names) for name in names}
    return {name: float(weight) / total for name, weight in zip(names, weights, strict=True)}


def blend(predictions: pl.DataFrame, weights: Mapping[str, float]) -> pl.Series:
    """Weighted average of the model columns, clipped at zero."""
    missing = [name for name in predictions.columns if name not in weights]
    if missing:
        raise ValueError(f"No weight for model columns: {missing}")
    result = pl.lit(0.0)
    for name in predictions.columns:
        result = result + pl.col(name) * weights[name]
    return predictions.select(result.clip(0.0, None).alias("predicted"))["predicted"]
