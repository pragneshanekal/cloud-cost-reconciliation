# Progress

- [x] 1. Reviewer skill (`.claude/skills/data-pipeline-review/SKILL.md`)
- [x] 2a. Repo scaffold
- [x] 2b. Generator + raw data
- [ ] 3. dbt models + tests
- [ ] 4. Airflow DAG + month-close gate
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
