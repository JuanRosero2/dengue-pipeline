"""Municipality -> hospital split (camino A and B) and the web file built from it."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest

from dengue_pipeline import catchment_web, quality

SQL = Path(__file__).resolve().parents[1] / "sql"

BIG = "760010000101"  # 300 beds in the city
SMALL = "760010000202"  # 20 beds in the city
TOWN_SITE = "761090000101"  # 30 beds in the coastal town
MISPLACED = "765200000101"  # coordinates far from its town: the town's point is used

MUNICIPALITIES = pl.DataFrame(
    {
        "municipality_code": ["76001", "76109", "76520", "76834"],
        "municipality_name": ["Ciudad", "Puerto", "Pueblo", "Vereda"],
        "department_code": ["76"] * 4,
        "latitude": [3.45, 3.88, 3.53, 4.08],
        "longitude": [-76.52, -77.03, -76.30, -76.20],
    }
)
FACILITIES = pl.DataFrame(
    {
        "facility_id": [BIG, SMALL, TOWN_SITE, MISPLACED],
        "facility_name": ["Grande", "Pequeña", "Puerto", "Pueblo"],
        "municipality_code": ["76001", "76001", "76109", "76520"],
        "registered_beds": [300, 20, 30, 10],
        "latitude": [3.45, 3.46, 3.88, 9.00],
        "longitude": [-76.53, -76.52, -77.03, -70.00],
        "location_quality": ["precisa", "precisa", "precisa", "lejos del municipio"],
    }
)
# facility_id, year, origin_basis, origin, hospitalized, origin_in_catalog, in_reps_with_beds
CATCHMENT = [
    (BIG, 2024, "ocurrencia", "76001", 8.0, True, True),
    (SMALL, 2025, "ocurrencia", "76001", 4.0, True, True),
    (BIG, 2019, "ocurrencia", "76109", 50.0, True, True),  # outside the window
    (TOWN_SITE, 2024, "ocurrencia", "76109", 3.0, True, True),  # < 10: camino B
]


def _warehouse() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute((SQL / "macros.sql").read_text(encoding="utf-8"))
    con.execute("CREATE SCHEMA gold")
    catchment = pl.DataFrame(
        CATCHMENT,
        schema=[
            "facility_id",
            "year",
            "origin_basis",
            "origin_municipality_code",
            "hospitalized",
            "origin_in_catalog",
            "in_reps_with_beds",
        ],
        orient="row",
    )
    for name, frame in (
        ("facility_catchment", catchment),
        ("health_facilities", FACILITIES),
        ("municipalities", MUNICIPALITIES),
    ):
        con.register(f"{name}_frame", frame)
        con.execute(f"CREATE TABLE gold.{name} AS SELECT * FROM {name}_frame")
    con.execute((SQL / "gold" / "11_municipality_hospital_split.sql").read_text(encoding="utf-8"))
    return con


@pytest.fixture(scope="module")
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    connection = _warehouse()
    yield connection
    connection.close()


def _split(con: duckdb.DuckDBPyConnection, town: str) -> list[tuple[Any, ...]]:
    return con.execute(
        "SELECT facility_id, method, weight FROM gold.municipality_hospital_split "
        "WHERE municipality_code = ? ORDER BY facility_rank",
        [town],
    ).fetchall()


def test_registered_patients_decide_inside_a_city(con: duckdb.DuckDBPyConnection) -> None:
    rows = _split(con, "76001")
    assert [(site, method) for site, method, _ in rows] == [
        (BIG, "según pacientes registrados"),
        (SMALL, "según pacientes registrados"),
    ]
    assert [w for _, _, w in rows] == pytest.approx([8 / 12, 4 / 12])


def test_few_registered_patients_fall_back_to_distance_and_beds(
    con: duckdb.DuckDBPyConnection,
) -> None:
    rows = _split(con, "76109")  # 3 recent patients; the 2019 ones do not count
    assert {method for _, method, _ in rows} == {"estimado"}
    assert len(rows) == 3
    assert rows[0][0] == TOWN_SITE  # the site in town beats the big one 70 km away
    assert sum(w for _, _, w in rows) == pytest.approx(1)


def test_misplaced_sites_use_their_town_point(con: duckdb.DuckDBPyConnection) -> None:
    ((distance,),) = con.execute(
        "SELECT distance_km FROM gold.municipality_hospital_split "
        f"WHERE municipality_code = '76520' AND facility_id = '{MISPLACED}'"
    ).fetchall()
    assert distance == 0  # not ~900 km from its wrong coordinates


def test_every_municipality_gets_a_complete_split(con: duckdb.DuckDBPyConnection) -> None:
    result = quality.hospital_split_complete(con)
    assert result.ok, str(result)
    assert "según pacientes registrados: 1 municipios; estimados: 3" in result.details


def test_web_file_keeps_small_counts_hidden(con: duckdb.DuckDBPyConnection) -> None:
    split = con.sql("SELECT * FROM gold.municipality_hospital_split").pl()
    area = pl.DataFrame(
        {
            "facility_id": [BIG, BIG],
            "origin_municipality_code": ["76001", "76109"],
            "origin_rank": [1, 2],
            "facility_hospitalized": [40, 40],
            "share_of_facility": [0.9, 0.1],
            "small_count": [False, True],
            "in_catchment": [True, True],
            "enough_data": [True, True],
        }
    )
    data = catchment_web.build(area, split, FACILITIES)
    assert data["areas"][BIG] == {"m": "r", "n": 40, "t": [["76001", 90.0], ["76109", None]]}
    # The coastal site has no registered area: it gets the towns where it ranks first.
    assert data["areas"][TOWN_SITE]["m"] == "e"
    assert ["76109", None] in data["areas"][TOWN_SITE]["t"]
    # Every weight is kept, so the page can split a forecast without losing patients.
    assert data["split"]["76001"] == {"m": "r", "w": [[BIG, 0.66667], [SMALL, 0.33333]]}
    for town in data["split"].values():
        assert sum(w for _, w in town["w"]) == pytest.approx(1, abs=1e-4)


def test_web_file_places_sites_only_with_trusted_coordinates(
    con: duckdb.DuckDBPyConnection,
) -> None:
    split = con.sql("SELECT * FROM gold.municipality_hospital_split").pl()
    no_area = pl.DataFrame(
        schema={
            "facility_id": pl.Utf8,
            "origin_municipality_code": pl.Utf8,
            "origin_rank": pl.Int32,
            "facility_hospitalized": pl.Int32,
            "share_of_facility": pl.Float64,
            "small_count": pl.Boolean,
            "in_catchment": pl.Boolean,
            "enough_data": pl.Boolean,
        }
    )
    data = catchment_web.build(no_area, split, FACILITIES)
    assert data["sites"][BIG] == {"n": "Grande", "t": "76001", "b": 300, "r": 1}
    assert data["places"][BIG] == [-76.53, 3.45, 0]
    assert data["places"][MISPLACED] == [None, None, 1]  # drawn at its town's point
