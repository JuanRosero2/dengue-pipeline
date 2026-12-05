"""Catchment areas and the municipality -> hospital split, for the web map.

Reads two exported gold tables (``facility_catchment_area`` and
``municipality_hospital_split``), so it needs only ``dengue-pipeline run``, never the
microdata. Writes ``web/demo/catchment.js``:

* ``areas``: per site id, ``m`` = ``"r"`` (según pacientes registrados: the municipalities
  with 80% of its hospitalized patients, with their percentage) or ``"e"`` (estimado: the
  municipalities whose main hospital it is in the split), and ``t`` = ``[code, percent]``.
  A percentage built on fewer than 5 patients is ``null`` ("menos de 5").
* ``split``: per municipality, ``m`` as above and ``w`` = its top hospitals as
  ``[site id, percent]``; ``o`` is the percentage left for the rest.
* ``names``: the name of every site listed in ``split``.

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

#: Hospitals listed per municipality; the rest are summed in ``o``.
TOP_HOSPITALS = 5
REGISTERED = "según pacientes registrados"


def _percent(value: float) -> float:
    return round(value * 100, 1)


def build(area: pl.DataFrame, split: pl.DataFrame) -> dict[str, Any]:
    """Assemble the web payload from the two gold tables."""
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

    towns: dict[str, dict[str, Any]] = {}
    ordered = split.sort("municipality_code", "facility_rank")
    for (code,), rows in ordered.group_by("municipality_code", maintain_order=True):
        top = rows.head(TOP_HOSPITALS)
        rest = 1 - float(top["weight"].sum())
        towns[str(code)] = {
            "m": "r" if rows["method"][0] == REGISTERED else "e",
            "w": [
                [site, _percent(w)] for site, w in top.select("facility_id", "weight").iter_rows()
            ],
            "o": max(_percent(rest), 0.0),
        }
    # Names of every site the split mentions: some notified no case in the last year and are
    # not in data.js.
    names = dict(
        split.select("facility_id", "facility_name").unique().sort("facility_id").iter_rows()
    )
    used = {site for town in towns.values() for site, _ in town["w"]}
    return {
        "period": "2023-2025",
        "areas": dict(sorted(areas.items())),
        "split": towns,
        "names": {site: names[site] for site in sorted(used)},
    }


def write(paths: Paths, target: Path | None = None) -> Path:
    area = pl.read_parquet(paths.gold / "facility_catchment_area.parquet")
    split = pl.read_parquet(paths.gold / "municipality_hospital_split.parquet")
    data = build(area, split)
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
