"""Orchestrate bronze -> silver -> gold -> quality checks -> exports.

A production scheduler could call this weekly. The pilot exposes one function
that can run from the terminal, tests or a notebook.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from dengue_pipeline import nowcast, quality, transform, warehouse
from dengue_pipeline.config import (
    CLIMATE_END_DATE,
    CLIMATE_PRIORITY_LIMIT,
    CLIMATE_PRIORITY_YEARS,
    CLIMATE_START_DATE,
    DANE_POPULATION_FILES,
    DIVIPOLA_DATASET,
    IDEAM_DATASETS,
    MGN_DEPARTMENT_LAYER,
    MGN_DEPARTMENT_TOLERANCE,
    MGN_MUNICIPALITY_LAYER,
    MGN_MUNICIPALITY_TOLERANCE,
    MGN_SERVICE,
    NATIONAL_START_DATE,
    PILOT_START_DATE,
    SISPRO_FACILITY_LAYER,
    SISPRO_SERVICE,
    SIVIGILA_AGGREGATE_DATASET,
    SOCRATA_BASE,
    Paths,
    departments_for,
)
from dengue_pipeline.extract import (
    bulletin,
    bulletin_portal,
    climate,
    enso,
    geography,
    hospitals,
    ideam,
    sivigila,
    sivigila_aggregate,
    sivigila_microdata,
)

log = logging.getLogger(__name__)


@dataclass
class PipelineSummary:
    bronze_rows: dict[str, int] = field(default_factory=dict)
    gold_rows: int = 0
    checks: list[quality.CheckResult] = field(default_factory=list)
    sivigila_origin: str = "DESCONOCIDO"
    exports: list[Path] = field(default_factory=list)
    geography_exports: list[Path] = field(default_factory=list)
    hospital_exports: list[Path] = field(default_factory=list)
    climate_exports: list[Path] = field(default_factory=list)
    cases_exports: list[Path] = field(default_factory=list)
    retos_exports: list[Path] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not quality.has_errors(self.checks)


def _load_bulletins(paths: Paths, pdfs: list[Path]) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Parse PDFs once and reuse a cache for large national bulletin sets."""
    if paths.is_pilot:
        return bulletin.extract_bulletins_with_report(pdfs)
    cache = paths.bulletins / "extracted.parquet"
    audit_cache = paths.bulletins / "extraction_audit.parquet"
    newest_pdf = max((path.stat().st_mtime for path in pdfs), default=0.0)
    if (
        cache.is_file()
        and audit_cache.is_file()
        and min(cache.stat().st_mtime, audit_cache.stat().st_mtime) >= newest_pdf
    ):
        return pl.read_parquet(cache), pl.read_parquet(audit_cache)
    data, audit = bulletin.extract_bulletins_with_report(pdfs)
    data.write_parquet(cache)
    audit.write_parquet(audit_cache)
    return data, audit


