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
Say: This is a walkthrough of the cloud cost reconciliation repository. For each part, you'll hear what it does and where it sits in the data flow, so you know where to look in the code.
- What each file does, and where it sits in the data flow.
- A map, not a code explanation: so you know where to look.

## The problem
kind: problem
stage: none

### Platform vs invoices: $0.00. Naive sum: off by $268,689.
Say: Finance trusts the AWS and GCP invoices, and the platform has to match all six of them to the cent. Simply adding up the billing exports misses by about two hundred and sixty-nine thousand dollars, because GCP lists every credit twice: inside the usage row, and again as a separate line. The platform also has to explain every difference from the legacy cost tool.
- The platform must tie to all 6 AWS and GCP invoices (Oct–Dec 2026) to the cent.
- Adding up the exports does not: GCP repeats its nested credits as separate lines, so a plain SUM counts each credit twice.
- It must also explain every difference from the legacy cost tool.

## The whole flow
kind: flow
stage: none

### The full flow
Say: Here is the whole flow. A generator writes fake billing exports. They land as files, are loaded into DuckDB, and dbt turns them into FOCUS cost rows, team allocation and reporting marts. Tests and an Airflow month-close gate decide what can be published. Then the marts are exported, and GitHub Actions builds the Evidence dashboards and deploys them to Netlify.
- Generated exports are loaded into DuckDB (a Snowflake stand-in); dbt builds FOCUS rows, allocation and marts.
- Tests and a month-close gate decide what is published; GitHub Actions builds the dashboards for Netlify.

## Generator
stage: gen
say: First, the generator.

```text
generator/
  __init__.py
  generate.py
```

### generator/generate.py
Say: generate.py writes three months of fake billing data from a fixed seed: the AWS and GCP exports, invoices, a legacy tool export, bets and budgets, with the traps planted. The invoices are computed here, independently of the SQL that has to match them.
hl: generator/generate.py
Does: Writes three months of seeded fake billing exports, invoices, a legacy-tool export, bets and budgets, with the traps planted.
Fits: Step one, run by `make data`. Invoices are computed here, not in SQL.

## Landing files
stage: land
say: Next, the landing files.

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
Say: The exports land in data/raw: one folder per usage day, so a single day can be reloaded. Reference files sit next to them. This folder is rebuilt on every run, so it isn't in git.
hl: data/raw/aws_cur/usage_date=YYYY-MM-DD/, data/raw/gcp_billing/usage_date=YYYY-MM-DD/, data/raw/invoices/, data/raw/legacy/, data/raw/bets/, data/raw/budgets/, data/raw/_manifest.json
Does: One folder per usage day for each billing export, so a single day can be reloaded. Reference files sit beside them.
Fits: Written by the generator, read by ingest. Git-ignored.

## Ingest
stage: ingest
say: Next, ingest.

```text
pipeline/
  __init__.py
  ingest.py
  gate.py
  publish.py
  export_marts.py
```

### pipeline/ingest.py
Say: ingest.py loads those files into DuckDB. For each day it deletes that day's rows and inserts them again in one transaction, so running a day twice gives the same result.
hl: pipeline/ingest.py
Does: Loads landing files into DuckDB. Each day is deleted and re-inserted in one transaction, so a re-run replaces it.
Fits: Called by `make load` and both Airflow DAGs.

## dbt project setup
stage: stg, focus, alloc, marts
say: Now dbt, starting with the project setup.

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
Say: The project file and profile point dbt at the DuckDB warehouse, with one schema per model folder. portable.sql holds the few pieces of SQL that differ between DuckDB and Snowflake.
hl: dbt/dbt_project.yml, dbt/profiles.yml, dbt/macros/generate_schema_name.sql, dbt/macros/portable.sql
Does: Point dbt at DuckDB, one schema per model folder. `portable.sql` holds the DuckDB-vs-Snowflake differences.
Fits: Used by every `dbt build`.

### seeds/
Say: The seeds hold the list of teams, and a lookup that maps tag values and aliases to the right team. The allocation model reads them.
hl: dbt/seeds/_seeds.yml, dbt/seeds/teams.csv, dbt/seeds/team_lookup.csv
Does: The team list, and a lookup from tag values and aliases to a team, with tests.
Fits: Read by the allocation model.

