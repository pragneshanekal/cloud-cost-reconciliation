# Cloud cost reconciliation

AWS and GCP billing exports → one FOCUS-standard cost model → reconciled to
**$0.00** against the provider invoices, with team-by-team parity against a legacy
cost tool before cutover, and cost per 1K bets as the unit metric.

**Live dashboards:** https://cloud-cost-reconciliation.netlify.app

Everything runs locally: DuckDB stands in for Snowflake, Evidence.dev for the BI
layer, and a seeded generator for the cloud accounts.

| Result (Oct–Dec 2026, 6 invoices) | |
|---|---|
| Platform vs invoices | **$0.00** on every invoice |
| Naive "sum everything" vs invoices | off by **$268,689** — every GCP credit counted twice |
| Legacy tool vs platform | every team-month difference assigned to a named cause; **$0.00 unexplained** |

## Walkthrough

An 8-minute narrated, captioned video tour of the repository: what each file does and
where it sits in the data flow: [`docs/walkthrough/walkthrough.mp4`](docs/walkthrough/walkthrough.mp4).
It is rendered from [`docs/walkthrough/script.md`](docs/walkthrough/script.md) by
`python docs/walkthrough/render.py` (Pillow, Piper offline text-to-speech and ffmpeg;
see `docs/walkthrough/requirements.txt`).

## The problem

Finance has two numbers it trusts — the AWS and GCP invoices — and a cost platform
whose total never quite matches them. Before retiring the legacy cost tool the new
platform has to:

1. tie out to each provider invoice **to the cent**, every month;
2. explain every dollar of difference against the naive number people compute
   by adding up the exports;
3. explain, team by team, why it differs from the legacy tool.

## How the double-count trap works

GCP's billing export puts credits **inside** each usage row, in a nested
`credits` array. This feed also emits **separate credit lines** that repeat
those same credits as daily summaries. A `SUM()` over everything counts each
credit twice.

One Compute Engine row, for example:

```text
usage row        cost  100.00   credits: [{id: "sud-compute", amount: -18.00}]
credit line      cost  -18.00   adjustment_info.id = "sud-compute"   ← the same $18
```

| Approach | Arithmetic | Result |
|---|---|---|
| Naive: every line + every nested credit | 100.00 − 18.00 − 18.00 | **64.00** ✗ |
| Platform: usage + nested credits, drop credit lines that repeat a nested credit id | 100.00 − 18.00 | **82.00** ✓ (= invoice) |

The separate lines are matched to nested credits **by credit id, not by amount**.
Genuine standalone adjustments (an SLA credit, a billing correction) have ids that
never appear nested, so they are kept. A test checks that each separate credit
line equals its nested counterpart for the same day, project, service and credit,
so dropping the lines can never lose real money.

The second trap is timing: GCP usage from the last day of a month can arrive late
and carry the next `invoice.month` (so do the credit lines that repeat it).
Invoices are reconciled by invoice month; team, budget and unit-economics views
use the usage date.

The "naive" number has one definition everywhere: every line plus every nested
credit, grouped by invoice month like the invoice. Its gap to the invoice is the
double count and nothing else.

## Architecture

```mermaid
flowchart LR
  subgraph gen["generator/ (seeded)"]
    AWS["AWS CUR 2.0<br/>parquet, daily"]
    GCP["GCP billing export<br/>JSONL, nested credits"]
    INV["invoices.csv"]
    LEG["legacy export<br/>team × month"]
    BETS["bets_daily.csv"]
    BUD["budgets.csv"]
  end
  subgraph wh["DuckDB warehouse (Snowflake stand-in)"]
    RAW["raw.*<br/>replace-by-day ingest"]
    STG["staging<br/>one model per source"]
    FOCUS["focus_cost<br/>FOCUS schema"]
    ALLOC["fct_cost_allocated<br/>tag rules → team / Unallocated"]
    MARTS["marts<br/>invoice reconciliation · bridge<br/>legacy parity · unit economics<br/>budget / run-rate"]
  end
  AWS & GCP & INV & LEG & BETS & BUD --> RAW --> STG --> FOCUS --> ALLOC --> MARTS
  subgraph af["Airflow"]
    D["cloud_cost_daily<br/>ingest day → dbt build"]
    M["cloud_cost_month_close<br/>reload → dbt → GATE → publish"]
  end
  MARTS -. gate reads .-> M
  MARTS --> EXP["Parquet export<br/>(refuses unless every invoiced month passes the gate)"] --> EV["Evidence.dev site<br/>(Netlify via GitHub Actions)"]
```

