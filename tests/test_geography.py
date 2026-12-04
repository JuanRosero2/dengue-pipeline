"""National geography (task T05): extraction helpers and the gold tables they feed."""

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
import xlsxwriter

from dengue_pipeline import quality, warehouse
from dengue_pipeline.config import DIVIPOLA_DATASET, MGN_SERVICE, Paths
from dengue_pipeline.extract import geography
from dengue_pipeline.pipeline import run_pipeline

Warehouse = tuple[Paths, duckdb.DuckDBPyConnection]

REPO_ROOT = Path(__file__).resolve().parents[1]


def _feature(code: str, *, geometry: bool = True) -> dict[str, Any]:
    return {
        "type": "Feature",
        "id": 1,
        "properties": {"MPIO_CDPMP": code, "DPTO_CCDGO": code[:2]},
        "geometry": {"type": "Point", "coordinates": [-76.5, 3.4]} if geometry else None,
    }


# --- Extraction helpers -------------------------------------------------------


def test_boundaries_are_requested_per_department_and_sorted() -> None:
    calls: list[str] = []

    def opener(url: str, _timeout: float) -> dict[str, Any]:
        calls.append(url)
        where = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["where"][0]
        code = where.split("'")[1]
        return {"features": [_feature(f"{code}002"), _feature(f"{code}001")]}

    collection = geography.download_boundaries(
        "https://example/317",
        department_field="DPTO_CCDGO",
        department_codes=["76", "05", "76"],
        code_field="MPIO_CDPMP",
        fields=("MPIO_CDPMP",),
        tolerance=0.001,
        opener=opener,
    )
    assert len(calls) == 2  # duplicates collapse to one request per department
    query = urllib.parse.parse_qs(urllib.parse.urlparse(calls[0]).query)
    assert query["outSR"] == ["4326"]
    assert query["maxAllowableOffset"] == ["0.001"]
    codes = [f["properties"]["MPIO_CDPMP"] for f in collection["features"]]
    assert codes == ["05001", "05002", "76001", "76002"]
    assert all("id" not in f for f in collection["features"])


@pytest.mark.parametrize(
    "page",
    [{"error": {"code": 400}}, {"features": [], "exceededTransferLimit": True}],
)
def test_boundaries_fail_loudly_on_errors_or_truncation(page: dict[str, Any]) -> None:
    with pytest.raises(RuntimeError):
        geography.download_boundaries(
            "https://example/317",
            department_field="DPTO_CCDGO",
            department_codes=["76"],
            code_field="MPIO_CDPMP",
            fields=("MPIO_CDPMP",),
            tolerance=0.001,
            opener=lambda _url, _timeout: page,
        )


def test_boundaries_reject_non_numeric_department_codes() -> None:
    with pytest.raises(ValueError, match="Invalid department"):
        geography.download_boundaries(
            "https://example/317",
            department_field="DPTO_CCDGO",
            department_codes=["76' OR '1'='1"],
            code_field="MPIO_CDPMP",
            fields=("MPIO_CDPMP",),
            tolerance=0.001,
            opener=lambda _url, _timeout: {"features": []},
        )


def test_boundary_attributes_flag_missing_geometry() -> None:
    attributes = geography.boundary_attributes(
        {"features": [_feature("76001"), _feature("76002", geometry=False)]}
    )
    assert attributes["MPIO_CDPMP"].to_list() == ["76001", "76002"]
    assert attributes["has_geometry"].to_list() == ["true", "false"]


def test_geojson_round_trip_is_deterministic(tmp_path: Path) -> None:
    collection = {"type": "FeatureCollection", "features": [_feature("76001")]}
    path = tmp_path / "x.geojson"
    geography.write_geojson(collection, path)
    first = path.read_bytes()
    geography.write_geojson(geography.read_geojson(path), path)
    assert path.read_bytes() == first


def test_divipola_keeps_codes_as_text() -> None:
    rows = [{"cod_dpto": "05", "cod_mpio": "05001", "latitud": "6,24"}]
    data = geography.download_divipola("gdxc-w37w", opener=lambda _u, _t: rows)
    assert data.schema == dict.fromkeys(["cod_dpto", "cod_mpio", "latitud"], pl.Utf8)
    assert data.row(0) == ("05", "05001", "6,24")


