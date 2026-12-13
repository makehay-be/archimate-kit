# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The layout: sizes and placement, and the 2D autolayout for a bare spec."""
import copy
import json
import math
import random
import re
from .notation import TYPES
from .constants import (GAP, ICON_SPACE, HEADER_BOTTOM, HEADER_OFFSET, HEADER_TOP, LEAF_PAD_Y, MARGIN, MAX_TEXT_W, MAX_WIDTH, MIN_H, MIN_W, PADDING, POINT_D, LINE_H, TITLE_H)
from .text import _text_width, _wrap
from .model import descendants, self_and_ancestors
from .validate import _nest_relations, validate
from .routing import _rect, _route, header_boxes, rel_label_size
from .messages import pluralize
from .specfile import dump_spec, spec_style, write_output


# ---- layout ------------------------------------------------------------------
def header_band(lines):
    """The height of a container's header band for its label lines: HEADER_TOP,
    LINE_H per line and HEADER_BOTTOM. The renderer, the 2D layout and the
    IN HEADER BAND check all use this band."""
    return HEADER_TOP + len(lines) * LINE_H + HEADER_BOTTOM


def _measure(el):
    """Bottom-up: compute _w/_h for every element. Containers grow to fit
    their children, leaves to fit their label."""
    shape = TYPES[el["type"]][1]
    top = HEADER_OFFSET if shape == "header" else 0
    children = el.get("children", [])

    if shape == "point":
        # a junction is a point on a relation: fixed size, label below it
        el["_text_lines"] = _wrap(el.get("label", ""), MAX_TEXT_W)
        el["_w"], el["_h"] = POINT_D, POINT_D
        if el.get("size"):
            el["_w"], el["_h"] = el["size"]
        return

    if children:
        for k in children:
            _measure(k)
        direction = el.get("layout", "column")
        gap = el.get("gap", GAP)
        # Siblings get the size of the widest (column) or tallest (row)
        # sibling. This is layout principle 5 from references/notation.md §5.1
        # ("Also align what shares *no* arrow"), applied within a container.
        # Without this equalizing, _place centers each child on its own and
        # the edges of a column come out ragged; in a corpus of 57 containers
        # that was the case for 43 column containers. It also costs nothing:
        # the container is already as wide as its widest child (see inner_w
        # below), so this only fills slack that would otherwise show as a
        # ragged edge.
        #
        # Three exceptions. A child with its own `size` is left alone — that
        # is a deliberate choice by the author, and the way out of this rule.
        # A junction is a point on a relation, not a box; never stretch it.
        # And as soon as any child has its own `pos`, this container's
        # `layout` direction is a fiction: the children form a hand-placed 2D
        # grid (§8), and `inner_w` is the width of the widest box in a grid,
        # not of a column. There, equalizing everything would break the
        # diagram: every sibling would take the width of the widest box, and
        # the diagram would grow wider for nothing.
        any_pos = any(k.get("pos") for k in children)

        def _stretchable(k):
            return (not any_pos and not k.get("size")
                    and TYPES[k["type"]][1] != "point")

        if direction == "row":
            inner_h = max(k["_h"] for k in children)
            for k in children:
                if _stretchable(k):
                    k["_h"] = inner_h
            inner_w = sum(k["_w"] for k in children) + gap * (len(children) - 1)
        else:
            inner_w = max(k["_w"] for k in children)
            for k in children:
                if _stretchable(k):
                    k["_w"] = inner_w
            inner_h = sum(k["_h"] for k in children) + gap * (len(children) - 1)
        el["_text_lines"] = _wrap(el["label"], max(MAX_TEXT_W, inner_w - ICON_SPACE))
        header_w = max(_text_width(r) for r in el["_text_lines"]) + 2 * PADDING + ICON_SPACE
        # the header band grows with a label that wraps over several lines;
        # otherwise the label would slide under the container's own children
        el["_header_h"] = header_band(el["_text_lines"])
        el["_w"] = max(MIN_W, inner_w + 2 * PADDING, header_w)
        el["_h"] = el["_header_h"] + inner_h + PADDING
        el["_inner"] = (inner_w, inner_h)
    else:
        el["_text_lines"] = _wrap(el["label"], MAX_TEXT_W)
        text_w = max(_text_width(r) for r in el["_text_lines"])
        el["_w"] = max(MIN_W, text_w + 2 * PADDING + ICON_SPACE)
        el["_h"] = max(MIN_H, top + LEAF_PAD_Y + len(el["_text_lines"]) * LINE_H + LEAF_PAD_Y)

    if el.get("size"):
        el["_w"], el["_h"] = el["size"]


def _place(el, x, y):
    """Top-down: assign absolute _x/_y."""
    if el.get("pos"):
        x, y = el["pos"]
    el["_x"], el["_y"] = x, y
    children = el.get("children", [])
    if not children:
        return
    inner_w, inner_h = el["_inner"]
    direction = el.get("layout", "column")
    gap = el.get("gap", GAP)
    # center the block of children if the container was widened by its own label
    off_x = x + PADDING + max(0, (el["_w"] - 2 * PADDING - inner_w) / 2)
    cy = y + el["_header_h"]
    cx = off_x
    for k in children:
        if direction == "row":
            _place(k, cx, cy)
            cx += k["_w"] + gap
        else:
            _place(k, off_x + max(0, (inner_w - k["_w"]) / 2), cy)
            cy += k["_h"] + gap


def layout(spec):
    # a bare, validated spec with at least one line gets a 2D layout first;
    # from then on it has pos and size on every element and never takes this
    # branch again. Without lines there is nothing to gain, so the 1D layout
    # is kept.
    rels = spec.get("relations", [])
    if (_is_bare(spec) and all("_nest" in r for r in rels)
            and not all(r["_nest"] for r in rels)):
        autolayout(spec)
    roots = spec.get("elements", [])
    for el in roots:
        _measure(el)
    direction = spec.get("layout", "row")
    gap = spec.get("gap", ROOT_GAP)
    x, y = MARGIN, TITLE_H
    for el in roots:
        _place(el, x, y)
        if direction == "row":
            x += el["_w"] + gap
        else:
            y += el["_h"] + gap
    return roots


