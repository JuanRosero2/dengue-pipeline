"""Current-year INS bulletin totals for the web page (``web/demo/bulletin.js``).

Bulletin figures are cumulative, preliminary and by department or district. They are shown
next to the forecasts, never mixed into them.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

from dengue_pipeline.config import Paths


def summary(table: Path) -> dict[str, Any]:
    """Latest cumulative cases: country, departments (districts included) and districts."""
    source = table.as_posix().replace("'", "''")
    con = duckdb.connect()
    weeks = con.execute(
        f"SELECT DISTINCT file_week, cutoff_date, bulletin_year FROM '{source}' "
        "ORDER BY file_week DESC LIMIT 2"
    ).fetchall()
    week, cutoff, year = weeks[0]
    rows = con.execute(
        "SELECT entity_code, entity_type, cumulative_cases, cases_since_previous_cutoff "
        f"FROM '{source}' WHERE file_week = {int(week)} ORDER BY entity_type, entity_code"
    ).fetchall()
    country: dict[str, int | None] = {}
    departments: dict[str, dict[str, int | None]] = {}
    districts: dict[str, dict[str, int | None]] = {}
    for code, kind, cases, change in rows:
        entry = {"cases": cases, "change": change}
        if kind == "total":
            country = entry
        elif kind in ("departamento", "distrito"):
            if kind == "distrito":
                districts[code] = entry
            # department rows of the bulletin leave their districts out
            whole = departments.setdefault(code[:2], {"cases": 0, "change": 0})
            for key, value in entry.items():
                total = whole[key]
                whole[key] = None if total is None or value is None else total + value
    return {
        "year": year,
        "week": week,
        "cutoff": cutoff.isoformat(),
        "previousWeek": weeks[1][0] if len(weeks) > 1 else None,
        "country": country,
        "departments": departments,
        "districts": districts,
    }


def main() -> int:
    root = Paths.from_root().root
    data = summary(root / "data" / "gold" / "bulletin_2026_entities.parquet")
    out = root / "web" / "demo" / "bulletin.js"
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    out.write_text(f"window.BULLETIN={body};\n", encoding="utf-8")
    print(f"Boletín semana {data['week']} de {data['year']}: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