def _write_population_excel(path: Path, header: list[str], rows: list[list[str]]) -> None:
    """Mimic the DANE layout: title lines, a header row, data and footer notes."""
    workbook = xlsxwriter.Workbook(path)
    workbook.add_worksheet("Índice").write(0, 0, "Índice")
    sheet = workbook.add_worksheet("PobMunicipalxÁrea")
    sheet.write(0, 0, "PROYECCIONES DE POBLACIÓN")
    sheet.write_row(5, 0, header)
    for offset, row in enumerate(rows, start=6):
        sheet.write_row(offset, 0, row)
    sheet.write(6 + len(rows) + 1, 0, "Fuente: DANE")
    workbook.close()


def test_population_reader_finds_header_and_keeps_source_columns(tmp_path: Path) -> None:
    path = tmp_path / "PPED-AreaMun-2018-2042_VP.xlsx"
    header = ["DP", "DPNOM", "MPIO", "DPMP", "AÑO", "ÁREA GEOGRÁFICA", "TOTAL"]
    _write_population_excel(
        path, header, [["05", "Antioquia", "05001", "Medellín", "2018", "Total", "2427129"]]
    )
    data = geography.read_population_excel(path)
    assert data.columns == [*header, "archivo_fuente"]
    assert data.row(0) == (
        "05",
        "Antioquia",
        "05001",
        "Medellín",
        "2018",
        "Total",
        "2427129",
        "PPED-AreaMun-2018-2042_VP.xlsx",
    )


def test_population_reader_handles_the_older_column_order(tmp_path: Path) -> None:
    """The 2005-2017 file swaps MPIO/DPMP positions and names the value 'Población'."""
    path = tmp_path / "DCD-area-proypoblacion-Mun-2005-2017_VP.xlsx"
    header = ["DP", "DPNOM", "DPMP", "MPIO", "AÑO", "ÁREA GEOGRÁFICA", "Población"]
    _write_population_excel(
        path, header, [["76", "Valle del Cauca", "Cali", "76001", "2017", "Total", "2205615"]]
    )
    data = geography.read_population_excel(path)
    assert data["MPIO"].to_list() == ["76001"]
    assert data["Población"].to_list() == ["2205615"]
    assert data.height == 1  # title and footer lines are dropped


def test_population_reader_rejects_unknown_layouts(tmp_path: Path) -> None:
    path = tmp_path / "other.xlsx"
    _write_population_excel(path, ["A", "B"], [["1", "2"]])
    with pytest.raises(ValueError, match="no sheet"):
        geography.read_population_excel(path)


# --- Committed references and gold tables -------------------------------------


def test_committed_manifest_matches_files(repo_paths: Paths) -> None:
    manifest = json.loads(repo_paths.geography_manifest.read_text(encoding="utf-8"))
    for name, entry in manifest["files"].items():
        digest = hashlib.sha256((repo_paths.geography / name).read_bytes()).hexdigest()
        assert digest == entry["sha256"], f"{name} changed without updating the manifest"


@pytest.fixture(scope="module")
def geo_warehouse(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Warehouse]:
    root = tmp_path_factory.mktemp("geo")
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


def test_catalog_covers_all_departments(geo_warehouse: Warehouse) -> None:
    _, con = geo_warehouse
    ((municipalities, departments, with_boundary),) = _rows(
        con,
        """
        SELECT count(*), count(DISTINCT department_code), count(*) FILTER (WHERE has_boundary)
        FROM gold.municipalities
        """,
    )
    assert departments == 33  # 32 departments + Bogotá D.C.
    assert municipalities == with_boundary == 1122


def test_codes_keep_leading_zeros(geo_warehouse: Warehouse) -> None:
    _, con = geo_warehouse
    rows = _rows(
        con,
        """
        SELECT municipality_code, department_code FROM gold.municipalities
        WHERE municipality_code IN ('05001', '08001', '11001', '76001') ORDER BY 1
        """,
    )
    assert rows == [("05001", "05"), ("08001", "08"), ("11001", "11"), ("76001", "76")]


def test_population_uses_official_values(geo_warehouse: Warehouse) -> None:
    """Values copied from the DANE Excel files (2017: previous series; 2025: PPED)."""
    _, con = geo_warehouse
    rows = _rows(
        con,
        """
        SELECT year, population_total, projection_series FROM gold.municipality_population
        WHERE municipality_code = '76001' AND year IN (2017, 2018, 2025) ORDER BY year
        """,
    )
    assert [r[:2] for r in rows] == [(2017, 2205615), (2018, 2227649), (2025, 2277296)]
    assert rows[0][2].startswith("DANE 2005-2017")
    assert rows[1][2].startswith("DANE PPED")


