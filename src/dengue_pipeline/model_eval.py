"""Rich evaluation of forecast backtests (phase 0 harness).

Every experiment produces the same long table ``entity, month_start, horizon, model,
actual, predicted`` (see ``forecast_entities.backtest`` and ``models_monthly``). This module
turns that table into comparison metrics grouped by horizon, year, epidemic regime, entity
size and entity, so every new model is measured the same way as the baselines.

Conventions:

* ``WAPE`` is the sum of absolute errors over the sum of actual cases in the group.
* ``MASE`` is the group's MAE over the persistence model's MAE on the same rows (below 1 is
  better than repeating the last observed month). It is null when persistence is absent.
* An entity is a *peak* month when its actual value is above the entity's past 90th
  percentile supplied in ``peaks`` (computed only with months before the test period).
* Size buckets use the entity's mean monthly actual inside the evaluated rows, so a large
  municipality and a small one are never averaged as if they were the same.

Run from a script or notebook; there is no CLI (it is a library used by the models).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import polars as pl

#: Upper bound (inclusive lower) of each entity-size bucket, measured on mean monthly cases.
SIZE_BUCKETS: tuple[tuple[float, str], ...] = (
    (20.0, "pequeno"),
    (200.0, "mediano"),
    (float("inf"), "grande"),
)
PERSISTENCE = "persistencia"


def _error(predicted: str, actual: str) -> pl.Expr:
    return pl.col(predicted) - pl.col(actual)


def add_peak(
    results: pl.DataFrame,
    peaks: Mapping[str, float],
    *,
    entity: str = "entity",
    actual: str = "actual",
) -> pl.DataFrame:
    """Add a boolean ``peak`` column: actual above the entity's past 90th percentile."""
    threshold = pl.col(entity).replace_strict(dict(peaks), default=None, return_dtype=pl.Float64)
    return results.with_columns((pl.col(actual) > threshold).alias("peak"))


def add_size(
    results: pl.DataFrame,
    *,
    entity: str = "entity",
    actual: str = "actual",
) -> pl.DataFrame:
    """Add a ``size`` column with the entity's mean monthly actual bucket."""
    means = results.group_by(entity).agg(pl.col(actual).mean().alias("_mean_actual"))
    bucket: Any = pl.when(pl.col("_mean_actual") <= SIZE_BUCKETS[0][0]).then(
        pl.lit(SIZE_BUCKETS[0][1])
    )
    for limit, name in SIZE_BUCKETS[1:]:
        bucket = bucket.when(pl.col("_mean_actual") <= limit).then(pl.lit(name))
    return (
        results.join(means, on=entity, how="left")
        .with_columns(bucket.alias("size"))
        .drop("_mean_actual")
    )


def summarize(
    results: pl.DataFrame,
    by: Sequence[str],
    *,
    entity: str = "entity",
    actual: str = "actual",
    predicted: str = "predicted",
    model: str = "model",
) -> pl.DataFrame:
    """MAE, RMSE, WAPE, bias, MASE and counts grouped by ``by``.

    ``MASE`` compares each model with persistence on exactly the same rows, so it needs a
    ``persistencia`` row for every evaluated target month.
    """
    keys = list(by)
    error = _error(predicted, actual)
    actual_sum = pl.col(actual).sum()
    safe_wape = (
        pl.when(actual_sum > 0).then(error.abs().sum() / actual_sum).otherwise(None).alias("wape")
    )
    table = results.group_by(keys).agg(
        error.abs().mean().alias("mae"),
        (error**2).mean().sqrt().alias("rmse"),
        safe_wape,
        (error.sum() / actual_sum).alias("bias"),
        pl.len().alias("forecasts"),
        actual_sum.alias("actual_cases"),
        error.abs().sum().alias("absolute_error"),
    )
    baseline = results.filter(pl.col(model) == PERSISTENCE)
    if baseline.height:
        base_mae = baseline.group_by(keys).agg(
            _error(predicted, actual).abs().mean().alias("_baseline_mae")
        )
        table = (
            table.join(base_mae, on=keys, how="left")
            .with_columns((pl.col("mae") / pl.col("_baseline_mae")).alias("mase"))
            .drop("_baseline_mae")
        )
    else:
        table = table.with_columns(pl.lit(None, dtype=pl.Float64).alias("mase"))
    return table.sort(keys)


def interval_coverage(
    results: pl.DataFrame,
    by: Sequence[str],
    *,
    actual: str = "actual",
    predicted: str = "predicted",
    low: str = "low_ratio",
    high: str = "high_ratio",
) -> pl.DataFrame:
    """Share of actual values inside ``predicted * [low, high]`` for each group."""
    inside = (pl.col(actual) >= pl.col(predicted) * pl.col(low)) & (
        pl.col(actual) <= pl.col(predicted) * pl.col(high)
    )
    return (
        results.group_by(list(by))
        .agg(inside.mean().alias("coverage"), pl.len().alias("forecasts"))
        .sort(list(by))
    )