def load_bronze(
    con: duckdb.DuckDBPyConnection, paths: Paths, *, refresh_ideam: bool = False
) -> dict[str, int]:
    """Extract each source into the bronze schema without transforming its fields."""
    rows: dict[str, int] = {}

    pdfs = sorted(paths.bulletins.glob("*.pdf"))
    bulletin_data, bulletin_audit = _load_bulletins(paths, pdfs)
    rows["bronze.dengue_bulletin"] = warehouse.load_dataframe(
        con, "bronze.dengue_bulletin", bulletin_data
    )
    rows["bronze.bulletin_extraction_audit"] = warehouse.load_dataframe(
        con, "bronze.bulletin_extraction_audit", bulletin_audit
    )

    if not paths.sivigila_cases.is_file():
        raise FileNotFoundError(
            f"Missing {paths.sivigila_cases}. Download the microdata and run "
            "'dengue-pipeline prepare-sivigila <files>' (see docs/fuentes.md)."
        )
    rows["bronze.sivigila"] = warehouse.load_file(con, "bronze.sivigila", paths.sivigila_cases)
    for column in ("cod_dpto_n", "cod_mun_n", "cod_pre", "cod_sub", "nombre_upgd"):
        con.execute(f"ALTER TABLE bronze.sivigila ADD COLUMN IF NOT EXISTS {column} VARCHAR")

    if refresh_ideam:
        download_ideam(paths, end_date=date.today())
    rows["bronze.ideam_daily_precipitation"] = warehouse.load_file(
        con, "bronze.ideam_daily_precipitation", paths.ideam_precipitation
    )
    for table, path, value_column in (
        ("bronze.ideam_daily_temperature", paths.ideam_temperature, "temperatura_c"),
        ("bronze.ideam_daily_humidity", paths.ideam_humidity, "humedad_pct"),
    ):
        if path.is_file():
            rows[table] = warehouse.load_file(con, table, path)
        else:
            con.execute(
                f"""
                CREATE OR REPLACE TABLE {table} AS
                SELECT
                    NULL::VARCHAR AS codigoestacion,
                    NULL::VARCHAR AS nombreestacion,
                    NULL::VARCHAR AS departamento,
                    NULL::VARCHAR AS municipio,
                    NULL::VARCHAR AS latitud,
                    NULL::VARCHAR AS longitud,
                    NULL::VARCHAR AS fecha,
                    NULL::VARCHAR AS {value_column},
                    NULL::VARCHAR AS n_lecturas
                WHERE false
                """
            )
            rows[table] = 0

    references = (
        {
            "bronze.divipola": "divipola_piloto.csv",
            "bronze.territorial_entities": "entidades_territoriales_piloto.csv",
            "bronze.ideam_municipality_aliases": "alias_municipios_ideam.csv",
        }
        if paths.is_pilot
        else {
            "bronze.divipola": "divipola_nacional.csv",
            "bronze.territorial_entities": "entidades_territoriales_nacional.csv",
            "bronze.ideam_municipality_aliases": "alias_municipios_ideam_nacional.csv",
        }
    )
    for table, filename in references.items():
        rows[table] = warehouse.load_file(con, table, paths.reference / filename)
    rows.update(load_geography_bronze(con, paths))
    rows.update(load_hospitals_bronze(con, paths))
    rows.update(load_climate_bronze(con, paths))
    rows.update(load_sivigila_aggregate_bronze(con, paths))
    rows.update(load_microdata_counts_bronze(con, paths))
    rows.update(load_current_bulletins_bronze(con, paths))
    return rows


def load_geography_bronze(con: duckdb.DuckDBPyConnection, paths: Paths) -> dict[str, int]:
    """Load the national geography references (T05) into bronze.

    They are committed to the repository, so the pipeline stays offline. Refresh them
    with ``dengue-pipeline download-geography``.
    """
    required = (
        paths.divipola_national,
        paths.population_projections,
        paths.municipality_boundaries,
        paths.department_boundaries,
    )
    missing = [p.name for p in required if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            f"Missing geography references {missing} in {paths.geography}. "
            "Run 'dengue-pipeline download-geography' (requires internet)."
        )
    boundaries = {
        "bronze.mgn_municipalities": paths.municipality_boundaries,
        "bronze.mgn_departments": paths.department_boundaries,
    }
    rows = {
        "bronze.divipola_national": warehouse.load_file(
            con, "bronze.divipola_national", paths.divipola_national
        ),
        "bronze.dane_population": warehouse.load_file(
            con, "bronze.dane_population", paths.population_projections
        ),
    }
    for table, path in boundaries.items():
        attributes = geography.boundary_attributes(geography.read_geojson(path))
        rows[table] = warehouse.load_dataframe(con, table, attributes)
    return rows


