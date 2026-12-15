# Walkthrough video: slide script

This file is the single source of the video's text. `render.py` parses it, draws
one 1920×1080 slide per `###` heading (plus a "you are here" map at the start of
each file section) and assembles them into `walkthrough.mp4` with ffmpeg.

Format, for editing:

- `## Section title` starts a section. `stage:` lists the flow-diagram boxes to
  highlight (gen, land, ingest, stg, focus, alloc, marts, tests, airflow, export,
  evidence, ci, netlify, or none). `kind:` is title, problem, flow or text; the
  default is a file section (file tree on the left, captions on the right).
- A fenced `text` block under a section is the file tree shown on its slides.
- `### Slide title` starts a slide. `hl:` lists tree paths to highlight. `Does:`
  and `Fits:` are the two captions. In other kinds, `- ` lines are bullets and a
  fenced `bash` block is shown as commands.

Slide time is derived from the caption length (see `seconds()` in `render.py`).
`render.py` checks that every tree path and every backquoted repo path exists.

## Cloud cost reconciliation
kind: title
stage: none

### A walkthrough of the repository
- What each file does, and where it sits in the data flow.
- A map, not a code explanation: so you know where to look.

## The problem
kind: problem
stage: none

### Platform vs invoices: $0.00. Naive sum: off by $268,689.
- The platform must tie to all 6 AWS and GCP invoices (Oct–Dec 2026) to the cent.
- Adding up the exports does not: GCP repeats its nested credits as separate lines, so a plain SUM counts each credit twice.
- It must also explain every difference from the legacy cost tool.

## The whole flow
kind: flow
stage: none

### The full flow
- Generated exports are loaded into DuckDB (a Snowflake stand-in); dbt builds FOCUS rows, allocation and marts.
- Tests and a month-close gate decide what is published; GitHub Actions builds the dashboards for Netlify.

## Generator
stage: gen

```text
generator/
  __init__.py
  generate.py
```

### generator/generate.py
hl: generator/generate.py
Does: Writes three months of seeded fake billing exports, invoices, a legacy-tool export, bets and budgets, with the traps planted.
Fits: Step one, run by `make data`. Invoices are computed here, not in SQL.

## Landing files
stage: land

```text
data/
  raw/
    aws_cur/usage_date=YYYY-MM-DD/
    gcp_billing/usage_date=YYYY-MM-DD/
    invoices/
    legacy/
    bets/
    budgets/
    _manifest.json
  warehouse.duckdb
```

### data/raw/
hl: data/raw/aws_cur/usage_date=YYYY-MM-DD/, data/raw/gcp_billing/usage_date=YYYY-MM-DD/, data/raw/invoices/, data/raw/legacy/, data/raw/bets/, data/raw/budgets/, data/raw/_manifest.json
Does: One folder per usage day for each billing export, so a single day can be reloaded. Reference files sit beside them.
Fits: Written by the generator, read by ingest. Git-ignored.

## Ingest
stage: ingest

```text
pipeline/
  __init__.py
  ingest.py
  gate.py
  publish.py
  export_marts.py
```

### pipeline/ingest.py
hl: pipeline/ingest.py
Does: Loads landing files into DuckDB. Each day is deleted and re-inserted in one transaction, so a re-run replaces it.
Fits: Called by `make load` and both Airflow DAGs.

## dbt project setup
stage: stg, focus, alloc, marts

```text
dbt/
  dbt_project.yml
  profiles.yml
  macros/
    generate_schema_name.sql
    portable.sql
  seeds/
    _seeds.yml
    teams.csv
    team_lookup.csv
  models/
  tests/
```

### Project, profile and macros
hl: dbt/dbt_project.yml, dbt/profiles.yml, dbt/macros/generate_schema_name.sql, dbt/macros/portable.sql
Does: Point dbt at DuckDB, one schema per model folder. `portable.sql` holds the DuckDB-vs-Snowflake differences.
Fits: Used by every `dbt build`.

