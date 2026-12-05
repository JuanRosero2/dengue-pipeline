"""Department and district forecasts from the 2026 bulletins (decision B)."""

from __future__ import annotations

import math
from datetime import date

import duckdb
import polars as pl
import pytest

from dengue_pipeline import forecast_entities as fe
from dengue_pipeline.models_monthly import CLIMATE_VARIABLES, Panel


def test_month_arithmetic() -> None:
    assert fe.add_months(date(2026, 11, 1), 2) == date(2027, 1, 1)
    assert fe.month_range(date(2026, 11, 1), date(2027, 2, 1))[-1] == date(2027, 2, 1)


def test_districts_are_their_own_entity() -> None:
    districts = {"76001", "76109"}
    assert fe.entity_of("76001", districts) == "76001"
    assert fe.entity_of("76520", districts) == "76"  # Palmira belongs to Valle without Cali


def test_bulletin_periods_become_calendar_months() -> None:
    con = duckdb.connect()
    con.execute("CREATE SCHEMA gold")
    con.execute(
        """
        CREATE TABLE gold.bulletin_2026_entities AS SELECT * FROM (VALUES
            ('76', 4, DATE '2026-01-31', 'departamento', 140, NULL),
            ('76', 9, DATE '2026-02-28', 'departamento', 290, 150),
            ('76', 13, DATE '2026-03-28', 'departamento', 280, -10),
            (NULL, 4, DATE '2026-01-31', 'total', 999, NULL)
        ) AS t (entity_code, file_week, cutoff_date, entity_type, cumulative_cases,
                cases_since_previous_cutoff)
        """
    )
    months = {m: v for _, m, v in fe.load_bulletin_months(con).iter_rows()}
    assert months[date(2026, 1, 1)] == pytest.approx(140 * 31 / 28)  # weeks 1-4
    assert months[date(2026, 2, 1)] == pytest.approx(150 * 28 / 35)  # a 5-week period
    assert months[date(2026, 3, 1)] == 0  # a correction is never a negative month
    assert len(months) == 3  # the national total is not an entity


def test_status_needs_both_evaluations_and_a_moderate_error() -> None:
    def table(rows: list[tuple[int, str, float]]) -> pl.DataFrame:
        return pl.DataFrame(rows, schema=["horizon", "model", "wape"], orient="row")

    a = table([(1, "poisson", 0.2), (1, "lightgbm", 0.3), (1, "persistencia", 0.25),
               (2, "poisson", 0.6), (2, "lightgbm", 0.7), (2, "persistencia", 0.8),
               (3, "poisson", 0.3), (3, "lightgbm", 0.4), (3, "persistencia", 0.35)])  # fmt: skip
    b = table([(1, "poisson", 0.3), (1, "persistencia", 0.4),
               (2, "poisson", 0.5), (2, "persistencia", 0.6),
               (3, "poisson", 0.5), (3, "persistencia", 0.4)])  # fmt: skip
    chosen = fe.choose(a, b)
    assert chosen[1]["status"] == "disponible"
    assert chosen[2]["status"] == "con advertencia"  # beats the baseline, but errs 60 %
    assert chosen[3]["status"] == "con advertencia"  # loses to persistence in 2026


def _panel(code: str, values: list[float]) -> Panel:
    months = fe.month_range(date(2016, 1, 1), fe.add_months(date(2016, 1, 1), len(values) - 1))
    return Panel(
        municipality_code=code,
        months=tuple(months),
        target=tuple(values),
        climate={v: (None,) * len(values) for v in CLIMATE_VARIABLES},
        population=(1e5,) * len(values),
    )


def test_future_months_never_change_a_forecast() -> None:
    pytest.importorskip("sklearn", reason="needs the optional 'ml' extra")
    pytest.importorskip("lightgbm", reason="needs the optional 'ml' extra")
    base = [50 + 30 * math.sin(i / 2) + i for i in range(40)]
    panels = [_panel(c, [v * k for v in base]) for c, k in (("05", 1.0), ("08", 2.0), ("76", 0.5))]
    target = panels[0].months[36]
    changed = [
        _panel(p.municipality_code, [*p.target[:37], *(v * 10 for v in p.target[37:])])
        for p in panels
    ]
    first = fe.backtest(panels, target, target, horizons=(1, 2))
    second = fe.backtest(changed, target, target, horizons=(1, 2))
    assert first.height > 0
    assert first.sort("entity", "horizon", "model").equals(
        second.sort("entity", "horizon", "model")
    )