def download_geography(paths: Paths) -> dict[str, Any]:
    """Download DIVIPOLA, MGN 2025 boundaries and DANE population; write a manifest."""
    paths.geography.mkdir(parents=True, exist_ok=True)

    divipola = geography.download_divipola(DIVIPOLA_DATASET)
    divipola.write_csv(paths.divipola_national)
    departments = sorted(divipola["cod_dpto"].drop_nulls().unique().to_list())

    layers = (
        (
            MGN_MUNICIPALITY_LAYER,
            paths.municipality_boundaries,
            "MPIO_CDPMP",
            ("DPTO_CCDGO", "MPIO_CDPMP", "MPIO_CNMBRE", "MPIO_TIPO", "MPIO_NANO"),
            MGN_MUNICIPALITY_TOLERANCE,
        ),
        (
            MGN_DEPARTMENT_LAYER,
            paths.department_boundaries,
            "DPTO_CCDGO",
            ("DPTO_CCDGO", "DPTO_CNMBRE", "DPTO_NANO"),
            MGN_DEPARTMENT_TOLERANCE,
        ),
    )
    boundary_counts = {}
    for layer, path, code_field, fields, tolerance in layers:
        collection = geography.download_boundaries(
            f"{MGN_SERVICE}/{layer}",
            department_field="DPTO_CCDGO",
            department_codes=departments,
            code_field=code_field,
            fields=fields,
            tolerance=tolerance,
        )
        geography.write_geojson(collection, path)
        boundary_counts[path.name] = len(collection["features"])

    population = geography.download_population(DANE_POPULATION_FILES)
    population.write_parquet(paths.population_projections, compression="zstd")

    manifest: dict[str, Any] = {
        "extracted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "files": {
            paths.divipola_national.name: {
                "source": "DANE - DIVIPOLA (datos.gov.co)",
                "url": f"{SOCRATA_BASE}/{DIVIPOLA_DATASET}.json",
                "rows": divipola.height,
            },
            paths.municipality_boundaries.name: {
                "source": "DANE - MGN 2025, capa Municipio",
                "url": f"{MGN_SERVICE}/{MGN_MUNICIPALITY_LAYER}",
                "features": boundary_counts[paths.municipality_boundaries.name],
                "crs": "EPSG:4326",
                "simplification_degrees": MGN_MUNICIPALITY_TOLERANCE,
            },
            paths.department_boundaries.name: {
                "source": "DANE - MGN 2025, capa Departamento",
                "url": f"{MGN_SERVICE}/{MGN_DEPARTMENT_LAYER}",
                "features": boundary_counts[paths.department_boundaries.name],
                "crs": "EPSG:4326",
                "simplification_degrees": MGN_DEPARTMENT_TOLERANCE,
            },
            paths.population_projections.name: {
                "source": "DANE - Proyecciones de población municipal por área",
                "urls": list(DANE_POPULATION_FILES.values()),
                "rows": population.height,
            },
        },
    }
    for name, entry in manifest["files"].items():
        entry["sha256"] = hashlib.sha256((paths.geography / name).read_bytes()).hexdigest()
    paths.geography_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    log.info("Geography saved to %s", paths.geography)
    return manifest


def load_sivigila_aggregate_bronze(con: duckdb.DuckDBPyConnection, paths: Paths) -> dict[str, int]:
    """Load the official weekly SIVIGILA aggregate (T02) into bronze."""
    if not paths.sivigila_aggregate.is_file():
        raise FileNotFoundError(
            f"Missing {paths.sivigila_aggregate}. "
            "Run 'dengue-pipeline download-sivigila-aggregate' (requires internet)."
        )
    table = "bronze.sivigila_aggregate"
    return {table: warehouse.load_file(con, table, paths.sivigila_aggregate)}


def load_current_bulletins_bronze(con: duckdb.DuckDBPyConnection, paths: Paths) -> dict[str, int]:
    """Load the extracted 2026 bulletin tables and the entity aliases (T03)."""
    files = {
        "bronze.bulletins_current": paths.bulletins_current_table,
        "bronze.bulletin_entity_aliases": paths.data / "reference" / "entidades_boletin_ins.csv",
    }
    missing = [p.name for p in files.values() if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            f"Missing {missing}. Run 'dengue-pipeline download-bulletins' and "
            "'dengue-pipeline extract-bulletins'."
        )
    return {table: warehouse.load_file(con, table, path) for table, path in files.items()}


def download_current_bulletins(paths: Paths, year: int) -> list[Path]:
    """Download the month-end INS bulletins of ``year`` (one per month) and the latest."""
    available = bulletin_portal.list_bulletins(year)
    weeks = sorted({*bulletin_portal.month_end_weeks(available, year), max(available)})
    return bulletin_portal.download([available[w] for w in weeks], paths.bulletin_pdfs)


