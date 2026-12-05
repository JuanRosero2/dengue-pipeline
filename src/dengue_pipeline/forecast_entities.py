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
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from dengue_pipeline.config import Paths
from dengue_pipeline.forecast_monthly import BASELINES
from dengue_pipeline.models_monthly import (
    CLIMATE_VARIABLES,
    COUNT_FEATURES,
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


def build_panels(history: pl.DataFrame, bulletins: pl.DataFrame | None, last: date) -> list[Panel]:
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
                climate={v: (None,) * len(months) for v in CLIMATE_VARIABLES},
                population=tuple(
                    population.get((entity, min(m.year, last_year))) or None for m in months
                ),
            )
        )
    return panels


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
    panels: Sequence[Panel], first: date, last: date, horizons: Sequence[int] = HORIZONS
) -> pl.DataFrame:
    """Direct forecasts for targets in [first, last]; models retrained at each origin."""
    import numpy as np  # type: ignore[import-untyped,import-not-found,unused-ignore]

    features = list(COUNT_FEATURES)
    frames: list[pl.DataFrame] = []
    for horizon in horizons:
        frames.append(pl.DataFrame(_baseline_rows(panels, horizon, first, last)))
        rows = build_rows(panels, horizon, 0)
        test = rows.filter(
            pl.col("month_start").is_between(first, last) & (pl.col("published") >= MIN_ORIGINS)
        )
        for origin in sorted(test["origin_month"].unique().to_list()):
            train = rows.filter(pl.col("month_start") <= origin)
            batch = test.filter(pl.col("origin_month") == origin)
            for name, factory in MODELS.items():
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
                        pl.lit(name).alias("model"),
                        pl.Series("predicted", np.clip(predicted, 0, None)),
                    )
                )
    return pl.concat(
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


def scores(results: pl.DataFrame) -> pl.DataFrame:
    """MAE, RMSE, WAPE, bias and MASE (MAE over persistence's MAE on the same rows)."""
    error = pl.col("predicted") - pl.col("actual")
    table = results.group_by("horizon", "model").agg(
        error.abs().mean().alias("mae"),
        (error**2).mean().sqrt().alias("rmse"),
        (error.abs().sum() / pl.col("actual").sum()).alias("wape"),
        (error.sum() / pl.col("actual").sum()).alias("bias"),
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
    models = set(MODELS)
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
    panels: Sequence[Panel], horizons: Sequence[int], chosen: Mapping[int, Mapping[str, Any]]
) -> pl.DataFrame:
    """Forecast from the last month of the panels: target = origin + h."""
    import numpy as np  # type: ignore[import-untyped,import-not-found,unused-ignore]

    features = list(COUNT_FEATURES)
    origin_index = len(panels[0].months) - 1
    origin = panels[0].months[origin_index]
    records = []
    for horizon in horizons:
        rows = build_rows(panels, horizon, 0)
        model = MODELS[chosen[horizon]["model"]](features)
        model.fit(rows.select(features).to_numpy().astype(float), rows["actual"].to_numpy())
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
            )
            row = feature_row(extended, origin_index + horizon, origin_index)
            x.append([row[f] if row[f] is not None else math.nan for f in features])
        predicted = np.clip(model.predict(np.array(x, dtype=float)), 0, None)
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
    finally:
        con.close()
    last_bulletin = bulletins["month_start"].max()
    assert isinstance(last_bulletin, date)

    panels_a = build_panels(history, None, LAST_MICRODATA)
    panels_b = build_panels(history, bulletins, last_bulletin)
    result_a = backtest(panels_a, *TEST_A)
    result_b = backtest(panels_b, date(2026, 1, 1), last_bulletin)
    score_a, score_b = scores(result_a), scores(result_b)
    chosen = choose(score_a, score_b)
    # Ranges from both evaluations: A alone covered only 57-76% of 2026's real values.
    bands = ratios(pl.concat([result_a, result_b]), chosen)
    cover_a = coverage(result_a, chosen, bands)
    cover_b = coverage(result_b, chosen, bands)
    future = forecast(panels_b, HORIZONS, chosen).with_columns(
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
    municipal_shares(history, *SHARE_YEARS).write_parquet(directory / "municipal_shares.parquet")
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
        "entities": len(panels_b),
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
