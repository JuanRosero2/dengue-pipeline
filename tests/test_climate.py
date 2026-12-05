"""Monthly climate (task T04): Open-Meteo extraction helpers and the monthly gold table."""

from __future__ import annotations

import hashlib
import json
import shutil
import urllib.error
import urllib.parse
from collections.abc import Iterator
from datetime import date
from email.message import Message
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest

from dengue_pipeline import quality, warehouse
from dengue_pipeline.config import Paths
from dengue_pipeline.extract import climate
from dengue_pipeline.pipeline import run_pipeline

Warehouse = tuple[Paths, duckdb.DuckDBPyConnection]
REPO_ROOT = Path(__file__).resolve().parents[1]
CALI = climate.Location("76001", 3.451647, -76.532002)


def _payload(days: list[str], rain: list[float | None]) -> dict[str, Any]:
    return {
        "latitude": 3.47,
        "longitude": -76.52,
        "elevation": 1009.0,
        "daily": {
            "time": days,
            "temperature_2m_mean": [24.0] * len(days),
            "precipitation_sum": rain,
            "relative_humidity_2m_mean": [80.0] * len(days),
        },
    }


def test_call_cost_matches_open_meteo_rule() -> None:
    """Pricing page: 2 weeks x 10 variables = 1 call; 10 years x 3 variables ≈ 78."""
    assert climate.estimated_calls(date(2024, 1, 1), date(2024, 1, 14), 10) == 1.0
    assert round(climate.estimated_calls(date(2016, 1, 1), date(2025, 12, 31)), 1) == 78.3


def test_daily_url_requests_bogota_time_and_variables() -> None:
    query = urllib.parse.parse_qs(
        urllib.parse.urlparse(climate.daily_url(CALI, date(2016, 1, 1), date(2025, 12, 31))).query
    )
    assert query["timezone"] == ["America/Bogota"]
    assert query["daily"] == [",".join(climate.DAILY_VARIABLES)]
    assert query["start_date"] == ["2016-01-01"]


def test_extended_url_requests_the_extra_variables() -> None:
    query = urllib.parse.parse_qs(
        urllib.parse.urlparse(
            climate.daily_url(
                CALI, date(2016, 1, 1), date(2025, 12, 31), climate.EXTENDED_VARIABLES
            )
        ).query
    )
    requested = set(query["daily"][0].split(","))
    assert requested == set(climate.EXTENDED_VARIABLES)
    assert len(requested) > len(climate.DAILY_VARIABLES)


def test_parse_daily_keeps_nulls_and_grid() -> None:
    data = climate.parse_daily(_payload(["2024-01-01", "2024-01-02"], [1.5, None]), "76001")
    assert data["precipitation_sum"].to_list() == ["1.5", None]  # missing stays null
    assert data["grid_elevation"].unique().to_list() == ["1009.0"]


def test_download_uses_cache_and_waits_on_rate_limit(tmp_path: Path) -> None:
    calls: list[str] = []
    waits: list[float] = []

    def opener(url: str, _timeout: float) -> dict[str, Any]:
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", Message(), None)
        return _payload(["2024-01-01"], [2.0])

    other = climate.Location("05001", 6.24, -75.58)
    climate.parse_daily(_payload(["2024-01-01"], [0.0]), "05001").write_parquet(
        tmp_path / "05001.parquet"
    )
    data = climate.download_daily(
        [CALI, other],
        date(2024, 1, 1),
        date(2024, 1, 1),
        tmp_path,
        opener=opener,
        sleep=waits.append,
        rate_limit_wait=60.0,
    )
    assert len(calls) == 2  # 05001 came from the cache; 76001 retried once after a 429
    assert waits[0] == 60.0
    assert data["municipality_code"].to_list() == ["05001", "76001"]