def _bulletin_week(path: Path) -> int | None:
    """Week encoded in either INS file name (portal or direct-download pattern)."""
    match = re.search(r"(?:semana_|_s)(\d{1,2})$", path.stem)
    return int(match.group(1)) if match else None


def _bulletin_files(paths: Paths, year: int) -> list[Path]:
    """Every downloaded bulletin of ``year``, whichever naming pattern it uses."""
    patterns = (
        f"{year}_Boletin_epidemiologico_semana_*.pdf",
        f"bes_{year}_s*.pdf",
    )
    found: dict[int, Path] = {}
    for pattern in patterns:
        for path in paths.bulletin_pdfs.glob(pattern):
            week = _bulletin_week(path)
            if week is not None:
                found.setdefault(week, path)
    return [found[week] for week in sorted(found)]


def extract_current_bulletins(
    paths: Paths, year: int, *, all_weeks: bool = False
) -> dict[str, Any]:
    """Extract the dengue table of every downloaded bulletin of ``year`` and version it.

    By default only the month-end bulletins feed the monthly series; ``all_weeks`` extracts
    every downloaded week (the reto asks for all of them). Only the extracted rows are
    committed. A bulletin whose entities do not add up to its own total row is rejected and
    listed in the manifest.
    """
    available = _bulletin_files(paths, year)
    if not available:
        raise FileNotFoundError(
            f"No {year} bulletins in {paths.bulletin_pdfs}. "
            "Run 'dengue-pipeline download-bulletins'."
        )
    weeks = [week for week in map(_bulletin_week, available) if week is not None]
    keep = set(weeks) if all_weeks else set(bulletin_portal.month_end_weeks(weeks, year))
    pdfs = [path for path in available if _bulletin_week(path) in keep]
    frames, files = [], []
    for pdf in pdfs:
        table = bulletin.extract_dengue_table(pdf)
        entry = {
            "file": pdf.name,
            "week": table.week,
            "page": table.page,
            "reported_total": table.reported_total,
            "entity_sum": table.entity_sum,
            "totals_match": table.totals_match(),
            "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
        }
        files.append(entry)
        file_week = _bulletin_week(pdf)
        if file_week is None:
            raise ValueError(f"Cannot read the week from {pdf.name}")
        entry["file_week"] = file_week
        if table.totals_match():
            # The week printed in the table title can differ from the file's week (the
            # week-16 file titles its dengue table "semana 15"): keep both.
            frames.append(table.to_dataframe().with_columns(pl.lit(file_week).alias("file_week")))
        else:
            log.warning(
                "Rejected %s: entities %s vs total %s",
                pdf.name,
                table.entity_sum,
                table.reported_total,
            )
    data = pl.concat(frames).sort("bulletin_week", "territorial_entity")
    paths.bulletins_current.mkdir(parents=True, exist_ok=True)
    suffix = "_todas" if all_weeks else ""
    target = paths.bulletins_current / f"dengue_entidades_{year}{suffix}.csv"
    manifest_path = paths.bulletins_current / f"manifiesto{suffix}.json"
    data.write_csv(target)
    manifest: dict[str, Any] = {
        "extracted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": "INS - Boletín Epidemiológico Semanal, tabla de casos de dengue por entidad",
        "url": (
            f"{bulletin_portal.BASE_URL}/buscador-eventos/Paginas/Vista-Boletin-Epidemilogico.aspx"
        ),
        "bulletins": files,
        "rows": data.height,
        "all_weeks": all_weeks,
        "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def load_microdata_counts_bronze(con: duckdb.DuckDBPyConnection, paths: Paths) -> dict[str, int]:
    """Load the committed counts aggregated from SIVIGILA microdata (T01)."""
    files = {
        "bronze.microdata_municipality_month": paths.municipality_monthly_counts,
        "bronze.microdata_facility_month": paths.facility_monthly_counts,
        "bronze.microdata_facility_origin": paths.facility_origin_counts,
    }
    missing = [p.name for p in files.values() if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            f"Missing {missing} in {paths.sivigila_microdata_aggregates}. Download the "
            "microdata ('dengue-pipeline --scope national download-sivigila') and run "
            "'dengue-pipeline aggregate-sivigila'."
        )
    return {table: warehouse.load_file(con, table, path) for table, path in files.items()}


def aggregate_sivigila_microdata(paths: Paths, files: list[Path]) -> dict[str, Any]:
    """Turn local INS microdata files into publishable monthly counts (T01).

    The microdata never leave ``datasets/``; only the two aggregated tables and a quality
    summary per file are written to the repository.
    """
    data = sivigila_microdata.read_microdata(files)
    con = warehouse.connect(None)
    try:
        transform.register_macros(con, paths.sql)
        con.register("microdata", data)
        municipal = con.sql(sivigila_microdata.MUNICIPALITY_SQL).pl()
        facility = con.sql(sivigila_microdata.FACILITY_SQL).pl()
        origin = con.sql(sivigila_microdata.CATCHMENT_SQL).pl()
        per_file = con.sql(sivigila_microdata.QUALITY_SQL).pl()
    finally:
        con.close()
    target = paths.sivigila_microdata_aggregates
    target.mkdir(parents=True, exist_ok=True)
    municipal.write_parquet(paths.municipality_monthly_counts, compression="zstd")
    facility.write_parquet(paths.facility_monthly_counts, compression="zstd")
    origin.write_parquet(paths.facility_origin_counts, compression="zstd")
    manifest: dict[str, Any] = {
        "extracted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": "INS - SIVIGILA microdatos (portal Microdatos), eventos 210 y 220",
        "source_files": per_file.to_dicts(),
        "files": {
            paths.municipality_monthly_counts.name: {
                "grain": "municipio de ocurrencia x mes de inicio de síntomas x evento",
                "rows": municipal.height,
            },
            paths.facility_monthly_counts.name: {
                "grain": "sede notificadora (cod_pre + cod_sub) x mes de hospitalización x evento",
                "rows": facility.height,
            },
            paths.facility_origin_counts.name: {
                "grain": (
                    "sede notificadora x año de hospitalización x municipio de ocurrencia"
                    " x municipio de residencia x evento"
                ),
                "rows": origin.height,
            },
        },
    }
    for name, entry in manifest["files"].items():
        entry["sha256"] = hashlib.sha256((target / name).read_bytes()).hexdigest()
    (target / "manifiesto.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def download_sivigila_aggregate(paths: Paths) -> dict[str, Any]:
    """Download weekly dengue (210) and severe dengue (220) counts and write a manifest."""
    data = sivigila_aggregate.download_weekly(SIVIGILA_AGGREGATE_DATASET)
    paths.sivigila_aggregate.parent.mkdir(parents=True, exist_ok=True)
    data.write_parquet(paths.sivigila_aggregate, compression="zstd")
    years = sorted(data["ano"].unique().to_list())
    manifest: dict[str, Any] = {
        "extracted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "files": {
            paths.sivigila_aggregate.name: {
                "source": "INS - SIVIGILA agregado (datos.gov.co)",
                "url": f"{SOCRATA_BASE}/{SIVIGILA_AGGREGATE_DATASET}.json",
                "events": ["210", "220"],
                "years": years,
                "rows": data.height,
                "sha256": hashlib.sha256(paths.sivigila_aggregate.read_bytes()).hexdigest(),
            }
        },
    }
    paths.sivigila_aggregate_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


def load_climate_bronze(con: duckdb.DuckDBPyConnection, paths: Paths) -> dict[str, int]:
    """Load the Open-Meteo daily climate and the priority municipality list (T04)."""
    missing = [p.name for p in (paths.climate_daily, paths.climate_priority) if not p.is_file()]
    if missing:
        raise FileNotFoundError(
            f"Missing climate files {missing} in {paths.climate}. "
            "Run 'dengue-pipeline download-climate' (requires internet)."
        )
    rows = {
        "bronze.climate_daily": warehouse.load_file(
            con, "bronze.climate_daily", paths.climate_daily
        ),
        "bronze.climate_priority": warehouse.load_file(
            con, "bronze.climate_priority", paths.climate_priority
        ),
    }
    # The El Niño index is optional: without it the models simply have no ONI feature.
    if paths.oni.is_file():
        rows["bronze.enso_monthly"] = warehouse.load_file(con, "bronze.enso_monthly", paths.oni)
    else:
        con.execute(
            "CREATE OR REPLACE TABLE bronze.enso_monthly "
            "(month_start VARCHAR, season VARCHAR, oni_total_c VARCHAR, oni_anom_c VARCHAR)"
        ).fetchall()
        rows["bronze.enso_monthly"] = 0
    return rows


def download_oni(paths: Paths) -> dict[str, Any]:
    """Download the NOAA ONI index used as a lagged predictor (phase 1)."""
    return enso.download_oni(paths.oni, paths.oni_manifest)


def load_hospitals_bronze(con: duckdb.DuckDBPyConnection, paths: Paths) -> dict[str, int]:
    """Load SISPRO sites with installed beds (T06) into bronze."""
    if not paths.hospital_sites.is_file():
        raise FileNotFoundError(
            f"Missing {paths.hospital_sites}. "
            "Run 'dengue-pipeline download-hospitals' (requires internet)."
        )
    table = "bronze.sispro_facilities"
    rows = {table: warehouse.load_file(con, table, paths.hospital_sites)}
    # Sites REPS places at the town centre, geocoded with OpenStreetMap (extract/geocode.py).
    # Optional: without the file every site keeps its REPS coordinates.
    osm = "bronze.osm_geocoding"
    if paths.hospital_geocoding.is_file():
        rows[osm] = warehouse.load_file(con, osm, paths.hospital_geocoding)
    else:
        con.execute(
            f"CREATE OR REPLACE TABLE {osm} (facility_id VARCHAR, status VARCHAR, "
            "latitude VARCHAR, longitude VARCHAR)"
        ).fetchall()
        rows[osm] = 0
    return rows


def download_hospitals(paths: Paths) -> dict[str, Any]:
    """Download SISPRO sites with installed beds and write a manifest."""
    layer_url = f"{SISPRO_SERVICE}/{SISPRO_FACILITY_LAYER}"
    data = hospitals.download_layer(
        layer_url, where=hospitals.FACILITY_WHERE, fields=hospitals.FACILITY_FIELDS
    )
    paths.hospitals.mkdir(parents=True, exist_ok=True)
    data.write_csv(paths.hospital_sites)
    domains = hospitals.coded_values(layer_url)
    manifest: dict[str, Any] = {
        "extracted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "files": {
            paths.hospital_sites.name: {
                "source": "MinSalud - REPS vía SISPRO (IPS y capacidad instalada)",
                "url": layer_url,
                "where": hospitals.FACILITY_WHERE,
                "rows": data.height,
                "sha256": hashlib.sha256(paths.hospital_sites.read_bytes()).hexdigest(),
            }
        },
        "coded_values": domains,
    }
    paths.hospitals_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    log.info("Hospitals saved to %s (%s sites)", paths.hospital_sites, data.height)
    return manifest