### seeds/
hl: dbt/seeds/_seeds.yml, dbt/seeds/teams.csv, dbt/seeds/team_lookup.csv
Does: The team list, and a lookup from tag values and aliases to a team, with tests.
Fits: Read by the allocation model.

## dbt staging
stage: stg

```text
dbt/models/staging/
  _sources.yml
  _staging.yml
  stg_aws_cur.sql
  stg_gcp_billing.sql
  stg_gcp_billing_credits.sql
  stg_invoices.sql
  stg_legacy_cost_by_team.sql
  stg_bets_daily.sql
  stg_budgets.sql
```

### _sources.yml and _staging.yml
hl: dbt/models/staging/_sources.yml, dbt/models/staging/_staging.yml
Does: Declare the raw tables, and test that billing line ids are unique.
Fits: Where dbt picks up from ingest.

### The billing staging models
hl: dbt/models/staging/stg_aws_cur.sql, dbt/models/staging/stg_gcp_billing.sql, dbt/models/staging/stg_gcp_billing_credits.sql
Does: One typed row per AWS or GCP line, tags pulled out. The credits model explodes GCP's nested credits.
Fits: Feed the intermediate models and FOCUS.

### The reference staging models
hl: dbt/models/staging/stg_invoices.sql, dbt/models/staging/stg_legacy_cost_by_team.sql, dbt/models/staging/stg_bets_daily.sql, dbt/models/staging/stg_budgets.sql
Does: Type the invoices, legacy export, bets and budgets.
Fits: Read only by the marts.

## dbt intermediate
stage: stg, focus

```text
dbt/models/intermediate/
  int_gcp_lines_classified.sql
  int_naive_cost_by_month.sql
```

### int_gcp_lines_classified.sql
hl: dbt/models/intermediate/int_gcp_lines_classified.sql
Does: Labels each GCP row. A credit line whose id matches a nested credit is a `credit_mirror`: a duplicate.
Fits: Feeds FOCUS and the bridge.

### int_naive_cost_by_month.sql
hl: dbt/models/intermediate/int_naive_cost_by_month.sql
Does: The naive number: every line plus every nested credit, by invoice month.
Fits: Kept only to show how wrong it is.

## FOCUS model
stage: focus

```text
dbt/models/focus/
  _focus.yml
  focus_cost.sql
  fct_cost_allocated.sql
```

### focus_cost.sql and _focus.yml
hl: dbt/models/focus/focus_cost.sql, dbt/models/focus/_focus.yml
Does: AWS and GCP in one FOCUS-standard table. Nested credits become Credit rows; mirror lines are dropped.
Fits: Feeds allocation and reconciliation.

## Allocation
stage: alloc

```text
dbt/models/focus/
  _focus.yml
  focus_cost.sql
  fct_cost_allocated.sql
dbt/seeds/
  team_lookup.csv
```

### fct_cost_allocated.sql
hl: dbt/models/focus/fct_cost_allocated.sql, dbt/seeds/team_lookup.csv
Does: Gives each row a team from its tags. No match: Unallocated, kept visible, never spread.
Fits: Feeds every team-level mart.

## Marts
stage: marts

```text
dbt/models/marts/
  rpt_invoice_reconciliation.sql
  rpt_reconciliation_bridge.sql
  rpt_legacy_parity.sql
  rpt_legacy_parity_bridge.sql
  rpt_spend_daily.sql
  rpt_run_rate_daily.sql
  rpt_budget_variance.sql
  rpt_unit_economics_daily.sql
```

### rpt_invoice_reconciliation.sql
hl: dbt/models/marts/rpt_invoice_reconciliation.sql
Does: Invoice vs platform per provider and month, naive total beside it.
Fits: Read by the gate and the landing page.

### rpt_reconciliation_bridge.sql
hl: dbt/models/marts/rpt_reconciliation_bridge.sql
Does: Steps from the naive sum to the invoice, with a residual that must be zero.
Fits: Read by the gate and the Bridge page.