## dbt staging
stage: stg
say: dbt staging.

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
Say: The sources file declares the raw tables that ingest created. The staging file tests that every billing line id is unique, which catches a day loaded twice.
hl: dbt/models/staging/_sources.yml, dbt/models/staging/_staging.yml
Does: Declare the raw tables, and test that billing line ids are unique.
Fits: Where dbt picks up from ingest.

### The billing staging models
Say: The billing staging models give one clean row per AWS or GCP line, with the tags pulled out. The GCP credits model unpacks the nested credits into rows of their own.
hl: dbt/models/staging/stg_aws_cur.sql, dbt/models/staging/stg_gcp_billing.sql, dbt/models/staging/stg_gcp_billing_credits.sql
Does: One typed row per AWS or GCP line, tags pulled out. The credits model explodes GCP's nested credits.
Fits: Feed the intermediate models and FOCUS.

### The reference staging models
Say: The other staging models tidy up the invoices, the legacy export, bets and budgets. Only the marts read them.
hl: dbt/models/staging/stg_invoices.sql, dbt/models/staging/stg_legacy_cost_by_team.sql, dbt/models/staging/stg_bets_daily.sql, dbt/models/staging/stg_budgets.sql
Does: Type the invoices, legacy export, bets and budgets.
Fits: Read only by the marts.

## dbt intermediate
stage: stg, focus
say: The intermediate models.

```text
dbt/models/intermediate/
  int_gcp_lines_classified.sql
  int_naive_cost_by_month.sql
```

### int_gcp_lines_classified.sql
Say: This model labels every GCP row. A separate credit line whose id matches a nested credit is a credit mirror: a duplicate of money already counted.
hl: dbt/models/intermediate/int_gcp_lines_classified.sql
Does: Labels each GCP row. A credit line whose id matches a nested credit is a `credit_mirror`: a duplicate.
Fits: Feeds FOCUS and the bridge.

### int_naive_cost_by_month.sql
Say: This one is the naive number: every line plus every nested credit, by invoice month. It exists only to show how wrong that is.
hl: dbt/models/intermediate/int_naive_cost_by_month.sql
Does: The naive number: every line plus every nested credit, by invoice month.
Fits: Kept only to show how wrong it is.

## FOCUS model
stage: focus
say: The FOCUS model.

```text
dbt/models/focus/
  _focus.yml
  focus_cost.sql
  fct_cost_allocated.sql
```

### focus_cost.sql and _focus.yml
Say: focus cost puts AWS and GCP into one table with FOCUS standard columns. Nested credits become credit rows, and the mirror lines are dropped. Its YAML file tests the ids and charge categories.
hl: dbt/models/focus/focus_cost.sql, dbt/models/focus/_focus.yml
Does: AWS and GCP in one FOCUS-standard table. Nested credits become Credit rows; mirror lines are dropped.
Fits: Feeds allocation and reconciliation.

## Allocation
stage: alloc
say: Allocation.

```text
dbt/models/focus/
  _focus.yml
  focus_cost.sql
  fct_cost_allocated.sql
dbt/seeds/
  team_lookup.csv
```

### fct_cost_allocated.sql
Say: The allocation model gives every row a team, from its tags and the lookup seed. Anything that doesn't match goes to Unallocated, which stays visible and is never spread across teams.
hl: dbt/models/focus/fct_cost_allocated.sql, dbt/seeds/team_lookup.csv
Does: Gives each row a team from its tags. No match: Unallocated, kept visible, never spread.
Fits: Feeds every team-level mart.

## Marts
stage: marts
say: The marts.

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
Say: Invoice reconciliation compares each invoice with the platform, per provider and month, with the naive total alongside. The month-close gate and the landing page read it.
hl: dbt/models/marts/rpt_invoice_reconciliation.sql
Does: Invoice vs platform per provider and month, naive total beside it.
Fits: Read by the gate and the landing page.

### rpt_reconciliation_bridge.sql
Say: The reconciliation bridge walks from the naive sum to the invoice step by step, ending with a residual that must be zero.
hl: dbt/models/marts/rpt_reconciliation_bridge.sql
Does: Steps from the naive sum to the invoice, with a residual that must be zero.
Fits: Read by the gate and the Bridge page.

### Legacy parity
Say: The legacy parity marts compare the platform with the legacy tool by team and month, and give every difference a named cause.
hl: dbt/models/marts/rpt_legacy_parity.sql, dbt/models/marts/rpt_legacy_parity_bridge.sql
Does: Platform vs the legacy tool by team and month; each difference gets a named cause.
Fits: Read by the Parity page.

