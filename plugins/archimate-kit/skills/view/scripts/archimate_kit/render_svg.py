# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The SVG render of a laid-out spec."""
from xml.sax.saxutils import escape
from .notation import LAYER, RELATIONS, TYPES
from .constants import (WIDTH_PER_CHAR, ICON_SPACE, ICON_X, ICON_Y, HEADER_OFFSET, HEADER_TOP, LABEL_FONT, MARGIN, MARKER_PREFIX, MARKERS, PADDING, LINE_H, REL_LINE_H, STYLE, TEXT_COLOR, FOOTER_H, FOOTER_DEFAULT, TITLE_BASELINE, TITLE_BOLD, TITLE_FONT, TITLE_SUFFIX_FONT)
from .text import _text_width
from .icons import _icon
from .validate import validate
from .routing import _anchor, _rect, rel_label_size, route_of
from .layout import layout


# ---- render ------------------------------------------------------------------
# The title of a spec without `title`. The chain estimates the title zone
# (`ON TITLE`) from the same constant, so the two cannot drift apart.
DEFAULT_TITLE = "ArchiMate view"


def title_width(title):
    """The estimated width of the title (TITLE_FONT, bold), from WIDTH_PER_CHAR:
    `_frame()` places `title_suffix` after it, the canvas grows to fit it, and
    the chain's `ON TITLE` check uses it, so all three agree."""
    return len(title) * WIDTH_PER_CHAR * (TITLE_FONT / LABEL_FONT) * TITLE_BOLD


def title_right(spec):
    """The right edge of the title line, `title_suffix` included."""
    return (MARGIN + title_width(spec.get("title", DEFAULT_TITLE))
            + len(spec.get("title_suffix", "")) * WIDTH_PER_CHAR * (TITLE_SUFFIX_FONT / LABEL_FONT))


def junction_label_box(el):
    """`(x0, y0, x1, y1)` of the text below a junction, or None without one."""
    lines = [r for r in el.get("_text_lines", []) if r]
    if not lines:
        return None
    x, y, w, h = _rect(el)
    half_w = max(_text_width(r) for r in lines) / 2
    return (x + w / 2 - half_w, y + h + 3, x + w / 2 + half_w, y + h + 3 + len(lines) * LINE_H)


def label_box(by_id, r):
    """`(x0, y0, x1, y1)` of the opaque area under a relation label, as
    render() draws it, or None for a relation without a label or a nesting."""
    if r["_nest"] or not r.get("label"):
        return None
    lx, ly = r["anchor"] if r.get("anchor") else _anchor(route_of(by_id, r)[0])
    bw, bh = rel_label_size(r["label"])
    return (lx - bw / 2, ly - bh / 2, lx + bw / 2, ly + bh / 2)


def _frame(W, H, title, desc, title_suffix=""):
    """Fixed frame: light background, title, style and markers. No dark
    mode — every diagram draws its own light background so it looks the same
    in every theme and on every device.

    title_suffix: optional non-bold text to the right of the title, on the
    same line (e.g. a short side note such as 'draft, not yet reviewed').
    Its position is an estimate based on WIDTH_PER_CHAR, scaled to the title
    font size (TITLE_FONT, bold) — the same approach as elsewhere in this file,
    deliberately generous (see "No text measurement" in archimate-view.py)."""
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" '
        f'width="{W:.0f}" height="{H:.0f}" role="img" aria-labelledby="t d">',
        f'<title id="t">{escape(title)}</title>',
        f'<desc id="d">{escape(desc)}</desc>',
        f'<style>{STYLE}</style>',
        f'<defs>{MARKERS}</defs>',
        f'<rect x="1" y="1" width="{W-2:.0f}" height="{H-2:.0f}" rx="14" '
        f'fill="#FCFCFA" stroke="#E7E5DD"/>',
        f'<text class="ttl" x="{MARGIN}" y="{TITLE_BASELINE}">{escape(title)}</text>',
    ]
    if title_suffix:
        title_w = title_width(title)
        lines.append(f'<text class="ttl-suffix" x="{MARGIN + title_w:.0f}" y="{TITLE_BASELINE}">'
                       f'{escape(title_suffix)}</text>')
    return lines


def _footer_line(H, footer):
    if not footer:
        return ["</svg>"]
    return [f'<text class="ftr" x="{MARGIN}" y="{H-13:.0f}">{escape(footer)}</text>',
            "</svg>"]


