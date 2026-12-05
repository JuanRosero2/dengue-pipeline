"""Extract dengue tables from the INS weekly epidemiological bulletin (BES).

Find tables by title because their page and table numbers change each week.
Crop the correct half of the two-column page and parse Colombian number formats.
Preserve split expected/observed values such as "20 79" in raw_variation and
recover them from word positions when possible.

Downloading all bulletins, handling other layouts and deriving weekly counts
from cumulative cases remain workshop challenges (see RETOS.md).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pdfplumber
import polars as pl

from dengue_pipeline.text import parse_decimal, parse_integer

TABLE_TITLE = re.compile(r"Casos notificados de dengue por entidad territorial", re.IGNORECASE)
BULLETIN_WEEK = re.compile(
    # 2026 bulletins write both "semana epidemiológica 30 de 2026" and "04 del 2026".
    r"a\s+semana\s+epidemiol[oó]gica\s+(\d{1,2})\s+del?\s+(\d{4})",
    re.IGNORECASE,
)
# "9 504" (spaced thousands) or "14988" (late-2026 bulletins print no separator).
_NUMBER = r"(?:\d{1,3}(?:[  ]\d{3})+|\d{1,6})"
_LETTERS = r"A-Za-zÁÉÍÓÚÜÑáéíóúüñ"
ROW = re.compile(
    rf"^(?P<entity>[{_LETTERS}][{_LETTERS}.,' ]*?)\s+"
    rf"(?P<cases>{_NUMBER})\s+"
    # Decimal comma ("30,3"); some 2026 bulletins use a decimal point ("30.2").
    r"(?P<warning>\d{1,3}[,.]\d)\s+"
    r"(?P<severe>\d{1,3}[,.]\d)"
    r"(?P<remainder>(?:\s+[\d ]+)?)\s*$"
)


class TableNotFoundError(RuntimeError):
    """The PDF does not contain a dengue table by territorial entity."""


@dataclass(frozen=True)
class BulletinRow:
    territorial_entity: str
    total_cases: int
    warning_signs_pct: float
    severe_pct: float
    raw_variation: str
    expected_cases: int | None = None
    observed_cases: int | None = None

    @property
    def is_total(self) -> bool:
        # Some 2026 bulletins label the national row "Colombia" instead of "Total".
        return self.territorial_entity.strip().lower() in {"total", "colombia"}


@dataclass(frozen=True)
class BulletinTable:
    filename: str
    page: int
    year: int
    week: int
    rows: tuple[BulletinRow, ...]

    @property
    def reported_total(self) -> int | None:
        """Return the value printed in the bulletin Total row."""
        return next((f.total_cases for f in self.rows if f.is_total), None)

    @property
    def entity_sum(self) -> int:
        return sum(f.total_cases for f in self.rows if not f.is_total)

    def totals_match(self) -> bool:
        """Check whether entity cases add up to the document total."""
        return self.reported_total == self.entity_sum

    def to_dataframe(self) -> pl.DataFrame:
        return pl.DataFrame(
            [
                {
                    "filename": self.filename,
                    "page": self.page,
                    "bulletin_year": self.year,
                    "bulletin_week": self.week,
                    "territorial_entity": f.territorial_entity,
                    "total_cases": f.total_cases,
                    "warning_signs_pct": f.warning_signs_pct,
                    "severe_pct": f.severe_pct,
                    "expected_cases": f.expected_cases,
                    "observed_cases": f.observed_cases,
                    "raw_variation": f.raw_variation,
                    "is_total": f.is_total,
                }
                for f in self.rows
            ]
        )


def parse_variation(text: str) -> tuple[int | None, int | None]:
    """Recover the expected and observed 4-week counts from a raw remainder.

    The PDF sometimes splits a number across words: ``"2 139 20 79"`` means 2139 and
    2079, while ``"43 77"`` is simply 43 and 77.

    >>> parse_variation("2 139 20 79")
    (2139, 2079)
    >>> parse_variation("43 77")
    (43, 77)
    >>> parse_variation("")
    (None, None)
    """
    tokens = [token for token in text.split() if token.isdigit()]
    if len(tokens) == 2:
        return int(tokens[0]), int(tokens[1])
    if len(tokens) == 4:
        return int(tokens[0] + tokens[1]), int(tokens[2] + tokens[3])
    if len(tokens) == 1:
        return int(tokens[0]), None
    return None, None


def parse_row(line: str) -> BulletinRow | None:
    """Parse a table row, or return None when the line does not match.

    >>> parse_row("Meta 9 504 30,3 0,9 2 139 20 79").total_cases
    9504
    >>> parse_row("Fuente: Sivigila, Instituto Nacional de Salud") is None
    True
    >>> parse_row("22 La Guajira 3251 53,8 1,7 48 83").territorial_entity
    'La Guajira'
    >>> parse_row("Meta 10 981 30.2 0.9 2 029 1 651").total_cases
    10981
    """
    # A page number can be glued to the first cell: "22 La Guajira 3251 53,8 1,7 48 83".
    match = ROW.match(re.sub(rf"^\d{{1,3}}\s+(?=[{_LETTERS}])", "", line.strip()))
    if match is None:
        return None
    raw_variation = match["remainder"].strip()
    expected, observed = parse_variation(raw_variation)
    return BulletinRow(
        territorial_entity=match["entity"].strip(),
        total_cases=parse_integer(match["cases"]),
        warning_signs_pct=parse_decimal(match["warning"]),
        severe_pct=parse_decimal(match["severe"]),
        raw_variation=raw_variation,
        expected_cases=expected,
        observed_cases=observed,
    )


def _find_page(pdf: Any) -> tuple[int, Any, dict[str, Any]]:
    for index, page in enumerate(pdf.pages):
        results = page.search(TABLE_TITLE)
        if results:
            return index, page, results[0]
    raise TableNotFoundError(
        "Could not find the title 'Casos notificados de dengue por entidad territorial'."
    )


def crop_table_half(page: Any, title: dict[str, Any]) -> Any:
    """Keep the page column containing the table.

    Use within_bbox to exclude characters touching the boundary. crop would keep
    letters from the neighboring column, breaking rows such as
    "Putumayo 318 24,8 1,3 48 66 e".
    """
    half = page.width / 2
    x0, x1 = (0, half) if title["x0"] < half else (half, page.width)
    return page.within_bbox((x0, title["top"] - 2, x1, page.height))


def _word_lines(words: list[dict[str, Any]], tolerance: float = 3.0) -> list[list[dict[str, Any]]]:
    lines: list[list[dict[str, Any]]] = []
    for word in sorted(words, key=lambda w: (round(w["top"], 1), w["x0"])):
        if lines and abs(word["top"] - lines[-1][0]["top"]) <= tolerance:
            lines[-1].append(word)
        else:
            lines.append([word])
    return lines


def _numeric_words(line: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        word
        for word in line
        if re.fullmatch(r"\d{1,3}(?:[.,]\d+)?", word["text"].strip())
        or re.fullmatch(r"\d+", word["text"].strip())
    ]


def _merge_by_gap(words: list[dict[str, Any]], max_gap: float = 12.0) -> list[list[dict[str, Any]]]:
    groups: list[list[dict[str, Any]]] = []
    for word in sorted(words, key=lambda w: w["x0"]):
        if groups and word["x0"] - groups[-1][-1]["x1"] <= max_gap:
            groups[-1].append(word)
        else:
            groups.append([word])
    return groups


def _join_number(words: list[dict[str, Any]]) -> str:
    text = "".join(word["text"].strip() for word in words)
    return text.replace(" ", "")


def _row_from_words(line: list[dict[str, Any]], anchors: list[float]) -> BulletinRow | None:
    numeric = [word for word in _numeric_words(line) if word["x1"] >= min(anchors) - 30]
    if not numeric:
        return None
    numeric_ids = {id(word) for word in _numeric_words(line)}
    entity_words = [
        word for word in line if word["x1"] < min(anchors) - 15 and id(word) not in numeric_ids
    ]
    if not entity_words:
        return None
    columns: list[list[dict[str, Any]]] = [[] for _ in anchors]
    for word in numeric:
        index = min(range(len(anchors)), key=lambda i: abs(word["x0"] - anchors[i]))
        columns[index].append(word)
    if any(not column for column in columns):
        return None
    values = [_join_number(column) for column in columns]
    try:
        total_cases = parse_integer(values[0])
        warning = parse_decimal(values[1])
        severe = parse_decimal(values[2])
        expected = parse_integer(values[3]) if values[3] else None
        observed = parse_integer(values[4]) if values[4] else None
    except (ValueError, TypeError):
        return None
    raw_expected = " ".join(w["text"] for w in columns[3])
    raw_observed = " ".join(w["text"] for w in columns[4])
    return BulletinRow(
        territorial_entity=" ".join(w["text"] for w in sorted(entity_words, key=lambda w: w["x0"])),
        total_cases=total_cases,
        warning_signs_pct=warning,
        severe_pct=severe,
        raw_variation=f"{raw_expected} {raw_observed}".strip(),
        expected_cases=expected,
        observed_cases=observed,
    )


def _parse_words(words: list[dict[str, Any]]) -> list[BulletinRow]:
    lines = _word_lines(words)
    total_line = next(
        (line for line in lines if line[0]["text"].strip().lower() in {"total", "colombia"}),
        None,
    )
    if total_line is None:
        return []
    anchors = [
        sum(w["x0"] for w in group) / len(group)
        for group in _merge_by_gap(_numeric_words(total_line))
    ]
    if len(anchors) != 5:
        return []
    rows: list[BulletinRow] = []
    for line in lines:
        row = _row_from_words(line, anchors)
        if row is None:
            continue
        rows.append(row)
        if row.is_total:
            break
    return rows


def _rows_add_up(rows: list[BulletinRow]) -> bool:
    """True when the entity rows add up to the table's own total row."""
    total = next((row.total_cases for row in rows if row.is_total), None)
    return total is not None and total == sum(r.total_cases for r in rows if not r.is_total)


