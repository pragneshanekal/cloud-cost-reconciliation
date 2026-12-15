# Review log

Independent review per `.claude/skills/data-pipeline-review/SKILL.md`: a fresh
reviewer with no build context, findings only with a check that fails on the code
as it was. Every finding below was re-run by the author before fixing, fixed in its
own commit, and re-checked after.

## Pass 1 — 2026-12-15 — generator, pipeline, dbt, Airflow DAGs, tests

The reviewer ran about 27 checks: the full build and test suites, a ground-truth
allocation comparison against the generator, a dbt re-run with table hashes
compared, Airflow timetable probes and sandbox runs, two mutation runs, and about
17 SQL invariant queries. Invoice tie-out, bridge residuals, layer totals,
Allocated + Unallocated = total, absence of duplicates and re-run safety all held.
Three findings.

### F-1.1  Daily DAG ingests the day that is just starting, not the day that ended  (high)
- **Where:** `airflow/dags/cloud_cost_pipeline.py:79` (`ingest_day` used `ds`), schedule `@daily`
- **Failure scenario:** In Airflow 3, `@daily` is a trigger timetable: the run that
  fires at 2026-10-02 00:00 has logical date 2026-10-02. `ingest_day` loaded usage day
  2026-10-02, which has no files yet, failed after retries, and the finished day
  2026-10-01 was never loaded by any daily run (only at month close).
- **Check:** sandbox landing folder holding only `usage_date=2026-10-01`, then
  `airflow dags test cloud_cost_daily 2026-10-02` (the scheduled run for that day)
- **Before fix:** `exit=1`; `IO Error: No files found that match the pattern ".../aws_cur/usage_date=2026-10-02/part-0.parquet"`; alert `"task_id": "ingest_day", "try_number": 3`
- **After fix:** `exit=0`; `loaded 2026-10-01: {'aws_cur': 2001, 'gcp_billing': 1294}`
- **Fix commit:** c5a5dc7 (data-interval timetable; ingest loads `data_interval_start`)
- **Now guarded by:** `airflow/tests/test_dags.py::test_scheduled_daily_run_loads_the_day_that_ended`

### F-1.2  "Naive" number mixed the double count with month-end timing  (medium)
- **Where:** `dbt/models/marts/rpt_invoice_reconciliation.sql:44-45` (naive by usage month joined to invoice month), shown on the landing page as the double count
- **Failure scenario:** The naive gap to the invoice was reported as "GCP credits counted
  twice" but also contained late-arriving month-end usage. The bridge, the pytest and the
  mart used different definitions of "naive". Headline: $259,443.74; real double count:
  $269,738.62.
- **Check:** GCP `naive_difference` per invoice month vs the raw duplicated credit lines per month
- **Before fix:**
  ```
  mart naive_difference: 2026-10 -77381.86 | 2026-11 -104558.38 | 2026-12 -77503.50
  raw duplicated credits: 2026-10 -85830.89 | 2026-11 -106567.86 | 2026-12 -77339.87
  sum(abs(naive_difference)) = 259443.74
  ```
- **After fix:**
  ```
  mart naive_difference: 2026-10 -85830.89 | 2026-11 -106567.86 | 2026-12 -77339.87
  sum(abs(naive_difference)) = 269738.62   (bridge step 2 shows the same amounts)
  ```
- **Fix commit:** 508bffb (one naive definition: every line + every nested credit, by invoice month)
- **Now guarded by:** `tests/test_double_count.py::test_reported_double_count_matches_raw` (rewritten in F-1.3 to read the mart)

### F-1.3  Two tests could not fail on the defect they named  (low)
- **Where:** `tests/test_double_count.py:77-90` (`test_reported_double_count_matches_raw` never read the mart); `dbt/tests/assert_budget_variance_matches_spend.sql:5-9` (grand total only)
- **Failure scenario:** (a) corrupting the mart's naive number left the test green;
  (b) bucketing spend by invoice month instead of usage month moved $8,449.02 / $2,009.48
  / −$163.63 between months and created a spurious 2027-01 month, and the budget test passed.
- **Check:** (a) in a warehouse copy, `update marts.rpt_invoice_reconciliation set naive_total = 0, naive_difference = -invoice_amount`, then run the test; (b) change `rpt_spend_daily` to `BillingPeriodStart as month`, then `dbt build --select rpt_spend_daily+`
- **Before fix:** (a) `1 passed`; (b) `PASS assert_budget_variance_matches_spend`
- **After fix:** (a) `AssertionError: AWS 2026-10: mart naive error -1263472.86 vs raw 0`; (b) `FAIL 28 assert_budget_variance_matches_spend`. Both pass on the unmodified code.
- **Fix commit:** 184a6eb
- **Now guarded by:** the two tests themselves

### Rejected
- None. All three findings reproduced on the code as reviewed.

### Unverified suspicions (no failing check, not findings)
- `focus_cost` maps AWS line types with a `CASE` without `ELSE`, so a new type would
  get a NULL `ChargeCategory` (0 such rows today). Guarded anyway with
  `not_null` + `accepted_values` on `ChargeCategory` (e639e57).
- The unit-economics page averaged daily ratios rather than applying the metric
  definition (sum of cost ÷ sum of bets). Changed the page to sum/sum (e639e57).
- `reload_month` reloads only the closing month's days; a re-delivered day from the
  previous month would stay stale. Not reproducible with this generator.
- No lock between the gate and publish against a concurrent daily run. Not reproduced.
- dbt retries also re-run deterministic test failures; the final failure still alerts.
