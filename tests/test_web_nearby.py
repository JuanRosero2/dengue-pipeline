"""Nearby clinics (web/demo/nearby.js) and the country outline (web/demo/prepare_geo.py)."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1] / "web" / "demo"


def _find(origin: dict[str, object], sites: list[dict[str, object]]) -> dict[str, object]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("needs Node.js")
    code = (
        f"const N=require({json.dumps(str(DEMO / 'nearby.js'))});"
        f"const r=N.find({json.dumps(origin)},{json.dumps(sites)},20);"
        "process.stdout.write(JSON.stringify({near:r.near.map(x=>x.site.id),"
        "fallback:r.fallback,same:r.sameTown.map(s=>s.id),"
        "estimated:r.estimated.map(x=>x.site.id)}))"
    )
    result = subprocess.run([node, "-e", code], capture_output=True, text=True, check=True)
    parsed: dict[str, object] = json.loads(result.stdout)
    return parsed


def _site(code: str, lon: float, **extra: object) -> dict[str, object]:
    return {"id": code, "town": code, "p": [lon, 4.0], "beds": 10, **extra}


def test_lists_sites_inside_the_radius_closest_first() -> None:
    origin = _site("a", -76.0)
    sites = [origin, _site("far", -75.0), _site("c", -75.9), _site("b", -75.95)]
    sites.append(_site("never", -75.99, unused=True))
    assert _find(origin, sites) == {
        "near": ["b", "c"],
        "fallback": False,
        "same": [],
        "estimated": [],
    }


def test_shows_only_the_closest_when_none_is_inside_the_radius() -> None:
    origin = _site("a", -76.0)
    sites = [_site("b", -74.0), _site("c", -75.0)]
    assert _find(origin, sites) == {"near": ["c"], "fallback": True, "same": [], "estimated": []}


def test_does_not_measure_inside_a_town_without_exact_location() -> None:
    origin = _site("a", -76.0)
    twin = _site("b", -76.0, town="a", approx=True)
    assert _find(origin, [twin]) == {"near": [], "fallback": False, "same": ["b"], "estimated": []}


def test_keeps_sites_without_registered_patients_apart() -> None:
    origin = _site("a", -76.0)
    sites = [_site("guess", -75.99, registered=False), _site("far", -74.0)]
    sites.append(_site("away", -73.0, registered=False))
    assert _find(origin, sites) == {
        "near": ["far"],
        "fallback": True,
        "same": [],
        "estimated": ["guess"],
    }


def test_outline_drops_the_shared_border() -> None:
    spec = importlib.util.spec_from_file_location("prepare_geo", DEMO / "prepare_geo.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    left = [(0, 0), (1, 0), (1, 1), (0, 1)]
    right = [(1, 0), (2, 0), (2, 1), (1, 1)]
    rings = module.national_outline([left, right])
    assert len(rings) == 1
    assert set(rings[0]) == {(0, 0), (1, 0), (2, 0), (2, 1), (1, 1), (0, 1)}