- **Staging** (`dbt/models/staging`): typed, renamed, tags pulled out of the AWS
  `resource_tags` map and GCP `labels` array; nested GCP credits exploded.
- **FOCUS** (`focus_cost`): `BilledCost`, `EffectiveCost`, `ChargeCategory`
  (Usage / Credit / Adjustment), `ChargePeriodStart`, `BillingPeriodStart`,
  `ProviderName`, `ServiceName`, `Tags`, …; non-FOCUS columns are `x_` prefixed.
  GCP nested credits become their own Credit rows; repeated credit lines are dropped.
- **Allocation** (`fct_cost_allocated`): `team` tag → variant key (`Team`,
  `team_name`) → `owner` tag, values trimmed, lower-cased and alias-mapped via
  `seeds/team_lookup.csv`. No match → **Unallocated**, kept visible, never spread.
- **Marts:** invoice reconciliation, naive-to-invoice bridge, legacy parity (with
  named causes), daily spend, cost per 1K bets, budget variance and run-rate forecast.

One metric definition throughout: **net cost** = sum of `EffectiveCost` over all
charge categories (usage, credits, refunds/adjustments). Cost per 1K bets = net cost
of the day ÷ bets placed × 1,000.

SQL is plain ANSI apart from five dialect-specific constructs (map access, array
filter, JSON, unnest, struct fields), which live in `dbt/macros/portable.sql` with a
DuckDB and a Snowflake implementation.

## Legacy parity: named causes

| Cause | What the legacy tool does |
|---|---|
| Credits & refunds | Reports pre-credit cost |
| Tag rules | Only the exact `team` key with an exact team name counts; `Team`, `owner`, aliases and stray spaces fall into its own "Untagged" bucket |
| Timing | Books the last calendar day of a month into the next month |
| Rounding | Reports cents per team-month |

The parity mart recomputes what the legacy tool *should* report from platform data.
`unexplained` = legacy export − that expectation, and it must be $0.00. Only months
whose usage days are all loaded are compared; a month in progress cannot match a
legacy number for the whole month. A legacy bucket we have no team for stays in the
comparison as unexplained.

## Run it

Requires Python 3.11+ (tested on 3.13) and Node 18+.

```bash
python -m venv .venv && . .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
make all
```

`make all` wipes and regenerates everything: the seeded data (~321k line items),
the warehouse load, `dbt build` (models + data tests) and pytest. It takes about a
minute.

Airflow lives in its own virtualenv because its pins clash with dbt's:

```bash
python -m venv .venv-airflow && .venv-airflow/bin/pip install -r requirements-airflow.txt
```

```bash
DBT_BIN="$(which dbt)" make test-airflow
```

Run the DAGs yourself:

```bash
export AIRFLOW_HOME=$PWD/airflow/airflow_home AIRFLOW__CORE__DAGS_FOLDER=$PWD/airflow/dags AIRFLOW__CORE__LOAD_EXAMPLES=False DBT_BIN="$(which dbt)"
```

```bash
.venv-airflow/bin/airflow db migrate && .venv-airflow/bin/airflow dags test cloud_cost_daily 2026-11-30
```

```bash
.venv-airflow/bin/airflow dags test cloud_cost_month_close 2026-12-03
```

Dashboards:

```bash
(cd dashboards && npm ci) && make dashboards
```

