"""Baseline forecasts of weekly dengue cases and their backtest.

Any model must beat these baselines to be worth showing. A forecaster only receives the
weeks already published at the forecast origin, so it cannot see the future.

Run after the pipeline: ``uv run python -m dengue_pipeline.forecast``.

Limitation: SIVIGILA microdata are consolidated. In real time the latest weeks are
incomplete, so these errors are optimistic. ``--delay`` hides the most recent weeks.
"""

from __future__ import annotations

import argparse
import itertools
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb
import polars as pl

from dengue_pipeline.config import Paths

Forecaster = Callable[[Sequence[float]], float]


def persistence(history: Sequence[float]) -> float:
    """Repeat the last published week.

    >>> persistence([3.0, 5.0])
    5.0
    """
    return history[-1]


def moving_average(history: Sequence[float]) -> float:
    """Average the last four published weeks (fewer if the series is shorter).

    >>> moving_average([100.0, 2.0, 4.0, 6.0, 8.0])
    5.0
    """
    window = history[-4:]
    return sum(window) / len(window)


BASELINES: Mapping[str, Forecaster] = {
    "persistence": persistence,
    "moving_average_4": moving_average,
}


@dataclass(frozen=True)
class Week:
    start: date
    epi_year: int
    cases: float


def _check_continuous(entity: str, weeks: Sequence[Week]) -> None:
    for previous, current in itertools.pairwise(weeks):
        if current.start - previous.start != timedelta(days=7):
            raise ValueError(
                f"{entity}: missing week between {previous.start} and {current.start}."
            )


def backtest(
    series: Mapping[str, Sequence[Week]],
    *,
    test_year: int,
    horizons: Sequence[int] = (1, 2, 3, 4),
    delay: int = 0,
    models: Mapping[str, Forecaster] = BASELINES,
) -> pl.DataFrame:
    """Forecast every week of ``test_year`` from ``horizon`` weeks earlier.

    ``delay`` is the number of most recent weeks not yet published at the origin.
    """
    if delay < 0 or any(h < 1 for h in horizons):
        raise ValueError("'delay' must be >= 0 and every horizon >= 1.")
    rows: list[dict[str, object]] = []
    for entity, weeks in series.items():
        _check_continuous(entity, weeks)
        values = [w.cases for w in weeks]
        for target, week in enumerate(weeks):
            if week.epi_year != test_year:
                continue
            for horizon in horizons:
                published = target - horizon - delay + 1
                if published < 1:
                    continue
                for name, model in models.items():
                    rows.append(
                        {
                            "territorial_entity": entity,
                            "week_start": week.start,
                            "horizon": horizon,
                            "model": name,
                            "actual": week.cases,
                            "predicted": model(values[:published]),
                        }
                    )
    if not rows:
        raise ValueError(f"No weeks to evaluate in {test_year}.")
    return pl.DataFrame(rows)


def mean_absolute_error(results: pl.DataFrame, by: Sequence[str]) -> pl.DataFrame:
    """Mean absolute error in cases, grouped by the given columns."""
    return (
        results.group_by(list(by))
        .agg(
            (pl.col("predicted") - pl.col("actual")).abs().mean().alias("mae"),
            pl.col("actual").mean().alias("mean_actual"),
            pl.len().alias("forecasts"),
        )
        .sort(list(by))
    )


def load_series(database: Path) -> dict[str, list[Week]]:
    """Read closed-year weekly cases per entity from the gold table."""
    con = duckdb.connect(str(database), read_only=True)
    try:
        records = con.execute(
            """
            SELECT territorial_entity, week_start, epi_year, sivigila_cases
            FROM gold.weekly_dengue_signal
            WHERE sivigila_cases IS NOT NULL
            ORDER BY territorial_entity, week_start
            """
        ).fetchall()
    finally:
        con.close()
    series: dict[str, list[Week]] = {}
    for entity, start, year, cases in records:
        series.setdefault(entity, []).append(Week(start, year, float(cases)))
    return series


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backtest baseline dengue forecasts.")
    parser.add_argument("--db", type=Path, help="DuckDB database built by the pipeline.")
    parser.add_argument("--test-year", type=int, default=2025)
    parser.add_argument("--delay", type=int, default=0, help="Unpublished recent weeks.")
    args = parser.parse_args(argv)

    database = args.db or Paths.from_root().database
    if not database.is_file():
        parser.error(f"No existe {database}. Ejecuta antes: uv run dengue-pipeline run")
    results = backtest(load_series(database), test_year=args.test_year, delay=args.delay)
    print(f"Error absoluto medio (casos por semana), {args.test_year}, rezago {args.delay}")
    with pl.Config(tbl_rows=100, float_precision=1):
        print(mean_absolute_error(results, ["horizon", "model"]))
        print(mean_absolute_error(results, ["territorial_entity", "model"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
