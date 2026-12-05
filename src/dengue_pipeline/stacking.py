"""Monthly dengue forecasts per municipality: baselines, Poisson, LightGBM and stacking.

Every prediction uses only months up to its forecast origin. The stacking model learns its
weights from earlier out-of-time predictions whose target month had already happened at that
origin, never from a random split.

Run on the national SIVIGILA Parquet (``prepare-sivigila`` output) or on the pilot
warehouse (needs the ``ml`` extra)::

    uv sync --extra ml
    uv run python -m dengue_pipeline.stacking \
        --cases datasets/sivigila/sivigila_dengue_nacional.parquet --test-start 2022-01

Limitations: cases are grouped by notification month, and SIVIGILA files are consolidated,
so late notifications make real-time errors worse than these. No climate inputs yet.
"""

from __future__ import annotations

import argparse
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import polars as pl
from lightgbm import LGBMRegressor
from scipy.optimize import nnls
from sklearn.linear_model import PoissonRegressor
from threadpoolctl import threadpool_limits

from dengue_pipeline import transform
from dengue_pipeline.config import Paths

Array = Any  # numpy arrays; numpy only ships with the optional ``ml`` extra

BASE_MODELS = ("persistence", "seasonal", "poisson", "lightgbm")
COMBINED_MODELS = ("mean", "stacking")
FIRST_ORIGIN = 2  # index of the third month: three lags are needed
SEASONS = 5  # years of the same calendar month used by the seasonal median
CLIMATE_COLUMNS = ("precipitation_mm", "mean_temperature_c", "relative_humidity_pct")


@dataclass(frozen=True)
class Panel:
    """Monthly cases, one row per municipality and one column per consecutive month.

    ``units`` are DANE codes (their first two digits are the department). ``population``
    has the same shape as ``cases`` or is None. ``climate`` is None or has shape
    (units, months, ``CLIMATE_COLUMNS``), with NaN where there is no data.
    """

    units: tuple[str, ...]
    months: tuple[date, ...]
    cases: Array
    population: Array = None
    climate: Array = None


_COUNT_SQL = """
WITH years AS (
    SELECT min(epi_year) AS first_year, max(epi_year) AS last_year FROM {table}
)
SELECT c.municipality_code,
       date_trunc('month', c.notification_date)::DATE AS month,
       count(*) AS cases
FROM {table} AS c, years AS y
WHERE c.event_code IN ('210', '220')
  AND c.adjustment NOT IN ('6', 'D')
  AND year(c.notification_date) BETWEEN y.first_year AND y.last_year
GROUP BY ALL
ORDER BY ALL
"""


def _monthly_records(source: Path, sql_directory: Path) -> list[tuple[str, date, int]]:
    """Monthly counts from a warehouse or straight from a SIVIGILA Parquet file."""
    if source.suffix.lower() != ".parquet":
        con = duckdb.connect(str(source), read_only=True)
        try:
            return con.execute(_COUNT_SQL.format(table="silver.sivigila_cases")).fetchall()
        finally:
            con.close()
    con = duckdb.connect()
    try:
        transform.register_macros(con, sql_directory)
        # Same typing rules as sql/silver/02_sivigila.sql, only for the columns used here.
        path = source.as_posix().replace("'", "''")
        con.execute(
            f"""
            CREATE TEMP TABLE cases AS
            SELECT municipality_code(cod_dpto_o, cod_mun_o) AS municipality_code,
                   cast(ano AS INTEGER) AS epi_year,
                   clean_code(cod_eve) AS event_code,
                   upper(clean_code(coalesce(ajuste, '0'))) AS adjustment,
                   parse_date_text(fec_not) AS notification_date
            FROM read_parquet('{path}')
            """
        )
        return con.execute(_COUNT_SQL.format(table="cases")).fetchall()
    finally:
        con.close()


