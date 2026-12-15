PY ?= python

.PHONY: all data build test clean

all: data build test

data:            ## generate synthetic raw billing data (deterministic)
	$(PY) -m generator.generate --out data/raw

build:           ## run dbt models
	cd dbt && dbt build --profiles-dir .

test:            ## python tests (re-run safety, double-count proofs)
	$(PY) -m pytest -q tests

clean:
	rm -rf data/raw data/*.duckdb dbt/target