def test_download_gives_up_after_too_many_rate_limits(tmp_path: Path) -> None:
    def opener(url: str, _timeout: float) -> dict[str, Any]:
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", Message(), None)

    with pytest.raises(urllib.error.HTTPError):
        climate.download_daily(
            [CALI],
            date(2024, 1, 1),
            date(2024, 1, 1),
            tmp_path,
            opener=opener,
            sleep=lambda _s: None,
            max_rate_limit_waits=2,
        )


def test_priority_query_counts_dengue_events_only() -> None:
    seen: list[str] = []

    def opener(url: str, _timeout: float) -> list[dict[str, str]]:
        seen.append(url)
        return [{"cod_mun_o": "76001", "casos": "100"}, {"cod_mun_o": "08001", "casos": "50"}]

    data = climate.priority_municipalities("wns8-p38i", years=[2022], limit=2, opener=opener)
    where = urllib.parse.parse_qs(urllib.parse.urlparse(seen[0]).query)["$where"][0]
    assert "cod_eve IN ('210', '220')" in where
    assert data.rows() == [("1", "76001", "100"), ("2", "08001", "50")]


def test_committed_manifest_matches_files(repo_paths: Paths) -> None:
    manifest = json.loads(repo_paths.climate_manifest.read_text(encoding="utf-8"))
    for name, entry in manifest["files"].items():
        digest = hashlib.sha256((repo_paths.climate / name).read_bytes()).hexdigest()
        assert digest == entry["sha256"], f"{name} changed without updating the manifest"


@pytest.fixture(scope="module")
def clim_warehouse(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Warehouse]:
    root = tmp_path_factory.mktemp("clim")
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


def test_monthly_rain_is_the_sum_of_daily_rain(clim_warehouse: Warehouse) -> None:
    _, con = clim_warehouse
    ((gold_rain, daily_rain),) = _rows(
        con,
        """
        SELECT
            (SELECT precipitation_mm FROM gold.municipality_monthly_climate
             WHERE municipality_code = '76001' AND year = 2024 AND month = 5),
            (SELECT cast(sum(precipitation_mm) AS DOUBLE) FROM silver.climate_daily
             WHERE municipality_code = '76001'
               AND observation_date BETWEEN DATE '2024-05-01' AND DATE '2024-05-31')
        """,
    )
    assert gold_rain == pytest.approx(daily_rain)


def test_one_row_per_municipality_and_month(clim_warehouse: Warehouse) -> None:
    _, con = clim_warehouse
    ((rows, keys, municipalities),) = _rows(
        con,
        """
        SELECT count(*), count(DISTINCT (municipality_code, month_start)),
               count(DISTINCT municipality_code)
        FROM gold.municipality_monthly_climate
        """,
    )
    assert rows == keys == municipalities * 120  # 2016-01 .. 2025-12


def test_climate_checks_pass(clim_warehouse: Warehouse) -> None:
    _, con = clim_warehouse
    assert quality.climate_plausible(con).ok
    assert quality.climate_coverage(con).ok, str(quality.climate_coverage(con))


def test_cali_is_warm_lowland_not_mountain(clim_warehouse: Warehouse) -> None:
    """The grid cell must sit near Cali (~1,000 m), unlike NASA POWER's 2,112 m cell."""
    _, con = clim_warehouse
    ((elevation, temperature),) = _rows(
        con,
        """
        SELECT any_value(grid_elevation_m), avg(mean_temperature_c)
        FROM gold.municipality_monthly_climate WHERE municipality_code = '76001'
        """,
    )
    assert elevation < 1300
    assert 20 < temperature < 27


def test_committed_climate_snapshot_is_current(
    repo_paths: Paths, clim_warehouse: Warehouse
) -> None:
    paths, _ = clim_warehouse
    name = "municipality_monthly_climate.parquet"
    assert pl.read_parquet(paths.gold / name).equals(pl.read_parquet(repo_paths.gold / name))


def test_missing_climate_has_clear_error(tmp_paths: Paths) -> None:
    tmp_paths.climate_daily.unlink()
    with pytest.raises(FileNotFoundError, match="download-climate"):
        run_pipeline(tmp_paths, database_path=tmp_paths.data / "x.duckdb")