# ---- 2D autolayout for a bare spec ---------------------------------------------
# A spec without a single layout field (the boundary `benchmarks/bench.py` uses
# to define "bare") used to get one row of roots with columns inside: valid
# but unfinished, leaving dozens of findings (the baseline that
# `benchmarks/bench.py` measures). For such a spec the generator now lays out
# a 2D diagram itself, in two steps:
#
# 1. layering: in each sibling group (the roots, or the children of one
#    container) the line relations set a direction; each sibling gets a layer
#    (longest path), the order within a layer follows the barycenter of its
#    neighbors, and each sibling shifts sideways until it lines up with its
#    predecessors — so the router draws a straight line (overlap > ALIGN_MIN).
#    An empty band across a group shrinks to what siblings and labels need
#    (compaction), and lines that arrive at the same side of a box each get
#    their own port (arrow spreading, _spread_ports).
# 2. local search: per group, vary layer, order and direction (left→right or
#    top→bottom), and keep a change whenever the geometry check counts fewer
#    findings. The check is thus the sole definition of correctness; the
#    layout has no measure of its own that could disagree with it. Greedy
#    first, then simulated annealing to escape that local minimum, then
#    greedy again. Deterministic: fixed neighbor order, a random generator
#    with a fixed seed and a fixed budget, no clock.
#
# The result is an **enrichment** of the in-memory spec: `pos` and `size` on
# every element, and a `route` on every relation that arrow spreading moves.
# The rest of the generator renders that as a finished spec. A spec that
# already has a layout field of its own never gets here, so it renders
# byte-identical to before.
# The values below are chosen by eye, not measured, unless the comment names a
# measurement or a reason.
AUTO_LAYER_GAP = 60           # minimum space between two columns (left→right)
AUTO_ROW_GAP = 40             # minimum space between two rows (top→bottom)
AUTO_LABEL_CLEARANCE = 24     # space a line's label needs beyond its own size
                              # in a gap between two layers or bands
AUTO_COMPACT = True           # collapse empty cross-bands in a group
AUTO_BEND_WEIGHT = 5000       # a bent line: weighs more than the canvas size
AUTO_HEADER_WEIGHT = 5000     # a line over a container header counts as a bend
AUTO_WIDTH_WEIGHT = 20        # cost per px of width beyond MAX_WIDTH
AUTO_SIBLING_GAP = 30         # space between two siblings in the same layer
AUTO_DUMMY = 10               # lane thickness reserved for a line that skips a layer (0 = off)
AUTO_ROUNDS = 3               # rounds of local search
AUTO_PORT_SPACING = 22        # minimum distance between two ports on one side:
                              # just above CLOSE PARALLEL's _PARALLEL_THRESHOLD,
                              # so two spread ports are not too close while the
                              # side has room (the corner can push them closer);
                              # test_twins.py guards that
PORT_CORNER = 4               # minimum distance from a port to a corner
LANE_INSET = 8                # a straight line keeps this far from the edges of
                              # the range both boxes share; at most ALIGN_MIN / 2,
                              # so every line the router draws straight has a
                              # lane (test_twins.py guards that)
AUTO_EVALS = 300              # annealing budget, in layouts: a larger budget
                              # (1000 layouts and 6 seeds) was measured as
                              # unstable and slow
AUTO_T0, AUTO_T1 = 20000, 30  # temperature: from ~four bends to ~a few px
AUTO_SEEDS = 3                # at most this many annealing rounds while a finding
                              # remains: two extra seeds, which together with a
                              # port-spreading fix took the agent specs from 11
                              # to 3 findings
AUTO_FINDING = 100000         # weight of one finding in _cost
AUTO_REROUTE_STEPS = (0.25, 0.5, 0.75)  # port positions along a side, as fractions
AUTO_REROUTE_DETOURS = (20, 40, 70)     # px beyond both boxes for a U route
AUTO_REROUTE_ROUNDS = 3       # rerouting rounds, while each still improves


ROOT_GAP = GAP * 2            # space between the roots; `gap` on the spec sets it.
                              # Twice GAP, chosen by eye, not measured
SPEC_LAYOUT_FIELDS = ("layout", "width", "gap")
ELEMENT_LAYOUT_FIELDS = ("pos", "size", "layout", "gap")
RELATION_LAYOUT_FIELDS = ("route", "anchor")


def layout_fields(spec):
    """The layout fields the spec carries anywhere, in a fixed order."""
    found = {v for v in SPEC_LAYOUT_FIELDS if v in spec}
    stack = list(spec.get("elements", []))
    while stack:
        el = stack.pop()
        found |= {v for v in ELEMENT_LAYOUT_FIELDS if v in el}
        stack.extend(el.get("children", []))
    for r in spec.get("relations", []):
        found |= {v for v in RELATION_LAYOUT_FIELDS if v in r}
    order = ("pos", "size", "layout", "gap", "width", "route", "anchor")
    return [v for v in order if v in found]


def _is_bare(spec):
    """No layout field anywhere in the spec? Same boundary as `_bare()` in benchmarks/bench.py."""
    return not layout_fields(spec)


