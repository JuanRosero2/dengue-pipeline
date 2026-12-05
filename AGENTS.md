# AGENTS.md

Guidance for AI coding agents (Codex, Claude Code, …) working in this repository.
`CLAUDE.md` imports this file, so it is the single source of truth.

## What this is

A didactic data-engineering workshop for the Loka × WIE ICESI 2026 hackathon (50 min, Dec 4).
A pilot pipeline takes three sources (INS weekly bulletin PDF, SIVIGILA microdata, IDEAM
rainfall via the Socrata API) plus DIVIPOLA references through DuckDB bronze → silver → gold,
producing `gold.weekly_dengue_signal` (one row per territorial entity × epidemiological week),
exported to Parquet/CSV for downstream analysis and modeling (independent of other workshops).

## Ground rules (read first)

- **This is a team's competition copy.** The workshop rule that forbade solving `RETOS.md` does not
  apply here. The official challenge and rubric are in `docs/reto_oficial.md`.
- Work only on your own branch and open changes towards `dev`.
- **Data quality first.** Never invent data or results. Keep raw files unchanged. A missing value
  is null, never 0. Report rejected inputs with the reason.
- Any model must be compared with simpler baselines, split by time, using only information
  available at the forecast date. Baselines: `src/dengue_pipeline/forecast.py`.
- Keep new outputs separate from `gold.weekly_dengue_signal`: tests pin it.
- **SIVIGILA data is synthetic** until `data/raw/sivigila/ORIGEN.txt` says `INS`. Never present
  patterns in it (e.g. rain–case correlations) as findings.

## Commands

uv manages Python (version in `.python-version`). `make` wraps everything; on Windows use the
`uv run …` equivalent shown in the Makefile.

- `make install`: `uv sync` + pre-commit hooks
- `make pipeline`: `uv run dengue-pipeline run` (offline, full pipeline + quality checks);
  `dengue-pipeline check` runs only the checks on the existing warehouse
- `make format`: ruff format/fix + `sqlfluff fix sql`
- `make lint`: ruff, sqlfluff, mypy (strict), `marimo check`, student-notebook staleness check
- `make test`: pytest with coverage; `make test-fast` skips `network` and `slow` markers
- `make student-notebook`: regenerate `notebooks/workshop.py`
- Single test: `uv run pytest tests/test_pipeline.py::test_name -q`
- `uv run pytest -m molab`: the molab stand-in. Runs `notebooks/workshop.py` alone in an empty
  folder, in fresh uv environments built from its PEP 723 header (lowest and highest allowed
  versions), downloading data from `REPO_URL`. Needs uv and internet; set `WORKSHOP_REPO_URL`
  to the raw URL of the commit under test, otherwise data comes from `main`. After a molab
  rehearsal, put the versions from the notebook's diagnostics panel in `MOLAB_OBSERVED`.

Before finishing a change: `make format && make lint && make test-fast`. CI runs `make lint`,
pytest without network tests (slow ones included), and `dengue-pipeline run`;
`.github/workflows/molab.yml` runs the molab stand-in on pull requests, on `main` and daily.

## Architecture

- `src/dengue_pipeline/extract/` (`bulletin.py` via pdfplumber, `sivigila.py` via polars,
  `ideam.py` via Socrata) returns untransformed DataFrames; `pipeline.load_bronze()` loads them
  into `data/dengue.duckdb`.
- `sql/`: `macros.sql` first, then `silver/*.sql` and `gold/*.sql` in alphabetical order. Each
  file must be idempotent (`CREATE OR REPLACE TABLE schema.table AS …`).
- `quality.py`: `CHECKS`, each returning a `CheckResult` (`critical=False` = warning only).
  `cli.py` is the entry point; `weeks.py` / `text.py` handle epidemiological weeks and
  Colombian numbers and names.
- Bronze reads CSVs as text. Typing, zero-padded DIVIPOLA codes and name normalization happen
  in silver. Gold is exported to `data/gold/*.parquet`.
- Rationale: `docs/arquitectura.md`. Data dictionary: `docs/diccionario_de_datos.md`.
  Facilitator guide: `docs/guia_facilitador.md`.

## Gotchas

- **DuckDB 2.x API:** relations have no `fetchone()`, and `con.execute(…)` has no `.pl()`. Use
  `con.sql(…).pl()` / `.fetchall()`. Always fully consume `execute()` results with
  `fetchall()`: an unfinished result makes the next `con.sql()` on that connection raise
  `ResourceInUseException`.
- **Gold snapshot and determinism:** `data/gold/*.parquet` is committed (the notebook opens
  with it) and a test compares it to a fresh run. After changing SQL, reference data or raw
  data, run `make pipeline` and commit the parquet. Rainfall is cast to `DECIMAL` before
  aggregating because parallel `DOUBLE` sums vary in the last decimal; keep aggregations
  deterministic.
- **Epidemiological weeks (MMWR, Sunday–Saturday) are not ISO weeks.** Never use DuckDB
  `week()` / `yearweek()`; use `sql/macros.sql` or `weeks.py` (both tested against `epiweeks`).
- **Bulletin PDFs:** find the table by its title (number, page and side change weekly), crop
  with `within_bbox` (not `crop`), and validate each bulletin against its own Total row. Tests
  pin real values (totals 56,797 / 59,262; 39 rows; 733 cases lost with `crop`). Never edit
  expected values to make a test pass.
- **IDEAM:** more than 165M rows. Never download raw data: aggregate server-side (SoQL
  `GROUP BY`) in monthly chunks, and expect 10–110 s per request. Department names changed
  format in 2026 (`VALLE DEL CAUCA` → `Valle Del Cauca`). ins.gov.co and the SIVIGILA portal
  may block automated access; SIVIGILA files are downloaded by hand.
