"""Data quality checks.

Each check returns a CheckResult rather than raising an exception, so the CLI
and notebook can show all results together.
"""

from __future__ import annotations

from dataclasses import dataclass

import duckdb

GOLD_TABLE = "gold.weekly_dengue_signal"


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    details: str
    #: False turns a failed check into a warning so the pipeline can continue.
    critical: bool = True

    def __str__(self) -> str:
        icon = "✅" if self.ok else ("❌" if self.critical else "⚠️ ")
        return f"{icon} {self.name}: {self.details}"


def _scalar(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    # Consume the complete result set before issuing another query.
    rows = con.execute(sql).fetchall()
    return int(rows[0][0]) if rows and rows[0][0] is not None else 0


def unique_key(con: duckdb.DuckDBPyConnection) -> CheckResult:
    duplicates = _scalar(
        con,
        f"""
        SELECT count(*) FROM (
            SELECT territorial_entity, epi_year, epi_week
            FROM {GOLD_TABLE}
            GROUP BY ALL HAVING count(*) > 1
        )
        """,
    )
    return CheckResult(
        "Unique key (entity, year, week)",
        duplicates == 0,
        "no duplicates" if duplicates == 0 else f"{duplicates} duplicate keys",
    )


def complete_entities(con: duckdb.DuckDBPyConnection) -> CheckResult:
    expected = _scalar(con, "SELECT count(*) FROM silver.territorial_entities")
    present = _scalar(con, f"SELECT count(DISTINCT territorial_entity) FROM {GOLD_TABLE}")
    return CheckResult(
        "All pilot entities",
        expected == present and expected > 0,
        f"{present} of {expected}",
    )


def continuous_weeks(con: duckdb.DuckDBPyConnection) -> CheckResult:
    gaps = _scalar(
        con,
        f"""
        SELECT count(*) FROM (
            SELECT
                week_start
                - lag(week_start) OVER (
                    PARTITION BY territorial_entity ORDER BY week_start
                ) AS gap
            FROM {GOLD_TABLE}
        )
        WHERE gap IS NOT NULL AND gap <> 7
        """,
    )
    return CheckResult(
        "Continuous weeks (no gaps in the spine)",
        gaps == 0,
        "ok" if gaps == 0 else f"{gaps} gaps",
    )


def nonnegative_precipitation(con: duckdb.DuckDBPyConnection) -> CheckResult:
    negatives = _scalar(con, f"SELECT count(*) FROM {GOLD_TABLE} WHERE mean_precipitation_mm < 0")
    return CheckResult("Precipitation >= 0", negatives == 0, f"{negatives} negative values")


def stations_without_municipality(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Find IDEAM stations whose municipality could not be matched to DIVIPOLA."""
    missing_codes = _scalar(
        con,
        """
        SELECT count(DISTINCT station_code)
        FROM silver.ideam_daily_precipitation
        WHERE municipality_code IS NULL
        """,
    )
    return CheckResult(
        "IDEAM stations with DIVIPOLA codes",
        missing_codes == 0,
        "all matched" if missing_codes == 0 else f"{missing_codes} stations without a municipality",
        critical=False,
    )


def suspicious_days(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Flag station days with more than 144 readings or 300 mm; keep all rows."""
    suspicious = _scalar(
        con, "SELECT count(*) FROM silver.ideam_daily_precipitation WHERE suspicious_reading"
    )
    total = _scalar(con, "SELECT count(*) FROM silver.ideam_daily_precipitation")
    return CheckResult(
        "Suspicious rainfall days (flagged, not filtered)",
        suspicious == 0,
        f"{suspicious} of {total} station days",
        critical=False,
    )


def bulletin_totals_match(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Check that entity cases sum to the printed Total row in each bulletin."""
    mismatches = _scalar(
        con,
        """
        SELECT count(*) FROM (
            SELECT
                filename,
                sum(total_cases) FILTER (WHERE NOT is_total) AS total_sum,
                max(total_cases) FILTER (WHERE is_total) AS total
            FROM bronze.dengue_bulletin
            GROUP BY filename
        )
        WHERE total_sum IS DISTINCT FROM total
        """,
    )
    return CheckResult(
        "Bulletins: entity sum = Total",
        mismatches == 0,
        "all match" if mismatches == 0 else f"{mismatches} bulletins do not match",
    )


def sivigila_dates_parsed(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Warn when a source date exists in bronze but did not become a DATE in silver."""
    unparsed: dict[str, int] = {}
    for source, parsed in (("fec_not", "notification_date"), ("ini_sin", "symptom_onset_date")):
        in_bronze = _scalar(
            con,
            f"SELECT count(*) FROM bronze.sivigila WHERE nullif(trim({source}), '') IS NOT NULL",
        )
        in_silver = _scalar(con, f"SELECT count({parsed}) FROM silver.sivigila_cases")
        if in_bronze > in_silver:
            unparsed[source] = in_bronze - in_silver
    return CheckResult(
        "SIVIGILA dates parsed",
        not unparsed,
        "all dates parsed"
        if not unparsed
        else ", ".join(f"{source}: {count} unparsed" for source, count in unparsed.items()),
        critical=False,
    )


def _codes(con: duckdb.DuckDBPyConnection, sql: str) -> list[str]:
    return [str(row[0]) for row in con.execute(sql).fetchall()]


def _sample(codes: list[str], limit: int = 5) -> str:
    shown = ", ".join(codes[:limit])
    return shown + (f" (+{len(codes) - limit})" if len(codes) > limit else "")


def national_catalog_keys(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """DIVIPOLA codes must be unique, 5 characters, and inside their department."""
    bad = _scalar(
        con,
        """
        SELECT count(*) FROM silver.national_municipalities
        WHERE length(municipality_code) <> 5 OR length(department_code) <> 2
           OR NOT starts_with(municipality_code, department_code)
        """,
    )
    duplicates = _scalar(
        con,
        """
        SELECT count(*) FROM (
            SELECT municipality_code FROM silver.national_municipalities
            GROUP BY ALL HAVING count(*) > 1
        )
        """,
    )
    total = _scalar(con, "SELECT count(*) FROM silver.national_municipalities")
    departments = _scalar(
        con, "SELECT count(DISTINCT department_code) FROM silver.national_municipalities"
    )
    return CheckResult(
        "Catálogo nacional DIVIPOLA",
        bad == 0 and duplicates == 0 and total > 0,
        f"{total} entidades, {departments} departamentos, {duplicates} duplicados, "
        f"{bad} códigos inválidos",
    )


def boundaries_match_catalog(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Every catalog municipality needs a polygon, and every polygon a catalog entry."""
    without_polygon = _codes(
        con,
        """
        SELECT m.municipality_code FROM silver.national_municipalities AS m
        LEFT JOIN silver.mgn_municipalities AS b USING (municipality_code)
        WHERE NOT coalesce(b.has_geometry, false) ORDER BY 1
        """,
    )
    orphans = _codes(
        con,
        """
        SELECT municipality_code FROM silver.mgn_municipalities
        ANTI JOIN silver.national_municipalities USING (municipality_code) ORDER BY 1
        """,
    )
    departments = _scalar(con, "SELECT count(*) FROM silver.mgn_departments WHERE has_geometry")
    ok = not without_polygon and not orphans
    details = (
        f"todos los municipios tienen polígono; {departments} departamentos"
        if ok
        else f"sin polígono: {_sample(without_polygon) or 0}; "
        f"polígonos sin catálogo: {_sample(orphans) or 0}"
    )
    return CheckResult("Polígonos MGN 2025 vs. DIVIPOLA", ok, details, critical=False)


def population_coverage(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Report catalog municipalities without population in 2016-2025, and unmatched codes."""
    missing = _codes(
        con,
        """
        SELECT DISTINCT municipality_code || ':' || year FROM (
            SELECT m.municipality_code, y.year
            FROM silver.national_municipalities AS m
            CROSS JOIN range(2016, 2026) AS y (year)
        ) AS expected
        LEFT JOIN gold.municipality_population AS p USING (municipality_code, year)
        WHERE p.population_total IS NULL ORDER BY 1
        """,
    )
    unmatched = _codes(
        con,
        """
        SELECT DISTINCT municipality_code FROM silver.population_projections
        ANTI JOIN silver.national_municipalities USING (municipality_code) ORDER BY 1
        """,
    )
    inconsistent = _scalar(
        con,
        """
        SELECT count(*) FROM gold.municipality_population
        WHERE population_total < 0
           OR population_urban + population_rural <> population_total
        """,
    )
    ok = not missing and not unmatched and inconsistent == 0
    return CheckResult(
        "Población municipal 2016-2025",
        ok,
        f"municipio:año sin población: {_sample(missing) or 0}; "
        f"códigos DANE fuera del catálogo (excluidos): {_sample(unmatched) or 0}; "
        f"filas con cabecera + rural ≠ total: {inconsistent}",
        critical=False,
    )


def coordinates_in_colombia(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Municipality reference points must fall inside Colombia's bounding box."""
    outside = _codes(
        con,
        """
        SELECT municipality_code FROM silver.national_municipalities
        WHERE latitude IS NULL OR longitude IS NULL
           OR latitude NOT BETWEEN -4.3 AND 13.6 OR longitude NOT BETWEEN -82 AND -66.8
        ORDER BY 1
        """,
    )
    return CheckResult(
        "Coordenadas dentro de Colombia",
        not outside,
        "todas las coordenadas son válidas" if not outside else _sample(outside),
        critical=False,
    )


def facilities_keys(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Each REPS site appears once, with beds, inside a catalog municipality."""
    duplicates = _scalar(
        con,
        """
        SELECT count(*) FROM (
            SELECT facility_id FROM gold.health_facilities GROUP BY ALL HAVING count(*) > 1
        )
        """,
    )
    outside = _codes(
        con,
        """
        SELECT DISTINCT municipality_code FROM gold.health_facilities
        WHERE municipality_name IS NULL ORDER BY 1
        """,
    )
    no_beds = _scalar(
        con,
        "SELECT count(*) FROM gold.health_facilities WHERE coalesce(registered_beds, 0) <= 0",
    )
    total = _scalar(con, "SELECT count(*) FROM gold.health_facilities")
    beds = _scalar(con, "SELECT sum(registered_beds) FROM gold.health_facilities")
    return CheckResult(
        "Sedes REPS con camas",
        duplicates == 0 and not outside and no_beds == 0 and total > 0,
        f"{total} sedes, {beds} camas instaladas; {duplicates} duplicadas; "
        f"municipios fuera del catálogo: {_sample(outside) or 0}; sin camas: {no_beds}",
    )


def facilities_location(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Report sites whose coordinates are the municipal point or far from their municipality."""
    counts = dict(
        con.execute(
            """
            SELECT location_quality, count(*) FROM gold.health_facilities
            GROUP BY ALL ORDER BY 1
            """
        ).fetchall()
    )
    total = sum(counts.values())
    precise = counts.get("precisa", 0)
    return CheckResult(
        "Ubicación de sedes",
        precise == total,
        f"{precise} de {total} precisas; "
        + ", ".join(f"{k}: {v}" for k, v in counts.items() if k != "precisa"),
        critical=False,
    )


CHECKS = (
    unique_key,
    complete_entities,
    continuous_weeks,
    nonnegative_precipitation,
    bulletin_totals_match,
    stations_without_municipality,
    suspicious_days,
    sivigila_dates_parsed,
    national_catalog_keys,
    boundaries_match_catalog,
    population_coverage,
    coordinates_in_colombia,
    facilities_keys,
    facilities_location,
)


def run_checks(con: duckdb.DuckDBPyConnection) -> list[CheckResult]:
    return [check(con) for check in CHECKS]


def has_errors(results: list[CheckResult]) -> bool:
    return any(r.critical and not r.ok for r in results)
