"""Command-line interface: ``uv run dengue-pipeline --help``."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import polars as pl

from dengue_pipeline import facility_forecast, lag_analysis, nowcast, quality, warehouse
from dengue_pipeline.config import (
    CLIMATE_PRIORITY_LIMIT,
    NATIONAL_START_DATE,
    PILOT_START_DATE,
    SCOPES,
    Paths,
    departments_for,
)
from dengue_pipeline.extract import (
    bulletin,
    bulletin_download,
    references,
    sivigila,
    sivigila_portal,
)
from dengue_pipeline.pipeline import (
    aggregate_sivigila_microdata,
    download_climate,
    download_current_bulletins,
    download_geography,
    download_hospitals,
    download_ideam_variable,
    download_oni,
    download_sivigila_aggregate,
    extract_current_bulletins,
    run_pipeline,
)


def _cmd_run(args: argparse.Namespace, paths: Paths) -> int:
    summary = run_pipeline(
        paths,
        database_path=args.db,
        refresh_ideam=args.refresh_ideam,
        export=not args.no_export,
    )
    print("\nBronze layer:")
    for table, rows in summary.bronze_rows.items():
        print(f"  {table:<40} {rows:>8,} rows")
    print(f"\nGold layer: {quality.GOLD_TABLE} -> {summary.gold_rows:,} rows")
    print(f"SIVIGILA origin: {summary.sivigila_origin}\n")
    for result in summary.checks:
        print(f"  {result}")
    exported = [
        *summary.exports,
        *summary.geography_exports,
        *summary.hospital_exports,
        *summary.climate_exports,
        *summary.cases_exports,
        *summary.retos_exports,
    ]
    for path in exported:
        print(f"\nExported: {path.relative_to(paths.root)}")
    return 0 if summary.ok else 1


def _cmd_check(args: argparse.Namespace, paths: Paths) -> int:
    database_path = args.db or paths.database
    if not Path(database_path).is_file():
        print(f"Missing {database_path}. Run first: dengue-pipeline run", file=sys.stderr)
        return 2
    con = warehouse.connect(database_path)
    try:
        results = quality.run_checks(con)
    finally:
        con.close()
    for result in results:
        print(result)
    return 1 if quality.has_errors(results) else 0


def _cmd_prepare_sivigila(args: argparse.Namespace, paths: Paths) -> int:
    files = [Path(a) for a in args.files]
    if not files:
        output = paths.sivigila_cases.resolve()
        files = sorted(
            path
            for path in paths.sivigila.iterdir()
            if path.suffix.lower() in sivigila.SUPPORTED_EXTENSIONS
            and path.resolve() != output
            and not path.name.endswith(".part")
        )
    prepare = sivigila.prepare_pilot if paths.is_pilot else sivigila.prepare_national
    rows = prepare(
        files,
        paths.sivigila_cases,
        paths.sivigila_origin,
        departments_for(paths.scope).keys(),
    )
    print(f"{rows:,} cases saved to {paths.sivigila_cases}")
    return 0


def _cmd_download_ideam(args: argparse.Namespace, paths: Paths) -> int:
    start_date = args.start_date or (PILOT_START_DATE if paths.is_pilot else NATIONAL_START_DATE)
    variables = (
        ("precipitation", "temperature", "humidity") if args.variable == "all" else (args.variable,)
    )
    for variable in variables:
        path = download_ideam_variable(
            paths,
            variable,
            start_date=start_date,
            end_date=args.end_date,
            workers=args.workers,
        )
        print(f"{variable.capitalize()} saved to {path}")
    return 0


def _cmd_download_geography(_args: argparse.Namespace, paths: Paths) -> int:
    manifest = download_geography(paths)
    for name, entry in manifest["files"].items():
        size = entry.get("rows", entry.get("features", 0))
        print(f"  {name:<36} {size:>8,}")
    print(f"Geografía guardada en {paths.geography.relative_to(paths.root)}")
    return 0


def _cmd_download_hospitals(_args: argparse.Namespace, paths: Paths) -> int:
    manifest = download_hospitals(paths)
    for name, entry in manifest["files"].items():
        print(f"  {name:<36} {entry['rows']:>8,} sedes")
    print(f"Hospitales guardados en {paths.hospitals.relative_to(paths.root)}")
    return 0


def _cmd_download_climate(args: argparse.Namespace, paths: Paths) -> int:
    manifest = download_climate(
        paths,
        limit=args.limit,
        extended=args.extended,
        start=args.start_date,
        end=args.end_date,
    )
    for name, entry in manifest["files"].items():
        print(f"  {name:<36} {entry['rows']:>8,}")
    print(f"Clima guardado en {paths.climate.relative_to(paths.root)}")
    return 0


def _cmd_download_oni(_args: argparse.Namespace, paths: Paths) -> int:
    manifest = download_oni(paths)
    print(f"  {paths.oni.name:<36} {manifest['rows']:>8,} filas")
    print(f"ONI guardado en {paths.oni.relative_to(paths.root)}")
    return 0


def _cmd_download_bulletins(args: argparse.Namespace, paths: Paths) -> int:
    if args.all_weeks:
        results = bulletin_download.download_year(args.year, range(1, 53), paths.bulletin_pdfs)
        report = bulletin_download.write_report(results, paths.bulletin_pdfs / "descarga.csv")
        for result in results:
            print(f"  semana {result.week:>2}: {result.status}")
        print(f"Reporte: {report.relative_to(paths.root)}")
        return 0
    for path in download_current_bulletins(paths, args.year):
        print(f"  {path.name}")
    return 0


def _cmd_extract_bulletins(args: argparse.Namespace, paths: Paths) -> int:
    manifest = extract_current_bulletins(paths, args.year, all_weeks=args.all_weeks)
    for entry in manifest["bulletins"]:
        status = "cuadra" if entry["totals_match"] else "RECHAZADO"
        print(f"  semana {entry['week']:>2}: total {entry['reported_total']} ({status})")
    suffix = "_todas" if args.all_weeks else ""
    table = (paths.bulletins_current / f"dengue_entidades_{args.year}{suffix}.csv").relative_to(
        paths.root
    )
    print(f"{manifest['rows']} filas guardadas en {table}")
    return 0


def _cmd_extract_bulletin_municipalities(args: argparse.Namespace, paths: Paths) -> int:
    from dengue_pipeline.extract import bulletin_municipal

    pdfs = sorted(paths.bulletin_pdfs.glob(f"{args.year}_Boletin_epidemiologico_semana_*.pdf"))
    if not pdfs:
        print(f"No hay boletines {args.year} en {paths.bulletin_pdfs}.", file=sys.stderr)
        return 2
    rows, audit = bulletin_municipal.extract(
        pdfs,
        pl.read_parquet(paths.data / "gold" / "municipalities.parquet"),
        pl.read_parquet(paths.data / "gold" / "municipality_population.parquet"),
    )
    target = paths.root / "datasets" / f"sivigila_{args.year}"
    target.mkdir(parents=True, exist_ok=True)
    rows.write_csv(target / f"municipios_boletin_{args.year}.csv")
    audit.write_csv(target / f"municipios_boletin_{args.year}_auditoria.csv")
    unmatched = int(rows["cod_mun_o"].null_count())
    municipalities = rows["cod_mun_o"].n_unique()
    print(f"{rows.height} filas de {audit.height} boletines, {municipalities} municipios")
    print(f"Filas sin código DIVIPOLA: {unmatched}. Guardado en {target.relative_to(paths.root)}")
    return 0 if unmatched == 0 else 1


def _cmd_aggregate_sivigila(args: argparse.Namespace, paths: Paths) -> int:
    files = [Path(f) for f in args.files] or sorted(
        Paths.from_root(paths.root, scope="national").sivigila.glob("Datos_*_2[12]0.xlsx")
    )
    manifest = aggregate_sivigila_microdata(paths, files)
    for name, entry in manifest["files"].items():
        print(f"  {name:<36} {entry['rows']:>8,} filas")
    print(f"{len(manifest['source_files'])} archivos de microdatos agregados (no se versionan).")
    return 0


def _cmd_download_sivigila_aggregate(_args: argparse.Namespace, paths: Paths) -> int:
    manifest = download_sivigila_aggregate(paths)
    for name, entry in manifest["files"].items():
        print(f"  {name:<36} {entry['rows']:>8,} filas, años {', '.join(entry['years'])}")
    return 0


def _cmd_download_divipola(_args: argparse.Namespace, paths: Paths) -> int:
    destination = paths.reference / "divipola_nacional.csv"
    references.download_divipola(destination)
    entities = references.build_territorial_entities(
        destination, paths.reference / "entidades_territoriales_nacional.csv"
    )
    aliases = references.build_initial_aliases(
        destination, paths.reference / "alias_municipios_ideam_nacional.csv"
    )
    print(f"DIVIPOLA saved to {destination} ({entities.height} entities, {aliases.height} aliases)")
    return 0


def _cmd_download_geo(_args: argparse.Namespace, paths: Paths) -> int:
    for level, filename in (
        ("departamentos", "departamentos.geojson"),
        ("municipios", "municipios.geojson"),
    ):
        path = references.download_geojson(paths.geo / filename, level=level)
        print(f"GeoJSON saved to {path}")
    return 0


def _cmd_download_population(_args: argparse.Namespace, paths: Paths) -> int:
    path = references.download_population(
        paths.population / "proyecciones_poblacion_municipal_2018_2042.xlsx"
    )
    print(f"Population saved to {path}")
    return 0


def _cmd_download_sivigila(args: argparse.Namespace, paths: Paths) -> int:
    downloaded, failures = sivigila_portal.download_dengue_years(
        range(args.start_year, args.end_year + 1),
        paths.sivigila,
        events=args.events,
    )
    for path in downloaded:
        print(f"SIVIGILA saved: {path}")
    for event_code, year, reason in failures:
        print(f"SIVIGILA failed: event {event_code}, year {year}: {reason}", file=sys.stderr)
    return 0 if not failures else 1


def _cmd_bulletin(args: argparse.Namespace, _paths: Paths) -> int:
    table = bulletin.extract_dengue_table(args.pdf)
    print(f"{table.filename}: page {table.page}, week {table.week} of {table.year}")
    print(table.to_dataframe())
    status = "matches" if table.totals_match() else "DOES NOT match"
    print(f"Sum {table.entity_sum:,} vs Total {table.reported_total}: {status}")
    return 0 if table.totals_match() else 1


def _cmd_forecast_facilities(_args: argparse.Namespace, paths: Paths) -> int:
    result = facility_forecast.build(paths, paths.gold / "forecasts")
    print(f"facility_forecast.parquet -> {result.height:,} filas")
    return 0


def _cmd_nowcast(args: argparse.Namespace, paths: Paths) -> int:
    database = args.db or paths.database
    if not Path(database).is_file():
        print(f"Missing {database}. Run the pipeline first.", file=sys.stderr)
        return 2
    con = warehouse.connect(database)
    try:
        result = nowcast.build_nowcast(con)
    finally:
        con.close()
    print(f"gold.bulletin_nowcast -> {result.height:,} filas")
    return 0


def _cmd_analyze_lag(args: argparse.Namespace, paths: Paths) -> int:
    lag_analysis.require_real_data(paths)
    database = args.db or paths.database
    if not Path(database).is_file():
        print(f"Missing {database}. Run the pipeline first.", file=sys.stderr)
        return 2
    con = warehouse.connect(database)
    try:
        result = lag_analysis.build_lag_table(con, max_lag=args.max_lag)
    finally:
        con.close()
    print(f"gold.rainfall_case_lag -> {result.height:,} filas")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dengue-pipeline",
        description="Pilot pipeline: INS bulletins + SIVIGILA + IDEAM -> weekly gold table.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable detailed logging.")
    parser.add_argument(
        "--scope",
        choices=SCOPES,
        default=None,
        help="Processing scope: pilot (default) or national.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run bronze -> silver -> gold -> quality checks.")
    run.add_argument("--db", type=Path, help="Optional DuckDB database path.")
    run.add_argument(
        "--refresh-ideam", action="store_true", help="Download IDEAM again (requires internet)."
    )
    run.add_argument("--no-export", action="store_true", help="Skip exports to data/gold/.")
    run.set_defaults(func=_cmd_run)

    check = sub.add_parser("check", help="Run quality checks against the warehouse.")
    check.add_argument("--db", type=Path)
    check.set_defaults(func=_cmd_check)

    prepare = sub.add_parser(
        "prepare-sivigila", help="Filter SIVIGILA downloads to the active scope."
    )
    prepare.add_argument(
        "files",
        nargs="*",
        help="Downloaded .xlsx/.csv files; defaults to datasets/sivigila/.",
    )
    prepare.set_defaults(func=_cmd_prepare_sivigila)

    download = sub.add_parser("download-ideam", help="Download climate data for the scope.")
    download.add_argument(
        "--variable",
        choices=("precipitation", "temperature", "humidity", "all"),
        default="precipitation",
    )
    download.add_argument("--start-date", type=date.fromisoformat, default=None)
    download.add_argument("--end-date", type=date.fromisoformat, default=date.today())
    download.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Parallel monthly requests (use 2-4 for national downloads).",
    )
    download.set_defaults(func=_cmd_download_ideam)

    download_geo = sub.add_parser(
        "download-geography",
        help="Download national DIVIPOLA, MGN 2025 boundaries and DANE population (T05).",
    )
    download_geo.set_defaults(func=_cmd_download_geography)

    download_hosp = sub.add_parser(
        "download-hospitals",
        help="Download SISPRO/REPS sites with installed beds and coordinates (T06).",
    )
    download_hosp.set_defaults(func=_cmd_download_hospitals)

    download_clim = sub.add_parser(
        "download-climate",
        help="Download daily Open-Meteo climate for priority municipalities (T04).",
    )
    download_clim.add_argument(
        "--limit", type=int, default=CLIMATE_PRIORITY_LIMIT, help="Priority municipalities."
    )
    download_clim.add_argument(
        "--extended",
        action="store_true",
        help="Also request temperature min/max, dew point, ET0, soil moisture and rain hours.",
    )
    download_clim.add_argument(
        "--start-date", type=date.fromisoformat, default=None, help="First day (default 2016)."
    )
    download_clim.add_argument(
        "--end-date", type=date.fromisoformat, default=None, help="Last day (default 2025)."
    )
    download_clim.set_defaults(func=_cmd_download_climate)

    download_oni_cmd = sub.add_parser(
        "download-oni",
        help="Download the NOAA ONI (El Niño) monthly index for lagged features.",
    )
    download_oni_cmd.set_defaults(func=_cmd_download_oni)

    bulletins = sub.add_parser(
        "download-bulletins", help="Download month-end INS bulletins of a year (T03)."
    )
    bulletins.add_argument("--year", type=int, default=2026)
    bulletins.add_argument(
        "--all-weeks", action="store_true", help="Try every week of the year, not just month-end."
    )
    bulletins.set_defaults(func=_cmd_download_bulletins)

    extract_b = sub.add_parser(
        "extract-bulletins", help="Extract and version the dengue table of the bulletins (T03)."
    )
    extract_b.add_argument("--year", type=int, default=2026)
    extract_b.add_argument(
        "--all-weeks",
        action="store_true",
        help="Extract every downloaded week into dengue_entidades_<year>_todas.csv.",
    )
    extract_b.set_defaults(func=_cmd_extract_bulletins)

    municipal_b = sub.add_parser(
        "extract-bulletin-municipalities",
        help="Extract the municipal dengue table of the bulletins into datasets/ (local only).",
    )
    municipal_b.add_argument("--year", type=int, default=2026)
    municipal_b.set_defaults(func=_cmd_extract_bulletin_municipalities)

    aggregate = sub.add_parser(
        "aggregate-sivigila",
        help="Aggregate local SIVIGILA microdata into monthly counts (T01).",
    )
    aggregate.add_argument(
        "files", nargs="*", help="Datos_AAAA_EEE.xlsx files (default: datasets/sivigila/)."
    )
    aggregate.set_defaults(func=_cmd_aggregate_sivigila)

    download_agg = sub.add_parser(
        "download-sivigila-aggregate",
        help="Download the official weekly SIVIGILA dengue aggregate by municipality (T02).",
    )
    download_agg.set_defaults(func=_cmd_download_sivigila_aggregate)

    divipola = sub.add_parser("download-divipola", help="Download national DIVIPOLA references.")
    divipola.set_defaults(func=_cmd_download_divipola)

    geo = sub.add_parser("download-geo", help="Download DANE department and municipality GeoJSON.")
    geo.set_defaults(func=_cmd_download_geo)

    population = sub.add_parser(
        "download-population", help="Download DANE municipal population projections."
    )
    population.set_defaults(func=_cmd_download_population)

    sivigila_download = sub.add_parser(
        "download-sivigila", help="Download national SIVIGILA microdata from the INS portal."
    )
    sivigila_download.add_argument("--start-year", type=int, default=2007)
    sivigila_download.add_argument("--end-year", type=int, default=2025)
    sivigila_download.add_argument(
        "--events", nargs="+", default=["210", "220"], help="INS event codes."
    )
    sivigila_download.set_defaults(func=_cmd_download_sivigila)

    facility_cmd = sub.add_parser(
        "forecast-facilities",
        help="Split the entity forecast into hospitalizations per facility (phase 2).",
    )
    facility_cmd.set_defaults(func=_cmd_forecast_facilities)

    nowcast_cmd = sub.add_parser(
        "nowcast", help="Build the reporting-delay curve and bulletin nowcast."
    )
    nowcast_cmd.add_argument("--db", type=Path)
    nowcast_cmd.set_defaults(func=_cmd_nowcast)

    lag_cmd = sub.add_parser("analyze-lag", help="Estimate climate-case correlations by week lag.")
    lag_cmd.add_argument("--db", type=Path)
    lag_cmd.add_argument("--max-lag", type=int, default=16)
    lag_cmd.set_defaults(func=_cmd_analyze_lag)

    read_bulletin = sub.add_parser("bulletin", help="Extract the dengue table from a PDF.")
    read_bulletin.add_argument("pdf", type=Path)
    read_bulletin.set_defaults(func=_cmd_bulletin)
    return parser


def _use_utf8_output() -> None:
    """Keep ✅, ⚠️ and table borders printable when stdout is not UTF-8.

    On Windows a piped or redirected stdout, Git Bash and some IDE panels default to cp1252,
    which made a successful run end in ``UnicodeEncodeError``.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    _use_utf8_output()
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )
    code: int = args.func(args, Paths.from_root(scope=args.scope))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
