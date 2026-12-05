"""Observed and forecast months for the web page's period selector (``web/demo/forecast.js``).

One file feeds the map, the panels and the reports, so every view shows the same numbers:

* ``timeline``: every month the page can show, January 2016 to the last forecast month.
* ``horizons``: per forecast month, the horizon, model, status ("disponible", "con
  advertencia"), errors in both evaluations and the 80% range (ratios to the forecast), from
  ``forecast_entities``. Months between evaluated horizons are not offered.
* ``muni``: per municipality, ``o`` = observed monthly cases 2016-2025 (symptom onset;
  counts from 1 to 4 written as -1, "menos de 5"), ``f`` = forecast per forecast month (its
  entity's forecast x its 2023-2025 share), ``hr`` = its 2023-2025 hospitalization rate
  and ``pop`` = its 2025 DANE population.
* ``climate``: monthly rain (mm) and mean temperature (°C), 2016-2025, for the 106
  municipalities with Open-Meteo data.
* ``dept`` and ``nation``: observed cases up to the last bulletin (2026 from the INS
  bulletins, which count notifications) and forecasts (sum of their entities).

Run after ``forecast_entities``: ``uv run python -m dengue_pipeline.forecast_web``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from dengue_pipeline.config import Paths
from dengue_pipeline.forecast_entities import (
    FIRST_MONTH,
    LAST_MICRODATA,
    load_districts,
    load_history,
    month_range,
)


def _ym(month: date) -> str:
    return f"{month:%Y-%m}"


def _hide(value: float) -> int:
    """Counts from 1 to 4 are hidden (-1 = "menos de 5"), as in data.js."""
    count = round(value)
    return -1 if 0 < count < 5 else count


def build(paths: Paths, forecasts: Path) -> dict[str, Any]:
    summary = json.loads((forecasts / "entity_summary.json").read_text(encoding="utf-8"))
    future = pl.read_parquet(forecasts / "entity_forecast.parquet")
    shares = pl.read_parquet(forecasts / "municipal_shares.parquet")
    bulletins = pl.read_parquet(forecasts / "entity_bulletin_months.parquet")
    districts = load_districts(paths)
    con = duckdb.connect(str(paths.database), read_only=True)
    try:
        history = load_history(con, set(districts))
        population = dict(
            con.sql("SELECT municipality_code, population_2025 FROM gold.municipalities").fetchall()
        )
        climate = con.sql(
            """
            SELECT municipality_code, month_start, precipitation_mm, mean_temperature_c
            FROM gold.municipality_monthly_climate ORDER BY ALL
            """
        ).pl()
    finally:
        con.close()

    forecast_months = sorted(future["month_start"].unique().to_list())
    last_observed = bulletins["month_start"].max()
    assert isinstance(last_observed, date)
    timeline = month_range(FIRST_MONTH, forecast_months[-1])
    horizons = {
        _ym(month): {"h": h, **summary["horizons"][str(h)]}
        for month, h in future.select("month_start", "horizon").unique().sort("horizon").iter_rows()
    }

    # Municipalities: observed 2016-2025 and their share of the entity forecast.
    observed = {
        (code, month): value
        for code, month, value in history.select(
            "municipality_code", "month_start", "total_cases"
        ).iter_rows()
    }
    by_entity = {
        (e, m): v for e, m, v in future.select("entity", "month_start", "predicted").iter_rows()
    }
    muni: dict[str, dict[str, Any]] = {}
    micro_months = month_range(FIRST_MONTH, LAST_MICRODATA)
    has_source = "share_source" in shares.columns
    sources = (
        dict(shares.select("municipality_code", "share_source").iter_rows()) if has_source else {}
    )
    for code, entity, share, rate in shares.select(
        "municipality_code", "entity", "share", "hospitalization_rate"
    ).iter_rows():
        values = [observed.get((code, m)) for m in micro_months]
        muni[code] = {
            "o": [None if v is None else _hide(v) for v in values],
            "f": [
                None
                if share is None or (entity, m) not in by_entity
                else round(by_entity[(entity, m)] * share, 1)
                for m in forecast_months
            ],
            "hr": None if rate is None else round(rate, 3),
            "pop": population.get(code),
            # 1 = its share of the department comes from the 2026 INS bulletin
            "s26": int(sources.get(code) == "boletín INS 2026"),
        }

    # Departments as the map draws them: the department plus its districts.
    def department(entity: str) -> str:
        return districts.get(entity, entity[:2])

    dept_obs: dict[str, dict[date, float]] = {}
    monthly = history.group_by(
        pl.col("municipality_code").str.slice(0, 2).alias("d"), "month_start"
    ).agg(pl.col("total_cases").sum())
    for d, month, value in monthly.iter_rows():
        dept_obs.setdefault(d, {})[month] = value
    for entity, month, value in bulletins.iter_rows():
        bucket = dept_obs.setdefault(department(entity), {})
        bucket[month] = bucket.get(month, 0.0) + value
    dept_fc: dict[str, dict[date, float]] = {}
    for entity, month, value in future.select("entity", "month_start", "predicted").iter_rows():
        bucket = dept_fc.setdefault(department(entity), {})
        bucket[month] = bucket.get(month, 0.0) + value
    observed_months = month_range(FIRST_MONTH, last_observed)
    dept: dict[str, dict[str, list[Any]]] = {
        d: {
            "o": [None if m not in dept_obs[d] else round(dept_obs[d][m]) for m in observed_months],
            "f": [round(dept_fc.get(d, {}).get(m, 0.0), 1) for m in forecast_months],
        }
        for d in sorted(dept_obs)
        if not d.startswith("01")
    }
    nation = {
        "o": [
            round(sum(v["o"][i] or 0 for v in dept.values())) for i in range(len(observed_months))
        ],
        "f": [round(sum(v["f"][i] for v in dept.values()), 1) for i in range(len(forecast_months))],
    }
    # Observed monthly climate (Open-Meteo, 106 priority municipalities, 2016-2025).
    clim: dict[str, dict[str, list[float | None]]] = {}
    for (code,), group in climate.group_by(["municipality_code"], maintain_order=True):
        by_month = {
            m: (r, t)
            for m, r, t in group.select(
                "month_start", "precipitation_mm", "mean_temperature_c"
            ).iter_rows()
        }
        clim[str(code)] = {
            "r": [None if m not in by_month else round(by_month[m][0], 1) for m in micro_months],
            "t": [None if m not in by_month else round(by_month[m][1], 1) for m in micro_months],
        }
    return {
        "generated": date.today().isoformat(),
        "origin": _ym(last_observed),
        "microdataUntil": _ym(LAST_MICRODATA),
        "timeline": [_ym(m) for m in timeline],
        "observedUntil": _ym(last_observed),
        "forecastMonths": [_ym(m) for m in forecast_months],
        "horizons": horizons,
        "shareError": summary["shares"]["wape"],
        "nation": nation,
        "dept": dept,
        "muni": muni,
        "climate": clim,
    }


def write(paths: Paths, target: Path | None = None) -> Path:
    data = build(paths, paths.gold / "forecasts")
    target = target or paths.root / "web" / "demo" / "forecast.js"
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str)
    target.write_text(f"window.FORECAST={text};\n", encoding="utf-8", newline="\n")
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the period data of the web page.")
    parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    target = write(Paths.from_root())
    print(f"Periodos observados y pronosticados -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
