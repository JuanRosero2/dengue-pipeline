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
    assert months == 36  # 2022-01 .. 2024-12
    assert rows == keys == municipalities * months


def test_cali_2024_matches_the_official_count(cases_warehouse: Warehouse) -> None:
    """INS aggregate: 35,604 dengue (210) notifications in Cali in 2024."""
    _, con = cases_warehouse
    ((dengue,),) = _rows(
        con,
        """
        SELECT sum(dengue_cases) FROM gold.municipality_monthly_cases
        WHERE municipality_code = '76001' AND year = 2024
        """,
    )
    assert dengue == 35604


def test_leading_zero_codes_are_recovered(cases_warehouse: Warehouse) -> None:
    """Antioquia and Atlántico arrive as '5001' and '8001' in the aggregate."""
    _, con = cases_warehouse
    rows = dict(
        _rows(
            con,
            """
            SELECT municipality_code, sum(total_cases) FROM gold.municipality_monthly_cases
            WHERE municipality_code IN ('05001', '08001') GROUP BY 1
            """,
        )
    )
    assert rows["05001"] > 0
    assert rows["08001"] > 0


def test_weeks_are_assigned_by_their_wednesday(cases_warehouse: Warehouse) -> None:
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


def test_each_year_has_all_its_weeks(cases_warehouse: Warehouse) -> None:
    _, con = cases_warehouse
    rows = _rows(
        con,
        """
        SELECT year, sum(epi_weeks) FROM (
            SELECT DISTINCT year, month, epi_weeks FROM gold.municipality_monthly_cases
        ) GROUP BY year ORDER BY year
        """,
    )
    assert rows == [(2022, 52), (2023, 52), (2024, 52)]


def test_cases_reconcile_and_imports_are_excluded(cases_warehouse: Warehouse) -> None:
    _, con = cases_warehouse
    result = quality.monthly_cases_reconcile(con)
    assert result.ok, str(result)
    assert "importados" in result.details


def test_week_to_month_approximation_is_measured(cases_warehouse: Warehouse) -> None:
    _, con = cases_warehouse
    result = quality.monthly_cases_vs_microdata(con)
    assert not result.critical
    assert "piloto" in result.name


def test_committed_cases_snapshot_is_current(repo_paths: Paths, cases_warehouse: Warehouse) -> None:
    paths, _ = cases_warehouse
    name = "municipality_monthly_cases.parquet"
    assert pl.read_parquet(paths.gold / name).equals(pl.read_parquet(repo_paths.gold / name))


def test_missing_aggregate_has_clear_error(tmp_paths: Paths) -> None:
    tmp_paths.sivigila_aggregate.unlink()
    with pytest.raises(FileNotFoundError, match="download-sivigila-aggregate"):
        run_pipeline(tmp_paths, database_path=tmp_paths.data / "x.duckdb")
