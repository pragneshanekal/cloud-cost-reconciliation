# Progress

- [x] 1. Reviewer skill (`.claude/skills/data-pipeline-review/SKILL.md`)
- [x] 2a. Repo scaffold
- [x] 2b. Generator + raw data
- [x] 3. dbt models + tests
- [x] 4. Airflow DAG + month-close gate
- [ ] 5. Review pass 1 → fix → verify → REVIEW_LOG.md
- [ ] 6. Evidence.dev pages + GitHub Actions → Netlify
- [ ] 7. Final review pass → deploy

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
