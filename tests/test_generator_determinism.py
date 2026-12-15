"""`make data` must regenerate byte-identical files (fixed seed)."""

import hashlib

from generator import generate


def digest(root):
    h = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return h


def test_two_runs_produce_identical_files(tmp_path):
    # Fails if anything random escapes the seeded generator (unseeded RNG, set/dict
    # ordering, wall-clock timestamps in the output).
    generate.main(tmp_path / "a")
    generate.main(tmp_path / "b")
    a, b = digest(tmp_path / "a"), digest(tmp_path / "b")
    assert len(a) > 180
    assert a == b
