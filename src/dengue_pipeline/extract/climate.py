"""Download daily climate per municipality from the Open-Meteo archive (task T04).

Why Open-Meteo and why not every municipality:

* NASA POWER (0.5° grid) places Cali at 2,112 m and Neiva at 1,403 m: its 2023 mean
  temperature is 5-7 °C below Open-Meteo's (16.6 vs 21.8 °C in Cali), which would distort
  any temperature effect on the mosquito. Open-Meteo's cells sit near the real towns.
* The free Open-Meteo plan counts every 2 weeks x 10 variables per location as one call
  (5,000 per hour, 10,000 per day). Ten years of three variables cost about 78 calls per
  municipality, so only priority municipalities are downloaded (see
  ``priority_municipalities``). Each municipality is cached as it arrives, so an
  interrupted download resumes where it stopped.

Values are reanalysis/model grid data at the DIVIPOLA reference point, not station data.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

from dengue_pipeline.config import SOCRATA_BASE

log = logging.getLogger(__name__)

JsonOpener = Callable[[str, float], Any]

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
DAILY_VARIABLES: tuple[str, ...] = (
    "temperature_2m_mean",
    "precipitation_sum",
    "relative_humidity_2m_mean",
)
#: Extra Open-Meteo variables for models that use more than the three core ones. Request
#: them with ``download-climate --extended``; the default download stays at three variables
#: because the free plan counts variables per call.
EXTENDED_VARIABLES: tuple[str, ...] = (
    *DAILY_VARIABLES,
    "temperature_2m_max",
    "temperature_2m_min",
    "dew_point_2m_mean",
    "et0_fao_evapotranspiration",
    "soil_moisture_0_to_10cm_mean",
    "precipitation_hours",
)


@dataclass(frozen=True)
class Location:
    municipality_code: str
    latitude: float
    longitude: float


def _open_json(url: str, timeout: float) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": "dengue-pipeline"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def estimated_calls(start: date, end: date, variables: int = len(DAILY_VARIABLES)) -> float:
    """Open-Meteo's fractional call count for one location.

    >>> round(estimated_calls(date(2016, 1, 1), date(2025, 12, 31)), 1)
    78.3
    """
    days = (end - start).days + 1
    return max(days / 14, 1.0) * variables / 10


def priority_municipalities(
    dataset_id: str,
    *,
    years: Iterable[int],
    limit: int,
    opener: JsonOpener = _open_json,
) -> pl.DataFrame:
    """Rank municipalities by dengue cases (events 210 + 220) in the SIVIGILA aggregate."""
    year_list = ", ".join(f"'{int(y)}'" for y in years)
    params = {
        "$select": "cod_mun_o, sum(conteo) AS casos",
        "$where": f"cod_eve IN ('210', '220') AND ano IN ({year_list})",
        "$group": "cod_mun_o",
        "$order": "casos DESC, cod_mun_o",
        "$limit": str(limit),
    }
    rows = opener(f"{SOCRATA_BASE}/{dataset_id}.json?{urllib.parse.urlencode(params)}", 120.0)
    data = pl.DataFrame(
        [{"cod_mun_o": str(r["cod_mun_o"]), "casos": str(r["casos"])} for r in rows],
        schema={"cod_mun_o": pl.Utf8, "casos": pl.Utf8},
    )
    return data.with_row_index("rango", offset=1).with_columns(pl.col("rango").cast(pl.Utf8))


def daily_url(
    location: Location,
    start: date,
    end: date,
    variables: tuple[str, ...] = DAILY_VARIABLES,
) -> str:
    params = {
        "latitude": f"{location.latitude:.6f}",
        "longitude": f"{location.longitude:.6f}",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "daily": ",".join(variables),
        "timezone": "America/Bogota",
    }
    return f"{ARCHIVE_URL}?{urllib.parse.urlencode(params)}"


def parse_daily(
    payload: dict[str, Any],
    municipality_code: str,
    variables: tuple[str, ...] = DAILY_VARIABLES,
) -> pl.DataFrame:
    """Turn an archive response into one text row per day, keeping the grid cell used."""
    daily = payload["daily"]
    rows = len(daily["time"])
    columns: dict[str, list[str | None]] = {
        "municipality_code": [municipality_code] * rows,
        "date": [str(v) for v in daily["time"]],
    }
    for variable in variables:
        columns[variable] = [None if v is None else str(v) for v in daily[variable]]
    for key in ("latitude", "longitude", "elevation"):
        columns[f"grid_{key}"] = [str(payload.get(key))] * rows
    return pl.DataFrame(columns, schema=dict.fromkeys(columns, pl.Utf8))


def download_daily(
    locations: Iterable[Location],
    start: date,
    end: date,
    cache: Path,
    *,
    variables: tuple[str, ...] = DAILY_VARIABLES,
    opener: JsonOpener = _open_json,
    pause: float = 9.0,
    rate_limit_wait: float = 600.0,
    max_rate_limit_waits: int = 12,
    sleep: Callable[[float], None] = time.sleep,
) -> pl.DataFrame:
    """Download each location once (cached), pausing to respect the per-minute limit.

    On HTTP 429 the download waits ``rate_limit_wait`` seconds and retries, up to
    ``max_rate_limit_waits`` times in total (the hourly quota resets within an hour).
    """
    cache.mkdir(parents=True, exist_ok=True)
    waits = 0
    for location in locations:
        target = cache / f"{location.municipality_code}.parquet"
        if target.is_file():
            continue
        while True:
            try:
                payload = opener(daily_url(location, start, end, variables), 120.0)
                break
            except urllib.error.HTTPError as error:
                if error.code != 429 or waits >= max_rate_limit_waits:
                    raise
                waits += 1
                log.warning("Open-Meteo limit reached; waiting %ss (%s)", rate_limit_wait, waits)
                sleep(rate_limit_wait)
        parse_daily(payload, location.municipality_code, variables).write_parquet(target)
        log.info("Open-Meteo %s saved", location.municipality_code)
        sleep(pause)
    files = sorted(cache.glob("*.parquet"))
    if not files:
        raise ValueError(f"No cached climate files in {cache}.")
    return pl.concat([pl.read_parquet(f) for f in files]).sort("municipality_code", "date")
