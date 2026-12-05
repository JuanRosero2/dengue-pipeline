"""UX/UI rules of the web page (docs/guia_interfaz.md), so a new block cannot break them.

Two kinds of check:

* static, always run: patterns in ``web/demo/index.html`` that must not come back (blocks
  added outside ``Panel``, collapsible panels, a map that captures the page scroll);
* in headless Chrome (``tests/web/layout_check.html``), skipped when no Chrome or Chromium
  is installed: no horizontal overflow at 360-1440 px, full rows of tiles, every block
  added through ``Panel``, a department equal to the sum of its municipalities, four
  reports, cooperative map gestures and no JavaScript errors.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "web" / "demo" / "index.html"
CHECKER = ROOT / "tests" / "web" / "layout_check.html"


def _script() -> str:
    text = PAGE.read_text(encoding="utf-8")
    return text[text.index('<script>\n"use strict";') :]


def test_panel_blocks_only_go_through_the_panel_api() -> None:
    script = _script()
    assert "side.appendChild(" not in script, "add details blocks with Panel.title/tile/wide"
    assert not re.search(r"\$\(\"side\"\)\.(innerHTML|append)", script.split("const Panel")[1])


def test_no_collapsible_panels_outside_the_report_assistant() -> None:
    text = PAGE.read_text(encoding="utf-8")
    details = re.findall(r"<details[^>]*>", text) + re.findall(r'createElement\("details"\)', text)
    assert all("menu" in tag for tag in details), f"collapsible panels found: {details}"


def test_map_never_captures_the_page_scroll() -> None:
    text = PAGE.read_text(encoding="utf-8")
    assert "touch-action:none" not in text.replace(" ", "")
    wheel = text[text.index('mapBox.addEventListener("wheel"') :][:300]
    assert "e.ctrlKey || e.metaKey" in wheel, "plain wheel must scroll the page"
    assert "scrollWheelZoom:false" in text, "Leaflet's own wheel zoom would capture the scroll"


def test_nearby_overlay_is_clean_and_enabled() -> None:
    """Nearby clinics: only exact pins, no lines/permanent labels, no fake town-centre points."""
    script = _script()
    assert "const SHOW_NEARBY = true;" in script
    start = script.index("function nearPoint(")
    end = script.index("function nearbyCard(")
    block = script[start:end]
    for banned in ("polyline", "permanent:true", "circleMarker", "dashArray", "kmtag"):
        assert banned not in block, f"the nearby overlay must not use {banned}"
    assert "if (!h.exact) return" in block, "approximate sites must not be drawn"


def test_layout_values_come_from_the_tokens() -> None:
    text = PAGE.read_text(encoding="utf-8")
    for token in ("--gap", "--radius", "--pad", "--tile-min", "--page"):
        assert f"{token}:" in text, f"missing layout token {token}"
    card = re.search(r"\.card\{[^}]*\}", text)
    assert card is not None
    assert "var(--radius)" in card.group(0)
    assert "var(--pad)" in card.group(0)


def _chrome() -> str | None:
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    for candidate in (
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files"))
        / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)"))
        / "Microsoft/Edge/Application/msedge.exe",
    ):
        if candidate.is_file():
            return str(candidate)
    return None


@pytest.mark.slow
def test_layout_rules_hold_at_every_width(tmp_path: Path) -> None:
    chrome = _chrome()
    if chrome is None:
        pytest.skip("needs Chrome or Chromium for the headless layout check")
    result = subprocess.run(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--allow-file-access-from-files",
            f"--user-data-dir={tmp_path}",
            "--window-size=1500,1000",
            "--virtual-time-budget=30000",
            "--dump-dom",
            CHECKER.as_uri(),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        check=False,
    )
    # The last match is the result; the checker's own comments mention the tag too.
    found = re.findall(r'<pre id="OUT">(\{.*?\})</pre>', result.stdout, re.S)
    assert found, f"the checker did not finish: {result.stderr[-500:]}"
    report = json.loads(html.unescape(found[-1]))
    assert sorted(report["widths"], key=int) == ["360", "390", "768", "1024", "1440"]
    assert report["failures"] == [], "\n".join(report["failures"])
