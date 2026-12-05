"""Aggregated figures for the web demo: hospital metrics, trends and model quality.

Only totals leave this module: counts from 1 to 4 are hidden and percentages are omitted
for hospitals with few cases. Hospital figures describe the institution that *notified*
each case. Needs the national SIVIGILA Parquet and the backtest CSV written by
``dengue_pipeline.stacking --climate --out``.

Run: ``uv run python -m dengue_pipeline.report_data --cases <parquet> --backtest <csv>``.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import polars as pl
from threadpoolctl import threadpool_limits

from dengue_pipeline import stacking as models
from dengue_pipeline import transform
from dengue_pipeline.config import Paths

Array = Any

HIDDEN = -1  # a count from 1 to 4
MIN_FOR_PERCENTAGES = 20
TREND_STEP = 0.15
CHOSEN = {1: "stacking", 2: "poisson"}  # best model per horizon in the backtest
HISTORY_MONTHS = 24  # origins used to learn the stacking weights


def hide(count: float) -> int:
    """Hide small counts.

    >>> [hide(0), hide(3), hide(5)]
    [0, -1, 5]
    """
    return HIDDEN if 0 < count < 5 else round(count)


def trend(expected: float, recent: float) -> str:
    """Compare the expected monthly level with the last observed one.

    >>> [trend(130, 100), trend(100, 100), trend(70, 100), trend(3, 2)]
    ['sube', 'estable', 'baja', 'pocos']
    """
    if max(expected, recent) < 5:
        return "pocos"
    change = expected / max(recent, 1.0) - 1
    if change > TREND_STEP:
        return "sube"
    return "baja" if change < -TREND_STEP else "estable"


def next_months(panel: models.Panel) -> tuple[Array, list[date]]:
    """Forecast the two months after the last observed one, shape (units, 2)."""
    last = len(panel.months) - 1
    # One month ahead: stacking, with weights learned from the latest observed targets.
    past = range(last - HISTORY_MONTHS, last)
    predictions = [
        np.column_stack([models._FORECASTERS[n](panel, o, 1) for n in models.BASE_MODELS])
        for o in past
    ]
    weights = models.stacking_weights(
        np.vstack(predictions), np.concatenate([panel.cases[:, o + 1] for o in past])
    )
    current = np.column_stack([models._FORECASTERS[n](panel, last, 1) for n in models.BASE_MODELS])
    result = np.column_stack([current @ weights, models.poisson(panel, last, 2)])
    end = panel.months[-1]
    months = [
        date(end.year + (end.month - 1 + h) // 12, (end.month - 1 + h) % 12 + 1, 1) for h in (1, 2)
    ]
    return np.maximum(result, 0.0), months


def evaluate(backtest: pl.DataFrame, panel: models.Panel) -> dict[str, Any]:
    """Error, improvement over persistence, outbreak detection and range coverage.

    An outbreak month has at least 5 cases and more than the 75th percentile of the same
    calendar month in earlier years of that municipality.
    """
    column = {month: i for i, month in enumerate(panel.months)}
    row = {unit: i for i, unit in enumerate(panel.units)}
    thresholds = {}
    for month, j in column.items():
        earlier = list(range(j - 12, -1, -12))
        if earlier:
            thresholds[month] = np.maximum(np.percentile(panel.cases[:, earlier], 75, axis=1), 4.0)
    limit = pl.Series(
        [
            float(thresholds[m][row[u]])
            for u, m in zip(backtest["municipality_code"], backtest["target_month"], strict=True)
        ]
    )
    data = backtest.with_columns(limit.alias("limit")).with_columns(
        outbreak=pl.col("actual") > pl.col("limit"),
        alarm=pl.col("predicted") > pl.col("limit"),
        error=(pl.col("predicted") - pl.col("actual")).abs(),
        residual=pl.col("actual").log1p() - pl.col("predicted").log1p(),
    )
    result: dict[str, Any] = {}
    for horizon, model in CHOSEN.items():
        chosen = data.filter((pl.col("horizon") == horizon) & (pl.col("model") == model))
        base = data.filter((pl.col("horizon") == horizon) & (pl.col("model") == "persistence"))
        scores: dict[str, Any] = {"model": model}
        for name, frame in (("chosen", chosen), ("persistence", base)):
            hits = frame.filter("outbreak", "alarm").height
            scores[name] = {
                "mae": frame.select(pl.col("error").mean()).item(),
                "relative_error": frame.select(
                    pl.col("error").sum() / pl.col("actual").sum()
                ).item(),
                "detected": hits / max(frame.filter("outbreak").height, 1),
                "false_alarms": 1 - hits / max(frame.filter("alarm").height, 1),
            }
        scores["outbreaks"] = chosen.filter("outbreak").height
        # 80 % range: learned on 2022-2023, checked on 2024-2025.
        busy = chosen.filter(pl.col("predicted") >= 5)
        early = busy.filter(pl.col("target_month") < date(2024, 1, 1))["residual"]
        late = busy.filter(pl.col("target_month") >= date(2024, 1, 1))["residual"]
        low, high = early.quantile(0.1), early.quantile(0.9)
        assert low is not None
        assert high is not None
        scores["coverage"] = float(late.is_between(low, high).sum() / max(late.len(), 1))
        scores["low"], scores["high"] = low, high
        result[str(horizon)] = scores
    return result


def hospital_metrics(cases: Path, facilities: Path, year: int) -> list[dict[str, Any]]:
    """Totals per REPS site with beds, for the cases it notified in ``year``."""
    paths = Paths.from_root()
    con = duckdb.connect()
    transform.register_macros(con, paths.sql)
    source = cases.as_posix().replace("'", "''")
    sites = facilities.as_posix().replace("'", "''")
    con.execute(
        f"""
        CREATE TEMP TABLE c AS
        SELECT trim(cod_pre::VARCHAR) || lpad(trim(cod_sub::VARCHAR), 2, '0') AS facility_id,
               municipality_code(cod_dpto_o, cod_mun_o) AS origin,
               cast(ano AS INTEGER) AS epi_year,
               clean_code(cod_eve) = '220' AS severe,
               clean_code(pac_hos) = '1' AS admitted,
               clean_code(tip_cas) = '3' AS lab,
               CASE WHEN clean_code(uni_med) = '1' THEN try_cast(edad AS INTEGER) ELSE 0 END AS age,
               upper(trim(sexo)) = 'F' AS female,
               parse_date_text(fec_not) AS notified,
               date_diff('day', parse_date_text(ini_sin), parse_date_text(fec_not)) AS delay
        FROM read_parquet('{source}')
        WHERE clean_code(cod_eve) IN ('210', '220')
          AND upper(clean_code(coalesce(ajuste, '0'))) NOT IN ('6', 'D')
          AND cast(ano AS INTEGER) BETWEEN {year - 1} AND {year}
        """
    ).fetchall()
    con.execute(
        f"CREATE TEMP TABLE f AS SELECT * FROM read_parquet('{sites}') WHERE registered_beds > 0"
    ).fetchall()
    rows = con.execute(
        f"""
        SELECT f.facility_id, any_value(f.facility_name), any_value(f.municipality_code),
               any_value(f.latitude), any_value(f.longitude), any_value(f.registered_beds),
               any_value(f.care_level), count(*), avg(severe::INT), avg(admitted::INT),
               avg(lab::INT), avg(female::INT),
               median(delay) FILTER (WHERE delay BETWEEN 0 AND 60),
               count(*) FILTER (WHERE age < 5),
               count(*) FILTER (WHERE age BETWEEN 5 AND 14),
               count(*) FILTER (WHERE age BETWEEN 15 AND 44),
               count(*) FILTER (WHERE age BETWEEN 45 AND 64),
               count(*) FILTER (WHERE age >= 65)
        FROM c JOIN f USING (facility_id)
        WHERE epi_year = {year} AND f.latitude IS NOT NULL
        GROUP BY f.facility_id ORDER BY f.facility_id
        """
    ).fetchall()
    monthly: dict[str, list[int]] = defaultdict(lambda: [0] * 12)
    for code, month, total in con.execute(
        f"SELECT facility_id, month(notified), count(*) FROM c "
        f"WHERE epi_year = {year} AND year(notified) = {year} GROUP BY ALL"
    ).fetchall():
        monthly[code][month - 1] = total
    origins: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for code, origin, total in con.execute(
        f"SELECT facility_id, origin, count(*) AS n FROM c WHERE epi_year = {year} "
        "GROUP BY ALL ORDER BY facility_id, n DESC, origin"
    ).fetchall():
        origins[code].append((origin, total))
    con.close()

    result = []
    for code, name, town, lat, lon, beds, level, total, *rest in rows:
        severe, admitted, lab, female, delay, *ages = rest
        enough = total >= MIN_FOR_PERCENTAGES
        result.append(
            {
                "id": code,
                "n": name,
                "town": town,
                "p": [round(lon, 5), round(lat, 5)],
                "beds": beds,
                "level": level,
                "cases": hide(total),
                "severe": round(severe, 3) if enough else None,
                "admitted": round(admitted, 3) if enough else None,
                "lab": round(lab, 3) if enough else None,
                "female": round(female, 3) if enough else None,
                "delay": delay if enough else None,
                "ages": [hide(a) for a in ages] if enough else None,
                "monthly": [hide(v) for v in monthly[code]],
                "origins": [[o, hide(n)] for o, n in origins[code][:5]],
            }
        )
    return result


def expected_per_site(
    towns: dict[str, dict[str, Any]], split: pl.DataFrame
) -> dict[str, tuple[list[float], float]]:
    """Expected and recent cases per site from ``gold.municipality_hospital_split``.

    Each municipality's expected (``next``) and recent cases are split among sites with its
    weights, which add up to 1: hospitals add up to their municipalities and no patient is
    counted twice. The same split the web map shows (catchment.js).
    """
    result: dict[str, tuple[list[float], float]] = {}
    for code, site, weight in split.select(
        "municipality_code", "facility_id", "weight"
    ).iter_rows():
        town = towns.get(code)
        if town is None:
            continue
        ahead, before = result.get(site, ([0.0] * len(town["next"]), 0.0))
        result[site] = (
            [a + weight * v for a, v in zip(ahead, town["next"], strict=True)],
            before + weight * town["recent"],
        )
    return result


def build(cases: Path, backtest_csv: Path) -> dict[str, Any]:
    """Assemble everything the demo shows."""
    paths = Paths.from_root()
    gold = paths.root / "data" / "gold"
    panel = models.load_panel(
        cases,
        catalog=paths.divipola_national,
        population=gold / "municipality_population.parquet",
        climate=gold / "municipality_monthly_climate.parquet",
    )
    backtest = pl.read_csv(
        backtest_csv, schema_overrides={"municipality_code": pl.Utf8}, try_parse_dates=True
    )
    quality = evaluate(backtest, panel)
    with threadpool_limits(limits=2):
        expected, months = next_months(panel)
    recent = panel.cases[:, -3:].mean(axis=1)
    towns: dict[str, dict[str, Any]] = {
        unit: {
            "next": [round(float(v), 1) for v in expected[i]],
            "recent": round(float(recent[i]), 1),
            "trend": trend(float(expected[i].mean()), float(recent[i])),
        }
        for i, unit in enumerate(panel.units)
    }
    hospitals = hospital_metrics(cases, gold / "health_facilities.parquet", panel.months[-1].year)
    per_site = expected_per_site(
        towns, pl.read_parquet(gold / "municipality_hospital_split.parquet")
    )
    for hospital in hospitals:
        ahead, before = per_site.get(hospital["id"], ([0.0, 0.0], 0.0))
        hospital["next"] = [round(v, 1) for v in ahead]
        hospital["trend"] = trend(sum(ahead) / 2, before)
    for town in towns.values():
        del town["recent"]  # an observed count: small ones must not leave this module
    return {
        "dataUntil": f"{panel.months[-1]:%Y-%m}",
        "months": [f"{m:%Y-%m}" for m in months],
        "towns": towns,
        "hospitals": hospitals,
        "quality": quality,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the aggregated data of the web demo.")
    parser.add_argument("--cases", type=Path, required=True, help="National SIVIGILA Parquet.")
    parser.add_argument("--backtest", type=Path, required=True, help="Backtest CSV with climate.")
    args = parser.parse_args(argv)
    data = build(args.cases, args.backtest)
    target = Paths.from_root().root / "web" / "demo" / "data.js"
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    target.write_text(f"window.DATA={text};\n", encoding="utf-8", newline="\n")
    print(f"{len(data['hospitals'])} hospitales, {len(data['towns'])} municipios -> {target}")
    print(json.dumps(data["quality"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
