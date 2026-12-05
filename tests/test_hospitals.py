"""Health facilities (task T06): SISPRO extraction helpers and gold tables."""

from __future__ import annotations

import hashlib
import json
import shutil
import urllib.parse
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest

from dengue_pipeline import quality, warehouse
from dengue_pipeline.config import SISPRO_FACILITY_LAYER, SISPRO_SERVICE, Paths
from dengue_pipeline.extract import hospitals
from dengue_pipeline.pipeline import run_pipeline

Warehouse = tuple[Paths, duckdb.DuckDBPyConnection]
REPO_ROOT = Path(__file__).resolve().parents[1]


def _fake_layer(rows: dict[int, dict[str, Any]], seen: list[str]) -> Any:
    def opener(url: str, _timeout: float) -> dict[str, Any]:
        seen.append(url)
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if query.get("returnIdsOnly") == ["true"]:
            return {"objectIds": list(reversed(rows))}
        ids = [int(i) for i in query["objectIds"][0].split(",")]
        return {"features": [{"attributes": rows[i]} for i in ids]}

    return opener


def test_layer_is_read_by_id_batches_with_short_names() -> None:
    rows = {
        i: {
            "SIGMPS.DBO.Prestador.OBJECTID": i,
            "SIGMPS.DBO.Prestador.Camas": i * 10,
            "SIGMPS.DBO.%Municipios.OBJECTID": 999,  # joined table repeats the short name
        }
        for i in (3, 1, 2)
    }
    seen: list[str] = []
    data = hospitals.download_layer(
        "https://example/2", where="1=1", batch_size=2, opener=_fake_layer(rows, seen)
    )
    assert len(seen) == 3  # one ID request and two batches
    assert data["OBJECTID"].to_list() == ["1", "2", "3"]  # first OBJECTID wins, sorted
    assert data["Camas"].to_list() == ["10", "20", "30"]
    assert data.schema["Camas"] == pl.Utf8


def test_layer_keeps_only_requested_fields() -> None:
    rows = {1: {"a.b.Nombre": "X", "a.b.Telefono": "300"}}
    data = hospitals.download_layer(
        "https://example/2", where="1=1", fields=("Nombre",), opener=_fake_layer(rows, [])
    )
    assert data.columns == ["Nombre"]


def test_layer_rejects_incomplete_batches() -> None:
    def opener(url: str, _timeout: float) -> dict[str, Any]:
        if "returnIdsOnly" in url:
            return {"objectIds": [1, 2]}
        return {"features": [{"attributes": {"OBJECTID": 1}}]}

    with pytest.raises(RuntimeError, match="1 rows for 2"):
        hospitals.download_layer("https://example/2", where="1=1", opener=opener)


@pytest.mark.parametrize("page", [{"error": {"code": 400}}, {"exceededTransferLimit": True}])
def test_layer_fails_on_errors_or_truncation(page: dict[str, Any]) -> None:
    with pytest.raises(RuntimeError):
        hospitals.download_layer("https://example/2", where="1=1", opener=lambda _u, _t: page)


def test_facility_fields_exclude_contact_data() -> None:
    assert not {"Telefono", "URL", "Nit", "Barrio"} & set(hospitals.FACILITY_FIELDS)


def test_committed_manifest_matches_file(repo_paths: Paths) -> None:
    manifest = json.loads(repo_paths.hospitals_manifest.read_text(encoding="utf-8"))
    entry = manifest["files"][repo_paths.hospital_sites.name]
    digest = hashlib.sha256(repo_paths.hospital_sites.read_bytes()).hexdigest()
    assert digest == entry["sha256"]
    assert manifest["coded_values"]["MetodoUbicacion"]["4"].startswith("Centroide")


def test_committed_file_has_no_contact_columns(repo_paths: Paths) -> None:
    header = repo_paths.hospital_sites.read_text(encoding="utf-8").splitlines()[0].split(",")
    assert header == list(hospitals.FACILITY_FIELDS)


@pytest.fixture(scope="module")
def hosp_warehouse(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Warehouse]:
    root = tmp_path_factory.mktemp("hosp")
    for directory in ("data/raw", "data/reference", "sql"):
        shutil.copytree(REPO_ROOT / directory, root / directory)
    (root / "pyproject.toml").write_text("[project]\nname = 'copy'\n", encoding="utf-8")
    paths = Paths.from_root(root)
    summary = run_pipeline(paths)
    assert summary.ok, [str(v) for v in summary.checks]
    con = warehouse.connect(paths.database)
    yield paths, con
    con.close()


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[tuple[Any, ...]]:
    return con.execute(sql).fetchall()


