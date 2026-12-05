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
        critical=False,
    )


def bulletin_extraction_audit(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Report PDFs that could not be parsed or whose rows do not sum to Total."""
    failures = _scalar(
        con,
        """
        SELECT count(*) FROM bronze.bulletin_extraction_audit
        WHERE error IS NOT NULL OR NOT totals_match
        """,
    )
    total = _scalar(con, "SELECT count(*) FROM bronze.bulletin_extraction_audit")
    return CheckResult(
        "Bulletins parsed and validated",
        failures == 0,
        f"{total - failures} of {total} valid" if total else "no bulletins loaded",
        critical=False,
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


def climate_coverage(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Every priority municipality needs all 120 months of 2016-2025 with complete values."""
    priority = _scalar(con, "SELECT count(*) FROM silver.climate_priority_municipalities")
    incomplete = _codes(
        con,
        """
        SELECT p.municipality_code
        FROM silver.climate_priority_municipalities AS p
        LEFT JOIN gold.municipality_monthly_climate AS c
            ON p.municipality_code = c.municipality_code
            AND c.precipitation_mm IS NOT NULL
            AND c.mean_temperature_c IS NOT NULL
            AND c.relative_humidity_pct IS NOT NULL
        GROUP BY p.municipality_code
        HAVING count(c.month_start) < 120
        ORDER BY 1
        """,
    )
    return CheckResult(
        "Clima mensual 2016-2025",
        not incomplete and priority > 0,
        f"{priority - len(incomplete)} de {priority} municipios prioritarios completos"
        + (f"; incompletos: {_sample(incomplete)}" if incomplete else ""),
        critical=False,
    )


def climate_plausible(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Monthly values must be physically possible."""
    bad = _scalar(
        con,
        """
        SELECT count(*) FROM gold.municipality_monthly_climate
        WHERE precipitation_mm < 0 OR precipitation_mm > 3000
           OR mean_temperature_c NOT BETWEEN -5 AND 40
           OR relative_humidity_pct NOT BETWEEN 0 AND 100
           OR rainy_days > days_in_month
        """,
    )
    return CheckResult(
        "Clima mensual en rangos posibles",
        bad == 0,
        "todos los valores son posibles" if bad == 0 else f"{bad} meses fuera de rango",
    )


def monthly_cases_reconcile(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Gold keeps every microdata case of a catalog municipality; the rest is reported."""
    kept = _scalar(
        con,
        """
        SELECT sum(c.cases) FROM silver.microdata_municipality_month AS c
        SEMI JOIN silver.national_municipalities USING (municipality_code)
        WHERE c.month_start BETWEEN DATE '2016-01-01' AND DATE '2025-12-01'
        """,
    )
    gold = _scalar(con, "SELECT sum(total_cases) FROM gold.municipality_monthly_cases")
    foreign = _scalar(
        con, "SELECT sum(cases) FROM silver.microdata_municipality_month WHERE is_foreign"
    )
    unknown = _codes(
        con,
        """
        SELECT DISTINCT municipality_code FROM silver.microdata_municipality_month
        ANTI JOIN silver.national_municipalities USING (municipality_code)
        WHERE NOT is_foreign ORDER BY 1
        """,
    )
    outside = _scalar(
        con,
        """
        SELECT sum(cases) FROM silver.microdata_municipality_month
        WHERE month_start NOT BETWEEN DATE '2016-01-01' AND DATE '2025-12-01'
        """,
    )
    return CheckResult(
        "Casos mensuales cuadran con los microdatos",
        kept == gold and gold > 0,
        f"{gold} casos en gold = {kept} en microdatos; excluidos: {foreign} importados, "
        f"códigos fuera del catálogo: {_sample(unknown) or 'ninguno'}, "
        f"{outside} con inicio de síntomas fuera de 2016-2025",
    )


def monthly_cases_vs_aggregate(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Compare yearly totals per municipality with the official INS aggregate (2022-2024)."""
    rows = con.execute(
        """
        WITH agg AS (
            SELECT municipality_code, epi_year AS year, sum(cases) AS cases
            FROM silver.sivigila_aggregate_weekly WHERE in_catalog GROUP BY ALL
        ),
        micro AS (
            SELECT municipality_code, year, sum(total_cases) AS cases
            FROM gold.municipality_monthly_cases WHERE year BETWEEN 2022 AND 2024
            GROUP BY ALL
        )
        SELECT sum(abs(coalesce(a.cases, 0) - coalesce(m.cases, 0))), sum(a.cases),
               sum(m.cases)
        FROM agg AS a FULL JOIN micro AS m USING (municipality_code, year)
        """
    ).fetchall()
    diff, agg_total, micro_total = (int(v or 0) for v in rows[0])
    share = diff / agg_total if agg_total else 1.0
    return CheckResult(
        "Microdatos vs. agregado oficial INS 2022-2024",
        share <= 0.02,
        f"diferencia absoluta por municipio y año: {diff} de {agg_total} ({share:.2%}); "
        f"totales {micro_total} vs {agg_total} (calendario vs. año epidemiológico)",
        critical=False,
    )


def facility_hospitalizations_match(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Share of hospitalized cases notified by a REPS site with installed beds."""
    rows = con.execute(
        """
        SELECT sum(total_hospitalized) FILTER (WHERE in_reps_with_beds),
               sum(total_hospitalized), count(DISTINCT facility_id)
        FROM gold.facility_monthly_hospitalizations
        """
    ).fetchall()
    matched, total, sites = (int(v or 0) for v in rows[0])
    share = matched / total if total else 0.0
    return CheckResult(
        "Hospitalizados notificados por sedes con camas",
        share >= 0.8,
        f"{share:.1%} de {total} hospitalizados ({sites} sedes notificadoras)",
        critical=False,
    )


def bulletins_current_consistent(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Every 2026 bulletin entity is mapped and entities add up to the national row."""
    unmapped = _codes(
        con,
        """
        SELECT DISTINCT territorial_entity FROM gold.bulletin_2026_entities
        WHERE entity_type IS NULL ORDER BY 1
        """,
    )
    mismatched = _codes(
        con,
        """
        SELECT file_week FROM gold.bulletin_2026_entities GROUP BY file_week
        HAVING sum(cumulative_cases) FILTER (WHERE entity_type <> 'total')
            <> max(cumulative_cases) FILTER (WHERE entity_type = 'total')
        ORDER BY 1
        """,
    )
    bulletins = _scalar(con, "SELECT count(DISTINCT file_week) FROM gold.bulletin_2026_entities")
    return CheckResult(
        "Boletines INS 2026",
        not unmapped and not mismatched and bulletins > 0,
        f"{bulletins} boletines; entidades sin código: {_sample(unmapped) or 0}; "
        f"boletines que no suman al total: {_sample(mismatched) or 0}",
    )


def bulletins_current_corrections(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Report entities whose cumulative count went down between bulletins."""
    rows = _codes(
        con,
        """
        SELECT territorial_entity || ' (semana ' || file_week || ': '
               || cases_since_previous_cutoff || ')'
        FROM gold.bulletin_2026_entities WHERE cases_since_previous_cutoff < 0 ORDER BY 1
        """,
    )
    mismatch = _codes(
        con,
        """
        SELECT DISTINCT 'archivo ' || file_week || ' dice semana ' || bulletin_week
        FROM gold.bulletin_2026_entities WHERE week_label_mismatch ORDER BY 1
        """,
    )
    return CheckResult(
        "Correcciones en boletines 2026",
        not rows and not mismatch,
        f"acumulados que bajan: {_sample(rows) or 0}; semanas mal rotuladas: "
        f"{_sample(mismatch) or 0}",
        critical=False,
    )


def facility_catchment_area_valid(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Each site's area reaches 80% of its patients, and no further than it has to."""
    rows = con.execute(
        """
        WITH per_site AS (
            SELECT
                facility_id,
                any_value(enough_data) AS enough_data,
                sum(hospitalized) FILTER (WHERE in_catchment) AS inside,
                max(facility_hospitalized) AS total,
                -- The last municipality inside must be needed to reach 80%.
                max(cumulative_share) FILTER (WHERE in_catchment)
                    - arg_max(share_of_facility, origin_rank) FILTER (WHERE in_catchment)
                    AS before_last
            FROM gold.facility_catchment_area
            GROUP BY facility_id
        )
        SELECT
            count(*) FILTER (WHERE enough_data),
            count(*) FILTER (WHERE inside < 0.8 * total),
            -- Shares are rounded to 4 decimals: allow for that rounding.
            count(*) FILTER (WHERE before_last >= 0.8 + 1e-3),
            sum(total)
        FROM per_site
        """
    ).fetchall()
    areas, short, too_wide, patients = (int(v or 0) for v in rows[0])
    return CheckResult(
        "Área del 80 % por hospital",
        short == 0 and too_wide == 0 and areas > 0,
        f"{areas} hospitales con datos suficientes ({patients} hospitalizados 2023-2025); "
        f"áreas bajo el 80 %: {short}; áreas más grandes de lo necesario: {too_wide}",
    )


def hospital_split_complete(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Every municipality splits its patients among hospitals with weights adding up to 1."""
    missing = _codes(
        con,
        """
        SELECT municipality_code FROM gold.municipalities
        WHERE municipality_code NOT IN (
            SELECT municipality_code FROM gold.municipality_hospital_split
        )
        ORDER BY 1
        """,
    )
    bad = _codes(
        con,
        """
        SELECT municipality_code FROM gold.municipality_hospital_split
        GROUP BY municipality_code HAVING abs(sum(weight) - 1) > 1e-9 ORDER BY 1
        """,
    )
    rows = con.execute(
        """
        SELECT
            count(DISTINCT municipality_code) FILTER (WHERE method = 'según pacientes registrados'),
            count(DISTINCT municipality_code) FILTER (WHERE method = 'estimado')
        FROM gold.municipality_hospital_split
        """
    ).fetchall()
    registered, estimated = (int(v or 0) for v in rows[0])
    return CheckResult(
        "Reparto municipio -> hospital",
        not missing and not bad,
        f"según pacientes registrados: {registered} municipios; estimados: {estimated}; "
        f"sin reparto: {_sample(missing) or 0}; pesos que no suman 1: {_sample(bad) or 0}",
    )


def facility_catchment_consistent(con: duckdb.DuckDBPyConnection) -> CheckResult:
    """Catchment totals match the site table and shares add up to 1."""
    rows = con.execute(
        """
        SELECT
            (SELECT sum(hospitalized) FROM gold.facility_catchment
             WHERE period = '2016-2025' AND origin_basis = 'ocurrencia'),
            (SELECT sum(total_hospitalized) FROM gold.facility_monthly_hospitalizations),
            (SELECT count(*) FROM (
                SELECT facility_id, period, origin_basis FROM gold.facility_catchment
                GROUP BY ALL HAVING abs(sum(share_of_facility) - 1) > 0.01)),
            (SELECT count(*) FROM (
                SELECT origin_municipality_code, period, origin_basis
                FROM gold.facility_catchment
                GROUP BY ALL HAVING abs(sum(share_of_origin) - 1) > 0.01))
        """
    ).fetchall()
    catchment, sites, bad_facility, bad_origin = (int(v or 0) for v in rows[0])
    ok = catchment == sites and bad_facility == 0 and bad_origin == 0
    return CheckResult(
        "Área de influencia por hospital",
        ok and catchment > 0,
        f"{catchment} hospitalizados = {sites} en la tabla por sede; "
        f"participaciones que no suman 1: {bad_facility} por sede, {bad_origin} por origen",
    )


CHECKS = (
    unique_key,
    complete_entities,
    continuous_weeks,
    nonnegative_precipitation,
    bulletin_totals_match,
    bulletin_extraction_audit,
    stations_without_municipality,
    suspicious_days,
    sivigila_dates_parsed,
    national_catalog_keys,
    boundaries_match_catalog,
    population_coverage,
    coordinates_in_colombia,
    facilities_keys,
    facilities_location,
    climate_coverage,
    climate_plausible,
    monthly_cases_reconcile,
    monthly_cases_vs_aggregate,
    facility_hospitalizations_match,
    bulletins_current_consistent,
    bulletins_current_corrections,
    facility_catchment_consistent,
    facility_catchment_area_valid,
    hospital_split_complete,
)


def run_checks(con: duckdb.DuckDBPyConnection) -> list[CheckResult]:
    return [check(con) for check in CHECKS]


def has_errors(results: list[CheckResult]) -> bool:
    return any(r.critical and not r.ok for r in results)