class _AutoLayout:
    """One layout of a bare spec. `cfg` holds, per group, the direction and
    the layer and order of each sibling; for a group that is missing, the
    layering step works it out and records it in `cfg`, so the search can
    build on it."""

    def __init__(self, spec, cfg=None):
        self.spec = spec
        self.cfg = cfg if cfg is not None else {}
        self.parent_of = {}

        def loop(elements, parent):
            for el in elements:
                self.parent_of[el["id"]] = parent
                loop(el.get("children", []), el["id"])
        loop(spec["elements"], None)
        self.lines = [r for r in spec.get("relations", []) if not r.get("_nest")]
        # the natural size of every leaf, as _measure would compute it
        clone = copy.deepcopy(spec["elements"])
        for el in clone:
            _measure(el)
        self.natural = {}

        def collect(elements):
            for el in elements:
                self.natural[el["id"]] = (math.ceil(el["_w"]), math.ceil(el["_h"]))
                collect(el.get("children", []))
        collect(clone)

    def _ancestry(self, eid):
        result = []
        while eid is not None:
            result.append(eid)
            eid = self.parent_of[eid]
        return result

    @staticmethod
    def _label_size(r):
        """Width and height of the label area (rel_label_size), or (0, 0)."""
        return rel_label_size(r["label"]) if r.get("label") else (0, 0)

    def _lay_group(self, gid, children, direction):
        """Lay out a sibling group in relative coordinates:
        ({id: (dx, dy)}, (width, height))."""
        ids = [k["id"] for k in children]
        sizes = {i: self.sizes[i] for i in ids}
        # edges between siblings: a line between two descendants counts as an
        # edge between their ancestors in this group
        edges = []
        for r in self.lines:
            a = next((x for x in self._ancestry(r["from"]) if x in sizes), None)
            b = next((x for x in self._ancestry(r["to"]) if x in sizes), None)
            if a is not None and b is not None and a != b:
                edges.append((a, b, *self._label_size(r)))
        neighbors = {i: set() for i in ids}
        for a, b, *_ in edges:
            neighbors[a].add(b)
            neighbors[b].add(a)

        c = self.cfg.get(gid)
        if c is not None:
            direction = c["dir"]
            used = sorted(set(c["rank"].values()))
            rank = {i: used.index(c["rank"][i]) for i in ids}
            layers = [sorted((i for i in ids if rank[i] == l), key=lambda i: c["ord"][i])
                     for l in range(len(used))]
        else:
            rank, layers = self._layered(ids, edges, neighbors)
            self.cfg[gid] = {"dir": direction, "rank": dict(rank),
                             "ord": {i: n for layer in layers for n, i in enumerate(layer)}}

        lr = direction == "LR"
        # Sugiyama: a line that skips a layer gets a dummy node in every
        # intermediate layer, so each such layer reserves a lane for it instead
        # of placing a box there. The dummies take part in ordering, alignment
        # and stacking, then disappear.
        if AUTO_DUMMY:
            layers = [list(layer) for layer in layers]
            place = {i: (n + 0.5) / len(layer) for layer in layers for n, i in enumerate(layer)}
            for e, (a, b, *_) in enumerate(edges):
                lo, hi = sorted((rank[a], rank[b]))
                if hi - lo < 2:
                    continue
                if rank[a] > rank[b]:
                    a, b = b, a
                prev = a
                for l in range(lo + 1, hi):
                    d = ("~", e, l)
                    rank[d] = l
                    sizes[d] = (0, AUTO_DUMMY) if lr else (AUTO_DUMMY, 0)
                    target = (place[a] + place[b]) / 2
                    k = sum(1 for j in layers[l] if place.get(j, 0.5) <= target)
                    layers[l].insert(k, d)
                    place[d] = target
                    neighbors.setdefault(d, set()).add(prev)
                    neighbors[prev].add(d)
                    neighbors[prev].discard(b)
                    prev = d
                neighbors[b].discard(a)
                neighbors[b].add(prev)
                neighbors[prev].add(b)
        along = (lambda m: m[0]) if lr else (lambda m: m[1])
        across = (lambda m: m[1]) if lr else (lambda m: m[0])
        nl = len(layers)
        # Layout principle 5 (§5.1), as _measure applies it in a column or row:
        # leaves in the same layer get the size of the largest one along the
        # layer axis, so their edges line up. Containers and junctions are
        # not stretched.
        for layer in layers:
            stretchable = [i for i in layer if i in self.leaves]
            if len(stretchable) > 1:
                m = max(along(sizes[i]) for i in stretchable)
                for i in stretchable:
                    sizes[i] = (m, sizes[i][1]) if lr else (sizes[i][0], m)
                    self.sizes[i] = sizes[i]
        # the gap between two columns must fit the widest label of any line
        # crossing it
        gaps = []
        for l in range(nl - 1):
            crossing = [(lw, lh) for a, b, lw, lh in edges
                    if min(rank[a], rank[b]) <= l < max(rank[a], rank[b])]
            if lr:
                g = max([AUTO_LAYER_GAP] + [lw + AUTO_LABEL_CLEARANCE for lw, _ in crossing])
            else:
                g = max([AUTO_ROW_GAP] + [lh + AUTO_LABEL_CLEARANCE for _, lh in crossing])
            gaps.append(g)
        layer_size = [max(along(sizes[i]) for i in layer) for layer in layers]
        layer_pos = [0]
        for l in range(1, nl):
            layer_pos.append(layer_pos[-1] + layer_size[l - 1] + gaps[l - 1])

        # cross axis: stack, then move each sibling to the median of its
        # predecessors
        dw = {}
        for layer in layers:
            p = 0
            for i in layer:
                dw[i] = p
                p += across(sizes[i]) + AUTO_SIBLING_GAP
        for _ in range(2):
            for layer in layers:
                wanted = {}
                for i in layer:
                    mid = [dw[j] + across(sizes[j]) / 2 for j in neighbors[i] if rank[j] < rank[i]]
                    if not mid:
                        mid = [dw[j] + across(sizes[j]) / 2 for j in neighbors[i] if rank[j] > rank[i]]
                    wanted[i] = (sorted(mid)[len(mid) // 2] - across(sizes[i]) / 2) if mid else dw[i]
                prev = None
                for i in layer:
                    p = wanted[i]
                    if prev is not None:
                        p = max(p, dw[prev] + across(sizes[prev]) + AUTO_SIBLING_GAP)
                    dw[i] = p
                    prev = i
        # compaction: aligning with predecessors sometimes leaves an empty
        # band across the whole group. Such a band shrinks to the sibling gap,
        # or to whatever the label of a line crossing it needs.
        if AUTO_COMPACT:
            blocks = sorted((dw[i], dw[i] + across(sizes[i]), str(i), i) for i in dw)
            furthest, shift, shift_by = blocks[0][1], 0, {blocks[0][3]: 0}
            above = {blocks[0][3]}
            for lo, hi, _, i in blocks[1:]:
                if lo - furthest > AUTO_SIBLING_GAP:
                    needed = max([AUTO_SIBLING_GAP] + [
                        (lh if lr else lw) + AUTO_LABEL_CLEARANCE for a, b, lw, lh in edges
                        if (a in above) != (b in above)])
                    shift += max(0, lo - furthest - needed)
                shift_by[i] = shift
                above.add(i)
                furthest = max(furthest, hi)
            for i in dw:
                dw[i] -= shift_by[i]
        lowest = min(dw.values())
        offsets = {}
        for l, layer in enumerate(layers):
            for i in layer:
                h = layer_pos[l] + (layer_size[l] - along(sizes[i])) / 2
                d = dw[i] - lowest
                offsets[i] = (round(h), round(d)) if lr else (round(d), round(h))
        bw = max(offsets[i][0] + sizes[i][0] for i in offsets)
        bh = max(offsets[i][1] + sizes[i][1] for i in offsets)
        return {i: v for i, v in offsets.items() if i in sizes and not isinstance(i, tuple)}, (bw, bh)

    @staticmethod
    def _layered(ids, edges, neighbors):
        """Assign layers by longest path (with back edges reversed), then run
        four barycenter passes to order each layer."""
        out = {i: [] for i in ids}
        for a, b, *_ in edges:
            out[a].append(b)
        state, back_edges = {}, set()

        def dfs(u):
            state[u] = 1
            for v in out[u]:
                if state.get(v) == 1:
                    back_edges.add((u, v))
                elif v not in state:
                    dfs(v)
            state[u] = 2
        for i in ids:
            if i not in state:
                dfs(i)
        dag = [(b, a) if (a, b) in back_edges else (a, b) for a, b, *_ in edges]
        rank = {i: 0 for i in ids}
        changed = True
        while changed:
            changed = False
            for a, b in dag:
                if rank[b] < rank[a] + 1:
                    rank[b] = rank[a] + 1
                    changed = True
        layers = [[i for i in ids if rank[i] == l] for l in range(max(rank.values()) + 1)]
        for _ in range(4):
            for layer in layers[1:] + layers[:-1][::-1]:
                place = {i: n for l2 in layers for n, i in enumerate(l2)}

                def bc(i):
                    bs = [place[j] for j in neighbors[i] if rank[j] != rank[i]]
                    return sum(bs) / len(bs) if bs else place[i]
                layer.sort(key=bc)
        return rank, layers

    def _build(self, el):
        """Bottom-up: the size of el, with its children laid out in relative
        coordinates."""
        children = el.get("children", [])
        if not children or TYPES[el["type"]][1] == "point":
            self.sizes[el["id"]] = self.natural[el["id"]]
            if not children and TYPES[el["type"]][1] != "point":
                self.leaves.add(el["id"])
            return
        for k in children:
            self._build(k)
        offsets, (bw, bh) = self._lay_group(el["id"], children, "TB")
        self.offsets[el["id"]] = offsets
        # header band as _measure computes it for a container whose children
        # are laid out
        inner_w = max(self.sizes[k["id"]][0] for k in children)
        lines = _wrap(el["label"], max(MAX_TEXT_W, inner_w - ICON_SPACE))
        header_w = max(_text_width(r) for r in lines) + 2 * PADDING + ICON_SPACE
        header_h = math.ceil(header_band(lines))
        w = math.ceil(max(MIN_W, bw + 2 * PADDING, header_w))
        self.header[el["id"]] = (header_h, (w - 2 * PADDING - bw) // 2)
        self.sizes[el["id"]] = (w, header_h + bh + PADDING)

    def _set_positions(self, el, x, y):
        el["pos"] = [x, y]
        el["size"] = list(self.sizes[el["id"]])
        if el["id"] in self.offsets:
            header_h, off = self.header[el["id"]]
            for k in el["children"]:
                dx, dy = self.offsets[el["id"]][k["id"]]
                self._set_positions(k, x + PADDING + off + dx, y + header_h + dy)

    def lay_out(self):
        self.sizes, self.offsets, self.header, self.leaves = {}, {}, {}, set()
        for el in self.spec["elements"]:
            self._build(el)
        offsets, _ = self._lay_group(None, self.spec["elements"], "LR")
        for el in self.spec["elements"]:
            dx, dy = offsets[el["id"]]
            self._set_positions(el, MARGIN + dx, TITLE_H + dy)
        return self.cfg


def _spread_ports(spec):
    """Arrow spreading: when two or more lines arrive at (or leave from) the
    same side of a box, each gets its own port along that side instead of
    all of them using the midpoint. That way they do not coincide
    (CLOSE PARALLEL) and every arrowhead points at one box.

    The order along the side follows the angle to the box at the other end,
    so the spreading itself creates no crossings. A straight line stays
    straight: its lane must stay within the span both boxes share. A
    junction is not spread; that is exactly where the lines are meant to
    meet.

    Writes a `route` only for relations whose line actually moves; the rest
    stay auto-routed."""
    work = copy.deepcopy(spec)
    by_id, parents, rels = validate(work)
    layout(work)
    plan = {}            # index -> (kind, data)
    sides = {}          # (eid, side) -> [(index, end)]
    for n, r in enumerate(rels):
        if r["_nest"]:
            continue
        a, b = by_id[r["from"]], by_id[r["to"]]
        pts = _route(a, b)
        if len(pts) == 2:
            (x1, y1), (x2, y2) = pts
            if x1 == x2:
                za, zb = ("bottom", "top") if y2 > y1 else ("top", "bottom")
            else:
                za, zb = ("right", "left") if x2 > x1 else ("left", "right")
            plan[n] = ("straight", pts)
        else:
            (sx, sy), (tx, _), (_, ty) = pts
            za = "right" if sx == a["_x"] + a["_w"] else "left"
            zb = "top" if ty == b["_y"] else "bottom"
            plan[n] = ("LH", pts)
            # the mirrored L: vertical out of a first, then horizontal into b.
            # Used only if it hits fewer boxes than the router's L.
            ax, ay, aw, ah = _rect(a)
            bx, by, bw, bh = _rect(b)
            vx, vy = ax + aw / 2, by + bh / 2
            if not (bx <= vx <= bx + bw or ay <= vy <= ay + ah):
                alt = [(vx, ay + ah if vy > ay + ah else ay), (vx, vy),
                       (bx if vx < bx else bx + bw, vy)]
                exempt = (self_and_ancestors(parents, r["from"]) | self_and_ancestors(parents, r["to"])
                        | descendants(parents, r["from"]) | descendants(parents, r["to"]))
                carriers = ((self_and_ancestors(parents, r["from"]) | self_and_ancestors(parents, r["to"]))
                           - {r["from"], r["to"]})
                if (_hits(alt, by_id, exempt, carriers)
                        < _hits(pts, by_id, exempt, carriers)):
                    za = "bottom" if vy > ay + ah else "top"
                    zb = "left" if vx < bx else "right"
                    plan[n] = ("LV", alt)
        for eid, side, end in ((r["from"], za, 0), (r["to"], zb, 1)):
            if TYPES[by_id[eid]["type"]][1] != "point":
                sides.setdefault((eid, side), []).append((n, end))

    wanted = {}            # (index, end) -> coordinate along the side
    for (eid, side), ends in sides.items():
        if len(ends) < 2:
            continue
        el = by_id[eid]
        x, y, w, h = _rect(el)
        mx, my = x + w / 2, y + h / 2

        def angle(e):
            r = rels[e[0]]
            other = by_id[r["to"] if e[1] == 0 else r["from"]]
            vx = other["_x"] + other["_w"] / 2 - mx
            vy = other["_y"] + other["_h"] / 2 - my
            return {"top": math.atan2(-vy, -vx), "bottom": math.atan2(vy, -vx),
                    "left": math.atan2(-vx, -vy), "right": math.atan2(vx, -vy)}[side]
        ends = sorted(ends, key=lambda e: (angle(e), e))
        lo, length = (x, w) if side in ("top", "bottom") else (y, h)
        # evenly spaced, but at least AUTO_PORT_SPACING apart as long as the
        # side has room (PORT_CORNER from each corner): AUTO_PORT_SPACING
        n = len(ends)
        step = min(max(length / (n + 1), AUTO_PORT_SPACING), (length - 2 * PORT_CORNER) / (n - 1))
        start = lo + length / 2 - step * (n - 1) / 2
        for k, e in enumerate(ends):
            wanted[e] = round(start + k * step)

    # A port on the top side of a nested element: the line leaves (or enters)
    # its ancestors through their header band. If it runs over the label text
    # or the icon there (header_crossings), the port moves to just beside
    # them.
    for (eid, side), ends in sides.items():
        if side != "top":
            continue
        el = by_id[eid]
        # the ports already fixed on this side: a shifted port stays
        # AUTO_PORT_SPACING away from them, otherwise two lines would shift
        # to the same spot
        taken = {e: wanted.get(e, pts_[e[1] * (len(pts_) - 1)][0])
                 for e in ends for pts_ in [plan[e[0]][1]]}
        for e in ends:
            r = rels[e[0]]
            other = r["to"] if e[1] == 0 else r["from"]
            route_kind, pts = plan[e[0]]
            c = wanted.get(e, pts[e[1] * (len(pts) - 1)][0])
            slots = []
            for oid in self_and_ancestors(parents, eid) - self_and_ancestors(parents, other) - {eid}:
                slots += [(vx - 4, vx + vw + 4) for vx, _, vw, _ in header_boxes(by_id[oid])]
            if not any(lo < c < hi for lo, hi in slots):
                continue
            others = [v for f, v in taken.items() if f != e]
            candidates = [round(v + s * j * AUTO_PORT_SPACING)
                          for lo, hi in slots for v, s in ((lo, -1), (hi, 1))
                          for j in range(4)]
            candidates = [k for k in candidates
                          if el["_x"] + PORT_CORNER <= k <= el["_x"] + el["_w"] - PORT_CORNER
                          and not any(lo < k < hi for lo, hi in slots)
                          and all(abs(k - v) >= AUTO_PORT_SPACING for v in others)]
            # accept a port only if its line hits no more boxes than it does
            # now
            exempt = (self_and_ancestors(parents, r["from"]) | self_and_ancestors(parents, r["to"])
                    | descendants(parents, r["from"]) | descendants(parents, r["to"]))
            carriers = ((self_and_ancestors(parents, r["from"]) | self_and_ancestors(parents, r["to"]))
                       - {r["from"], r["to"]})
            baseline = _hits(_with_port(route_kind, pts, e[1], c), by_id, exempt, carriers)[0]
            for k in sorted(candidates, key=lambda k: (abs(k - c), k)):
                if _hits(_with_port(route_kind, pts, e[1], k), by_id, exempt, carriers)[0] <= baseline:
                    wanted[e] = taken[e] = k
                    break

    for n, (route_kind, pts) in plan.items():
        r = rels[n]
        a, b = by_id[r["from"]], by_id[r["to"]]
        if route_kind == "straight":
            (x1, y1), (x2, y2) = pts
            vert = x1 == x2
            w0, w1 = wanted.get((n, 0)), wanted.get((n, 1))
            if w0 is None and w1 is None:
                continue
            target = w0 if w1 is None else w1 if w0 is None else round((w0 + w1) / 2)
            if vert:
                lo = max(a["_x"], b["_x"]) + LANE_INSET
                hi = min(a["_x"] + a["_w"], b["_x"] + b["_w"]) - LANE_INSET
            else:
                lo = max(a["_y"], b["_y"]) + LANE_INSET
                hi = min(a["_y"] + a["_h"], b["_y"] + b["_h"]) - LANE_INSET
            if hi < lo:
                continue
            lane = min(max(target, lo), hi)
            new = [(lane, y1), (lane, y2)] if vert else [(x1, lane), (x2, lane)]
        elif route_kind == "LH":
            (sx, sy), (tx, _), (_, ty) = pts
            sy = wanted.get((n, 0), sy)
            tx = wanted.get((n, 1), tx)
            new = [(sx, sy), (tx, sy), (tx, ty)]
        else:
            (sx, sy), (_, ty), (tx, _) = pts
            sx = wanted.get((n, 0), sx)
            ty = wanted.get((n, 1), ty)
            new = [(sx, sy), (sx, ty), (tx, ty)]
        if new != pts:
            spec["relations"][n]["route"] = [[round(p[0]), round(p[1])] for p in new]


def _with_port(route_kind, pts, end, k):
    """The line with one end's port (0 = source, 1 = target) on the top side,
    at x = k."""
    pts = [tuple(p) for p in pts]
    if route_kind == "straight":
        return [(k, pts[0][1]), (k, pts[1][1])]
    if route_kind == "LH":                       # horizontal out of the source, vertical into the target
        (sx, sy), (tx, _), (_, ty) = pts
        return [(sx, sy), (k, sy), (k, ty)] if end == 1 else pts
    (sx, sy), (_, ty), (tx, _) = pts        # LV: vertical out of the source
    return [(k, sy), (k, ty), (tx, ty)] if end == 0 else pts


def _hits(pts, by_id, exempt, carriers):
    """What a route hits: (boxes outside `exempt` that it cuts through, as
    THROUGH BOX counts them; headers of `carriers` that it runs over, as
    header_crossings counts them)."""
    def crosses(x, y, w, h, margin):
        return any(max(p[0], q[0]) > x + margin and min(p[0], q[0]) < x + w - margin
                   and max(p[1], q[1]) > y + margin and min(p[1], q[1]) < y + h - margin
                   for p, q in zip(pts, pts[1:]))
    boxes = sum(1 for eid, el in by_id.items()
                if eid not in exempt and crosses(*_rect(el), 1))
    headers = sum(1 for eid in carriers
                 if any(crosses(*v, 0) for v in header_boxes(by_id[eid])))
    return boxes, headers


def _neighbors(cfg):
    """The candidate moves in the neighborhood of a layout, in a fixed
    order."""
    for gid, c in cfg.items():
        yield gid, ("direction", None)
        nl = max(c["rank"].values()) + 1
        for i in c["rank"]:
            for r in range(-1, nl + 1):
                if r != c["rank"][i]:
                    yield gid, ("layer", (i, r))
            yield gid, ("order", (i, -1.5))
            yield gid, ("order", (i, 1.5))


def _apply_move(cfg, gid, move):
    new = copy.deepcopy(cfg)
    c = new[gid]
    move_kind, arg = move
    if move_kind == "direction":
        c["dir"] = "TB" if c["dir"] == "LR" else "LR"
    elif move_kind == "layer":
        i, r = arg
        c["rank"][i] = r
        c["ord"][i] = max(c["ord"].values()) + 1
    else:
        i, d = arg
        c["ord"][i] += d
        for layer in set(c["rank"].values()):
            members = sorted((j for j in c["rank"] if c["rank"][j] == layer),
                           key=lambda j: c["ord"][j])
            for n, j in enumerate(members):
                c["ord"][j] = n
    return new


def _cost(spec):
    """Findings of the geometry check first, then bent lines (§5.1
    principle 1) and lines over a container header (header_crossings) — not
    a finding, but a soft signal — and the canvas size as tie-breaker:
    smaller wins."""
    from .checks import geometry as checker
    _, found = checker.findings(spec)
    bends = len(check_dimensions(spec))
    headers = len(header_crossings(spec))
    w = max(el["pos"][0] + el["size"][0] for el in spec["elements"])
    h = max(el["pos"][1] + el["size"][1] for el in spec["elements"])
    too_wide = max(0, w - MAX_WIDTH)
    return (sum(len(v) for v in found.values()) * AUTO_FINDING + bends * AUTO_BEND_WEIGHT
            + headers * AUTO_HEADER_WEIGHT
            + too_wide * AUTO_WIDTH_WEIGHT + w + h)


_AUTO_LAID_OUT = {}       # bare spec (as JSON) -> layout, per process


def autolayout(spec):
    """Enrich a bare, validated spec with `pos` and `size` on every element,
    and with a `route` on every relation that arrow spreading moves.

    Computed once per spec per process: `--chain` lays out the same bare spec
    again for the render, the check and the measurement-log line, and the
    search takes seconds."""
    cache_key = json.dumps(spec, sort_keys=True, ensure_ascii=False)
    if cache_key not in _AUTO_LAID_OUT:
        work = copy.deepcopy(spec)
        _lay_out_bare(work)
        _AUTO_LAID_OUT[cache_key] = work
    laid_out = _AUTO_LAID_OUT[cache_key]

    def apply(elements, source):
        for el, b in zip(elements, source):
            el["pos"], el["size"] = list(b["pos"]), list(b["size"])
            apply(el.get("children", []), b.get("children", []))
    apply(spec["elements"], laid_out["elements"])
    for r, b in zip(spec.get("relations", []), laid_out.get("relations", [])):
        if "route" in b:
            r["route"] = copy.deepcopy(b["route"])
            r["_autoroute"] = True


def _lay_out_bare(spec):
    """The 2D layout. If a finding remains, try one more layout with dummy
    nodes for lines that skip a layer (Sugiyama); the layout with the lowest
    cost wins. A diagram that is green without dummies thus stays
    byte-identical: the dummies add a few bends and some canvas area, and are
    only needed where a line would otherwise run through a box in the
    intermediate layer."""
    global AUTO_DUMMY
    old = AUTO_DUMMY
    AUTO_DUMMY = 0
    try:
        without_dummies = copy.deepcopy(spec)
        _lay_out_bare_once(without_dummies)
    finally:
        AUTO_DUMMY = old
    best = without_dummies
    if AUTO_DUMMY and _cost(copy.deepcopy(without_dummies)) >= AUTO_FINDING:
        with_dummies = copy.deepcopy(spec)
        _lay_out_bare_once(with_dummies)
        if _cost(copy.deepcopy(with_dummies)) < _cost(copy.deepcopy(without_dummies)):
            best = with_dummies
    spec.clear()
    spec.update(best)


def _lay_out_bare_once(spec):
    def trial(cfg):
        clone = copy.deepcopy(spec)
        _AutoLayout(clone, copy.deepcopy(cfg)).lay_out()
        _spread_ports(clone)
        return _cost(clone)

    clone = copy.deepcopy(spec)
    cfg = _AutoLayout(clone).lay_out()
    _spread_ports(clone)
    best = _cost(clone)
    def climb(cfg, best):
        """Greedy: try each neighbor in a fixed order; keep any improvement."""
        for _ in range(AUTO_ROUNDS):
            improved = False
            for gid in list(cfg):
                for g, move in list(_neighbors({gid: cfg[gid]})):
                    new = _apply_move(cfg, g, move)
                    k = trial(new)
                    if k < best:
                        best, cfg, improved = k, new, True
            if not improved:
                break
        return cfg, best

    cfg, best = climb(cfg, best)
    # simulated annealing from the greedy optimum: a random neighbor, accepted
    # even when it is slightly worse, so the search escapes that local
    # minimum; then greedy once more. Fixed seed and fixed budget: the same
    # spec always yields the same diagram.
    # If a finding remains after a round, run one more round with another
    # seed, starting from the best so far (at most AUTO_SEEDS): a green
    # diagram thus costs nothing extra, a hard one gets more search effort.
    for seed in range(AUTO_SEEDS if AUTO_EVALS else 0):
        if seed and best < AUTO_FINDING:
            break
        rng = random.Random(seed)
        current, current_cost = cfg, best
        for step in range(AUTO_EVALS):
            t = AUTO_T0 * (AUTO_T1 / AUTO_T0) ** (step / AUTO_EVALS)
            gid, move = rng.choice(list(_neighbors(current)))
            new = _apply_move(current, gid, move)
            k = trial(new)
            if k <= current_cost or rng.random() < math.exp((current_cost - k) / t):
                current, current_cost = new, k
                if k < best:
                    cfg, best = new, k
        cfg, best = climb(cfg, best)
    _AutoLayout(spec, cfg).lay_out()
    _spread_ports(spec)
    _reroute(spec)


def _route_candidates(a, b):
    """Alternative routes between two boxes, for rerouting: straight in
    another lane, an L (both orientations), a Z, and a U around whatever lies
    in between. Each port sits at a fixed fraction along its side."""
    ax, ay, aw, ah = _rect(a)
    bx, by, bw, bh = _rect(b)

    def along(lo, extent):
        return [lo + extent * f for f in AUTO_REROUTE_STEPS]
    result = []
    lo, hi = max(ax, bx) + LANE_INSET, min(ax + aw, bx + bw) - LANE_INSET
    if hi >= lo:
        for x in (lo + (hi - lo) * f for f in (0, .25, .5, .75, 1)):
            if by >= ay + ah:
                result.append([(x, ay + ah), (x, by)])
            elif ay >= by + bh:
                result.append([(x, ay), (x, by + bh)])
    lo, hi = max(ay, by) + LANE_INSET, min(ay + ah, by + bh) - LANE_INSET
    if hi >= lo:
        for y in (lo + (hi - lo) * f for f in (0, .25, .5, .75, 1)):
            if bx >= ax + aw:
                result.append([(ax + aw, y), (bx, y)])
            elif ax >= bx + bw:
                result.append([(ax, y), (bx + bw, y)])
    # L: horizontal out of a and vertical into b, or the other way round
    for sx in (ax, ax + aw):
        for sy in along(ay, ah):
            for tx in along(bx, bw):
                if (tx - sx) * (sx - (ax + aw / 2)) <= 0:
                    continue
                for ty in (by, by + bh):
                    if (ty - sy) * (ty - (by + bh / 2)) < 0:
                        result.append([(sx, sy), (tx, sy), (tx, ty)])
    for sy in (ay, ay + ah):
        for sx in along(ax, aw):
            for ty in along(by, bh):
                if (ty - sy) * (sy - (ay + ah / 2)) <= 0:
                    continue
                for tx in (bx, bx + bw):
                    if (tx - sx) * (tx - (bx + bw / 2)) < 0:
                        result.append([(sx, sy), (sx, ty), (tx, ty)])
    # Z: the middle leg runs between the two boxes
    if bx >= ax + aw + 20 or ax >= bx + bw + 20:
        sx, tx = (ax + aw, bx) if bx >= ax + aw else (ax, bx + bw)
        for sy in along(ay, ah):
            for ty in along(by, bh):
                for f in (.3, .5, .7):
                    m = sx + (tx - sx) * f
                    result.append([(sx, sy), (m, sy), (m, ty), (tx, ty)])
    if by >= ay + ah + 20 or ay >= by + bh + 20:
        sy, ty = (ay + ah, by) if by >= ay + ah else (ay, by + bh)
        for sx in along(ax, aw):
            for tx in along(bx, bw):
                for f in (.3, .5, .7):
                    m = sy + (ty - sy) * f
                    result.append([(sx, sy), (sx, m), (tx, m), (tx, ty)])
    # U: out of a and into b on the same side, looping beyond both boxes
    for d in AUTO_REROUTE_DETOURS:
        rx, lx = max(ax + aw, bx + bw) + d, min(ax, bx) - d
        oy, by_ = max(ay + ah, by + bh) + d, min(ay, by) - d
        for sy in along(ay, ah):
            for ty in along(by, bh):
                result.append([(ax + aw, sy), (rx, sy), (rx, ty), (bx + bw, ty)])
                result.append([(ax, sy), (lx, sy), (lx, ty), (bx, ty)])
        for sx in along(ax, aw):
            for tx in along(bx, bw):
                result.append([(sx, ay + ah), (sx, oy), (tx, oy), (tx, by + bh)])
                result.append([(sx, ay), (sx, by_), (tx, by_), (tx, by)])
    return [[[round(p[0]), round(p[1])] for p in c] for c in result]


def _reroute(spec):
    """Rerouting after the search: if a finding remains, every line it names
    gets the best route from _route_candidates, as long as _cost goes down.
    The search moves boxes; this routes a line around a box that is still in
    the way (the tail of the text bench: line-through-box and parallel lines
    on a diagram that is otherwise well laid out)."""
    from .checks import geometry as checker
    best = _cost(copy.deepcopy(spec))
    for _ in range(AUTO_REROUTE_ROUNDS):
        if best < AUTO_FINDING:
            return
        _, found = checker.findings(copy.deepcopy(spec))
        findings_text = "\n".join(x for v in found.values() for x in v)
        work = copy.deepcopy(spec)
        by_id, _, rels = validate(work)
        layout(work)
        improved = False
        for n, r in enumerate(rels):
            if r["_nest"] or not re.search(
                    r"(?<![\w-])" + re.escape(f"{r['from']} → {r['to']}") + r"(?![\w-])",
                    findings_text):
                continue
            rel = spec["relations"][n]
            kept = {k: rel[k] for k in ("route", "_autoroute") if k in rel}
            for c in _route_candidates(by_id[r["from"]], by_id[r["to"]]):
                rel["route"], rel["_autoroute"] = c, True
                k = _cost(copy.deepcopy(spec))
                if k < best:
                    best, kept, improved = k, {"route": c, "_autoroute": True}, True
            rel.pop("route", None)
            rel.pop("_autoroute", None)
            rel.update(kept)
        if not improved:
            return


def pin_layout(spec, target=None, source=None):
    """`--pin-layout`: write the 2D layout of a bare spec into the spec
    itself, as `pos` and `size` on every element, and as `route` on every
    relation that arrow spreading moved.

    Why: the 2D layout depends on the spec being bare. If the agent in the
    layout loop sets a single `pos` to fix one last finding, the spec is no
    longer bare and the whole diagram falls back to the 1D layout. Pinning
    first keeps the diagram in place; after that you only move what still
    needs moving. The pinned spec renders byte-identical to the bare one."""
    work = copy.deepcopy(spec)
    _, _, rels = validate(work)
    if not _is_bare(work):
        return [f"nothing to pin — the spec already has layout fields "
                f"({', '.join(layout_fields(work))})"]
    if all(r["_nest"] for r in rels):
        return ["nothing to pin — the spec has no lines; the generated layout stays"]
    autolayout(work)
    computed = {}

    def collect(elements):
        for el in elements:
            computed[el["id"]] = (el["pos"], el["size"])
            collect(el.get("children", []))

    def apply(elements):
        for el in elements:
            el["pos"], el["size"] = (list(v) for v in computed[el["id"]])
            apply(el.get("children", []))
    collect(work["elements"])
    apply(spec["elements"])
    routes = 0
    for r, w in zip(spec.get("relations", []), work.get("relations", [])):
        if w.get("_autoroute"):
            r["route"] = copy.deepcopy(w["route"])
            routes += 1
    style = spec_style(source)
    json_text = dump_spec(spec, style)
    if not target:
        return [json_text + style[2][:-1]]     # print() adds the "\n": CRLF stays CRLF
    write_output(target, json_text + style[2], newline="")
    return [f"{target} written — {pluralize(len(computed), 'element')} pinned with pos and "
            f"size" + (f", {pluralize(routes, 'relationship')} with route" if routes else "")]


def apply_nesting(spec, target=None, source=None):
    """`--nest`: apply the remedies of the nesting check (check A) to
    the spec itself: move an element into the `children` of its container,
    and for the capability wrapper first move the capability into the component,
    adding the `realization` relation. The same remedy as the `OPEN` line in
    the chain's report, but without the agent rewriting the spec by hand.

    Only check A: a standalone data object (check B) remains a question
    for the modeler. The spec stays bare; the generator then lays it out
    again."""
    from .checks import nesting as N

    def lookup(elements, eid):
        for el in elements:
            if el["id"] == eid:
                return el, elements
            found = lookup(el.get("children", []), eid)
            if found:
                return found
        return None

    done = []
    # first: a nesting without a relation gets the first relation the table
    # allows (in the same order as validate's message)
    pairs = {frozenset((r.get("from"), r.get("to"))) for r in spec.get("relations", [])}

    def fill(elements, parent):
        for el in elements:
            if parent is not None and frozenset((parent["id"], el["id"])) not in pairs:
                options = _nest_relations(parent["id"], el["id"], parent["type"], el["type"])
                if options:
                    src, dst, rel_type = options[0]
                    spec.setdefault("relations", []).append(
                        {"from": src, "to": dst, "type": rel_type})
                    pairs.add(frozenset((src, dst)))
                    done.append(f"{rel_type} {src} → {dst} for the nesting")
            fill(el.get("children", []), el)
    fill(spec.get("elements", []), None)
    for _ in range(len(str(spec))):          # bounded: each step nests one element deeper
        by_id, parents, rels = validate(copy.deepcopy(spec))
        remedies = []
        N.check_a(by_id, parents, rels, remedies=remedies)
        if not remedies:
            break
        steps = []
        for child, new, relation in remedies[0]:
            el, siblings = lookup(spec["elements"], child)
            old = parents.get(child)
            # a `"nest": true` towards the old parent no longer applies: that
            # relation becomes a line (rightly so, since the child is now
            # nested deeper)
            for r in spec.get("relations", []):
                if r.get("nest") and {r["from"], r["to"]} == {old, child}:
                    del r["nest"]
            siblings.remove(el)
            lookup(spec["elements"], new)[0].setdefault("children", []).append(el)
            step = f"{child} in {new}"
            if relation:
                src, dst, rel_type = relation
                spec.setdefault("relations", []).append(
                    {"from": src, "to": dst, "type": rel_type})
                step += f" (+ {rel_type} {src} → {dst})"
            steps.append(step)
        done.append(", ".join(steps))
    if not done:
        return ["nothing to nest — no open nesting case the nesting check can fix by itself"]
    validate(copy.deepcopy(spec))
    style = spec_style(source)
    json_text = dump_spec(spec, style)
    if not target:
        return [json_text + style[2][:-1]]     # print() adds the "\n": CRLF stays CRLF
    write_output(target, json_text + style[2], newline="")
    return [f"{target} written — {pluralize(len(done), 'fix', 'fixes')}: " + "; ".join(done)]


# Circular import: these names come from a module that itself imports from
# this one. They are imported only at the bottom, once everything above is
# defined; that is why archimate_kit/__init__.py loads this module before
# geometry.
from .geometry import check_dimensions, header_crossings  # noqa: E402
