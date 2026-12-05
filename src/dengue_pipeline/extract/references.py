"""Download and build national reference datasets.

DIVIPOLA, boundary GeoJSON and population projections are small public files that
give every other layer stable department and municipality codes. The downloads are
kept under ``datasets/`` and only their documentation is versioned.
"""

from __future__ import annotations

import json
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import polars as pl

from dengue_pipeline.config import DIVIPOLA_DATASET, SOCRATA_BASE
from dengue_pipeline.text import normalize_name

DIVIPOLA_URL = f"{SOCRATA_BASE}/{DIVIPOLA_DATASET}.json"
GEOJSON_URLS: dict[str, str] = {
    "departamentos": (
        "https://raw.githubusercontent.com/caticoa3/colombia_mapa/master/"
        "co_2018_MGN_DPTO_POLITICO.geojson"
    ),
    "municipios": (
        "https://raw.githubusercontent.com/caticoa3/colombia_mapa/master/"
        "co_2018_MGN_MPIO_POLITICO.geojson"
    ),
}
POPULATION_URL = (
    "https://www.dane.gov.co/files/censo2018/proyecciones-de-poblacion/"
    "Municipal/PPED-AreaMun-2018-2042_VP.xlsx"
)

DIVIPOLA_COLUMNS: tuple[str, ...] = (
    "cod_dpto",
    "dpto",
    "cod_mpio",
    "nom_mpio",
    "tipo_municipio",
    "longitud",
    "latitud",
)

#: Districts reported separately by the INS bulletin.
DISTRICTS: dict[str, str] = {
    "08001": "Barranquilla",
    "11001": "Bogotá, D.C.",
    "13001": "Cartagena de Indias",
    "47001": "Santa Marta",
    "76001": "Santiago de Cali",
    "76109": "Buenaventura",
}

#: Initial IDEAM name aliases. More are added after downloading stations.
INITIAL_ALIASES: tuple[tuple[str, str, str], ...] = (
    ("VALLE DEL CAUCA", "CALI", "SANTIAGO DE CALI"),
    ("VALLE DEL CAUCA", "BUGA", "GUADALAJARA DE BUGA"),
    ("BOLÍVAR", "CARTAGENA", "CARTAGENA DE INDIAS"),
    ("MAGDALENA", "SANTA MARTA", "SANTA MARTA"),
    ("BOGOTÁ, D.C.", "BOGOTA", "BOGOTÁ, D.C."),
)

BytesOpener = Callable[[str, float], bytes]
JsonOpener = Callable[[str, float], Any]


def _open_bytes(url: str, timeout: float = 120.0) -> bytes:
    request = urllib.request.Request(url, headers={"Accept": "*/*"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return bytes(response.read())


def _open_json(url: str, timeout: float = 120.0) -> Any:
    return json.loads(_open_bytes(url, timeout))


def download_divipola(
    destination: Path,
    *,
    opener: JsonOpener = _open_json,
) -> pl.DataFrame:
    """Download every DIVIPOLA municipality and write it as UTF-8 CSV."""
    rows = opener(f"{DIVIPOLA_URL}?$limit=50000", 120.0)
    data = pl.DataFrame(rows, infer_schema_length=None)
    missing = [column for column in DIVIPOLA_COLUMNS if column not in data.columns]
    if missing:
        raise ValueError(f"DIVIPOLA response is missing columns: {missing}")
    data = data.select(DIVIPOLA_COLUMNS).with_columns(pl.all().cast(pl.Utf8))
    destination.parent.mkdir(parents=True, exist_ok=True)
    data.write_csv(destination)
    return data


def download_geojson(
    destination: Path,
    *,
    level: str,
    opener: BytesOpener = _open_bytes,
) -> Path:
    """Download a DANE-derived boundary file as GeoJSON."""
    try:
        url = GEOJSON_URLS[level]
    except KeyError as error:
        raise ValueError(f"Unknown GeoJSON level {level!r}.") from error
    payload = opener(url, 120.0)
    parsed = json.loads(payload)
    if parsed.get("type") != "FeatureCollection":
        raise ValueError(f"{url} did not return a GeoJSON FeatureCollection.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(payload)
    return destination


def download_population(
    destination: Path,
    *,
    opener: BytesOpener = _open_bytes,
) -> Path:
    """Download DANE municipal population projections as XLSX."""
    payload = opener(POPULATION_URL, 120.0)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(payload)
    return destination


def build_territorial_entities(divipola_path: Path, destination: Path) -> pl.DataFrame:
    """Create the INS-style entity reference: departments plus districts."""
    divipola = pl.read_csv(divipola_path, infer_schema=False).select(DIVIPOLA_COLUMNS)
    divipola = divipola.with_columns(
        pl.col("cod_dpto").cast(pl.Utf8).str.zfill(2),
        pl.col("cod_mpio").cast(pl.Utf8).str.zfill(5),
    )

    departments = (
        divipola.filter(pl.col("cod_dpto") != "11")
        .select(
            pl.col("dpto").alias("entidad_territorial"),
            pl.lit("departamento").alias("tipo"),
            pl.col("cod_dpto"),
            pl.lit(None, dtype=pl.Utf8).alias("cod_mpio"),
        )
        .unique(subset=["cod_dpto"])
        .sort("cod_dpto")
    )

    districts = (
        divipola.filter(pl.col("cod_mpio").is_in(list(DISTRICTS)))
        .select(
            pl.col("nom_mpio").alias("entidad_territorial"),
            pl.lit("distrito").alias("tipo"),
            pl.col("cod_dpto"),
            pl.col("cod_mpio"),
        )
        .sort("cod_mpio")
    )

    entities = pl.concat([departments, districts]).sort(["tipo", "cod_dpto", "cod_mpio"])
    destination.parent.mkdir(parents=True, exist_ok=True)
    entities.write_csv(destination)
    return entities


def build_initial_aliases(divipola_path: Path, destination: Path) -> pl.DataFrame:
    """Write the starting IDEAM → DIVIPOLA alias table with known tricky names."""
    divipola = pl.read_csv(divipola_path, infer_schema=False)
    lookup = {
        (normalize_name(row["dpto"]), normalize_name(row["nom_mpio"])): row["nom_mpio"]
        for row in divipola.iter_rows(named=True)
    }
    rows = []
    for department, ideam_name, divipola_name in INITIAL_ALIASES:
        target = lookup.get((normalize_name(department), normalize_name(divipola_name)))
        rows.append(
            {
                "departamento": department,
                "municipio_ideam": ideam_name,
                "municipio_divipola": target or divipola_name,
            }
        )
    aliases = pl.DataFrame(rows)
    destination.parent.mkdir(parents=True, exist_ok=True)
    aliases.write_csv(destination)
    return aliases