### Legacy parity
hl: dbt/models/marts/rpt_legacy_parity.sql, dbt/models/marts/rpt_legacy_parity_bridge.sql
Does: Platform vs the legacy tool by team and month; each difference gets a named cause.
Fits: Read by the Parity page.

### Spend, budget and unit economics
hl: dbt/models/marts/rpt_spend_daily.sql, dbt/models/marts/rpt_run_rate_daily.sql, dbt/models/marts/rpt_budget_variance.sql, dbt/models/marts/rpt_unit_economics_daily.sql
Does: Net cost by day and team, run-rate, budget variance, cost per 1K bets.
Fits: Read by the Spend and Unit economics pages.

## dbt data tests
stage: tests

```text
dbt/tests/
  assert_invoice_tie_out.sql
  assert_bridge_explains_every_dollar.sql
  assert_focus_total_equals_source.sql
  assert_gcp_credit_mirrors_match_nested.sql
  assert_allocated_plus_unallocated_equals_total.sql
  assert_legacy_parity_fully_explained.sql
  assert_budget_variance_matches_spend.sql
```

### Month-close tests
hl: dbt/tests/assert_invoice_tie_out.sql, dbt/tests/assert_bridge_explains_every_dollar.sql
Does: Platform equals invoice to the cent; the bridge has no residual.
Fits: Skipped by daily runs, enforced at month close.

### Cross-layer and business-rule tests
hl: dbt/tests/assert_focus_total_equals_source.sql, dbt/tests/assert_gcp_credit_mirrors_match_nested.sql, dbt/tests/assert_allocated_plus_unallocated_equals_total.sql, dbt/tests/assert_legacy_parity_fully_explained.sql, dbt/tests/assert_budget_variance_matches_spend.sql
Does: Totals agree between layers, dropped credits are true copies, legacy and budget numbers are explained.
Fits: Each file says what makes it fail.

## Python tests
stage: tests

```text
tests/
  __init__.py
  conftest.py
  test_double_count.py
  test_rerun_safety.py
  test_month_close_gate.py
  test_export_gate.py
  test_generator_determinism.py
```

### conftest.py and test_generator_determinism.py
hl: tests/conftest.py, tests/test_generator_determinism.py
Does: Shared fixtures, and a check that two generator runs are identical.
Fits: Run by `make test`.

### test_double_count.py
hl: tests/test_double_count.py
Does: Shows the trap is in the raw data, a naive model fails the invoice check, the platform passes.
Fits: Checks against the generator's invoices.

### Re-run, gate and export tests
hl: tests/test_rerun_safety.py, tests/test_month_close_gate.py, tests/test_export_gate.py
Does: Reloading a day changes nothing; the gate blocks an invoice one cent off; the export refuses a failed month.
Fits: Guard the `pipeline/` code.

## Airflow
stage: airflow

```text
airflow/
  dags/
    cloud_cost_pipeline.py
  tests/
    test_dags.py
pipeline/
  gate.py
  publish.py
```

### Daily DAG
hl: airflow/dags/cloud_cost_pipeline.py
Does: `cloud_cost_daily`: load the day that just ended, then dbt build. Failures raise an alert.
Fits: `make load` and `make build`, scheduled.

### Month-close DAG and the gate
hl: airflow/dags/cloud_cost_pipeline.py, pipeline/gate.py, pipeline/publish.py
Does: `cloud_cost_month_close`: reload, build, gate, publish. `gate.py` stops the run unless every invoice ties.
Fits: What blocks publishing.

### airflow/tests/test_dags.py
hl: airflow/tests/test_dags.py
Does: Runs the real DAGs on a warehouse copy: broken invoice fails the gate, re-runs change nothing.
Fits: Run by `make test-airflow`.

## Export
stage: export

```text
pipeline/
  export_marts.py
scripts/
  render_review_page.py
  check_site.py
```

### pipeline/export_marts.py
hl: pipeline/export_marts.py
Does: Runs the gate for every month, then writes each mart to Parquet. Any failure: nothing written.
Fits: Warehouse to dashboards.

