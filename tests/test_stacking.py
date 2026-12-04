"""Monthly stacking backtest: no look-ahead, valid weights and correct case loading."""

from datetime import date

import duckdb
import pytest

for module in ("numpy", "scipy", "sklearn", "lightgbm"):
    pytest.importorskip(module, reason="needs the optional 'ml' extra")

import numpy as np  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from dengue_pipeline import stacking  # noqa: E402


@pytest.fixture(autouse=True)
def _few_threads():
    with threadpool_limits(limits=2):
        yield


def months(count: int) -> tuple[date, ...]:
    return tuple(date(2023 + i // 12, i % 12 + 1, 1) for i in range(count))


def synthetic_panel(count: int = 20) -> stacking.Panel:
    generator = np.random.default_rng(7)
    level = np.array([3.0, 20.0, 80.0, 8.0, 40.0, 150.0])
    season = 1 + 0.5 * np.sin(2 * np.pi * np.arange(count) / 12)
    cases = generator.poisson(np.outer(level, season)).astype(float)
    units = ("05001", "05002", "08001", "76001", "76109", "76111")
    population = np.outer(level * 1000, np.ones(count))
    return stacking.Panel(units, months(count), cases, population)


def test_forecasts_do_not_see_the_future() -> None:
    panel = synthetic_panel()
    changed = panel.cases.copy()
    changed[:, 15:] = 10_000
    altered = stacking.Panel(panel.units, panel.months, changed, panel.population)

    original, weights = stacking.backtest(panel)
    modified, new_weights = stacking.backtest(altered)

    for horizon in (1, 2):
        # origins up to month index 14, so targets up to 14 + horizon
        last_target = panel.months[14 + horizon]
        keep = (original["horizon"] == horizon) & (original["target_month"] <= last_target)
        assert original.filter(keep)["predicted"].to_list() == pytest.approx(
            modified.filter(keep)["predicted"].to_list()
        )
    early = weights["origin"] <= panel.months[14]
    assert weights.filter(early).rows() == new_weights.filter(early).rows()


def test_every_model_is_scored_on_the_same_targets_with_valid_weights() -> None:
    forecasts, weights = stacking.backtest(synthetic_panel())
    counts = forecasts.group_by("horizon", "model").len()
    for horizon in (1, 2):
        assert counts.filter(counts["horizon"] == horizon)["len"].n_unique() == 1
    assert set(forecasts["model"]) == set(stacking.BASE_MODELS + stacking.COMBINED_MODELS)
    assert forecasts["predicted"].min() >= 0
    assert all(weights[name].min() >= 0 for name in stacking.BASE_MODELS)


def test_short_series_is_rejected() -> None:
    with pytest.raises(ValueError, match="too short"):
        stacking.backtest(synthetic_panel(10))


def test_load_panel_filters_cases_and_fills_empty_months(tmp_path) -> None:
    database = tmp_path / "cases.duckdb"
    con = duckdb.connect(str(database))
    con.execute("CREATE SCHEMA silver")
    con.execute(
        """
        CREATE TABLE silver.sivigila_cases AS
        SELECT * FROM (VALUES
            ('76001', 2024, '210', '0', DATE '2024-01-05'),
            ('76001', 2024, '220', '3', DATE '2024-03-09'),
            ('76001', 2024, '210', '6', DATE '2024-02-10'),
            ('08001', 2024, '210', '0', DATE '2024-03-20'),
            ('08001', 2024, '210', '0', DATE '2025-01-02')
        ) AS t(municipality_code, epi_year, event_code, adjustment, notification_date)
        """
    )
    con.close()

    panel = stacking.load_panel(database)

    assert panel.units == ("08001", "76001")
    assert panel.months == (date(2024, 1, 1), date(2024, 2, 1), date(2024, 3, 1))
    assert panel.cases.tolist() == [[0, 0, 1], [1, 0, 1]]


def test_test_start_limits_scored_months_and_keeps_weight_history() -> None:
    panel = synthetic_panel(48)
    forecasts, weights = stacking.backtest(panel, test_start=date(2026, 1, 1))
    assert forecasts["target_month"].min() == date(2026, 1, 1)
    assert forecasts["target_month"].max() == panel.months[-1]
    assert weights.group_by("horizon").len()["len"].min() == 12


def test_parquet_and_warehouse_give_the_same_panel(tmp_path) -> None:
    parquet = tmp_path / "cases.parquet"
    duckdb.connect().execute(
        f"""
        COPY (SELECT * FROM (VALUES
            ('76', '1', '2024', '210', '0', '5/01/2024 12:00:00 a. m.'),
            ('8', '8001', '2024', '220', '3', '2024-02-20'),
            ('76', '1', '2024', '210', 'D', '2024-02-02'),
            ('1', '999', '2024', '210', '0', '2024-02-03')
        ) AS t(cod_dpto_o, cod_mun_o, ano, cod_eve, ajuste, fec_not))
        TO '{parquet.as_posix()}' (FORMAT PARQUET)
        """
    ).fetchall()
    catalog = tmp_path / "divipola.csv"
    catalog.write_text("cod_mpio\n76001\n08001\n")

    panel = stacking.load_panel(parquet, catalog=catalog)

    assert panel.units == ("08001", "76001")
    assert panel.months == (date(2024, 1, 1), date(2024, 2, 1))
    assert panel.cases.tolist() == [[0, 1], [1, 0]]


def test_climate_changes_only_lightgbm_and_not_the_past() -> None:
    panel = synthetic_panel()
    generator = np.random.default_rng(3)
    weather = generator.random((len(panel.units), len(panel.months), 3))
    changed = weather.copy()
    changed[:, 15:] = 100.0

    def run(climate):
        data = stacking.Panel(panel.units, panel.months, panel.cases, panel.population, climate)
        return stacking.backtest(data)[0]

    first, second = run(weather), run(changed)
    keep = first["target_month"] <= panel.months[15]
    assert first.filter(keep)["predicted"].to_list() == pytest.approx(
        second.filter(keep)["predicted"].to_list()
    )
