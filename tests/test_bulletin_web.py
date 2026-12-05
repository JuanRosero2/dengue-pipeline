"""The web summary adds districts back into their department."""

import duckdb

from dengue_pipeline import bulletin_web


def test_department_includes_its_districts(tmp_path) -> None:
    table = tmp_path / "bulletin.parquet"
    duckdb.connect().execute(
        f"""
        COPY (SELECT * FROM (VALUES
            (2026, 43, DATE '2026-10-31', '76', 'departamento', 80, 10),
            (2026, 47, DATE '2026-11-28', '76', 'departamento', 100, 20),
            (2026, 47, DATE '2026-11-28', '76001', 'distrito', 30, 5),
            (2026, 47, DATE '2026-11-28', NULL, 'total', 130, 25),
            (2026, 47, DATE '2026-11-28', NULL, 'exterior', 7, 1)
        ) AS t(bulletin_year, file_week, cutoff_date, entity_code, entity_type,
               cumulative_cases, cases_since_previous_cutoff))
        TO '{table.as_posix()}' (FORMAT PARQUET)
        """
    ).fetchall()

    data = bulletin_web.summary(table)

    assert data["departments"] == {"76": {"cases": 130, "change": 25}}
    assert data["districts"] == {"76001": {"cases": 30, "change": 5}}
    assert (data["week"], data["previousWeek"], data["country"]["cases"]) == (47, 43, 130)
