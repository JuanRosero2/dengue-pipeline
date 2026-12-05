"""data.js hospital forecasts use the same municipality -> hospital split as the map."""

from __future__ import annotations

import polars as pl
import pytest

for module in ("numpy", "scipy", "sklearn", "lightgbm", "threadpoolctl"):
    pytest.importorskip(module, reason="needs the optional 'ml' extra")

from dengue_pipeline.report_data import expected_per_site  # noqa: E402


def test_hospitals_add_up_to_their_municipalities() -> None:
    towns = {
        "76001": {"next": [100.0, 120.0], "recent": 90.0},
        "76109": {"next": [10.0, 8.0], "recent": 12.0},
    }
    split = pl.DataFrame(
        {
            "municipality_code": ["76001", "76001", "76109", "76109", "99999"],
            "facility_id": ["A", "B", "A", "C", "A"],
            "weight": [0.75, 0.25, 0.5, 0.5, 1.0],  # 99999 has no forecast: ignored
        }
    )
    result = expected_per_site(towns, split)
    assert result["A"][0] == pytest.approx([80.0, 94.0])
    assert result["A"][1] == pytest.approx(73.5)
    assert result["B"][0] == pytest.approx([25.0, 30.0])
    total = [sum(ahead[i] for ahead, _ in result.values()) for i in range(2)]
    assert total == pytest.approx([110.0, 128.0])  # nobody lost, nobody counted twice
