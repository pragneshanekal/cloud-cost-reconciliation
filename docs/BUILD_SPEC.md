# Build spec

Cloud-cost platform that integrates AWS and GCP billing exports, reconciles them to
**$0.00** against provider invoices, and proves parity with a legacy cost tool
(CloudZero-style export) before cutover.

Audience: an engineering leader skimming the live site for ~30 seconds, then a
reviewer who reads the repo.

## Must have

### 1. Seeded synthetic data generator (Python), Oct–Dec 2026
Deterministic (fixed seed), hundreds of thousands of line items.
- **AWS** export shaped like **CUR 2.0** (`line_item_line_item_type`: Usage, Credit,
  Refund, Tax excluded — see out of scope; `resource_tags` map; unblended/net cost columns).
- **GCP** export shaped like the **BigQuery billing export** (`cost`, nested
  `credits` ARRAY<STRUCT<name, amount, type>> on usage rows, `labels`, `invoice.month`).
- **Planted trap: credits and refunds.** They appear as separate lines, and on GCP
  they are also nested inside usage rows, so a naive sum of gross + credit lines +
  nested credits double counts. The size of the double count is reported.
- **Monthly provider invoices** — the source of truth.
- **Mock legacy-tool export** (CloudZero-style) at team × month grain with its own
  quirks: handles credits differently, its own untagged bucket, and timing
  differences (e.g. month-boundary usage booked to the next month).
- **Bets-per-day series** with NFL-Sunday spikes, for unit economics.
- **Resource tags** (team, service, env) with a realistic share of untagged cost.

### 2. dbt-duckdb models (DuckDB stands in for Snowflake; keep SQL Snowflake-portable)
- staging: one model per source
- **FOCUS** standard schema (FinOps Open Cost & Usage Spec column names:
  BilledCost, EffectiveCost, ChargeCategory, ChargePeriodStart, ProviderName,
  ServiceName, Tags, …) unifying AWS + GCP
- **allocation**: tag rules → team; untagged stays visible as **Unallocated**
  (no proportional spreading)
- **reconciliation marts**: invoice vs platform per provider per month closing to
  $0.00, with a bridge that explains every dollar, plus a "naive sum" comparison
- **legacy parity mart**: team-by-team differences, each explained by a named cause
- **unit economics**: cost per 1K bets by day
- budget, run-rate forecast and variance by team and month

### 3. Airflow DAG (runs locally without Docker)
- daily ingest that is re-run safe (re-running a day replaces its partition)
- **month-close reconciliation gate** that fails the run and blocks publishing when
  the invoice does not tie out
- retries and alert/log on failure

### 4. Tests that can fail
Each test must (a) catch a defect that exists in the raw data, (b) check one
artifact against another independently produced artifact, or (c) catch a real
business-rule breach. Write next to each test what makes it fail. Examples:
double-count test fails on a naive model; invoice tie-out; re-running a day leaves
row counts unchanged; FOCUS total equals source total.

### 5. Evidence.dev dashboards-as-code (stand-in for Sigma), deployed to Netlify by GitHub Actions
- Landing: problem + result in 30 seconds (invoice vs platform = $0.00, size of the
  naive double count)
- Spend, budget, forecast, variance
- Reconciliation bridge
- Legacy-tool parity
- Unit economics
- "What review caught" — rendered from `REVIEW_LOG.md`

### 6. Minimal, first-principles UI; no walls of text

## Out of scope
Real Snowflake/Sigma, real cloud accounts, proportional shared-cost splitting,
forecasting beyond run-rate, tax/support/marketplace and commitment-amortization
traps, any chat agent in the demo.

## Review rule
The review step must not be theater. See `.claude/skills/data-pipeline-review/SKILL.md`.
Every finding in `REVIEW_LOG.md` needs a reproducible check that fails before the
fix and passes after, plus the fix commit SHA. If review finds nothing, the log says so.

## Build order
1. ~~Reviewer skill~~ (done)
2. Scaffold, generator, raw data
3. dbt models and tests
4. Airflow DAG and gate
5. First review pass (fresh Opus subagent) → fix → verify → log
6. Evidence.dev pages + GitHub Actions → Netlify
7. Final review pass → push → deploy