### scripts/render_review_page.py
hl: scripts/render_review_page.py
Does: Copies `REVIEW_LOG.md` into a dashboard page, verbatim.
Fits: Run by `make dashboards`.

## Dashboards
stage: evidence

```text
dashboards/
  evidence.config.yaml
  package.json
  sources/warehouse/
    connection.yaml
    invoice_reconciliation.sql
    reconciliation_bridge.sql
    legacy_parity.sql
    legacy_parity_bridge.sql
    spend_daily.sql
    run_rate_daily.sql
    budget_variance.sql
    unit_economics_daily.sql
  pages/
    index.md
    spend.md
    bridge.md
    parity.md
    unit-economics.md
```

### sources/
hl: dashboards/evidence.config.yaml, dashboards/package.json, dashboards/sources/warehouse/connection.yaml, dashboards/sources/warehouse/invoice_reconciliation.sql, dashboards/sources/warehouse/reconciliation_bridge.sql, dashboards/sources/warehouse/legacy_parity.sql, dashboards/sources/warehouse/legacy_parity_bridge.sql, dashboards/sources/warehouse/spend_daily.sql, dashboards/sources/warehouse/run_rate_daily.sql, dashboards/sources/warehouse/budget_variance.sql, dashboards/sources/warehouse/unit_economics_daily.sql
Does: An Evidence.dev project. Each source file reads one exported Parquet mart.
Fits: Reads the export.

### pages/
hl: dashboards/pages/index.md, dashboards/pages/spend.md, dashboards/pages/bridge.md, dashboards/pages/parity.md, dashboards/pages/unit-economics.md
Does: Markdown pages with SQL and charts; the review page is generated.
Fits: The end of the flow: the live site.

## CI and deploy
stage: ci, netlify

```text
.github/
  workflows/
    ci.yml
scripts/
  check_site.py
```

### ci.yml and check_site.py
hl: .github/workflows/ci.yml, scripts/check_site.py
Does: On every push: `make all`, Airflow tests, `make dashboards`; `check_site.py` fails on broken pages.
Fits: On `main`, deploys to Netlify.

## Makefile
stage: gen, land, ingest, stg, focus, alloc, marts, tests, evidence

```text
Makefile
pyproject.toml
requirements.txt
requirements-airflow.txt
```

### Makefile
hl: Makefile, pyproject.toml, requirements.txt, requirements-airflow.txt
Does: One target per stage. `make all` rebuilds from scratch. Airflow has its own requirements file.
Fits: The entry point; CI uses it too.

## The double-count trap, end to end
kind: text
stage: gen, stg, focus, marts, tests

### Where the trap lives
- Created: `generator/generate.py`, in `gen_gcp`, emits credit lines that repeat the nested credits.
- Found: `int_gcp_lines_classified.sql` marks them `credit_mirror` by matching credit ids.
- Removed: `focus_cost.sql` leaves them out, so they never reach FOCUS.
- Proven: `tests/test_double_count.py` and `assert_gcp_credit_mirrors_match_nested.sql`.

## Independent review
kind: text
stage: none

### REVIEW_LOG.md and the review skill
- `.claude/skills/data-pipeline-review/SKILL.md`: a fresh reviewer; every finding needs a failing check.
- `REVIEW_LOG.md`: 13 verified findings, with before, after and fix commit.
- Beside the flow; shown as the "What review caught" page.

## How to run it
kind: text
stage: none

### Run it
- Rebuild everything from scratch, about a minute:
```bash
make all
```
- Airflow DAG tests (own virtualenv, see README):
```bash
DBT_BIN="$(which dbt)" make test-airflow
```
- Export the marts and build the dashboards:
```bash
(cd dashboards && npm ci) && make dashboards
```

## Where to start reading
kind: text
stage: none

### Suggested reading order
- `README.md`, then `Makefile` for the order of steps.
- `generator/generate.py`, `pipeline/ingest.py`, then `dbt/models/` folder by folder.
- `dbt/tests/` and `tests/`, then the Airflow DAGs and `REVIEW_LOG.md`.
