import duckdb

from dengue_pipeline import nowcast


def test_delay_curve_and_nowcast() -> None:
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA silver")
    con.execute("CREATE SCHEMA gold")
    con.execute(
        """
        CREATE TABLE silver.sivigila_cases AS
        SELECT * FROM (VALUES
            ('76', DATE '2025-01-01', DATE '2025-01-01'),
            ('76', DATE '2025-01-01', DATE '2025-01-02'),
            ('76', DATE '2025-01-01', DATE '2025-01-04')
        ) AS t(department_code, symptom_onset_date, notification_date)
        """
    )
    con.execute(
        """
        CREATE TABLE silver.bulletin_cumulative_cases AS
        SELECT * FROM (VALUES
            ('Cali', 2026, 10, 100),
            ('Cali', 2026, 11, 180)
        ) AS t(bulletin_entity, epi_year, epi_week, cumulative_cases)
        """
    )
    result = nowcast.build_nowcast(con)
    assert result.height > 0
    assert {"target_week", "report_week", "reported_cases", "completeness"}.issubset(result.columns)
    assert result["completeness"].min() > 0
    con.close()