def test_known_cali_hospitals(hosp_warehouse: Warehouse) -> None:
    """Installed beds as published by REPS (cut 2023) for two Cali hospitals."""
    _, con = hosp_warehouse
    rows = dict(
        _rows(
            con,
            """
            SELECT provider_name, registered_beds FROM gold.health_facilities
            WHERE municipality_code = '76001'
              AND provider_name IN ('FUNDACION VALLE DEL LILI', 'CLÍNICA IMBANACO S.A.S.')
            """,
        )
    )
    assert rows == {"FUNDACION VALLE DEL LILI": 474, "CLÍNICA IMBANACO S.A.S.": 363}


def test_facilities_are_unique_and_in_catalog(hosp_warehouse: Warehouse) -> None:
    _, con = hosp_warehouse
    assert quality.facilities_keys(con).ok


def test_location_quality_uses_coordinates(hosp_warehouse: Warehouse) -> None:
    """Valle del Lili has no location method in REPS but is correctly placed."""
    _, con = hosp_warehouse
    ((quality_label,),) = _rows(
        con,
        """
        SELECT location_quality FROM gold.health_facilities
        WHERE provider_name = 'FUNDACION VALLE DEL LILI'
        """,
    )
    assert quality_label == "precisa"
    labels = {
        r[0] for r in _rows(con, "SELECT DISTINCT location_quality FROM gold.health_facilities")
    }
    assert labels <= {
        "precisa",
        "centro del municipio",
        "lejos del municipio",
        "punto genérico",
        "sin coordenadas",
    }


def test_generic_points_are_not_precise(hosp_warehouse: Warehouse) -> None:
    """A point shared by many clinics, or rounded to arc-minutes, is not an address."""
    _, con = hosp_warehouse
    shared = _rows(
        con,
        """
        SELECT DISTINCT location_quality FROM gold.health_facilities
        WHERE round(latitude, 5) IN (
            SELECT round(latitude, 5) FROM gold.health_facilities
            WHERE location_method IS DISTINCT FROM 'OpenStreetMap (Nominatim)'
            GROUP BY ALL HAVING count(DISTINCT provider_id) >= 3 AND count(*) >= 5
        ) AND location_method IS DISTINCT FROM 'OpenStreetMap (Nominatim)'
        """,
    )
    assert shared == [("punto genérico",)]
    ((anori,),) = _rows(
        con,
        """
        SELECT location_quality FROM gold.health_facilities
        WHERE facility_name = 'ESE HOSPITAL SAN JUAN DE DIOS DE ANORI'
        """,
    )
    assert anori == "punto genérico"  # REPS gives 7.28333, -75.01667, 25 km from town


def test_capacity_covers_every_municipality(hosp_warehouse: Warehouse) -> None:
    _, con = hosp_warehouse
    ((municipalities, beds, sites),) = _rows(
        con,
        """
        SELECT count(*), sum(registered_beds), sum(facilities_with_beds)
        FROM gold.municipality_capacity
        """,
    )
    ((facility_beds, facility_count),) = _rows(
        con, "SELECT sum(registered_beds), count(*) FROM gold.health_facilities"
    )
    assert municipalities == 1122
    assert (beds, sites) == (facility_beds, facility_count)


def test_committed_hospital_snapshots_are_current(
    repo_paths: Paths, hosp_warehouse: Warehouse
) -> None:
    paths, _ = hosp_warehouse
    for name in ("health_facilities.parquet", "municipality_capacity.parquet"):
        new = pl.read_parquet(paths.gold / name)
        committed = pl.read_parquet(repo_paths.gold / name)
        assert new.equals(committed), "Run `make pipeline` and commit data/gold/*.parquet"


def test_missing_hospitals_have_clear_error(tmp_paths: Paths) -> None:
    tmp_paths.hospital_sites.unlink()
    with pytest.raises(FileNotFoundError, match="download-hospitals"):
        run_pipeline(tmp_paths, database_path=tmp_paths.data / "x.duckdb")


@pytest.mark.network
def test_live_sispro_layer_answers() -> None:
    layer = f"{SISPRO_SERVICE}/{SISPRO_FACILITY_LAYER}"
    names = {hospitals.short_name(f) for f in hospitals.coded_values(layer)}
    assert {"NivelAtencion", "MetodoUbicacion", "TipoSede"} <= names
