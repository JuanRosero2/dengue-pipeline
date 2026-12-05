"""Monthly baselines and backtest (task T08)."""

from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from dengue_pipeline import forecast_monthly as fm


def _months(n: int, start: date = date(2020, 1, 1)) -> tuple[date, ...]:
    out = []
    year, month = start.year, start.month
    for _ in range(n):
        out.append(date(year, month, 1))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return tuple(out)


def _series(values: list[float], code: str = "76001") -> fm.Series:
    return fm.Series(code, _months(len(values)), tuple(values))


def test_seasonal_naive_uses_the_same_month_last_year_at_every_horizon() -> None:
    history = [float(i) for i in range(30)]  # target is month 30 + h - 1
    for horizon in (1, 2, 3):
        target = len(history) + horizon - 1
        assert fm.seasonal_naive(history, horizon, 0) == float(target - 12)


def test_backtest_only_sees_months_before_the_origin() -> None:
    """A model that peeks at the future would return the target itself."""
    values = [float(i) for i in range(36)]
    seen: list[int] = []

    def spy(history: list[float], months_ahead: int, _month: int) -> float:
        seen.append(len(history))
        return history[-1]

    results = fm.backtest(
        [_series(values)], test_start=date(2022, 1, 1), horizons=(2,), models={"spy": spy}
    )
    # Target index t at horizon 2 sees t - 1 months (the last one is t - 2); with 24 months
    # of minimum history the first target evaluated is index 25.
    assert results["predicted"].to_list() == [float(t - 2) for t in range(25, 36)]
    assert min(seen) == 24


def test_delay_hides_recent_months() -> None:
    values = [float(i) for i in range(36)]
    results = fm.backtest(
        [_series(values)],
        test_start=date(2022, 12, 1),
        horizons=(1,),
        delay=1,
        models={"p": fm.persistence},
    )
    assert results["predicted"].to_list() == [33.0]  # month 35 predicted from month 33


def test_all_models_are_scored_on_the_same_rows() -> None:
    results = fm.backtest(
        [_series([float(i % 12) for i in range(48)])], test_start=date(2023, 1, 1)
    )
    counts = results.group_by("model").len()["len"].unique().to_list()
    assert len(counts) == 1


def test_negative_forecasts_are_clipped() -> None:
    results = fm.backtest(
        [_series([1.0] * 30)],
        test_start=date(2022, 1, 1),
        horizons=(1,),
        models={"neg": lambda _h, _a, _m: -5.0},
    )
    assert results["predicted"].min() == 0.0


def test_gaps_are_rejected() -> None:
    broken = fm.Series("76001", (date(2020, 1, 1), date(2020, 3, 1)), (1.0, 2.0))
    with pytest.raises(ValueError, match="gap"):
        fm.backtest([broken], test_start=date(2020, 1, 1), min_history=1)


def test_peak_threshold_uses_only_training_months() -> None:
    values = [1.0] * 24 + [100.0] * 12
    series = [_series(values)]
    results = fm.backtest(series, test_start=date(2022, 1, 1), horizons=(1,))
    flagged = fm.flag_peaks(results, series, test_start=date(2022, 1, 1))
    assert set(flagged["regime"].to_list()) == {"pico"}  # threshold is 1.0, not 100


def test_metrics_wape_is_total_error_over_total_actual() -> None:
    results = pl.DataFrame({"model": ["m", "m"], "actual": [10.0, 30.0], "predicted": [20.0, 20.0]})
    row = fm.metrics(results, ["model"]).row(0, named=True)
    assert row["mae"] == 10.0
    assert row["wape"] == pytest.approx(0.5)
    assert row["rmse"] == pytest.approx(10.0)
