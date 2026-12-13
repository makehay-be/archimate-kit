# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""archimate-view.py --check-geometry — geometric post-check on an archimate-kit spec.

Why
---
`archimate-view.py --validate` checks the *model* (the three notation rules), plus two soft
signals: labels that overflow their box and arrows that do not lie in one
dimension. What it does *not* see is the **geometry of the diagram**: two lines
that cross, a line that runs straight through a box it does not belong to, and
two boxes that overlap. All three are invisible to `--validate` and easy to miss
by eye — which is why references/notation.md §8 requires you to *count*
crossings rather than estimate them.

The box-overlap check exists because a `pos` slightly off can make two containers
overlap by a few pixels: no line bends, none crosses, and yet the diagram is wrong.

Check 6 then closed a gap: layout principle 4 — an arrow must be
longer than its own label — was the only one of the eight principles that
nothing checked mechanically, even though §5.1 calls it the most common
readability problem. If you want to see the *gradient* instead of only the
violation (how much margin does each arrow have left?), run
`archimate-view.py spec.json --measure` — that report also shows
checks 2 and 7 below as a preview, before this standalone check fails hard on
them.

Check 7 closes another gap: check 6 tests a label against *its
own* arrow, but not against the box of *another*, unrelated element. On the
order-process practice example, the label of a relation fell right over the
text of a completely different element — damage to readability that none of
the six checks of the time caught, and that only showed up on the rendered
diagram.

Check 8 closes a gap that neither the six checks above nor a
render itself caught: a manual `route` whose start or end point did not lie on
the edge of the source or target element respectively, i.e. an arrow that
visibly starts or ends detached from its box. Since then, `route_of()` (in
archimate_kit/routing.py) always snaps such a point to the nearest edge, so the
floating end point itself no longer occurs — but this check still reports how
far the raw number in the spec was from that edge, because that deviation
means the snapped line arrives somewhere other than where the author had
estimated by hand.

Check 9 catches what check 1 misses by definition: two
**parallel** lines of different relations that run so close together that
they coincide on the diagram. Two parallel lines never intersect — no
intersection point, so invisible to the crossing check — but the auto-router
can still place them a few pixels apart whenever two separate relations run
into or out of the same element (e.g. a vertical relation `a → b` and a
vertical relation `b → c`, running right next to each other). The result is a
double line with clashing labels, easily mistaken for a single line at a
glance. The thresholds (_PARALLEL_THRESHOLD apart, running side by side for
more than ALIGN_MIN) are named constants.

Usage
-----
  python3 archimate-view.py spec.json [spec2.json …] --check-geometry

For each spec it prints a count and, if there is anything, the pairs involved
by name — **with the remedy, in pixels**. That last part is deliberate: the
check already has the geometry in hand, so "how many px must this box move" is
arithmetic the script does for free and that the reader would otherwise redo by
hand on every round. What stays a judgment — *which* box may move, or whether
you keep a bend on purpose — the script leaves open.

