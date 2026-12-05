"""Download INS weekly epidemiological bulletins (BES) for a whole year.

The INS uses at least two URL patterns for the same document and occasionally changes
them. Every candidate is tried; failures are reported instead of silently ignored.
"""

from __future__ import annotations

import logging
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

BASE_URL = "https://www.ins.gov.co"
URL_PATTERNS: tuple[str, ...] = (
    "{base}/buscador-eventos/BoletinEpidemiologico/{year}_Boletin_epidemiologico_semana_{week}.pdf",
    "{base}/BibliotecaDigital/{year}-bulletin-epidemiologico-semana-{week}.pdf",
    "{base}/BibliotecaDigital/{year}_Boletin_epidemiologico_semana_{week}.pdf",
)

BytesOpener = Callable[[str, float], bytes]


def _open_bytes(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "dengue-pipeline"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return bytes(response.read())


@dataclass(frozen=True)
class DownloadResult:
    year: int
    week: int
    path: Path | None
    url: str | None
    status: str


def candidate_urls(year: int, week: int) -> list[str]:
    return [pattern.format(base=BASE_URL, year=year, week=week) for pattern in URL_PATTERNS]


def download_bulletin(
    year: int,
    week: int,
    destination: Path,
    *,
    opener: BytesOpener = _open_bytes,
    timeout: float = 120.0,
    retries: int = 2,
) -> DownloadResult:
    """Try every known URL pattern and save the first valid PDF."""
    target = destination / f"bes_{year}_s{week:02d}.pdf"
    if target.is_file() and target.stat().st_size > 1024:
        return DownloadResult(year, week, target, None, "cached")
    destination.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for url in candidate_urls(year, week):
        for attempt in range(1, retries + 1):
            try:
                payload = opener(url, timeout)
                if not payload.startswith(b"%PDF"):
                    errors.append(f"{url}: not a PDF")
                    break
                target.write_bytes(payload)
                log.info("Bulletin downloaded: %s", target.name)
                return DownloadResult(year, week, target, url, "downloaded")
            except OSError as error:
                errors.append(f"{url}: {error}")
                if attempt == retries:
                    break
    return DownloadResult(year, week, None, None, "; ".join(errors) or "not found")


def download_year(
    year: int,
    weeks: Iterable[int],
    destination: Path,
    *,
    opener: BytesOpener = _open_bytes,
) -> list[DownloadResult]:
    return [download_bulletin(year, week, destination, opener=opener) for week in weeks]


def write_report(results: Iterable[DownloadResult], path: Path) -> Path:
    lines = ["year,week,status,file,url,error"]
    for result in results:
        file_name = result.path.name if result.path else ""
        url = result.url or ""
        error = "" if result.status in {"downloaded", "cached"} else result.status
        lines.append(
            f"{result.year},{result.week},{result.status},{file_name},{url},"
            f'"{error.replace(chr(34), chr(39))}"'
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
