# Overnight build brief

Build this repo out end to end, unattended. Don't stop to ask questions. Make sensible
decisions and record them in `docs/PROGRESS.md` under "Decisions".

**First:** confirm you can push to `origin main`. If you can't, report the error and stop.

Read first: `docs/BUILD_SPEC.md`, `CLAUDE.md`, `.claude/skills/data-pipeline-review/SKILL.md`.

Work through build steps 2–7 in `docs/BUILD_SPEC.md`. Commit after each meaningful step and push often.

1. **Generator** (`generator/`): fixed seed, Oct–Dec 2026, a few hundred thousand line items, written to `data/raw/` (parquet; JSONL is fine for GCP's nested rows). Sources: an AWS export shaped like CUR 2.0 (Usage/Credit/Refund); a GCP export shaped like the BigQuery billing export, with nested `credits` arrays AND separate credit lines (the double-count trap); monthly invoices equal to the correctly netted cost; a CloudZero-style legacy export (team × month) with named quirks (credit treatment, its own untagged bucket, a month-boundary timing shift); bets per day with NFL-Sunday spikes; team/service/env tags with 8–15% of cost untagged. `make data` regenerates everything.
2. **dbt-duckdb** (`dbt/`): staging (one model per source) → FOCUS unified model → allocation (Unallocated stays visible) → reconciliation marts (closes to $0.00, a bridge that explains every dollar, a naive-sum comparison), a legacy parity mart (each difference has a named cause), cost per 1K bets by day, and budget/run-rate forecast/variance. SQL stays Snowflake-portable.
3. **Only tests that can fail**, each with a comment saying which defect makes it fail. Required: a naive model fails the double-count test (pytest); invoice tie-out; FOCUS total = source total; allocated + unallocated = total; re-running a day leaves rows and totals unchanged.
4. **Airflow DAG**: re-run-safe daily ingest (it replaces the day's partition); a month-close gate that raises and blocks publishing; retries; on_failure_callback. Run `airflow dags test` for one day and one month-close. Add a pytest showing a broken invoice fails the gate.
5. **Review pass 1 + 2** per the skill: a fresh Opus subagent; verify → fix → re-check; log only verified findings in `REVIEW_LOG.md` with before/after output and the fix SHA; "No findings" if none survive.
6. **Evidence.dev** (`dashboards/`): landing (the $0.00 tie-out plus the size of the naive double count), spend/budget/forecast/variance, bridge, parity, unit economics, and "What review caught" generated from `REVIEW_LOG.md`. Minimal UI. `npm run build` passes. A GitHub Actions workflow builds and tests everything and deploys to Netlify via `NETLIFY_AUTH_TOKEN`/`NETLIFY_SITE_ID`, skipping the deploy cleanly when those secrets are absent. CI green.
7. **Review pass 3** (whole repo), then the README: a standalone project doc with the problem, an architecture diagram, how the trap works, how to run it, and what each test catches. No job framing, no employer or recruiter names.

**Done:** `make all` passes from a clean clone; the Airflow test passes and the gate blocks a bad invoice; the Evidence build passes; CI is green; `REVIEW_LOG.md` has honest entries for passes 1–3; `docs/PROGRESS.md` is up to date. Do not make the repo public and do not create external accounts.
