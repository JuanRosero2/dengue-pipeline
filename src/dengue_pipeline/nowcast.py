"""Nowcasting and reporting-delay analysis (RETOS #1).

The delay distribution comes from real SIVIGILA microdata (notification date minus
symptom onset). For each bulletin report week we estimate how complete a target week
already is and scale the observed cases accordingly. This estimates *notifications*,
not true occurrence.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import cast

import duckdb
import polars as pl

from dengue_pipeline.config import Paths


def delay_curve(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Build the empirical delay CDF per department and nationally."""
    delays = con.sql(
        """
        SELECT
            department_code,
            datediff('day', symptom_onset_date, notification_date) AS delay_days,
            count(*) AS cases
        FROM silver.sivigila_cases
        WHERE notification_date IS NOT NULL
          AND symptom_onset_date IS NOT NULL
          AND datediff('day', symptom_onset_date, notification_date) BETWEEN 0 AND 365
        GROUP BY ALL
        """
    ).pl()
    if delays.is_empty():
        raise ValueError("No valid notification delays to build the nowcast curve.")
    national = delays.group_by("delay_days").agg(pl.col("cases").sum())
    national = national.with_columns(pl.lit("NATIONAL").alias("department_code")).select(
        "department_code", "delay_days", "cases"
    )
    combined = pl.concat([delays.select("department_code", "delay_days", "cases"), national])
    result = (
        combined.sort("department_code", "delay_days")
        .with_columns(
            pl.col("cases").cum_sum().over("department_code").alias("cumulative_cases"),
            pl.col("cases").sum().over("department_code").alias("total_cases"),
        )
        .with_columns((pl.col("cumulative_cases") / pl.col("total_cases")).alias("completeness"))
        .select("department_code", "delay_days", "cases", "cumulative_cases", "completeness")
    )
    return cast(pl.DataFrame, result)


def _completeness(curve: pl.DataFrame, delay_days: int) -> float:
    row = curve.filter(pl.col("delay_days") <= delay_days).sort("delay_days").tail(1)
    if row.is_empty():
        return 0.0
    return float(row["completeness"][0])


def build_nowcast(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Estimate completeness and nowcast cases for every bulletin target week."""
    curve = delay_curve(con)
    con.register("_delay_curve", curve)
    con.execute(
        "CREATE OR REPLACE TABLE gold.reporting_delay_curve AS SELECT * FROM _delay_curve"
    ).fetchall()
    con.unregister("_delay_curve")

    cumulative = con.sql(
        """
        SELECT bulletin_entity, epi_year, epi_week, cumulative_cases
        FROM silver.bulletin_cumulative_cases
        ORDER BY bulletin_entity, epi_year, epi_week
        """
    ).pl()
    rows: list[dict[str, object]] = []
    for entity, group in cumulative.group_by("bulletin_entity", maintain_order=True):
        entity_name = str(entity[0])
        group = group.sort("epi_week")
        weeks = group["epi_week"].to_list()
        totals = group["cumulative_cases"].to_list()
        years = group["epi_year"].to_list()
        for report_index, report_week in enumerate(weeks):
            for target_index in range(report_index + 1):
                target_week = weeks[target_index]
                previous = totals[target_index - 1] if target_index > 0 else 0
                reported = totals[report_index] - previous
                if reported < 0:
                    continue
                elapsed_days = (report_week - target_week + 1) * 7
                completeness = _completeness(curve, elapsed_days)
                nowcast = reported / completeness if completeness > 0 else None
                rows.append(
                    {
                        "bulletin_entity": entity_name,
                        "epi_year": years[report_index],
                        "target_week": target_week,
                        "report_week": report_week,
                        "reported_cases": reported,
                        "elapsed_days": elapsed_days,
                        "completeness": round(completeness, 4),
                        "nowcast_cases": None if nowcast is None else round(nowcast, 1),
                    }
                )
    result = pl.DataFrame(rows)
    con.register("_nowcast", result)
    con.execute(
        "CREATE OR REPLACE TABLE gold.bulletin_nowcast AS SELECT * FROM _nowcast"
    ).fetchall()
    con.unregister("_nowcast")
    apply_nowcast(con)
    return result


def apply_nowcast(con: duckdb.DuckDBPyConnection) -> None:
    """Copy each target week's latest nowcast into the continuous entity-week series.

    Only bulletin rows are touched: SIVIGILA rows are already closed-year onsets. The
    series keeps the raw weekly count in ``cases`` and the nowcast estimate in
    ``cases_nowcast``, so the two are never confused.
    """
    exists = con.sql(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = 'gold' AND table_name = 'entity_week_cases'"
    ).fetchall()
    if not exists or not exists[0][0]:
        return
    con.execute(
        """
        CREATE OR REPLACE TABLE gold.entity_week_cases AS
        SELECT
            e.territorial_entity,
            e.epi_year,
            e.epi_week,
            e.cases,
            e.cases_raw,
            e.case_source,
            e.measure,
            e.geography_basis,
            e.is_first_week,
            e.is_negative_revision,
            CASE
                WHEN e.case_source = 'bulletin'
                    THEN cast(round(n.nowcast_cases) AS INTEGER)
                ELSE e.cases_nowcast
            END AS cases_nowcast
        FROM gold.entity_week_cases AS e
        LEFT JOIN (
            SELECT
                bulletin_entity,
                epi_year,
                target_week,
                nowcast_cases,
                row_number() OVER (
                    PARTITION BY bulletin_entity, epi_year, target_week
                    ORDER BY report_week DESC
                ) AS rank
            FROM gold.bulletin_nowcast
        ) AS n
            ON
                e.territorial_entity = n.bulletin_entity
                AND e.epi_year = n.epi_year
                AND e.epi_week = n.target_week
                AND n.rank = 1
        """
    ).fetchall()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build reporting-delay curve and nowcast.")
    parser.add_argument("--db", type=Path, help="DuckDB database built by the pipeline.")
    args = parser.parse_args(argv)
    database = args.db or Paths.from_root(scope="national").database
    if not database.is_file():
        parser.error(f"No existe {database}. Ejecuta antes el pipeline nacional.")
    con = duckdb.connect(str(database))
    try:
        result = build_nowcast(con)
    finally:
        con.close()
    print(f"gold.bulletin_nowcast -> {result.height:,} filas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
