"""Forecasts from December 2026 by bulletin entity (department or district), decision "B".

Municipal microdata end in December 2025; in 2026 only the INS weekly bulletins exist, by
territorial entity (32 departments without their districts, and 5 districts). This module:

1. Builds one monthly series per entity: 2016-2025 from the microdata (symptom-onset month,
   gold.municipality_monthly_cases) and January-November 2026 from the bulletins
   (gold.bulletin_2026_entities: cases between month-end cutoffs, scaled to the calendar
   month's days because the periods last 4 or 5 weeks). The two parts count differently
   (onset vs. notification), which evaluation B measures instead of assuming it away.
2. Evaluates, with the features and settings of models_monthly (T10) and no climate (there
   is no 2026 climate per entity), Poisson, LightGBM and the four baselines, by horizon:
   * A, history: targets January 2024 - December 2025, onset series only;
   * B, 2026: targets in 2026, history + bulletins: exactly how the forecast is made.
   Every forecast only sees months up to its origin; models are retrained at each origin.
   When the 2026 climate is loaded (climate_2026.py), each model also runs with the lagged
   climate of the entity's priority municipalities ("_clima"); it is only chosen if it
   wins on A, like any other model.
3. Marks each horizon: "disponible" when the chosen model beats the best baseline in A
   and B and its WAPE is at most 50%; "con advertencia" when it beats the baseline in A but
   not in B or errs more than 50% (order of magnitude only); "no disponible" otherwise.
4. Forecasts December 2026 onwards from the November 2026 bulletin, with an 80% range
   from the chosen model's past errors in A and B together, and splits each entity among
   its municipalities by their 2023-2025 share of cases (also evaluated, on 2025).

Run (needs ``uv sync --extra ml`` and ``dengue-pipeline run``)::

    uv run python -m dengue_pipeline.forecast_entities
"""

from __future__ import annotations

import argparse
import calendar
import json
import math
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from dengue_pipeline.config import Paths
from dengue_pipeline.forecast_monthly import BASELINES
from dengue_pipeline.models_monthly import (
    CLIMATE_FEATURES,
    CLIMATE_VARIABLES,
    MODELS,
    Panel,
    build_rows,
)

HORIZONS = (1, 2, 3, 4, 5, 6, 9, 12)
FIRST_MONTH = date(2016, 1, 1)
LAST_MICRODATA = date(2025, 12, 1)
TEST_A = (date(2024, 1, 1), date(2025, 12, 1))
INTERVAL = (0.1, 0.9)
#: Municipal shares of each entity come from these years.
SHARE_YEARS = (2023, 2025)
MIN_ORIGINS = 24
#: Learned models: each one with and without climate ("_clima"), their average
#: ("ensamble") and Chronos-2 (pretrained, no training on our data).
CLIMATE_SUFFIX = "_clima"
ENSEMBLE = "ensamble"
CHRONOS = "chronos2"
LEARNED = {
    *(f"{m}{s}" for m in (*MODELS, ENSEMBLE) for s in ("", CLIMATE_SUFFIX)),
    CHRONOS,
}
#: Hyperparameters tried, chosen on a window before evaluation A (2022-2023) so the
#: evaluation never picks them.
POISSON_ALPHAS = (1e-4, 1e-3, 1e-2, 1e-1)
LIGHTGBM_GRID = ((7, 200), (15, 300), (31, 400))  # (num_leaves, n_estimators)
TUNING = (date(2022, 1, 1), date(2023, 12, 1))
TUNING_HORIZONS = (1, 3, 6)
Factory = Callable[[Sequence[str]], Any]


def poisson_factory(alpha: float) -> Factory:
    def make(features: Sequence[str]) -> Any:
        from sklearn.impute import SimpleImputer  # type: ignore[import-untyped,import-not-found,unused-ignore]
        from sklearn.linear_model import PoissonRegressor  # type: ignore[import-untyped,import-not-found,unused-ignore]
        from sklearn.pipeline import make_pipeline  # type: ignore[import-untyped,import-not-found,unused-ignore]
        from sklearn.preprocessing import StandardScaler  # type: ignore[import-untyped,import-not-found,unused-ignore]

        del features
        return make_pipeline(
            SimpleImputer(strategy="median"),
            StandardScaler(),
            PoissonRegressor(alpha=alpha, max_iter=1000),
        )

    return make


def lightgbm_factory(num_leaves: int, n_estimators: int) -> Factory:
    def make(features: Sequence[str]) -> Any:
        import lightgbm as lgb  # type: ignore[import-untyped,import-not-found,unused-ignore]

        del features
        return lgb.LGBMRegressor(
            objective="poisson",
            n_estimators=n_estimators,
            learning_rate=0.05,
            num_leaves=num_leaves,
            min_child_samples=20,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.8,
            random_state=42,
            deterministic=True,
            force_row_wise=True,
            verbose=-1,
        )

    return make


EntityClimate = dict[str, dict[str, dict[date, float]]]

