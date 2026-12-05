"""Monthly baseline forecasts and their rolling-origin backtest (task T08).

Every model in T09-T11 must beat these baselines on the same months, municipalities and
horizons. A forecaster only receives the months published before its origin.

Run after the pipeline::

    uv run python -m dengue_pipeline.forecast_monthly

Targets: ``total_cases`` and ``hospitalized_cases`` from ``gold.municipality_monthly_cases``
(symptom-onset month), for the priority municipalities that have climate data (T04), so
that models with climate can be compared on exactly the same series.

Limitation: the microdata are consolidated. In real time the last month is incomplete
(notifications arrive up to three months late), so these errors are optimistic. ``delay``
hides the most recent months to simulate that.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import polars as pl

from dengue_pipeline.config import Paths

#: A forecaster receives the published history and the month index of the target
#: (0 = January) and returns the expected value.
Forecaster = Callable[[Sequence[float], int, int], float]

TARGETS = ("total_cases", "hospitalized_cases")


def persistence(history: Sequence[float], _months_ahead: int, _target_month: int) -> float:
    """Repeat the last published month.

    >>> persistence([3.0, 5.0], 2, 0)
    5.0
    """
    return history[-1]


def moving_average_3(history: Sequence[float], _months_ahead: int, _target_month: int) -> float:
    """Average of the last three published months.

    >>> moving_average_3([100.0, 2.0, 4.0, 6.0], 1, 0)
    4.0
    """
    window = history[-3:]
    return sum(window) / len(window)


def seasonal_naive(history: Sequence[float], months_ahead: int, _target_month: int) -> float:
    """Same calendar month one year before the target (falls back to persistence).

    ``history[-1]`` is ``months_ahead`` months before the target, so the value 12 months
    before the target sits at ``-(12 - months_ahead + 1)``.

    >>> seasonal_naive([float(i) for i in range(24)], 1, 0)
    12.0
    """
    lag = 12 - months_ahead + 1
    return history[-lag] if len(history) >= lag else history[-1]


def seasonal_mean(history: Sequence[float], months_ahead: int, _target_month: int) -> float:
    """Mean of the same calendar month in every previous year available.

    >>> seasonal_mean([float(i) for i in range(36)], 1, 0)  # months 24, 12 and 0
    12.0
    """
    lag = 12 - months_ahead + 1
    values = [history[-k] for k in range(lag, len(history) + 1, 12)]
    return sum(values) / len(values) if values else history[-1]


BASELINES: Mapping[str, Forecaster] = {
    "persistencia": persistence,
    "promedio_movil_3": moving_average_3,
    "estacional_ingenuo": seasonal_naive,
    "promedio_estacional": seasonal_mean,
}


@dataclass(frozen=True)
class Series:
    municipality_code: str
    months: tuple[date, ...]
    values: tuple[float, ...]


def _check_continuous(series: Series) -> None:
    for previous, current in zip(series.months, series.months[1:], strict=False):
        expected = date(previous.year + previous.month // 12, previous.month % 12 + 1, 1)
        if current != expected:
            raise ValueError(f"{series.municipality_code}: gap between {previous} and {current}.")


def backtest(
    series: Sequence[Series],
    *,
    test_start: date,
    horizons: Sequence[int] = (1, 2, 3),
    delay: int = 0,
    models: Mapping[str, Forecaster] = BASELINES,
    min_history: int = 24,
) -> pl.DataFrame:
    """Forecast every month from ``test_start`` on, from ``horizon`` months earlier.

    The forecast for target month ``t`` at horizon ``h`` only sees months up to
    ``t - h - delay``. Origins without ``min_history`` months are skipped, for every model
    alike, so all models are scored on the same rows.
    """
    if delay < 0 or any(h < 1 for h in horizons):
        raise ValueError("'delay' must be >= 0 and every horizon >= 1.")
    rows: list[dict[str, object]] = []
    for item in series:
        _check_continuous(item)
        for target, month in enumerate(item.months):
            if month < test_start:
                continue
            for horizon in horizons:
                published = target - horizon - delay + 1
                if published < min_history:
                    continue
                history = item.values[:published]
                for name, model in models.items():
                    predicted = max(model(history, horizon + delay, month.month - 1), 0.0)
                    rows.append(
                        {
                            "municipality_code": item.municipality_code,
                            "month_start": month,
                            "horizon": horizon,
                            "model": name,
                            "actual": item.values[target],
                            "predicted": predicted,
                        }
                    )
    if not rows:
        raise ValueError(f"No months to evaluate from {test_start}.")
    return pl.DataFrame(rows)


def flag_peaks(
    results: pl.DataFrame, series: Sequence[Series], *, test_start: date, quantile: float = 0.9
) -> pl.DataFrame:
    """Mark target months above each municipality's pre-test ``quantile`` as peaks.

    The threshold uses only months before ``test_start``, so it leaks nothing.
    """
    thresholds = []
    for item in series:
        before = sorted(v for m, v in zip(item.months, item.values, strict=True) if m < test_start)
        if before:
            index = min(math.ceil(quantile * len(before)) - 1, len(before) - 1)
            thresholds.append({"municipality_code": item.municipality_code, "peak": before[index]})
    table = pl.DataFrame(thresholds)
    return (
        results.join(table, on="municipality_code", how="left")
        .with_columns(
            regime=pl.when(pl.col("actual") > pl.col("peak"))
            .then(pl.lit("pico"))
            .otherwise(pl.lit("normal"))
        )
        .drop("peak")
    )


def metrics(results: pl.DataFrame, by: Sequence[str]) -> pl.DataFrame:
    """MAE, RMSE and WAPE (sum of absolute errors over sum of actuals) by group."""
    error = pl.col("predicted") - pl.col("actual")
    return (
        results.group_by(list(by))
        .agg(
            error.abs().mean().alias("mae"),
            (error**2).mean().sqrt().alias("rmse"),
            (error.abs().sum() / pl.col("actual").sum()).alias("wape"),
            pl.col("actual").mean().alias("mean_actual"),
            pl.len().alias("forecasts"),
        )
        .with_columns(
            pl.when(pl.col("mean_actual") > 0).then(pl.col("wape")).otherwise(None).alias("wape")
        )
        .sort(list(by))
    )


def load_series(database: Path, target: str) -> list[Series]:
    """Monthly series of the priority municipalities (those with climate data)."""
    if target not in TARGETS:
        raise ValueError(f"Unknown target {target!r}; use one of {TARGETS}.")
    con = duckdb.connect(str(database), read_only=True)
    try:
        records = con.execute(
            f"""
            SELECT c.municipality_code, c.month_start, c.{target}
            FROM gold.municipality_monthly_cases AS c
            SEMI JOIN silver.climate_priority_municipalities AS p USING (municipality_code)
            ORDER BY c.municipality_code, c.month_start
            """
        ).fetchall()
    finally:
        con.close()
    grouped: dict[str, list[tuple[date, float]]] = {}
    for code, month, value in records:
        grouped.setdefault(code, []).append((month, float(value)))
    return [
        Series(code, tuple(m for m, _ in rows), tuple(v for _, v in rows))
        for code, rows in grouped.items()
    ]


def run(database: Path, output: Path, *, test_start: date, delay: int) -> pl.DataFrame:
    """Backtest every baseline on both targets and write the forecast rows."""
    frames = []
    for target in TARGETS:
        series = load_series(database, target)
        results = backtest(series, test_start=test_start, delay=delay)
        results = flag_peaks(results, series, test_start=test_start)
        frames.append(results.with_columns(pl.lit(target).alias("target")))
    combined = pl.concat(frames).sort("target", "model", "municipality_code", "month_start")
    output.parent.mkdir(parents=True, exist_ok=True)
    combined.write_parquet(output)
    return combined


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backtest monthly baseline forecasts (T08).")
    parser.add_argument("--db", type=Path, help="DuckDB database built by the pipeline.")
    parser.add_argument("--test-start", type=date.fromisoformat, default=date(2024, 1, 1))
    parser.add_argument("--delay", type=int, default=0, help="Unpublished recent months.")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    paths = Paths.from_root()
    database = args.db or paths.database
    if not database.is_file():
        parser.error(f"No existe {database}. Ejecuta antes: uv run dengue-pipeline run")
    output = paths.gold / "forecasts" / f"baselines_monthly_delay{args.delay}.parquet"
    results = run(database, output, test_start=args.test_start, delay=args.delay)
    with pl.Config(tbl_rows=60, float_precision=2, tbl_cols=10):
        print(f"Líneas base mensuales desde {args.test_start}, rezago {args.delay} meses")
        print(metrics(results, ["target", "horizon", "model"]))
        print(metrics(results, ["target", "regime", "model"]).filter(pl.col("forecasts") > 0))
        yearly = results.with_columns(pl.col("month_start").dt.year().alias("year"))
        print(metrics(yearly.filter(pl.col("horizon") == 1), ["target", "year", "model"]))
    print(f"Pronósticos guardados en {output.relative_to(paths.root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