Requires only the Python standard library.
"""
import math
import os
import sys

from .. import facade as A
from ..messages import DETAIL_WIDTH, pluralize

# The advice that every line of a category ends with: the check writes it in
# full, the chain cuts each line at the marker and prints the tail once below
# the category. Marker and tail come from the same constants as the check
# texts, so the two cannot drift apart (`test_chain.py` checks the markers).
CROSSING_MARKER = "One of the two must get out of the other's lane"
CROSSING_TAIL = ("align the elements involved on one axis (notation.md §5.1, "
                 "principles 2/3), or keep a bend here on purpose")
CROSSING_ADVICE = f"{CROSSING_MARKER}: {CROSSING_TAIL}"
OVERLAP_MARKER = "If one of them has its own `size`"
OVERLAP_ADVICE = f"{OVERLAP_MARKER}, check first whether that size is still right"
ARROW_MARKER = "Lengthen the arrow or "
ARROW_TAIL = ("lengthen the arrow and give `label` as a list of lines (horizontal arrow) or "
              "put the label beside it with `anchor` (vertical arrow) (notation.md §5.1, "
              "principle 4)")
PARALLEL_MARKER = "An auto-routed line follows its boxes"
PARALLEL_TAIL = ("move a box on one side of one of the two relationships, or give one of "
                 "them its own `route`")
PARALLEL_ADVICE = f"{PARALLEL_MARKER}, so {PARALLEL_TAIL}"

# The nine checks in the reading order of `findings()`: the key (also the key
# in the metrics log), the label of a detail line (the singular of the key),
# the singular and plural form in a count, and, where every line of the check
# ends in the same advice, `(marker, tail)`: the chain cuts a line at the
# marker and prints the tail once below the category. The GEOMETRY summary
# and the Metrics line of the chain and the summary of --check-geometry all
# read their forms from this table.
CATEGORIES = (
    ("crossings", "CROSSING", "crossing", "crossings",
     (". " + CROSSING_MARKER, CROSSING_TAIL)),
    ("lines_through_box", "THROUGH BOX", "line through a box", "lines through boxes", None),
    ("overlaps", "OVERLAP", "overlapping box pair", "overlapping box pairs",
     (". " + OVERLAP_MARKER, OVERLAP_ADVICE[0].lower() + OVERLAP_ADVICE[1:])),
    ("in_header_band", "IN HEADER BAND", "child in a header band", "children in a header band",
     None),
    ("outside_parent", "OUTSIDE PARENT", "child outside its parent",
     "children outside their parent", None),
    ("labels_on_arrow", "LABEL ON ARROW", "label covering its arrow",
     "labels covering their arrows",
     (". " + ARROW_MARKER, ARROW_TAIL)),
    ("labels_on_box", "LABEL ON BOX", "label over another element", "labels over other elements",
     None),
    ("detached_ends", "DETACHED END", "detached route end", "detached route ends", None),
    ("close_parallels", "CLOSE PARALLEL", "parallel line too close", "parallel lines too close",
     (". " + PARALLEL_MARKER, PARALLEL_TAIL)),
)


def count_text(key, n):
    """`4 crossings`, `1 line through a box`: a count in the form of its category."""
    _, _, singular, plural, _ = next(c for c in CATEGORIES if c[0] == key)
    return pluralize(n, singular, plural)


def detail_line(label, text):
    """A detail line: two spaces, the label in a field of DETAIL_WIDTH, the text."""
    return "  " + label.ljust(DETAIL_WIDTH) + text


def _crosses(p1, p2, p3, p4):
    """Proper crossing of two segments — a touching point does not count."""
    def d(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2 = d(p3, p4, p1), d(p3, p4, p2)
    d3, d4 = d(p1, p2, p3), d(p1, p2, p4)
    return (((d1 > 1e-9 and d2 < -1e-9) or (d1 < -1e-9 and d2 > 1e-9)) and
            ((d3 > 1e-9 and d4 < -1e-9) or (d3 < -1e-9 and d4 > 1e-9)))


def _intersection(a, b, c, d):
    """Intersection point of two segments. Trivial for orthogonal segments,
    which is the normal case; the general formula handles a manual diagonal
    `route`."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    denom = r[0] * s[1] - r[1] * s[0]
    if abs(denom) < 1e-9:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / denom
    return (a[0] + t * r[0], a[1] + t * r[1])


# px — distance between two parallel lines below which they count as "too
# close together"; chosen by eye, not measured. It must stay below the
# auto-layout's AUTO_PORT_SPACING (test_twins.py guards that). How far the
# two must run side by side to count is the router's ALIGN_MIN.
_PARALLEL_THRESHOLD = 20


def _parallel_too_close(a1, b1, a2, b2):
    """Two segments that **do not cross because they run parallel**, but so
    close together that they coincide on the diagram or their labels clash.

    `_crosses` misses this by definition: two parallel lines have no
    intersection point. Only orthogonal pairs with the same orientation
    qualify; a diagonal segment of a manual `route` is skipped.

    Returns `(axis, distance, overlap, lo, hi)` on a hit — with `axis` the axis
    along which the lines are apart (`"x"` for two vertical lines, `"y"` for
    two horizontal ones) and `lo`/`hi` the range on the other axis over which
    they run side by side — otherwise `None`."""
    vert1, vert2 = abs(a1[0] - b1[0]) < 0.5, abs(a2[0] - b2[0]) < 0.5
    hor1, hor2 = abs(a1[1] - b1[1]) < 0.5, abs(a2[1] - b2[1]) < 0.5
    if vert1 and vert2:
        axis, distance = "x", abs(a1[0] - a2[0])
        spans = ((a1[1], b1[1]), (a2[1], b2[1]))
    elif hor1 and hor2:
        axis, distance = "y", abs(a1[1] - a2[1])
        spans = ((a1[0], b1[0]), (a2[0], b2[0]))
    else:
        return None
    lo = max(min(spans[0]), min(spans[1]))
    hi = min(max(spans[0]), max(spans[1]))
    overlap = hi - lo
    if distance < _PARALLEL_THRESHOLD and overlap > A.ALIGN_MIN:
        return axis, distance, overlap, lo, hi
    return None


