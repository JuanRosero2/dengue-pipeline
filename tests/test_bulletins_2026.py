"""Current-year INS bulletins (task T03): portal listing, parsing formats and gold table."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pytest

from dengue_pipeline import quality, warehouse
from dengue_pipeline.config import Paths
from dengue_pipeline.extract import bulletin, bulletin_portal
from dengue_pipeline.pipeline import run_pipeline

Warehouse = tuple[Paths, duckdb.DuckDBPyConnection]
REPO_ROOT = Path(__file__).resolve().parents[1]


def test_portal_listing_keeps_only_bulletins_of_the_year() -> None:
    results = [
        {
            "FileLeafRef": "2026_Boletin_epidemiologico_semana_4.pdf",
            "FileRef": (
                "/buscador-eventos/BoletinEpidemiologico/2026_Boletin_epidemiologico_semana_4.pdf"
            ),
        },
        {"FileLeafRef": "2025_Boletin_epidemiologico_semana_52.pdf", "FileRef": "/x.pdf"},
        {"FileLeafRef": "otro.pdf", "FileRef": "/y.pdf"},
    ]
    found = bulletin_portal.list_bulletins(2026, opener=lambda _u, _t: {"d": {"results": results}})
    assert list(found) == [4]
    assert found[4].startswith("https://www.ins.gov.co/buscador-eventos/BoletinEpidemiologico/")


def test_month_end_weeks_follow_the_week_saturday() -> None:
    """Week 4 of 2026 ends on Saturday 31 January; week 16 on 25 April."""
    weeks = bulletin_portal.month_end_weeks(range(1, 48), 2026)
    assert weeks == [4, 8, 12, 16, 21, 25, 29, 34, 38, 43, 47]


@pytest.mark.parametrize(
    ("line", "entity", "cases"),
    [
        ("Meta 9 504 30,3 0,9 2 139 20 79", "Meta", 9504),  # 2026 week 26 format
        ("Meta 10 981 30.2 0.9 2 029 1 651", "Meta", 10981),  # decimal point
        ("Meta 14988 29,9 0,9 725 961", "Meta", 14988),  # no thousands separator
        ("22 La Guajira 3251 53,8 1,7 48 83", "La Guajira", 3251),  # page number glued
    ],
)
def test_rows_in_every_2026_format(line: str, entity: str, cases: int) -> None:
    row = bulletin.parse_row(line)
    assert row is not None
    assert (row.territorial_entity, row.total_cases) == (entity, cases)


def test_split_variation_recovers_expected_and_observed() -> None:
    assert bulletin.parse_variation("2 139 20 79") == (2139, 2079)
    assert bulletin.parse_variation("43 77") == (43, 77)
    row = bulletin.parse_row("Meta 9 504 30,3 0,9 2 139 20 79")
    assert row is not None
    assert (row.expected_cases, row.observed_cases) == (2139, 2079)


def test_bulletin_week_from_both_naming_patterns() -> None:
    from pathlib import Path

    from dengue_pipeline.pipeline import _bulletin_week

    assert _bulletin_week(Path("bes_2026_s04.pdf")) == 4
    assert _bulletin_week(Path("2026_Boletin_epidemiologico_semana_16.pdf")) == 16


def test_colombia_row_is_the_total() -> None:
    row = bulletin.parse_row("Colombia 9 383 38,4 1,0 7 980 9 751")
    assert row is not None
    assert row.is_total


def test_committed_extraction_matches_its_manifest(repo_paths: Paths) -> None:
    manifest = json.loads(
        (repo_paths.bulletins_current / "manifiesto.json").read_text(encoding="utf-8")
    )
    digest = hashlib.sha256(repo_paths.bulletins_current_table.read_bytes()).hexdigest()
    assert digest == manifest["sha256"]
    assert all(entry["totals_match"] for entry in manifest["bulletins"])


@pytest.fixture(scope="module")
def bulletin_warehouse(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Warehouse]:
    root = tmp_path_factory.mktemp("bes")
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


def test_national_cumulative_cases_by_cutoff(bulletin_warehouse: Warehouse) -> None:
    """Totals printed in the INS bulletins (each checked against its entity sum)."""
    _, con = bulletin_warehouse
    rows = _rows(
        con,
        """
        SELECT file_week, cumulative_cases FROM gold.bulletin_2026_entities
        WHERE entity_type = 'total' AND file_week IN (4, 8, 47) ORDER BY file_week
        """,
    )
    assert rows == [(4, 9383), (8, 18272), (47, 114715)]


def test_district_names_map_to_one_code(bulletin_warehouse: Warehouse) -> None:
    """Cali appears as 'Cali', 'Santiago de Cali' and 'Santiago de Cali D. E.'."""
    _, con = bulletin_warehouse
    rows = _rows(
        con,
        """
        SELECT count(DISTINCT territorial_entity), count(*), min(cumulative_cases),
               max(cumulative_cases)
        FROM gold.bulletin_2026_entities WHERE entity_code = '76001'
        """,
    )
    assert rows == [(3, 11, 139, 1325)]


def test_differences_follow_the_entity_code(bulletin_warehouse: Warehouse) -> None:
    _, con = bulletin_warehouse
    rows = _rows(
        con,
        """
        SELECT cases_since_previous_cutoff FROM gold.bulletin_2026_entities
        WHERE entity_type = 'total' ORDER BY file_week LIMIT 2
        """,
    )
    assert rows == [(None,), (8889,)]


def test_bulletin_checks(bulletin_warehouse: Warehouse) -> None:
    _, con = bulletin_warehouse
    assert quality.bulletins_current_consistent(con).ok
    corrections = quality.bulletins_current_corrections(con)
    assert not corrections.critical
    assert "archivo 16 dice semana 15" in corrections.details


def test_text_parser_joins_a_wrapped_entity_name() -> None:
    """2026 week 12: San Andrés wraps over three lines; without joining, 7 cases are lost."""
    text = "\n".join(
        [
            "Guainía 3 33,3 0,0 0 2",
            "Archipiélago de San Andrés y",
            "7 14,3 0,0 0 7",
            "Providencia",
            "Total 10 38,7 1,0 8 582 10 664",
        ]
    )
    rows = bulletin._parse_text(text)
    assert [r.total_cases for r in rows] == [3, 7, 10]
    assert bulletin._rows_add_up(rows)


def test_rows_add_up_requires_a_matching_total() -> None:
    rows = [r for r in map(bulletin.parse_row, ["Meta 5 1,0 1,0 1 1", "Total 6 1,0 1,0 1 1"]) if r]
    assert not bulletin._rows_add_up(rows)
    assert not bulletin._rows_add_up(rows[:1])  # no total row
