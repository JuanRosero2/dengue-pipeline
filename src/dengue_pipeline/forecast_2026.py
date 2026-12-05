"""Operational forecast for January-March 2026 and its check against INS bulletins.

The selected model (T11: Poisson regression with climate, see docs/evaluacion_modelos.md)
is trained on every month observed up to December 2025, the last closed year of the
microdata, and forecasts the next three months. Those months already happened: the
official 2026 bulletins (T03) let us check the forecast instead of only presenting it.

Uncertainty: an empirical 80% interval per horizon, from the ratios actual / predicted the
same model produced in the 2024-2025 backtest (T10). It is a calibration of past errors,
not a statistical guarantee.

Comparison limits, stated in every output:

* bulletins count **notifications** (cumulative); the forecast counts **symptom onsets**;
* districts (Cali, Barranquilla, Cartagena, Santa Marta, Buenaventura) are one
  municipality each, so they compare one to one; departments and the country only include
  the priority municipalities in the forecast (63.5% of national cases in 2025).

Run (needs ``uv sync --locked --extra ml``)::

    uv run python -m dengue_pipeline.forecast_2026
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from dengue_pipeline.config import Paths
from dengue_pipeline.models_monthly import (
    CLIMATE_FEATURES,
    COUNT_FEATURES,
    MODELS,
    Panel,
    build_rows,
    feature_row,
    load_panels,
)

ORIGIN = date(2025, 12, 1)
FORECAST_MONTHS = (date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1))
#: Bulletin weeks whose Saturday closes each forecast month (2026: Jan 31, Feb 28, Mar 28).
MONTH_END_WEEKS = {date(2026, 1, 1): 4, date(2026, 2, 1): 8, date(2026, 3, 1): 12}
INTERVAL = (0.1, 0.9)
MODEL = "poisson"


def extend(panel: Panel, months: Sequence[date], population: dict[date, float | None]) -> Panel:
    """Append future months with unknown targets (NaN) so features can be built.

    ``feature_row`` never reads a target after the origin, so the NaN is never used.
    """
    nan = float("nan")
    return Panel(
        municipality_code=panel.municipality_code,
        months=(*panel.months, *months),
        target=(*panel.target, *(nan for _ in months)),
        climate={k: (*v, *(None for _ in months)) for k, v in panel.climate.items()},
        population=(*panel.population, *(population.get(m) for m in months)),
    )


def forecast(
    panels: Sequence[Panel],
    populations: dict[str, dict[date, float | None]],
    *,
    origin: date = ORIGIN,
    months: Sequence[date] = FORECAST_MONTHS,
) -> pl.DataFrame:
    """Train one model per horizon on months up to ``origin`` and forecast ``months``."""
    features = [*COUNT_FEATURES, *CLIMATE_FEATURES]
    out: list[dict[str, Any]] = []
    for horizon, month in enumerate(months, start=1):
        rows = build_rows(panels, horizon, 0).filter(pl.col("month_start") <= origin)
        model = MODELS[MODEL](features)
        model.fit(rows.select(features).to_numpy().astype(float), rows["actual"].to_numpy())
        for panel in panels:
            extended = extend(panel, months, populations.get(panel.municipality_code, {}))
            origin_index = extended.months.index(origin)
            target_index = extended.months.index(month)
            row = feature_row(extended, target_index, origin_index)
            x: Any = pl.DataFrame([row]).select(features).to_numpy().astype(float)
            out.append(
                {
                    "municipality_code": panel.municipality_code,
                    "month_start": month,
                    "horizon": horizon,
                    "predicted": max(float(model.predict(x)[0]), 0.0),
                }
            )
    return pl.DataFrame(out)


def interval_ratios(backtest: pl.DataFrame, target: str) -> dict[int, tuple[float, float]]:
    """Empirical quantiles of actual / predicted by horizon, from the model's backtest."""
    rows = backtest.filter(
        (pl.col("model") == MODEL) & (pl.col("target") == target) & (pl.col("predicted") > 0)
    ).with_columns((pl.col("actual") / pl.col("predicted")).alias("ratio"))
    ratios: dict[int, tuple[float, float]] = {}
    for (h,), group in rows.group_by(["horizon"]):
        low = group["ratio"].quantile(INTERVAL[0])
        high = group["ratio"].quantile(INTERVAL[1])
        if low is not None and high is not None:
            ratios[int(h)] = (float(low), float(high))
    return ratios


def load_populations(database: Path) -> dict[str, dict[date, float | None]]:
    con = duckdb.connect(str(database), read_only=True)
    try:
        rows = con.execute(
            "SELECT municipality_code, year, population_total FROM gold.municipality_population "
            "WHERE year = 2026"
        ).fetchall()
    finally:
        con.close()
    populations: dict[str, dict[date, float | None]] = {}
    for code, _year, population in rows:
        populations[code] = dict.fromkeys(FORECAST_MONTHS, population)
    return populations


