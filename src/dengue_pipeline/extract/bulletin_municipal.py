"""Extract the municipal dengue table of the 2026 INS bulletins.

Every weekly bulletin lists "Municipios por encima de lo esperado según canal endémico de
dengue con población mayor a 100 000 habitantes en riesgo": for each listed municipality,
the cumulative incidence per 100,000 people at risk, the cumulative 2026 cases and two more
counts. It is the only official 2026 source with municipal figures (microdata for 2026 are
not published while the year is open), but it is partial:

* only municipalities with more than 100,000 people at risk **and** above their expected
  level that week are listed, so the set changes between bulletins;
* counts are notifications (dengue including severe dengue), not symptom onsets;
* the last two columns mean "expected" and "observed" in weeks 4-12 and "previous period"
  and "last period" (four weeks each) from week 16 on.

Layout traps handled here: the department name can sit on its own line, even in the
middle of its group, so municipalities are matched to DIVIPOLA by name (a repeated name
goes to the municipality with more than 100,000 inhabitants, the table's own criterion);
page numbers can be glued to the start or end of a row; numbers come with or without
thousands separators ("1 511", "10436").
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pdfplumber
import polars as pl

from dengue_pipeline.extract.bulletin import crop_table_half
from dengue_pipeline.text import normalize_name

TITLE = re.compile(r"Tabla\s+\d+\.\s+Municipios\s+por\s+encima", re.IGNORECASE)
# This title says "Colombia, semana epidemiológica 04 del 2026" (no leading "a").
TITLE_WEEK = re.compile(r"semana\s+epidemiol[oó]gica\s+(\d{1,2})\s+del?\s+(\d{4})", re.IGNORECASE)
_DECIMAL = re.compile(r"^\d{1,4}[,.]\d$")
_INTEGER_GROUP = re.compile(r"^\d{1,6}$")


@dataclass(frozen=True)
class MunicipalRow:
    label: str
    incidence: float
    cumulative_cases: int
    column_3: int
    column_4: int


def _number_splits(tokens: list[str]) -> Iterator[tuple[list[int], int]]:
    """Every way to read digit groups as numbers; yields (numbers, unused trailing tokens).

    A number is a 1-6 digit group followed by any number of 3-digit groups ("1 511").
    """

    def walk(start: int) -> Iterator[list[tuple[int, int]]]:
        if start == len(tokens):
            yield []
            return
        end = start + 1
        while True:
            value = int("".join(tokens[start:end]))
            for rest in walk(end):
                yield [(value, end), *rest]
            if end < len(tokens) and len(tokens[end]) == 3:
                end += 1
            else:
                break

    for numbers in walk(0):
        values = [v for v, _ in numbers]
        for keep in range(min(3, len(values)), len(values) + 1):
            if keep == 3:
                yield values[:3], len(values) - 3


def parse_row(line: str) -> tuple[str, float, list[str]] | None:
    """Split a row into its label, the incidence and the digit groups after it.

    >>> parse_row("24 Tolima Ibagué 346,5 1931 364 527")
    ('Tolima Ibagué', 346.5, ['1931', '364', '527'])
    >>> parse_row("Incidencia acumulada") is None
    True
    """
    tokens = line.split()
    index = next((i for i, t in enumerate(tokens) if _DECIMAL.match(t)), None)
    if index is None or index == 0:
        return None
    label_tokens = tokens[:index]
    while label_tokens and label_tokens[0].isdigit():  # page number glued at the start
        label_tokens = label_tokens[1:]
    rest = tokens[index + 1 :]
    if not label_tokens or not rest or not all(_INTEGER_GROUP.match(t) for t in rest):
        return None
    return " ".join(label_tokens), float(tokens[index].replace(",", ".")), rest


def read_table(pdf_path: Path) -> tuple[int, int, str, list[tuple[str, float, list[str]]]]:
    """Return (page, bulletin week, header text, raw rows) of the municipal table."""
    with pdfplumber.open(pdf_path) as pdf:
        for page_number, page in enumerate(pdf.pages, start=1):
            hits = page.search(TITLE)
            if not hits:
                continue
            text = crop_table_half(page, hits[0]).extract_text() or ""
            found_page = page_number
            break
        else:
            raise ValueError(f"{pdf_path.name}: municipal dengue table not found.")
    lines = text.splitlines()
    end = next((i for i, line in enumerate(lines) if line.startswith("Fuente")), len(lines))
    week = TITLE_WEEK.search(" ".join(lines[:3]))
    if week is None:
        raise ValueError(f"{pdf_path.name}: week not found in the table title.")
    rows: list[tuple[str, float, list[str]]] = []
    header: list[str] = []
    for line in lines[2:end]:
        parsed = parse_row(line)
        if parsed is None:
            if not rows:
                header.append(line)
            continue
        rows.append(parsed)
    return found_page, int(week.group(1)), " ".join(header), rows


def _catalog(
    municipalities: pl.DataFrame, population: pl.DataFrame
) -> dict[str, list[dict[str, Any]]]:
    pop = population.filter(pl.col("year") == 2026).select("municipality_code", "population_total")
    table = municipalities.join(pop, on="municipality_code", how="left")
    by_name: dict[str, list[dict[str, Any]]] = {}
    for row in table.iter_rows(named=True):
        by_name.setdefault(normalize_name(row["municipality_name"]), []).append(row)
    return by_name


_ALIASES = {
    "CARTAGENA": "CARTAGENA DE INDIAS",
    "CUCUTA": "SAN JOSE DE CUCUTA",
    "TUMACO": "SAN ANDRES DE TUMACO",
    "CALI": "SANTIAGO DE CALI",
    "BUGA": "GUADALAJARA DE BUGA",
}


def match_municipality(
    label: str, catalog: dict[str, list[dict[str, Any]]]
) -> dict[str, Any] | None:
    """Find the municipality named at the end of a row label ("Atlántico Barranquilla D. E.").

    Tries the longest trailing word sequence first; a repeated name goes to the candidate
    with the largest 2026 population (the table only lists municipalities above 100,000).
    """
    clean = re.sub(r"\s+D\.\s*[ETC]\.?$", "", label.strip())
    words = normalize_name(clean).split()
    for start in range(len(words)):
        name = " ".join(words[start:])
        name = _ALIASES.get(name, name)
        candidates = catalog.get(name)
        if candidates:
            return max(candidates, key=lambda c: c["population_total"] or 0)
    return None


def resolve_numbers(
    tokens: list[str], incidence: float, population: float | None
) -> tuple[list[int], int]:
    """Choose how to read the digit groups (cases, column 3, column 4).

    Prefers readings with no leftover token (a leftover can only be a glued page number),
    then the one whose implied population at risk (cases / incidence x 100,000) is closest
    to, and not above, the DANE population.
    """
    best: tuple[float, list[int], int] | None = None
    for numbers, leftover in _number_splits(tokens):
        if leftover and (leftover > 1 or len(tokens[-1]) > 2):
            continue
        implied = numbers[0] / incidence * 100_000 if incidence else float("inf")
        if population:
            ratio = implied / population
            score = abs(1 - ratio) + (10 if ratio > 1.1 else 0)
        else:
            score = 0.0
        score += leftover * 0.5
        if best is None or score < best[0]:
            best = (score, numbers, leftover)
    if best is None:
        raise ValueError(f"Cannot read numbers {tokens}.")
    return best[1], best[2]


def extract(
    pdfs: list[Path], municipalities: pl.DataFrame, population: pl.DataFrame
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Return the municipal rows of every bulletin and a per-bulletin audit."""
    catalog = _catalog(municipalities, population)
    records: list[dict[str, Any]] = []
    audit: list[dict[str, Any]] = []
    for pdf in sorted(pdfs, key=lambda p: int(p.stem.rsplit("_", 1)[-1])):
        file_week = int(pdf.stem.rsplit("_", 1)[-1])
        page, week, header, rows = read_table(pdf)
        kind = "esperado_observado" if "Esperado" in header else "periodo_anterior_ultimo"
        unmatched = []
        for label, incidence, tokens in rows:
            match = match_municipality(label, catalog)
            population_2026 = match["population_total"] if match else None
            numbers, leftover = resolve_numbers(tokens, incidence, population_2026)
            if match is None:
                unmatched.append(label)
            implied = round(numbers[0] / incidence * 100_000) if incidence else None
            records.append(
                {
                    "archivo": pdf.name,
                    "semana_archivo": file_week,
                    "semana_boletin": week,
                    "pagina": page,
                    "etiqueta_boletin": label,
                    "cod_dpto_o": match["department_code"] if match else None,
                    "cod_mun_o": match["municipality_code"] if match else None,
                    "municipio": match["municipality_name"] if match else None,
                    "incidencia_acumulada": incidence,
                    "casos_acumulados_2026": numbers[0],
                    "columna_3": numbers[1],
                    "columna_4": numbers[2],
                    "tipo_columnas": kind,
                    "encabezado": header,
                    "poblacion_dane_2026": population_2026,
                    "poblacion_en_riesgo_implicita": implied,
                    "numero_pagina_descartado": leftover > 0,
                }
            )
        audit.append(
            {
                "archivo": pdf.name,
                "semana_archivo": file_week,
                "semana_boletin": week,
                "filas": len(rows),
                "sin_codigo": "; ".join(unmatched),
            }
        )
    return pl.DataFrame(records), pl.DataFrame(audit)