def _draw_element(el, result):
    x, y, w, h = _rect(el)
    layer, shape, icon, _ = TYPES[el["type"]]
    fill, stroke = LAYER[layer]
    container = bool(el.get("children"))

    if shape == "point":
        # junction: a filled (and) or hollow (or) dot, with the label below
        # it instead of inside — there is no interior to write in
        r = min(w, h) / 2
        result.append(f'<circle cx="{x+w/2:.1f}" cy="{y+h/2:.1f}" r="{r:.1f}" '
                   f'fill="{TEXT_COLOR if icon == "junction_filled" else "#FCFCFA"}" '
                   f'stroke="{TEXT_COLOR}" stroke-width="1.3"/>')
        for i, line in enumerate(el["_text_lines"]):
            if not line:
                continue
            result.append(f'<text class="lbl" x="{x+w/2:.1f}" '
                       f'y="{y + h + 12 + i * LINE_H:.1f}" text-anchor="middle">'
                       f'{escape(line)}</text>')
        return

    if shape == "octagon":
        c = 9
        path_d = (f"M{x+c},{y} L{x+w-c},{y} L{x+w},{y+c} L{x+w},{y+h-c} "
               f"L{x+w-c},{y+h} L{x+c},{y+h} L{x},{y+h-c} L{x},{y+c} Z")
        result.append(f'<path d="{path_d}" fill="{fill}" stroke="{stroke}" stroke-width="1.3"/>')
    elif shape == "dashed":
        result.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="3" '
                   f'fill="{fill}" stroke="{stroke}" stroke-width="1.3" '
                   f'stroke-dasharray="6 4"/>')
    else:
        rx = {"stadium": 11, "process": 6}.get(shape, 2)
        result.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
                   f'fill="{fill}" stroke="{stroke}" stroke-width="1.3"/>')
        if shape == "header":
            result.append(f'<path d="M{x},{y+HEADER_OFFSET} L{x+w},{y+HEADER_OFFSET}" '
                       f'stroke="{stroke}" stroke-width="1"/>')

    result.append(_icon(icon, x + w - ICON_SPACE + ICON_X, y + ICON_Y, fill))

    lines = el["_text_lines"]
    css_class = "hdr" if container else "lbl"
    if container:
        baseline = y + HEADER_TOP + LINE_H * 0.78
    else:
        top = HEADER_OFFSET if shape == "header" else 0
        free_h = h - top
        baseline = y + top + (free_h - len(lines) * LINE_H) / 2 + LINE_H * 0.78
    for i, r in enumerate(lines):
        result.append(f'<text class="{css_class}" x="{x+PADDING}" y="{baseline + i*LINE_H:.1f}">'
                   f'{escape(r)}</text>')

    for k in el.get("children", []):
        _draw_element(k, result)


def render(spec):
    by_id, _, relations = validate(spec)
    roots = layout(spec)

    # canvas
    def _maxx(el):
        return max([el["_x"] + el["_w"]] + [_maxx(k) for k in el.get("children", [])])

    def _maxy(el):
        return max([el["_y"] + el["_h"]] + [_maxy(k) for k in el.get("children", [])])

    # Manual `route` waypoints and `anchor` points may lie outside every
    # element — a corridor running below the diagram is exactly what they are
    # for. So they must count toward the canvas size; otherwise the line
    # silently runs off the edge and the relation is gone.
    manual_x = [0.0]
    manual_y = [0.0]
    for r in relations:
        for px, py in list(r.get("route") or []) + ([r["anchor"]] if r.get("anchor") else []):
            manual_x.append(float(px))
            manual_y.append(float(py))

    # The title, the label areas of the relations and the text below a
    # junction are drawn too, so they count as well: without them a long
    # title or a label near the edge was cut off.
    for r in relations:
        box = label_box(by_id, r)
        if box:
            manual_x.append(box[2])
            manual_y.append(box[3])
    for el in by_id.values():
        box = junction_label_box(el) if TYPES[el["type"]][1] == "point" else None
        if box:
            manual_x.append(box[2])
            manual_y.append(box[3])
    manual_x.append(title_right(spec))

    footer = spec.get("footer", FOOTER_DEFAULT)

    W = max(spec.get("width", 0),
            max(_maxx(e) for e in roots) + MARGIN,
            max(manual_x) + MARGIN)
    H = (max(max(_maxy(e) for e in roots), max(manual_y)) + MARGIN
         + (FOOTER_H if footer else 0))

    result = _frame(W, H, spec.get("title", DEFAULT_TITLE), spec.get("desc", ""),
                 spec.get("title_suffix", ""))

    for el in roots:
        _draw_element(el, result)

    for r in relations:
        if r["_nest"]:
            continue                      # shown by the nesting
        dash, src_marker, dst_marker = RELATIONS[r["type"]]
        pts, _manual = route_of(by_id, r)
        attrs = ""
        if dash:
            attrs += f' stroke-dasharray="{dash}"'
        if src_marker:
            attrs += f' marker-start="url(#{MARKER_PREFIX}{src_marker})"'
        if dst_marker:
            attrs += f' marker-end="url(#{MARKER_PREFIX}{dst_marker})"'
        points = " ".join(f"{px:.0f},{py:.0f}" for px, py in pts)
        result.append(f'<polyline class="ln" points="{points}"{attrs}/>')
        if r.get("label"):
            lx, ly = r["anchor"] if r.get("anchor") else _anchor(pts)
            # a label may be a list of lines: that makes it narrower, which
            # helps on a horizontal arrow where width is the bottleneck
            label = r["label"]
            lines = label if isinstance(label, list) else [label]
            bw, bh = rel_label_size(label)
            result.append(f'<rect x="{lx-bw/2:.0f}" y="{ly-bh/2:.1f}" width="{bw:.0f}" '
                       f'height="{bh:.1f}" fill="#FCFCFA" opacity="0.92"/>')
            baseline = ly - bh / 2 + 3 + REL_LINE_H * 0.76
            for i, s in enumerate(lines):
                result.append(f'<text class="rel" x="{lx:.0f}" '
                           f'y="{baseline + i*REL_LINE_H:.1f}" '
                           f'text-anchor="middle">{escape(s)}</text>')

    result += _footer_line(H, footer)
    return "\n".join(result), (W, H)
