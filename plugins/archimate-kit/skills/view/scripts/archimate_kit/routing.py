# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""Orthogonal routes between the edges of two boxes, and the geometry of a line and its label."""
from .constants import (ALIGN_MIN, HEADER_TOP, ICON_H, ICON_SPACE, ICON_W, ICON_X, ICON_Y, PADDING, LINE_H, REL_CHAR_SCALE, REL_LINE_H,
                        REL_PAD_H, REL_PAD_W)
from .text import _text_width


# ---- routing -----------------------------------------------------------------
def _rect(el):
    return el["_x"], el["_y"], el["_w"], el["_h"]


def _overlap(a1, a2, b1, b2):
    lo, hi = max(a1, b1), min(a2, b2)
    return (lo + hi) / 2 if hi - lo > ALIGN_MIN else None


def _route(a, b):
    ax, ay, aw, ah = _rect(a)
    bx, by, bw, bh = _rect(b)
    mx = _overlap(ax, ax + aw, bx, bx + bw)
    if mx is not None:
        if by >= ay + ah:
            return [(mx, ay + ah), (mx, by)]
        if ay >= by + bh:
            return [(mx, ay), (mx, by + bh)]
    my = _overlap(ay, ay + ah, by, by + bh)
    if my is not None:
        if bx >= ax + aw:
            return [(ax + aw, my), (bx, my)]
        if ax >= bx + bw:
            return [(ax, my), (bx + bw, my)]
    # L-shape: horizontal out of a, vertical into b
    sx = ax + aw if bx + bw / 2 > ax + aw / 2 else ax
    sy = ay + ah / 2
    tx = bx + bw / 2
    ty = by + bh if sy > by + bh else by
    return [(sx, sy), (tx, sy), (tx, ty)]


def _edge_point(px, py, rect):
    """Point on the edge of `rect` (x, y, w, h) nearest to (px, py).

    For a point outside the box, clamping x and y independently already
    yields the nearest edge point. For a point inside it (the usual case
    with a typo in a manual `route`), clamping returns the point unchanged,
    so it is pushed out to the nearest of the four sides instead."""
    x, y, w, h = rect
    cx, cy = min(max(px, x), x + w), min(max(py, y), y + h)
    if x < px < x + w and y < py < y + h:
        side = min(("left", px - x), ("right", (x + w) - px),
                    ("top", py - y), ("bottom", (y + h) - py), key=lambda t: t[1])[0]
        if side == "left":
            return x, py
        if side == "right":
            return x + w, py
        return (px, y) if side == "top" else (px, y + h)
    return cx, cy


def _anchor(pts):
    """Midpoint of the longest segment."""
    best, blen = None, -1
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        d = abs(x2 - x1) + abs(y2 - y1)
        if d > blen:
            blen, best = d, ((x1 + x2) / 2, (y1 + y2) / 2)
    return best


# ---- geometry report ---------------------------------------------------------
def rel_label_size(label):
    """Size of the opaque area under a relation label.

    render() draws the area with this same function, so a measurement matches
    what is drawn rather than an approximation of it."""
    lines = label if isinstance(label, list) else [label]
    return (max(_text_width(s) for s in lines) * REL_CHAR_SCALE + REL_PAD_W,
            len(lines) * REL_LINE_H + REL_PAD_H)


def anchor_segment(pts):
    """The longest segment of a route, plus its length.

    That is where _anchor() places the label, so layout principle 4 must be
    measured against that segment, not against the whole polyline."""
    best, blen = None, -1.0
    for p, q in zip(pts, pts[1:]):
        d = abs(q[0] - p[0]) + abs(q[1] - p[1])
        if d > blen:
            blen, best = d, (p, q)
    return best, blen


def route_of(by_id, r):
    """The effective route of a relation: manual or computed.

    Returns (points, manual); the flag distinguishes a deliberate `route`
    override from a bend that results from the placement.

    The first and last points of a manual `route` are snapped to the edge of
    the source and target element respectively, using the same edge logic
    as _route() above. The waypoints in between (the real reason to use
    `route`) are left as they are. Without the snap, a misjudged margin
    draws an arrow that starts or ends in mid-air, detached from its box.
    None of the existing checks caught that; only looking at the rendered
    diagram did."""
    if r.get("route"):
        pts = [tuple(p) for p in r["route"]]
        pts[0] = _edge_point(pts[0][0], pts[0][1], _rect(by_id[r["from"]]))
        pts[-1] = _edge_point(pts[-1][0], pts[-1][1], _rect(by_id[r["to"]]))
        return pts, not r.get("_autoroute")      # arrow spreading: not the author's choice
    return _route(by_id[r["from"]], by_id[r["to"]]), False


def segment_axis(a, b):
    """('horizontal', fixed y) or ('vertical', fixed x) for a segment."""
    if abs(b[0] - a[0]) >= abs(b[1] - a[1]):
        return "horizontal", (a[1] + b[1]) / 2
    return "vertical", (a[0] + b[0]) / 2


# A THROUGH BOX fix moves the box until the lane lies LANE_CLEARANCE px
# outside it. Any value of 0 or more clears the BOX_INSET test, so the two are
# not coupled. Chosen by eye, not measured.
LANE_CLEARANCE = 1


def clearance(a, b, eid, el):
    """How many px must this box move to clear this segment's lane?

    Pure arithmetic, which is exactly why it belongs here: without this
    number, whoever reads the message has to measure two boxes and work out
    the difference by hand, on every pass and for every finding. Choosing
    the direction is still a judgment call (which box is free to move?);
    the distance is not."""
    direction, lane = segment_axis(a, b)
    if direction == "horizontal":
        axis, lo, extent, dir_past, dir_back = "y", el["_y"], el["_h"], "down", "up"
    else:
        axis, lo, extent = "x", el["_x"], el["_w"]
        dir_past, dir_back = "right", "left"
    move_past = (lane + LANE_CLEARANCE) - lo             # move the box past the lane
    move_back = (lo + extent) - (lane - LANE_CLEARANCE)  # move the box back, short of the lane
    smallest, side = (move_past, dir_past) if move_past <= move_back else (move_back, dir_back)
    return (f"{direction} lane at {axis}={lane:.0f}; {eid} spans "
            f"{lo:.0f}–{lo + extent:.0f} → {smallest:.0f}px {side}")


# The hit boxes of header_boxes reach HIT_PAD px past the drawn text and icon on
# every side, and the label box sits HIT_LIFT px higher. Both chosen by eye, not
# measured. The offsets are grouped so the sums match the old literals bit for bit.
HIT_PAD = 2
HIT_LIFT = 1


def header_boxes(el):
    """The label text and the icon in a container's header, as (x, y, w, h)."""
    x, y, w = el["_x"], el["_y"], el["_w"]
    lines = el["_text_lines"]
    return ((x + PADDING - HIT_PAD, y + (HEADER_TOP - HIT_PAD - HIT_LIFT),
             max(_text_width(s) for s in lines) + 2 * HIT_PAD,
             len(lines) * LINE_H + 2 * HIT_PAD),
            (x + w - ICON_SPACE + (ICON_X - HIT_PAD), y + (ICON_Y - HIT_PAD),
             ICON_W + 2 * HIT_PAD, ICON_H + 2 * HIT_PAD))
