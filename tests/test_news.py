"""Headline parsing and assignment to places; no network."""

from datetime import date

from dengue_pipeline import news

FEED = b"""<rss><channel>
<item><title>Brote de dengue en Cali - El Pais</title><link>https://example.org/a</link>
<pubDate>Tue, 10 Nov 2026 08:00:00 GMT</pubDate><source>El Pais</source></item>
<item><title>Partido en Cali - El Pais</title><link>https://example.org/b</link>
<pubDate>Tue, 10 Nov 2026 08:00:00 GMT</pubDate><source>El Pais</source></item>
<item><title>Dengue sin enlace seguro</title><link>javascript:alert(1)</link>
<pubDate>Tue, 10 Nov 2026 08:00:00 GMT</pubDate></item>
</channel></rss>"""


def item(title: str) -> news.Item:
    return news.Item(title, "medio", date(2026, 11, 1), f"https://example.org/{title}")


def test_parse_keeps_only_relevant_titles_with_safe_links() -> None:
    assert news.parse_feed(FEED) == [
        news.Item("Brote de dengue en Cali", "El Pais", date(2026, 11, 10), "https://example.org/a")
    ]
    assert news.as_rows(news.parse_feed(FEED))[0]["a"] is True


def test_climate_is_the_phenomenon_not_a_child() -> None:
    assert news.is_climate("El fenómeno del Niño se intensifica en Colombia")
    assert news.is_climate("Inundaciones dejan familias afectadas en Sucre")
    assert not news.is_climate("El niño que sorprendió a todos")
    assert not news.is_climate("Lluvias disparan el dengue")  # counted as dengue news


def test_assign_avoids_ambiguous_town_names() -> None:
    departments = {"76": "Valle del Cauca", "41": "Huila", "05": "Antioquia"}
    towns = {
        "76001": ("Cali", "76"),
        "41206": ("Colombia", "41"),
        "76100": ("Bolívar", "76"),
        "05101": ("Bolívar", "05"),
    }
    items = [
        item("Dengue en Cali"),
        item("Dengue en Colombia"),
        item("Dengue en Bolívar, Antioquia"),
    ]

    by_department, by_town = news.assign(items, departments, towns)

    assert sorted(by_town) == ["05101", "76001"]
    assert sorted(by_department) == ["05"]
