"""Geocode health facilities that REPS places at their municipality's centre (OpenStreetMap).

424 of the 1,819 sites with beds sit on the municipal reference point and 42 lie far from
their municipality, so the map stacks them. This module asks Nominatim (OpenStreetMap; free,
no key, ODbL licence: "© OpenStreetMap contributors") for each one, first by name and then
by address, and **keeps a result only if it falls inside the site's own municipality
polygon** (MGN 2025). Everything else stays as it was and is reported.

Output: ``data/reference/hospitales/geocodificacion_osm.csv`` (committed, so the pipeline
stays offline). Nominatim's policy allows one request per second; results are cached in
the same file, so a second run only asks for what is missing.

Run (needs internet, about 15 minutes the first time)::

    uv run python -m dengue_pipeline.extract.geocode
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl

from dengue_pipeline.config import Paths

log = logging.getLogger(__name__)

URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "health-facility-geocoder/1.0 (open data research)"
#: Sites to geocode, by gold.health_facilities.location_quality.
TARGETS = ("centro del municipio", "lejos del municipio", "sin coordenadas", "punto genérico")
FIELDS = (
    "facility_id",
    "municipality_code",
    "status",
    "latitude",
    "longitude",
    "query",
    "osm_name",
    "geocoded_at",
)

Ring = list[tuple[float, float]]
Searcher = Callable[[str], list[dict[str, Any]]]


def _search(query: str) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode(
        {"q": query, "format": "jsonv2", "countrycodes": "co", "limit": "5"}
    )
    request = urllib.request.Request(f"{URL}?{params}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data: list[dict[str, Any]] = json.load(response)
    except (urllib.error.URLError, TimeoutError) as error:
        # A rejected query (e.g. an address Nominatim cannot parse) is "no result", not a stop.
        log.warning("Nominatim rejected %r: %s", query, error)
        data = []
    time.sleep(1.1)  # Nominatim usage policy: at most one request per second
    return data


def load_polygons(geojson: Path) -> dict[str, list[list[Ring]]]:
    """Municipality code -> polygons, each a list of rings (outer ring first)."""
    data = json.loads(geojson.read_text(encoding="utf-8"))
    polygons: dict[str, list[list[Ring]]] = {}
    for feature in data["features"]:
        code = str(feature["properties"]["MPIO_CDPMP"])
        geometry = feature["geometry"]
        parts = (
            [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
        )
        polygons[code] = [
            [[(float(x), float(y)) for x, y in ring] for ring in part] for part in parts
        ]
    return polygons


def _in_ring(lon: float, lat: float, ring: Ring) -> bool:
    inside = False
    j = len(ring) - 1
    for i, (xi, yi) in enumerate(ring):
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def inside(lon: float, lat: float, polygons: list[list[Ring]]) -> bool:
    """Point in a (multi)polygon, holes excluded."""
    for rings in polygons:
        if (
            rings
            and _in_ring(lon, lat, rings[0])
            and not any(_in_ring(lon, lat, hole) for hole in rings[1:])
        ):
            return True
    return False


#: Nominatim place_rank: 26-27 streets, 28-30 buildings and points of interest.
MIN_PLACE_RANK = 26


def precise(hit: dict[str, Any]) -> bool:
    """A street, building or named place; not a municipality, region or country."""
    return int(hit.get("place_rank", 0)) >= MIN_PLACE_RANK and hit.get("category") not in (
        "boundary",
        "place",
    )


def queries(name: str, address: str | None, town: str, department: str) -> list[str]:
    """Name first (hospitals are often mapped as named places), then the address."""
    result = [f"{name}, {town}, {department}, Colombia"]
    if address:
        result.append(f"{address}, {town}, {department}, Colombia")
    return result


def geocode_site(
    site: dict[str, Any], polygons: list[list[Ring]] | None, search: Searcher
) -> dict[str, Any]:
    """First result inside the site's municipality, or a status saying why there is none."""
    status = "sin resultado"
    for query in queries(
        site["facility_name"], site["address"], site["municipality_name"], site["department_name"]
    ):
        for hit in search(query):
            if not precise(hit):
                continue  # a town or region is just another centre point
            lat, lon = float(hit["lat"]), float(hit["lon"])
            if polygons is not None and inside(lon, lat, polygons):
                return {
                    "status": "ubicada",
                    "latitude": round(lat, 6),
                    "longitude": round(lon, 6),
                    "query": query,
                    "osm_name": hit.get("display_name", ""),
                }
            status = "fuera del municipio"
    return {"status": status, "latitude": None, "longitude": None, "query": "", "osm_name": ""}


def _read_cache(path: Path) -> dict[str, dict[str, str]]:
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8", newline="") as handle:
        return {row["facility_id"]: row for row in csv.DictReader(handle)}


def run(paths: Paths, *, search: Searcher = _search, limit: int | None = None) -> Path:
    gold = paths.gold
    facilities = pl.read_parquet(gold / "health_facilities.parquet")
    towns = pl.read_parquet(gold / "municipalities.parquet").select(
        "municipality_code", "department_name"
    )
    sites = (
        facilities.filter(pl.col("location_quality").is_in(TARGETS))
        .join(towns, on="municipality_code", how="left")
        .sort("facility_id")
    )
    polygons = load_polygons(paths.municipality_boundaries)
    target = paths.hospitals / "geocodificacion_osm.csv"
    cache = _read_cache(target)
    # Keep every cached answer, also for sites that are no longer targets: a site placed by
    # OpenStreetMap becomes "precisa" and stops being a target, but its coordinates still
    # come from this file. Dropping it would lose the location on the next run.
    rows: list[dict[str, Any]] = list(cache.values())
    asked = 0
    for site in sites.iter_rows(named=True):
        if site["facility_id"] in cache:
            continue
        if limit is not None and asked >= limit:
            continue
        asked += 1
        result = geocode_site(site, polygons.get(site["municipality_code"]), search)
        rows.append(
            {
                "facility_id": site["facility_id"],
                "municipality_code": site["municipality_code"],
                **result,
                "geocoded_at": datetime.now(UTC).date().isoformat(),
            }
        )
        log.info("%s %s: %s", site["facility_id"], site["facility_name"], result["status"])
        if asked % 20 == 0:
            _write(target, rows)  # keep progress if the service stops answering
    _write(target, rows)
    return target


def _write(target: Path, rows: list[dict[str, Any]]) -> None:
    ordered = sorted(rows, key=lambda r: r["facility_id"])
    with target.open("w", encoding="utf-8", newline="\n") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(ordered)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Geocode sites placed at the town centre (OSM).")
    parser.add_argument("--limit", type=int, default=None, help="Ask at most this many sites.")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    target = run(Paths.from_root(), limit=args.limit)
    statuses = pl.read_csv(target, infer_schema_length=0)["status"].value_counts(sort=True)
    print(f"{target}\n{statuses}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
