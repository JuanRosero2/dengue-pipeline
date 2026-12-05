"""Poisson regression and LightGBM for monthly dengue counts (task T10).

Direct multi-horizon strategy: one model per horizon ``h``. The forecast for target month
``t`` only uses information up to the origin ``o = t - h - delay``: recent counts, rolling
means, the same month in previous years and **lagged** climate. Never the climate of the
target month.

Every model is retrained at every origin on the rows whose target month was already
observed (``t' <= o``), and scored on exactly the rows of the T08 baselines. Hyperparameters
are fixed beforehand (not tuned on the test period). Each model also runs without climate
features, to measure what climate adds.

Run after the pipeline (needs ``uv sync --locked --extra ml``)::

    uv run python -m dengue_pipeline.models_monthly
"""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from dengue_pipeline.config import Paths
from dengue_pipeline.forecast_monthly import TARGETS, flag_peaks, metrics

CLIMATE_VARIABLES = ("precipitation_mm", "mean_temperature_c", "relative_humidity_pct")
COUNT_FEATURES = (
    "log_lag0",
    "log_lag1",
    "log_lag2",
    "log_lag3",
    "log_lag6",
    "log_ma3",
    "log_ma6",
    "log_ma12",
    "log_last_year",
    "log_seasonal_mean",
    "growth_1",
    "growth_3",
    "log_ma3_over_ma12",
    "month_sin",
    "month_cos",
    "month_sin2",
    "month_cos2",
    "log_population",
    # Entity level (empirical-Bayes intercept proxy): mean of the entity's months so far.
    "log_entity_level",
)
CLIMATE_FEATURES = (
    *(f"{v}_lag{k}" for v in CLIMATE_VARIABLES for k in (0, 1, 2)),
    "precipitation_sum3",
    "temperature_mean3",
)
#: El Niño index at the origin and the two months before (known in advance).
ENSO_FEATURES = ("oni_lag0", "oni_lag1", "oni_lag2", "oni_mean3")
MIN_HISTORY = 24


@dataclass(frozen=True)
class Panel:
    """One municipality: aligned monthly target, climate and population."""

    municipality_code: str
    months: tuple[date, ...]
    target: tuple[float, ...]
    climate: dict[str, tuple[float | None, ...]]
    population: tuple[float | None, ...]
    enso: tuple[float | None, ...] | None = None


def _log1p(value: float) -> float:
    return math.log1p(max(value, 0.0))


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def feature_row(panel: Panel, target_index: int, origin: int) -> dict[str, float | None]:
    """Features for predicting ``target_index`` with data observed up to ``origin``.

    Only indices ``<= origin`` are read, so the row carries no future information.
    """
    if origin >= target_index or origin < 12:
        raise ValueError("Need origin < target and at least 12 observed months.")
    y = panel.target
    month = panel.months[target_index].month
    population = panel.population[target_index]
    seasonal = [y[k] for k in range(target_index - 12, -1, -12) if k <= origin]
    row: dict[str, float | None] = {
        "log_lag0": _log1p(y[origin]),
        "log_lag1": _log1p(y[origin - 1]),
        "log_lag2": _log1p(y[origin - 2]),
        "log_lag3": _log1p(y[origin - 3]),
        "log_lag6": _log1p(y[origin - 6]),
        "log_ma3": _log1p(_mean(y[origin - 2 : origin + 1])),
        "log_ma6": _log1p(_mean(y[origin - 5 : origin + 1])),
        "log_ma12": _log1p(_mean(y[origin - 11 : origin + 1])),
        "log_last_year": _log1p(seasonal[0]) if seasonal else None,
        "log_seasonal_mean": _log1p(_mean(seasonal)) if seasonal else None,
        "growth_1": _log1p(y[origin]) - _log1p(y[origin - 1]),
        "growth_3": _log1p(y[origin]) - _log1p(y[origin - 3]),
        "log_ma3_over_ma12": _log1p(_mean(y[origin - 2 : origin + 1]))
        - _log1p(_mean(y[origin - 11 : origin + 1])),
        "month_sin": math.sin(2 * math.pi * month / 12),
        "month_cos": math.cos(2 * math.pi * month / 12),
        "month_sin2": math.sin(4 * math.pi * month / 12),
        "month_cos2": math.cos(4 * math.pi * month / 12),
        "log_population": math.log(population) if population else None,
        "log_entity_level": _log1p(_mean(y[: origin + 1])),
    }
    for variable in CLIMATE_VARIABLES:
        series = panel.climate[variable]
        for k in (0, 1, 2):
            row[f"{variable}_lag{k}"] = series[origin - k]
    rain = [panel.climate["precipitation_mm"][origin - k] for k in range(3)]
    temp = [panel.climate["mean_temperature_c"][origin - k] for k in range(3)]
    row["precipitation_sum3"] = None if None in rain else sum(r for r in rain if r is not None)
    row["temperature_mean3"] = None if None in temp else _mean([t for t in temp if t is not None])
    oni: list[float | None] = [
        panel.enso[origin - k] if panel.enso is not None and origin - k >= 0 else None
        for k in (0, 1, 2)
    ]
    for k, value in enumerate(oni):
        row[f"oni_lag{k}"] = value
    row["oni_mean3"] = (
        None if any(value is None for value in oni) else _mean([value for value in oni if value])
    )
    return row