def download_climate(
    paths: Paths,
    *,
    limit: int = CLIMATE_PRIORITY_LIMIT,
    extended: bool = False,
    start: date | None = None,
    end: date | None = None,
) -> dict[str, Any]:
    """Rank municipalities by dengue cases, download their daily climate, write a manifest.

    ``start``/``end`` let the download cover the 2007-2015 history. A non-default range uses
    its own cache directory, so it never reuses a partial copy of another range.
    """
    start = start or CLIMATE_START_DATE
    end = end or CLIMATE_END_DATE
    cache = (
        paths.climate_cache
        if (start, end) == (CLIMATE_START_DATE, CLIMATE_END_DATE)
        else paths.climate_cache / f"{start:%Y%m%d}_{end:%Y%m%d}"
    )
    paths.climate.mkdir(parents=True, exist_ok=True)
    priority = climate.priority_municipalities(
        SIVIGILA_AGGREGATE_DATASET, years=CLIMATE_PRIORITY_YEARS, limit=limit
    )
    priority.write_csv(paths.climate_priority)
    catalog = pl.read_csv(paths.divipola_national, infer_schema=False)
    points = {
        row["cod_mpio"]: (
            float(row["latitud"].replace(",", ".")),
            float(row["longitud"].replace(",", ".")),
        )
        for row in catalog.iter_rows(named=True)
    }
    codes = [c.zfill(5) for c in priority["cod_mun_o"].to_list()]
    missing = [c for c in codes if c not in points]
    if missing:
        raise ValueError(f"Priority municipalities missing from DIVIPOLA: {missing}")
    locations = [climate.Location(c, *points[c]) for c in codes]
    variables = climate.EXTENDED_VARIABLES if extended else climate.DAILY_VARIABLES
    daily = climate.download_daily(locations, start, end, cache, variables=variables)
    daily = daily.filter(pl.col("municipality_code").is_in(codes))
    daily.write_parquet(paths.climate_daily, compression="zstd")
    manifest: dict[str, Any] = {
        "extracted_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "files": {
            paths.climate_priority.name: {
                "source": "INS - SIVIGILA agregado (datos.gov.co)",
                "url": f"{SOCRATA_BASE}/{SIVIGILA_AGGREGATE_DATASET}.json",
                "rule": f"top {limit} municipios por casos 210+220 en {CLIMATE_PRIORITY_YEARS}",
                "rows": priority.height,
            },
            paths.climate_daily.name: {
                "source": "Open-Meteo Historical Weather API (reanálisis)",
                "url": climate.ARCHIVE_URL,
                "variables": list(variables),
                "start": start.isoformat(),
                "end": end.isoformat(),
                "point": "coordenadas DIVIPOLA del municipio",
                "rows": daily.height,
                "license": "CC BY 4.0 (Open-Meteo)",
            },
        },
    }
    for name, entry in manifest["files"].items():
        entry["sha256"] = hashlib.sha256((paths.climate / name).read_bytes()).hexdigest()
    paths.climate_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return manifest


