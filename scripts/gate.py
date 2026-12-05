"""Mandatory RETOS gate: print PASS/FAIL for each of the 10 challenges.

Run after the pipeline and the optional downloads:

    uv run python scripts/gate.py

Exit code 0 only when every reto passes. This is the ``make gate`` target; CI fails when
one is missing. Nothing here fabricates data: a reto that needs a download says so.
"""

from __future__ import annotations

import sys

import duckdb

from dengue_pipeline.config import Paths
from dengue_pipeline.extract import sivigila

Result = tuple[str, bool, str]


def _count(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    rows = con.sql(sql).fetchall()
    return int(rows[0][0]) if rows and rows[0][0] is not None else 0


def _columns(con: duckdb.DuckDBPyConnection, table: str) -> set[str]:
    try:
        return {row[0] for row in con.sql(f"DESCRIBE {table}").fetchall()}
    except duckdb.Error:
        return set()


def _table_exists(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    schema, name = table.split(".")
    rows = con.sql(
        "SELECT count(*) FROM information_schema.tables "
        f"WHERE table_schema = '{schema}' AND table_name = '{name}'"
    ).fetchall()
    return bool(rows and rows[0][0])


def evaluate(paths: Paths) -> list[Result]:
    database = paths.database
    con = duckdb.connect(str(database), read_only=True) if database.is_file() else None
    results: list[Result] = []

    def add(name: str, ok: bool, detail: str) -> None:
        results.append((name, ok, detail))

    if con is None:
        add("base", False, f"falta {database}; ejecuta `dengue-pipeline run`")
        return results

    try:
        # G1 · El pasado cambia: nowcast applies to the series.
        nowcast = _count(
            con, "SELECT count(*) FROM gold.entity_week_cases WHERE cases_nowcast IS NOT NULL"
        )
        bulletin_nowcast = (
            _count(con, "SELECT count(*) FROM gold.bulletin_nowcast")
            if _table_exists(con, "gold.bulletin_nowcast")
            else 0
        )
        add(
            "G1 nowcast",
            nowcast > 0 and bulletin_nowcast > 0,
            f"cases_nowcast={nowcast}, bulletin_nowcast={bulletin_nowcast}",
        )

        # G2 · La costura: 2007 history and explicit measure/geography_basis.
        columns = _columns(con, "gold.entity_week_cases")
        has_flags = {"measure", "geography_basis"} <= columns
        first_year = (
            _count(con, "SELECT min(year) FROM gold.municipality_monthly_cases_history")
            if _table_exists(con, "gold.municipality_monthly_cases_history")
            else 9999
        )
        add(
            "G2 costura",
            has_flags and first_year <= 2007,
            f"measure/geography_basis={has_flags}, primer año={first_year}",
        )

        # G3 · ¿Qué es un caso? Four definition curves exist.
        definitions = (
            _count(
                con,
                "SELECT count(*) FROM (SELECT DISTINCT week_basis, definition "
                "FROM gold.case_definition_comparison)",
            )
            if _table_exists(con, "gold.case_definition_comparison")
            else 0
        )
        origin = sivigila.data_origin(paths.sivigila_origin)
        add(
            "G3 definición",
            definitions >= 4 and origin == sivigila.INS_ORIGIN,
            f"curvas={definitions}, origen={origin}",
        )

        # G4 · Todos los boletines: every week downloaded and extracted.
        pdfs = len(list(paths.bulletin_pdfs.glob("bes_*.pdf")))
        all_weeks = (paths.bulletins_current / "dengue_entidades_2026_todas.csv").is_file()
        add("G4 boletines", pdfs >= 45 and all_weeks, f"pdfs={pdfs}, todas={all_weeks}")

        # G5 · Columnas partidas: expected/observed coverage.
        total = _count(con, "SELECT count(*) FROM gold.bulletin_2026_entities")
        filled = _count(
            con,
            "SELECT count(*) FROM gold.bulletin_2026_entities "
            "WHERE expected_cases IS NOT NULL AND observed_cases IS NOT NULL",
        )
        share = filled / total if total else 0.0
        add("G5 columnas partidas", share >= 0.95, f"cobertura={share:.1%} ({filled}/{total})")

        # G6 · Estaciones fantasma: flags and a documented decision.
        quality = _columns(con, "silver.ideam_daily_precipitation")
        doc = paths.root / "docs" / "calidad_lluvia.md"
        documented = doc.is_file() and "vecinas" in doc.read_text(encoding="utf-8")
        add(
            "G6 calidad lluvia",
            {"suspicious_reading", "quality_flag"} <= quality and documented,
            f"banderas={'suspicious_reading' in quality}, doc={documented}",
        )

        # G7 · Escalar al país: national catalog loaded.
        municipalities = (
            _count(con, "SELECT count(*) FROM bronze.divipola_national")
            if _table_exists(con, "bronze.divipola_national")
            else 0
        )
        add("G7 país", municipalities >= 1122, f"municipios={municipalities}")

        # G8 · Más clima: IDEAM temperature and humidity aggregated monthly.
        has_monthly = _table_exists(con, "gold.municipality_monthly_ideam")
        temperature = (
            _count(con, "SELECT count(mean_temperature_c) FROM gold.municipality_monthly_ideam")
            if has_monthly
            else 0
        )
        humidity = (
            _count(con, "SELECT count(relative_humidity_pct) FROM gold.municipality_monthly_ideam")
            if has_monthly
            else 0
        )
        add(
            "G8 más clima",
            temperature > 0 and humidity > 0,
            f"temp={temperature}, humedad={humidity}",
        )

        # G9 · Lluvia de cuándo: lag analysis with real data.
        lags = (
            _count(con, "SELECT count(*) FROM gold.rainfall_case_lag")
            if _table_exists(con, "gold.rainfall_case_lag")
            else 0
        )
        add("G9 rezagos", lags > 0, f"filas={lags}")

        # G10 · Otra persona lo corre.
        readme = (paths.root / "README.md").is_file()
        makefile = paths.root / "Makefile"
        has_ci = makefile.is_file() and "ci:" in makefile.read_text(encoding="utf-8")
        add("G10 reproducible", readme and has_ci, f"README={readme}, make ci={has_ci}")
    finally:
        con.close()
    return results


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    paths = Paths.from_root()
    results = evaluate(paths)
    width = max(len(name) for name, _, _ in results)
    for name, ok, detail in results:
        print(f"  {'PASA' if ok else 'FALLA'}  {name:<{width}}  {detail}")
    failed = [name for name, ok, _ in results if not ok]
    print(f"\nGate RETOS: {len(results) - len(failed)}/{len(results)} en verde")
    if failed:
        print("Pendiente: " + ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