def build_rows(panels: Sequence[Panel], horizon: int, delay: int) -> pl.DataFrame:
    """Every (municipality, target month) row with features for one horizon."""
    lead = horizon + delay
    records: list[dict[str, Any]] = []
    for panel in panels:
        for target_index in range(len(panel.months)):
            origin = target_index - lead
            if origin < 12:
                continue
            record: dict[str, Any] = {
                **feature_row(panel, target_index, origin),
                "municipality_code": panel.municipality_code,
                "month_start": panel.months[target_index],
                "origin_month": panel.months[origin],
                "actual": panel.target[target_index],
                "published": origin + 1,
            }
            records.append(record)
    return pl.DataFrame(records)


def _poisson(features: Sequence[str]) -> Any:
    from sklearn.impute import SimpleImputer  # type: ignore[import-untyped,import-not-found,unused-ignore]
    from sklearn.linear_model import PoissonRegressor  # type: ignore[import-untyped,import-not-found,unused-ignore]
    from sklearn.pipeline import make_pipeline  # type: ignore[import-untyped,import-not-found,unused-ignore]
    from sklearn.preprocessing import StandardScaler  # type: ignore[import-untyped,import-not-found,unused-ignore]

    del features
    return make_pipeline(
        SimpleImputer(strategy="median"),
        StandardScaler(),
        PoissonRegressor(alpha=1e-3, max_iter=1000),
    )


def _lightgbm(features: Sequence[str]) -> Any:
    import lightgbm as lgb  # type: ignore[import-untyped,import-not-found,unused-ignore]

    del features
    return lgb.LGBMRegressor(
        objective="poisson",
        n_estimators=300,
        learning_rate=0.05,
        num_leaves=15,
        min_child_samples=20,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        random_state=42,
        deterministic=True,
        force_row_wise=True,
        verbose=-1,
    )


def _lightgbm_tweedie(features: Sequence[str]) -> Any:
    """Tweedie objective: a Poisson-like mean with a heavier tail for outbreak months."""
    import lightgbm as lgb  # type: ignore[import-untyped,import-not-found,unused-ignore]

    del features
    return lgb.LGBMRegressor(
        objective="tweedie",
        tweedie_variance_power=1.5,
        n_estimators=400,
        learning_rate=0.05,
        num_leaves=31,
        min_child_samples=20,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        random_state=42,
        deterministic=True,
        force_row_wise=True,
        verbose=-1,
    )


MODELS = {"poisson": _poisson, "lightgbm": _lightgbm}
#: Candidates that can be compared with ``backtest_models(..., factories=OPTIONAL_MODELS)``
#: without changing the models the product already uses.
OPTIONAL_MODELS = {"lightgbm_tweedie": _lightgbm_tweedie}