### Spend, budget and unit economics
Say: The other marts cover daily spend by team, a run-rate forecast, budget variance, and cost per thousand bets.
hl: dbt/models/marts/rpt_spend_daily.sql, dbt/models/marts/rpt_run_rate_daily.sql, dbt/models/marts/rpt_budget_variance.sql, dbt/models/marts/rpt_unit_economics_daily.sql
Does: Net cost by day and team, run-rate, budget variance, cost per 1K bets.
Fits: Read by the Spend and Unit economics pages.

## dbt data tests
stage: tests
say: Next, the tests. First, the dbt data tests.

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
Say: Two dbt tests run at month close: the platform must equal the invoice to the cent, and the bridge must have no residual. Daily runs skip them.
hl: dbt/tests/assert_invoice_tie_out.sql, dbt/tests/assert_bridge_explains_every_dollar.sql
Does: Platform equals invoice to the cent; the bridge has no residual.
Fits: Skipped by daily runs, enforced at month close.

### Cross-layer and business-rule tests
Say: The other dbt tests check that totals agree between layers, that dropped credits are true copies, and that legacy and budget numbers are fully explained.
hl: dbt/tests/assert_focus_total_equals_source.sql, dbt/tests/assert_gcp_credit_mirrors_match_nested.sql, dbt/tests/assert_allocated_plus_unallocated_equals_total.sql, dbt/tests/assert_legacy_parity_fully_explained.sql, dbt/tests/assert_budget_variance_matches_spend.sql
Does: Totals agree between layers, dropped credits are true copies, legacy and budget numbers are explained.
Fits: Each file says what makes it fail.

## Python tests
stage: tests
say: The Python tests.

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
Say: conftest provides shared fixtures. The determinism test runs the generator twice and checks the files are identical.
hl: tests/conftest.py, tests/test_generator_determinism.py
Does: Shared fixtures, and a check that two generator runs are identical.
Fits: Run by `make test`.

### test_double_count.py
Say: The double count test shows the trap is really in the raw data, that a naive model fails the invoice check, and that the platform passes it.
hl: tests/test_double_count.py
Does: Shows the trap is in the raw data, a naive model fails the invoice check, the platform passes.
Fits: Checks against the generator's invoices.

### Re-run, gate and export tests
Say: The others check that reloading a day changes nothing, that the gate blocks an invoice one cent off, and that the export refuses a month that fails.
hl: tests/test_rerun_safety.py, tests/test_month_close_gate.py, tests/test_export_gate.py
Does: Reloading a day changes nothing; the gate blocks an invoice one cent off; the export refuses a failed month.
Fits: Guard the `pipeline/` code.

## Airflow
stage: airflow
say: Airflow.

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
Say: The daily DAG loads the day that just ended and rebuilds the dbt models. If a task fails, it raises an alert.
hl: airflow/dags/cloud_cost_pipeline.py
Does: `cloud_cost_daily`: load the day that just ended, then dbt build. Failures raise an alert.
Fits: `make load` and `make build`, scheduled.

### Month-close DAG and the gate
Say: The month-close DAG reloads the month, rebuilds, runs the gate, then publishes. gate.py stops the run unless every invoice ties out. This is what blocks publishing.
hl: airflow/dags/cloud_cost_pipeline.py, pipeline/gate.py, pipeline/publish.py
Does: `cloud_cost_month_close`: reload, build, gate, publish. `gate.py` stops the run unless every invoice ties.
Fits: What blocks publishing.

### airflow/tests/test_dags.py
Say: The DAG tests run the real DAGs against a copy of the warehouse: a broken invoice must fail the gate, and re-runs must change nothing.
hl: airflow/tests/test_dags.py
Does: Runs the real DAGs on a warehouse copy: broken invoice fails the gate, re-runs change nothing.
Fits: Run by `make test-airflow`.

## Export
stage: export
say: Export.

```text
pipeline/
  export_marts.py
scripts/
  render_review_page.py
  check_site.py
```

### pipeline/export_marts.py
Say: export marts runs the gate for every month, then writes each mart to Parquet for the dashboards. If any month fails, nothing is written.
hl: pipeline/export_marts.py
Does: Runs the gate for every month, then writes each mart to Parquet. Any failure: nothing written.
Fits: Warehouse to dashboards.

