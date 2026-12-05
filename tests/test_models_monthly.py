"""Poisson and LightGBM monthly models (task T10): leakage-free features and backtest."""

from __future__ import annotations

import importlib.util
import math
from datetime import date

import pytest

from dengue_pipeline import models_monthly as mm

HAS_ML = all(importlib.util.find_spec(m) for m in ("lightgbm", "sklearn", "numpy"))


def _months(n: int) -> tuple[date, ...]:
    return tuple(date(2016 + i // 12, i % 12 + 1, 1) for i in range(n))


def _panel(n: int = 48, code: str = "76001", scale: float = 1.0) -> mm.Panel:
    values = tuple(scale * (10 + 5 * math.sin(2 * math.pi * i / 12) + i % 3) for i in range(n))
    climate = {
        "precipitation_mm": tuple(100.0 + i for i in range(n)),
        "mean_temperature_c": tuple(25.0 for _ in range(n)),
        "relative_humidity_pct": tuple(80.0 for _ in range(n)),
    }
    return mm.Panel(code, _months(n), values, climate, tuple(100000.0 for _ in range(n)))


def test_features_never_read_after_the_origin() -> None:
    """Changing every value after the origin must not change the feature row."""
    panel = _panel()
    origin, target = 30, 33
    base = mm.feature_row(panel, target, origin)
    poisoned_target = panel.target[: origin + 1] + tuple(1e9 for _ in panel.target[origin + 1 :])
    poisoned_climate = {
        k: v[: origin + 1] + tuple(1e9 for _ in v[origin + 1 :]) for k, v in panel.climate.items()
    }
    poisoned = mm.Panel(
        panel.municipality_code, panel.months, poisoned_target, poisoned_climate, panel.population
    )
    assert mm.feature_row(poisoned, target, origin) == base


def test_features_use_the_target_calendar_month() -> None:
    panel = _panel()
    row = mm.feature_row(panel, 33, 30)  # index 33 = October 2018
    assert row["month_sin"] == pytest.approx(math.sin(2 * math.pi * 10 / 12))
    assert row["log_last_year"] == pytest.approx(math.log1p(panel.target[21]))


def test_feature_row_requires_a_past_origin() -> None:
    with pytest.raises(ValueError, match="origin"):
        mm.feature_row(_panel(), 20, 20)


def test_rows_respect_horizon_and_delay() -> None:
    rows = mm.build_rows([_panel()], horizon=2, delay=1)
    gaps = {
        (r["month_start"].year * 12 + r["month_start"].month)
        - (r["origin_month"].year * 12 + r["origin_month"].month)
        for r in rows.iter_rows(named=True)
    }
    assert gaps == {3}


@pytest.mark.skipif(not HAS_ML, reason="needs `uv sync --extra ml`")
def test_backtest_trains_only_on_observed_targets_and_returns_all_models() -> None:
    panels = [_panel(code=str(76001 + i), scale=1 + i) for i in range(4)]
    forecasts, importances = mm.backtest_models(panels, test_start=date(2019, 7, 1), horizons=(1,))
    assert set(forecasts["model"].unique().to_list()) == {
        "poisson",
        "lightgbm",
        "poisson_sin_clima",
        "lightgbm_sin_clima",
    }
    assert forecasts["predicted"].min() >= 0
    # Same rows for every model, as with the T08 baselines.
    assert forecasts.group_by("model").len()["len"].n_unique() == 1
    assert importances["gain_share"].sum() > 0
