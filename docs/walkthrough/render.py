"""Render the repository walkthrough video from script.md.

    pip install -r docs/walkthrough/requirements.txt
    python docs/walkthrough/render.py              # slides + narration + walkthrough.mp4
    python docs/walkthrough/render.py --no-voice   # captions only, no audio
    python docs/walkthrough/render.py --slides     # slides only (PNG, for checking)

Reads docs/walkthrough/script.md, draws 1920x1080 PNG slides with Pillow into
docs/walkthrough/build/ (git-ignored), speaks each slide's `Say:` line with Piper
(an offline neural TTS; the voice model is downloaded once from Hugging Face into
build/voices/), then assembles slides and narration with ffmpeg into
docs/walkthrough/walkthrough.mp4. Each slide stays up for its narration plus a short
pause, or for its caption reading time if that is longer.

Before drawing, every file-tree path and every backquoted repo path in the script
is checked against the repository, so the video cannot name a file that is not there.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import wave
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCRIPT = HERE / "script.md"
BUILD = HERE / "build"
OUT = HERE / "walkthrough.mp4"

# Narration: Piper voice, fetched once into build/voices/ (pinned commit of rhasspy/piper-voices).
VOICE = "en_US-lessac-medium"
VOICE_URL = ("https://huggingface.co/rhasspy/piper-voices/resolve/"
             "{rev}/en/en_US/lessac/medium/{name}")
VOICE_REV = os.environ.get("WALKTHROUGH_VOICE_REV", "main")
LENGTH_SCALE = "0.9"           # a little faster than Piper's default
LEAD, TAIL = 0.35, 0.65        # silence before / after each slide's narration (s)

# How the voice should say terms it would otherwise mispronounce (whole words only).
SAY_AS = {
    "AWS": "A W S", "GCP": "G C P", "dbt": "D B T", "DuckDB": "duck D B", "SQL": "sequel",
    "CI": "C.I.", "DAG": "dag", "DAGs": "dags", "YAML": "yammel", "README": "read me",
    "Makefile": "make file", "Parquet": "par-kay", "conftest": "conf test",
}

W, H = 1920, 1080
BG = (15, 18, 23)
PANEL = (24, 29, 37)
LINE = (52, 60, 72)
FG = (232, 235, 239)
SOFT = (176, 184, 196)
DIM = (112, 122, 138)
ACC = (245, 185, 66)          # amber: highlight
ACC_BG = (66, 52, 24)
TEAL = (94, 200, 190)
RED = (238, 110, 100)
CODE = (150, 205, 255)

FONT_DIR = Path(os.environ.get("WALKTHROUGH_FONT_DIR", "/usr/share/fonts/opentype/inter"))
MONO_FONT = Path(os.environ.get("WALKTHROUGH_MONO_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"))
MONO_BOLD = MONO_FONT.with_name("DejaVuSansMono-Bold.ttf")

# Paths the pipeline generates at run time (git-ignored), so they are not in a clone.
GENERATED = ("data/", "dashboards/build", "dashboards/sources/warehouse/data", "pages/review.md")

# The flow diagram: id, title, sub-label. Row 1 = data flow into marts, row 2 = after.
ROW1 = [("gen", "Generator", "generator/"), ("land", "Landing files", "data/raw/"),
        ("ingest", "Ingest", "pipeline/ingest.py"), ("stg", "Staging", "models/staging"),
        ("focus", "FOCUS", "models/focus"), ("alloc", "Allocation", "fct_cost_allocated"),
        ("marts", "Marts", "models/marts")]
ROW2 = [("tests", "Tests", "dbt/tests · tests/"), ("airflow", "Airflow", "daily + close gate"),
        ("export", "Export", "export_marts.py"), ("evidence", "Evidence", "dashboards/"),
        ("ci", "GitHub Actions", ".github/workflows"), ("netlify", "Netlify", "live site")]
SHORT = {"gen": "Generator", "land": "Landing", "ingest": "Ingest", "stg": "Staging",
         "focus": "FOCUS", "alloc": "Allocation", "marts": "Marts", "tests": "Tests",
         "airflow": "Airflow", "export": "Export", "evidence": "Evidence", "ci": "Actions",
         "netlify": "Netlify"}
STAGES = [s for s, _, _ in ROW1 + ROW2]


# --------------------------------------------------------------------------- fonts
_fonts: dict = {}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    key = (kind, size)
    if key not in _fonts:
        path = {"regular": FONT_DIR / "Inter-Regular.otf", "medium": FONT_DIR / "Inter-Medium.otf",
                "semibold": FONT_DIR / "Inter-SemiBold.otf", "bold": FONT_DIR / "Inter-Bold.otf",
                "mono": MONO_FONT, "monobold": MONO_BOLD}[kind]
        _fonts[key] = ImageFont.truetype(str(path), size)
    return _fonts[key]


# --------------------------------------------------------------------------- script model
@dataclass
class Slide:
    title: str
    hl: list[str] = field(default_factory=list)
    does: str = ""
    fits: str = ""
    say: str = ""
    items: list[tuple[str, str]] = field(default_factory=list)   # ("bullet"|"code", text)


@dataclass
class Section:
    title: str
    kind: str = "files"
    stages: list[str] = field(default_factory=list)
    tree: list[str] = field(default_factory=list)
    say: str = ""                 # narration for the section's "you are here" map
    slides: list[Slide] = field(default_factory=list)


def parse(text: str) -> list[Section]:
    sections: list[Section] = []
    sec: Section | None = None
    slide: Slide | None = None
    fence: str | None = None
    last: str | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        if fence is not None:
            if line.startswith("```"):
                fence = None
            elif fence == "text":
                sec.tree.append(line)
            elif fence == "bash":
                slide.items.append(("code", line))
            continue
        if line.startswith("## "):
            sec = Section(line[3:].strip())
            sections.append(sec)
            slide, last = None, None
        elif sec is None:
            continue
        elif line.startswith("### "):
            slide = Slide(line[4:].strip())
            sec.slides.append(slide)
            last = None
        elif line.startswith("```"):
            fence = line[3:].strip() or "text"
        elif line.startswith("kind:") and slide is None:
            sec.kind = line[5:].strip()
        elif line.startswith("stage:") and slide is None:
            v = line[6:].strip()
            sec.stages = [] if v == "none" else [s.strip() for s in v.split(",")]
        elif line.startswith("say:") and slide is None:
            sec.say = line[4:].strip()
        elif slide is None:
            continue
        elif line.startswith("hl:"):
            slide.hl = [s.strip() for s in line[3:].split(",") if s.strip()]
        elif line.startswith("Does:"):
            slide.does, last = line[5:].strip(), "does"
        elif line.startswith("Fits:"):
            slide.fits, last = line[5:].strip(), "fits"
        elif line.startswith("Say:"):
            slide.say, last = line[4:].strip(), "say"
        elif line.startswith("- "):
            slide.items.append(("bullet", line[2:].strip()))
            last = "bullet"
        elif line.strip() and last in ("does", "fits", "say"):
            setattr(slide, last, getattr(slide, last) + " " + line.strip())
        elif line.strip() and last == "bullet":
            k, t = slide.items[-1]
            slide.items[-1] = (k, t + " " + line.strip())
    return sections


def tree_paths(tree: list[str]) -> list[tuple[int, str, str]]:
    """(depth, label, full path) per tree line; indentation is 2 spaces per level."""
    out, stack = [], []
    for line in tree:
        if not line.strip():
            continue
        depth = (len(line) - len(line.lstrip(" "))) // 2
        label = line.strip()
        stack = stack[:depth] + [label.rstrip("/")]
        out.append((depth, label, "/".join(stack)))
    return out


def check(sections: list[Section]) -> None:
    """Every path the video names must exist in the repo (or be a generated path)."""
    errors = []
    repo_files = [p for p in ROOT.rglob("*") if ".git" not in p.parts and "node_modules" not in p.parts]
    names = {p.name for p in repo_files}

    def exists(path: str) -> bool:
        path = path.rstrip("/")
        if any(path.startswith(g) or g in path for g in GENERATED):
            return True
        return (ROOT / path).exists() or (ROOT / "dbt" / path).exists()

    for sec in sections:
        if sec.stages and any(s not in STAGES for s in sec.stages):
            errors.append(f"{sec.title}: unknown stage in {sec.stages}")
        paths = {p for _, _, p in tree_paths(sec.tree)}
        for _, _, p in tree_paths(sec.tree):
            if not exists(p):
                errors.append(f"{sec.title}: tree path not in repo: {p}")
        if has_intro(sec) and not sec.say:
            errors.append(f"{sec.title}: no `say:` narration for the section map")
        for sl in sec.slides:
            if not sl.say:
                errors.append(f"{sec.title} / {sl.title}: no `Say:` narration")
            for h in sl.hl:
                if h.rstrip("/") not in paths:
                    errors.append(f"{sec.title} / {sl.title}: highlight not in tree: {h}")
            text = " ".join([sl.does, sl.fits] + [t for _, t in sl.items])
            for tok in re.findall(r"`([^`]+)`", text):
                looks_like_path = ("/" in tok or re.search(r"\.(py|sql|yml|yaml|md|csv|json|duckdb|log)$", tok))
                if not looks_like_path or " " in tok or "<" in tok:
                    continue
                if not (exists(tok) or tok.rstrip("/").split("/")[-1] in names):
                    errors.append(f"{sec.title} / {sl.title}: path not in repo: {tok}")
    if errors:
        sys.exit("script.md does not match the repo:\n  " + "\n  ".join(errors))


# --------------------------------------------------------------------------- text helpers
def tokens(text: str) -> list[tuple[str, bool]]:
    """Split into words, marking `code` spans (kept as single tokens)."""
    out = []
    for i, part in enumerate(re.split(r"`([^`]*)`", text)):
        if i % 2:
            out.append((part, True))
        else:
            out += [(w, False) for w in part.split()]
    return out


def tok_font(code: bool, size: int, kind: str):
    return font("mono", int(size * 0.9)) if code else font(kind, size)


def wrap(text: str, size: int, width: int, kind: str = "regular") -> list[list[tuple[str, bool]]]:
    lines, cur, cur_w = [], [], 0
    space = font(kind, size).getlength(" ")
    for word, code in tokens(text):
        w = tok_font(code, size, kind).getlength(word)
        add = w if not cur else w + space
        if cur and cur_w + add > width:
            lines.append(cur)
            cur, cur_w = [(word, code)], w
        else:
            cur.append((word, code))
            cur_w += add
    if cur:
        lines.append(cur)
    return lines


def draw_rich(d: ImageDraw.ImageDraw, x: int, y: int, line, size: int, color, kind="regular"):
    space = font(kind, size).getlength(" ")
    cx = x
    for i, (word, code) in enumerate(line):
        if i:
            # glue punctuation that follows a code span
            cx += 0 if (not code and word[:1] in ",.;:)" and line[i - 1][1]) else space
        f = tok_font(code, size, kind)
        if code:
            d.text((cx, y + size * 0.06), word, font=f, fill=CODE)
        else:
            d.text((cx, y), word, font=f, fill=color)
        cx += f.getlength(word)


def paragraph(d, x, y, text, size, width, color, kind="regular", lh=1.38, draw=True) -> int:
    lines = wrap(text, size, width, kind)
    for ln in lines:
        if draw:
            draw_rich(d, x, y, ln, size, color, kind)
        y += int(size * lh)
    return y


def fit_text(d, x, y, text, sizes, width, max_y, color, kind="regular") -> int:
    """Draw text at the largest size from `sizes` that ends above max_y."""
    for s in sizes:
        if paragraph(d, x, y, text, s, width, color, kind, draw=False) <= max_y:
            return paragraph(d, x, y, text, s, width, color, kind)
    return paragraph(d, x, y, text, sizes[-1], width, color, kind)


# --------------------------------------------------------------------------- chrome
def base() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    im = Image.new("RGB", (W, H), BG)
    return im, ImageDraw.Draw(im)


def arrow(d, x1, y1, x2, y2, color, width=3, head=12):
    d.line([(x1, y1), (x2, y2)], fill=color, width=width)
    if x2 != x1:
        s = 1 if x2 > x1 else -1
        d.polygon([(x2, y2), (x2 - s * head, y2 - head * 0.6), (x2 - s * head, y2 + head * 0.6)], fill=color)
    else:
        s = 1 if y2 > y1 else -1
        d.polygon([(x2, y2), (x2 - head * 0.6, y2 - s * head), (x2 + head * 0.6, y2 - s * head)], fill=color)


def mini_map(d, stages: list[str], y=104):
    """One-row 'you are here' strip across the top of every slide."""
    x0, x1, gap = 60, W - 60, 22
    n = len(STAGES)
    w = (x1 - x0 - gap * (n - 1)) / n
    f = font("semibold", 18)
    for i, s in enumerate(STAGES):
        x = x0 + i * (w + gap)
        on = s in stages
        d.rounded_rectangle([x, y, x + w, y + 40], radius=8,
                            fill=ACC if on else PANEL, outline=ACC if on else LINE, width=2)
        label = SHORT[s]
        tw = f.getlength(label)
        d.text((x + (w - tw) / 2, y + 9), label, font=f, fill=BG if on else DIM)
        if i < n - 1:
            ax = x + w + 4
            d.polygon([(ax + 6, y + 14), (ax + 14, y + 20), (ax + 6, y + 26)], fill=LINE)


def header(d, section_title: str, stages: list[str], index: int, total: int):
    d.text((60, 36), f"{index:02d} / {total:02d}", font=font("medium", 24), fill=DIM)
    d.text((160, 32), section_title, font=font("semibold", 32), fill=ACC)
    tag = "you are here" if stages else "alongside the flow"
    f = font("medium", 20)
    d.text((W - 60 - f.getlength(tag), 42), tag, font=f, fill=DIM)
    mini_map(d, stages)


def footer(d, progress: float):
    d.text((60, H - 52), "cloud-cost-reconciliation  ·  repository walkthrough", font=font("regular", 20), fill=DIM)
    d.rectangle([0, H - 6, W, H], fill=PANEL)
    d.rectangle([0, H - 6, int(W * progress), H], fill=ACC)


# --------------------------------------------------------------------------- slide kinds
def draw_flow(d, stages: list[str], top: int):
    """The full flow diagram, two rows."""
    def row(nodes, y, x0, x1, bw, bh):
        gap = (x1 - x0 - bw * len(nodes)) / (len(nodes) - 1)
        boxes = {}
        for i, (sid, title, sub) in enumerate(nodes):
            x = x0 + i * (bw + gap)
            on = sid in stages
            d.rounded_rectangle([x, y, x + bw, y + bh], radius=14, fill=ACC_BG if on else PANEL,
                                outline=ACC if on else LINE, width=4 if on else 2)
            ft = font("semibold", 28)
            d.text((x + (bw - ft.getlength(title)) / 2, y + 24), title, font=ft, fill=ACC if on else FG)
            size = 19
            while font("mono", size).getlength(sub) > bw - 20 and size > 14:
                size -= 1
            fs = font("mono", size)
            d.text((x + (bw - fs.getlength(sub)) / 2, y + 70), sub, font=fs, fill=SOFT if on else DIM)
            boxes[sid] = (x, y, x + bw, y + bh)
            if i:
                px = boxes[nodes[i - 1][0]][2]
                arrow(d, px + 6, y + bh / 2, x - 6, y + bh / 2, SOFT)
        return boxes

    b1 = row(ROW1, top, 60, W - 60, 226, 118)
    b2 = row(ROW2, top + 270, 60, W - 60, 252, 118)
    # dbt bracket over staging..marts
    xs, xe = b1["stg"][0], b1["marts"][2]
    d.line([(xs, top - 22), (xe, top - 22)], fill=TEAL, width=3)
    d.line([(xs, top - 22), (xs, top - 10)], fill=TEAL, width=3)
    d.line([(xe, top - 22), (xe, top - 10)], fill=TEAL, width=3)
    f = font("semibold", 22)
    lab = "dbt  (DuckDB warehouse)"
    d.rectangle([(xs + xe) / 2 - f.getlength(lab) / 2 - 12, top - 36, (xs + xe) / 2 + f.getlength(lab) / 2 + 12, top - 8], fill=BG)
    d.text(((xs + xe) / 2 - f.getlength(lab) / 2, top - 35), lab, font=f, fill=TEAL)
    # elbow from marts down to tests
    mx = (b1["marts"][0] + b1["marts"][2]) / 2
    tx = (b2["tests"][0] + b2["tests"][2]) / 2
    ymid = top + 118 + 76
    d.line([(mx, top + 124), (mx, ymid)], fill=SOFT, width=3)
    d.line([(mx, ymid), (tx, ymid)], fill=SOFT, width=3)
    arrow(d, tx, ymid, tx, top + 270 - 6, SOFT)


def slide_title(sec: Section, sl: Slide):
    im, d = base()
    d.rectangle([0, 0, W, 10], fill=ACC)
    d.text((120, 300), sec.title, font=font("bold", 104), fill=FG)
    d.text((124, 440), sl.title, font=font("medium", 46), fill=ACC)
    y = 560
    for _, t in sl.items:
        y = paragraph(d, 124, y, t, 36, 1600, SOFT) + 12
    d.text((124, 900), "1920×1080 · captions only · source: docs/walkthrough/script.md",
           font=font("regular", 22), fill=DIM)
    return im


def slide_problem(sec: Section, sl: Slide, idx, total, progress):
    im, d = base()
    header(d, sec.title, [], idx, total)
    d.text((60, 190), sl.title, font=font("bold", 50), fill=FG)
    cards = [("$0.00", "platform vs every invoice", TEAL),
             ("$268,689", "naive sum vs invoices", RED),
             ("$0.00", "unexplained vs the legacy cost tool", TEAL)]
    cw = (W - 120 - 2 * 40) / 3
    for i, (big, small, col) in enumerate(cards):
        x = 60 + i * (cw + 40)
        d.rounded_rectangle([x, 290, x + cw, 470], radius=16, fill=PANEL, outline=LINE, width=2)
        d.text((x + 36, 312), big, font=font("bold", 72), fill=col)
        paragraph(d, x + 36, 412, small, 26, cw - 60, SOFT)
    y = 530
    for _, t in sl.items:
        d.ellipse([66, y + 16, 78, y + 28], fill=ACC)
        y = paragraph(d, 100, y, t, 32, 960, FG) + 22
    # worked example from the README
    x, y0 = 1120, 530
    d.rounded_rectangle([x, y0, W - 60, 900], radius=16, fill=PANEL, outline=LINE, width=2)
    d.text((x + 36, y0 + 28), "One GCP usage row", font=font("semibold", 28), fill=ACC)
    rows = [("usage row", "100.00", "nested credit −18.00", SOFT),
            ("credit line", "−18.00", "the same $18 again", RED)]
    yy = y0 + 92
    for a, b, c, col in rows:
        d.text((x + 36, yy), a, font=font("mono", 25), fill=FG)
        d.text((x + 240, yy), b, font=font("mono", 25), fill=FG)
        d.text((x + 380, yy), c, font=font("regular", 24), fill=col)
        yy += 48
    d.line([(x + 36, yy + 10), (W - 96, yy + 10)], fill=LINE, width=2)
    yy += 34
    d.text((x + 36, yy), "naive", font=font("mono", 26), fill=FG)
    d.text((x + 240, yy), "64.00", font=font("monobold", 26), fill=RED)
    d.text((x + 380, yy), "100 − 18 − 18", font=font("regular", 24), fill=DIM)
    yy += 52
    d.text((x + 36, yy), "platform", font=font("mono", 26), fill=FG)
    d.text((x + 240, yy), "82.00", font=font("monobold", 26), fill=TEAL)
    d.text((x + 380, yy), "= invoice", font=font("regular", 24), fill=DIM)
    footer(d, progress)
    return im


def slide_flow(sec: Section, sl: Slide, idx, total, progress, stages=None, intro=False):
    im, d = base()
    header(d, sec.title, stages or [], idx, total)
    if intro:
        d.text((60, 200), "You are here", font=font("medium", 30), fill=DIM)
        d.text((60, 240), sec.title, font=font("bold", 64), fill=ACC)
        draw_flow(d, stages or [], 430)
    else:
        d.text((60, 200), sl.title, font=font("bold", 56), fill=FG)
        draw_flow(d, [], 360)
        y = 830
        for _, t in sl.items:
            d.ellipse([66, y + 15, 78, y + 27], fill=ACC)
            y = paragraph(d, 100, y, t, 30, W - 180, SOFT) + 12
    footer(d, progress)
    return im


def slide_files(sec: Section, sl: Slide, idx, total, progress):
    im, d = base()
    header(d, sec.title, sec.stages, idx, total)
    # left: file tree
    px0, py0, px1, py1 = 60, 186, 920, 1010
    d.rounded_rectangle([px0, py0, px1, py1], radius=16, fill=PANEL)
    nodes = tree_paths(sec.tree)
    hl = {h.rstrip("/") for h in sl.hl}
    size = 34
    while True:
        lh = int(size * 1.62)
        too_tall = len(nodes) * lh > (py1 - py0 - 60)
        too_wide = any(px0 + 40 + dep * 34 + font("mono", size).getlength(lab) > px1 - 30 for dep, lab, _ in nodes)
        if not (too_tall or too_wide) or size <= 16:
            break
        size -= 1
    f, fb = font("mono", size), font("monobold", size)
    y = py0 + 30 + max(0, ((py1 - py0 - 60) - len(nodes) * lh) // 2)
    for dep, lab, path in nodes:
        x = px0 + 40 + dep * 34
        on = path in hl
        is_dir = lab.endswith("/")
        if on:
            d.rounded_rectangle([px0 + 14, y - 4, px1 - 14, y + lh - 10], radius=8, fill=ACC_BG)
            d.rectangle([px0 + 14, y - 4, px0 + 20, y + lh - 10], fill=ACC)
        for k in range(dep):   # indent guides
            gx = px0 + 40 + k * 34 + 8
            d.line([(gx, y - 6), (gx, y + lh - 8)], fill=LINE, width=1)
        d.text((x, y + (lh - 10 - size) / 2 - 2), lab, font=fb if on else f,
               fill=ACC if on else (SOFT if is_dir else DIM))
        y += lh
    # right: captions
    rx, rw = 980, W - 60 - 980
    y = 200
    y = fit_text(d, rx, y, sl.title, [50, 46, 42, 38], rw, 340, FG, "semibold") + 26
    d.text((rx, y), "WHAT IT DOES", font=font("bold", 22), fill=ACC)
    y += 44
    y = fit_text(d, rx, y, sl.does, [42, 40, 38, 36, 34, 32], rw, 760, FG) + 34
    d.text((rx, y), "WHERE IT FITS", font=font("bold", 22), fill=TEAL)
    y += 44
    fit_text(d, rx, y, sl.fits, [38, 36, 34, 32, 30], rw, 1000, SOFT)
    footer(d, progress)
    return im


def slide_text(sec: Section, sl: Slide, idx, total, progress):
    im, d = base()
    header(d, sec.title, sec.stages, idx, total)
    d.text((60, 200), sl.title, font=font("bold", 56), fill=FG)
    y = 310
    for kind, t in sl.items:
        if kind == "bullet":
            d.ellipse([66, y + 17, 80, y + 31], fill=ACC)
            y = paragraph(d, 104, y, t, 36, W - 200, FG) + 22
        else:
            fm = font("mono", 34)
            d.rounded_rectangle([104, y - 6, 104 + fm.getlength(t) + 60, y + 58], radius=10, fill=PANEL)
            d.text((134, y + 6), t, font=fm, fill=CODE)
            y += 92
    footer(d, progress)
    return im


# --------------------------------------------------------------------------- timing
def words(sl: Slide) -> int:
    """Caption words (titles are file names, read at a glance; commands are not prose)."""
    return len(" ".join([sl.does, sl.fits] + [t for k, t in sl.items if k == "bullet"]).split())


def read_seconds(kind: str, sl: Slide | None) -> float:
    """Minimum time on screen: about 3 s to take in the slide, then caption words at 3 per s."""
    if sl is None:                     # section "you are here" map
        return 2.5
    if kind == "title":
        return 6.0
    return max(6.0, 3.0 + words(sl) / 3.0)


def has_intro(sec: Section) -> bool:
    return sec.kind == "files" or (sec.kind == "text" and bool(sec.stages))


# --------------------------------------------------------------------------- narration
def spoken(text: str) -> str:
    """Script text -> what Piper should read: file suffixes and acronyms spelled out."""
    text = re.sub(r"\.py\b", " dot pie", text)
    text = re.sub(r"\.sql\b", " dot sequel", text)
    text = text.replace("/", " slash ")
    for k, v in SAY_AS.items():
        text = re.sub(rf"(?<![\w-]){re.escape(k)}(?![\w-])", v, text)
    return text


def voice_model() -> Path:
    d = BUILD / "voices"
    d.mkdir(parents=True, exist_ok=True)
    model = d / f"{VOICE}.onnx"
    for f in (model, d / f"{VOICE}.onnx.json"):
        if not f.exists():
            print(f"downloading voice {f.name} ...")
            tmp = f.with_suffix(f.suffix + ".part")
            urllib.request.urlretrieve(VOICE_URL.format(rev=VOICE_REV, name=f.name), tmp)
            tmp.rename(f)
    return model


def synthesize(texts: list[str]) -> list[Path]:
    """One WAV per narration line, cached by text so re-renders only redo changed lines."""
    model = voice_model()
    cache = BUILD / "tts"
    cache.mkdir(parents=True, exist_ok=True)
    out = []
    for text in texts:
        key = hashlib.sha256(f"{VOICE}|{LENGTH_SCALE}|{text}".encode()).hexdigest()[:16]
        wav = cache / f"{key}.wav"
        if not wav.exists():
            subprocess.run([sys.executable, "-m", "piper", "-m", str(model), "-f", str(wav),
                            "--length-scale", LENGTH_SCALE, "--sentence-silence", "0.25"],
                           input=spoken(text), text=True, check=True, capture_output=True)
        out.append(wav)
    return out


def wav_seconds(p: Path) -> float:
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()


def narration_track(clips: list[Path], durations: list[float], out: Path) -> None:
    """Lay each clip at LEAD seconds into its slide; silence elsewhere."""
    with wave.open(str(clips[0])) as w:
        params = w.getparams()
    rate, width = params.framerate, params.sampwidth * params.nchannels
    with wave.open(str(out), "wb") as dst:
        dst.setparams(params)
        for clip, dur in zip(clips, durations):
            with wave.open(str(clip)) as src:
                frames = src.readframes(src.getnframes())
            total = round(dur * rate)
            lead = round(LEAD * rate)
            pad = max(0, total - lead - len(frames) // width)
            dst.writeframes(b"\0" * lead * width + frames + b"\0" * pad * width)


# --------------------------------------------------------------------------- main
def plan(sections: list[Section]):
    """Ordered list of (renderer args, minimum seconds, narration)."""
    out = []
    nsec = len(sections)
    for i, sec in enumerate(sections, 1):
        if has_intro(sec):
            out.append((("intro", sec, None, i, nsec), read_seconds(sec.kind, None), sec.say))
        for sl in sec.slides:
            out.append(((sec.kind, sec, sl, i, nsec), read_seconds(sec.kind, sl), sl.say))
    return out


def render(items, durations: list[float], outdir: Path) -> list[Path]:
    if outdir.exists():
        shutil.rmtree(outdir)
    outdir.mkdir(parents=True)
    total_t = sum(durations)
    t = 0.0
    frames = []
    for n, ((kind, sec, sl, i, nsec), secs) in enumerate(zip([a for a, _, _ in items], durations), 1):
        t += secs
        prog = t / total_t
        if kind == "intro":
            im = slide_flow(sec, sl, i, nsec, prog, stages=sec.stages, intro=True)
        elif kind == "title":
            im = slide_title(sec, sl)
        elif kind == "problem":
            im = slide_problem(sec, sl, i, nsec, prog)
        elif kind == "flow":
            im = slide_flow(sec, sl, i, nsec, prog)
        elif kind == "text":
            im = slide_text(sec, sl, i, nsec, prog)
        else:
            im = slide_files(sec, sl, i, nsec, prog)
        p = outdir / f"{n:03d}.png"
        im.save(p, optimize=False)
        frames.append(p)
    return frames


def assemble(frames: list[Path], durations: list[float], audio: Path | None, out: Path) -> None:
    lst = frames[0].parent / "frames.txt"
    with lst.open("w") as fh:
        for p, s in zip(frames, durations):
            fh.write(f"file '{p.name}'\nduration {s}\n")
        fh.write(f"file '{frames[-1].name}'\n")   # concat demuxer needs the last frame repeated
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst)]
    if audio:
        cmd += ["-i", str(audio), "-c:a", "aac", "-b:a", "96k", "-ac", "1"]
    else:
        cmd += ["-an"]
    cmd += ["-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", "20",
            "-tune", "stillimage", "-movflags", "+faststart", "-shortest", str(out)]
    subprocess.run(cmd, check=True, cwd=lst.parent)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slides", action="store_true", help="render PNG slides only")
    ap.add_argument("--no-voice", action="store_true", help="captions only, no narration")
    args = ap.parse_args()
    sections = parse(SCRIPT.read_text())
    check(sections)
    items = plan(sections)
    durations = [m for _, m, _ in items]
    clips = None
    if not (args.no_voice or args.slides):
        clips = synthesize([say for _, _, say in items])
        durations = [max(m, LEAD + wav_seconds(c) + TAIL) for m, c in zip(durations, clips)]
    durations = [round(d, 2) for d in durations]
    frames = render(items, durations, BUILD / "slides")
    total = sum(durations)
    print(f"{len(frames)} slides, {total:.0f} s ({total / 60:.1f} min) -> {BUILD}")
    if args.slides:
        return
    audio = None
    if clips:
        audio = BUILD / "narration.wav"
        narration_track(clips, durations, audio)
    assemble(frames, durations, audio, OUT)
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
