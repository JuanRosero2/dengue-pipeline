"""Baseline forecasts: no leakage, publication delay and hand-checked errors."""

from datetime import date, timedelta

import pytest

from dengue_pipeline.forecast import Week, backtest, mean_absolute_error, persistence


def _series(values: list[float]) -> dict[str, list[Week]]:
    start = date(2024, 12, 29)
    return {"X": [Week(start + timedelta(weeks=i), 2025, v) for i, v in enumerate(values)]}


def test_persistence_errors_match_hand_calculation() -> None:
    results = backtest(
        _series([10, 12, 15, 11]),
        test_year=2025,
        horizons=(1,),
        models={"p": persistence},
    )
    assert results["predicted"].to_list() == [10, 12, 15]
    assert mean_absolute_error(results, ["model"])["mae"].item() == pytest.approx(3.0)


def test_future_values_do_not_change_earlier_forecasts() -> None:
    base = backtest(_series([1, 2, 3, 4, 5, 6]), test_year=2025, horizons=(2,))
    changed = backtest(_series([1, 2, 3, 4, 999, 999]), test_year=2025, horizons=(2,))
    # The first four targets only use the first four values.
    assert base["predicted"][:8].to_list() == changed["predicted"][:8].to_list()


def test_delay_hides_recent_weeks() -> None:
    results = backtest(
        _series([10, 20, 30, 40]),
        test_year=2025,
        horizons=(1,),
        delay=1,
        models={"p": persistence},
    )
    assert results["actual"].to_list() == [30, 40]
    assert results["predicted"].to_list() == [10, 20]


def test_missing_week_is_rejected() -> None:
    weeks = _series([1, 2, 3])["X"]
    with pytest.raises(ValueError, match="missing week"):
        backtest({"X": [weeks[0], weeks[2]]}, test_year=2025)


@pytest.mark.parametrize(("delay", "horizon"), [(-1, 1), (0, 0)])
def test_invalid_arguments_are_rejected(delay: int, horizon: int) -> None:
    with pytest.raises(ValueError, match="must be"):
        backtest(_series([1, 2, 3]), test_year=2025, delay=delay, horizons=(horizon,))