#: Count features of the product model. models_monthly also builds ONI and longer history
#: features; they are not used here: with the 2026 El Niño (ONI above anything seen in
#: training) the Poisson model extrapolated and the national forecast became implausible
#: (docs/evaluacion_modelos.md).
PRODUCT_COUNT_FEATURES = (
    "log_lag0",
    "log_lag1",
    "log_lag2",
    "log_ma3",
    "log_ma6",
    "log_ma12",
    "log_last_year",
    "log_seasonal_mean",
    "growth_1",
    "month_sin",
    "month_cos",
    "log_population",
)


def features_of(model: str) -> list[str]:
    """Count features, plus lagged climate for the "_clima" variants (never the target month)."""
    climate = model.endswith(CLIMATE_SUFFIX)
    return [*PRODUCT_COUNT_FEATURES, *(CLIMATE_FEATURES if climate else ())]


def load_entity_climate(
    con: duckdb.DuckDBPyConnection, paths: Paths, districts: set[str]
) -> EntityClimate:
    """Monthly rain, temperature and humidity per entity: mean of its priority municipalities.

    2016-2025 from gold.municipality_monthly_climate; 2026 from the separate daily file
    (climate_2026.py) with the same rule: only complete months. Entities without priority
    municipalities have no climate (the models impute it).
    """
    monthly = con.sql(
        """
        SELECT municipality_code, month_start, precipitation_mm, mean_temperature_c,
               relative_humidity_pct
        FROM gold.municipality_monthly_climate
        """
    ).pl()
    daily_2026 = paths.climate / "openmeteo_diario_2026.parquet"
    if daily_2026.is_file():
        source = daily_2026.as_posix().replace("'", "''")
        recent = con.sql(
            f"""
            WITH d AS (
                SELECT municipality_code, cast(date AS DATE) AS day,
                       try_cast(precipitation_sum AS DOUBLE) AS rain,
                       try_cast(temperature_2m_mean AS DOUBLE) AS temp,
                       try_cast(relative_humidity_2m_mean AS DOUBLE) AS hum
                FROM read_parquet('{source}')
            )
            SELECT municipality_code, cast(date_trunc('month', day) AS DATE) AS month_start,
                   CASE WHEN count(rain) = day(last_day(any_value(day))) THEN sum(rain) END
                       AS precipitation_mm,
                   CASE WHEN count(temp) = day(last_day(any_value(day))) THEN avg(temp) END
                       AS mean_temperature_c,
                   CASE WHEN count(hum) = day(last_day(any_value(day))) THEN avg(hum) END
                       AS relative_humidity_pct
            FROM d GROUP BY ALL
            """
        ).pl()
        monthly = pl.concat([monthly, recent.select(monthly.columns)], how="vertical_relaxed")
    with_entity = monthly.with_columns(
        pl.col("municipality_code")
        .map_elements(lambda c: entity_of(c, districts), return_dtype=pl.Utf8)
        .alias("entity")
    )
    result: EntityClimate = {}
    for variable in CLIMATE_VARIABLES:
        means = with_entity.group_by("entity", "month_start").agg(pl.col(variable).mean())
        for entity, month, value in means.iter_rows():
            if value is not None:
                result.setdefault(str(entity), {}).setdefault(variable, {})[month] = float(value)
    return result


#: Above this error a horizon only gives the order of magnitude: shown with a warning.
MAX_WAPE = 0.5


