# Progress

- [x] 1. Reviewer skill (`.claude/skills/data-pipeline-review/SKILL.md`)
- [x] 2a. Repo scaffold
- [x] 2b. Generator + raw data
- [x] 3. dbt models + tests
- [x] 4. Airflow DAG + month-close gate
- [x] 5. Review pass 1 → fix → verify → REVIEW_LOG.md (pass 1: 3 findings; pass 2: 5 findings)
- [x] 6. Evidence.dev pages + GitHub Actions → Netlify (deploy step skips cleanly: no Netlify secrets set)
- [x] 7. Final review pass (pass 3: 5 findings, all fixed) → README → CI green → deployed by CI to https://cloud-cost-reconciliation.netlify.app (2026-12-15)

- [x] 8. Walkthrough video (`docs/walkthrough/`): 54 slides, 7.7 min, 13 MB, narrated with Piper (offline neural TTS, voice `en_US-lessac-medium`) and captioned. `render.py` builds slides (Pillow), narration (Piper) and the MP4 (ffmpeg) from `script.md`, and fails if the script names a path that is not in the repo. Checked by transcribing the narration back with Whisper (97% word match; the only mispronunciations, of CI, team and double-count, were fixed) and by confirming each slide's narration falls inside that slide.

## Decisions

- **Money is generated in integer micro-dollars.** Files carry dollars with ≤6
  decimals; SQL casts to `decimal(38,6)`, so the $0.00 tie-out is exact, not
  "within a tolerance".
- **Landing files are partitioned by usage day** (`usage_date=YYYY-MM-DD`), as a
  daily export drop would be. That is what lets the Airflow ingest replace one day.
