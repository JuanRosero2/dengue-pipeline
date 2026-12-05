"""Build ``geo.js`` for the map demo from the official DANE geography of the repository.

Source: DANE MGN 2025 boundaries and DIVIPOLA names in ``data/reference/geografia/``
(see ``manifiesto.json``). Every department and municipality keeps its DANE code.
Usage: python web/demo/prepare_geo.py
"""

import csv
import json
from pathlib import Path

GEOGRAPHY = Path(__file__).resolve().parents[2] / "data" / "reference" / "geografia"
#: Shorter names than the official ones, by DANE code.
SHORT_NAMES = {
    "11": "Bogotá D.C.",
    "11001": "Bogotá D.C.",
    "88": "San Andrés y Providencia",
    "76001": "Cali",
}
CONNECTORS = {"de", "del", "la", "las", "los", "y", "el"}


def display_name(code: str, official: str) -> str:
    if code in SHORT_NAMES:
        return SHORT_NAMES[code]
    words = official.lower().split()
    return " ".join(
        w if i and w in CONNECTORS else w[:1].upper() + w[1:] for i, w in enumerate(words)
    )


def simplify(points, tolerance):
    """Douglas-Peucker without recursion."""
    keep = {0, len(points) - 1}
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (ax, ay), (bx, by) = points[first], points[last]
        dx, dy = bx - ax, by - ay
        length = (dx * dx + dy * dy) ** 0.5
        best, index = 0.0, None
        for i in range(first + 1, last):
            px, py = points[i]
            if length:
                distance = abs(dy * (px - ax) - dx * (py - ay)) / length
            else:
                distance = ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
            if distance > best:
                best, index = distance, i
        if index is not None and best > tolerance:
            keep.add(index)
            stack += [(first, index), (index, last)]
    return [points[i] for i in sorted(keep)]


def area(ring):
    pairs = zip(ring, ring[1:] + ring[:1], strict=True)
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in pairs)) / 2


def outer_rings(geometry):
    polygons = geometry["coordinates"]
    if geometry["type"] == "Polygon":
        polygons = [polygons]
    return [[(x, y) for x, y, *_ in polygon[0]] for polygon in polygons]


def inner_point(ring):
    """A point inside the ring: middle of the widest horizontal span."""
    ys = [p[1] for p in ring]
    y = (min(ys) + max(ys)) / 2
    xs = sorted(
        (x2 - x1) * (y - y1) / (y2 - y1) + x1
        for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True)
        if (y1 > y) != (y2 > y)
    )
    if len(xs) < 2:
        return ring[0]
    left, right = max(zip(xs[::2], xs[1::2], strict=False), key=lambda s: s[1] - s[0])
    return ((left + right) / 2, y)


def ring_contains(ring, point):
    """Ray casting: whether the point is inside the ring."""
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def national_outline(polygons, min_area=1e-4):
    """Outer border of the country: the edges that belong to a single department.

    ``polygons`` are the departments' outer rings. Gaps between departments and
    islets under ``min_area`` square degrees (about 1 km²) are dropped.
    """
    edges = {}
    for ring in polygons:
        for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
            if a != b:
                key = frozenset((a, b))
                edges[key] = edges.get(key, 0) + 1
    links = {}
    for key, uses in edges.items():
        if uses == 1:
            a, b = tuple(key)
            links.setdefault(a, []).append(b)
            links.setdefault(b, []).append(a)
    rings = []
    while links:
        start = next(iter(links))
        ring, here = [start], start
        while links.get(here):
            following = links[here].pop()
            links[following].remove(here)
            for point in (here, following):
                if not links.get(point):
                    links.pop(point, None)
            here = following
            if here == start:
                break
            ring.append(here)
        if len(ring) > 3 and area(ring) >= min_area:
            rings.append(ring)
    kept = []
    for ring in sorted(rings, key=area, reverse=True):
        if not any(ring_contains(outer, inner_point(ring)) for outer in kept):
            kept.append(ring)
    return kept


def write_outline():
    path = GEOGRAPHY / "mgn2025_departamentos.geojson"
    polygons = [
        ring
        for feature in json.loads(path.read_text(encoding="utf-8"))["features"]
        for ring in outer_rings(feature["geometry"])
    ]
    rings = rounded(national_outline(polygons), 4)
    payload = json.dumps(rings, separators=(",", ":"))
    target = Path(__file__).with_name("outline.js")
    target.write_text(f"window.OUTLINE={payload};\n", encoding="utf-8")
    print(f"outline: {len(rings)} rings, {sum(len(r) for r in rings)} points")


def features(filename, code_field, tolerance):
    path = GEOGRAPHY / filename
    for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
        rings = sorted(outer_rings(feature["geometry"]), key=area, reverse=True)
        biggest = area(rings[0])
        rings = [r for r in rings if area(r) > biggest * 0.02]
        point = inner_point(rings[0])
        rings = [simplify(r, tolerance) for r in rings]
        yield feature["properties"][code_field], point, rings


def rounded(rings, digits):
    return [[[round(x, digits), round(y, digits)] for x, y in r] for r in rings]


def main():
    with (GEOGRAPHY / "divipola_nacional.csv").open(encoding="utf-8") as handle:
        catalog = list(csv.DictReader(handle))
    departments = {row["cod_dpto"]: row["dpto"] for row in catalog}
    towns = {row["cod_mpio"]: row["nom_mpio"] for row in catalog}

    result = {}
    for code, point, rings in features("mgn2025_departamentos.geojson", "DPTO_CCDGO", 0.012):
        name = display_name(code, departments[code])
        result[code] = {"c": code, "n": name, "p": point, "r": rings, "m": []}
    # Municipal outlines are drawn over street tiles: about 170 m of simplification.
    for code, point, rings in features("mgn2025_municipios.geojson", "MPIO_CDPMP", 0.0015):
        town = {"c": code, "n": display_name(code, towns[code]), "p": point, "r": rings}
        result[code[:2]]["m"].append(town)
    result = list(result.values())
    # Every territory stays in its real position (San Andrés included): the map has a
    # real basemap underneath, so an enlarged inset would sit on top of the wrong place.
    for department in result:
        department["r"] = rounded(department["r"], 3)
        department["p"] = [round(department["p"][0], 4), round(department["p"][1], 4)]
        for town in department["m"]:
            town["r"] = rounded(town["r"], 4)
            town["p"] = [round(town["p"][0], 4), round(town["p"][1], 4)]
    target = Path(__file__).with_name("geo.js")
    payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    target.write_text(f"window.GEO={payload};\n", encoding="utf-8")
    count = sum(len(d["m"]) for d in result)
    print(f"{len(result)} departments, {count} municipalities")
    write_outline()


if __name__ == "__main__":
    main()
