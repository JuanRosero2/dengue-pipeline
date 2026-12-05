"""Catchment areas and the municipality -> hospital split, for the web map.

Reads three exported gold tables (``facility_catchment_area``,
``municipality_hospital_split`` and ``health_facilities``), so it needs only
``dengue-pipeline run``, never the microdata. Writes ``web/demo/catchment.js``:

* ``areas``: per site id, ``m`` = ``"r"`` (según pacientes registrados: the municipalities
  with 80% of its hospitalized patients, with their percentage) or ``"e"`` (estimado: the
  municipalities whose main hospital it is in the split), and ``t`` = ``[code, percent]``.
  A percentage built on fewer than 5 patients is ``null`` ("menos de 5").
* ``split``: per municipality, ``m`` as above and ``w`` = every hospital that receives its
  patients as ``[site id, weight]``, largest first. Weights add up to 1, so the page turns
  each municipality's expected cases into expected cases per hospital without losing any.
* ``sites``: every site with beds: ``n`` name, ``t`` municipality, ``b`` installed beds and
  ``r`` = 1 when it receives patients in ``split``. Sites that notified no case in the last
  year are missing from ``data.js``; the page adds them from here.
* ``places``: every site with beds: ``[lon, lat, approximate]``. ``approximate`` is 1 when
  the point is the municipality's reference point; ``[null, null, 1]`` when REPS puts the
  site far from its town or gives no coordinates (the page uses the town's point). These
  coordinates include the OpenStreetMap geocoding and are the only ones the map uses.

Run: ``uv run python -m dengue_pipeline.catchment_web``.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import polars as pl

from dengue_pipeline.config import Paths

REGISTERED = "según pacientes registrados"
#: Coordinates the map can trust; the rest are drawn at the municipality's point.
GOOD_LOCATION = ("precisa", "centro del municipio")


def _percent(value: float) -> float:
    return round(value * 100, 1)


def _areas(area: pl.DataFrame, split: pl.DataFrame) -> dict[str, dict[str, Any]]:
    areas: dict[str, dict[str, Any]] = {}
    inside = area.filter(pl.col("enough_data") & pl.col("in_catchment")).sort(
        "facility_id", "origin_rank"
    )
    for (site,), rows in inside.group_by("facility_id", maintain_order=True):
        areas[str(site)] = {
            "m": "r",
            "n": int(rows["facility_hospitalized"][0]),
            "t": [
                [code, None if small else _percent(share)]
                for code, share, small in rows.select(
                    "origin_municipality_code", "share_of_facility", "small_count"
                ).iter_rows()
            ],
        }
    # Sites without enough registered patients: the municipalities they serve first.
    main = split.filter(pl.col("facility_rank") == 1).sort("facility_id", "municipality_code")
    for (site,), rows in main.group_by("facility_id", maintain_order=True):
        if str(site) not in areas:
            areas[str(site)] = {
                "m": "e",
                "t": [[code, None] for code in rows["municipality_code"].to_list()],
            }
    return dict(sorted(areas.items()))


def build(area: pl.DataFrame, split: pl.DataFrame, facilities: pl.DataFrame) -> dict[str, Any]:
    """Assemble the web payload from the gold tables."""
    towns: dict[str, dict[str, Any]] = {}
    ordered = split.sort("municipality_code", "facility_rank")
    for (code,), rows in ordered.group_by("municipality_code", maintain_order=True):
        towns[str(code)] = {
            "m": "r" if rows["method"][0] == REGISTERED else "e",
            "w": [
                [site, round(w, 5)] for site, w in rows.select("facility_id", "weight").iter_rows()
            ],
        }
    used = {town_site for town in towns.values() for town_site, _ in town["w"]}
    sites: dict[str, dict[str, Any]] = {}
    places: dict[str, list[Any]] = {}
    for site, name, town, lat, lon, beds, quality in (
        facilities.sort("facility_id")
        .select(
            "facility_id",
            "facility_name",
            "municipality_code",
            "latitude",
            "longitude",
            "registered_beds",
            "location_quality",
        )
        .iter_rows()
    ):
        # Far from its town or without coordinates: the page draws it at the town's point.
        usable = quality in GOOD_LOCATION and lat is not None and lon is not None
        approximate = quality != "precisa"
        places[site] = (
            [round(lon, 5), round(lat, 5), int(approximate)] if usable else [None, None, 1]
        )
        # Every site with beds, so the map shows all of them, not only those with patients.
        sites[site] = {"n": name, "t": town, "b": beds, "r": int(site in used)}
    return {
        "period": "2023-2025",
        "areas": _areas(area, split),
        "split": towns,
        "sites": sites,
        "places": places,
    }


def write(paths: Paths, target: Path | None = None) -> Path:
    data = build(
        pl.read_parquet(paths.gold / "facility_catchment_area.parquet"),
        pl.read_parquet(paths.gold / "municipality_hospital_split.parquet"),
        pl.read_parquet(paths.gold / "health_facilities.parquet"),
    )
    target = target or paths.root / "web" / "demo" / "catchment.js"
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    target.write_text(f"window.CATCHMENT={text};\n", encoding="utf-8", newline="\n")
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the catchment data of the web map.")
    parser.parse_args(argv)
    target = write(Paths.from_root())
    print(f"Áreas de alcance y reparto por municipio -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