- **GCP double-count trap:** credits are nested on usage rows *and* the feed emits
  per-day credit summary lines (`cost_type='adjustment'`, `adjustment_info.id` =
  the nested credit's `id`). Mirrors are identified by that id, not by amount, so
  genuine standalone adjustments (SLA credit, billing correction, whose ids do not
  appear nested) are kept.
- **GCP late-arriving usage:** ~35% of last-day-of-month GCP rows carry the next
  `invoice.month`. Invoice reconciliation is by invoice month; team/unit views are
  by usage (charge) date. Dec 31 late rows belong to the (not generated) 2027-01
  invoice and show as "not yet invoiced".
- **AWS credits** (Migration Acceleration Program) are resource-level `Credit` lines
  that carry the resource's tags, so they allocate to the team. **AWS refunds** have
  no resource or tags and land in Unallocated, which stays visible.
- **Legacy (CloudZero-style) quirks**, applied in the generator: (1) pre-credit
  cost (credits, refunds and adjustments ignored); (2) strict tags: only key
  `team`/`user_team` with an exact known value, everything else in its own
  "Untagged" bucket; (3) the last calendar day of each month is booked to the
  next month. The export covers Oct–Dec, so Dec 31 is in no legacy month.
- **Untagged share** of usage cost is asserted to be 8–15% at generation time (12.0%).
- Tax, support, marketplace and commitment amortization are out of scope, so
  EffectiveCost = BilledCost.
- **Two Airflow DAGs.** `cloud_cost_daily` (ingest one day → dbt build, excluding the
  `month_close`-tagged tests, since a month in progress is not expected to tie) and
  `cloud_cost_month_close` (reload month + invoices → dbt build → gate → publish).
  The gate raises `AirflowFailException` with `retries=0`: an invoice mismatch is
  permanent, so retrying would only delay the alert. Ingest and dbt retry twice.
- **Alerting** is `on_failure_callback` → error log + `data/alerts.log` (JSON lines),
  a stand-in for Slack/PagerDuty.
- **Publishing** = exporting the closed month's marts to `data/published/<YYYY-MM>/`
  with a `_CLOSED.json` gate summary. It only runs after the gate succeeds.
- **Airflow runs in its own virtualenv** (`.venv-airflow`, Airflow 3.4.1) because its
  pins clash with dbt's; the DAG shells out to `dbt` (`DBT_BIN`).
- **Paths are env-configurable** (`WAREHOUSE_PATH`, `RAW_PATH`, `PUBLISHED_PATH`,
  `ALERTS_PATH`) so tests run the real DAGs against private copies.

- **Daily DAG uses a data-interval timetable** (review F-1.1): the run firing at
  D+1 00:00 loads day D. Airflow 3's `@daily` would point at the day just starting.
- **One "naive" definition** (review F-1.2): every line + every nested credit, by
  invoice month. Its gap to the invoice is purely the double count; the mart also
  carries `naive_double_count` = naive − platform before rounding (F-2.3).
- **GCP credit summary lines are per invoice month** (F-2.3), like the rows they
  repeat; the GCP line id includes `invoice.month`.
- **Month close reloads every landing day holding rows invoiced in the month**
  (F-2.1), found by scanning GCP landing files: the month's days + the previous
  month's last day when it has late rows.
- **Unknown line types fail loudly** (F-2.4): they map to a NULL `ChargeCategory`.
- **Dashboards read Parquet exports of the marts**, not the warehouse:
  `@evidence-dev/duckdb` pins `@duckdb/node-api` 1.x, which cannot open a DuckDB
  2.0 file ("version number 999"). Parquet is stable across versions, and the site
  is a snapshot of reconciled marts.
- **The Evidence build is verified in CI, not in this sandbox:** Evidence's WASM
  DuckDB downloads its Parquet extension from extensions.duckdb.org, which this
  sandbox's network blocks (sources hang after the first table). GitHub runners
  reach it; CI runs `build:strict`.
- **"What review caught"** is generated from `REVIEW_LOG.md` at build time; fenced
  code becomes escaped `<pre>` because Evidence executes every fenced block as SQL.
- **Netlify:** the workflow deploys only when `NETLIFY_AUTH_TOKEN` and
  `NETLIFY_SITE_ID` are set; neither is configured, so CI builds the site, uploads
  it as the `evidence-site` artifact, and prints a notice instead of deploying.

- **Legacy parity covers fully loaded months only** (F-3.1); legacy-only buckets stay
  in the grid as unexplained (F-3.3).
- **Bridge amounts at full precision** with a computed display-rounding line (F-3.2).
- **The gate expects both providers** every month (F-3.4); **the dashboard export runs
  the gate** for every invoiced month and refuses otherwise (F-3.5).
- **Dashboards have no dropdown filters**, so every section is prerendered with data;
  CI prints each page's prerendered text and fails on a query error (`scripts/check_site.py`).

- **Budgets are set on a net basis** (visual review, 2026-12-15): budgets were drawn
  from gross tagged cost, but actuals are net of credits and lose untagged spend to
  Unallocated, so every team-month came in 5–30% under budget and the variance view
  never showed an overrun. Budgets now sit in a band around the net basis (1, 2 and 6
  of 7 rows over budget in Oct, Nov, Dec as spend rises).

## Evidence log

- `airflow dags test cloud_cost_daily 2026-11-30` → success (ingest + dbt build, 31 nodes pass).
- `airflow dags test cloud_cost_month_close 2026-12-03` (closes 2026-11) → gate tied
  out (AWS 1,388,356.61 = 1,388,356.61; GCP 781,321.76 = 781,321.76), published.
- Same run with the GCP Nov invoice changed to 781,321.77 → gate failed on try 1:
  `Google Cloud: invoice 781321.77 vs platform 781321.76 (difference -0.01, mismatch)`;
  publish did not run; alert written. Automated in `airflow/tests/test_dags.py`.
- Mutation checks run by hand: keeping GCP credit lines in FOCUS fails
  `assert_focus_total_equals_source`; a duplicated alias in `team_lookup.csv` fails
  `unique_team_lookup_lookup_value`; removing the DELETE in `load_day` fails both
  re-run tests.
- Review passes 1–3: 3 + 5 + 5 findings, each reproduced before fixing and re-checked
  after; details and fix SHAs in `REVIEW_LOG.md`.
- Final local run: `make all` → dbt PASS=35, pytest 13 passed; `make test-airflow` → 7 passed.
- CI (GitHub Actions): make all, Airflow tests, strict Evidence build + page smoke check;
  Netlify deploy skipped with a notice because the secrets are not configured.
