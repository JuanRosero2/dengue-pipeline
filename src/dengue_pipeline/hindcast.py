"""What the product model would have forecast for past months (web/demo/hindcast.js).

For every target month from 2019 the model is retrained with only the months up to its origin
(1 to 3 months before), with the features and settings of the published forecast. The result
is compared with what was observed and with repeating the last known month.

Not a blind test: the model family and its settings were chosen with later data, and the
microdata are the final ones, not what had been reported at the time.

Run (needs ``uv sync --extra ml`` and ``dengue-pipeline run``)::

    uv run python -m dengue_pipeline.hindcast
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from dengue_pipeline import forecast_entities as fe
from dengue_pipeline.config import Paths

FIRST = date(2019, 1, 1)
HORIZONS = (1, 2, 3)
BASELINE = "persistencia"


def summarize(rows: pl.DataFrame, models: dict[int, str]) -> dict[str, Any]:
    """Country and department series (actual, forecast per horizon, baseline per horizon).

    ``rows`` has entity, month_start, horizon, model, actual, predicted. A district counts in
    its department. A month without a forecast stays null, never 0.
    """
    chosen = pl.DataFrame({"horizon": list(models), "chosen": list(models.values())})
    kept = (
        rows.join(chosen, on="horizon")
        .filter((pl.col("model") == pl.col("chosen")) | (pl.col("model") == BASELINE))
        .with_columns(
            pl.col("entity").str.slice(0, 2).alias("dept"),
            pl.when(pl.col("model") == BASELINE)
            .then(pl.lit("b"))
            .otherwise(pl.lit("f"))
            .alias("kind"),
        )
    )
    months = sorted(kept["month_start"].unique().to_list())

    def series(frame: pl.DataFrame) -> dict[str, list[int | None]]:
        totals = frame.group_by("month_start", "horizon", "kind").agg(
            pl.col("actual", "predicted").sum()
        )
        actual: dict[date, float] = {}
        values: dict[str, dict[date, float]] = {}
        for month, horizon, kind, observed, predicted in totals.iter_rows():
            actual[month] = observed
            values.setdefault(f"{kind}{horizon}", {})[month] = predicted
        out: dict[str, list[int | None]] = {
            "actual": [round(actual[m]) if m in actual else None for m in months]
        }
        for key, by_month in sorted(values.items()):
            out[key] = [round(by_month[m]) if m in by_month else None for m in months]
        return out

    return {
        "months": [m.strftime("%Y-%m") for m in months],
        "nation": series(kept),
        "dept": {
            str(code): series(group) for (code,), group in kept.sort("dept").group_by(["dept"])
        },
    }


def run(paths: Paths) -> dict[str, Any]:
    summary = json.loads(
        (paths.gold / "forecasts" / "entity_summary.json").read_text(encoding="utf-8")
    )
    models = {h: str(summary["horizons"][str(h)]["model"]) for h in HORIZONS}
    alpha = float(summary["tuning"]["poisson"]["chosen"]["alpha"])
    if any(not m.startswith("poisson") for m in models.values()):
        raise ValueError(f"hindcast only knows the Poisson models, got {models}")
    con = duckdb.connect(str(paths.database), read_only=True)
    try:
        districts = set(fe.load_districts(paths))
        history = fe.load_history(con, districts)
        bulletins = fe.load_bulletin_months(con)
        climate = fe.load_entity_climate(con, paths, districts)
        enso = fe.load_enso(con)
    finally:
        con.close()
    last = bulletins["month_start"].max()
    assert isinstance(last, date)
    panels = fe.build_panels(history, bulletins, last, climate, enso)
    rows = fe.backtest(
        panels,
        FIRST,
        last,
        HORIZONS,
        with_climate=True,
        factories={"poisson": fe.poisson_factory(alpha)},
    )
    result = summarize(rows, models)
    result["ratios"] = {
        str(h): [summary["horizons"][str(h)][k] for k in ("low_ratio", "high_ratio")]
        for h in HORIZONS
    }
    return result


def write(result: dict[str, Any], target: Path) -> None:
    text = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    target.write_text(f"window.HINDCAST={text};\n", encoding="utf-8", newline="\n")


def main() -> int:
    paths = Paths.from_root()
    result = run(paths)
    write(result, paths.root / "web" / "demo" / "hindcast.js")
    nation, months = result["nation"], result["months"]
    for ym in ("2023-12", "2024-05", "2025-12", "2026-11"):
        i = months.index(ym)
        print(ym, {k: v[i] for k, v in nation.items()})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
