"""Facility-level hospitalization forecast (phase 2).

The product forecasts cases by bulletin entity and splits them among municipalities. A
hospital needs a different cut: how many dengue patients may it receive? This module keeps the
same information chain and never invents a new model:

1. entity cases (``gold.entity_forecast``) x municipality share (``gold.municipal_shares``)
   -> municipal cases;
2. municipal cases x hospitalization rate (2023-2025, same table) -> hospitalized cases;
3. municipal hospitalized cases x facility weight (``gold.municipality_hospital_split``, built
   from registered patients) -> hospitalizations per facility.

Every step is a multiplication by a share that adds up to one per parent, so the total is
conserved. Missing shares stay null, never zero.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import polars as pl

from dengue_pipeline.config import Paths


def distribute_entity_cases(entity_cases: pl.DataFrame, shares: pl.DataFrame) -> pl.DataFrame:
    """Split each entity forecast among its municipalities by ``share``.

    ``entity_cases``: ``entity, month_start, predicted``. ``shares``: ``entity,
    municipality_code, share``. Rows with a null share are kept with null cases.
    """
    joined = entity_cases.join(
        shares.select("entity", "municipality_code", "share"), on="entity", how="left"
    )
    return joined.select(
        "entity",
        "municipality_code",
        "month_start",
        (
            pl.when(pl.col("share").is_not_null())
            .then((pl.col("predicted") * pl.col("share")).clip(0.0, None))
            .otherwise(None)
        ).alias("cases"),
        "share",
    )


def hospitalize(municipal_cases: pl.DataFrame, shares: pl.DataFrame) -> pl.DataFrame:
    """Add ``hospitalized`` = cases x the municipality's 2023-2025 hospitalization rate."""
    rates = shares.select("municipality_code", "hospitalization_rate").unique()
    joined = municipal_cases.join(rates, on="municipality_code", how="left")
    return joined.with_columns(
        (
            pl.when(pl.col("hospitalization_rate").is_not_null() & pl.col("cases").is_not_null())
            .then((pl.col("cases") * pl.col("hospitalization_rate")).clip(0.0, None))
            .otherwise(None)
        ).alias("hospitalized")
    )


def assign_to_facilities(municipal_hospitalized: pl.DataFrame, split: pl.DataFrame) -> pl.DataFrame:
    """Split municipal hospitalizations among facilities by ``weight``.

    ``municipal_hospitalized``: ``municipality_code, month_start, hospitalized``. ``split``:
    ``municipality_code, facility_id, weight``. The weights of one municipality add up to one.
    """
    joined = municipal_hospitalized.join(
        split.select("municipality_code", "facility_id", "weight"),
        on="municipality_code",
        how="left",
    )
    return joined.select(
        "facility_id",
        "municipality_code",
        "month_start",
        (
            pl.when(pl.col("weight").is_not_null() & pl.col("hospitalized").is_not_null())
            .then((pl.col("hospitalized") * pl.col("weight")).clip(0.0, None))
            .otherwise(None)
        ).alias("hospitalized"),
        "weight",
    )


def build(paths: Paths, directory: Path | None = None) -> pl.DataFrame:
    """Read the gold tables and return the facility forecast (does not write by default)."""
    con = duckdb.connect(str(paths.database), read_only=True)
    try:
        forecast = con.sql("SELECT entity, month_start, predicted FROM gold.entity_forecast").pl()
        shares = con.sql(
            "SELECT entity, municipality_code, share, hospitalization_rate "
            "FROM gold.municipal_shares"
        ).pl()
        split = con.sql(
            "SELECT municipality_code, facility_id, weight FROM gold.municipality_hospital_split"
        ).pl()
    finally:
        con.close()
    municipal = hospitalize(distribute_entity_cases(forecast, shares), shares)
    result = assign_to_facilities(
        municipal.select("municipality_code", "month_start", "hospitalized"), split
    )
    if directory is not None:
        directory.mkdir(parents=True, exist_ok=True)
        result.write_parquet(directory / "facility_forecast.parquet")
    return result


def _months(frame: pl.DataFrame) -> list[date]:
    return sorted(frame["month_start"].unique().to_list())


def main(argv: list[str] | None = None) -> int:
    del argv
    paths = Paths.from_root()
    result = build(paths, paths.gold / "forecasts")
    print(f"facility_forecast.parquet -> {result.height:,} filas; meses {len(_months(result))}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
