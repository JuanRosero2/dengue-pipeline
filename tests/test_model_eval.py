"""Evaluation harness: metrics, peak regime, size buckets and interval coverage."""

from __future__ import annotations

from datetime import date

import polars as pl

from dengue_pipeline import model_eval


def _rows() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "entity": ["A", "A", "A", "A", "B", "B", "B", "B"],
            "month_start": [date(2024, 1, 1)] * 4 + [date(2024, 1, 1)] * 4,
            "horizon": [1] * 8,
            "model": ["persistencia", "m1", "persistencia", "m1"] * 2,
            "actual": [10, 10, 20, 20, 100, 100, 400, 400],
            "predicted": [10, 12, 20, 18, 100, 90, 400, 500],
        }
    )


def test_summarize_mae_wape_and_mase() -> None:
    table = model_eval.summarize(_rows(), ["horizon", "model"]).sort("model")
    m1 = table.filter(pl.col("model") == "m1").row(0, named=True)
    assert m1["mae"] == 28.5  # (2 + 2 + 10 + 100) over 4
    assert m1["forecasts"] == 4
    assert abs(m1["bias"] - 90 / 530) < 1e-9  # (2 - 2 - 10 + 100) / 530
    # persistence MAE is 0 on these rows -> MASE is a division by zero.
    assert m1["mase"] is None or m1["mase"] == float("inf")


def test_summarize_wape_uses_group_actual_sum() -> None:
    rows = _rows().with_columns(
        pl.when(pl.col("model") == "m1")
        .then(pl.col("predicted") + 5)
        .otherwise(pl.col("predicted"))
        .alias("predicted")
    )
    table = model_eval.summarize(rows, ["horizon", "model"])
    m1 = table.filter(pl.col("model") == "m1").row(0, named=True)
    assert abs(m1["wape"] - 120 / 530) < 1e-9  # (7 + 3 + 5 + 105) over 530 actual cases


def test_add_peak_uses_precomputed_threshold() -> None:
    rows = model_eval.add_peak(_rows(), {"A": 15.0, "B": 300.0})
    peaks = rows.filter(pl.col("peak")).select("entity", "actual").unique()
    assert peaks.sort("entity").rows() == [("A", 20), ("B", 400)]


def test_add_size_buckets_by_mean_actual() -> None:
    rows = model_eval.add_size(_rows())
    sizes = dict(rows.select("entity", "size").unique().iter_rows())
    # A mean is 15 (pequeno), B mean is 250 (grande).
    assert sizes == {"A": "pequeno", "B": "grande"}


def test_interval_coverage() -> None:
    rows = _rows().with_columns(pl.lit(0.5).alias("low_ratio"), pl.lit(2.0).alias("high_ratio"))
    table = model_eval.interval_coverage(rows, ["model"]).sort("model")
    assert dict(table.select("model", "coverage").iter_rows()) == {"m1": 1.0, "persistencia": 1.0}


def test_calibration_bands_bracket_the_ratios() -> None:
    bands = model_eval.calibration_bands(_rows(), ["horizon"], level=0.8).row(0, named=True)
    assert bands["forecasts"] == 8
    assert bands["low_ratio"] <= bands["high_ratio"]


def test_alert_metrics_perfect_alerts() -> None:
    table = model_eval.alert_metrics(
        _rows().filter(pl.col("model") == "m1"), {"A": 15.0, "B": 300.0}
    ).row(0, named=True)
    assert table["true_positives"] == 2
    assert table["false_positives"] == 0
    assert table["precision"] == 1.0
    assert table["recall"] == 1.0
    assert table["f1"] == 1.0


def test_evaluate_all_has_expected_breakdowns() -> None:
    outputs = model_eval.evaluate_all(_rows(), peaks={"A": 15.0, "B": 300.0})
    assert {"overall", "year", "size", "entity", "regime", "peaks"}.issubset(outputs)
    assert outputs["peaks"]["forecasts"].sum() > 0
    assert set(outputs["entity"].columns) >= {"horizon", "_entity", "_model", "mae", "wape"}
