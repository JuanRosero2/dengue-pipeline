"""Aggregate national SIVIGILA microdata into publishable counts (task T01).

The INS files (one row per notified case, ``Datos_AAAA_EEE.xlsx``, downloaded with
``dengue-pipeline --scope national download-sivigila``) stay on the local machine under the
git-ignored ``datasets/sivigila/``. Only aggregated counts leave this module:

* municipality (occurrence) x symptom-onset month x event: cases and hospitalized cases;
* reporting site (UPGD, ``cod_pre`` + ``cod_sub``) x hospitalization month x event:
  hospitalized cases;
* reporting site x hospitalization year x municipality of occurrence x municipality of
  residence x event: hospitalized cases (where each site's patients come from, task T07).

Only the columns needed are read, as text, so the 200 MB files fit in memory.

``ano`` and ``semana`` are the epidemiological year and week of **symptom onset**: they
match ``ini_sin`` in 100% of 2023 rows but ``fec_not`` in only 40%. Each yearly file
therefore holds the cases whose symptoms began that year, including those notified up to
March of the next year, and the monthly series uses the onset month.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

import fastexcel
import polars as pl

log = logging.getLogger(__name__)

#: Source columns read from each file (names are lower-cased first).
COLUMNS: tuple[str, ...] = (
    "cod_eve",
    "ano",
    "semana",
    "ini_sin",
    "fec_not",
    "fec_hos",
    "pac_hos",
    "ajuste",
    "cod_dpto_o",
    "cod_mun_o",
    "cod_dpto_r",
    "cod_mun_r",
    "cod_pre",
    "cod_sub",
)


def read_selected(path: Path) -> pl.DataFrame:
    """Read the needed columns of one INS Excel file as text, plus its file name."""
    reader = fastexcel.read_excel(path)
    sheet = reader.load_sheet(
        0, use_columns=lambda column: column.name.lower() in COLUMNS, dtypes="string"
    )
    data = sheet.to_polars()
    data = data.rename({c: c.lower() for c in data.columns})
    missing = [c for c in COLUMNS if c not in data.columns]
    if missing:
        raise ValueError(f"{path.name}: missing SIVIGILA columns {missing}.")
    data = data.select(COLUMNS).with_columns(pl.all().str.strip_chars())
    log.info("%s: %s rows", path.name, data.height)
    return data.with_columns(pl.lit(path.name).alias("archivo"))


def read_microdata(paths: Sequence[Path]) -> pl.DataFrame:
    if not paths:
        raise FileNotFoundError("No SIVIGILA files (Datos_AAAA_EEE.xlsx) were given.")
    return pl.concat([read_selected(p) for p in sorted(paths)])


#: Aggregation SQL; needs the macros from sql/macros.sql and a ``microdata`` relation.
MUNICIPALITY_SQL = """
SELECT
    municipality_code(cod_dpto_o, cod_mun_o) AS cod_mun_o,
    strftime(date_trunc('month', parse_date_text(ini_sin)), '%Y-%m-%d') AS mes_inicio_sintomas,
    clean_code(cod_eve) AS cod_eve,
    count(*) AS casos,
    count(*) FILTER (WHERE clean_code(pac_hos) = '1') AS hospitalizados
FROM microdata
WHERE upper(clean_code(coalesce(ajuste, '0'))) NOT IN ('6', 'D')
  AND parse_date_text(ini_sin) IS NOT NULL
GROUP BY ALL
ORDER BY ALL
"""

FACILITY_SQL = """
SELECT
    lpad(clean_code(cod_pre), 10, '0') || lpad(clean_code(cod_sub), 2, '0') AS codigo_sede,
    strftime(date_trunc('month', parse_date_text(fec_hos)), '%Y-%m-%d') AS mes_hospitalizacion,
    clean_code(cod_eve) AS cod_eve,
    count(*) AS hospitalizados
FROM microdata
WHERE upper(clean_code(coalesce(ajuste, '0'))) NOT IN ('6', 'D')
  AND clean_code(pac_hos) = '1'
  AND parse_date_text(fec_hos) IS NOT NULL
GROUP BY ALL
ORDER BY ALL
"""

CATCHMENT_SQL = """
SELECT
    lpad(clean_code(cod_pre), 10, '0') || lpad(clean_code(cod_sub), 2, '0') AS codigo_sede,
    year(parse_date_text(fec_hos)) AS anio_hospitalizacion,
    municipality_code(cod_dpto_o, cod_mun_o) AS cod_mun_o,
    municipality_code(cod_dpto_r, cod_mun_r) AS cod_mun_r,
    clean_code(cod_eve) AS cod_eve,
    count(*) AS hospitalizados
FROM microdata
WHERE upper(clean_code(coalesce(ajuste, '0'))) NOT IN ('6', 'D')
  AND clean_code(pac_hos) = '1'
  AND parse_date_text(fec_hos) IS NOT NULL
GROUP BY ALL
ORDER BY ALL
"""

QUALITY_SQL = """
SELECT
    archivo,
    count(*) AS filas,
    count(*) FILTER (WHERE upper(clean_code(coalesce(ajuste, '0'))) IN ('6', 'D'))
        AS descartados,
    count(*) FILTER (WHERE parse_date_text(ini_sin) IS NULL) AS sin_inicio_sintomas,
    count(*) FILTER (WHERE clean_code(pac_hos) = '1') AS hospitalizados,
    count(*) FILTER (WHERE clean_code(pac_hos) = '1' AND parse_date_text(fec_hos) IS NULL)
        AS hospitalizados_sin_fecha
FROM microdata
GROUP BY archivo
ORDER BY archivo
"""