IDEAM_VARIABLE_SPECS: dict[str, tuple[str, str, str, str]] = {
    "precipitation": ("precipitation", "sum", "precipitacion_mm", "ideam_precipitation"),
    "temperature": ("temperature", "avg", "temperatura_c", "ideam_temperature"),
    "humidity": ("humidity", "avg", "humedad_pct", "ideam_humidity"),
}


def download_ideam_variable(
    paths: Paths,
    variable: str,
    *,
    start_date: date | None = None,
    end_date: date,
    workers: int = 1,
) -> Path:
    """Download one IDEAM variable for the active scope."""
    try:
        dataset_key, aggregation, value_alias, path_attribute = IDEAM_VARIABLE_SPECS[variable]
    except KeyError as error:
        raise ValueError(
            f"Unknown IDEAM variable {variable!r}; use one of {tuple(IDEAM_VARIABLE_SPECS)}."
        ) from error
    if start_date is None:
        start_date = PILOT_START_DATE if paths.is_pilot else NATIONAL_START_DATE
    destination: Path = getattr(paths, path_attribute)
    data = ideam.download_daily_variable(
        IDEAM_DATASETS[dataset_key],
        departments_for(paths.scope).values(),
        start_date,
        end_date,
        aggregation=aggregation,
        value_alias=value_alias,
        workers=workers,
        cache_dir=destination.parent / "_cache",
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    data.write_parquet(destination, compression="zstd")
    log.info("IDEAM %s saved to %s (%s rows)", variable, destination, data.height)
    return destination


def download_ideam(paths: Paths, *, start_date: date | None = None, end_date: date) -> Path:
    """Download precipitation again from datos.gov.co for the active scope."""
    return download_ideam_variable(paths, "precipitation", start_date=start_date, end_date=end_date)


def export_gold(con: duckdb.DuckDBPyConnection, directory: Path) -> list[Path]:
    """Export gold as Parquet for analytics/modeling and CSV for spreadsheet applications."""
    directory.mkdir(parents=True, exist_ok=True)
    outputs = []
    for extension, file_format in (("parquet", "PARQUET"), ("csv", "CSV, HEADER")):
        path = directory / f"weekly_dengue_signal.{extension}"
        # COPY takes no bound parameters, so quote the path as a SQL literal ourselves.
        target = path.as_posix().replace("'", "''")
        con.execute(f"COPY {quality.GOLD_TABLE} TO '{target}' (FORMAT {file_format})").fetchall()
        outputs.append(path)
    return outputs


GEOGRAPHY_TABLES = ("gold.municipalities", "gold.municipality_population")
HOSPITAL_TABLES = ("gold.health_facilities", "gold.municipality_capacity")
CLIMATE_TABLES = ("gold.municipality_monthly_climate",)
CASES_TABLES = (
    "gold.municipality_monthly_cases",
    "gold.facility_monthly_hospitalizations",
    "gold.bulletin_2026_entities",
    "gold.facility_catchment",
    "gold.facility_catchment_area",
    "gold.municipality_hospital_split",
)
RETOS_TABLES = (
    "gold.bulletin_extraction_audit",
    "gold.entity_week_cases",
    "gold.case_definition_comparison",
    "gold.municipality_week_cases",
    "gold.upgd_case_summary",
    "gold.municipality_weekly_ideam_climate",
)


def export_retos_tables(con: duckdb.DuckDBPyConnection, directory: Path) -> list[Path]:
    """Export the challenge tables that already exist in the warehouse."""
    existing = {
        row[0]
        for row in con.execute(
            """
            SELECT table_schema || '.' || table_name
            FROM information_schema.tables
            WHERE table_schema = 'gold'
            """
        ).fetchall()
    }
    tables = tuple(table for table in RETOS_TABLES if table in existing)
    optional = (
        "gold.reporting_delay_curve",
        "gold.bulletin_nowcast",
        "gold.rainfall_case_lag",
    )
    tables += tuple(table for table in optional if table in existing)
    return export_geography(con, directory, tables)


def export_geography(
    con: duckdb.DuckDBPyConnection, directory: Path, tables: tuple[str, ...] = GEOGRAPHY_TABLES
) -> list[Path]:
    """Export gold reference tables (T05 geography, T06 hospitals) as Parquet and CSV."""
    directory.mkdir(parents=True, exist_ok=True)
    outputs = []
    for table in tables:
        name = table.split(".")[1]
        for extension, file_format in (("parquet", "PARQUET"), ("csv", "CSV, HEADER")):
            path = directory / f"{name}.{extension}"
            target = path.as_posix().replace("'", "''")
            con.execute(f"COPY {table} TO '{target}' (FORMAT {file_format})").fetchall()
            outputs.append(path)
    return outputs


def run_pipeline(
    paths: Paths,
    *,
    database_path: Path | None = None,
    refresh_ideam: bool = False,
    export: bool = True,
) -> PipelineSummary:
    summary = PipelineSummary(sivigila_origin=sivigila.data_origin(paths.sivigila_origin))
    if summary.sivigila_origin == sivigila.SYNTHETIC_ORIGIN:
        log.warning("⚠️  SIVIGILA: using the SYNTHETIC SAMPLE. Replace it with real data.")

    con = warehouse.connect(database_path if database_path is not None else paths.database)
    try:
        summary.bronze_rows = load_bronze(con, paths, refresh_ideam=refresh_ideam)
        transform.run_transformations(con, paths.sql)
        try:
            nowcast.build_nowcast(con)
        except (ValueError, duckdb.Error) as error:
            log.warning("Nowcast skipped: %s", error)
        summary.gold_rows = warehouse.count_rows(con, quality.GOLD_TABLE)
        summary.checks = quality.run_checks(con)
        if export:
            summary.exports = export_gold(con, paths.gold)
            summary.geography_exports = export_geography(con, paths.gold)
            summary.hospital_exports = export_geography(con, paths.gold, HOSPITAL_TABLES)
            summary.climate_exports = export_geography(con, paths.gold, CLIMATE_TABLES)
            summary.cases_exports = export_geography(con, paths.gold, CASES_TABLES)
            if not paths.is_pilot:
                summary.retos_exports = export_retos_tables(con, paths.gold)
    finally:
        con.close()
    return summary
