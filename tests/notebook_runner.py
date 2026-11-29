"""Run a workshop notebook the way molab does and report what a participant would get.

molab syncs only the notebook file and picks its own library versions, so this script
copies the notebook alone into an empty folder (every data file is then downloaded from
REPO_URL) and runs it headless in whatever environment runs this script.
tests/test_molab_standin.py starts it inside fresh uv environments built from the
notebook's own dependency header. It imports nothing from this repository.

Usage::

    python notebook_runner.py NOTEBOOK --work-dir DIR --replacements JSON [--repo-url URL]

For each variant (``initial`` and ``solved``, the latter with the replacements applied)
it prints one line: ``NOTEBOOK_RUNNER {json report}``.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import re
import sys
import traceback
from importlib import metadata
from pathlib import Path
from typing import Any

MARKER = "NOTEBOOK_RUNNER "
CHECKPOINTS = ("numbers_ok", "checkpoint_1", "checkpoint_2", "checkpoint_3", "aggregation_ok")
LIBRARIES = ("marimo", "duckdb", "polars", "pdfplumber", "pypdfium2", "pillow", "pyarrow", "altair")
REPO_URL_LINE = re.compile(r'^(\s*REPO_URL = )"[^"]*"$', re.MULTILINE)


def prepare(code: str, replacements: list[list[str]], repo_url: str | None) -> str:
    """Apply the exercise solutions and point REPO_URL at the commit under test."""
    for old, new in replacements:
        if old not in code:
            raise ValueError(f"Replacement text not found in the notebook: {old!r}")
        code = code.replace(old, new)
    if repo_url is not None:
        code, count = REPO_URL_LINE.subn(lambda m: f'{m[1]}"{repo_url}"', code)
        if count != 1:
            raise ValueError("Could not find exactly one REPO_URL line in the notebook.")
    return code


def run_variant(
    source: Path, work_dir: Path, variant: str, replacements: list[list[str]], repo_url: str | None
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "variant": variant,
        "versions": {"python": platform.python_version()}
        | {name: metadata.version(name) for name in LIBRARIES},
        "checkpoints": {},
        "gold_export_sha256": None,
        "pdf_images": 0,
        "iframes": 0,
        "error": None,
    }
    root = work_dir / variant
    notebook = root / "molab" / "notebooks" / source.name
    home = root / "home"
    notebook.parent.mkdir(parents=True)
    home.mkdir()
    # A fresh home means an empty download cache, like a new molab session.
    os.environ["HOME"] = str(home)
    os.environ["USERPROFILE"] = str(home)
    os.environ.pop("DENGUE_REPO_ROOT", None)
    try:
        code = source.read_text(encoding="utf-8")
        notebook.write_text(prepare(code, replacements, repo_url), encoding="utf-8")
        spec = importlib.util.spec_from_file_location(f"molab_{variant}", notebook)
        if spec is None or spec.loader is None:
            raise ImportError(f"Cannot load {notebook}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        outputs, definitions = module.app.run()
    except Exception:
        report["error"] = traceback.format_exc()
        return report
    defs = dict(definitions)
    texts = [str(getattr(output, "text", "")) for output in outputs]
    report["checkpoints"] = {name: defs.get(name, "not executed") for name in CHECKPOINTS}
    if isinstance(defs.get("gold_export"), bytes):
        report["gold_export_sha256"] = hashlib.sha256(defs["gold_export"]).hexdigest()
    report["pdf_images"] = sum("data:image/png;base64," in text for text in texts)
    report["iframes"] = sum("<iframe" in text for text in texts)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("notebook", type=Path)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--replacements", required=True, help="JSON list of [old, new] pairs.")
    parser.add_argument("--repo-url", help="Raw GitHub URL of the commit under test.")
    args = parser.parse_args(argv)
    replacements = json.loads(args.replacements)
    for variant, edits in (("initial", []), ("solved", replacements)):
        report = run_variant(args.notebook.resolve(), args.work_dir, variant, edits, args.repo_url)
        print(MARKER + json.dumps(report), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