def compare_with_bulletins(database: Path, forecasts: pl.DataFrame) -> pl.DataFrame:
    """Monthly bulletin notifications vs forecast, by bulletin entity and nationally."""
    con = duckdb.connect(str(database), read_only=True)
    try:
        con.register("fc", forecasts.filter(pl.col("target") == "total_cases"))
        con.register(
            "cut",
            pl.DataFrame(
                {"month_start": list(MONTH_END_WEEKS), "file_week": list(MONTH_END_WEEKS.values())}
            ),
        )
        comparison: pl.DataFrame = con.sql(
            """
            WITH bulletin AS (
                SELECT c.month_start, coalesce(b.entity_code, b.entity_type) AS entity_key,
                       any_value(b.territorial_entity) AS territorial_entity,
                       any_value(b.entity_type) AS entity_type,
                       cast(sum(b.cumulative_cases) AS INTEGER) AS cumulative
                FROM gold.bulletin_2026_entities AS b
                INNER JOIN cut AS c ON b.file_week = c.file_week
                GROUP BY ALL
            ),
            monthly AS (
                SELECT *, cumulative - coalesce(lag(cumulative) OVER (
                    PARTITION BY entity_key ORDER BY month_start), 0) AS notified
                FROM bulletin
            ),
            districts AS (
                SELECT DISTINCT entity_code FROM gold.bulletin_2026_entities
                WHERE entity_type = 'distrito'
            ),
            fc_entity AS (
                SELECT f.month_start,
                       CASE WHEN f.municipality_code IN (SELECT entity_code FROM districts)
                            THEN f.municipality_code ELSE left(f.municipality_code, 2)
                       END AS entity_key,
                       sum(f.predicted) AS predicted, sum(f.lower) AS lower,
                       sum(f.upper) AS upper, count(*) AS municipalities
                FROM fc AS f GROUP BY ALL
                UNION ALL
                SELECT month_start, 'total', sum(predicted), sum(lower), sum(upper), count(*)
                FROM fc GROUP BY ALL
            )
            SELECT m.month_start, m.territorial_entity, m.entity_type, m.entity_key,
                   m.notified AS bulletin_notified, round(e.predicted, 1) AS forecast,
                   round(e.lower, 1) AS forecast_lower, round(e.upper, 1) AS forecast_upper,
                   e.municipalities AS forecast_municipalities,
                   m.entity_type = 'distrito' AS one_to_one,
                   m.notified BETWEEN e.lower AND e.upper AS within_interval
            FROM monthly AS m
            INNER JOIN fc_entity AS e USING (month_start, entity_key)
            ORDER BY m.month_start, m.entity_type, m.territorial_entity
            """
        ).pl()
        return comparison
    finally:
        con.close()


def run(database: Path, directory: Path) -> tuple[pl.DataFrame, pl.DataFrame]:
    backtest = pl.read_parquet(directory / "models_monthly_delay0.parquet")
    populations = load_populations(database)
    frames = []
    for target in ("total_cases", "hospitalized_cases"):
        panels = load_panels(database, target)
        result = forecast(panels, populations)
        ratios = interval_ratios(backtest, target)
        result = result.with_columns(
            pl.lit(target).alias("target"),
            (
                pl.col("predicted")
                * pl.col("horizon").replace_strict(
                    {h: r[0] for h, r in ratios.items()}, return_dtype=pl.Float64
                )
            ).alias("lower"),
            (
                pl.col("predicted")
                * pl.col("horizon").replace_strict(
                    {h: r[1] for h, r in ratios.items()}, return_dtype=pl.Float64
                )
            ).alias("upper"),
            pl.lit(ORIGIN).alias("data_until"),
            pl.lit("Poisson con clima (T11)").alias("model"),
        )
        frames.append(result)
    forecasts = pl.concat(frames).sort("target", "municipality_code", "month_start")
    directory.mkdir(parents=True, exist_ok=True)
    forecasts.write_parquet(directory / "forecast_2026_q1.parquet")
    comparison = compare_with_bulletins(database, forecasts)
    comparison.write_parquet(directory / "forecast_2026_vs_bulletins.parquet")
    return forecasts, comparison


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Forecast Jan-Mar 2026 and check it (T11).")
    parser.add_argument("--db", type=Path)
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    paths = Paths.from_root()
    database = args.db or paths.database
    forecasts, comparison = run(database, paths.gold / "forecasts")
    with pl.Config(tbl_rows=40, float_precision=1, tbl_cols=12, fmt_str_lengths=24):
        print(
            forecasts.group_by("target", "month_start")
            .agg(pl.col("predicted", "lower", "upper").sum())
            .sort("target", "month_start")
        )
        print(comparison.filter(pl.col("entity_type").is_in(["distrito", "total"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
