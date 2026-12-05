"""NOAA ONI index: parsing, centre-month mapping and the committed download."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from dengue_pipeline.extract import enso

SAMPLE = """ SEAS  YR   TOTAL   ANOM
  DJF 2023  26.10   0.80
  JFM 2023  26.40   0.60
  NDJ 2023  27.20   1.90
  DJF 2024  27.90   2.00
"""


def test_parse_maps_each_season_to_its_centre_month() -> None:
    data = enso.parse_oni(SAMPLE)
    assert data.columns == list(enso.COLUMNS)
    assert data.height == 4
    rows = [(r["month_start"], r["oni_anom_c"]) for r in data.iter_rows(named=True)]
    assert rows == [
        (date(2023, 1, 1), 0.8),
        (date(2023, 2, 1), 0.6),
        (date(2023, 12, 1), 1.9),
        (date(2024, 1, 1), 2.0),
    ]


def test_parse_rejects_an_unknown_format() -> None:
    import pytest

    with pytest.raises(ValueError, match="ONI"):
        enso.parse_oni("SEAS YR TOTAL ANOM\nfoo bar baz qux\n")


def test_download_writes_csv_and_manifest(tmp_path: Path) -> None:
    destination = tmp_path / "oni.csv"
    manifest_path = tmp_path / "oni_manifiesto.json"
    manifest = enso.download_oni(destination, manifest_path, opener=lambda _u, _t: SAMPLE)
    assert destination.is_file()
    assert manifest["rows"] == 4
    assert manifest["start"] == "2023-01-01"
    assert manifest["end"] == "2024-01-01"
    assert json.loads(manifest_path.read_text(encoding="utf-8"))["sha256"] == manifest["sha256"]
