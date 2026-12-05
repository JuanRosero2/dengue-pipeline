"""El Niño/Southern Oscillation (ONI) index from NOAA CPC.

The Oceanic Niño Index is the 3-month running mean of the ERSSTv5 Nino 3.4 anomaly. NOAA
publishes one value per overlapping season (DJF, JFM, ...), each labelled with the year of
its centre month, so DJF 2024 is January 2024. The index is known in advance (it is a
climate state, not a dengue outcome), which makes it a legitimate lagged predictor.

It matters for dengue because El Niño years tend to be warmer and wetter in Colombia, and
the worst epidemics in the series (2010, 2013, 2024) overlap strong El Niño phases.

Run (requires internet)::

    uv run dengue-pipeline download-oni
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ONI_URL = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"
#: Seasons in the order NOAA prints them; the index is the calendar month of the centre.
SEASONS: tuple[str, ...] = (
    "DJF",
    "JFM",
    "FMA",
    "MAM",
    "AMJ",
    "MJJ",
    "JJA",
    "JAS",
    "ASO",
    "SON",
    "OND",
    "NDJ",
)
COLUMNS = ("month_start", "season", "oni_total_c", "oni_anom_c")

TextOpener = Callable[[str, float], str]


def _open_text(url: str, timeout: float) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "dengue-pipeline"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return str(response.read().decode("utf-8", errors="replace"))


def parse_oni(text: str) -> pl.DataFrame:
    """Parse NOAA's fixed-width text into one row per centre month (1950 onwards)."""
    records: list[dict[str, Any]] = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 4 or parts[0] not in SEASONS:
            continue
        season, year, total, anomaly = parts
        month = SEASONS.index(season) + 1
        records.append(
            {
                "month_start": date(int(year), month, 1),
                "season": season,
                "oni_total_c": float(total),
                "oni_anom_c": float(anomaly),
            }
        )
    if not records:
        raise ValueError("No ONI rows parsed; the NOAA format may have changed.")
    return pl.DataFrame(records).sort("month_start")


def download_oni(
    destination: Path,
    manifest_path: Path,
    *,
    opener: TextOpener = _open_text,
) -> dict[str, Any]:
    """Download the ONI, write a CSV and a manifest with its SHA-256."""
    data = parse_oni(opener(ONI_URL, 120.0))
    destination.parent.mkdir(parents=True, exist_ok=True)
    data.write_csv(destination)
    start = data["month_start"].min()
    end = data["month_start"].max()
    if not isinstance(start, date) or not isinstance(end, date):
        raise ValueError("ONI months are not dates.")
    manifest: dict[str, Any] = {
        "extracted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": "NOAA CPC - Oceanic Niño Index (ONI, ERSSTv5 Nino 3.4)",
        "url": ONI_URL,
        "rule": "season labelled by its centre month (DJF = January)",
        "start": start.isoformat(),
        "end": end.isoformat(),
        "rows": data.height,
        "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest
