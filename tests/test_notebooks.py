"""Run workshop notebooks end to end without opening a browser.

Simulate a student solving TODOs one at a time and verify that checkpoints
pass at the intended step.
"""

from __future__ import annotations

import base64
import importlib.metadata
import importlib.util
import io
import platform
import re
import shutil
import sys
import urllib.request
from collections.abc import Sequence
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import polars as pl
import pypdfium2 as pdfium
import pytest
from marimo._ast.app import InternalApp

from dengue_pipeline.config import Paths

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import generate_sivigila_sample as sample  # noqa: E402
import generate_student_notebook as generator  # noqa: E402

pytestmark = pytest.mark.slow

CHECKPOINTS = ("numbers_ok", "checkpoint_1", "checkpoint_2", "checkpoint_3", "aggregation_ok")
GOLD = ROOT / "data" / "gold" / "weekly_dengue_signal.parquet"
REPO_URL_LINE = 'REPO_URL = "https://raw.githubusercontent.com/davidvanegas2/dengue-pipeline/main"'
OFFICIAL_DOWNLOAD = "Descargar tabla oro oficial"
DATE_EXPRESSION = """coalesce(
                    CAST(try_strptime(split_part(trim(fec_not), ' ', 1), ?) AS DATE),
                    try_cast(split_part(trim(fec_not), ' ', 1) AS DATE)
                ) AS notification_date,"""
TODO1_STUB = '    notification_date_format = "%Y-%m-%d"'

# Only these two edits are required; the remaining SQL is a runnable scaffold.
SOLUTIONS: dict[str, list[tuple[str, str]]] = {
    "todo1": [(TODO1_STUB, '    notification_date_format = "%d/%m/%Y"')],
    "todo2": [
        (
            "round(sum(mm), 2) AS mean_precipitation_mm,",
            "round(avg(mm), 2) AS mean_precipitation_mm,",
        )
    ],
}
TODOS = ("todo1", "todo2")


