"""The demo map covers exactly the municipalities of the official DANE catalog."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_demo_map_matches_divipola() -> None:
    text = (ROOT / "web" / "demo" / "geo.js").read_text(encoding="utf-8")
    departments = json.loads(text.removeprefix("window.GEO=").rstrip().removesuffix(";"))
    catalog = ROOT / "data" / "reference" / "geografia" / "divipola_nacional.csv"
    with catalog.open(encoding="utf-8") as handle:
        expected = {row["cod_mpio"] for row in csv.DictReader(handle)}

    codes = [town["c"] for department in departments for town in department["m"]]

    assert len(departments) == 33
    assert sorted(codes) == sorted(expected)
    assert all(t["c"].startswith(d["c"]) and t["r"] for d in departments for t in d["m"])