def findings(spec):
    """The nine checks as **data**: `(number of segments, {category: lines})`.

    Split off from `check_file()` because otherwise the counts would exist only
    as printed text and could not be measured without parsing the output.
    `benchmarks/bench.py` uses this form to determine the baseline of a
    bare spec — the number that must drop as the auto-layout improves.

    The key order is the reading order of the report; `check_file()` relies on
    it, so a new check goes in its proper place in the dict."""
    by_id, parents, segs = A.segments(spec)

    # 1 — crossing lines
    crossings = []
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            n1, r1, a1, b1 = segs[i]
            n2, r2, a2, b2 = segs[j]
            if r1 is not r2 and _crosses(a1, b1, a2, b2):
                p = _intersection(a1, b1, a2, b2)
                axis1, v1 = A.segment_axis(a1, b1)
                axis2, v2 = A.segment_axis(a2, b2)
                where = f" at ({p[0]:.0f},{p[1]:.0f})" if p else ""
                crossings.append(
                    f"{n1}  ×  {n2}{where} — {n1} is {axis1} at {v1:.0f}, "
                    f"{n2} is {axis2} at {v2:.0f}. {CROSSING_ADVICE}")

    # 2 — line straight through a box it does not belong to. Source, target,
    # their ancestors and their descendants do not count: that is where the
    # line *belongs*. Shared with `archimate-view.py --measure`, which shows the
    # same finding early — this is where it fails hard.
    through_box = [f"{name}  through  {eid} — {msg}"
                for name, eid, msg in A.through_box_findings(spec)]

    # 3 — overlapping boxes that are not nested in each other
    overlap, ids = [], list(by_id)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            if (ids[i] in A.self_and_ancestors(parents, ids[j]) or
                    ids[j] in A.self_and_ancestors(parents, ids[i])):
                continue
            a, b = by_id[ids[i]], by_id[ids[j]]
            ox = min(a["_x"] + a["_w"], b["_x"] + b["_w"]) - max(a["_x"], b["_x"])
            oy = min(a["_y"] + a["_h"], b["_y"] + b["_h"]) - max(a["_y"], b["_y"])
            if ox > A.PX_TOLERANCE and oy > A.PX_TOLERANCE:
                axis, shift = ("x", ox) if ox <= oy else ("y", oy)
                overlap.append(
                    f"{ids[i]} × {ids[j]}  ({ox:.0f}x{oy:.0f}px) — "
                    f"cheapest along the {axis} axis: move one of them ≥{shift:.0f}px. "
                    f"{OVERLAP_ADVICE}")

    # 4 — child that sits in the header band of its own parent. The auto-layout
    # neatly places children *below* the header band, but a manual `pos`
    # bypasses that: the child then slides over the second line of the
    # container label. Check 3 (overlap) does not see this, because a child
    # *belongs* inside its parent.
    in_header_band = []
    for eid, el in by_id.items():
        parent_id = parents.get(eid)
        if parent_id is None:
            continue
        parent = by_id[parent_id]
        header = parent["_header_h"]
        shortfall = (parent["_y"] + header) - el["_y"]
        if shortfall > A.PX_TOLERANCE:
            in_header_band.append(
                f"{eid} sits {shortfall:.0f}px too high in {parent_id} "
                f"(header band {header:.0f}px, so y ≥ {parent['_y'] + header:.0f})")

    # 6 — label that completely covers its own arrow (layout principle 4). The
    # label area is opaque and sits in the middle of the arrow, so if it is
    # wider (for a horizontal arrow) or taller (for a vertical one) than the
    # segment it sits on, the relation disappears and the reader is left with
    # text between two boxes. Purely geometric, and before this check the only
    # one of the eight principles not checked anywhere — the eye was the only
    # check.
    # Measured against the *longest* segment, because that is where
    # A._anchor() places the label. A custom `anchor` moves the label, which
    # makes this an approximation rather than proof, so those relations are
    # skipped.
    covers_arrow = []
    for r in [x for x in A.validate(spec)[2] if not x["_nest"]]:
        if not r.get("label") or r.get("anchor"):
            continue
        pts, _manual = A.route_of(by_id, r)
        (p, q), length = A.anchor_segment(pts)
        bw, bh = A.rel_label_size(r["label"])
        horizontal = abs(q[0] - p[0]) >= abs(q[1] - p[1])
        extent = bw if horizontal else bh
        if extent >= length:
            covers_arrow.append(
                f"{r['from']} → {r['to']}: label area {extent:.0f}px on a "
                f"{'horizontal' if horizontal else 'vertical'} arrow of "
                f"{length:.0f}px — {extent - length:.0f}px too much. " + ARROW_MARKER
                + ("give `label` as a list of lines (notation.md §5.1, principle 4)."
                   if horizontal else
                   "put the label beside it with `anchor` — wrapping only makes it "
                   "worse on a vertical arrow (notation.md §5.1, principle 4)."))

    # 5 — child that sticks out of its own parent. A container *without* `size`
    # grows around its children; if you *do* give it one, that promise no
    # longer holds and a child that is too large or placed too low simply
    # sticks out. Check 3 does not see this: it excludes parent-child pairs,
    # because a child *belongs* inside its parent. So this is the same gap as
    # check 4.
    outside_parent = []
    for eid, el in by_id.items():
        parent_id = parents.get(eid)
        if parent_id is None:
            continue
        o = by_id[parent_id]
        right = (el["_x"] + el["_w"]) - (o["_x"] + o["_w"] - A.PADDING)
        below = (el["_y"] + el["_h"]) - (o["_y"] + o["_h"] - A.PADDING)
        left = (o["_x"] + A.PADDING) - el["_x"]
        side = [n for n, v in (("right", right), ("bottom", below), ("left", left))
                if v > A.PX_TOLERANCE]
        if side:
            worst = max(right, below, left)
            outside_parent.append(
                f"{eid} sticks out {worst:.0f}px past {parent_id} ({', '.join(side)}) — "
                + (f"'{parent_id}' has its own `size` and so does not grow with its children"
                   if o.get("size") else
                   f"'{eid}' has its own `pos`, and a container does not grow around a "
                   f"child with `pos`" if el.get("pos") else
                   f"'{parent_id}' grows only to the right and down, not to the left"
                   if left > A.PX_TOLERANCE else
                   f"'{parent_id}' did not grow around it, although it has no `size` "
                   f"and '{eid}' has no `pos`"))

    # 7 — relation label that falls over the box of an unrelated element.
    # The label floats on the longest segment (or on an `anchor`) and itself
    # covers an area there — if *that* area falls over *another* element, that
    # element's text becomes unreadable without any line running through it.
    # Check 2 (THROUGH BOX) does not see this: it looks at the line, not at the
    # label area next to it. Found on the order-process practice example:
    # the label of "reserve → req" fell over the text of "Manage the
    # baskets", and none of the six checks that existed then caught it.
    label_over = [f"{name}  over  {eid} — {msg}"
                  for name, eid, msg in A.label_over_element_findings(spec)]

    # 8 — manual `route` whose start or end point does not lie on the edge of
    # the source or target element respectively. `route_of()` now always
    # snaps that point to the nearest edge, so this never draws a floating
    # arrow anymore — but a nonzero margin here means that the raw number in
    # the spec did not match the real box (often a coordinate estimated by
    # hand instead of queried with `--measure`), and so the snapped line arrives
    # somewhere other than the author intended.
    detached = []
    for r in [x for x in A.validate(spec)[2] if not x["_nest"]]:
        if not r.get("route"):
            continue
        raw = [tuple(p) for p in r["route"]]
        for side, point, eid in ((r["from"], raw[0], r["from"]),
                                 (r["to"], raw[-1], r["to"])):
            el = by_id[eid]
            snapped = A._edge_point(point[0], point[1], A._rect(el))
            distance = ((point[0] - snapped[0]) ** 2 + (point[1] - snapped[1]) ** 2) ** 0.5
            if distance > A.PX_TOLERANCE:
                end_name = "start point" if point is raw[0] else "end point"
                detached.append(
                    f"{r['from']} → {r['to']}: {end_name} ({point[0]:.0f},"
                    f"{point[1]:.0f}) is {distance:.0f}px off the edge of "
                    f"{eid} — the renderer snaps it to ({snapped[0]:.0f},"
                    f"{snapped[1]:.0f}); check that this is where you wanted "
                    f"the arrow to arrive")

    # 9 — parallel lines of two different relations that run too close
    # together. No crossing (so invisible to check 1), but on the diagram they
    # still merge into a double line with clashing labels. For each pair of
    # relations the closest hit counts, so a relation with several segments
    # does not report the same pair more than once.
    best = {}
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            n1, r1, a1, b1 = segs[i]
            n2, r2, a2, b2 = segs[j]
            if r1 is r2:
                continue
            hit = _parallel_too_close(a1, b1, a2, b2)
            if not hit:
                continue
            key = (id(r1), id(r2))
            if key not in best or (hit[1], -hit[2]) < (
                    best[key][2][1], -best[key][2][2]):
                best[key] = (n1, n2, hit, a1, a2)
    parallel = []
    for n1, n2, (axis, distance, length, lo, hi), a1, a2 in best.values():
        shortfall = math.ceil(_PARALLEL_THRESHOLD - distance)
        run_axis = "y" if axis == "x" else "x"
        i = 0 if axis == "x" else 1         # coordinate on which they differ
        parallel.append(
            f"{n1}  ‖  {n2}  ({distance:.0f}px apart at {axis}="
            f"{a1[i]:.0f} and {a2[i]:.0f}, "
            f"{length:.0f}px overlap over {run_axis}={lo:.0f}–{hi:.0f}) — "
            f"one of the two lanes must move ≥{shortfall}px along the {axis} axis to "
            f"reach {_PARALLEL_THRESHOLD}px. {PARALLEL_ADVICE}")

    return len(segs), {
        "crossings": crossings,
        "lines_through_box": through_box,
        "overlaps": overlap,
        "in_header_band": in_header_band,
        "outside_parent": outside_parent,
        "labels_on_arrow": covers_arrow,
        "labels_on_box": label_over,
        "detached_ends": detached,
        "close_parallels": parallel,
    }


