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

## Pass 2 — 2026-12-15 — files changed by the pass 1 fixes, plus what they feed

Fresh reviewer, private clone. 27 checks: baseline build, about 18 SQL invariant
queries, a 30-run ordering probe, three mutation builds, two Airflow sandbox runs, a
timetable probe and a README grep. Layer totals, invoice tie-out, bridge residuals,
uniqueness and the pass 1 fixes held. Five findings, all reproduced by the author.

### F-2.1  Month close cannot recover late GCP rows from the previous month's last day  (medium)
- **Where:** `airflow/dags/cloud_cost_pipeline.py:115` (`reload_month` kept only usage days inside the month)
- **Failure scenario:** The November GCP invoice includes 464 rows from the
  `usage_date=2026-10-31` partition (`invoice.month=202611`). If that partition is
  stale in the warehouse, the November close never reloads it: dbt fails and the
  month can never close, although the landing files are complete.
- **Check:** warehouse copy with `delete from raw.gcp_billing where _partition_date='2026-10-31' and invoice.month='202611'`, then `airflow dags test cloud_cost_month_close 2026-12-03`
- **Before fix:** `exit=1`; `reloaded 30 days of 2026-11`; `FAIL 21 assert_gcp_credit_mirrors_match_nested`; no `published/2026-11`
- **After fix:** `exit=0`; `reloaded 31 days for invoice month 2026-11 (2026-10-31..2026-11-30)`; `published/2026-11` written
- **Fix commit:** ac1248d (close reloads every landing day holding rows invoiced in the month, found by scanning the GCP files)
- **Now guarded by:** `airflow/tests/test_dags.py::test_month_close_reloads_late_rows_from_previous_month`

### F-2.2  Unit-economics headline showed an arbitrary day-type row  (medium)
- **Where:** `dashboards/pages/unit-economics.md:14-21`
- **Failure scenario:** `<BigValue>` shows the first row of an unordered two-row
  GROUP BY, so the headline was the Sunday value or the weekday value depending on
  hash order, never the defined metric for the period.
- **Check:** the page's `by_type` query run 30 times on fresh DuckDB connections over the exported `rpt_unit_economics_daily.parquet`; first row recorded
- **Before fix:** `{('Other days', 55.84): 19, ('Sunday', 33.34): 11}`; the period metric (sum cost ÷ sum bets × 1,000) is `49.16`
- **After fix:** headline reads a one-row query, `select sum(net_cost) / sum(bets_placed) * 1000 ...` → `49.161930803676825`; the per-day-type table is ordered
- **Fix commit:** 8642387
- **Now guarded by:** none automated (Evidence page; the query has one row by construction)

### F-2.3  Bridge test could not fail on the defect its comment named  (low)
- **Where:** `dbt/tests/assert_bridge_explains_every_dollar.sql:3-5`; generator emitted every GCP credit summary line with its usage month as invoice month
- **Failure scenario:** keying the repeated credit lines by usage month instead of
  invoice month (the comment's own example) changed nothing, so the test passed.
- **Check:** change the bridge's `mirrors` CTE to `date_trunc('month', usage_date) as invoice_month`, then `dbt build --select rpt_reconciliation_bridge+`
- **Before fix:** `PASS assert_bridge_explains_every_dollar` (`PASS=2 ERROR=0`)
- **After fix:** `FAIL 3 assert_bridge_explains_every_dollar`; passes on the unmodified model
- **Fix commit:** 2b5940b (summary lines are per invoice month, like the rows they repeat; GCP line id includes `invoice.month`; mart adds `naive_double_count` = naive − platform before rounding, which the pytest and landing page use, closing the one-cent rounding gap the reviewer listed as unverified, which reproduced once the data changed: `mart naive error -77893.88 vs raw -77893.89`)
- **Now guarded by:** `assert_bridge_explains_every_dollar`, `assert_gcp_credit_mirrors_match_nested` (now matched on invoice month), `tests/test_double_count.py::test_reported_double_count_matches_raw`

### F-2.4  Unknown GCP cost types silently became "Adjustment"  (low)
- **Where:** `dbt/models/intermediate/int_gcp_lines_classified.sql:15` (`else 'adjustment'`), `dbt/models/focus/focus_cost.sql:62`
- **Failure scenario:** a GCP row with `cost_type='tax'` was labelled Adjustment, and the
  ChargeCategory guard added in pass 1 passed.
- **Check:** warehouse copy, insert one 2026-11-10 GCP row with `cost_type='tax'`, cost 12.34; `dbt build --select +focus_cost --exclude tag:month_close`
- **Before fix:** `PASS not_null_focus_cost_ChargeCategory`, `PASS accepted_values_...`; FOCUS row `('tax', 'Adjustment', 12.34)`
- **After fix:** `FAIL 1 not_null_focus_cost_ChargeCategory`; FOCUS row `('tax', None, 12.34)`
- **Fix commit:** af03bfb
- **Now guarded by:** `not_null_focus_cost_ChargeCategory`

### F-2.5  README headline still showed the retired naive number  (low)
- **Where:** `README.md:13`
- **Check:** `grep -n 259,443 README.md`
- **Before fix:** `13:| Naive "sum everything" vs invoices | off by **$259,443** (GCP credits counted twice + month-end timing) |`
- **After fix:** no match; line 13 reads `$268,689 — every GCP credit counted twice`, equal to `sum(abs(naive_double_count))` = `268689.11` (the generator change in F-2.3 moved part of December's duplicated credits to the not-yet-issued 2027-01 invoice)
- **Fix commit:** c278f3e

### Rejected
- None.

### Unverified suspicions (no failing check, not findings)
- `dbt_build` and `ingest_day` retry deterministic failures before alerting (about 50 s
  of delay); nothing is masked. Left as is: the same task also fails transiently (file
  locks), where retries help.
- `catchup=False` on the daily DAG: days missed while the scheduler is down are
  picked up at month close (which now reloads every relevant day), not by the daily DAG.
- `available_days()` listed AWS partitions only. Changed to the union of both providers
  in ac1248d.
