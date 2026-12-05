"""Operational forecast for January-March 2026 (T11) and its check against bulletins."""

from __future__ import annotations

import importlib.util
import math
from datetime import date

import polars as pl
import pytest

from dengue_pipeline import forecast_2026 as f26
from dengue_pipeline import models_monthly as mm

HAS_ML = all(importlib.util.find_spec(m) for m in ("lightgbm", "sklearn", "numpy"))


def _panel(code: str = "76001", n: int = 120, scale: float = 1.0) -> mm.Panel:
    months = tuple(date(2016 + i // 12, i % 12 + 1, 1) for i in range(n))
    values = tuple(scale * (20 + 10 * math.sin(2 * math.pi * i / 12)) for i in range(n))
    climate = {v: tuple(50.0 + i % 7 for i in range(n)) for v in mm.CLIMATE_VARIABLES}
    return mm.Panel(code, months, values, climate, tuple(1e5 for _ in range(n)))


def test_extension_adds_unknown_future_months() -> None:
    extended = f26.extend(_panel(), f26.FORECAST_MONTHS, {date(2026, 1, 1): 2e5})
    assert extended.months[-3:] == f26.FORECAST_MONTHS
    assert all(math.isnan(v) for v in extended.target[-3:])
    assert extended.population[-3] == 2e5


def test_future_features_ignore_the_unknown_targets() -> None:
    """Features for 2026 only read data up to December 2025."""
    extended = f26.extend(_panel(), f26.FORECAST_MONTHS, {})
    origin = extended.months.index(f26.ORIGIN)
    row = mm.feature_row(extended, origin + 3, origin)
    count_features = [k for k in mm.COUNT_FEATURES if k != "log_population"]
    assert all(row[k] is not None and not math.isnan(row[k]) for k in count_features)


def test_interval_ratios_are_quantiles_of_past_errors() -> None:
    backtest = pl.DataFrame(
        {
            "model": ["poisson"] * 10,
            "target": ["total_cases"] * 10,
            "horizon": [1] * 10,
            "actual": [float(i) for i in range(1, 11)],
            "predicted": [10.0] * 10,
        }
    )
    low, high = f26.interval_ratios(backtest, "total_cases")[1]
    assert low < 0.5 < high
    assert high <= 1.0


def test_month_end_weeks_close_each_forecast_month() -> None:
    """2026 week 4 ends Saturday 31 January, week 8 on 28 February, week 12 on 28 March."""
    assert {
        date(2026, 1, 1): 4,
        date(2026, 2, 1): 8,
        date(2026, 3, 1): 12,
    } == f26.MONTH_END_WEEKS


@pytest.mark.skipif(not HAS_ML, reason="needs `uv sync --extra ml`")
def test_forecast_returns_one_row_per_municipality_and_month() -> None:
    panels = [_panel(str(76001 + i), scale=1 + i) for i in range(3)]
    result = f26.forecast(panels, {})
    assert result.height == 3 * 3
    assert result["horizon"].to_list().count(3) == 3
    assert result["predicted"].min() >= 0