def log_check_metrics(spec_path, n_segs, found):
    """Write the `check-geometry` line of the metrics hook (inert without
    `ARCHIMATE_METRICS_LOG`).

    One function for the standalone check and the chain
    (`archimate-view.py --chain`): that way both lines have the same keys in
    the same order by construction, and the round count
    `grep -c '"kind": "check-geometry"'` stays correct."""
    total = sum(len(v) for v in found.values())
    A.log_metrics("check-geometry", spec_path, total=total, segments=n_segs,
              **{k: len(v) for k, v in found.items()})
    return total


def check_file(spec_path):
    spec = A.load_spec(spec_path)
    n_segs, found = findings(spec)
    print(f"{os.path.basename(spec_path)}: {pluralize(n_segs, 'segment')} · "
          + " · ".join(count_text(key, len(found[key])) for key, *_ in CATEGORIES))
    for key, label, *_ in CATEGORIES:
        for text in found[key]:
            print(detail_line(label, text))
        if key == "lines_through_box" and found[key]:
            print("  → the clearance is the smallest move of the box; you can also "
                  "shift the lane itself by moving its ends.")
    total = sum(len(v) for v in found.values())
    if total > 1:
        # The chain is a loop, and every round costs time and tokens.
        # Regenerating after each finding means paying for that loop once per
        # finding — while a single pos change often fixes several at once, and
        # sometimes creates a new one that you only see after the next
        # generation anyway.
        print(f"  → {total} findings. Fix them together in one edit, then run "
              f"again; not one round per finding.")
    log_check_metrics(spec_path, n_segs, found)
    return total


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip().split("Usage")[1], file=sys.stderr)
        return 2
    return 1 if sum(check_file(p) for p in argv[1:]) else 0
