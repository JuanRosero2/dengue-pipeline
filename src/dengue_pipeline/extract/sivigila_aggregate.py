"""Download the official SIVIGILA weekly aggregate for dengue (task T02).

datos.gov.co ``wns8-p38i`` (INS) publishes notified cases by event, epidemiological week,
year and municipality of occurrence for every event. Only dengue (210) and severe dengue
(220) are requested. Coverage verified on 2026-12-04: 2022-2024. Its Cali 2024 dengue
count (35,604) equals the raw count of the committed INS microdata, so ``conteo`` counts
notifications without removing discarded adjustments.

It has no hospitalization field: hospitalizations need the microdata (task T01).
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from typing import Any

import polars as pl

from dengue_pipeline.config import SOCRATA_BASE

log = logging.getLogger(__name__)

JsonOpener = Callable[[str, float], Any]

COLUMNS = ("cod_eve", "ano", "semana", "cod_dpto_o", "cod_mun_o", "conteo")


def _open_json(url: str, timeout: float) -> Any:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def build_params(events: Iterable[str], *, limit: int, offset: int) -> dict[str, str]:
    event_list = ", ".join(f"'{e}'" for e in events if e.isdigit())
    return {
        "$select": ", ".join(COLUMNS),
        "$where": f"cod_eve IN ({event_list})",
        # A stable order makes paging repeatable.
        "$order": "ano, semana, cod_eve, cod_mun_o",
        "$limit": str(limit),
        "$offset": str(offset),
    }


def download_weekly(
    dataset_id: str,
    events: Iterable[str] = ("210", "220"),
    *,
    opener: JsonOpener = _open_json,
    limit: int = 50_000,
    timeout: float = 120.0,
) -> pl.DataFrame:
    """Return every weekly row for the events, with source field names and text values."""
    event_codes = tuple(events)
    rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        params = build_params(event_codes, limit=limit, offset=offset)
        page = opener(f"{SOCRATA_BASE}/{dataset_id}.json?{urllib.parse.urlencode(params)}", timeout)
        if not isinstance(page, list):
            raise RuntimeError(f"Unexpected SIVIGILA aggregate response: {page}")
        rows.extend(page)
        log.info("SIVIGILA aggregate: %s rows so far", len(rows))
        if len(page) < limit:
            break
        offset += limit
    if not rows:
        raise ValueError(f"No rows for events {event_codes} in {dataset_id}.")
    records = [{c: None if r.get(c) is None else str(r[c]) for c in COLUMNS} for r in rows]
    return pl.DataFrame(records, schema=dict.fromkeys(COLUMNS, pl.Utf8))