def backtest_models(
    panels: Sequence[Panel],
    *,
    test_start: date,
    horizons: Sequence[int] = (1, 2, 3),
    delay: int = 0,
    with_climate: Sequence[bool] = (True, False),
    factories: Mapping[str, Any] | None = None,
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Retrain at every origin month; return forecasts and LightGBM feature importances."""
    import numpy as np  # type: ignore[import-untyped,import-not-found,unused-ignore]

    forecasts: list[pl.DataFrame] = []
    importances: list[dict[str, Any]] = []
    for horizon in horizons:
        rows = build_rows(panels, horizon, delay)
        test = rows.filter(
            (pl.col("month_start") >= test_start) & (pl.col("published") >= MIN_HISTORY)
        )
        for origin in sorted(test["origin_month"].unique().to_list()):
            train = rows.filter(pl.col("month_start") <= origin)
            batch = test.filter(pl.col("origin_month") == origin)
            for climate in with_climate:
                features = [
                    *COUNT_FEATURES,
                    *ENSO_FEATURES,
                    *(CLIMATE_FEATURES if climate else ()),
                ]
                for name, factory in (factories or MODELS).items():
                    model = factory(features)
                    x_train: Any = train.select(features).to_numpy().astype(float)
                    model.fit(x_train, train["actual"].to_numpy())
                    predicted = model.predict(batch.select(features).to_numpy().astype(float))
                    label = name if climate else f"{name}_sin_clima"
                    forecasts.append(
                        batch.select("municipality_code", "month_start", "actual").with_columns(
                            pl.lit(horizon, dtype=pl.Int64).alias("horizon"),
                            pl.lit(label).alias("model"),
                            pl.Series("predicted", np.clip(predicted, 0, None)),
                        )
                    )
                    if name == "lightgbm":
                        gains = model.booster_.feature_importance(importance_type="gain")
                        total = float(gains.sum()) or 1.0
                        importances.extend(
                            {
                                "model": label,
                                "horizon": horizon,
                                "origin_month": origin,
                                "feature": feature,
                                "gain_share": float(gain) / total,
                            }
                            for feature, gain in zip(features, gains, strict=True)
                        )
    result = pl.concat(forecasts).select(
        "municipality_code", "month_start", "horizon", "model", "actual", "predicted"
    )
    return result, pl.DataFrame(importances)


def load_panels(database: Path, target: str) -> list[Panel]:
    """Monthly target, climate and population for the priority municipalities."""
    if target not in TARGETS:
        raise ValueError(f"Unknown target {target!r}; use one of {TARGETS}.")
    con = duckdb.connect(str(database), read_only=True)
    try:
        frame = con.sql(
            f"""
            SELECT c.municipality_code, c.month_start, c.{target} AS target,
                   c.population, k.precipitation_mm, k.mean_temperature_c,
                   k.relative_humidity_pct
            FROM gold.municipality_monthly_cases AS c
            INNER JOIN gold.municipality_monthly_climate AS k
                USING (municipality_code, month_start)
            ORDER BY c.municipality_code, c.month_start
            """
        ).pl()
        try:
            enso = {
                month: float(value)
                for month, value in con.sql(
                    "SELECT month_start, oni_anom_c FROM silver.enso_monthly"
                ).fetchall()
                if value is not None
            }
        except duckdb.Error:
            enso = {}
    finally:
        con.close()
    panels = []
    for (code,), group in frame.group_by(["municipality_code"], maintain_order=True):
        months = group["month_start"].to_list()
        panels.append(
            Panel(
                municipality_code=str(code),
                months=tuple(months),
                target=tuple(float(v) for v in group["target"].to_list()),
                climate={v: tuple(group[v].to_list()) for v in CLIMATE_VARIABLES},
                population=tuple(group["population"].to_list()),
                enso=tuple(enso.get(month) for month in months),
            )
        )
    return panels


def run(
    database: Path, directory: Path, *, test_start: date, delay: int
) -> tuple[pl.DataFrame, pl.DataFrame]:
    from dengue_pipeline.forecast_monthly import Series

    frames, importance_frames = [], []
    for target in TARGETS:
        panels = load_panels(database, target)
        forecasts, importances = backtest_models(panels, test_start=test_start, delay=delay)
        series = [Series(p.municipality_code, p.months, p.target) for p in panels]
        forecasts = flag_peaks(forecasts, series, test_start=test_start)
        frames.append(forecasts.with_columns(pl.lit(target).alias("target")))
        importance_frames.append(importances.with_columns(pl.lit(target).alias("target")))
    combined = pl.concat(frames).sort("target", "model", "municipality_code", "month_start")
    importance = pl.concat(importance_frames)
    directory.mkdir(parents=True, exist_ok=True)
    combined.write_parquet(directory / f"models_monthly_delay{delay}.parquet")
    (
        importance.group_by("target", "model", "horizon", "feature")
        .agg(pl.col("gain_share").mean())
        .sort("target", "model", "horizon", "gain_share", descending=[False, False, False, True])
        .write_parquet(directory / f"feature_importance_delay{delay}.parquet")
    )
    return combined, importance


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backtest Poisson and LightGBM (T10).")
    parser.add_argument("--db", type=Path)
    parser.add_argument("--test-start", type=date.fromisoformat, default=date(2024, 1, 1))
    parser.add_argument("--delay", type=int, default=0)
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

    paths = Paths.from_root()
    database = args.db or paths.database
    if not database.is_file():
        parser.error(f"No existe {database}. Ejecuta antes: uv run dengue-pipeline run")
    directory = paths.gold / "forecasts"
    results, _ = run(database, directory, test_start=args.test_start, delay=args.delay)
    baselines = pl.read_parquet(directory / f"baselines_monthly_delay{args.delay}.parquet")
    both = pl.concat([baselines.select(results.columns), results])
    with pl.Config(tbl_rows=80, float_precision=2, tbl_cols=10):
        print(metrics(both, ["target", "horizon", "model"]))
        print(metrics(both.filter(pl.col("horizon") == 3), ["target", "regime", "model"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
