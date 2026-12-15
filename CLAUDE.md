# Working in this repo

Spec: `docs/BUILD_SPEC.md`. Progress: `docs/PROGRESS.md` (update it as you go).

Rules:
- **No tautological tests.** Only keep a test if it can fail: the defect exists in
  raw data (prove it by running the check on raw), it compares two independently
  produced artifacts, or it is a real business rule. Comment what makes it fail.
- **Review is not theater.** Run the `data-pipeline-review` skill
  (`.claude/skills/data-pipeline-review/SKILL.md`) with a fresh Opus subagent.
  Log only verified findings in `REVIEW_LOG.md`, with before/after and fix SHA.
  "No findings" is an acceptable entry. Never invent findings.
- **README is a standalone project doc.** No job-application framing, no company
  names of employers or recruiters.
- SQL must stay Snowflake-portable (avoid DuckDB-only syntax where a portable form exists).
- Deterministic: the generator uses a fixed seed; `make all` rebuilds everything from scratch.
- Commit in small, meaningful steps with clear messages.
