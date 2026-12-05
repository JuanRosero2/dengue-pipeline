"""Download national geography references (task T05).

Three DANE sources, all public:

* DIVIPOLA municipality catalog (datos.gov.co, Socrata).
* MGN 2025 municipality and department boundaries (ArcGIS FeatureServer). The service
  rejects ``resultOffset`` paging, so boundaries are requested one department at a time and
  simplified on the server (``maxAllowableOffset``) to keep the map light.
* Municipal population projections by area (Excel). The header row moves between files
  and the column order differs (2018-2042: ``MPIO, DPMP``; 2005-2017: ``DPMP, MPIO``), so the
  reader finds the header by its labels and keeps the source names unchanged.

Every function returns source fields as text; typing happens in silver.
"""

from __future__ import annotations

import json
import logging
import tempfile
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import fastexcel
import polars as pl

from dengue_pipeline.config import SOCRATA_BASE

log = logging.getLogger(__name__)

JsonOpener = Callable[[str, float], Any]
BytesOpener = Callable[[str, float], bytes]

#: Column that holds the DANE department code in the population Excel header row.
POPULATION_HEADER_MARKER = "DP"
#: Labels that identify the population header row (both files share them).
POPULATION_HEADER_LABELS = frozenset({"DP", "DPNOM", "MPIO", "DPMP", "AÑO"})


