"""Publish a closed month: export its reconciled marts to data/published/<YYYY-MM>/.

Only ever called downstream of the month-close gate. Re-publishing a month
replaces its folder.
"""

from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLISHED = ROOT / "data" / "published"

EXPORTS = {
    "invoice_reconciliation": "select * from marts.rpt_invoice_reconciliation where invoice_month = ?",
    "reconciliation_bridge": "select * from marts.rpt_reconciliation_bridge where invoice_month = ?",
    "legacy_parity": "select * from marts.rpt_legacy_parity where month = ?",
    "budget_variance": "select * from marts.rpt_budget_variance where month = ?",
}


def publish_month(con, month: date, gate_summary: dict, out: Path = PUBLISHED) -> Path:
    month = month.replace(day=1)
    target = out / f"{month:%Y-%m}"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for name, sql in EXPORTS.items():
        con.execute(f"copy ({sql.replace('?', repr(month.isoformat()) + '::date')}) "
                    f"to '{target / (name + '.parquet')}' (format parquet)")
    (target / "_CLOSED.json").write_text(json.dumps(gate_summary, indent=2) + "\n")
    return target
