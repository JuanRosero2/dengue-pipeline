"""Central repository paths and pilot scope.

Keep processing scope here so adding departments, years or climate variables
requires configuration changes instead of changes to processing logic.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

# --- Scopes ------------------------------------------------------------------

ScopeName = Literal["pilot", "national"]
SCOPES: tuple[ScopeName, ...] = ("pilot", "national")
DEFAULT_SCOPE: ScopeName = "pilot"
SCOPE_ENV_VAR = "DENGUE_SCOPE"

#: Pilot departments (DIVIPOLA code -> DANE name).
PILOT_DEPARTMENTS: dict[str, str] = {
    "76": "VALLE DEL CAUCA",
    "08": "ATLÁNTICO",
}

#: National departments (DIVIPOLA code -> DANE name), including Bogotá D.C.
ALL_DEPARTMENTS: dict[str, str] = {
    "05": "ANTIOQUIA",
    "08": "ATLÁNTICO",
    "11": "BOGOTÁ, D.C.",
    "13": "BOLÍVAR",
    "15": "BOYACÁ",
    "17": "CALDAS",
    "18": "CAQUETÁ",
    "19": "CAUCA",
    "20": "CESAR",
    "23": "CÓRDOBA",
    "25": "CUNDINAMARCA",
    "27": "CHOCÓ",
    "41": "HUILA",
    "44": "LA GUAJIRA",
    "47": "MAGDALENA",
    "50": "META",
    "52": "NARIÑO",
    "54": "NORTE DE SANTANDER",
    "63": "QUINDÍO",
    "66": "RISARALDA",
    "68": "SANTANDER",
    "70": "SUCRE",
    "73": "TOLIMA",
    "76": "VALLE DEL CAUCA",
    "81": "ARAUCA",
    "85": "CASANARE",
    "86": "PUTUMAYO",
    "88": "SAN ANDRÉS Y PROVIDENCIA",
    "91": "AMAZONAS",
    "94": "GUAINÍA",
    "95": "GUAVIARE",
    "97": "VAUPÉS",
    "99": "VICHADA",
}

DEPARTMENTS_BY_SCOPE: dict[ScopeName, dict[str, str]] = {
    "pilot": PILOT_DEPARTMENTS,
    "national": ALL_DEPARTMENTS,
}

#: First day covered by each profile.
PILOT_START_DATE = date(2024, 1, 1)
NATIONAL_START_DATE = date(2007, 1, 1)


def resolve_scope(value: str | None = None) -> ScopeName:
    """Return a supported scope, reading ``DENGUE_SCOPE`` when value is empty."""
    candidate = (value or os.environ.get(SCOPE_ENV_VAR) or DEFAULT_SCOPE).strip().lower()
    if candidate not in SCOPES:
        raise ValueError(f"Unknown scope {candidate!r}; use one of {SCOPES}.")
    return candidate


def departments_for(scope: str | None = None) -> dict[str, str]:
    """Return the DIVIPOLA departments covered by a scope."""
    return DEPARTMENTS_BY_SCOPE[resolve_scope(scope)]


# --- Sources -----------------------------------------------------------------

SOCRATA_BASE = "https://www.datos.gov.co/resource"

#: IDEAM datasets published on datos.gov.co (Socrata).
#: The pilot uses precipitation; temperature and humidity are workshop challenges.
IDEAM_DATASETS: dict[str, str] = {
    "precipitation": "s54a-sgyg",
    "temperature": "sbwg-7ju4",
    "humidity": "uext-mhny",
}

#: DIVIPOLA (DANE) dataset on datos.gov.co.
DIVIPOLA_DATASET = "gdxc-w37w"

# --- Monthly climate (task T04) ---------------------------------------------

#: SIVIGILA aggregate (cases by event, week and municipality of occurrence, 2022-2024).
SIVIGILA_AGGREGATE_DATASET = "wns8-p38i"
#: Municipalities with the most dengue cases in these years get climate data.
CLIMATE_PRIORITY_YEARS: tuple[int, ...] = (2022, 2023, 2024)
CLIMATE_PRIORITY_LIMIT = 106
CLIMATE_START_DATE = date(2016, 1, 1)
CLIMATE_END_DATE = date(2025, 12, 31)

# --- Health facilities (task T06) -------------------------------------------

#: SISPRO REPS layer: IPS sites with installed capacity (ArcGIS MapServer).
SISPRO_SERVICE = (
    "https://sig.sispro.gov.co/arcgis_msp/rest/services/Visor/ConsultasSISPRO/MapServer"
)
SISPRO_FACILITY_LAYER = 2

# --- National geography (task T05) -------------------------------------------

#: DANE Marco Geoestadístico Nacional 2025 (ArcGIS FeatureServer).
MGN_SERVICE = (
    "https://portalgis.dane.gov.co/mparcgis/rest/services/Divipola/"
    "Serv_DIVIPOLA_MGN_2025/FeatureServer"
)
MGN_MUNICIPALITY_LAYER = 317
MGN_DEPARTMENT_LAYER = 319

#: Server-side simplification in degrees (EPSG:4326). 0.001° is about 110 m: it keeps
#: every municipality polygon while the national file stays near 4 MB.
MGN_MUNICIPALITY_TOLERANCE = 0.001
MGN_DEPARTMENT_TOLERANCE = 0.002

#: DANE municipal population projections by area (Excel). The 2018-2042 series is based
#: on the 2018 census; 2005-2017 comes from the previous series and is only used to fill
#: years before 2018.
DANE_POPULATION_FILES: dict[str, str] = {
    "PPED-AreaMun-2018-2042_VP.xlsx": (
        "https://www.dane.gov.co/files/censo2018/proyecciones-de-poblacion/Municipal/"
        "PPED-AreaMun-2018-2042_VP.xlsx"
    ),
    "DCD-area-proypoblacion-Mun-2005-2017_VP.xlsx": (
        "https://www.dane.gov.co/files/censo2018/proyecciones-de-poblacion/Municipal/"
        "DCD-area-proypoblacion-Mun-2005-2017_VP.xlsx"
    ),
}

#: Override the repository root through an environment variable (CI or Docker).
ROOT_ENV_VAR = "DENGUE_REPO_ROOT"


def find_root(start: Path | None = None) -> Path:
    """Find the repository root.

    Check DENGUE_REPO_ROOT first, then walk upward from ``start`` or the working
    directory looking for pyproject.toml and data/. Fall back to the package location.
    """
    if env := os.environ.get(ROOT_ENV_VAR):
        return Path(env).resolve()
    current = (start or Path.cwd()).resolve()
    for directory in (current, *current.parents):
        if (directory / "pyproject.toml").is_file() and (directory / "data").is_dir():
            return directory
    return Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Paths:
    """Standard project paths, all derived from the repository root and scope."""

    root: Path
    scope: ScopeName = DEFAULT_SCOPE

    @classmethod
    def from_root(cls, root: Path | None = None, scope: str | None = None) -> Paths:
        return cls(root=(root or find_root()).resolve(), scope=resolve_scope(scope))

    @property
    def is_pilot(self) -> bool:
        return self.scope == "pilot"

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def raw(self) -> Path:
        return self.data / "raw"

    @property
    def datasets(self) -> Path:
        return self.root / "datasets"

    @property
    def bulletins(self) -> Path:
        return self.raw / "boletines" if self.is_pilot else self.datasets / "boletines"

    @property
    def sivigila(self) -> Path:
        return self.raw / "sivigila" if self.is_pilot else self.datasets / "sivigila"

    @property
    def ideam(self) -> Path:
        return self.raw / "ideam" if self.is_pilot else self.datasets / "ideam"

    @property
    def reference(self) -> Path:
        return self.data / "reference" if self.is_pilot else self.datasets / "referencias"

    @property
    def geo(self) -> Path:
        return self.datasets / "geo"

    @property
    def population(self) -> Path:
        return self.datasets / "poblacion"

    @property
    def gold(self) -> Path:
        return self.data / "gold" if self.is_pilot else self.data / "gold" / "national"

    @property
    def database(self) -> Path:
        if self.is_pilot:
            return self.data / "dengue.duckdb"
        return self.data / "dengue_national.duckdb"

    @property
    def sql(self) -> Path:
        return self.root / "sql"

    @property
    def ideam_precipitation(self) -> Path:
        if self.is_pilot:
            return self.ideam / "precipitacion_diaria_piloto.parquet"
        return self.ideam / "precipitacion" / "precipitacion_nacional.parquet"

    @property
    def ideam_temperature(self) -> Path:
        return self.ideam / "temperatura" / "temperatura_nacional.parquet"

    @property
    def ideam_humidity(self) -> Path:
        return self.ideam / "humedad" / "humedad_nacional.parquet"

    @property
    def sivigila_pilot(self) -> Path:
        """Always point to the small committed pilot file used by the workshop."""
        return self.raw / "sivigila" / "sivigila_dengue_piloto.csv"

    @property
    def sivigila_cases(self) -> Path:
        if self.is_pilot:
            return self.sivigila_pilot
        return self.sivigila / "sivigila_dengue_nacional.parquet"

    @property
    def sivigila_origin(self) -> Path:
        if self.is_pilot:
            return self.raw / "sivigila" / "ORIGEN.txt"
        return self.sivigila / "ORIGEN.txt"

    @property
    def geography(self) -> Path:
        """National geography references (task T05).

        Committed under data/reference/ for every scope: the national scope reads other
        references from the git-ignored datasets/ folder, but the map and population
        tables must work offline and in CI.
        """
        return self.data / "reference" / "geografia"

    @property
    def divipola_national(self) -> Path:
        return self.geography / "divipola_nacional.csv"

    @property
    def population_projections(self) -> Path:
        return self.geography / "poblacion_municipal_dane.parquet"

    @property
    def municipality_boundaries(self) -> Path:
        return self.geography / "mgn2025_municipios.geojson"

    @property
    def department_boundaries(self) -> Path:
        return self.geography / "mgn2025_departamentos.geojson"

    @property
    def geography_manifest(self) -> Path:
        return self.geography / "manifiesto.json"

    @property
    def sivigila_aggregate(self) -> Path:
        """Official weekly SIVIGILA aggregate (task T02), committed for every scope."""
        return self.data / "raw" / "sivigila" / "agregado" / "sivigila_agregado_dengue.parquet"

    @property
    def sivigila_aggregate_manifest(self) -> Path:
        return self.sivigila_aggregate.parent / "manifiesto.json"

    @property
    def sivigila_microdata_aggregates(self) -> Path:
        """Counts aggregated from the national microdata (task T01), committed."""
        return self.data / "raw" / "sivigila" / "microdatos_agregados"

    @property
    def municipality_monthly_counts(self) -> Path:
        return self.sivigila_microdata_aggregates / "casos_municipio_mes.parquet"

    @property
    def facility_monthly_counts(self) -> Path:
        return self.sivigila_microdata_aggregates / "hospitalizados_sede_mes.parquet"

    @property
    def facility_origin_counts(self) -> Path:
        return self.sivigila_microdata_aggregates / "hospitalizados_sede_origen_anio.parquet"

    @property
    def bulletins_current(self) -> Path:
        """Extracted dengue tables of the current-year INS bulletins (task T03)."""
        return self.data / "raw" / "boletines_2026"

    @property
    def bulletins_current_table(self) -> Path:
        return self.bulletins_current / "dengue_entidades_2026.csv"

    @property
    def bulletin_pdfs(self) -> Path:
        """Downloaded INS bulletin PDFs (git-ignored)."""
        return self.root / "datasets" / "boletines"

    @property
    def bulletin_entities(self) -> Path:
        return self.reference / "entidades_boletin_ins.csv"

    @property
    def climate(self) -> Path:
        """Open-Meteo climate (task T04), committed for every scope."""
        return self.data / "raw" / "clima"

    @property
    def climate_daily(self) -> Path:
        return self.climate / "openmeteo_diario.parquet"

    @property
    def climate_priority(self) -> Path:
        return self.climate / "municipios_prioritarios.csv"

    @property
    def climate_cache(self) -> Path:
        return self.climate / "cache"

    @property
    def climate_manifest(self) -> Path:
        return self.climate / "manifiesto.json"

    @property
    def oni(self) -> Path:
        """Monthly El Niño index (ONI) from NOAA CPC, committed with the climate data."""
        return self.climate / "oni_mensual.csv"

    @property
    def oni_manifest(self) -> Path:
        return self.climate / "oni_manifiesto.json"

    @property
    def hospitals(self) -> Path:
        """Health-facility references (task T06), committed for every scope."""
        return self.data / "reference" / "hospitales"

    @property
    def hospital_geocoding(self) -> Path:
        """OpenStreetMap coordinates for sites REPS places at the town centre (committed)."""
        return self.hospitals / "geocodificacion_osm.csv"

    @property
    def hospital_sites(self) -> Path:
        return self.hospitals / "sispro_sedes_con_camas.csv"

    @property
    def hospitals_manifest(self) -> Path:
        return self.hospitals / "manifiesto.json"