def _open_bytes(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "dengue-pipeline"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data: bytes = response.read()
        return data


def _open_json(url: str, timeout: float) -> Any:
    return json.loads(_open_bytes(url, timeout))


# --- DIVIPOLA ----------------------------------------------------------------


def download_divipola(
    dataset_id: str, *, opener: JsonOpener = _open_json, timeout: float = 90.0
) -> pl.DataFrame:
    """Return the full DIVIPOLA municipality catalog with every field as text."""
    params = {"$limit": "50000", "$order": "cod_mpio"}
    url = f"{SOCRATA_BASE}/{dataset_id}.json?{urllib.parse.urlencode(params)}"
    rows: list[dict[str, Any]] = opener(url, timeout)
    if not rows:
        raise ValueError(f"DIVIPOLA {dataset_id} returned no rows.")
    columns = list(dict.fromkeys(key for row in rows for key in row))
    records = [{c: _to_text(row.get(c)) for c in columns} for row in rows]
    return pl.DataFrame(records, schema=dict.fromkeys(columns, pl.Utf8))


# --- MGN boundaries ----------------------------------------------------------


def boundary_query_url(
    layer_url: str,
    *,
    where: str,
    fields: Sequence[str],
    tolerance: float,
) -> str:
    """Build a GeoJSON query in WGS84 with server-side simplification."""
    params = {
        "where": where,
        "outFields": ",".join(fields),
        "returnGeometry": "true",
        "outSR": "4326",
        "f": "geojson",
        "maxAllowableOffset": str(tolerance),
        "geometryPrecision": "5",
    }
    return f"{layer_url}/query?{urllib.parse.urlencode(params)}"


def download_boundaries(
    layer_url: str,
    *,
    department_field: str,
    department_codes: Iterable[str],
    code_field: str,
    fields: Sequence[str],
    tolerance: float,
    opener: JsonOpener = _open_json,
    timeout: float = 180.0,
) -> dict[str, Any]:
    """Download a layer one department at a time and merge it into one FeatureCollection.

    Features are sorted by ``code_field`` so repeated downloads produce identical files.
    """
    features: list[dict[str, Any]] = []
    for code in sorted(set(department_codes)):
        if not code.isdigit():
            raise ValueError(f"Invalid department code {code!r}.")
        url = boundary_query_url(
            layer_url, where=f"{department_field} = '{code}'", fields=fields, tolerance=tolerance
        )
        page = opener(url, timeout)
        if "error" in page:
            raise RuntimeError(f"MGN query for department {code} failed: {page['error']}")
        if page.get("exceededTransferLimit") or (page.get("properties") or {}).get(
            "exceededTransferLimit"
        ):
            raise RuntimeError(f"MGN response for department {code} was truncated.")
        batch = page.get("features", [])
        log.info("MGN department %s: %s features", code, len(batch))
        features.extend(batch)
    for feature in features:
        feature.pop("id", None)
    features.sort(key=lambda f: str(f.get("properties", {}).get(code_field)))
    return {"type": "FeatureCollection", "features": features}


def boundary_attributes(collection: dict[str, Any]) -> pl.DataFrame:
    """Return feature properties as text, plus whether each feature has a geometry."""
    records = []
    for feature in collection.get("features", []):
        properties = {k: _to_text(v) for k, v in (feature.get("properties") or {}).items()}
        properties["has_geometry"] = "true" if feature.get("geometry") else "false"
        records.append(properties)
    if not records:
        raise ValueError("The FeatureCollection has no features.")
    columns = list(dict.fromkeys(key for row in records for key in row))
    return pl.DataFrame(
        [{c: row.get(c) for c in columns} for row in records],
        schema=dict.fromkeys(columns, pl.Utf8),
    )


def write_geojson(collection: dict[str, Any], path: Path) -> None:
    """Write compact, deterministic GeoJSON (UTF-8, no spaces)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(collection, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def read_geojson(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


# --- Population projections --------------------------------------------------


def _find_header_row(sheet: pl.DataFrame) -> int:
    for index, row in enumerate(sheet.iter_rows()):
        labels = {str(v).strip() for v in row if v is not None}
        if labels >= POPULATION_HEADER_LABELS:
            return index
    raise ValueError("Population header row (DP, DPNOM, MPIO, DPMP, AÑO) not found.")


def _population_sheet(path: Path) -> str:
    reader = fastexcel.read_excel(path)
    for name in reader.sheet_names:
        sheet = reader.load_sheet(name, header_row=None, n_rows=20).to_polars()
        try:
            _find_header_row(sheet)
        except ValueError:
            continue
        return str(name)
    raise ValueError(f"{path.name}: no sheet with the population table.")


def read_population_excel(path: Path, *, source_file: str | None = None) -> pl.DataFrame:
    """Read a DANE municipal projection file, keeping source columns and values as text.

    Notes and footer lines are dropped: only rows whose ``DP`` cell is a two-digit
    department code are data rows. ``archivo_fuente`` records the file each row came from.
    """
    sheet_name = _population_sheet(path)
    sheet = (
        fastexcel.read_excel(path)
        .load_sheet(sheet_name, header_row=None, dtypes="string")
        .to_polars()
    )
    header_index = _find_header_row(sheet)
    header = [str(v).strip() if v is not None else "" for v in sheet.row(header_index)]
    if len(set(header)) != len(header) or "" in header:
        raise ValueError(f"{path.name}: unexpected header {header}.")
    body = sheet.slice(header_index + 1).rename(dict(zip(sheet.columns, header, strict=True)))
    body = body.with_columns(pl.all().cast(pl.Utf8).str.strip_chars())
    data = body.filter(pl.col(POPULATION_HEADER_MARKER).str.contains(r"^\d{2}$"))
    log.info("%s: %s population rows (sheet %s)", path.name, data.height, sheet_name)
    return data.with_columns(pl.lit(source_file or path.name).alias("archivo_fuente"))


def download_population(
    files: dict[str, str], *, opener: BytesOpener = _open_bytes, timeout: float = 180.0
) -> pl.DataFrame:
    """Download each Excel file to a temporary folder and stack the population rows."""
    frames = []
    with tempfile.TemporaryDirectory() as tmp:
        for filename, url in files.items():
            path = Path(tmp) / filename
            path.write_bytes(opener(url, timeout))
            frames.append(read_population_excel(path, source_file=filename))
    # The value column is named TOTAL in one file and Población in the other: keep both.
    return pl.concat(frames, how="diagonal")


def _to_text(value: Any) -> str | None:
    return None if value is None else str(value)
