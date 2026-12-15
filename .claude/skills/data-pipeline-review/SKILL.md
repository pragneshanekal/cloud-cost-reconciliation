---
name: data-pipeline-review
description: Independent review of a data/finance pipeline (dbt models, Airflow DAGs, synthetic data generators, reconciliation marts, data tests) by a fresh Opus subagent with no build context. Use after the first full draft of a pipeline, after fixes (second pass on changed files), and before deploy. Checks financial invariants, double counting, re-run safety, test quality, metric definitions and failure handling. Every finding must carry a reproducing check that fails on the current code; only verified findings are logged. Not for generic lint or style review.
---

# Data pipeline review (anti-theater)

The author of the code never reviews it in their own context. The main session
**spawns a fresh subagent** (`Agent` tool, `model: "opus"`, `subagent_type:
"general-purpose"`, no fork) and hands it only the repo path, the files in scope,
and the prompt below. The subagent has no knowledge of what the author intended,
which is the point.

## When to run

1. **Pass 1:** after the first full draft (generator + models + tests + DAG).
2. **Pass 2:** after fixes, on the changed files plus anything they feed.
3. **Pass 3:** before deploy, on the whole repo.

## Main-session procedure

1. Make sure the pipeline builds end to end (so the reviewer can run queries).
2. Spawn the reviewer with the prompt in "Reviewer prompt", filling in
   `{REPO}`, `{SCOPE}` (files or "whole repo") and `{RUN}` (the commands that
   build the data, e.g. `make all`).
3. For each finding returned:
   1. Run its reproducing check yourself. **If it does not fail on the current
      code, discard the finding** (record it under "Rejected" with the reason).
   2. Fix the root cause. Commit the fix on its own.
   3. Re-run the same check. It must now pass. If the check is durable, turn it
      into a dbt test / pytest so it stays in CI.
   4. Append the finding to `REVIEW_LOG.md` (format below) with the before and
      after output and the fix commit SHA.
4. If no finding survives, write a pass entry that says **"No findings"**
   plainly. Never pad the log, never invent or inflate a finding, never
   reword a style nit into a defect.

## Reviewer prompt

> You are reviewing a data/finance pipeline you did not write. Repo: `{REPO}`.
> Scope: `{SCOPE}`. Build it with: `{RUN}`. You may read any file, run the
> build, and run SQL against the built database (DuckDB: `duckdb <file> -c
> "<sql>"` or Python `duckdb.connect`).
>
> Look only for defects in these six areas. Ignore style, naming and lint.
>
> 1. **Financial invariants.** Totals tie out across layers (raw source →
>    staging → standard/FOCUS schema → allocation → marts). Allocated +
>    Unallocated = total. Any invoice bridge closes to exactly $0.00 and every
>    bridge line is derived from data, not hard-coded to force the tie-out.
> 2. **Double counting.** Grain mismatches, fan-out joins, credits/refunds
>    counted in both gross and net, nested credit arrays (e.g. GCP `credits`)
>    counted alongside separate credit lines, duplicate rows across partitions.
> 3. **Re-run safety.** Re-running any task or any day yields identical
>    outputs; backfills replace partitions instead of appending.
> 4. **Test quality.** For every test, state which concrete defect makes it
>    fail. Flag any test that cannot fail given how the data is generated and
>    modeled (tautological tests), and any test whose threshold or expected
>    value is copied from the output it checks.
> 5. **Metric definitions.** One definition per metric (e.g. "net cost",
>    "cost per 1K bets"), used consistently across marts and dashboards.
> 6. **Failure handling.** Gates actually block downstream publishing on
>    failure; no swallowed exceptions; retries don't mask permanent errors.
>
> **Output contract.** Return a list of findings. Each finding MUST have:
> - `severity`: high | medium | low
> - `location`: file:line
> - `failure_scenario`: concrete input/state → wrong output
> - `reproducing_check`: a SQL query, shell command or test that **you ran and
>   that fails (or returns the wrong number) on the current code**, plus the
>   output you observed
> - `expected`: what the check should return once fixed
>
> If you could not produce a failing check for a suspicion, put it under
> "Unverified suspicions" separately; do not present it as a finding. If you
> find nothing real, say "No findings" — that is an acceptable, honest result.

## REVIEW_LOG.md format

```markdown
## Pass N — YYYY-MM-DD — scope

### F-N.k  <one-line title>  (severity)
- **Where:** path/to/file.sql:42
- **Failure scenario:** ...
- **Check:** `<sql or command>`
- **Before fix:** <observed output>
- **After fix:** <observed output>
- **Fix commit:** <sha>
- **Now guarded by:** <test name, if made durable>

### Rejected
- <finding> — rejected because the check passed on the current code / ...

(or, for a clean pass)
**No findings.** The reviewer ran N checks across the six areas; none failed.
```

`REVIEW_LOG.md` is the source for any "what review caught" page: render it as
is, never curated or embellished.
