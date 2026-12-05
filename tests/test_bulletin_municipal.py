"""Municipal dengue table of the 2026 INS bulletins: row parsing and code matching."""

from __future__ import annotations

from typing import Any

import pytest

from dengue_pipeline.extract import bulletin_municipal as bm


def _catalog() -> dict[str, list[dict[str, Any]]]:
    rows = [
        ("63001", "63", "ARMENIA", 300_000),
        ("05059", "05", "ARMENIA", 4_000),
        ("13001", "13", "CARTAGENA DE INDIAS", 1_050_000),
        ("50001", "50", "VILLAVICENCIO", 560_000),
        ("68081", "68", "BARRANCABERMEJA", 215_000),
    ]
    catalog: dict[str, list[dict[str, Any]]] = {}
    for code, dept, name, population in rows:
        catalog.setdefault(name, []).append(
            {
                "municipality_code": code,
                "department_code": dept,
                "municipality_name": name,
                "population_total": population,
            }
        )
    return catalog


@pytest.mark.parametrize(
    ("line", "label", "incidence", "tokens"),
    [
        ("Medellín 22,5 588 70 86", "Medellín", 22.5, ["588", "70", "86"]),
        ("24 Tolima Ibagué 346,5 1931 364 527", "Tolima Ibagué", 346.5, ["1931", "364", "527"]),
        (
            "Bolívar Cartagena 143.2 1 511 955 711",
            "Bolívar Cartagena",
            143.2,
            ["1", "511", "955", "711"],
        ),
    ],
)
def test_rows_split_label_incidence_and_numbers(
    line: str, label: str, incidence: float, tokens: list[str]
) -> None:
    assert bm.parse_row(line) == (label, incidence, tokens)


def test_header_lines_are_not_rows() -> None:
    assert bm.parse_row("Casos por 100 000 casos (SE 04-07 2026)") is None
    assert bm.parse_row("La Guajira") is None


def test_repeated_names_go_to_the_large_municipality() -> None:
    """Armenia exists in Quindío and Antioquia; the table only lists >100,000 inhabitants."""
    match = bm.match_municipality("Quindío Armenia", _catalog())
    assert match is not None
    assert match["municipality_code"] == "63001"


def test_district_suffix_and_short_names_are_resolved() -> None:
    match = bm.match_municipality("Cartagena D. T.", _catalog())
    assert match is not None
    assert match["municipality_code"] == "13001"


def test_spaced_thousands_are_chosen_by_the_implied_population() -> None:
    """'1 511 955 711' is 1511, 955, 711 (Cartagena, week 8: incidence 143.2)."""
    numbers, leftover = bm.resolve_numbers(["1", "511", "955", "711"], 143.2, 1_050_000)
    assert numbers == [1511, 955, 711]
    assert leftover == 0


def test_glued_page_number_is_dropped() -> None:
    """Week 16: 'Santander Barrancabermeja 148.6 319 90 77 29' ends with page 29."""
    numbers, leftover = bm.resolve_numbers(["319", "90", "77", "29"], 148.6, 215_000)
    assert numbers == [319, 90, 77]
    assert leftover == 1


def test_thousands_without_separator() -> None:
    numbers, _ = bm.resolve_numbers(["10436", "537", "611"], 1928.2, 560_000)
    assert numbers == [10436, 537, 611]
