"""Daily climate for January-November 2026 in the priority municipalities (Open-Meteo).

The 2016-2025 climate (T04) feeds gold.municipality_monthly_climate and is pinned by tests;
2026 goes to a separate file so the forecast from the 2026 bulletins can be evaluated with
climate (forecast_entities) without changing that table. Same 106 municipalities, same
variables, same source and licence (Open-Meteo, CC BY 4.0).

Run (needs internet, about 16 minutes: Open-Meteo asks for a pause between requests)::

    uv run python -m dengue_pipeline.climate_2026
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl

from dengue_pipeline.config import Paths
from dengue_pipeline.extract import climate

START = date(2026, 1, 1)
END = date(2026, 11, 30)


def target(paths: Paths) -> Path:
    return paths.climate / "openmeteo_diario_2026.parquet"


def download(paths: Paths) -> dict[str, Any]:
    priority = pl.read_csv(paths.climate_priority, infer_schema=False)
    catalog = pl.read_csv(paths.divipola_national, infer_schema=False)
    points = {
        row["cod_mpio"]: (
            float(row["latitud"].replace(",", ".")),
            float(row["longitud"].replace(",", ".")),
        )
        for row in catalog.iter_rows(named=True)
    }
    codes = [c.zfill(5) for c in priority["cod_mun_o"].to_list()]
    locations = [climate.Location(c, *points[c]) for c in codes]
    daily = climate.download_daily(locations, START, END, paths.climate / "cache_2026")
    daily = daily.filter(pl.col("municipality_code").is_in(codes))
    out = target(paths)
    daily.write_parquet(out, compression="zstd")
    manifest = {
        "extracted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": "Open-Meteo archive API (CC BY 4.0)",
        "url": climate.ARCHIVE_URL,
        "variables": list(climate.DAILY_VARIABLES),
        "start": START.isoformat(),
        "end": END.isoformat(),
        "municipalities": len(set(daily["municipality_code"].to_list())),
        "rows": daily.height,
        "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
    }
    (paths.climate / "manifiesto_2026.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download 2026 daily climate (Open-Meteo).")
    parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print(json.dumps(download(Paths.from_root()), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