def add_months(month: date, k: int) -> date:
    index = month.year * 12 + month.month - 1 + k
    return date(index // 12, index % 12 + 1, 1)


def month_range(first: date, last: date) -> list[date]:
    months, current = [], first
    while current <= last:
        months.append(current)
        current = add_months(current, 1)
    return months


def entity_of(code: str, districts: set[str]) -> str:
    """Bulletin entity of a municipality: its district, or its department without them."""
    return code if code in districts else code[:2]


def load_districts(paths: Paths) -> dict[str, str]:
    """District municipality code -> its department code."""
    frame = pl.read_csv(paths.reference / "entidades_boletin_ins.csv", infer_schema_length=0)
    codes = sorted(set(frame.filter(pl.col("tipo") == "distrito")["codigo"].to_list()))
    return {code: code[:2] for code in codes}


def load_history(con: duckdb.DuckDBPyConnection, districts: set[str]) -> pl.DataFrame:
    """Municipality monthly cases 2016-2025 (onset) with their entity."""
    frame = con.sql(
        """
        SELECT municipality_code, month_start, total_cases, hospitalized_cases, population
        FROM gold.municipality_monthly_cases
        ORDER BY municipality_code, month_start
        """
    ).pl()
    result: pl.DataFrame = frame.with_columns(
        pl.col("total_cases", "hospitalized_cases", "population").cast(pl.Float64),
        pl.col("municipality_code")
        .map_elements(lambda c: entity_of(c, districts), return_dtype=pl.Utf8)
        .alias("entity"),
    )
    return result


def load_bulletin_months(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Cases per entity and 2026 month from the month-end bulletins.

    Cases between cutoffs, scaled by days in the month / days in the period, so a 5-week
    period is not read as a bigger month. A cumulative count that went down (a correction)
    gives a negative period: it is kept as 0 and reported by the quality checks.
    """
    rows = con.sql(
        """
        SELECT entity_code AS entity, file_week, cutoff_date, cumulative_cases,
               cases_since_previous_cutoff
        FROM gold.bulletin_2026_entities
        WHERE entity_code IS NOT NULL AND entity_type <> 'total'
        ORDER BY entity_code, file_week
        """
    ).pl()
    records = []
    for (entity,), group in rows.group_by(["entity"], maintain_order=True):
        previous_week = 0
        for week, cutoff, cumulative, since in group.select(
            "file_week", "cutoff_date", "cumulative_cases", "cases_since_previous_cutoff"
        ).iter_rows():
            cases = cumulative if since is None and previous_week == 0 else since
            weeks = week - previous_week
            previous_week = week
            if cases is None:
                continue
            days = calendar.monthrange(cutoff.year, cutoff.month)[1]
            records.append(
                {
                    "entity": str(entity),
                    "month_start": date(cutoff.year, cutoff.month, 1),
                    "cases": max(float(cases), 0.0) * days / (7 * weeks),
                }
            )
    return pl.DataFrame(records)


def build_panels(
    history: pl.DataFrame,
    bulletins: pl.DataFrame | None,
    last: date,
    climate: EntityClimate | None = None,
    enso: Mapping[date, float] | None = None,
) -> list[Panel]:
    """One panel per entity, from 2016-01 to ``last`` (history, then bulletins)."""
    months = month_range(FIRST_MONTH, last)
    yearly = history.group_by("entity", pl.col("month_start").dt.year().alias("year")).agg(
        pl.col("population").sum()
    )
    population = {(e, y): p for e, y, p in yearly.iter_rows()}
    monthly = history.group_by("entity", "month_start").agg(pl.col("total_cases").sum())
    values = {(e, m): float(v) for e, m, v in monthly.iter_rows()}
    if bulletins is not None:
        values.update({(e, m): float(v) for e, m, v in bulletins.iter_rows()})
    panels = []
    last_year = max(y for _, y in population)
    for entity in sorted(history["entity"].unique().to_list()):
        target = [values.get((entity, m)) for m in months]
        if any(v is None for v in target):
            continue  # an entity missing from a bulletin cannot be forecast honestly
        panels.append(
            Panel(
                municipality_code=entity,
                months=tuple(months),
                target=tuple(float(v) for v in target if v is not None),
                climate={
                    v: tuple((climate or {}).get(entity, {}).get(v, {}).get(m) for m in months)
                    for v in CLIMATE_VARIABLES
                },
                population=tuple(
                    population.get((entity, min(m.year, last_year))) or None for m in months
                ),
                enso=tuple((enso or {}).get(m) for m in months),
            )
        )
    return panels


def load_enso(con: duckdb.DuckDBPyConnection) -> dict[date, float]:
    """Monthly ONI anomaly (NOAA) keyed by month; empty when the table is absent."""
    try:
        rows = con.sql("SELECT month_start, oni_anom_c FROM silver.enso_monthly").fetchall()
    except duckdb.Error:
        return {}
    return {
        month: float(value)
        for month, value in rows
        if isinstance(month, date) and value is not None
    }


def _baseline_rows(
    panels: Sequence[Panel], horizon: int, first: date, last: date
) -> list[dict[str, Any]]:
    rows = []
    for panel in panels:
        for t, month in enumerate(panel.months):
            origin = t - horizon
            if not first <= month <= last or origin < MIN_ORIGINS - 1:
                continue
            history = panel.target[: origin + 1]
            for name, forecaster in BASELINES.items():
                rows.append(
                    {
                        "entity": panel.municipality_code,
                        "month_start": month,
                        "horizon": horizon,
                        "model": name,
                        "actual": panel.target[t],
                        "predicted": forecaster(history, horizon, month.month),
                    }
                )
    return rows


def backtest(
    panels: Sequence[Panel],
    first: date,
    last: date,
    horizons: Sequence[int] = HORIZONS,
    *,
    with_climate: bool = False,
    factories: Mapping[str, Factory] = MODELS,
    baselines: bool = True,
) -> pl.DataFrame:
    """Direct forecasts for targets in [first, last]; models retrained at each origin.

    Adds the ensemble (mean of Poisson and LightGBM) of each feature set.
    """
    import numpy as np  # type: ignore[import-untyped,import-not-found,unused-ignore]

    variants = [
        (name, factory, suffix)
        for name, factory in factories.items()
        for suffix in ("", *((CLIMATE_SUFFIX,) if with_climate else ()))
    ]
    frames: list[pl.DataFrame] = []
    for horizon in horizons:
        if baselines:
            frames.append(pl.DataFrame(_baseline_rows(panels, horizon, first, last)))
        rows = build_rows(panels, horizon, 0)
        test = rows.filter(
            pl.col("month_start").is_between(first, last) & (pl.col("published") >= MIN_ORIGINS)
        )
        for origin in sorted(test["origin_month"].unique().to_list()):
            train = rows.filter(pl.col("month_start") <= origin)
            batch = test.filter(pl.col("origin_month") == origin)
            for name, factory, suffix in variants:
                features = features_of(name + suffix)
                model = factory(features)
                model.fit(
                    train.select(features).to_numpy().astype(float), train["actual"].to_numpy()
                )
                predicted = model.predict(batch.select(features).to_numpy().astype(float))
                frames.append(
                    batch.select(
                        pl.col("municipality_code").alias("entity"), "month_start", "actual"
                    ).with_columns(
                        pl.lit(horizon, dtype=pl.Int64).alias("horizon"),
                        pl.lit(name + suffix).alias("model"),
                        pl.Series("predicted", np.clip(predicted, 0, None)),
                    )
                )
    result = pl.concat(
        [
            f.select(
                "entity",
                "month_start",
                pl.col("horizon").cast(pl.Int64),
                "model",
                pl.col("actual").cast(pl.Float64),
                pl.col("predicted").cast(pl.Float64),
            )
            for f in frames
        ]
    )
    return add_ensembles(result)


def add_ensembles(results: pl.DataFrame) -> pl.DataFrame:
    """Mean of Poisson and LightGBM for each feature set, as model "ensamble[_clima]"."""
    extra = []
    for suffix in ("", CLIMATE_SUFFIX):
        parts = results.filter(pl.col("model").is_in([f"poisson{suffix}", f"lightgbm{suffix}"]))
        if parts["model"].n_unique() < 2:
            continue
        extra.append(
            parts.group_by("entity", "month_start", "horizon")
            .agg(pl.col("actual").first(), pl.col("predicted").mean())
            .with_columns(pl.lit(f"{ENSEMBLE}{suffix}").alias("model"))
            .select(results.columns)
        )
    return pl.concat([results, *extra])


def peak_thresholds(panels: Sequence[Panel], before: date) -> dict[str, float]:
    """90th percentile of each entity's months before ``before`` (no test data used)."""
    out = {}
    for panel in panels:
        past = sorted(v for m, v in zip(panel.months, panel.target, strict=True) if m < before)
        if past:
            out[panel.municipality_code] = past[int(0.9 * (len(past) - 1))]
    return out


def scores(results: pl.DataFrame, peaks: Mapping[str, float] | None = None) -> pl.DataFrame:
    """MAE, RMSE, WAPE, bias, MASE (MAE over persistence's MAE on the same rows) and, with
    ``peaks``, the WAPE in epidemic months (actual above the entity's past 90th percentile)."""
    error = pl.col("predicted") - pl.col("actual")
    if peaks is not None:
        results = results.with_columns(
            (
                pl.col("actual")
                > pl.col("entity").replace_strict(peaks, default=None, return_dtype=pl.Float64)
            ).alias("peak")
        )
    else:
        results = results.with_columns(pl.lit(False).alias("peak"))
    peak_error = (error.abs() * pl.col("peak")).sum() / (pl.col("actual") * pl.col("peak")).sum()
    table = results.group_by("horizon", "model").agg(
        error.abs().mean().alias("mae"),
        (error**2).mean().sqrt().alias("rmse"),
        (error.abs().sum() / pl.col("actual").sum()).alias("wape"),
        (error.sum() / pl.col("actual").sum()).alias("bias"),
        peak_error.alias("wape_peak"),
        pl.col("peak").sum().alias("peak_forecasts"),
        pl.len().alias("forecasts"),
    )
    persistence = table.filter(pl.col("model") == "persistencia").select(
        "horizon", pl.col("mae").alias("mae_persistence")
    )
    return (
        table.join(persistence, on="horizon", how="left")
        .with_columns((pl.col("mae") / pl.col("mae_persistence")).alias("mase"))
        .drop("mae_persistence")
        .sort("horizon", "wape")
    )


def choose(score_a: pl.DataFrame, score_b: pl.DataFrame) -> dict[int, dict[str, Any]]:
    """Per horizon: best model in A, and whether it beats the best baseline in A and B."""
    models = LEARNED
    result: dict[int, dict[str, Any]] = {}
    for horizon in sorted(score_a["horizon"].unique().to_list()):
        a = score_a.filter(pl.col("horizon") == horizon)
        b = score_b.filter(pl.col("horizon") == horizon)
        learned = a.filter(pl.col("model").is_in(models)).sort("wape")
        base_a = a.filter(~pl.col("model").is_in(models)).sort("wape")
        model = str(learned["model"][0])
        wape_a, best_base_a = float(learned["wape"][0]), float(base_a["wape"][0])
        entry: dict[str, Any] = {
            "model": model,
            "wape_a": wape_a,
            "wape_peak_a": float(learned["wape_peak"][0])
            if "wape_peak" in learned.columns and learned["wape_peak"][0] is not None
            else None,
            "baseline": str(base_a["model"][0]),
            "baseline_wape_a": best_base_a,
            "wape_b": None,
            "baseline_wape_b": None,
        }
        if b.height:
            mine = b.filter(pl.col("model") == model)
            base_b = b.filter(~pl.col("model").is_in(models)).sort("wape")
            entry["wape_b"] = float(mine["wape"][0]) if mine.height else None
            entry["baseline_wape_b"] = float(base_b["wape"][0]) if base_b.height else None
        beats_a = wape_a < best_base_a
        beats_b = (
            entry["wape_b"] is not None
            and entry["baseline_wape_b"] is not None
            and entry["wape_b"] < entry["baseline_wape_b"]
        )
        precise = max(wape_a, entry["wape_b"] or 0.0) <= MAX_WAPE
        entry["status"] = (
            "disponible"
            if beats_a and beats_b and precise
            else ("con advertencia" if beats_a else "no disponible")
        )
        result[int(horizon)] = entry
    return result


def ratios(
    results: pl.DataFrame, chosen: Mapping[int, Mapping[str, Any]]
) -> dict[int, tuple[float, float]]:
    """10th and 90th percentiles of actual / predicted for each horizon's chosen model."""
    out: dict[int, tuple[float, float]] = {}
    for horizon, entry in chosen.items():
        rows = results.filter(
            (pl.col("horizon") == horizon)
            & (pl.col("model") == entry["model"])
            & (pl.col("predicted") > 0)
        ).with_columns((pl.col("actual") / pl.col("predicted")).alias("ratio"))
        low, high = rows["ratio"].quantile(INTERVAL[0]), rows["ratio"].quantile(INTERVAL[1])
        if low is not None and high is not None:
            out[horizon] = (float(low), float(high))
    return out


def coverage(
    results: pl.DataFrame,
    chosen: Mapping[int, Mapping[str, Any]],
    bands: Mapping[int, tuple[float, float]],
) -> dict[int, float | None]:
    """Share of actual values inside the 80% range (ranges from A, checked on B)."""
    out: dict[int, float | None] = {}
    for horizon, entry in chosen.items():
        rows = results.filter((pl.col("horizon") == horizon) & (pl.col("model") == entry["model"]))
        if not rows.height or horizon not in bands:
            out[horizon] = None
            continue
        low, high = bands[horizon]
        inside = rows.filter(
            pl.col("actual").is_between(pl.col("predicted") * low, pl.col("predicted") * high)
        ).height
        out[horizon] = inside / rows.height
    return out


def forecast(
    panels: Sequence[Panel],
    horizons: Sequence[int],
    chosen: Mapping[int, Mapping[str, Any]],
    factories: Mapping[str, Factory] = MODELS,
) -> pl.DataFrame:
    """Forecast from the last month of the panels: target = origin + h."""
    import numpy as np  # type: ignore[import-untyped,import-not-found,unused-ignore]

    origin_index = len(panels[0].months) - 1
    origin = panels[0].months[origin_index]
    records = []
    for horizon in horizons:
        rows = build_rows(panels, horizon, 0)
        name = chosen[horizon]["model"]
        if name == CHRONOS:
            continue  # forecast by chronos_forecast
        features = features_of(name)
        base = name.removesuffix(CLIMATE_SUFFIX)
        members = list(factories) if base == ENSEMBLE else [base]
        models = []
        for member in members:
            model = factories[member](features)
            model.fit(rows.select(features).to_numpy().astype(float), rows["actual"].to_numpy())
            models.append(model)
        # Features at the origin for a target h months ahead: extend each panel with
        # placeholder months that are never read (feature_row reads up to the origin).
        from dengue_pipeline.models_monthly import feature_row

        target_month = add_months(origin, horizon)
        x = []
        for panel in panels:
            extended = Panel(
                municipality_code=panel.municipality_code,
                months=(*panel.months, *(add_months(origin, k) for k in range(1, horizon + 1))),
                target=(*panel.target, *(0.0,) * horizon),
                climate={k: (*v, *(None,) * horizon) for k, v in panel.climate.items()},
                population=(*panel.population, *(panel.population[-1],) * horizon),
                enso=((*panel.enso, *(None,) * horizon) if panel.enso is not None else None),
            )
            row = feature_row(extended, origin_index + horizon, origin_index)
            x.append([row[f] if row[f] is not None else math.nan for f in features])
        matrix = np.array(x, dtype=float)
        predicted = np.clip(np.mean([m.predict(matrix) for m in models], axis=0), 0, None)
        for panel, value in zip(panels, predicted, strict=True):
            records.append(
                {
                    "entity": panel.municipality_code,
                    "origin_month": origin,
                    "month_start": target_month,
                    "horizon": horizon,
                    "model": chosen[horizon]["model"],
                    "predicted": float(value),
                }
            )
    return pl.DataFrame(records)


def chronos_pipeline() -> Any | None:
    """Chronos-2 from the local HuggingFace cache, or None when it is not available."""
    try:
        from chronos import Chronos2Pipeline  # type: ignore[import-untyped,import-not-found,unused-ignore]

        return Chronos2Pipeline.from_pretrained("amazon/chronos-2", device_map="cpu")
    except (ImportError, OSError) as error:
        print(f"Chronos-2 no disponible: {error}", file=sys.stderr)
        return None


def chronos_predict(
    pipe: Any, panels: Sequence[Panel], origin: int, length: int
) -> dict[str, list[float]]:
    """Median forecast of the next ``length`` months, seeing only months up to ``origin``."""
    import pandas as pd  # type: ignore[import-untyped,import-not-found,unused-ignore]

    rows = [
        {"item_id": p.municipality_code, "timestamp": pd.Timestamp(m), "target": v}
        for p in panels
        for m, v in zip(p.months[: origin + 1], p.target[: origin + 1], strict=True)
    ]
    out = pipe.predict_df(pd.DataFrame(rows), prediction_length=length, quantile_levels=[0.5])
    result: dict[str, list[float]] = {}
    for item, group in out.groupby("item_id"):
        result[str(item)] = [
            max(float(v), 0.0) for v in group.sort_values("timestamp")["predictions"]
        ]
    return result


def chronos_backtest(
    pipe: Any, panels: Sequence[Panel], first: date, last: date, horizons: Sequence[int] = HORIZONS
) -> pl.DataFrame:
    """Chronos-2 with the same protocol: one forecast per origin, read at each horizon."""
    months = panels[0].months
    targets = [t for t, m in enumerate(months) if first <= m <= last]
    origins = sorted({t - h for t in targets for h in horizons if t - h >= MIN_ORIGINS - 1})
    records = []
    for origin in origins:
        predicted = chronos_predict(pipe, panels, origin, max(horizons))
        for panel in panels:
            for h in horizons:
                t = origin + h
                if t in targets:
                    records.append(
                        {
                            "entity": panel.municipality_code,
                            "month_start": months[t],
                            "horizon": h,
                            "model": CHRONOS,
                            "actual": panel.target[t],
                            "predicted": predicted[panel.municipality_code][h - 1],
                        }
                    )
    return pl.DataFrame(records).with_columns(pl.col("horizon").cast(pl.Int64))


def tune(panels: Sequence[Panel]) -> tuple[dict[str, Factory], dict[str, Any]]:
    """Pick Poisson's alpha and LightGBM's size on 2022-2023, before evaluation A."""
    trials: list[dict[str, Any]] = []
    for alpha in POISSON_ALPHAS:
        trials.append(
            {"model": "poisson", "params": {"alpha": alpha}, "factory": poisson_factory(alpha)}
        )
    for leaves, trees in LIGHTGBM_GRID:
        trials.append(
            {
                "model": "lightgbm",
                "params": {"num_leaves": leaves, "n_estimators": trees},
                "factory": lightgbm_factory(leaves, trees),
            }
        )
    for trial in trials:
        result = backtest(
            panels, *TUNING, TUNING_HORIZONS, factories={"m": trial["factory"]}, baselines=False
        )
        wapes = scores(result).filter(pl.col("model") == "m")["wape"].to_list()
        trial["wape"] = sum(wapes) / len(wapes)
    best: dict[str, Factory] = {}
    record: dict[str, Any] = {}
    for model in ("poisson", "lightgbm"):
        mine = sorted((t for t in trials if t["model"] == model), key=lambda t: t["wape"])
        best[model] = mine[0]["factory"]
        record[model] = {
            "chosen": mine[0]["params"],
            "trials": [{**t["params"], "wape": round(t["wape"], 4)} for t in mine],
        }
    return best, record


def municipal_shares(history: pl.DataFrame, first: int, last: int) -> pl.DataFrame:
    """Each municipality's share of its entity's cases in [first, last]."""
    window = history.filter(pl.col("month_start").dt.year().is_between(first, last))
    per_town = window.group_by("entity", "municipality_code").agg(
        pl.col("total_cases").sum().alias("cases"),
        pl.col("hospitalized_cases").sum().alias("hospitalized"),
    )
    return per_town.with_columns(
        pl.when(pl.col("cases").sum().over("entity") > 0)
        .then(pl.col("cases") / pl.col("cases").sum().over("entity"))
        .otherwise(None)
        .alias("share"),
        pl.when(pl.col("cases") > 0)
        .then(pl.col("hospitalized") / pl.col("cases"))
        .otherwise(None)
        .alias("hospitalization_rate"),
    )


def municipal_shares_2026(
    con: duckdb.DuckDBPyConnection, path: Path, districts: set[str]
) -> pl.DataFrame:
    """2026 share of the municipalities the INS bulletin lists, within their department.

    The bulletin table (extract-bulletin-municipalities) lists municipalities above 100,000
    people at risk while they are above their expected level, with their cases accumulated
    in 2026. Share = those cases / the department's accumulated cases in the same bulletin
    (gold.bulletin_2026_entities, which excludes districts), at the last bulletin listing
    the municipality. Districts are entities of their own and are skipped.
    """
    source = path.as_posix().replace("'", "''")
    rows = con.sql(
        f"""
        WITH m AS (
            SELECT lpad(cod_mun_o, 5, '0') AS municipality_code,
                   cast(semana_archivo AS INTEGER) AS file_week,
                   cast(casos_acumulados_2026 AS INTEGER) AS cases
            FROM read_csv('{source}', all_varchar = true)
        ),
        last AS (
            SELECT municipality_code, max(file_week) AS file_week FROM m GROUP BY ALL
        )
        SELECT m.municipality_code, m.file_week, m.cases
        FROM m INNER JOIN last USING (municipality_code, file_week)
        """
    ).pl()
    totals = {
        (str(e), int(w)): int(c)
        for e, w, c in con.sql(
            "SELECT entity_code, file_week, cumulative_cases FROM gold.bulletin_2026_entities "
            "WHERE entity_code IS NOT NULL"
        ).fetchall()
        if c is not None
    }
    records = []
    for code, week, cases in rows.iter_rows():
        if code in districts:
            continue
        entity = entity_of(code, districts)
        total = totals.get((entity, week))
        if total:
            records.append(
                {
                    "municipality_code": code,
                    "entity": entity,
                    "bulletin_week": week,
                    "cases_2026": cases,
                    "entity_cases_2026": total,
                    "share_2026": cases / total,
                }
            )
    return pl.DataFrame(records)


def combine_shares(historical: pl.DataFrame, recent: pl.DataFrame) -> pl.DataFrame:
    """Listed municipalities take their 2026 share; the rest of each entity splits what is
    left by their 2023-2025 shares. Shares still add up to 1 per entity."""
    listed = (
        dict(recent.select("municipality_code", "share_2026").iter_rows()) if recent.height else {}
    )
    by_entity: dict[str, list[dict[str, Any]]] = {}
    for row in historical.iter_rows(named=True):
        by_entity.setdefault(row["entity"], []).append(row)
    out = []
    for rows in by_entity.values():
        taken = sum(listed.get(r["municipality_code"], 0.0) for r in rows)
        scale = 1.0 / taken if taken > 1 else 1.0  # never more than the whole entity
        others = sum(r["share"] or 0.0 for r in rows if r["municipality_code"] not in listed)
        rest = max(1.0 - taken * scale, 0.0)
        for r in rows:
            code = r["municipality_code"]
            if code in listed:
                share, source = listed[code] * scale, "boletín INS 2026"
            elif others > 0 and r["share"] is not None:
                share, source = r["share"] / others * rest, "histórico 2023-2025 (ajustado)"
            else:
                share, source = r["share"], "histórico 2023-2025"
            out.append(
                {**r, "share_historical": r["share"], "share": share, "share_source": source}
            )
    return pl.DataFrame(out)


def evaluate_historical_split_2026(
    historical: pl.DataFrame, recent: pl.DataFrame
) -> dict[str, Any]:
    """How far the 2023-2025 split was from the cases the bulletin reports in 2026."""
    if not recent.height:
        return {}
    joined = recent.join(
        historical.select("municipality_code", pl.col("share").alias("share_historical")),
        on="municipality_code",
        how="left",
    ).with_columns(
        (pl.col("entity_cases_2026") * pl.col("share_historical").fill_null(0)).alias("predicted")
    )
    error = float((joined["predicted"] - joined["cases_2026"]).abs().sum())
    return {
        "municipalities": joined.height,
        "wape": error / float(joined["cases_2026"].sum()),
        "bias": float((joined["predicted"] - joined["cases_2026"]).sum())
        / float(joined["cases_2026"].sum()),
    }


def evaluate_shares(history: pl.DataFrame) -> dict[str, float]:
    """WAPE of splitting each entity's real 2025 monthly cases by 2022-2024 shares."""
    shares = municipal_shares(history, 2022, 2024).select("municipality_code", "share")
    year = history.filter(pl.col("month_start").dt.year() == 2025)
    totals = year.group_by("entity", "month_start").agg(pl.col("total_cases").sum().alias("total"))
    joined = (
        year.join(totals, on=["entity", "month_start"])
        .join(shares, on="municipality_code", how="left")
        .with_columns((pl.col("total") * pl.col("share").fill_null(0)).alias("predicted"))
    )
    error = float((joined["predicted"] - joined["total_cases"]).abs().sum())
    return {"wape": error / float(joined["total_cases"].sum()), "rows": joined.height}


def run(paths: Paths, directory: Path) -> dict[str, Any]:
    con = duckdb.connect(str(paths.database), read_only=True)
    try:
        districts = load_districts(paths)
        history = load_history(con, set(districts))
        bulletins = load_bulletin_months(con)
        climate = load_entity_climate(con, paths, set(districts))
        enso = load_enso(con)
        municipal_2026 = paths.bulletins_current / "municipios_boletin_2026.csv"
        recent_shares = (
            municipal_shares_2026(con, municipal_2026, set(districts))
            if municipal_2026.is_file()
            else pl.DataFrame()
        )
    finally:
        con.close()
    last_bulletin = bulletins["month_start"].max()
    assert isinstance(last_bulletin, date)

    # Climate variants only when 2026 climate is loaded: B and the forecast need it.
    has_2026 = (paths.climate / "openmeteo_diario_2026.parquet").is_file()
    panels_a = build_panels(history, None, LAST_MICRODATA, climate, enso)
    panels_b = build_panels(history, bulletins, last_bulletin, climate, enso)
    factories, tuning = tune(panels_a)
    first_b = date(2026, 1, 1)
    result_a = backtest(panels_a, *TEST_A, with_climate=has_2026, factories=factories)
    result_b = backtest(
        panels_b, first_b, last_bulletin, with_climate=has_2026, factories=factories
    )
    pipe = chronos_pipeline()
    if pipe is not None:
        result_a = pl.concat([result_a, chronos_backtest(pipe, panels_a, *TEST_A)])
        result_b = pl.concat([result_b, chronos_backtest(pipe, panels_b, first_b, last_bulletin)])
    score_a = scores(result_a, peak_thresholds(panels_a, TEST_A[0]))
    score_b = scores(result_b, peak_thresholds(panels_b, first_b))
    chosen = choose(score_a, score_b)
    # Ranges from both evaluations: A alone covered only 57-76% of 2026's real values.
    bands = ratios(pl.concat([result_a, result_b]), chosen)
    cover_a = coverage(result_a, chosen, bands)
    cover_b = coverage(result_b, chosen, bands)
    future = forecast(panels_b, HORIZONS, chosen, factories)
    if pipe is not None and any(e["model"] == CHRONOS for e in chosen.values()):
        origin = len(panels_b[0].months) - 1
        predicted = chronos_predict(pipe, panels_b, origin, max(HORIZONS))
        future = pl.concat(
            [
                future,
                pl.DataFrame(
                    [
                        {
                            "entity": p.municipality_code,
                            "origin_month": p.months[origin],
                            "month_start": add_months(p.months[origin], h),
                            "horizon": h,
                            "model": CHRONOS,
                            "predicted": predicted[p.municipality_code][h - 1],
                        }
                        for p in panels_b
                        for h in HORIZONS
                        if chosen[h]["model"] == CHRONOS
                    ]
                ),
            ],
            how="vertical_relaxed",
        )
    future = future.with_columns(
        pl.col("horizon")
        .map_elements(lambda h: bands[h][0], return_dtype=pl.Float64)
        .alias("low_ratio"),
        pl.col("horizon")
        .map_elements(lambda h: bands[h][1], return_dtype=pl.Float64)
        .alias("high_ratio"),
        pl.col("horizon")
        .map_elements(lambda h: chosen[h]["status"], return_dtype=pl.Utf8)
        .alias("status"),
    )

    directory.mkdir(parents=True, exist_ok=True)
    score_a.with_columns(pl.lit("A: historia 2024-2025").alias("evaluation")).vstack(
        score_b.with_columns(pl.lit("B: 2026 con boletines").alias("evaluation"))
    ).write_parquet(directory / "entity_scores.parquet")
    future.write_parquet(directory / "entity_forecast.parquet")
    # Error of each horizon's chosen model by entity, in both evaluations.
    by_entity = []
    for label, result in (("A", result_a), ("B", result_b)):
        for h, entry in chosen.items():
            rows = result.filter((pl.col("horizon") == h) & (pl.col("model") == entry["model"]))
            by_entity.append(
                rows.group_by("entity")
                .agg(
                    (
                        (pl.col("predicted") - pl.col("actual")).abs().sum()
                        / pl.col("actual").sum()
                    ).alias("wape"),
                    pl.col("actual").sum().alias("cases"),
                )
                .with_columns(
                    pl.lit(label).alias("evaluation"),
                    pl.lit(h, dtype=pl.Int64).alias("horizon"),
                    pl.lit(entry["model"]).alias("model"),
                )
            )
    pl.concat(by_entity).sort("evaluation", "horizon", "entity").write_parquet(
        directory / "entity_scores_by_entity.parquet"
    )
    historical_shares = municipal_shares(history, *SHARE_YEARS)
    combine_shares(historical_shares, recent_shares).write_parquet(
        directory / "municipal_shares.parquet"
    )
    bulletins.write_parquet(directory / "entity_bulletin_months.parquet")
    summary = {
        "origin": last_bulletin.isoformat(),
        "horizons": {
            str(h): {
                **chosen[h],
                "low_ratio": bands[h][0],
                "high_ratio": bands[h][1],
                "coverage_a": cover_a[h],
                "coverage_b": cover_b[h],
            }
            for h in HORIZONS
        },
        "shares": evaluate_shares(history),
        "shares_2026": {
            "listed": recent_shares.height,
            "historical_split_vs_2026": evaluate_historical_split_2026(
                historical_shares, recent_shares
            ),
        },
        "entities": len(panels_b),
        "tuning": tuning,
        "chronos": pipe is not None,
        "climate_2026": has_2026,
    }
    (directory / "entity_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Entity forecasts from the 2026 bulletins.")
    parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    paths = Paths.from_root()
    summary = run(paths, paths.gold / "forecasts")
    print(json.dumps(summary, ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
