"""Facility hospitalization forecast: shares multiply and totals are conserved."""

from __future__ import annotations

from datetime import date

import polars as pl

from dengue_pipeline import facility_forecast


def _month() -> date:
    return date(2026, 12, 1)


def test_distribute_entity_cases_by_share() -> None:
    entity_cases = pl.DataFrame({"entity": ["76"], "month_start": [_month()], "predicted": [100.0]})
    shares = pl.DataFrame(
        {
            "entity": ["76", "76"],
            "municipality_code": ["76001", "76109"],
            "share": [0.6, 0.4],
            "hospitalization_rate": [0.2, 0.1],
        }
    )
    municipal = facility_forecast.distribute_entity_cases(entity_cases, shares)
    cases = dict(municipal.select("municipality_code", "cases").iter_rows())
    assert cases == {"76001": 60.0, "76109": 40.0}


def test_hospitalize_uses_the_rate_and_conserves_cases() -> None:
    shares = pl.DataFrame(
        {
            "entity": ["76", "76"],
            "municipality_code": ["76001", "76109"],
            "share": [0.6, 0.4],
            "hospitalization_rate": [0.2, 0.1],
        }
    )
    municipal = pl.DataFrame(
        {
            "entity": ["76", "76"],
            "municipality_code": ["76001", "76109"],
            "month_start": [_month(), _month()],
            "cases": [60.0, 40.0],
        }
    )
    hospitalized = facility_forecast.hospitalize(municipal, shares)
    values = dict(hospitalized.select("municipality_code", "hospitalized").iter_rows())
    assert values == {"76001": 12.0, "76109": 4.0}


def test_assign_to_facilities_conserves_municipal_hospitalizations() -> None:
    municipal = pl.DataFrame(
        {
            "municipality_code": ["76001", "76001"],
            "month_start": [_month(), _month()],
            "hospitalized": [12.0, 12.0],
        }
    )
    split = pl.DataFrame(
        {
            "municipality_code": ["76001", "76001"],
            "facility_id": ["A", "B"],
            "weight": [0.5, 0.5],
        }
    )
    result = facility_forecast.assign_to_facilities(municipal, split)
    assert result["hospitalized"].sum() == 24.0
    assert dict(result.select("facility_id", "hospitalized").iter_rows()) == {"A": 6.0, "B": 6.0}


def test_missing_share_stays_null_not_zero() -> None:
    entity_cases = pl.DataFrame({"entity": ["76"], "month_start": [_month()], "predicted": [100.0]})
    shares = pl.DataFrame(
        {
            "entity": ["76"],
            "municipality_code": ["76001"],
            "share": [None],
            "hospitalization_rate": [0.2],
        }
    )
    municipal = facility_forecast.distribute_entity_cases(entity_cases, shares)
    assert municipal["cases"].to_list() == [None]
