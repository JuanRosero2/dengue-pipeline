"""Download SIVIGILA microdata from the INS SharePoint portal.

The public portal exposes its document library through a SharePoint REST API.
Files are large and are stored under ``datasets/sivigila/``; downloads are
skipped when a non-empty local copy already exists.
"""

from __future__ import annotations

import json
import logging
import shutil
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

BASE_URL = "https://portalsivigila.ins.gov.co"
LIST_NAME = "Microdatos"
EVENT_CODES: dict[str, str] = {"dengue": "210", "severe_dengue": "220"}

JsonOpener = Callable[[str, float], Any]


def _open_json(url: str, timeout: float) -> Any:
    request = urllib.request.Request(url, headers={"Accept": "application/json;odata=verbose"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def list_items_url(event_code: str, year: int) -> str:
    params = {
        "$select": "FileRef,FileLeafRef,CodigoEvento,A_x00f1_o,NombreEvento",
        "$filter": (f"(CodigoEvento eq '{event_code}') and (A_x00f1_o eq '{year}')"),
    }
    query = urllib.parse.urlencode(params)
    return f"{BASE_URL}/_api/web/lists/GetByTitle('{LIST_NAME}')/items?{query}"


def file_url(file_ref: str) -> str:
    quoted = urllib.parse.quote(file_ref, safe="/")
    return (
        f"{BASE_URL}/_api/Web/GetFileByServerRelativeUrl('{quoted}')/"
        "$value?binaryStringResponseBody=true"
    )


def find_file(
    event_code: str,
    year: int,
    *,
    opener: JsonOpener = _open_json,
    timeout: float = 120.0,
) -> dict[str, Any] | None:
    """Return the portal item for one event and year, if it exists."""
    payload = opener(list_items_url(event_code, year), timeout)
    results = payload.get("d", {}).get("results", [])
    return results[0] if results else None


def download_item(
    item: dict[str, Any],
    destination: Path,
    *,
    timeout: float = 600.0,
) -> Path:
    """Stream one portal file to disk, skipping a complete existing copy."""
    filename = str(item["FileLeafRef"])
    target = destination / filename
    if target.is_file() and target.stat().st_size > 0:
        log.info("SIVIGILA already downloaded: %s", target.name)
        return target

    destination.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    request = urllib.request.Request(
        file_url(str(item["FileRef"])),
        headers={"Accept": "application/octet-stream"},
    )
    with (
        urllib.request.urlopen(request, timeout=timeout) as response,
        partial.open("wb") as output,
    ):
        shutil.copyfileobj(response, output, length=1024 * 1024)
    partial.replace(target)
    log.info("SIVIGILA downloaded: %s (%s bytes)", target.name, target.stat().st_size)
    return target


def download_dengue_years(
    years: Iterable[int],
    destination: Path,
    *,
    events: Iterable[str] = ("210", "220"),
    opener: JsonOpener = _open_json,
) -> tuple[list[Path], list[tuple[str, int, str]]]:
    """Download dengue files for the requested years.

    Return the downloaded paths and a list of failures as
    ``(event_code, year, reason)`` so the caller can report them.
    """
    downloaded: list[Path] = []
    failures: list[tuple[str, int, str]] = []
    for event_code in events:
        for year in years:
            try:
                item = find_file(event_code, year, opener=opener)
            except OSError as error:
                failures.append((event_code, year, f"lookup failed: {error}"))
                continue
            if item is None:
                failures.append((event_code, year, "not published"))
                continue
            try:
                downloaded.append(download_item(item, destination))
            except OSError as error:
                failures.append((event_code, year, f"download failed: {error}"))
    return downloaded, failures
