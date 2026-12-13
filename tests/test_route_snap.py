#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_route_snap.py — regression test for a detached manual `route`.

Why this exists: a relation with a manual `route` used to be drawn
literally, without connecting the first or last point to the edge of the
source or target element, respectively. Such an arrow could float free of
its box, and no check caught it.

This test deliberately builds the same situation: a relation whose first
route point does not lie on the y edge of the source element and whose last
point does not lie on the x edge of the target element. It fails as soon as
`route_of()` no longer snaps them, or as soon as `archimate-view.py --check-geometry`
no longer flags the deviation as DETACHED END.

    python3 test_route_snap.py

Exit 0 = the snap and the check both still work.
"""
import os
import sys

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401


from archimate_kit import facade as A  # noqa: E402
from archimate_kit.checks import geometry as C  # noqa: E402

SPEC = {
    "title": "test — detached route",
    "elements": [
        {"id": "sender", "type": "Application_Component",
         "pos": [1300, 123], "size": [180, 60], "label": "Sender"},
        {"id": "receiver", "type": "Application_Component",
         "pos": [40, 400], "size": [180, 60], "label": "Receiver"},
    ],
    "relations": [
        {"from": "sender", "to": "receiver", "type": "flow",
         # y=34 does not lie on the edge of sender (y 123-183); x=60 does
         # not lie on the edge of receiver (x 40-220).
         "route": [[1400, 34], [60, 34]]},
    ],
}


def test_route_of_snaps_both_ends():
    by_id, _, rels = A.validate(SPEC)
    A.layout(SPEC)
    r = rels[0]
    pts, manual = A.route_of(by_id, r)
    assert manual is True

    source, target = by_id["sender"], by_id["receiver"]
    bx, by, bw, bh = A._rect(source)
    dx, dy, dw, dh = A._rect(target)

    x0, y0 = pts[0]
    assert bx - 1e-6 <= x0 <= bx + bw + 1e-6
    assert by - 1e-6 <= y0 <= by + bh + 1e-6

    x1, y1 = pts[-1]
    assert dx - 1e-6 <= x1 <= dx + dw + 1e-6
    assert dy - 1e-6 <= y1 <= dy + dh + 1e-6

    # the intermediate waypoints — the real reason to use `route` — stay
    # unchanged
    assert pts[1:-1] == [tuple(p) for p in r["route"][1:-1]]


def test_render_draws_snapped_polyline():
    svg, _size = A.render(SPEC)
    by_id, _, rels = A.validate(SPEC)
    A.layout(SPEC)
    pts, _ = A.route_of(by_id, rels[0])
    points = " ".join(f"{px:.0f},{py:.0f}" for px, py in pts)
    assert points in svg, "render() does not draw the snapped points"
    # the raw, unsnapped coordinate from the spec must no longer appear
    assert "1400,34 60,34" not in svg


def test_check_flags_detached_from_element():
    _n_segs, found = C.findings(SPEC)
    detached = found["detached_ends"]
    assert len(detached) == 2, f"expected 2 findings (start + end), got {detached!r}"
    assert any("sender" in v for v in detached)
    assert any("receiver" in v for v in detached)


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
