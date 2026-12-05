"""Monthly cases (task T02): SIVIGILA aggregate extraction and the monthly gold table."""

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
from dengue_pipeline.config import Paths
from dengue_pipeline.extract import sivigila_aggregate
from dengue_pipeline.pipeline import run_pipeline

Warehouse = tuple[Paths, duckdb.DuckDBPyConnection]
REPO_ROOT = Path(__file__).resolve().parents[1]


def test_download_pages_with_a_stable_order() -> None:
    seen: list[dict[str, list[str]]] = []
    pages = [
        [
            {
                "cod_eve": "210",
                "ano": "2024",
                "semana": "1",
                "cod_dpto_o": "5",
                "cod_mun_o": "5001",
                "conteo": "3",
            }
        ]
        * 2,
        [
            {
                "cod_eve": "220",
                "ano": "2024",
                "semana": "1",
                "cod_dpto_o": "76",
                "cod_mun_o": "76001",
                "conteo": "1",
            }
        ],
    ]

    def opener(url: str, _timeout: float) -> list[dict[str, str]]:
        seen.append(urllib.parse.parse_qs(urllib.parse.urlparse(url).query))
        return pages[len(seen) - 1]

    data = sivigila_aggregate.download_weekly("wns8-p38i", opener=opener, limit=2)
    assert data.height == 3
    assert [q["$offset"] for q in seen] == [["0"], ["2"]]
    assert seen[0]["$order"] == ["ano, semana, cod_eve, cod_mun_o"]
    assert "cod_eve IN ('210', '220')" in seen[0]["$where"][0]
    assert data.schema == dict.fromkeys(sivigila_aggregate.COLUMNS, pl.Utf8)


def test_download_rejects_unexpected_answers() -> None:
    with pytest.raises(RuntimeError):
        sivigila_aggregate.download_weekly("x", opener=lambda _u, _t: {"error": True})


def test_committed_manifest_matches_file(repo_paths: Paths) -> None:
    manifest = json.loads(repo_paths.sivigila_aggregate_manifest.read_text(encoding="utf-8"))
    entry = manifest["files"][repo_paths.sivigila_aggregate.name]
    digest = hashlib.sha256(repo_paths.sivigila_aggregate.read_bytes()).hexdigest()
    assert digest == entry["sha256"]


@pytest.fixture(scope="module")
def cases_warehouse(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Warehouse]:
    root = tmp_path_factory.mktemp("cases")
    for directory in ("data/raw", "data/reference", "sql"):
        shutil.copytree(
            REPO_ROOT / directory, root / directory, ignore=shutil.ignore_patterns("cache")
        )
    (root / "pyproject.toml").write_text("[project]\nname = 'copy'\n", encoding="utf-8")
    paths = Paths.from_root(root)
    summary = run_pipeline(paths)
    assert summary.ok, [str(v) for v in summary.checks]
    con = warehouse.connect(paths.database)
    yield paths, con
    con.close()


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[tuple[Any, ...]]:
    return con.execute(sql).fetchall()


def test_one_row_per_catalog_municipality_and_month(cases_warehouse: Warehouse) -> None:
    _, con = cases_warehouse
    ((rows, keys, municipalities, months),) = _rows(
        con,
        """
        SELECT count(*), count(DISTINCT (municipality_code, month_start)),
               count(DISTINCT municipality_code), count(DISTINCT month_start)
        FROM gold.municipality_monthly_cases
        """,
    )
    assert municipalities == 1122
    assert months == 120  # 2016-01 .. 2025-12
    assert rows == keys == municipalities * months


def test_cali_2024_values_from_microdata(cases_warehouse: Warehouse) -> None:
    """Calendar 2024 by symptom-onset month (INS microdata, events 210 and 220)."""
    _, con = cases_warehouse
    ((dengue, hospitalized),) = _rows(
        con,
        """
        SELECT sum(dengue_cases), sum(hospitalized_cases) FROM gold.municipality_monthly_cases
        WHERE municipality_code = '76001' AND year = 2024
        """,
    )
    assert (dengue, hospitalized) == (35544, 12312)


def test_hospitalized_never_exceed_cases(cases_warehouse: Warehouse) -> None:
    _, con = cases_warehouse
    ((bad,),) = _rows(
        con,
        """
        SELECT count(*) FROM gold.municipality_monthly_cases
        WHERE hospitalized_cases > total_cases
        """,
    )
    assert bad == 0


