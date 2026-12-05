# Project shortcuts. On Windows without make, run the corresponding uv command.
.DEFAULT_GOAL := help
.PHONY: help install workshop facilitator pipeline pipeline-online pipeline-national check-national download-bulletins-national download-divipola-national download-geo-national download-population-national download-sivigila-national prepare-sivigila-national download-ideam-national nowcast-national analyze-lag-national format lint test test-fast workshop-check workshop-qr student-notebook ci gate forecast-entities forecast-facilities forecast-web forecast clean

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

install: ## Install dependencies and pre-commit hooks
	uv sync
	uv run pre-commit install

workshop: ## Open the workshop notebook with exercises
	uv run marimo edit notebooks/workshop.py

facilitator: ## Open the solved facilitator notebook
	uv run marimo edit notebooks/workshop_facilitator.py

pipeline: ## Run the complete offline pipeline (bronze -> silver -> gold)
	uv run dengue-pipeline run

pipeline-online: ## Run the pipeline after refreshing IDEAM data online
	uv run dengue-pipeline -v run --refresh-ideam

pipeline-national: ## Run the national pipeline (requires datasets/ downloads)
	uv run dengue-pipeline --scope national run

check-national: ## Run quality checks on the national warehouse
	uv run dengue-pipeline --scope national check

download-bulletins-national: ## Download all INS bulletins of the current year
	uv run dengue-pipeline --scope national download-bulletins

download-divipola-national: ## Download national DIVIPOLA and entity references
	uv run dengue-pipeline --scope national download-divipola

download-geo-national: ## Download DANE department and municipality GeoJSON
	uv run dengue-pipeline --scope national download-geo

download-population-national: ## Download DANE municipal population projections
	uv run dengue-pipeline --scope national download-population

download-sivigila-national: ## Download national dengue microdata 2007-2025
	uv run dengue-pipeline --scope national download-sivigila

prepare-sivigila-national: ## Prepare downloaded microdata into one national Parquet
	uv run dengue-pipeline --scope national prepare-sivigila

download-ideam-national: ## Download national rainfall, temperature and humidity
	uv run dengue-pipeline --scope national download-ideam --variable all --workers 4

nowcast-national: ## Build the reporting-delay curve and bulletin nowcast
	uv run dengue-pipeline --scope national nowcast

analyze-lag-national: ## Compute climate-case lag correlations with real INS data
	uv run dengue-pipeline --scope national analyze-lag

format: ## Format and autofix Python and SQL
	uv run ruff format .
	uv run ruff check --fix .
	uv run sqlfluff fix sql

lint: ## Check style, types, SQL and notebooks
	uv run ruff check .
	uv run ruff format --check .
	uv run sqlfluff lint sql
	uv run mypy
	uv run marimo check notebooks
	uv run python scripts/generate_student_notebook.py --check

test: ## Run all tests with coverage
	uv run pytest --cov --cov-report=term-missing

test-fast: ## Run tests without network access or notebooks
	uv run pytest -m "not network and not slow"

workshop-check: ## Check workshop readiness offline, including notebook exercises
	uv sync --locked
	$(MAKE) lint
	uv run pytest -m "not network" --cov --cov-report=term-missing
	$(MAKE) pipeline

workshop-qr: ## Generate local QR images for the repository, molab and Codespaces links
	uv run scripts/generate_workshop_qr.py

student-notebook: ## Regenerate workshop.py from the facilitator notebook
	uv run python scripts/generate_student_notebook.py

ci: lint test ## Run the local quality checks and tests

gate: lint test-fast ## Mandatory RETOS gate: lint, fast tests and the 10 challenges
	uv run python scripts/gate.py

forecast-entities: ## Entity forecasts from the 2026 bulletins (needs --extra ml)
	uv run python -m dengue_pipeline.forecast_entities

forecast-facilities: ## Split entity forecasts into hospitalizations per facility
	uv run dengue-pipeline forecast-facilities

forecast-web: ## Write web/demo/forecast.js from the entity forecasts
	uv run python -m dengue_pipeline.forecast_web

forecast: forecast-entities forecast-facilities forecast-web ## Refresh the whole forecast chain

clean: ## Remove the regenerable warehouse and tool caches
	rm -rf data/dengue.duckdb data/dengue.duckdb.wal .pytest_cache .ruff_cache .mypy_cache .coverage htmlcov
