"""Recent dengue and climate headlines per place, for the web page.

Reads the public Google News RSS search and keeps only headline, outlet, date and link.
Headlines are context for people: they never change a forecast.
"""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, NamedTuple

from dengue_pipeline.config import Paths
from dengue_pipeline.text import normalize_name

FEED = "https://news.google.com/rss/search?hl=es-419&gl=CO&ceid=CO:es-419&q="
WINDOW_DAYS = 90
PAUSE_SECONDS = 0.5
PER_PLACE = 6
TOP_TOWNS = 120
ALERT = re.compile(
    r"\b(brotes?|alertas?|aumentos?|aumentan?|incrementos?|emergencia|disparan?|calamidad|"
    r"muertes?|muertos)\b"
)
# Weather that can favour the mosquito. "El Niño" only as the phenomenon, never as a child.
CLIMATE = re.compile(
    r"\b(fenomeno (de |del )?(el |la )?nin[oa]|super nino|lluvias?|inundacion(es)?|"
    r"ola invernal|temporada invernal|sequia|ola de calor|altas temperaturas|"
    r"racionamiento de agua)\b"
)
# Social network posts are not news outlets, and arrive as whole paragraphs.
SOCIAL = {"facebook", "facebook.com", "instagram", "tiktok", "youtube", "x.com"}
MAX_TITLE = 200
COLOMBIAN = re.compile(r"\b(colombia|colombiano|colombiana|ideam)\b")
# Town names that are also everyday words in headlines: matching them would mislead.
# Headlines about other countries, or where "dengue" is not the disease.
OFF_TOPIC = re.compile(
    r"\b(argentina|peru|piura|mexico|bolivia|ecuador|paraguay|venezuela|espana|brasil|honduras|"
    r"guatemala|nicaragua|panama|cuba|dominicana|baja california|comunidad de madrid|"
    r"cancha el dengue)\b"
)
# Town names that are also everyday words, surnames or famous places abroad: they only count
# when the title also names their department.
AMBIGUOUS = {
    "argelia",
    "buenos aires",
    "california",
    "colombia",
    "florida",
    "giraldo",
    "la esperanza",
    "la paz",
    "la pena",
    "la union",
    "la victoria",
    "madrid",
    "palmar",
    "paramo",
    "trujillo",
}


class Item(NamedTuple):
    title: str
    outlet: str
    day: date
    link: str


def words(text: str) -> str:
    """Lower case, no accents or punctuation, padded so whole names can be searched.

    >>> words("¡Alerta en Cali!")
    ' alerta en cali '
    """
    plain = normalize_name(text) or ""
    return f" {' '.join(re.findall(r'[a-z0-9]+', plain.lower()))} "


def is_dengue(title: str) -> bool:
    return "dengue" in words(title)


def is_climate(title: str) -> bool:
    """Weather news that does not already talk about dengue.

    >>> is_climate("Fenómeno de El Niño se fortalece"), is_climate("El niño que ganó el premio")
    (True, False)
    """
    return not is_dengue(title) and bool(CLIMATE.search(words(title)))


def parse_feed(xml: bytes) -> list[Item]:
    items = []
    for node in ET.fromstring(xml).iter("item"):
        title, link = node.findtext("title") or "", node.findtext("link") or ""
        published = node.findtext("pubDate")
        outlet = node.findtext("source") or ""
        if not published or not link.startswith("https://"):
            continue
        title = title.removesuffix(f" - {outlet}").strip()
        if outlet.lower() in SOCIAL or len(title) > MAX_TITLE:
            continue
        if not (is_dengue(title) or is_climate(title)) or OFF_TOPIC.search(words(title)):
            continue
        items.append(Item(title, outlet, parsedate_to_datetime(published).date(), link))
    return items


def mentions(title: str, name: str) -> bool:
    """Whole-name match.

    >>> mentions("Dengue en Santiago de Cali", "Cali"), mentions("Dengue en Caldas", "Cali")
    (True, False)
    """
    return words(name) in words(title)


def assign(
    items: Iterable[Item], departments: dict[str, str], towns: dict[str, tuple[str, str]]
) -> tuple[dict[str, list[Item]], dict[str, list[Item]]]:
    """Group headlines by the places their title names.

    ``departments`` maps code to name and ``towns`` maps code to (name, department code).
    A town whose name is shared or ambiguous only counts when the title also names its
    department. A town named like a department only counts for the department.
    """
    unique = {item.link: item for item in items}
    ordered = sorted(unique.values(), key=lambda item: item.day, reverse=True)
    department_keys = {words(name): code for code, name in departments.items()}
    town_keys: dict[str, list[str]] = {}
    for code, (name, _) in towns.items():
        town_keys.setdefault(words(name), []).append(code)
    # Longest names first, so "Norte de Santander" is not also read as "Santander".
    keys = sorted(department_keys.keys() | town_keys.keys(), key=len, reverse=True)
    by_department: dict[str, list[Item]] = {}
    by_town: dict[str, list[Item]] = {}
    for item in ordered:
        remaining = words(item.title)
        named = []
        for key in keys:
            if key in remaining:
                named.append(key)
                remaining = remaining.replace(key, " | ")
        found = {department_keys[key] for key in named if key in department_keys}
        for code in sorted(found):
            by_department.setdefault(code, []).append(item)
        for key in named:
            if key in department_keys:
                continue
            codes = town_keys[key]
            if len(codes) > 1 or key.strip() in AMBIGUOUS:
                codes = [code for code in codes if towns[code][1] in found]
            if len(codes) == 1:
                by_town.setdefault(codes[0], []).append(item)
    return by_department, by_town