def _parse_text(text: str) -> list[BulletinRow]:
    """Parse the table line by line, joining a wrapped entity name with its numbers."""
    rows: list[BulletinRow] = []
    pending_label = ""
    for line in text.splitlines():
        row = parse_row(line)
        if row is None and pending_label and line.strip()[:1].isdigit():
            # A long name can wrap above its numbers ("Archipiélago de San Andrés y" /
            # "7 14,3 0,0 0 7" / "Providencia"): join the label with the numbers.
            row = parse_row(f"{pending_label} {line}")
        if row is None:
            stripped = line.strip()
            pending_label = stripped if stripped[:1].isalpha() else ""
            continue
        pending_label = ""
        rows.append(row)
        if row.is_total:
            break
    return rows


def extract_dengue_table(pdf_path: Path | str) -> BulletinTable:
    """Extract dengue cases by territorial entity from one bulletin."""
    path = Path(pdf_path)
    with pdfplumber.open(path) as pdf:
        index, page, title = _find_page(pdf)
        cropped = crop_table_half(page, title)
        text = cropped.extract_text() or ""
        words = cropped.extract_words()

    week_year = BULLETIN_WEEK.search(text)
    if week_year is None:
        raise TableNotFoundError(f"Could not find the epidemiological week in {path.name}.")

    rows: list[BulletinRow] = _parse_words(words)
    if not _rows_add_up(rows):
        # The word-position parser can miss a row whose name wraps over several lines
        # (2026 week 12: "Archipiélago de San Andrés y" / "7 14,3 0,0 0 7" / "Providencia").
        # Try the text parser and keep whichever result adds up to its own total row.
        text_rows = _parse_text(text)
        if _rows_add_up(text_rows) or not any(row.is_total for row in rows):
            rows = text_rows

    if not rows:
        raise TableNotFoundError(f"Found the title but no rows in {path.name}.")

    return BulletinTable(
        filename=path.name,
        page=index + 1,
        year=int(week_year.group(2)),
        week=int(week_year.group(1)),
        rows=tuple(rows),
    )


