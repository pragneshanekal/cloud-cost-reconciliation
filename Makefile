PY  ?= python
DBT ?= dbt
AIRFLOW_PY ?= .venv-airflow/bin/python

.PHONY: all data load build test test-airflow dashboards clean

all: clean data build test   ## rebuild everything from scratch

data:            ## generate synthetic raw billing data (deterministic)
	$(PY) -m generator.generate --out data/raw

load:            ## load landing files into the warehouse (re-run safe)
	$(PY) -m pipeline.ingest --all

build: load      ## run dbt models + data tests
	cd dbt && $(DBT) build --profiles-dir .

test:            ## python tests (double count, re-run safety, gate, determinism)
	$(PY) -m pytest -q tests

test-airflow:    ## Airflow DAG tests (needs the airflow extra, see README)
	$(AIRFLOW_PY) -m pytest -q airflow/tests

dashboards:      ## export marts + review log, build the Evidence site into dashboards/build
	$(PY) -m pipeline.export_marts
	$(PY) scripts/render_review_page.py
	cd dashboards && npm run sources && npm run build:strict
	$(PY) scripts/check_site.py

clean:
	rm -rf data/raw data/published data/*.duckdb data/*.duckdb.wal dbt/target