def calibration_bands(
    results: pl.DataFrame,
    by: Sequence[str] = ("horizon",),
    *,
    level: float = 0.8,
    actual: str = "actual",
    predicted: str = "predicted",
) -> pl.DataFrame:
    """Empirical low/high ratios of actual over predicted for a central interval.

    Used as a simple conformal band: ``predicted * low <= actual <= predicted * high``.
    Only rows with a positive prediction take part.
    """
    tail = (1.0 - level) / 2.0
    ratios = results.filter(pl.col(predicted) > 0).with_columns(
        (pl.col(actual) / pl.col(predicted)).alias("_ratio")
    )
    return ratios.group_by(list(by)).agg(
        pl.col("_ratio").quantile(tail).alias("low_ratio"),
        pl.col("_ratio").quantile(1.0 - tail).alias("high_ratio"),
        pl.len().alias("forecasts"),
    )


def alert_metrics(
    results: pl.DataFrame,
    peaks: Mapping[str, float],
    by: Sequence[str] = ("horizon", "model"),
    *,
    entity: str = "entity",
    actual: str = "actual",
    predicted: str = "predicted",
) -> pl.DataFrame:
    """Precision, recall and false-alarm rate of "this month is a peak" alerts.

    An alert fires when the forecast exceeds the entity's past 90th percentile; it is a true
    positive when the actual value also exceeds it. This matters more than the mean error for
    an early-warning product.
    """
    threshold = pl.col(entity).replace_strict(dict(peaks), default=None, return_dtype=pl.Float64)
    data = results.with_columns(threshold.alias("_threshold")).drop_nulls("_threshold")
    raised = pl.col(predicted) > pl.col("_threshold")
    is_peak = pl.col(actual) > pl.col("_threshold")
    true_positive = (raised & is_peak).sum()
    false_positive = (raised & ~is_peak).sum()
    false_negative = (~raised & is_peak).sum()
    true_negative = (~raised & ~is_peak).sum()
    return (
        data.group_by(list(by))
        .agg(
            true_positive.alias("true_positives"),
            false_positive.alias("false_positives"),
            false_negative.alias("false_negatives"),
            true_negative.alias("true_negatives"),
        )
        .with_columns(
            (
                pl.col("true_positives") / (pl.col("true_positives") + pl.col("false_positives"))
            ).alias("precision"),
            (
                pl.col("true_positives") / (pl.col("true_positives") + pl.col("false_negatives"))
            ).alias("recall"),
            (
                pl.col("false_positives") / (pl.col("false_positives") + pl.col("true_negatives"))
            ).alias("false_alarm_rate"),
        )
        .with_columns(
            (
                2
                * pl.col("precision")
                * pl.col("recall")
                / (pl.col("precision") + pl.col("recall"))
            ).alias("f1")
        )
        .sort(list(by))
    )


def evaluate_all(
    results: pl.DataFrame,
    *,
    peaks: Mapping[str, float] | None = None,
    entity: str = "entity",
    actual: str = "actual",
    predicted: str = "predicted",
    model: str = "model",
    month: str = "month_start",
) -> dict[str, pl.DataFrame]:
    """Evaluate a backtest by overall, year, regime, size and entity.

    ``results`` needs ``horizon``, ``model``, ``actual`` and ``predicted`` and a month column.
    Pass ``peaks`` (entity -> past 90th percentile) to break results down by epidemic regime.
    """
    data = results.rename(
        {
            entity: "_entity",
            actual: "_actual",
            predicted: "_predicted",
            model: "_model",
            month: "_month",
        }
    )
    if peaks is not None:
        data = add_peak(data, peaks, entity="_entity", actual="_actual")
    data = add_size(data, entity="_entity", actual="_actual")
    data = data.with_columns(pl.col("_month").dt.year().alias("year"))
    common: dict[str, Any] = {
        "entity": "_entity",
        "actual": "_actual",
        "predicted": "_predicted",
        "model": "_model",
    }
    outputs: dict[str, pl.DataFrame] = {
        "overall": summarize(data, ["horizon", "_model"], **common),
        "year": summarize(data, ["horizon", "year", "_model"], **common),
        "size": summarize(data, ["horizon", "size", "_model"], **common),
        "entity": summarize(data, ["horizon", "_entity", "_model"], **common),
    }
    if "peak" in data.columns:
        outputs["regime"] = summarize(data, ["horizon", "peak", "_model"], **common)
        outputs["peaks"] = summarize(data.filter(pl.col("peak")), ["horizon", "_model"], **common)
    return outputs