def extract_bulletins_with_report(
    paths: list[Path],
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Extract valid bulletins and return an audit of every PDF, including failures."""
    if not paths:
        raise FileNotFoundError("No bulletin PDFs to process.")
    frames: list[pl.DataFrame] = []
    audit: list[dict[str, Any]] = []
    for path in sorted(paths):
        try:
            table = extract_dengue_table(path)
        except (TableNotFoundError, OSError, ValueError) as error:
            audit.append(
                {
                    "filename": path.name,
                    "page": None,
                    "bulletin_year": None,
                    "bulletin_week": None,
                    "reported_total": None,
                    "entity_sum": None,
                    "totals_match": False,
                    "error": str(error),
                }
            )
            continue
        frames.append(table.to_dataframe())
        audit.append(
            {
                "filename": table.filename,
                "page": table.page,
                "bulletin_year": table.year,
                "bulletin_week": table.week,
                "reported_total": table.reported_total,
                "entity_sum": table.entity_sum,
                "totals_match": table.totals_match(),
                "error": None,
            }
        )
    if not frames:
        raise TableNotFoundError("No valid bulletin PDFs could be extracted.")
    return pl.concat(frames), pl.DataFrame(audit)


def extract_bulletins(paths: list[Path]) -> pl.DataFrame:
    """Extract and concatenate several bulletins into one long-form DataFrame."""
    data, _ = extract_bulletins_with_report(paths)
    return data