- **sqlfluff:** it misparses `CREATE MACRO` (`macros.sql` disables CP03/CP05), and a SQL
  comment starting with the word "sqlfluff" is read as inline config.
- **molab (where participants run the workshop):** it ignores `uv.lock` and picks its own
  library versions, and it refuses to display a PDF inside a frame. Never use `mo.pdf` or an
  `<iframe>`: the notebook renders pages as inline PNGs (`pdf_page_png`, `png_html`).
  Downloads (`mo.download`) work there. The "Diagnóstico técnico" panel shows a session's
  versions.
- **DuckDB 2.0.1 rounds halfway doubles differently** (`round(24.805, 2)` is 24.8; 2.0.0 gave
  24.81). The notebook compares exercise rainfall with the official table within 0.01; keep
  cases and stations exact.

## Notebooks (important)

- `notebooks/workshop_facilitator.py` (solved) is the single source of truth.
  `notebooks/workshop.py` is generated: never edit it by hand. Mark solution and student code
  with `# >>> SOLUTION … # <<< SOLUTION` and `# >>> STUDENT … # <<< STUDENT` (`--` prefix in
  SQL). STUDENT blocks are written commented and get uncommented one level. Run
  `make student-notebook` after every edit.
- Notebooks must be self-contained: never import `dengue_pipeline`. molab syncs only the `.py`
  file and downloads data from `REPO_URL`. The `DENGUE_REPO_ROOT` env var overrides the data
  root (tests use it).
- marimo rules: each global is defined in exactly one cell; `_`-prefixed names are cell-local.
  marimo does not track DuckDB side effects, so a cell that creates a table must return a
  variable that downstream cells reference (e.g. `mo.stop(x is None)`). `@app.function`
  helpers may only use names from the setup cell.
- Tests run notebooks headless via `app.run()`, with UI elements at their defaults (button
  clicks are simulated by text replacement). `tests/test_notebooks.py` solves each TODO with
  exact string replacements on `workshop.py`. There are two required exercises: date format
  (`checkpoint_2`) and station aggregation (`aggregation_ok`). `numbers_ok` and `checkpoint_1`
  validate the prepared PDF demonstration; `checkpoint_3` checks gold structure only, not
  metric correctness. If you change TODO text or rename a checkpoint, update the tests too.
  Help accordions intentionally include solutions for participants who need to catch up.
- The numbers in `docs/guia_facilitador.md` ("Números que vas a ver") come from the data.
  Update them when data or notebook logic changes.

## Product name and logo

- The product is **DengueMonitor** (it was called DengueReady before 5 Dec 2026; never use the
  old name). Use it in the page, reports, report file names (`DengueMonitor_<lugar>_<AAAA-MM>`,
  document code `DM-…`), docs and pitch material.
- Logo files: `web/demo/assets/denguemonitor-logo.png` (monitor + wordmark),
  `assets/denguemonitor-icon.png` (monitor only) and `assets/favicon.png`. `web/demo/logo.js`
  embeds both as data URLs (`window.LOGO.full`, `window.LOGO.icon`) for the report window and
  the canvas PDF; regenerate it with `uv run python web/demo/prepare_logo.py` after changing
  the PNGs. Never redraw the logo by hand.
- Brand colours from the logo: navy `#022143` ("Dengue") and teal `#045351` ("Monitor").

## Web demo (`web/demo/`)

- The map is 2D only (Leaflet + OpenStreetMap tiles); the 3D view was removed on purpose.
  A site gets a pin only at its own coordinates (`location_quality = 'precisa'`); the rest
  are listed as "Ubicación exacta pendiente", never placed at the town centre.

- Follow `docs/guia_interfaz.md`. Add blocks under the map only through `Panel.title`,
  `Panel.tile` or `Panel.wide`; use the layout tokens (`--gap`, `--radius`, `--pad`,
  `--tile-min`, `--page`), never fixed pixel widths; wrap wide tables in `.tablewrap`.
- No collapsible panels (`<details>`, "ver más"). The map must not capture the page scroll:
  plain wheel and one finger scroll the page, Ctrl/Cmd + wheel and two fingers move the map.
  The map's corner help (`#mapguide`) and its centre hint (`mapHint`) must keep a PC
  (mouse/trackpad) message and a phone (touch) message, chosen by the input in use.
- Every case figure comes from `period.js` (`Period.muni/dept/nation/hospital`), so the map,
  KPIs, charts and reports agree; missing data is "sin dato", never 0.
- Check with `uv run pytest tests/test_web_layout.py` (the headless Chrome part is marked
  `slow` and skips without Chrome).

## Conventions

- English: code, comments, docstrings, tests, filenames, tables/columns, commands.
  Spanish: README, `RETOS.md`, `docs/`, and everything participants see at runtime (notebook
  text, CLI output, quality-check messages).
- Keep original source names and values in `data/raw/`, `data/reference/` and bronze (e.g.
  `cod_eve`, `semana`, place names); expose English names via aliases in silver.
- Type annotations on all public functions (mypy strict).
- Mark tests that need internet with `@pytest.mark.network` and slow ones with
  `@pytest.mark.slow`.
- `.gitattributes` keeps source CSV bytes (CRLF; Python's `csv` module writes CRLF and a test
  compares the synthetic sample byte for byte) and marks PDF/parquet as binary. Don't
  normalize line endings in `*.csv`.
- Commit messages follow Conventional Commits and explain what and why (e.g.
  `feat(extract): …`).