`make dashboards` exports the marts to Parquet, renders `REVIEW_LOG.md` into a page
and runs a strict Evidence build into `dashboards/build`. The site reads the Parquet
snapshot, not the warehouse file (Evidence's DuckDB driver is an older major
version than the pipeline's). Evidence's in-browser DuckDB downloads its Parquet
extension from extensions.duckdb.org, so the build needs that host reachable.

## Airflow

- **`cloud_cost_daily`:** a data-interval timetable, so the run that fires at
  D+1 00:00 loads usage day D (the day that ended). `ingest_day` deletes and
  re-inserts that day's partition in one transaction, then `dbt_build` rebuilds the
  models. Re-running a day changes nothing.
- **`cloud_cost_month_close`:** `reload_month` (invoices, every day of the month,
  and any earlier day whose GCP file holds rows invoiced in this month) → `dbt_build` →
  `reconciliation_gate` → `publish`. The gate raises `AirflowFailException` with
  retries off when any invoice of the month does not tie to the cent, an invoice
  is missing, or the bridge has a residual. A mismatch is permanent, so retrying
  would only delay the alert. `publish` runs only after the gate passes.
- Ingest and dbt retry twice. Every task failure calls `on_failure_callback`,
  which logs an alert and appends it to `data/alerts.log`.

## Tests, and what makes each one fail

Every test is there because it can fail. The defect that trips it is noted next
to the test in the code.

| Test | Fails when |
|---|---|
| `tests/test_double_count.py::test_raw_gcp_export_contains_duplicated_credits` | the trap is absent from raw data (nothing to de-duplicate) |
| `…::test_naive_model_fails_the_double_count_check` | the tie-out check cannot detect the double count (the naive model must fail it) |
| `…::test_platform_model_ties_to_invoices` | FOCUS keeps repeated credit lines, drops nested credits or groups GCP by usage month |
| `…::test_reported_double_count_matches_raw` | the mart's reported double count differs from the raw duplicated-credit total for any month |
| `tests/test_rerun_safety.py` (2 tests) | ingest appends instead of replacing a day (rows/totals change on re-run), at the raw layer and end to end through dbt |
| `tests/test_month_close_gate.py` (4 tests) | the gate passes a month whose invoice is off by $0.01, one with a missing invoice, or one where a provider's data and invoice are both missing; or it blocks a month that ties |
| `tests/test_export_gate.py` (2 tests) | the dashboard export publishes marts while any invoiced month fails the gate, or refuses a warehouse that ties |
| `tests/test_generator_determinism.py` | anything unseeded leaks into the generator (two runs differ) |
| `dbt: assert_invoice_tie_out` | platform ≠ invoice for any provider-month (month-close tag) |
| `dbt: assert_focus_total_equals_source` | FOCUS total or usage row count ≠ raw landing tables (fan-out, dropped charge types, lost credits) |
| `dbt: assert_allocated_plus_unallocated_equals_total` | allocation changes the grain or total, or Unallocated disappears |
| `dbt: assert_gcp_credit_mirrors_match_nested` | a separate GCP credit line is not an exact copy of a nested credit (dropping it would lose money) |
| `dbt: assert_bridge_explains_every_dollar` | naive + bridge steps ≠ FOCUS total at full precision (e.g. credit lines keyed on usage month), or platform ≠ invoice |
| `dbt: assert_legacy_parity_fully_explained` | any team-month legacy difference (for fully loaded months) is not explained by a named cause, including a legacy bucket we do not know |
| `dbt: assert_budget_variance_matches_spend` | the budget mart drops cost (e.g. Unallocated, which has no budget) or uses another cost definition |
| `dbt: unique` on staging line ids and FOCUS `x_line_id` | a day is loaded twice, or nested credits fan out on a duplicated parent row |
| `dbt: not_null` / `accepted_values` on FOCUS `ChargeCategory` | either export grows a line type the mapping does not know (AWS Tax, GCP `cost_type` tax, …) |
| `dbt: unique` / `relationships` on `team_lookup` | a duplicated alias would fan out allocation; an alias maps to a team that does not exist |
| `airflow/tests/test_dags.py` (7 tests) | the DAG file fails to import; the scheduled daily run loads the wrong day; month close does not publish a tied month, cannot run on the 3rd while the next month is in progress, or cannot recover a stale partition holding late rows invoiced in the month; a broken invoice does not fail the gate (or publish still runs, or the gate retries); a re-run daily DAG changes the warehouse |

Independent review: every finding from a fresh reviewer must come with a check
that failed before the fix. See [`REVIEW_LOG.md`](REVIEW_LOG.md); the dashboard's
"What review caught" page renders it verbatim.

## Layout

```text
generator/          seeded synthetic exports, invoices, legacy export, bets, budgets
pipeline/           ingest (replace-by-day), month-close gate, publish, mart export
dbt/                staging → FOCUS → allocation → marts, seeds, data tests, portable macros
airflow/dags/       daily + month-close DAGs;  airflow/tests/  DAG tests
tests/              pytest: double count, re-run safety, gate, determinism
dashboards/         Evidence.dev pages; sources read Parquet exports of the marts
scripts/            renders REVIEW_LOG.md into the "What review caught" page
docs/               build spec, progress log, walkthrough video and its source
```

## Out of scope

Real cloud accounts, Snowflake and Sigma; tax, support, marketplace and commitment
amortization (so `EffectiveCost` = `BilledCost`); proportional shared-cost
splitting; forecasting beyond run-rate.
