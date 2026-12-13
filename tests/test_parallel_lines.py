#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_parallel_lines.py — regression test for check 9 (parallel lines too close).

Why this exists: two parallel lines of different relations never intersect, so
the crossing check (1) misses them by definition — while the auto-router can
place them a few pixels apart, so that they coincide on the diagram and their
labels collide. Check 9 fills that gap.

The test deliberately builds that situation with generic elements: two
separate relations (`a → b` and `c → d`) that both run vertically, the first
at x=50 and the second at x=64 (the middle of the overlap of c and d).
Neither has a `route`: the lines come from the auto-routing. Alongside it,
the baseline case: the same spec with c and d far to the right, where there
is nothing to report.

    python3 test_parallel_lines.py

Exit 0 = check 9 reports the lines that are too close, and stays silent when
they are far enough apart.
"""
import copy
import os
import sys

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401


from archimate_kit import facade as A  # noqa: E402
from archimate_kit.checks import geometry as C  # noqa: E402


def _spec(c_x):
    """Return a spec where `a → b` lies at x=50 (a and b share x 0–100) and
    `c → d` lies at the middle of the overlap of c and d: width 22, so
    `c_x + 11`. No crossings, no line through a box, no overlapping boxes."""
    return {
        "title": "test — parallel lines",
        "elements": [
            {"id": "a", "type": "Application_Component",
             "pos": [0, 0], "size": [100, 40], "label": "a"},
            {"id": "b", "type": "Application_Component",
             "pos": [0, 300], "size": [100, 40], "label": "b"},
            {"id": "c", "type": "Application_Component",
             "pos": [c_x, 100], "size": [22, 40], "label": "c"},
            {"id": "d", "type": "Application_Component",
             "pos": [c_x, 200], "size": [22, 40], "label": "d"},
        ],
        "relations": [
            {"from": "a", "to": "b", "type": "flow", "label": "ab"},
            {"from": "c", "to": "d", "type": "flow", "label": "cd"},
        ],
    }


def test_parallel_lines_too_close_are_reported():
    _n, found = C.findings(_spec(53))
    parallel = found["close_parallels"]
    assert len(parallel) == 1, f"expected 1 finding, got {parallel!r}"
    assert "a → b" in parallel[0] and "c → d" in parallel[0]
    # the lines are 14px apart (x=50 and x=64): 6px short of 20px
    assert "14px apart" in parallel[0], parallel[0]
    assert "≥6px" in parallel[0], f"the fix in pixels is missing or wrong: {parallel[0]!r}"
    # and only check 9 fires: no crossing, no line through a box
    for key, lines in found.items():
        if key != "close_parallels":
            assert not lines, f"unexpected finding in {key}: {lines!r}"


def test_far_enough_apart_gives_no_report():
    _n, found = C.findings(_spec(153))
    assert found["close_parallels"] == [], found["close_parallels"]


def test_threshold_is_exclusive():
    # exactly 20px apart (c_x=59 -> x=70) does not count as too close
    _n, found = C.findings(_spec(59))
    assert found["close_parallels"] == []
    # 19px does
    _n, found = C.findings(_spec(58))
    assert len(found["close_parallels"]) == 1


def test_only_lines_running_side_by_side_count():
    # c, d and b move so that the y bands barely overlap: an overlap of at
    # most 16px does not count, so no report either
    spec = _spec(53)
    for el in spec["elements"]:
        if el["id"] in ("c", "d"):
            el["pos"][1] += 200          # c → d now runs from y 340 to 400
    spec["elements"][1]["pos"][1] = 350  # b moves down too; a → b runs from 40 to 350
    # overlap in y: 340..350 = 10px, below the threshold of 16px
    _n, found = C.findings(spec)
    assert found["close_parallels"] == []


def test_a_relation_against_itself_does_not_count():
    # one relation with a route that loops alongside itself: one relation,
    # so nothing to collide with
    spec = _spec(153)
    spec["relations"][0]["route"] = [[50, 40], [50, 200], [60, 200], [60, 40],
                                      [50, 40], [50, 300]]
    _n, found = C.findings(copy.deepcopy(spec))
    assert found["close_parallels"] == []


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