def test_population_parts_add_up(geo_warehouse: Warehouse) -> None:
    _, con = geo_warehouse
    ((bad,),) = _rows(
        con,
        """
        SELECT count(*) FROM gold.municipality_population
        WHERE population_urban + population_rural <> population_total
        """,
    )
    assert bad == 0


def test_missing_population_stays_null(geo_warehouse: Warehouse) -> None:
    """Nuevo Belén de Bajirá (27493) was created in 2022.

    The 2005-2017 file does not list it (no rows), and the 2018-2042 file writes 0 for
    2018-2023: those years must be NULL, never 0, so rates are not divided by zero.
    """
    _, con = geo_warehouse
    years = _rows(
        con,
        """
        SELECT year, population_total IS NOT NULL FROM gold.municipality_population
        WHERE municipality_code = '27493' AND year BETWEEN 2016 AND 2025 ORDER BY year
        """,
    )
    assert years == [(y, y >= 2024) for y in range(2018, 2026)]
    ((zeros,),) = _rows(
        con, "SELECT count(*) FROM gold.municipality_population WHERE population_total = 0"
    )
    assert zeros == 0


def test_codes_outside_catalog_are_reported_not_joined(geo_warehouse: Warehouse) -> None:
    """Mapiripana (94663) is in the DANE projections but not in the current catalog."""
    _, con = geo_warehouse
    ((in_gold,),) = _rows(
        con, "SELECT count(*) FROM gold.municipality_population WHERE municipality_code = '94663'"
    )
    assert in_gold == 0
    result = quality.population_coverage(con)
    assert not result.critical
    assert "94663" in result.details


def test_geography_checks_pass(geo_warehouse: Warehouse) -> None:
    _, con = geo_warehouse
    for check in (
        quality.national_catalog_keys,
        quality.boundaries_match_catalog,
        quality.coordinates_in_colombia,
    ):
        result = check(con)
        assert result.ok, str(result)


def test_geography_exports(geo_warehouse: Warehouse) -> None:
    paths, _ = geo_warehouse
    municipalities = pl.read_parquet(paths.gold / "municipalities.parquet")
    assert municipalities["municipality_code"].dtype == pl.Utf8
    assert municipalities["municipality_code"].is_sorted()
    population = pl.read_parquet(paths.gold / "municipality_population.parquet")
    assert population.select("municipality_code", "year").is_duplicated().sum() == 0


def test_committed_geography_snapshots_are_current(
    repo_paths: Paths, geo_warehouse: Warehouse
) -> None:
    paths, _ = geo_warehouse
    for name in ("municipalities.parquet", "municipality_population.parquet"):
        new = pl.read_parquet(paths.gold / name)
        committed = pl.read_parquet(repo_paths.gold / name)
        assert new.equals(committed), "Run `make pipeline` and commit data/gold/*.parquet"


def test_missing_geography_has_clear_error(tmp_paths: Paths) -> None:
    tmp_paths.population_projections.unlink()
    with pytest.raises(FileNotFoundError, match="download-geography"):
        run_pipeline(tmp_paths, database_path=tmp_paths.data / "x.duckdb")


@pytest.mark.network
def test_live_sources_answer() -> None:
    """DIVIPOLA and the MGN municipality layer still expose the fields we use."""
    rows = json.loads(
        geography._open_bytes(
            f"https://www.datos.gov.co/resource/{DIVIPOLA_DATASET}.json?$limit=1", 60
        )
    )
    assert {"cod_dpto", "cod_mpio", "nom_mpio", "tipo_municipio"} <= set(rows[0])
    layer = json.loads(geography._open_bytes(f"{MGN_SERVICE}/317?f=json", 60))
    assert {"MPIO_CDPMP", "DPTO_CCDGO", "MPIO_CNMBRE"} <= {f["name"] for f in layer["fields"]}


def test_geography_references_do_not_depend_on_scope(repo_paths: Paths) -> None:
    """The national scope reads git-ignored datasets/, but geography is always committed."""
    national = Paths.from_root(repo_paths.root, scope="national")
    pilot = Paths.from_root(repo_paths.root, scope="pilot")
    assert national.geography == pilot.geography == repo_paths.data / "reference" / "geografia"
    assert national.municipality_boundaries.is_file()