def run_app(
    path: Path, monkeypatch: pytest.MonkeyPatch, *, data_root: Path = ROOT
) -> tuple[Sequence[Any], dict[str, Any]]:
    """Run a marimo notebook as a script and return its cell outputs and global definitions."""
    monkeypatch.setenv("DENGUE_REPO_ROOT", str(data_root))
    spec = importlib.util.spec_from_file_location(f"nb_{path.stem}", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    outputs, definitions = module.app.run()
    return outputs, dict(definitions)


def run_notebook(
    path: Path, monkeypatch: pytest.MonkeyPatch, *, data_root: Path = ROOT
) -> dict[str, Any]:
    """Run a marimo notebook as a script and return its global definitions."""
    return run_app(path, monkeypatch, data_root=data_root)[1]


def html_outputs(outputs: Sequence[Any], marker: str) -> list[str]:
    """Return the rendered HTML of every cell output that contains ``marker``."""
    return [o.text for o in outputs if marker in getattr(o, "text", "")]


class FlowMarkup(HTMLParser):
    """Read the map's interactive nodes and lineage, independently of its layout."""

    def __init__(self, markup: str) -> None:
        super().__init__()
        self.nodes: list[dict[str, str | None]] = []
        self.dialogs: list[dict[str, str | None]] = []
        self.edges: list[tuple[str | None, str | None]] = []
        self.links: list[dict[str, str | None]] = []
        self.gold_sources: list[str | None] = []
        self.feed(markup)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "input" and attributes.get("type") == "button" and "data-table" in attributes:
            self.nodes.append(attributes)
        if "popover" in attributes:
            self.dialogs.append(attributes)
        if tag == "path" and "data-source" in attributes:
            self.edges.append((attributes["data-source"], attributes["data-target"]))
        if tag == "g" and attributes.get("class") == "dengue-link":
            self.links.append(attributes)
        if "data-gold-source" in attributes:
            self.gold_sources.append(attributes["data-gold-source"])


def flow_markup(definitions: dict[str, Any], focus: str | None = None) -> FlowMarkup:
    reports = definitions["get_flow"]()
    cards = {
        table: definitions["table_card"](table, reports.get(table), preview=True)
        for table in definitions["TABLE_GUIDE"]
    }
    return FlowMarkup(definitions["flow_diagram"](reports, cards, focus).text)


def assert_gold_contract(export: bytes) -> None:
    """The official gold table is the committed snapshot: 750 rows x 13 columns."""
    table = pl.read_parquet(io.BytesIO(export))
    assert table.shape == (750, 13)
    assert table.select("territorial_entity", "epi_year", "epi_week").n_unique() == 750


def lag_section(outputs: Sequence[Any]) -> str:
    """Return the rendered output of the rainfall-lag cell (Incógnita 4)."""
    (section,) = html_outputs(outputs, "Incógnita 4")
    return section


def summary_marks(outputs: Sequence[Any]) -> dict[str, str]:
    """Return the ✅/⏳ mark of each exercise in the section 8 summary (rendered once)."""
    (section,) = html_outputs(outputs, "8 · Resumen")
    return {
        todo: next(mark for mark in "✅⏳" if f"{mark} {todo} ·" in section)
        for todo in ("TODO 1", "TODO 2")
    }


def student_with(tmp_path: Path, *todos: str) -> Path:
    code = (ROOT / "notebooks" / "workshop.py").read_text(encoding="utf-8")
    for todo in todos:
        for original, replacement in SOLUTIONS[todo]:
            assert original in code, f"Could not find {todo} text in workshop.py"
            code = code.replace(original, replacement)
    path = tmp_path / f"workshop_{'_'.join(todos) or 'initial'}.py"
    path.write_text(code, encoding="utf-8")
    return path


def status(definitions: dict[str, Any]) -> dict[str, Any]:
    return {c: definitions.get(c, "not executed") for c in CHECKPOINTS}


@pytest.fixture
def notebook_paths(tmp_paths: Paths) -> Paths:
    """Include the opening gold snapshot when testing modified notebook inputs."""
    shutil.copytree(ROOT / "data" / "gold", tmp_paths.gold)
    return tmp_paths


def test_facilitator_passes_all_checkpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    rendered, definitions = run_app(ROOT / "notebooks" / "workshop_facilitator.py", monkeypatch)
    assert status(definitions) == dict.fromkeys(CHECKPOINTS, True)
    assert definitions["gold"].height == 750
    assert definitions["cases_match"] is True
    assert_gold_contract(definitions["gold_export"])
    assert definitions["gold"].schema == definitions["final_gold"].schema
    assert definitions["missing_municipalities"].is_empty()
    assert definitions["gold_matches_repo"] is True
    assert definitions["gold_mismatches"] == []
    assert "interruptor de alias" not in lag_section(rendered)
    flow = definitions["get_flow"]()
    tables = (
        definitions["con"]
        .sql(
            "SELECT table_schema || '.' || table_name FROM information_schema.tables "
            "WHERE table_schema IN ('bronze', 'silver', 'gold')"
        )
        .fetchall()
    )
    assert set(flow) == {name for (name,) in tables}
    assert flow["gold.signal"]["rows"] == 750
    assert flow["gold.signal"]["columns"] == 13
    assert flow["gold.signal"]["status"] == "checked"
    # per_station is a CTE, not a persisted table in the explorer.
    assert not any("per_station" in name for name in flow)
    diagram = flow_markup(definitions)
    assert len(diagram.nodes) == len(diagram.dialogs) == 13
    assert {node["data-table"] for node in diagram.nodes} == set(flow)
    # Every persisted table, including the three references, opens its own card.
    assert {node["popovertarget"] for node in diagram.nodes} == {
        dialog["id"] for dialog in diagram.dialogs
    }
    assert all(
        dialog["popover"] == "auto" and dialog["role"] == "dialog" for dialog in diagram.dialogs
    )
    expected_edges = {
        (source, table)
        for table, guide in definitions["TABLE_GUIDE"].items()
        for source in guide.sources
        if source in flow
    }
    assert len(diagram.edges) == len(expected_edges) == 18
    assert set(diagram.edges) == expected_edges
    assert all(node["data-status"] == flow[node["data-table"]]["status"] for node in diagram.nodes)
    assert len(diagram.gold_sources) == 7
    assert set(diagram.gold_sources) == set(definitions["TABLE_GUIDE"]["gold.signal"].sources)
    # Focusing a shared reference, an intermediate table or the final table must
    # distinguish inputs from consumers while preserving the complete map.
    for selected in ("bronze.alias", "silver.municipality_entity", "gold.signal"):
        focused = flow_markup(definitions, selected)
        assert {node["data-table"] for node in focused.nodes} == set(flow)
        assert set(focused.edges) == expected_edges
        for link in focused.links:
            expected_relation = "context"
            if link["data-target"] == selected:
                expected_relation = "incoming"
            elif link["data-source"] == selected:
                expected_relation = "outgoing"
            assert link["data-relation"] == expected_relation


@pytest.mark.parametrize("variant", ["facilitator", "student"])
def test_solved_notebooks_support_synthetic_dates(
    variant: str, notebook_paths: Paths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = sample.generate(notebook_paths)
    notebook = (
        ROOT / "notebooks" / "workshop_facilitator.py"
        if variant == "facilitator"
        else student_with(tmp_path, *TODOS)
    )
    definitions = run_notebook(notebook, monkeypatch, data_root=notebook_paths.root)
    assert definitions["SIVIGILA_ORIGIN"] == "SINTETICO"
    assert definitions["cases_by_department"]["with_valid_date"].sum() == rows
    assert status(definitions) == dict.fromkeys(CHECKPOINTS, True)
    assert definitions["gold"].height == 750
    assert "cases" in definitions["gold_mismatches"]  # the snapshot uses INS cases


@pytest.mark.parametrize(
    ("column", "invalid_value", "valid_count", "percentage"),
    [
        ("fec_not", "not a date", "with_valid_date", "date_pct"),
        ("cod_mun_o", "999", "with_valid_municipality", "matched_pct"),
    ],
)
def test_checkpoint_rejects_one_invalid_record_despite_rounded_percentage(
    column: str,
    invalid_value: str,
    valid_count: str,
    percentage: str,
    notebook_paths: Paths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = pl.read_csv(notebook_paths.sivigila_pilot, infer_schema=False)
    data = (
        data.with_row_index("row_number")
        .with_columns(
            pl.when(pl.col("row_number") == 0)
            .then(pl.lit(invalid_value))
            .otherwise(pl.col(column))
            .alias(column)
        )
        .drop("row_number")
    )
    data.write_csv(notebook_paths.sivigila_pilot)
    definitions = run_notebook(
        ROOT / "notebooks" / "workshop_facilitator.py",
        monkeypatch,
        data_root=notebook_paths.root,
    )
    by_department = definitions["cases_by_department"]
    assert by_department["cases"].sum() - by_department[valid_count].sum() == 1
    assert (by_department[percentage] == 100.0).all()
    assert definitions["checkpoint_2"] is False
    assert "gold" not in definitions
    assert "checkpoint_3" not in definitions


def test_initial_student_notebook_waits_for_todos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outputs, definitions = run_app(student_with(tmp_path), monkeypatch)
    assert definitions["numbers_ok"] is True
    assert definitions["checkpoint_1"] is True
    assert definitions["checkpoint_2"] is False
    assert "checkpoint_3" not in definitions
    # The official gold table must not depend on the exercises: section 1 and the end of
    # section 6 offer it even when no TODO is solved.
    assert_gold_contract(definitions["gold_export"])
    buttons = html_outputs(outputs, OFFICIAL_DOWNLOAD)
    assert len(buttons) == 2
    # Headless runs embed download data as base64: both buttons must carry the gold bytes.
    gold_base64 = base64.b64encode(GOLD.read_bytes()).decode()
    assert all(gold_base64 in button for button in buttons)
    # The ISO scaffold is runnable but cannot parse the INS day/month/year values.
    by_department = definitions["cases_by_department"]
    assert by_department["matched_pct"].to_list() == [100.0] * by_department.height
    assert by_department["date_pct"].to_list() == [0.0] * by_department.height
    # The progress summary is visible from the start, not only after TODO 1.
    assert summary_marks(outputs) == {"TODO 1": "⏳", "TODO 2": "⏳"}
    flow = definitions["get_flow"]()
    assert flow["silver.cases"]["status"] == "warning"
    assert flow["silver.cases"]["sample"]["notification_date"].null_count() == 5
    assert flow["bronze.sivigila"]["rows"] == by_department["cases"].sum()
    assert "silver.weekly_cases" not in flow
    assert "gold.signal" not in flow
    # Tables wait only for the inputs the map draws: the references and the rainfall route,
    # TODO 2 included, do not need the dates. Integration and the TODO 2 check still do.
    assert sum(name.startswith("bronze.") for name in flow) == 6
    for table in (
        "silver.municipality_entity",
        "silver.entity_daily_rainfall",
        "silver.weekly_rainfall",
    ):
        assert flow[table]["rows"], table
    assert definitions["weekly_rainfall_ready"] is True
    assert "aggregation_ok" not in definitions
    assert html_outputs(outputs, "La integración espera el TODO 1")
    assert definitions["date_comparison"].get_column("Después: notification_date").null_count() == 4
    diagram = flow_markup(definitions)
    assert len(diagram.nodes) == 13  # Pending tables remain visible in the complete map.
    for node in diagram.nodes:
        table = node["data-table"]
        assert node["data-status"] == (flow[table]["status"] if table in flow else "pending")


@pytest.mark.parametrize(
    ("date_format", "message"),
    [
        # %M is minutes: every date parses, in the right year, but always in January.
        ("%d/%M/%Y", "no cuadran con la semana del caso"),
        # An unknown format code raises in DuckDB instead of returning NULL.
        ("%D/%M/%Y", "DuckDB no reconoce el formato"),
    ],
)
def test_checkpoint_2_rejects_wrong_date_formats(
    date_format: str, message: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notebook = _student_with_edits(
        tmp_path, [], [(TODO1_STUB, f'    notification_date_format = "{date_format}"')]
    )
    outputs, definitions = run_app(notebook, monkeypatch)
    assert definitions["checkpoint_2"] is False
    assert "checkpoint_3" not in definitions
    assert html_outputs(outputs, message)
    assert summary_marks(outputs) == {"TODO 1": "⏳", "TODO 2": "⏳"}
    flow = definitions["get_flow"]()
    assert flow["silver.cases"]["status"] == ("error" if "%D" in date_format else "warning")
    assert "gold.signal" not in flow
    if "%D" in date_format:
        assert flow["silver.cases"].get("sample") is None


@pytest.mark.parametrize(
    ("selection", "cropped_rows", "lost", "total"),
    [
        ("Semana 26 (28 jun – 4 jul 2026)", 35, 733, 56797),
        ("Semana 27 (5 – 11 jul 2026)", 39, 0, 59262),
    ],
)
def test_pdf_demonstration_preserves_the_trap_without_blocking_students(
    selection: str,
    cropped_rows: int,
    lost: int,
    total: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    notebook = _student_with_edits(
        tmp_path,
        [],
        [('value="Semana 26 (28 jun – 4 jul 2026)"', f'value="{selection}"')],
    )
    definitions = run_notebook(notebook, monkeypatch)
    comparison = definitions["pdf_comparison"].to_dicts()
    assert comparison == [
        {"method": "crop", "rows": cropped_rows, "sum": total - lost, "total": total, "lost": lost},
        {"method": "within_bbox", "rows": 39, "sum": total, "total": total, "lost": 0},
    ]
    assert definitions["checkpoint_1"] is True
    assert definitions["bulletin_table"].height == 39
    assert definitions["bronze_bulletin"] is not None


def test_full_progression(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    progress = [
        (("todo1",), {"checkpoint_2": True, "checkpoint_3": True, "aggregation_ok": False}),
        (TODOS, {"checkpoint_2": True, "checkpoint_3": True, "aggregation_ok": True}),
    ]
    for todos, expected in progress:
        outputs, definitions = run_app(student_with(tmp_path, *todos), monkeypatch)
        actual = {key: definitions.get(key) for key in expected}
        assert actual == expected, f"With {todos}: {status(definitions)}"
        assert html_outputs(outputs, "Estructura correcta")
        marker = "TODO 2 completo" if expected["aggregation_ok"] else "TODO 2 pendiente"
        assert html_outputs(outputs, marker)
        todo2_mark = "✅" if expected["aggregation_ok"] else "⏳"
        assert summary_marks(outputs) == {"TODO 1": "✅", "TODO 2": todo2_mark}
        # The scaffold's sum() over DECIMAL must still give the official schema: the
        # downloaded exercise table and the charts depend on it.
        assert definitions["gold"].schema == definitions["final_gold"].schema
        assert html_outputs(outputs, "Incógnita 2")
        flow = definitions["get_flow"]()
        expected_flow_status = "checked" if expected["aggregation_ok"] else "warning"
        assert flow["silver.cases"]["status"] == "checked"
        assert flow["silver.weekly_rainfall"]["status"] == expected_flow_status
        assert flow["gold.signal"]["status"] == expected_flow_status
        assert not html_outputs(outputs, "La integración espera el TODO 1")
        assert definitions["per_station_mismatch"] is False
        stations = definitions["station_week_example"]
        result = definitions["rainfall_week_example"]
        assert result.height == 1
        assert stations.height == result["stations_with_data"][0]
        expected_mm = stations["mm"].mean() if expected["aggregation_ok"] else stations["mm"].sum()
        assert float(result["mean_precipitation_mm"][0]) == pytest.approx(
            float(round(expected_mm, 2))
        )


def test_flow_hides_stale_tables_until_their_dependencies_reexecute(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    definitions = run_notebook(ROOT / "notebooks" / "workshop_facilitator.py", monkeypatch)
    previous = definitions["get_flow"]()
    # A failed edit can leave the old DuckDB tables in memory. The display must not
    # mistake those tables for current outputs or allow inspecting their old samples.
    definitions["publish_flow"](
        definitions["set_flow"],
        {"silver.cases": {"status": "error", "rows": None, "detail": "Formato inválido."}},
        invalidate=("silver.cases",),
    )
    current = definitions["get_flow"]()
    assert definitions["con"].sql("SELECT count(*) FROM gold.signal").fetchall() == [(750,)]
    assert "gold.signal" not in current
    assert "silver.weekly_cases" not in current
    assert "sample" not in current["silver.cases"]
    assert current["silver.daily_rainfall"] is previous["silver.daily_rainfall"]
    assert previous["gold.signal"]["status"] == "checked"  # previous snapshots stay immutable
    diagram = flow_markup(definitions)
    assert (
        next(node for node in diagram.nodes if node["data-table"] == "gold.signal")["data-status"]
        == "pending"
    )
    pending_card = definitions["table_card"](
        "gold.signal", current.get("gold.signal"), preview=True
    )
    assert "Pendiente de sus entradas" in pending_card.text
    assert "Muestra de hasta cinco filas" not in pending_card.text
    assert "750 filas" not in pending_card.text
    # Revalidating the input alone must not restore a downstream snapshot.
    definitions["publish_flow"](definitions["set_flow"], {"silver.cases": previous["silver.cases"]})
    assert "gold.signal" not in definitions["get_flow"]()


def _modified_facilitator(tmp_path: Path, replacements: list[tuple[str, str]]) -> Path:
    code = (ROOT / "notebooks" / "workshop_facilitator.py").read_text(encoding="utf-8")
    for original, new in replacements:
        assert original in code, original
        code = code.replace(original, new)
    path = tmp_path / "modified_facilitator.py"
    path.write_text(code, encoding="utf-8")
    return path


PNG_DATA_URL = re.compile(r"data:image/png;base64,([A-Za-z0-9+/=]+)")


@pytest.mark.parametrize(
    ("selection", "filename", "cover_page", "page_number", "pages"),
    [
        ("Semana 26 (28 jun – 4 jul 2026)", "extracto_bes_2026_s26.pdf", False, 3, 6),
        ("Semana 27 (5 – 11 jul 2026)", "extracto_bes_2026_s27.pdf", False, 3, 7),
        # Both real extracts have the table on page 3. A blank cover page moves it to
        # page 4, so a hard-coded page number cannot pass this case.
        ("Semana 26 (28 jun – 4 jul 2026)", "extracto_bes_2026_s26.pdf", True, 4, 7),
    ],
)
def test_pdf_preview_shows_the_table_page_as_an_image(
    selection: str,
    filename: str,
    cover_page: bool,
    page_number: int,
    pages: int,
    notebook_paths: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """molab refuses to show a PDF inside a frame, so the page is rendered as an image."""
    bulletin = notebook_paths.bulletins / filename
    if cover_page:
        pdf = pdfium.PdfDocument(bulletin.read_bytes())
        width, height = pdf[0].get_size()
        pdf.new_page(width, height, index=0)
        pdf.save(bulletin)
        pdf.close()
    notebook = _modified_facilitator(
        tmp_path,
        [('value="Semana 26 (28 jun – 4 jul 2026)"', f'value="{selection}"')],
    )
    outputs, definitions = run_app(notebook, monkeypatch, data_root=notebook_paths.root)
    assert definitions["checkpoint_1"] is True
    assert definitions["bulletin_page"] == page_number
    assert definitions["pdf_page_picker"].value == page_number
    assert definitions["bulletin_pdf"] == bulletin.read_bytes()
    assert not html_outputs(outputs, "<iframe")
    (preview,) = html_outputs(outputs, "data:image/png;base64,")
    assert f"Página {page_number} de {pages}" in preview
    assert "la zona resaltada" in preview
    # The image is the table page with the within_bbox column highlighted, embedded in the
    # page itself: nothing has to be served by the molab server.
    table_box = definitions["table_bbox"](definitions["page"], definitions["title"])
    expected = definitions["pdf_page_png"](bulletin.read_bytes(), page_number, table_box)
    (encoded,) = PNG_DATA_URL.findall(preview)
    assert base64.b64decode(encoded) == expected


def test_pdf_preview_follows_the_page_picker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notebook = _modified_facilitator(tmp_path, [("value=bulletin_page,", "value=1,")])
    outputs, definitions = run_app(notebook, monkeypatch)
    (preview,) = html_outputs(outputs, "data:image/png;base64,")
    assert "Página 1 de 6" in preview
    assert "la tabla está en la página 3" in preview
    assert "la zona resaltada" not in preview
    (encoded,) = PNG_DATA_URL.findall(preview)
    pdf_bytes = definitions["bulletin_pdf"]
    assert base64.b64decode(encoded) == definitions["pdf_page_png"](pdf_bytes, 1)


@pytest.mark.parametrize("online", [True, False], ids=["online", "offline"])
def test_notebook_outside_the_repository_refreshes_its_downloads(
    online: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Simulate molab: no data next to the notebook, so every file comes from REPO_URL."""
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    cache = home / ".cache" / "dengue-workshop"
    cached_gold = cache / GOLD.relative_to(ROOT)
    if online:
        # A copy left by an earlier session must be replaced, not served as the gold table.
        cached_gold.parent.mkdir(parents=True)
        cached_gold.write_bytes(b"stale")
        source = ROOT
    else:
        # Without a connection, the last complete copies are reused.
        for directory in ("data/raw", "data/reference", "data/gold"):
            shutil.copytree(ROOT / directory, cache / directory)
        source = tmp_path / "unreachable"
    # An earlier session was interrupted mid-download: its partial file is never served.
    partial = cached_gold.with_name(cached_gold.name + ".part")
    partial.write_bytes(GOLD.read_bytes()[:100])
    requested: list[str] = []
    original_urlopen = urllib.request.urlopen

    def counting_urlopen(url: str, *args: Any, **kwargs: Any) -> Any:
        requested.append(url)
        return original_urlopen(url, *args, **kwargs)

    monkeypatch.setattr(urllib.request, "urlopen", counting_urlopen)
    notebook = _modified_facilitator(tmp_path, [(REPO_URL_LINE, f'REPO_URL = "{source.as_uri()}"')])
    empty_root = tmp_path / "empty"
    empty_root.mkdir()
    definitions = run_notebook(notebook, monkeypatch, data_root=empty_root)
    assert status(definitions) == dict.fromkeys(CHECKPOINTS, True)
    assert definitions["gold_export"] == GOLD.read_bytes()
    assert cached_gold.read_bytes() == GOLD.read_bytes()
    assert not list(cache.rglob("*.part"))
    # Each of the 9 workshop files is requested once per session, although the notebook
    # asks for some of them (the bulletins) several times.
    assert len(requested) == len(set(requested)) == 9
    warned = "no se pudo actualizar" in capsys.readouterr().out
    assert warned is not online
    assert definitions["environment_report"]["datos"] == f"descargados de {source.as_uri()}"


def test_diagnostics_report_versions_and_data_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A molab rehearsal reads the real library versions from this panel."""
    outputs, definitions = run_app(student_with(tmp_path), monkeypatch)
    report = definitions["environment_report"]
    assert report["python"] == platform.python_version()
    libraries = ("marimo", "duckdb", "polars", "pdfplumber", "pypdfium2", "pillow", "pyarrow")
    for name in (*libraries, "altair"):
        assert report[name] == importlib.metadata.version(name), name
    assert report["datos"] == "locales"
    (panel,) = html_outputs(outputs, "Diagnóstico técnico")
    assert importlib.metadata.version("duckdb") in panel


def test_diagnostics_panel_does_not_wait_for_the_data() -> None:
    """If the download from REPO_URL fails on molab, the panel must still show versions.

    Headless runs stop at the first failing cell, but a live session keeps running every
    cell that does not depend on it, so check the dependency graph instead.
    """
    spec = importlib.util.spec_from_file_location("nb_graph", ROOT / "notebooks" / "workshop.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    graph = InternalApp(module.app).graph
    cell_of = {name: cell_id for cell_id, cell in graph.cells.items() for name in cell.defs}
    assert cell_of["path"] not in graph.ancestors(cell_of["environment_report"])


def test_case_comparison_reports_a_missing_entity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An entity missing from the exercise table must not count as matching case counts."""
    notebook = _modified_facilitator(
        tmp_path,
        [
            (
                "FROM bronze.entities AS e CROSS JOIN weeks AS s",
                "FROM bronze.entities AS e CROSS JOIN weeks AS s "
                "WHERE e.entidad_territorial <> 'Buenaventura'",
            )
        ],
    )
    definitions = run_notebook(notebook, monkeypatch)
    assert definitions["checkpoint_3"] is True  # 4 entities x 150 weeks, no duplicates
    assert definitions["gold"].height == 600
    assert definitions["cases_match"] is False


def test_reveal_button_shows_the_row_explosion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pressing Reveal shows the numbers quoted in docs/guia_facilitador.md (aliases on)."""
    path = _modified_facilitator(tmp_path, [("not reveal.value", "False")])
    rendered, _ = run_app(path, monkeypatch)
    (reveal,) = html_outputs(rendered, "El cruce tiene")
    assert "10,354 filas" in reveal
    assert "1,118,315" in reveal
    assert "112,908" in reveal


def test_student_solution_matches_repository_gold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    definitions = run_notebook(student_with(tmp_path, *TODOS), monkeypatch)
    assert status(definitions) == dict.fromkeys(CHECKPOINTS, True)
    assert definitions["gold"].schema == definitions["final_gold"].schema
    assert definitions["gold_mismatches"] == []
    assert definitions["gold_matches_repo"] is True
    assert definitions["gold"].equals(definitions["final_gold"])


def test_aggregation_checks_each_week_even_when_entity_averages_match(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Opposite errors in two weeks must not cancel out in the completion check."""
    original = 'gold = con.sql("SELECT * FROM gold.signal").pl()'
    modified = (
        original
        + """
    _indices = (
        gold.with_row_index()
        .filter(
            (pl.col("territorial_entity") == "Atlántico")
            & pl.col("mean_precipitation_mm").is_not_null()
        )
        .head(2)["index"].to_list()
    )
    gold = gold.with_row_index().with_columns(
        (pl.col("mean_precipitation_mm") + pl.when(pl.col("index") == _indices[0]).then(1.0)
         .when(pl.col("index") == _indices[1]).then(-1.0).otherwise(0.0))
        .alias("mean_precipitation_mm")
    ).drop("index")"""
    )
    notebook = _modified_facilitator(tmp_path, [(original, modified)])
    definitions = run_notebook(notebook, monkeypatch)
    for column in ("gold", "final_gold"):
        summary = (
            definitions[column]
            .group_by("territorial_entity")
            .agg(pl.col("mean_precipitation_mm").mean().round(2))
            .sort("territorial_entity")
        )
        if column == "gold":
            student_summary = summary
        else:
            assert student_summary.equals(summary)
    assert definitions["checkpoint_3"] is True
    assert definitions["gold_mismatches"] == ["rainfall"]
    assert definitions["aggregation_ok"] is False
    # The detail shows the two weeks that differ, not entity summaries that hide them.
    differences = definitions["gold_differences"]
    assert differences.height == 2
    assert set(differences["territorial_entity"]) == {"Atlántico"}
    assert differences.columns == [
        "territorial_entity",
        "epi_year",
        "epi_week",
        "student_mean_precipitation_mm",
        "repo_mean_precipitation_mm",
    ]


@pytest.mark.parametrize(
    ("shift", "expected"),
    [(0.01, True), (-0.01, True), (0.05, False)],
    ids=["rounded-up", "rounded-down", "wrong-value"],
)
def test_aggregation_tolerates_rounding_of_the_official_table(
    shift: float,
    expected: bool,
    notebook_paths: Paths,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A correct TODO 2 must pass when DuckDB rounds a halfway value the other way.

    DuckDB 2.0.1 rounds 24.805 to 24.8 where 2.0.0, which built the official table, gave
    24.81. molab may run either version, so one hundredth is tolerated and more is not.
    """
    official = notebook_paths.gold / "weekly_dengue_signal.parquet"
    gold = pl.read_parquet(official).with_row_index()
    shifted = gold.filter(pl.col("mean_precipitation_mm").is_not_null()).head(20)["index"]
    gold.with_columns(
        pl.when(pl.col("index").is_in(shifted.to_list()))
        .then(pl.col("mean_precipitation_mm") + shift)
        .otherwise(pl.col("mean_precipitation_mm"))
        .alias("mean_precipitation_mm")
    ).drop("index").write_parquet(official)
    definitions = run_notebook(
        student_with(tmp_path, *TODOS), monkeypatch, data_root=notebook_paths.root
    )
    assert definitions["cases_match"] is True
    assert definitions["aggregation_ok"] is expected


@pytest.mark.parametrize(
    ("edits", "mismatches"),
    [
        ([("sum(precipitation_mm) AS mm", "avg(precipitation_mm) AS mm")], ["rainfall"]),
        (
            [("count(DISTINCT station_code) AS stations_with_data", "1 AS stations_with_data")],
            ["stations"],
        ),
    ],
)
def test_wrong_aggregation_values_do_not_complete_the_exercise(
    edits: list[tuple[str, str]],
    mismatches: list[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    notebook = _student_with_edits(tmp_path, TODOS, edits)
    rendered, definitions = run_app(notebook, monkeypatch)
    assert definitions["checkpoint_3"] is True
    assert definitions["aggregation_ok"] is False
    assert definitions["gold"].schema == definitions["final_gold"].schema
    assert definitions["gold_mismatches"] == mismatches
    assert definitions["gold_matches_repo"] is False
    assert html_outputs(rendered, "TODO 2 pendiente")
    assert html_outputs(rendered, "Incógnita 2")


def test_alias_demonstration_explains_missing_rainfall(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    notebook = _modified_facilitator(
        tmp_path,
        [('mo.ui.switch(value=True, label="Usar', 'mo.ui.switch(value=False, label="Usar')],
    )
    outputs, definitions = run_app(notebook, monkeypatch)
    assert definitions["missing_municipalities"].height == 2
    assert definitions["gold_mismatches"] == ["stations", "rainfall"]
    assert definitions["aggregation_ok"] is False
    assert "interruptor de alias" in lag_section(outputs)
    # The aggregation is the solved one: the status must blame the switch, not the calculation.
    assert html_outputs(outputs, "antes de revisar tu cálculo")
    assert html_outputs(outputs, "activa el interruptor")
    assert not html_outputs(outputs, "revisa el cálculo y el detalle")
    assert not html_outputs(outputs, "Revisa estas columnas")
    flow = definitions["get_flow"]()
    assert flow["silver.daily_rainfall"]["status"] == "warning"
    # Each flagged table must say why, not repeat the success text.
    entity_rainfall = flow["silver.entity_daily_rainfall"]
    assert entity_rainfall["status"] == "warning"
    assert "6 estaciones sin municipio (`CALI`, `BUGA`)" in entity_rainfall["detail"]
    assert flow["silver.weekly_rainfall"]["status"] == "warning"
    assert flow["gold.signal"]["status"] == "warning"
    locations = definitions["location_comparison"]
    # Original casing varies across years, so the same alias can have several rows.
    assert locations["Después: código DIVIPOLA"].null_count() == locations.height
    assert set(locations["Antes: municipio IDEAM"].str.to_uppercase()) == {"CALI", "BUGA"}


def test_week_panel_flags_an_edited_first_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The panel repeats the template's per_station, so it must flag a query that changed it."""
    first_step = "                   sum(precipitation_mm) AS mm\n"
    student = (ROOT / "notebooks" / "workshop.py").read_text(encoding="utf-8")
    assert student.count(first_step) == 1  # only the TODO 2 cell, not the panel's copy
    notebook = _student_with_edits(
        tmp_path, TODOS, [(first_step, first_step.replace("sum(", "avg("))]
    )
    outputs, definitions = run_app(notebook, monkeypatch)
    assert definitions["per_station_mismatch"] is True
    assert html_outputs(outputs, "no sale de combinar estos totales")
    assert definitions["aggregation_ok"] is False


def test_todo2_query_error_becomes_a_hint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A broken TODO 2 query shows a hint and an error status, not a stale table."""
    notebook = _student_with_edits(
        tmp_path,
        ["todo1"],
        [
            (
                "count(DISTINCT station_code) AS stations_with_data",
                "count(DISTINCT station) AS stations_with_data",
            )
        ],
    )
    outputs, definitions = run_app(notebook, monkeypatch)
    assert definitions["weekly_rainfall_ready"] is False
    assert html_outputs(outputs, "DuckDB no pudo ejecutar tu consulta")
    flow = definitions["get_flow"]()
    assert flow["silver.weekly_rainfall"]["status"] == "error"
    assert flow["silver.weekly_rainfall"]["rows"] is None
    assert "gold.signal" not in flow
    assert "gold" not in definitions


@pytest.mark.network
def test_live_api_button(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _modified_facilitator(tmp_path, [("not api_button.value", "False")])
    definitions = run_notebook(path, monkeypatch)
    assert definitions["checkpoint_3"] is True


def test_student_notebook_is_current() -> None:
    assert generator.main(["--check"]) == 0


def test_student_has_two_unsolved_exercises_with_support() -> None:
    """Solutions are available in help; both editable cells still require a decision."""
    student = (ROOT / "notebooks" / "workshop.py").read_text(encoding="utf-8")
    assert "SOLUTION" not in student
    assert "STUDENT" not in student
    assert student.count("### ✏️ TODO ") == 2
    assert student.count("@app.cell\n") == 2  # supporting code is collapsed
    assert "with app.setup(hide_code=True):" in student
    assert "@app.function(hide_code=True)" in student
    facilitator = (ROOT / "notebooks" / "workshop_facilitator.py").read_text(encoding="utf-8")
    for replacements in SOLUTIONS.values():
        for stub, solved in replacements:
            assert stub in student
            assert solved in facilitator
    for topic in ("fechas", "agregación"):
        assert f"Solución para continuar · {topic}" in student


def _student_with_edits(tmp_path: Path, todos: Sequence[str], edits: list[tuple[str, str]]) -> Path:
    """Solve some TODOs, then apply extra edits (wrong answers, widget defaults)."""
    path = student_with(tmp_path, *todos)
    code = path.read_text(encoding="utf-8")
    for original, new in edits:
        assert original in code, original
        code = code.replace(original, new)
    path.write_text(code, encoding="utf-8")
    return path


def test_checkpoint_1_validates_both_bulletins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Week 27 survives .crop(), so selecting it must not hide the rows lost in week 26."""
    notebook = _student_with_edits(
        tmp_path,
        [],
        [
            ('value="Semana 26 (28 jun – 4 jul 2026)"', 'value="Semana 27 (5 – 11 jul 2026)"'),
            (
                "return page.within_bbox(table_bbox(page, title))",
                "return page.crop(table_bbox(page, title))",
            ),
        ],
    )
    definitions = run_notebook(notebook, monkeypatch)
    assert definitions["bulletin_table"].height == 39  # the selected week reads fine
    assert definitions["checkpoint_1"] is False
    assert "bronze_bulletin" not in definitions


def test_checkpoint_1_explains_a_table_it_cannot_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A layout change that yields no rows must point at the crop, not at the fixed parsers."""
    notebook = _modified_facilitator(tmp_path, [('r"^(?P<entity>', 'r"^NO MATCH(?P<entity>')])
    outputs, definitions = run_app(notebook, monkeypatch)
    assert definitions["bulletin_table"].is_empty()
    assert definitions["checkpoint_1"] is False
    assert "bronze_bulletin" not in definitions
    (validation,) = html_outputs(outputs, "Validación del PDF")
    assert "no contiene la fila" in validation
    assert "conversiones" not in validation


@pytest.mark.parametrize(
    "wrong_answer",
    [
        "fec_not AS notification_date,",  # still text: nothing was parsed
        "split_part(fec_not, ' ', 1) AS notification_date,",  # date part, still text
        "coalesce(try_cast(fec_not AS DATE), current_date) AS notification_date,",  # made up
    ],
)
def test_checkpoint_2_requires_real_dates(
    wrong_answer: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notebook = _student_with_edits(
        tmp_path,
        ["todo1", "todo2"],
        [(DATE_EXPRESSION, wrong_answer), ("[notification_date_format],", "[],")],
    )
    definitions = run_notebook(notebook, monkeypatch)
    assert definitions["checkpoint_2"] is False, status(definitions)


def test_checkpoint_2_accepts_a_timestamp_solution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A participant inspecting the prepared SQL may keep its TIMESTAMP result."""
    notebook = _student_with_edits(
        tmp_path,
        ["todo1", "todo2"],
        [
            (
                DATE_EXPRESSION,
                "try_strptime(split_part(fec_not, ' ', 1), ?) AS notification_date,",
            )
        ],
    )
    definitions = run_notebook(notebook, monkeypatch)
    assert definitions["checkpoint_2"] is True, status(definitions)


@pytest.mark.parametrize(
    "week_columns",
    [
        # One row per entity and year: unique keys, wrong grain.
        "epi_year(observation_date) AS epi_year, 1 AS epi_week,",
        # ISO weeks (Monday start) instead of epidemiological weeks.
        "year(observation_date) AS epi_year, week(observation_date) AS epi_week,",
    ],
)
def test_checkpoint_3_requires_epidemiological_weeks(
    week_columns: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    notebook = _student_with_edits(
        tmp_path,
        TODOS,
        [
            (
                "epi_year(observation_date) AS epi_year, epi_week(observation_date) AS epi_week,\n"
                "                   sum(precipitation_mm)",
                f"{week_columns}\n                   sum(precipitation_mm)",
            )
        ],
    )
    outputs, definitions = run_app(notebook, monkeypatch)
    assert definitions["checkpoint_3"] is False, status(definitions)
    # The summary stays visible and keeps TODO 2 pending while the structure is wrong.
    assert summary_marks(outputs) == {"TODO 1": "✅", "TODO 2": "⏳"}
