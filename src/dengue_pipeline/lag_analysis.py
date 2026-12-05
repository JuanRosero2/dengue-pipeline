"""Climate-to-case lag analysis (RETO #9) with an explicit real-data guard."""

from __future__ import annotations

import argparse
import statistics
from collections.abc import Sequence
from pathlib import Path
from typing import cast

import duckdb
import polars as pl

from dengue_pipeline.config import Paths
from dengue_pipeline.extract import sivigila

VARIABLES = {
    "precipitation_mm": "precipitation_mm",
    "mean_temperature_c": "mean_temperature_c",
    "relative_humidity_pct": "relative_humidity_pct",
}


def require_real_data(paths: Paths) -> None:
    origin = sivigila.data_origin(paths.sivigila_origin)
    if origin != sivigila.INS_ORIGIN:
        raise SystemExit(
            f"ORIGEN.txt says {origin!r}; lag analysis needs real INS microdata. "
            "Replace the synthetic sample and run prepare-sivigila again."
        )


def weekly_climate(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    return cast(
        pl.DataFrame,
        con.sql(
            """
        SELECT
            municipality_code,
            epi_year(observation_date) AS epi_year,
            epi_week(observation_date) AS epi_week,
            sum(precipitation_mm) AS precipitation_mm,
            avg(mean_temperature_c) AS mean_temperature_c,
            avg(relative_humidity_pct) AS relative_humidity_pct
        FROM silver.climate_daily
        GROUP BY ALL
        """
        ).pl(),
    )


def weekly_cases(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    return cast(
        pl.DataFrame,
        con.sql(
            """
        SELECT municipality_code, epi_year, epi_week, cases
        FROM gold.municipality_week_cases
        WHERE geography_basis = 'occurrence'
        """
        ).pl(),
    )


def _lagged_pairs(
    cases: pl.DataFrame, climate: pl.DataFrame, variable: str, lag: int
) -> tuple[list[float], list[float]]:
    joined = cases.join(
        climate.select("municipality_code", "epi_year", "epi_week", variable),
        on=["municipality_code", "epi_year", "epi_week"],
        how="inner",
    )
    x: list[float] = []
    y: list[float] = []
    for _, group in joined.group_by("municipality_code", maintain_order=True):
        ordered = group.sort("epi_year", "epi_week")
        values = ordered[variable].to_list()
        cases_values = ordered["cases"].to_list()
        for index in range(lag, len(ordered)):
            climate_value = values[index - lag]
            case_value = cases_values[index]
            if climate_value is None or case_value is None:
                continue
            x.append(float(climate_value))
            y.append(float(case_value))
    return x, y


def build_lag_table(con: duckdb.DuckDBPyConnection, *, max_lag: int = 16) -> pl.DataFrame:
    cases = weekly_cases(con)
    climate = weekly_climate(con)
    rows: list[dict[str, object]] = []
    for variable in VARIABLES:
        for lag in range(max_lag + 1):
            for municipality, group in cases.group_by("municipality_code", maintain_order=True):
                code = str(municipality[0])
                x, y = _lagged_pairs(group, climate, variable, lag)
                if len(x) < 8 or len(set(x)) < 2 or len(set(y)) < 2:
                    continue
                rows.append(
                    {
                        "municipality_code": code,
                        "variable": variable,
                        "lag_weeks": lag,
                        "correlation": round(statistics.correlation(x, y), 4),
                        "observations": len(x),
                    }
                )
    result = pl.DataFrame(rows)
    con.register("_lag", result)
    con.execute("CREATE OR REPLACE TABLE gold.rainfall_case_lag AS SELECT * FROM _lag").fetchall()
    con.unregister("_lag")
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Estimate climate-case lag correlations.")
    parser.add_argument("--db", type=Path, help="DuckDB database built by the pipeline.")
    parser.add_argument("--max-lag", type=int, default=16)
    args = parser.parse_args(argv)
    paths = Paths.from_root(scope="national")
    require_real_data(paths)
    database = args.db or paths.database
    if not database.is_file():
        parser.error(f"No existe {database}. Ejecuta antes el pipeline nacional.")
    con = duckdb.connect(str(database))
    try:
        result = build_lag_table(con, max_lag=args.max_lag)
    finally:
        con.close()
    print(f"gold.rainfall_case_lag -> {result.height:,} filas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
