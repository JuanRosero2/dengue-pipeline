"""Write hospital_history.js: dengue hospitalizations per site, month and year (2016-2025).

Run with ``uv run python web/demo/prepare_hospital_history.py``. Counts from 1 to 4 are
written as -1 ("menos de 5"); months without any record are left out.
"""

from __future__ import annotations

import json
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "data" / "gold" / "facility_monthly_hospitalizations.parquet"
ORIGINS = ROOT / "data" / "gold" / "facility_catchment.parquet"
TARGET = Path(__file__).resolve().parent / "hospital_history.js"


def hide(value: int) -> int:
    return -1 if 0 < value < 5 else value


def build(frame: pl.DataFrame) -> dict[str, dict[str, list[int]]]:
    """Site id -> "AAAA-MM" or "AAAA" -> [hospitalized, severe]."""
    columns = ("dengue_hospitalized", "severe_dengue_hospitalized")
    result: dict[str, dict[str, list[int]]] = {}
    months = frame.group_by("facility_id", pl.col("month_start").dt.strftime("%Y-%m").alias("key"))
    years = frame.group_by("facility_id", pl.col("month_start").dt.strftime("%Y").alias("key"))
    for grouped in (months, years):
        totals = grouped.agg(pl.col(columns).sum()).sort("facility_id", "key")
        for site, key, hospitalized, severe in totals.iter_rows():
            result.setdefault(site, {})[key] = [hide(int(hospitalized)), hide(int(severe))]
    return result


def origins(frame: pl.DataFrame, top: int = 5) -> dict[str, dict[str, list[list[str | int]]]]:
    """Site id -> year -> [[municipality, hospitalized]], the largest first."""
    totals = (
        frame.filter(pl.col("origin_basis") == "ocurrencia", pl.col("origin_in_catalog"))
        .group_by("facility_id", "year", "origin_municipality_code")
        .agg(pl.col("hospitalized").sum())
        .sort(
            ["facility_id", "year", "hospitalized", "origin_municipality_code"],
            descending=[False, False, True, False],
        )
    )
    result: dict[str, dict[str, list[list[str | int]]]] = {}
    for site, year, town, count in totals.iter_rows():
        rows = result.setdefault(site, {}).setdefault(str(year), [])
        if len(rows) < top:
            rows.append([town, hide(int(count))])
    return result


def main() -> None:
    data = build(pl.read_parquet(SOURCE))
    text = json.dumps(data, separators=(",", ":"))
    where = json.dumps(origins(pl.read_parquet(ORIGINS)), separators=(",", ":"))
    TARGET.write_text(
        f"window.HOSPITAL_HISTORY={text};\nwindow.HOSPITAL_ORIGINS={where};\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"{TARGET.name}: {len(data)} sedes, {TARGET.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
