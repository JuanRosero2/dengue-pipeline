from pathlib import Path

import pytest

from dengue_pipeline import lag_analysis
from dengue_pipeline.config import Paths


def test_require_real_data_accepts_ins(tmp_path: Path) -> None:
    paths = Paths.from_root(tmp_path, scope="national")
    paths.sivigila.mkdir(parents=True)
    paths.sivigila_origin.write_text("INS\n", encoding="utf-8")
    lag_analysis.require_real_data(paths)


def test_require_real_data_rejects_synthetic(tmp_path: Path) -> None:
    paths = Paths.from_root(tmp_path, scope="national")
    paths.sivigila.mkdir(parents=True)
    paths.sivigila_origin.write_text("SINTETICO\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="needs real INS"):
        lag_analysis.require_real_data(paths)
