"""Run the student notebook the way molab does: alone, with fresh libraries and GitHub data.

molab ignores uv.lock. It installs whatever versions it chooses, within the minimums in
the notebook header, and downloads the data from REPO_URL. The locked test suite cannot
see what breaks there (the PDF frame, DuckDB 2.0.1 rounding), so these tests build fresh
environments from the header at both ends of the allowed range and run the notebook in
an empty folder. They need uv and internet; CI runs them in .github/workflows/molab.yml.

Set WORKSHOP_REPO_URL to the raw URL of the commit under test (CI does for pull requests);
otherwise the data comes from the main branch, which is what participants get.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import NamedTuple

import pytest

from test_notebooks import CHECKPOINTS, SOLUTIONS, TODOS

ROOT = Path(__file__).resolve().parents[1]
STUDENT = ROOT / "notebooks" / "workshop.py"
FACILITATOR = ROOT / "notebooks" / "workshop_facilitator.py"
RUNNER = Path(__file__).with_name("notebook_runner.py")
GOLD = ROOT / "data" / "gold" / "weekly_dengue_signal.parquet"
MARKER = "NOTEBOOK_RUNNER "


class Environment(NamedTuple):
    name: str
    resolution: str
    python: str
    pins: tuple[str, ...] = ()


# Versions observed in the notebook's "Diagnóstico técnico" panel on molab (2026-11-28),
# so this test runs molab's exact environment alongside the header's oldest/newest bounds.
MOLAB_OBSERVED: Environment | None = Environment(
    "molab-observed",
    "highest",
    "3.13.11",
    (
        "marimo==0.25.2",
        "duckdb==1.5.6",
        "polars==2.0.0",
        "pdfplumber==0.11.11",
        "pypdfium2==5.15.2",
        "pillow==13.0.0",
        "pyarrow==26.0.0",
        "altair==6.3.0",
    ),
)
# molab does not document its versions: test the oldest the header allows and the newest.
ENVIRONMENTS = [
    Environment("lowest-direct-py3.12", "lowest-direct", "3.12"),
    Environment("highest-py3.13", "highest", "3.13"),
    Environment("highest-py3.14", "highest", "3.14"),
    *([MOLAB_OBSERVED] if MOLAB_OBSERVED else []),
]
# Reference regular expression from PEP 723 (inline script metadata).
SCRIPT_METADATA = re.compile(
    r"(?m)^# /// (?P<type>[a-zA-Z0-9-]+)$\s(?P<content>(^#(| .*)$\s)+)^# ///$"
)


def notebook_dependencies(path: Path) -> list[str]:
    """Return the dependencies listed in a notebook's PEP 723 header."""
    for match in SCRIPT_METADATA.finditer(path.read_text(encoding="utf-8")):
        if match["type"] == "script":
            content = "".join(
                line[2:] if line.startswith("# ") else line[1:]
                for line in match["content"].splitlines(keepends=True)
            )
            return list(tomllib.loads(content)["dependencies"])
    raise ValueError(f"{path.name} has no '# /// script' header.")


def standin_command(uv: str, environment: Environment, work_dir: Path) -> list[str]:
    """Build the uv command that runs the student notebook in a fresh environment.

    Pins go after the header's minimums, so uv fails loudly if molab's versions break them.
    """
    command = [uv, "run", "--isolated", "--no-project", "--python", environment.python]
    command += ["--resolution", environment.resolution]
    for dependency in (*notebook_dependencies(STUDENT), *environment.pins):
        command += ["--with", dependency]
    solutions = [list(pair) for todo in TODOS for pair in SOLUTIONS[todo]]
    command += ["python", "-I", str(RUNNER), str(STUDENT), "--work-dir", str(work_dir)]
    command += ["--replacements", json.dumps(solutions)]
    if repo_url := os.environ.get("WORKSHOP_REPO_URL"):
        command += ["--repo-url", repo_url]
    return command


def test_notebook_dependencies_reads_the_header() -> None:
    names = {re.split(r"[<>=!~ ]", d, maxsplit=1)[0] for d in notebook_dependencies(STUDENT)}
    assert names == {"altair", "duckdb", "marimo", "pdfplumber", "polars", "pyarrow"}
    assert notebook_dependencies(STUDENT) == notebook_dependencies(FACILITATOR)


def test_standin_command_pins_the_versions_seen_on_molab(tmp_path: Path) -> None:
    """Versions copied from the notebook's diagnostics panel are added on top of the header."""
    observed = Environment("molab", "highest", "3.12", ("duckdb==2.0.1", "pillow==13.0.0"))
    command = standin_command("uv", observed, tmp_path)
    assert command[:4] == ["uv", "run", "--isolated", "--no-project"]
    assert command[4:8] == ["--python", "3.12", "--resolution", "highest"]
    pinned = [command[i + 1] for i, part in enumerate(command) if part == "--with"]
    assert pinned == [*notebook_dependencies(STUDENT), "duckdb==2.0.1", "pillow==13.0.0"]


@pytest.mark.network
@pytest.mark.slow
@pytest.mark.molab
@pytest.mark.parametrize("environment", ENVIRONMENTS, ids=[e.name for e in ENVIRONMENTS])
def test_student_notebook_runs_like_molab(environment: Environment, tmp_path: Path) -> None:
    uv = shutil.which("uv")
    assert uv is not None, "The molab stand-in needs uv on PATH."
    command = standin_command(uv, environment, tmp_path)
    ignored = {"VIRTUAL_ENV", "DENGUE_REPO_ROOT"}
    child_env = {k: v for k, v in os.environ.items() if k not in ignored}
    process = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=child_env,
        timeout=1800,
        check=False,
    )
    reports = {
        report["variant"]: report
        for report in (
            json.loads(line[len(MARKER) :])
            for line in process.stdout.splitlines()
            if line.startswith(MARKER)
        )
    }
    assert process.returncode == 0, process.stderr[-4000:]
    assert set(reports) == {"initial", "solved"}, process.stdout[-4000:] + process.stderr[-4000:]
    print(f"{environment.name}: {reports['initial']['versions']}")

    official = hashlib.sha256(GOLD.read_bytes()).hexdigest()
    for variant, report in reports.items():
        assert report["error"] is None, f"{variant}:\n{report['error']}"
        # The PDF is shown as an image; molab refuses to display it inside a frame.
        assert report["iframes"] == 0, variant
        assert report["pdf_images"] >= 1, variant
        # The gold download serves the official table even if no exercise is solved.
        assert report["gold_export_sha256"] == official, variant
    assert reports["initial"]["checkpoints"] == {
        "numbers_ok": True,
        "checkpoint_1": True,
        "checkpoint_2": False,
        "checkpoint_3": "not executed",
        "aggregation_ok": "not executed",
    }
    assert reports["solved"]["checkpoints"] == dict.fromkeys(CHECKPOINTS, True)