def load_panel(
    source: Path,
    *,
    catalog: Path | None = None,
    population: Path | None = None,
    climate: Path | None = None,
    sql_directory: Path | None = None,
) -> Panel:
    """Count notified cases (events 210 and 220) per municipality and month.

    ``source`` is a pipeline warehouse or a SIVIGILA Parquet file. Only complete calendar
    years covered by the files are kept, and a municipality without notifications in a
    covered month had zero notified cases. With ``catalog`` (DIVIPOLA CSV), codes that are
    not real municipalities (unknown or foreign occurrence) are dropped. ``population`` is
    the ``gold.municipality_population`` Parquet.
    """
    records = _monthly_records(source, sql_directory or Paths.from_root().sql)
    if catalog is not None:
        known = set(pl.read_csv(catalog, infer_schema=False)["cod_mpio"])
        records = [r for r in records if r[0] in known]
    if not records:
        raise ValueError("No SIVIGILA cases to model.")
    units = tuple(sorted({unit for unit, _, _ in records}))
    first = min(month for _, month, _ in records)
    last = max(month for _, month, _ in records)
    count = (last.year - first.year) * 12 + last.month - first.month + 1
    months = tuple(
        date(first.year + (first.month - 1 + i) // 12, (first.month - 1 + i) % 12 + 1, 1)
        for i in range(count)
    )
    rows = {unit: i for i, unit in enumerate(units)}
    columns = {month: i for i, month in enumerate(months)}
    cases = np.zeros((len(units), len(months)))
    for unit, month, total in records:
        cases[rows[unit], columns[month]] = total
    inhabitants = None if population is None else _population(population, units, months)
    weather = None if climate is None else _climate(climate, units, months)
    return Panel(units, months, cases, inhabitants, weather)


def _climate(path: Path, units: tuple[str, ...], months: tuple[date, ...]) -> Array:
    """Monthly observed climate (gold table); NaN where there is no figure."""
    rows = {unit: i for i, unit in enumerate(units)}
    columns = {month: i for i, month in enumerate(months)}
    values = np.full((len(units), len(months), len(CLIMATE_COLUMNS)), np.nan)
    data = pl.read_parquet(path).select("municipality_code", "month_start", *CLIMATE_COLUMNS)
    for code, month, *figures in data.iter_rows():
        if code in rows and month in columns:
            values[rows[code], columns[month]] = [
                np.nan if v is None else float(v) for v in figures
            ]
    return values


def _population(path: Path, units: tuple[str, ...], months: tuple[date, ...]) -> Array:
    """DANE projection per municipality and month; NaN where there is no figure.

    Years before the series starts use its first year.
    """
    data = pl.read_parquet(path).drop_nulls("population_total")
    figures = {
        (code, year): total
        for code, year, total in data.select(
            "municipality_code", "year", "population_total"
        ).iter_rows()
    }
    first_year = min(year for _, year in figures)
    return np.array(
        [[figures.get((u, max(m.year, first_year)), np.nan) for m in months] for u in units],
        dtype=float,
    )


def persistence(panel: Panel, origin: int, horizon: int) -> Array:
    """Repeat the last observed month."""
    return panel.cases[:, origin].copy()


def seasonal(panel: Panel, origin: int, horizon: int) -> Array:
    """Median of the target calendar month in earlier years, else the last month."""
    earlier = [i for i in range(origin + horizon - 12, -1, -12) if i <= origin][:SEASONS]
    if not earlier:
        return persistence(panel, origin, horizon)
    return np.median(panel.cases[:, earlier], axis=1)


def _department_level(panel: Panel, values: Array) -> Array:
    """Mean of ``values`` over the municipalities of each municipality's department."""
    departments = [unit[:2] for unit in panel.units]
    _, group = np.unique(departments, return_inverse=True)
    totals = np.bincount(group, weights=values)
    return (totals / np.bincount(group))[group]


def features(panel: Panel, origin: int, horizon: int) -> Array:
    """Predictors per municipality, built only from months up to ``origin``."""
    seen = panel.cases[:, : origin + 1]
    target = origin + horizon
    last_year = target - 12
    has_last_year = 0 <= last_year <= origin
    same_month = seen[:, last_year] if has_last_year else seen.mean(axis=1)
    recent = seen[:, -3:].mean(axis=1)
    # Is this municipality above or below the same three months a year earlier?
    year_ago = (
        seen[:, origin - 14 : origin - 11].mean(axis=1) if origin >= 14 else seen.mean(axis=1)
    )
    angle = 2 * math.pi * ((panel.months[origin].month - 1 + horizon) % 12) / 12
    size = len(panel.units)
    columns = [
        np.log1p(seen[:, -1]),
        np.log1p(seen[:, -2]),
        np.log1p(seen[:, -3]),
        np.log1p(recent),
        np.log1p(same_month),
        np.full(size, float(has_last_year)),
        np.log1p(seasonal(panel, origin, horizon)),
        np.log1p(recent) - np.log1p(year_ago),
        np.log1p(seen.mean(axis=1)),
        np.log1p(_department_level(panel, recent)),
        np.full(size, math.sin(angle)),
        np.full(size, math.cos(angle)),
    ]
    if panel.population is not None:
        # DANE publishes projections in advance, so the origin year is known.
        columns.append(np.log10(np.nan_to_num(panel.population[:, origin], nan=1e4)))
    return np.column_stack(columns)


def _training_set(
    panel: Panel,
    origin: int,
    horizon: int,
    build: Callable[[Panel, int, int], Array] = features,
) -> tuple[Array, Array]:
    """Examples whose target month had already been observed at ``origin``."""
    starts = range(FIRST_ORIGIN, origin - horizon + 1)
    x = np.vstack([build(panel, s, horizon) for s in starts])
    y = np.concatenate([panel.cases[:, s + horizon] for s in starts])
    return x, y


def poisson(panel: Panel, origin: int, horizon: int) -> Array:
    """Poisson regression shared by all municipalities."""
    x, y = _training_set(panel, origin, horizon)
    model = PoissonRegressor(alpha=1e-3, max_iter=2000).fit(x, y)
    return model.predict(features(panel, origin, horizon))


def _with_climate(panel: Panel, origin: int, horizon: int) -> Array:
    """``features`` plus the climate observed in the origin month and the two before."""
    base = features(panel, origin, horizon)
    if panel.climate is None:
        return base
    return np.column_stack([base, *(panel.climate[:, origin - lag] for lag in range(3))])


def lightgbm(panel: Panel, origin: int, horizon: int) -> Array:
    """LightGBM (gradient boosting) with a Poisson objective."""
    x, y = _training_set(panel, origin, horizon, _with_climate)
    model = LGBMRegressor(
        objective="poisson",
        n_estimators=200,
        learning_rate=0.03,
        num_leaves=15,
        min_child_samples=20,
        random_state=0,
        deterministic=True,
        force_row_wise=True,
        n_jobs=1,
        verbose=-1,
    ).fit(x, y)
    return np.maximum(model.booster_.predict(_with_climate(panel, origin, horizon)), 0.0)


_FORECASTERS: dict[str, Callable[[Panel, int, int], Array]] = {
    "persistence": persistence,
    "seasonal": seasonal,
    "poisson": poisson,
    "lightgbm": lightgbm,
}


def stacking_weights(predictions: Array, actual: Array) -> Array:
    """Non-negative weight of each base model (least squares on past predictions)."""
    weights, _ = nnls(predictions, actual)
    if not weights.any():
        return np.full(predictions.shape[1], 1 / predictions.shape[1])
    return weights


def backtest(
    panel: Panel,
    *,
    horizons: Sequence[int] = (1, 2),
    first_origin: int = 8,
    warmup: int = 3,
    test_start: date | None = None,
    history_months: int = 24,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Rolling-origin evaluation.

    Base models start forecasting at month index ``first_origin``. Mean and stacking are
    scored once ``warmup`` earlier target months exist to learn the weights. With
    ``test_start`` only targets from that month on are scored, and the weights learn from
    the ``history_months`` origins before it (base models still train on every earlier
    month). Returns the forecasts (all models on the same targets) and the stacking weights
    at each origin.
    """
    if first_origin < FIRST_ORIGIN + max(horizons) + 1 or warmup < 1:
        raise ValueError("'first_origin' is too early or 'warmup' is below 1.")
    forecasts: list[dict[str, object]] = []
    weight_rows: list[dict[str, object]] = []
    for horizon in horizons:
        history: dict[int, Array] = {}  # target month index -> (units, base models)
        start = first_origin
        if test_start is not None:
            before = sum(month < test_start for month in panel.months)
            start = max(first_origin, before - horizon - history_months)
        for origin in range(start, len(panel.months) - horizon):
            target = origin + horizon
            current = np.column_stack(
                [_FORECASTERS[name](panel, origin, horizon) for name in BASE_MODELS]
            )
            known = [t for t in history if t <= origin]
            scored = test_start is None or panel.months[target] >= test_start
            if scored and len(known) >= warmup:
                weights = stacking_weights(
                    np.vstack([history[t] for t in known]),
                    np.concatenate([panel.cases[:, t] for t in known]),
                )
                outputs = {name: current[:, i] for i, name in enumerate(BASE_MODELS)}
                outputs["mean"] = current.mean(axis=1)
                outputs["stacking"] = current @ weights
                for name, values in outputs.items():
                    for u, unit in enumerate(panel.units):
                        forecasts.append(
                            {
                                "municipality_code": unit,
                                "target_month": panel.months[target],
                                "horizon": horizon,
                                "model": name,
                                "actual": float(panel.cases[u, target]),
                                "predicted": float(values[u]),
                            }
                        )
                weight_rows.append(
                    {"horizon": horizon, "origin": panel.months[origin]}
                    | {name: float(weights[i]) for i, name in enumerate(BASE_MODELS)}
                )
            history[target] = current
    if not forecasts:
        raise ValueError("Series too short to evaluate the stacking model.")
    return pl.DataFrame(forecasts), pl.DataFrame(weight_rows)


def summarize(forecasts: pl.DataFrame, by: Sequence[str]) -> pl.DataFrame:
    """Mean absolute error in cases and total predicted over total observed."""
    return (
        forecasts.group_by(list(by))
        .agg(
            (pl.col("predicted") - pl.col("actual")).abs().mean().alias("mae"),
            (pl.col("predicted").sum() / pl.col("actual").sum()).alias("predicted_over_actual"),
            pl.col("actual").mean().alias("mean_actual"),
            pl.len().alias("forecasts"),
        )
        .sort([*by[:-1], "mae"])
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backtest monthly stacking of dengue models.")
    parser.add_argument("--db", type=Path, help="DuckDB database built by the pipeline.")
    parser.add_argument("--cases", type=Path, help="SIVIGILA Parquet (instead of --db).")
    parser.add_argument("--test-start", help="First month to score, as YYYY-MM.")
    parser.add_argument("--out", type=Path, help="CSV file for every forecast.")
    parser.add_argument("--climate", action="store_true", help="Add observed climate to LightGBM.")
    args = parser.parse_args(argv)

    paths = Paths.from_root()
    source = args.cases or args.db or paths.database
    if not source.is_file():
        parser.error(f"No existe {source}. Revisa la ruta o ejecuta: uv run dengue-pipeline run")
    population = paths.root / "data" / "gold" / "municipality_population.parquet"
    panel = load_panel(
        source,
        catalog=paths.divipola_national if paths.divipola_national.is_file() else None,
        population=population if population.is_file() else None,
        climate=paths.root / "data" / "gold" / "municipality_monthly_climate.parquet"
        if args.climate
        else None,
    )
    test_start = date.fromisoformat(f"{args.test_start}-01") if args.test_start else None
    # These matrices are small: many BLAS/OpenMP threads only fight each other.
    with threadpool_limits(limits=2):
        forecasts, weights = backtest(panel, test_start=test_start)
    if args.out:
        forecasts.write_csv(args.out)
    targets = forecasts["target_month"]
    print(
        f"{len(panel.units)} municipios, {panel.months[0]:%Y-%m} a {panel.months[-1]:%Y-%m}. "
        f"Meses evaluados: {str(targets.min())[:7]} a {str(targets.max())[:7]}."
    )
    with pl.Config(tbl_rows=50, float_precision=2):
        print("Error absoluto medio (casos por municipio y mes)")
        print(summarize(forecasts, ["horizon", "model"]))
        print("Por año evaluado (para ver dónde falla cada modelo)")
        by_year = forecasts.with_columns(pl.col("target_month").dt.year().alias("year"))
        print(summarize(by_year, ["horizon", "year", "model"]))
        print("Peso promedio de cada modelo en el stacking")
        print(weights.group_by("horizon").agg(pl.col(list(BASE_MODELS)).mean()).sort("horizon"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
