"""Past-month comparison (hindcast.py): grouping by department and no invented values."""

from __future__ import annotations

from datetime import date

import polars as pl

from dengue_pipeline.hindcast import BASELINE, summarize


def test_district_counts_in_its_department_and_gaps_stay_null() -> None:
    month, later = date(2023, 12, 1), date(2024, 1, 1)
    rows = pl.DataFrame(
        [
            ("76", month, 1, "poisson_clima", 100.0, 80.0),
            ("76109", month, 1, "poisson_clima", 10.0, 7.0),
            ("76", month, 1, BASELINE, 100.0, 54.0),
            ("76109", month, 1, BASELINE, 10.0, 6.0),
            ("76", month, 1, "poisson", 100.0, 999.0),
            ("76", later, 1, BASELINE, 50.0, 100.0),
        ],
        schema=["entity", "month_start", "horizon", "model", "actual", "predicted"],
        orient="row",
    )
    out = summarize(rows, {1: "poisson_clima"})
    assert out["months"] == ["2023-12", "2024-01"]
    assert out["dept"]["76"]["actual"] == [110, 50]
    assert out["dept"]["76"]["f1"] == [87, None]
    assert out["nation"]["b1"] == [60, 100]
