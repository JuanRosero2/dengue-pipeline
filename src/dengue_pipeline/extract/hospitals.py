"""Download health-facility sites and installed capacity from SISPRO (task T06).

SISPRO publishes the REPS registry through an ArcGIS MapServer. Queries return at most
1,500 rows, so every layer is read by first asking for its object IDs and then fetching
them in batches. Field names arrive fully qualified (``SIGMPS.DBO.Prestador.Camas``);
only the last part is kept.

Scope and data minimization: only sites with installed beds (``Camas > 0``) are kept.
That is the capacity DengueMonitor plans with, and it leaves out independent professionals
(natural persons). ``ClaseDePrestador`` cannot be used to select IPS: it is empty for
10,047 of 12,250 sites. Contact fields (phone, e-mail, NIT, neighborhood) are never kept.

The public service-group table links only 17,695 of 198,254 rows to a site code, so
emergency or inpatient services cannot be identified reliably from SISPRO.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from typing import Any

import polars as pl

log = logging.getLogger(__name__)

JsonOpener = Callable[[str, float], Any]

#: Facility fields kept from layer 2 (IPS and installed capacity).
FACILITY_FIELDS: tuple[str, ...] = (
    "OBJECTID",
    "CodigoHabilitacion",
    "CodigoPrestador",
    "NombrePrestador",
    "Nombre",
    "ClaseDePrestador",
    "NaturalezaJuridica",
    "NivelAtencion",
    "IndicadorHabilitacion",
    "TipoSede",
    "Ese",
    "CodigoDepartamento",
    "CodigoMunicipio",
    "NOM_MPIO",
    "Direccion",
    "TipoZona",
    "MetodoUbicacion",
    "FechaREPS",
    "CoordX",
    "CoordY",
    "Camas",
    "Salas",
    "Ambulancias",
)

#: Layer 2 filter: sites with installed beds.
FACILITY_WHERE = "SIGMPS.DBO.PrestadorasTodoGrupoCapacidad.Camas > 0"


def _open_json(url: str, timeout: float) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": "dengue-pipeline"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def _query(layer_url: str, params: dict[str, str]) -> str:
    return f"{layer_url}/query?{urllib.parse.urlencode({**params, 'f': 'json'})}"


def _check(page: Any, context: str) -> dict[str, Any]:
    if not isinstance(page, dict) or "error" in page:
        raise RuntimeError(f"SISPRO {context} failed: {page}")
    if page.get("exceededTransferLimit"):
        raise RuntimeError(f"SISPRO {context} was truncated; use smaller batches.")
    return page


def short_name(field: str) -> str:
    """Drop the database prefix from a qualified field name.

    >>> short_name("SIGMPS.DBO.Prestador.Camas")
    'Camas'
    """
    return field.rsplit(".", 1)[-1]


def coded_values(layer_url: str, *, opener: JsonOpener = _open_json) -> dict[str, dict[str, str]]:
    """Return each coded-value domain of a layer as ``{field: {code: label}}``."""
    meta = _check(opener(f"{layer_url}?f=json", 60.0), "layer metadata")
    domains: dict[str, dict[str, str]] = {}
    for field in meta.get("fields", []):
        values = (field.get("domain") or {}).get("codedValues")
        if values:
            domains[short_name(field["name"])] = {str(v["code"]): v["name"] for v in values}
    return domains


def download_layer(
    layer_url: str,
    *,
    where: str,
    fields: Sequence[str] | None = None,
    batch_size: int = 200,
    return_geometry: bool = False,
    opener: JsonOpener = _open_json,
    timeout: float = 180.0,
) -> pl.DataFrame:
    """Download every matching row of a layer with text values, sorted by object ID."""
    ids_page = _check(
        opener(_query(layer_url, {"where": where, "returnIdsOnly": "true"}), timeout), "IDs"
    )
    ids = sorted(ids_page.get("objectIds") or [])
    log.info("%s: %s rows match %r", layer_url.rsplit("/", 1)[-1], len(ids), where)
    records: list[dict[str, str | None]] = []
    for start in range(0, len(ids), batch_size):
        batch = ids[start : start + batch_size]
        params = {
            "objectIds": ",".join(map(str, batch)),
            "outFields": "*",
            "returnGeometry": "true" if return_geometry else "false",
            "outSR": "4326",
        }
        page = _check(opener(_query(layer_url, params), timeout), f"batch at {start}")
        features = page.get("features", [])
        if len(features) != len(batch):
            raise RuntimeError(
                f"SISPRO returned {len(features)} rows for {len(batch)} requested IDs."
            )
        for feature in features:
            # Joined layers repeat short names (OBJECTID, CodigoHabilitacion of the joined
            # table): keep the first, which belongs to the layer's own table.
            attributes: dict[str, Any] = {}
            for key, value in feature["attributes"].items():
                attributes.setdefault(short_name(key), value)
            if fields is not None:
                attributes = {k: attributes.get(k) for k in fields}
            records.append({k: None if v is None else str(v) for k, v in attributes.items()})
    if not records:
        raise ValueError(f"No rows in {layer_url} for {where!r}.")
    columns = list(dict.fromkeys(k for r in records for k in r))
    return pl.DataFrame(
        [{c: r.get(c) for c in columns} for r in records],
        schema=dict.fromkeys(columns, pl.Utf8),
    )
