"""Smoke-check the built Evidence site: every page exists, no page rendered a query
error, and print each page's visible text so the CI log shows what readers see."""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1] / "dashboards" / "build"
PAGES = ["", "spend", "bridge", "parity", "unit-economics", "review"]
ERRORS = re.compile(r"Error in Query|Parser Error|Binder Error|Catalog Error|is not defined", re.I)


def page_text(path: Path) -> str:
    t = path.read_text()
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", t, flags=re.S)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", t).strip()


def main() -> int:
    bad = []
    for p in PAGES:
        f = BUILD / p / "index.html" if p else BUILD / "index.html"
        if not f.exists():
            f = BUILD / f"{p}.html"
        if not f.exists():
            bad.append(f"missing page /{p}")
            continue
        text = page_text(f)
        print(f"== /{p} ({len(text)} chars)\n{text[:1500]}\n")
        if ERRORS.search(text):
            bad.append(f"/{p}: {ERRORS.search(text).group(0)}")
    for b in bad:
        print("FAIL", b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