def test_leading_zero_codes_are_recovered(cases_warehouse: Warehouse) -> None:
    """Antioquia and Atlántico arrive as '5001' and '8001' in the aggregate."""
    _, con = cases_warehouse
    ((weekly,),) = _rows(
        con,
        """
        SELECT count(*) FROM silver.sivigila_aggregate_weekly
        WHERE municipality_code IN ('05001', '08001')
        """,
    )
    assert weekly > 0


def test_aggregate_weeks_are_assigned_by_their_wednesday(cases_warehouse: Warehouse) -> None:
    """2024 week 1 starts on Sunday 2023-12-31; its Wednesday is in January 2024."""
    _, con = cases_warehouse
    ((month,),) = _rows(
        con,
        """
        SELECT DISTINCT assigned_month FROM silver.sivigila_aggregate_weekly
        WHERE epi_year = 2024 AND epi_week = 1
        """,
    )
    assert str(month) == "2024-01-01"


def test_cases_reconcile_and_imports_are_excluded(cases_warehouse: Warehouse) -> None:
    _, con = cases_warehouse
    result = quality.monthly_cases_reconcile(con)
    assert result.ok, str(result)
    assert "importados" in result.details


def test_microdata_agree_with_the_official_aggregate(cases_warehouse: Warehouse) -> None:
    _, con = cases_warehouse
    result = quality.monthly_cases_vs_aggregate(con)
    assert result.ok, str(result)


def test_facility_hospitalizations_join_reps(cases_warehouse: Warehouse) -> None:
    """Club Noel (Cali) notified 47 hospitalized dengue cases admitted in May 2023."""
    _, con = cases_warehouse
    rows = _rows(
        con,
        """
        SELECT total_hospitalized, in_reps_with_beds, municipality_code
        FROM gold.facility_monthly_hospitalizations
        WHERE facility_id = '760010254101' AND month_start = DATE '2023-05-01'
        """,
    )
    assert rows == [(47, True, "76001")]
    assert quality.facility_hospitalizations_match(con).ok


def test_facility_totals_match_microdata(cases_warehouse: Warehouse) -> None:
    _, con = cases_warehouse
    ((gold, silver),) = _rows(
        con,
        """
        SELECT
            (SELECT sum(total_hospitalized) FROM gold.facility_monthly_hospitalizations),
            (SELECT sum(hospitalized) FROM silver.microdata_facility_month
             WHERE month_start BETWEEN DATE '2016-01-01' AND DATE '2025-12-01')
        """,
    )
    assert gold == silver


def test_committed_cases_snapshot_is_current(repo_paths: Paths, cases_warehouse: Warehouse) -> None:
    paths, _ = cases_warehouse
    name = "municipality_monthly_cases.parquet"
    assert pl.read_parquet(paths.gold / name).equals(pl.read_parquet(repo_paths.gold / name))


def test_missing_aggregate_has_clear_error(tmp_paths: Paths) -> None:
    tmp_paths.sivigila_aggregate.unlink()
    with pytest.raises(FileNotFoundError, match="download-sivigila-aggregate"):
        run_pipeline(tmp_paths, database_path=tmp_paths.data / "x.duckdb")


def test_missing_microdata_counts_have_clear_error(tmp_paths: Paths) -> None:
    tmp_paths.municipality_monthly_counts.unlink()
    with pytest.raises(FileNotFoundError, match="aggregate-sivigila"):
        run_pipeline(tmp_paths, database_path=tmp_paths.data / "x.duckdb")


