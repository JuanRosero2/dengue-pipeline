"""Download INS weekly bulletins (BES) of the current year (task T03).

The INS page that lists the bulletins loads them from a public SharePoint document
library (list ``46C5247C-687B-46E8-ABE8-6E38E644CEB9`` under ``/buscador-eventos``). The
same anonymous REST endpoint the page uses returns every file name, so no file name is
guessed. PDFs are large (6-22 MB) and stay in the git-ignored ``datasets/boletines/``.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from datetime import timedelta
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

BASE_URL = "https://www.ins.gov.co"
LIST_URL = (
    f"{BASE_URL}/buscador-eventos/_api/web/lists(guid'46C5247C-687B-46E8-ABE8-6E38E644CEB9')/items"
)
FILE_NAME = re.compile(r"^(?P<year>\d{4})_Boletin_epidemiologico_semana_(?P<week>\d{1,2})\.pdf$")

JsonOpener = Callable[[str, float], Any]


def _open_json(url: str, timeout: float) -> Any:
    request = urllib.request.Request(
        url, headers={"Accept": "application/json;odata=verbose", "User-Agent": "dengue-pipeline"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def list_bulletins(year: int, *, opener: JsonOpener = _open_json) -> dict[int, str]:
    """Return ``{week: file URL}`` for every bulletin of ``year`` in the INS library."""
    params = {
        "$select": "FileRef,FileLeafRef",
        "$filter": f"startswith(FileLeafRef,'{int(year)}_Boletin')",
        "$top": "200",
    }
    payload = opener(f"{LIST_URL}?{urllib.parse.urlencode(params)}", 60.0)
    found: dict[int, str] = {}
    for item in payload.get("d", {}).get("results", []):
        match = FILE_NAME.match(item.get("FileLeafRef", ""))
        if match and int(match["year"]) == year:
            found[int(match["week"])] = BASE_URL + urllib.parse.quote(item["FileRef"])
    return dict(sorted(found.items()))


def download(urls: Iterable[str], directory: Path, *, timeout: float = 300.0) -> list[Path]:
    """Download each PDF once (an existing non-empty file is kept)."""
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for url in urls:
        target = directory / urllib.parse.unquote(url.rsplit("/", 1)[-1])
        if not target.is_file() or target.stat().st_size == 0:
            partial = target.with_suffix(".pdf.part")
            request = urllib.request.Request(url, headers={"User-Agent": "dengue-pipeline"})
            with (
                urllib.request.urlopen(request, timeout=timeout) as response,
                partial.open("wb") as handle,
            ):
                shutil.copyfileobj(response, handle)
            partial.replace(target)
            log.info("Bulletin downloaded: %s", target.name)
        paths.append(target)
    return paths


def month_end_weeks(weeks: Iterable[int], year: int) -> list[int]:
    """Pick, for each month, the last bulletin week whose Saturday falls in that month.

    >>> month_end_weeks(range(1, 10), 2026)
    [4, 8, 9]
    """
    from dengue_pipeline.weeks import week_start_date

    by_month: dict[int, int] = {}
    for week in sorted(set(weeks)):
        saturday = week_start_date(year, week) + timedelta(days=6)
        if saturday.year == year:
            by_month[saturday.month] = week
    return sorted(by_month.values())