### scripts/render_review_page.py
Say: This script copies the review log into a dashboard page, word for word.
hl: scripts/render_review_page.py
Does: Copies `REVIEW_LOG.md` into a dashboard page, verbatim.
Fits: Run by `make dashboards`.

## Dashboards
stage: evidence
say: The dashboards.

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
Say: The dashboards are an Evidence project. Each source file reads one exported Parquet file.
hl: dashboards/evidence.config.yaml, dashboards/package.json, dashboards/sources/warehouse/connection.yaml, dashboards/sources/warehouse/invoice_reconciliation.sql, dashboards/sources/warehouse/reconciliation_bridge.sql, dashboards/sources/warehouse/legacy_parity.sql, dashboards/sources/warehouse/legacy_parity_bridge.sql, dashboards/sources/warehouse/spend_daily.sql, dashboards/sources/warehouse/run_rate_daily.sql, dashboards/sources/warehouse/budget_variance.sql, dashboards/sources/warehouse/unit_economics_daily.sql
Does: An Evidence.dev project. Each source file reads one exported Parquet mart.
Fits: Reads the export.

### pages/
Say: The pages are markdown with SQL queries and charts. This is the end of the data flow: what you see on the live site.
hl: dashboards/pages/index.md, dashboards/pages/spend.md, dashboards/pages/bridge.md, dashboards/pages/parity.md, dashboards/pages/unit-economics.md
Does: Markdown pages with SQL and charts; the review page is generated.
Fits: The end of the flow: the live site.

## CI and deploy
stage: ci, netlify
say: CI and deploy.

```text
.github/
  workflows/
    ci.yml
scripts/
  check_site.py
```

### ci.yml and check_site.py
Say: On every push, GitHub Actions runs make all, the Airflow tests and the dashboard build. check site fails the build if a page shows an error. On main, it deploys to Netlify.
hl: .github/workflows/ci.yml, scripts/check_site.py
Does: On every push: `make all`, Airflow tests, `make dashboards`; `check_site.py` fails on broken pages.
Fits: On `main`, deploys to Netlify.

## Makefile
stage: gen, land, ingest, stg, focus, alloc, marts, tests, evidence
say: The Makefile, which ties the stages together.

```text
Makefile
pyproject.toml
requirements.txt
requirements-airflow.txt
```

### Makefile
Say: It has one target per stage, and make all rebuilds everything from scratch. CI uses the same targets.
hl: Makefile, pyproject.toml, requirements.txt, requirements-airflow.txt
Does: One target per stage. `make all` rebuilds from scratch. Airflow has its own requirements file.
Fits: The entry point; CI uses it too.

## The double-count trap, end to end
kind: text
stage: gen, stg, focus, marts, tests
say: Now, the trap where GCP credits get counted twice, from start to finish.

### Where the trap lives
Say: The trap is created in generate.py, found by the classification model, and removed in focus cost. The double count test and the credit mirror test prove that no real money is lost.
- Created: `generator/generate.py`, in `gen_gcp`, emits credit lines that repeat the nested credits.
- Found: `int_gcp_lines_classified.sql` marks them `credit_mirror` by matching credit ids.
- Removed: `focus_cost.sql` leaves them out, so they never reach FOCUS.
- Proven: `tests/test_double_count.py` and `assert_gcp_credit_mirrors_match_nested.sql`.

## Independent review
kind: text
stage: none

### REVIEW_LOG.md and the review skill
Say: Alongside the flow, the review skill describes an independent review, where every finding needs a failing check. The review log records thirteen verified findings, and the dashboard shows it as a page.
- `.claude/skills/data-pipeline-review/SKILL.md`: a fresh reviewer; every finding needs a failing check.
- `REVIEW_LOG.md`: 13 verified findings, with before, after and fix commit.
- Beside the flow; shown as the "What review caught" page.

## How to run it
kind: text
stage: none

### Run it
Say: To run it: make all rebuilds everything in about a minute. make test airflow runs the DAG tests, and make dashboards builds the site.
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
Say: A good reading order: the README and the Makefile, then the generator, ingest, and the dbt models folder by folder. Then the tests, the Airflow DAGs and the review log.
- `README.md`, then `Makefile` for the order of steps.
- `generator/generate.py`, `pipeline/ingest.py`, then `dbt/models/` folder by folder.
- `dbt/tests/` and `tests/`, then the Airflow DAGs and `REVIEW_LOG.md`.