def test_microdata_sql_aggregates_by_onset_and_drops_discarded() -> None:
    import duckdb as ddb

    from dengue_pipeline.extract import sivigila_microdata

    rows = [
        # cod_eve, ano, semana, ini_sin, fec_not, fec_hos, pac_hos, ajuste,
        # occurrence dpto/mun, residence dpto/mun, pre, sub
        (
            "210",
            "2024",
            "5",
            "30/01/2024",
            "2/02/2024",
            "1/02/2024",
            "1",
            "3",
            "76",
            "1",
            "76",
            "364",
            "7600102541",
            "1",
        ),
        (
            "210",
            "2024",
            "5",
            "31/01/2024",
            "5/02/2024",
            "",
            "2",
            "0",
            "76",
            "001",
            "76",
            "001",
            "7600102541",
            "1",
        ),
        (
            "210",
            "2024",
            "5",
            "31/01/2024",
            "5/02/2024",
            "",
            "2",
            "6",
            "76",
            "001",
            "76",
            "001",
            "7600102541",
            "1",
        ),
    ]
    data = pl.DataFrame(rows, schema=list(sivigila_microdata.COLUMNS), orient="row").with_columns(
        pl.lit("x").alias("archivo")
    )
    con = ddb.connect()
    con.execute((REPO_ROOT / "sql" / "macros.sql").read_text(encoding="utf-8"))
    con.register("microdata", data)
    municipal = con.sql(sivigila_microdata.MUNICIPALITY_SQL).fetchall()
    facility = con.sql(sivigila_microdata.FACILITY_SQL).fetchall()
    # Onset month (January) even though both were notified in February; ajuste 6 dropped.
    assert municipal == [("76001", "2024-01-01", "210", 2, 1)]
    assert facility == [("760010254101", "2024-02-01", "210", 1)]
    catchment = con.sql(sivigila_microdata.CATCHMENT_SQL).fetchall()
    # Hospitalized in Cali (occurrence) by a resident of Jamundí, admitted in 2024.
    assert catchment == [("760010254101", 2024, "76001", "76364", "210", 1)]


def test_catchment_shows_where_patients_come_from(cases_warehouse: Warehouse) -> None:
    """Club Noel (Cali), 2024: most hospitalized patients came from Cali itself."""
    _, con = cases_warehouse
    rows = _rows(
        con,
        """
        SELECT origin_municipality_code, hospitalized, same_municipality
        FROM gold.facility_catchment
        WHERE facility_id = '760010254101' AND period = '2024' AND origin_basis = 'ocurrencia'
        ORDER BY hospitalized DESC LIMIT 2
        """,
    )
    assert rows == [("76001", 2247, True), ("76130", 141, False)]


def test_catchment_area_of_club_noel(cases_warehouse: Warehouse) -> None:
    """Club Noel (Cali), 2023-2025: Cali, Candelaria and Jamundí make up 80% of patients."""
    _, con = cases_warehouse
    rows = _rows(
        con,
        """
        SELECT origin_municipality_code, hospitalized, facility_hospitalized
        FROM gold.facility_catchment_area
        WHERE facility_id = '760010254101' AND in_catchment ORDER BY origin_rank
        """,
    )
    assert rows == [("76001", 3564, 4725), ("76130", 212, 4725), ("76364", 182, 4725)]
    result = quality.facility_catchment_area_valid(con)
    assert result.ok, str(result)


@pytest.mark.parametrize(
    "name", ["facility_catchment_area.parquet", "municipality_hospital_split.parquet"]
)
def test_committed_catchment_snapshots_are_current(
    repo_paths: Paths, cases_warehouse: Warehouse, name: str
) -> None:
    paths, _ = cases_warehouse
    assert pl.read_parquet(paths.gold / name).equals(pl.read_parquet(repo_paths.gold / name))


def test_buenaventura_split_follows_registered_patients(cases_warehouse: Warehouse) -> None:
    """Buenaventura's hospitalized patients mostly stay in town; some go to Cali."""
    _, con = cases_warehouse
    rows = _rows(
        con,
        """
        SELECT facility_id, method, round(weight, 3)
        FROM gold.municipality_hospital_split
        WHERE municipality_code = '76109' AND facility_rank <= 2
        ORDER BY facility_rank
        """,
    )
    assert [method for _, method, _ in rows] == ["según pacientes registrados"] * 2
    assert [w for _, _, w in rows] == [0.419, 0.262]
    result = quality.hospital_split_complete(con)
    assert result.ok, str(result)


def test_catchment_is_consistent(cases_warehouse: Warehouse) -> None:
    _, con = cases_warehouse
    result = quality.facility_catchment_consistent(con)
    assert result.ok, str(result)


def test_catchment_period_total_equals_the_sum_of_years(cases_warehouse: Warehouse) -> None:
    _, con = cases_warehouse
    ((total, yearly),) = _rows(
        con,
        """
        SELECT sum(hospitalized) FILTER (WHERE period = '2016-2025'),
               sum(hospitalized) FILTER (WHERE period <> '2016-2025')
        FROM gold.facility_catchment WHERE origin_basis = 'residencia'
        """,
    )
    assert total == yearly