def fetch(query: str) -> list[Item]:
    url = FEED + urllib.parse.quote(f"{query} when:{WINDOW_DAYS}d")
    request = urllib.request.Request(url, headers={"User-Agent": "dengue-pipeline"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return parse_feed(response.read())


def places(geo: Path) -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    """Department and municipality names as the map shows them."""
    text = geo.read_text(encoding="utf-8")
    data = json.loads(text[text.index("[") : text.rindex("]") + 1])
    departments: dict[str, str] = {}
    towns: dict[str, tuple[str, str]] = {}
    for department in data:
        code = department["m"][0]["c"][:2]
        departments[code] = department["n"]
        for town in department["m"]:
            towns[town["c"]] = (town["n"], code)
    return departments, towns


def busiest(data_js: Path, count: int) -> list[str]:
    """Municipality codes with the most expected cases."""
    text = data_js.read_text(encoding="utf-8")
    data = json.loads(text[text.index("{") : text.rindex("}") + 1])
    towns = data["towns"]
    return sorted(towns, key=lambda code: -towns[code]["next"][0])[:count]


def as_rows(items: Sequence[Item]) -> list[dict[str, Any]]:
    return [
        {
            "t": item.title,
            "o": item.outlet,
            "d": item.day.isoformat(),
            "u": item.link,
            "a": bool(ALERT.search(words(item.title))),
        }
        # alerts first, then the newest
        for item in sorted(
            items, key=lambda i: (bool(ALERT.search(words(i.title))), i.day), reverse=True
        )[:PER_PLACE]
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    demo = Paths.from_root().root / "web" / "demo"
    parser.add_argument("--out", type=Path, default=demo / "news.js")
    parser.add_argument("--towns", type=int, default=TOP_TOWNS)
    args = parser.parse_args(argv)

    departments, towns = places(demo / "geo.js")
    queries = ["dengue Colombia"]
    queries += [f'dengue "{name}"' for name in departments.values()]
    climate_queries = ["fenómeno del Niño Colombia", "IDEAM lluvias OR sequía OR calor Colombia"]
    climate_queries += [
        f'lluvias OR inundaciones OR sequía "{name}" Colombia' for name in departments.values()
    ]
    queries += climate_queries
    queries += [
        f'dengue "{towns[code][0]}" {departments[towns[code][1]]}'
        for code in busiest(demo / "data.js", args.towns)
        if code in towns
    ]
    found: list[Item] = []
    national: list[Item] = []
    country_climate: list[Item] = []
    failed = 0
    for index, query in enumerate(queries):
        try:
            items = fetch(query)
        except (OSError, ET.ParseError):
            failed += 1
            continue
        found += items
        if index == 0:
            national = [item for item in items if is_dengue(item.title)]
        if query in climate_queries[:2]:
            country_climate += [
                item
                for item in items
                if is_climate(item.title) and COLOMBIAN.search(words(item.title))
            ]
        time.sleep(PAUSE_SECONDS)
    if not national:
        print("No se pudo descargar la consulta nacional; se conserva el archivo anterior.")
        return 1
    by_department, by_town = assign(
        [item for item in found if is_dengue(item.title)], departments, towns
    )
    weather, _ = assign([item for item in found if is_climate(item.title)], departments, {})
    country_rows = as_rows(list({item.link: item for item in country_climate}.values()))
    output = {
        "updated": datetime.now().date().isoformat(),
        "days": WINDOW_DAYS,
        "national": as_rows(national),
        "departments": {code: as_rows(items) for code, items in sorted(by_department.items())},
        "towns": {code: as_rows(items) for code, items in sorted(by_town.items())},
        "climate": {
            "national": country_rows,
            "departments": {code: as_rows(items) for code, items in sorted(weather.items())},
        },
    }
    body = json.dumps(output, ensure_ascii=False, separators=(",", ":"))
    args.out.write_text(f"window.NEWS={body};\n", encoding="utf-8")
    print(
        f"{len(queries)} consultas ({failed} fallidas): {len(by_department)} departamentos y "
        f"{len(by_town)} municipios con noticias de dengue; clima: {len(weather)} departamentos "
        f"y {len(country_rows)} nacionales. Archivo: {args.out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
