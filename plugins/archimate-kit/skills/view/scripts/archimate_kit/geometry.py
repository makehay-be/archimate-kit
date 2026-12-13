# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The geometry report: crossings, lines through boxes, labels over elements,
and --measure."""
from .notation import TYPES
from .constants import ALIGN_MIN, BOX_INSET, ICON_SPACE, PADDING
from .errors import UsageError
from .text import _text_width
from .model import _flatten, descendants, self_and_ancestors
from .validate import validate
from .routing import (_anchor, _rect, anchor_segment, header_boxes, rel_label_size, route_of, clearance)
from .layout import _is_bare, _measure, layout


def check_dimensions(spec):
    """Return the drawn relations whose route is *not* one-dimensional.

    Layout principle 1 from references/notation.md §5.1: keep every arrow
    purely horizontal or purely vertical. A route with more than one leg has
    a bend, which usually means the two elements are not aligned, not that
    the arrow *needs* a bend."""
    by_id, _, rels = validate(spec)
    layout(spec)
    bends = []
    for r in rels:
        if r["_nest"]:
            continue
        pts, _manual = route_of(by_id, r)
        if len(pts) > 2:
            bends.append((f"{r['from']} → {r['to']}", len(pts) - 1))
    return bends


# A label line counts as too wide once its estimate exceeds the room in its box
# by more than WIDE_LABEL_SLACK px. Chosen by eye, not measured.
WIDE_LABEL_SLACK = 1


def check_labels(spec):
    """Warnings for labels that probably overflow their box."""
    by_id, _, _ = _flatten(spec.get("elements", []))
    for el in by_id.values():
        _measure(el)
    warnings = []
    for eid, el in by_id.items():
        if TYPES[el["type"]][1] == "point":
            continue                      # label beside the shape, not in it
        available = el["_w"] - 2 * PADDING - ICON_SPACE
        for r in el.get("_text_lines", []):
            if _text_width(r) > available + WIDE_LABEL_SLACK:
                warnings.append(
                    f"{eid!r}: line {r!r} is ~{_text_width(r):.0f}px wide, but the "
                    f"box has room for ~{available:.0f}px. Set `size` or shorten "
                    f"the label.")
    return warnings


def segments(spec):
    """All drawn line segments, with the relation they belong to.

    Shared by `measure()` here and `archimate-view.py --check-geometry`, so the
    line-through-box check is computed in one place, not in two files."""
    by_id, parents, rels = validate(spec)
    layout(spec)
    result = []
    for r in rels:
        if r["_nest"]:
            continue                       # shown by the nesting
        pts, _manual = route_of(by_id, r)
        for a, b in zip(pts, pts[1:]):
            result.append((f"{r['from']} → {r['to']}", r, a, b))
    return by_id, parents, result


def through_box_findings(spec):
    """Check every drawn line segment against every uninvolved element:
    which boxes are in its way?

    Moved here from archimate-view.py --check-geometry so `--measure` can
    run the same check earlier: a `pos` fix that makes one bent route 1D
    (§5.1 principle 2/3) can route a line straight through a completely
    different box, and until now that only showed up on the next, separate
    `archimate-view.py --check-geometry` run."""
    by_id, parents, segs = segments(spec)
    result = []
    for name, r, a, b in segs:
        exempt = (self_and_ancestors(parents, r["from"]) | self_and_ancestors(parents, r["to"]) |
                descendants(parents, r["from"]) | descendants(parents, r["to"]))
        lo_x, hi_x = min(a[0], b[0]), max(a[0], b[0])
        lo_y, hi_y = min(a[1], b[1]), max(a[1], b[1])
        for eid, el in by_id.items():
            if eid in exempt:
                continue
            x, y, w, h = el["_x"], el["_y"], el["_w"], el["_h"]
            if (hi_x > x + BOX_INSET and lo_x < x + w - BOX_INSET
                    and hi_y > y + BOX_INSET and lo_y < y + h - BOX_INSET):
                result.append((name, eid, clearance(a, b, eid, el)))
    return result


def header_crossings(spec):
    """Lines that cross a container's header, over its label text or its
    icon. A soft signal, not a finding.

    THROUGH BOX misses this: a container that is an ancestor of the source or
    target is *supposed* to carry the line. But a line that enters a child
    from above, or leaves one upwards, crosses the header band on its way,
    and if it runs over the text, the container label becomes unreadable.
    Soft, because a finished diagram may do this on purpose (a line leaving a
    deeply nested element upwards often has no other way out); the
    2D layout does include it in its cost and so avoids it automatically."""
    by_id, parents, segs = segments(spec)
    result = []
    for name, r, a, b in segs:
        carriers = ((self_and_ancestors(parents, r["from"]) | self_and_ancestors(parents, r["to"]))
                   - {r["from"], r["to"]})
        lo_x, hi_x = min(a[0], b[0]), max(a[0], b[0])
        lo_y, hi_y = min(a[1], b[1]), max(a[1], b[1])
        for eid in sorted(carriers):
            if any(hi_x > vx and lo_x < vx + vw and hi_y > vy and lo_y < vy + vh
                   for vx, vy, vw, vh in header_boxes(by_id[eid])):
                result.append((name, eid))
    return result


def label_over_element_findings(spec):
    """Relation labels that overlap the box of an uninvolved element.

    The label sits on the longest segment (or at an explicit `anchor`) and
    covers an area of its own there (§5.1 principle 4, see
    `rel_label_size`). If that area overlaps the box of *another* element,
    that element's own text becomes unreadable even though no line runs
    through it. `through_box_findings` above misses this, because it looks
    at the line, not at the label area beside it.
    Found on the order-process practice example: the label of
    "reserve → req" covered the text of "Manage the baskets", and none of
    the six geometry checks that existed then caught it."""
    by_id, parents, rels = validate(spec)
    layout(spec)
    result = []
    for r in rels:
        if r["_nest"] or not r.get("label"):
            continue
        pts, _manual = route_of(by_id, r)
        lx, ly = r["anchor"] if r.get("anchor") else _anchor(pts)
        bw, bh = rel_label_size(r["label"])
        lo_x, hi_x = lx - bw / 2, lx + bw / 2
        lo_y, hi_y = ly - bh / 2, ly + bh / 2
        exempt = (self_and_ancestors(parents, r["from"]) | self_and_ancestors(parents, r["to"]) |
                descendants(parents, r["from"]) | descendants(parents, r["to"]))
        name = f"{r['from']} → {r['to']}"
        for eid, el in by_id.items():
            if eid in exempt:
                continue
            x, y, w, h = el["_x"], el["_y"], el["_w"], el["_h"]
            if (hi_x > x + BOX_INSET and lo_x < x + w - BOX_INSET
                    and hi_y > y + BOX_INSET and lo_y < y + h - BOX_INSET):
                ov_x = min(hi_x, x + w) - max(lo_x, x)
                ov_y = min(hi_y, y + h) - max(lo_y, y)
                axis, distance = ("x", ov_x) if ov_x <= ov_y else ("y", ov_y)
                result.append((name, eid,
                    f"label area covers {ov_x:.0f}x{ov_y:.0f}px of {eid} — "
                    f"cheapest along the {axis} axis: give the label its own "
                    f"`anchor` ≥{distance:.0f}px further from {eid}, or reroute the "
                    f"relationship (notation.md §5.1, principle 4)"))
    return result


def _columns(header, rows, right=(), indent="  "):
    """Aligned text columns; `right` lists the indexes of the right-aligned
    columns (numbers are much quicker to read that way than left-aligned)."""
    all_rows = [header] + rows
    widths = [max(len(str(row[i])) for row in all_rows) for i in range(len(header))]
    def format_row(vals):
        cells = [str(v).rjust(b) if i in right else str(v).ljust(b)
                  for i, (v, b) in enumerate(zip(vals, widths))]
        return (indent + "  ".join(cells)).rstrip()
    return ([format_row(header), indent + "  ".join("-" * b for b in widths)]
            + [format_row(r) for r in rows])


# The bend diagnosis gives a fix in pixels only while one axis is at most
# NEAR_SHORTFALL px short of an overlap of more than ALIGN_MIN; further off, the two boxes are taken as
# not meant to align. Chosen by eye, not measured.
NEAR_SHORTFALL = 40
# --measure calls a label `tight` when its arrow is less than TIGHT_MARGIN px
# longer than the label area. Chosen by eye, not measured.
TIGHT_MARGIN = 20


def bend_diagnosis(by_id, r):
    """Bend diagnosis for one automatically routed relation, as a single
    sentence.

    How much overlap each axis lacks for the route to become one-dimensional,
    and what fixing that costs in pixels (§5.1 principle 2/3). Shared by
    `measure()` and the chain, which shows the same sentence as the remedy
    next to `BENT`; a manual `route` needs no diagnosis and never reaches
    this function."""
    ax, ay, aw, ah = _rect(by_id[r["from"]])
    bx, by, bw2, bh2 = _rect(by_id[r["to"]])
    ox = min(ax + aw, bx + bw2) - max(ax, bx)
    oy = min(ay + ah, by + bh2) - max(ay, by)
    parts = []
    for axis, ov in (("x", ox), ("y", oy)):
        if ov > ALIGN_MIN:
            parts.append(f"{axis} overlap {ov:.0f}px (enough)")
        elif ov > 0:
            parts.append(f"{axis} overlap {ov:.0f}px")
        else:
            parts.append(f"{axis} overlap none ({-ov:.0f}px apart)")
    best, room = ("x", ox) if ox >= oy else ("y", oy)
    shortfall = ALIGN_MIN + 1 - room    # _overlap requires *more* than ALIGN_MIN
    if ox > ALIGN_MIN and oy > ALIGN_MIN:
        advice = ("The two boxes overlap each other, so no straight line fits "
                  "between them: move them apart (OVERLAP).")
    elif 0 < shortfall <= NEAR_SHORTFALL:
        advice = (f"Closest is the {best} axis: ~{shortfall:.0f}px short. "
                f"Move one of the two {shortfall:.0f}px along {best}, or "
                f"stretch one with `size` (notation.md §5.1, principles 2/3).")
    else:
        advice = ("Neither axis comes close — these two are not aligned "
                "(notation.md §5.1, principles 2/3), or the bend is an "
                "intentional exception.")
    return " · ".join(parts) + ". " + advice


def measure(spec, ids=None):
    """Geometry report: what layout() computes, as numbers.

    Three things were not available anywhere, so placing elements (§5.1)
    meant doing the arithmetic by hand with WIDTH_PER_CHAR: the computed box
    of each element, each arrow's length compared with its own label area
    (layout principle 4), and, for a bend, exactly how much overlap is
    missing to make the route one-dimensional. The report also previews two findings that otherwise only surface in the separate
    `archimate-view.py --check-geometry`: a line that runs straight through an
    uninvolved box (often the result of following *this very* report:
    aligning one pair in 1D can route a line straight through another
    element), and a relation label that covers the text of an uninvolved
    element.

    This is a report, not a check: it never fails and never gives a verdict
    that blocks a build. The hard check for principle 4 *and* for these two
    findings lives in archimate-view.py --check-geometry, alongside the other
    geometry checks."""
    by_id, parents, rels = validate(spec)
    # what the spec itself fixes, before the 2D layout of a bare spec adds
    # `pos` and `size` to every element
    pinned = {eid: "+".join(v for v in ("pos", "size") if el.get(v)) or "—"
              for eid, el in by_id.items()}
    laid_out = _is_bare(spec)
    layout(spec)
    result = []

    # `--measure=<ids>`: only the rows that involve one of those elements. A
    # mistyped id must not silently produce an almost empty table, so an
    # unknown or empty id is a usage error. Without ids the output is
    # byte-for-byte the same as before.
    selected = None
    if ids is not None:
        ids = [i.strip() for i in ids]
        if not all(ids):
            raise UsageError("`--measure=` needs one or more element ids, "
                              "separated by commas (e.g. --measure=a,b); an id is empty.")
        unknown = [i for i in ids if i not in by_id]
        if unknown:
            raise UsageError(
                f"unknown element id {', '.join(repr(i) for i in unknown)} for "
                f"--measure. Known in this spec: {', '.join(by_id)}.")
        selected = set(ids)

    def _heading(title, k, n):
        """`title (n)` without a filter, `title (k of n)` with one."""
        return f"{title} ({n})" if selected is None else f"{title} ({k} of {n})"

    # -- elements: the computed box per element -------------------------------
    rows = []
    for eid, el in by_id.items():
        if selected is not None and eid not in selected:
            continue
        fixed = pinned[eid]
        rows.append((eid, el["type"],
                      f"{el['_x']:.0f}", f"{el['_y']:.0f}",
                      f"{el['_w']:.0f}", f"{el['_h']:.0f}",
                      f"{el['_header_h']:.1f}" if "_header_h" in el else "—",
                      parents.get(eid) or "—", fixed))
    rows.sort(key=lambda r: (float(r[2]), float(r[3])))
    result.append(_heading("elements", len(rows), len(by_id))
               + " — computed box, sorted by x then y")
    result += _columns(("id", "type", "x", "y", "w", "h", "header", "parent", "pinned"),
                     rows, right={2, 3, 4, 5, 6})

    # -- drawn relations: arrow length vs. label area (principle 4) ------------
    lines = [r for r in rels if not r["_nest"]]

    def _in_filter(r):
        return selected is None or r["from"] in selected or r["to"] in selected

    pair_of = {f"{r['from']} → {r['to']}": (r["from"], r["to"]) for r in lines}

    def _row_in_filter(name, eid):
        """A line-through-box or label-over row passes the filter if the
        crossed element, or the start or end of the relation, is selected."""
        return (selected is None or eid in selected
                or bool(selected & set(pair_of.get(name, ()))))

    rows, bends, all_bends = [], [], 0
    for r in lines:
        pts, manual = route_of(by_id, r)
        if len(pts) > 2:
            all_bends += 1
        if not _in_filter(r):
            continue
        (x1, y1), (x2, y2) = anchor_segment(pts)[0]
        length = anchor_segment(pts)[1]
        direction = "horizontal" if abs(x2 - x1) >= abs(y2 - y1) else "vertical"
        legs = len(pts) - 1
        if r.get("label"):
            bw, bh = rel_label_size(r["label"])
            # horizontal arrow: width is the limit; vertical: height
            extent = bw if direction == "horizontal" else bh
            margin = length - extent
            patch, m = f"{bw:.0f}x{bh:.0f}", f"{margin:+.0f}"
            verdict = ("LABEL ON ARROW" if margin <= 0 else "tight" if margin < TIGHT_MARGIN else "ok")
        else:
            patch, m, verdict = "—", "—", "—"
        rows.append((f"{r['from']} → {r['to']}", r["type"], legs,
                      direction + (" (manual)" if manual else ""),
                      f"{length:.0f}", patch, m, verdict))
        if legs > 1:
            bends.append((r, manual))
    if rows or selected is None:
        result.append("")
        result.append(_heading("drawn relationships", len(rows), len(lines))
                   + " — arrow vs. its own label area (notation.md §5.1, principle 4)")
        result += _columns(("from → to", "type", "legs", "direction", "arrow",
                          "label-area", "margin", "verdict"),
                         rows, right={2, 4, 6})

    # -- bend diagnosis: exactly how much overlap is missing? -----------------
    if bends:
        result.append("")
        result.append(_heading("bend diagnosis", len(bends), all_bends)
                   + " — why the route is not straight")
        for r, manual in bends:
            name = f"{r['from']} → {r['to']}"
            if manual:
                result.append(f"  {name}: manual `route` — an intentional choice, "
                           f"not an alignment problem.")
                continue
            if laid_out:
                result.append(f"  {name}: laid out by the generator, which already weighed "
                              f"this bend against the other findings. The spec is bare: "
                              f"run `--pin-layout` first, then move things.")
                continue
            result.append(f"  {name}: " + bend_diagnosis(by_id, r))

    # -- line through box: shown here, not only in the separate check ---------
    dbb = through_box_findings(spec)
    selected_dbb = [t for t in dbb if _row_in_filter(t[0], t[1])]
    if selected_dbb:
        result.append("")
        result.append(_heading("lines through boxes", len(selected_dbb), len(dbb))
                   + " — --check-geometry fails hard on these; fix them now")
        for name, eid, msg in selected_dbb:
            result.append(f"  {name}  through  {eid} — {msg}")

    # -- label over an uninvolved element: likewise shown here ---------------
    loe = label_over_element_findings(spec)
    selected_loe = [t for t in loe if _row_in_filter(t[0], t[1])]
    if selected_loe:
        result.append("")
        result.append(_heading("labels over elements", len(selected_loe), len(loe))
                   + " — --check-geometry fails hard on these; fix them now")
        for name, eid, msg in selected_loe:
            result.append(f"  {name}  →  {msg}")

    # -- line over a container header: soft, not a finding -------------------
    kk = header_crossings(spec)
    selected_kk = [t for t in kk if _row_in_filter(t[0], t[1])]
    if selected_kk:
        result.append("")
        result.append(_heading("line over container header", len(selected_kk), len(kk))
                   + " — soft: the line runs over the label text or the icon "
                   "of a container it enters or leaves")
        for name, eid in selected_kk:
            result.append(f"  {name}  over the header of  {eid}")

    return result
