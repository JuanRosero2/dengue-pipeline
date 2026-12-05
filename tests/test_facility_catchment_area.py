"""The 80% catchment area of each hospital, built on gold.facility_catchment (T07)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest

from dengue_pipeline import quality

AREA_SQL = Path(__file__).resolve().parents[1] / "sql" / "gold" / "10_facility_catchment_area.sql"

HOSPITAL_A = "760010000101"
HOSPITAL_B = "760010000202"
NO_BEDS = "769990000101"

# facility_id, year, origin_basis, origin, hospitalized, origin_in_catalog, in_reps_with_beds
Row = tuple[str, int, str, str, float, bool, bool]
CATCHMENT: list[Row] = [
    (HOSPITAL_A, 2023, "ocurrencia", "76001", 30, True, True),
    (HOSPITAL_A, 2025, "ocurrencia", "76001", 30, True, True),
    (HOSPITAL_A, 2024, "ocurrencia", "76109", 15, True, True),
    (HOSPITAL_A, 2024, "ocurrencia", "76111", 10, True, True),
    (HOSPITAL_A, 2024, "ocurrencia", "76520", 10, True, True),
    (HOSPITAL_A, 2024, "ocurrencia", "76834", 5, True, True),
    (HOSPITAL_A, 2019, "ocurrencia", "76834", 100, True, True),  # outside 2023-2025
    (HOSPITAL_A, 2024, "ocurrencia", "01840", 3, False, True),  # imported
    (HOSPITAL_A, 2024, "residencia", "76364", 90, True, True),  # other basis
    (HOSPITAL_B, 2024, "ocurrencia", "76001", 5, True, True),
    (HOSPITAL_B, 2024, "ocurrencia", "76109", 2, True, True),
    (NO_BEDS, 2024, "ocurrencia", "76109", 50, True, False),
]


def _warehouse(rows: list[Row]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("CREATE SCHEMA gold")
    catchment = pl.DataFrame(
        rows,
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
    ).with_columns(
        pl.col("year").cast(pl.Int32),
        pl.col("hospitalized").cast(pl.Float64),
        ("Municipio " + pl.col("origin_municipality_code")).alias("origin_municipality_name"),
    )
    facilities = pl.DataFrame(
        {
            "facility_id": [HOSPITAL_A, HOSPITAL_B],
            "facility_name": ["Hospital A", "Clínica B"],
            "municipality_code": ["76001", "76001"],
            "care_level": ["3", "2"],
            "registered_beds": [200, 40],
            "latitude": [3.45, 3.44],
            "longitude": [-76.53, -76.52],
        }
    )
    con.register("catchment_frame", catchment)
    con.register("facilities_frame", facilities)
    con.execute("CREATE TABLE gold.facility_catchment AS SELECT * FROM catchment_frame")
    con.execute("CREATE TABLE gold.health_facilities AS SELECT * FROM facilities_frame")
    con.execute(AREA_SQL.read_text(encoding="utf-8"))
    return con


@pytest.fixture(scope="module")
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    connection = _warehouse(CATCHMENT)
    yield connection
    connection.close()


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[tuple[Any, ...]]:
    return con.execute(sql).fetchall()


def test_area_reaches_80_percent_including_the_crossing_municipality(
    con: duckdb.DuckDBPyConnection,
) -> None:
    rows = _rows(
        con,
        f"""
        SELECT origin_municipality_code, hospitalized, cumulative_share, in_catchment
        FROM gold.facility_catchment_area WHERE facility_id = '{HOSPITAL_A}'
        ORDER BY origin_rank
        """,
    )
    # 100 hospitalized in 2023-2025: 60 + 15 = 75 %; 76111 crosses 80 % and enters.
    # 76111 and 76520 tie at 10: the lower code goes first, so the area is stable.
    assert [(code, n, inside) for code, n, _, inside in rows] == [
        ("76001", 60, True),
        ("76109", 15, True),
        ("76111", 10, True),
        ("76520", 10, False),
        ("76834", 5, False),
    ]
    assert rows[2][2] == pytest.approx(0.85)


def test_only_recent_occurrence_from_colombia_is_counted(con: duckdb.DuckDBPyConnection) -> None:
    ((total, origins),) = _rows(
        con,
        f"""
        SELECT any_value(facility_hospitalized), list(origin_municipality_code)
        FROM gold.facility_catchment_area WHERE facility_id = '{HOSPITAL_A}'
        """,
    )
    assert total == 100  # not 200 (2019), 103 (abroad) nor 190 (residence)
    assert "01840" not in origins
    assert "76364" not in origins


def test_small_sites_are_flagged_and_sites_without_beds_are_left_out(
    con: duckdb.DuckDBPyConnection,
) -> None:
    flags = dict(
        _rows(con, "SELECT DISTINCT facility_id, enough_data FROM gold.facility_catchment_area")
    )
    assert flags == {HOSPITAL_A: True, HOSPITAL_B: False}


def test_small_counts_are_flagged(con: duckdb.DuckDBPyConnection) -> None:
    small = _rows(
        con,
        "SELECT facility_id, origin_municipality_code FROM gold.facility_catchment_area "
        "WHERE small_count ORDER BY ALL",
    )
    # 2 patients is small; exactly 5 (Hospital B from 76001, Hospital A from 76834) is not.
    assert small == [(HOSPITAL_B, "76109")]


def test_quality_check_accepts_a_valid_area(con: duckdb.DuckDBPyConnection) -> None:
    result = quality.facility_catchment_area_valid(con)
    assert result.ok, str(result)
    assert result.details.startswith("1 hospitales con datos suficientes")


def test_quality_check_rejects_an_area_that_is_too_wide() -> None:
    con = _warehouse(CATCHMENT)
    try:
        con.execute(
            "UPDATE gold.facility_catchment_area SET in_catchment = TRUE "
            f"WHERE facility_id = '{HOSPITAL_A}' AND origin_municipality_code = '76520'"
        )
        result = quality.facility_catchment_area_valid(con)
        assert not result.ok
        assert "más grandes de lo necesario: 1" in result.details
    finally:
        con.close()
