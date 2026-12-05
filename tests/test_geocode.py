"""OpenStreetMap geocoding of sites REPS places at the town centre: strict acceptance rules."""

from __future__ import annotations

from typing import Any

from dengue_pipeline.extract import geocode

SQUARE = [[[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0)]]]
WITH_HOLE = [
    [
        [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0)],
        [(4.0, 4.0), (6.0, 4.0), (6.0, 6.0), (4.0, 6.0), (4.0, 4.0)],
    ]
]
SITE = {
    "facility_name": "Hospital San Rafael",
    "address": "CL 5 # 3-20",
    "municipality_name": "Pueblo",
    "department_name": "Valle",
}


def test_point_in_polygon_respects_holes() -> None:
    assert geocode.inside(5.0, 5.0, SQUARE)
    assert not geocode.inside(11.0, 5.0, SQUARE)
    assert not geocode.inside(5.0, 5.0, WITH_HOLE)  # inside the hole
    assert geocode.inside(2.0, 2.0, WITH_HOLE)


def test_only_street_or_building_results_count() -> None:
    assert geocode.precise({"place_rank": 30, "category": "amenity"})
    assert not geocode.precise({"place_rank": 16, "category": "boundary"})  # a municipality
    assert not geocode.precise({"place_rank": 28, "category": "place"})


def _searcher(hits: dict[str, list[dict[str, Any]]]) -> Any:
    asked: list[str] = []

    def search(query: str) -> list[dict[str, Any]]:
        asked.append(query)
        return hits.get(query, [])

    search.asked = asked  # type: ignore[attr-defined]
    return search


def test_a_town_centre_answer_is_rejected_and_the_address_is_tried() -> None:
    by_name, by_address = geocode.queries(
        SITE["facility_name"], SITE["address"], SITE["municipality_name"], SITE["department_name"]
    )
    search = _searcher(
        {
            by_name: [{"lat": "5", "lon": "5", "place_rank": 16, "category": "boundary"}],
            by_address: [{"lat": "3", "lon": "4", "place_rank": 26, "category": "highway"}],
        }
    )
    result = geocode.geocode_site(SITE, SQUARE, search)
    assert result["status"] == "ubicada"
    assert (result["latitude"], result["longitude"]) == (3.0, 4.0)
    assert search.asked == [by_name, by_address]


def test_a_point_outside_the_municipality_is_never_accepted() -> None:
    by_name = geocode.queries(
        SITE["facility_name"], None, SITE["municipality_name"], SITE["department_name"]
    )[0]
    search = _searcher(
        {by_name: [{"lat": "50", "lon": "50", "place_rank": 30, "category": "amenity"}]}
    )
    result = geocode.geocode_site({**SITE, "address": None}, SQUARE, search)
    assert result["status"] == "fuera del municipio"
    assert result["latitude"] is None


def test_rerun_keeps_sites_already_placed(tmp_path: Any, monkeypatch: Any) -> None:
    """A site placed by OSM stops being a target; its cached answer must survive a rerun."""
    import polars as pl

    from dengue_pipeline.config import Paths

    paths = Paths.from_root(tmp_path)
    paths.gold.mkdir(parents=True)
    paths.hospitals.mkdir(parents=True)
    pl.DataFrame(
        {
            "facility_id": ["A", "B"],
            "municipality_code": ["76001", "76001"],
            "facility_name": ["Clínica A", "Clínica B"],
            "address": ["", ""],
            "municipality_name": ["SANTIAGO DE CALI", "SANTIAGO DE CALI"],
            "location_quality": ["precisa", "centro del municipio"],
        }
    ).write_parquet(paths.gold / "health_facilities.parquet")
    pl.DataFrame({"municipality_code": ["76001"], "department_name": ["VALLE"]}).write_parquet(
        paths.gold / "municipalities.parquet"
    )
    cached = {
        "facility_id": "A",
        "municipality_code": "76001",
        "status": "ubicada",
        "latitude": "3.4",
        "longitude": "-76.5",
        "query": "q",
        "osm_name": "n",
        "geocoded_at": "2026-12-05",
    }
    geocode._write(paths.hospitals / "geocodificacion_osm.csv", [cached])
    monkeypatch.setattr(geocode, "load_polygons", lambda _path: {})

    def search(_query: str) -> list[dict[str, Any]]:
        return []

    target = geocode.run(paths, search=search)
    rows = pl.read_csv(target, infer_schema_length=0)
    assert rows["facility_id"].to_list() == ["A", "B"]  # A kept although it is not a target
    assert rows.filter(pl.col("facility_id") == "A")["status"].item() == "ubicada"
