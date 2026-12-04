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


def features(filename, code_field, tolerance):
    path = GEOGRAPHY / filename
    for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
        rings = sorted(outer_rings(feature["geometry"]), key=area, reverse=True)
        biggest = area(rings[0])
        rings = [r for r in rings if area(r) > biggest * 0.02]
        point = inner_point(rings[0])
        rings = [simplify(r, tolerance) for r in rings]
        yield feature["properties"][code_field], point, rings


def inset(point):
    """Draw San Andrés as an enlarged inset near the Caribbean coast."""
    return (-78.6 + (point[0] + 81.72) * 4, 11.2 + (point[1] - 12.55) * 4)


def rounded(rings):
    return [[[round(x, 3), round(y, 3)] for x, y in r] for r in rings]


def main():
    with (GEOGRAPHY / "divipola_nacional.csv").open(encoding="utf-8") as handle:
        catalog = list(csv.DictReader(handle))
    departments = {row["cod_dpto"]: row["dpto"] for row in catalog}
    towns = {row["cod_mpio"]: row["nom_mpio"] for row in catalog}

    result = {}
    for code, point, rings in features("mgn2025_departamentos.geojson", "DPTO_CCDGO", 0.012):
        name = display_name(code, departments[code])
        result[code] = {"c": code, "n": name, "p": point, "r": rings, "m": []}
    for code, point, rings in features("mgn2025_municipios.geojson", "MPIO_CDPMP", 0.004):
        town = {"c": code, "n": display_name(code, towns[code]), "p": point, "r": rings}
        result[code[:2]]["m"].append(town)
    result = list(result.values())
    for department in result:
        if department["c"] == "88":
            department["r"] = [[inset(p) for p in r] for r in department["r"]]
            department["p"] = inset(department["p"])
            for town in department["m"]:
                town["r"] = [[inset(p) for p in r] for r in town["r"]]
                town["p"] = inset(town["p"])
        for item in [department, *department["m"]]:
            item["r"] = rounded(item["r"])
            item["p"] = [round(item["p"][0], 3), round(item["p"][1], 3)]
    target = Path(__file__).with_name("geo.js")
    payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    target.write_text(f"window.GEO={payload};\n", encoding="utf-8")
    count = sum(len(d["m"]) for d in result)
    print(f"{len(result)} departments, {count} municipalities")


if __name__ == "__main__":
    main()
