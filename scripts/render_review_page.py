"""Render REVIEW_LOG.md as the dashboard's "What review caught" page, verbatim.

The text is not edited, filtered or summarised. Only what Evidence's Markdown/Svelte
needs is escaped: code fences become plain `text` blocks (an ```sql fence would be
executed as a query) and { } < > in prose become HTML entities.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "REVIEW_LOG.md"
DST = ROOT / "dashboards" / "pages" / "review.md"

ENTITIES = {"{": "&#123;", "}": "&#125;", "<": "&lt;", ">": "&gt;"}


def escape_prose(line: str) -> str:
    # keep inline code spans intact (mdsvex escapes braces inside code itself)
    parts = re.split(r"(`[^`]*`)", line)
    return "".join(p if p.startswith("`") else "".join(ENTITIES.get(ch, ch) for ch in p) for p in parts)


def render(md: str) -> str:
    out, in_fence = [], False
    for line in md.splitlines():
        if line.lstrip().startswith("```"):
            out.append("```text" if not in_fence else "```")
            in_fence = not in_fence
            continue
        out.append(line if in_fence else escape_prose(line))
    body = "\n".join(out)
    return (
        "---\ntitle: What review caught\n---\n\n"
        "_Rendered verbatim from `REVIEW_LOG.md` at build time. Every finding has a check that "
        "failed before the fix and passes after it._\n\n" + body + "\n"
    )


if __name__ == "__main__":
    if not SRC.exists():
        sys.exit("REVIEW_LOG.md not found")
    DST.write_text(render(SRC.read_text()))
    print(f"wrote {DST.relative_to(ROOT)}")
