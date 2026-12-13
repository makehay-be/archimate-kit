# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The library diagram with all element types and relations (--library)."""
from xml.sax.saxutils import escape
from .notation import LAYER, LAYER_NAME, LAYER_ORDER, RELATIONS, TYPES
from .constants import ICON_SPACE, MARGIN, PADDING, TITLE_H, FOOTER_H
from .text import _wrap
from .layout import _measure, _place
from .render_svg import _frame, _draw_element, _footer_line
from .constants import MARKER_PREFIX


# ---- library diagram ---------------------------------------------------------
LIB_COLUMNS = 6              # element cells side by side
LIB_CELL_W, LIB_CELL_H = 152, 46
LIB_GAP_X, LIB_GAP_Y = 10, 10
LIB_MACRO_H = 13           # macro-name line below a cell
LIB_HEADER_H = 24             # layer header
LIB_REL_COLUMNS = 3
LIB_REL_H = 30
LIB_LINE_L = 92            # length of a relation sample


def library():
    """The full notation library as one diagram, generated directly from
    `TYPES` and `RELATIONS`.

    That way it cannot drift out of sync with what the generator draws: every
    cell goes through the same `_draw_element` as in a real diagram, and every
    line through the same `MARKERS`. A new type or an updated icon shows up
    on the next run automatically — that is the point of this flag, not the
    diagram itself."""
    by_layer = {}
    for macro, (layer, *_r) in TYPES.items():
        by_layer.setdefault(layer, []).append(macro)

    W = 2 * MARGIN + LIB_COLUMNS * LIB_CELL_W + (LIB_COLUMNS - 1) * LIB_GAP_X
    row_h = LIB_CELL_H + LIB_MACRO_H + LIB_GAP_Y
    result, y = [], TITLE_H + 6

    for layer in LAYER_ORDER:
        macros = by_layer.get(layer)
        if not macros:
            continue
        fill, stroke = LAYER[layer]
        result.append(f'<rect x="{MARGIN}" y="{y}" width="13" height="13" rx="2" '
                   f'fill="{fill}" stroke="{stroke}" stroke-width="1.3"/>')
        result.append(f'<text class="hdr" x="{MARGIN+20}" y="{y+10.5}">'
                   f'{escape(LAYER_NAME[layer])} — {len(macros)} types</text>')
        y += LIB_HEADER_H
        for i, macro in enumerate(macros):
            cx = MARGIN + (i % LIB_COLUMNS) * (LIB_CELL_W + LIB_GAP_X)
            cy = y + (i // LIB_COLUMNS) * row_h
            el = {"type": macro, "label": TYPES[macro][3]}
            _measure(el)
            if TYPES[macro][1] == "point":
                el["_text_lines"] = [""]
                _place(el, cx + (LIB_CELL_W - el["_w"]) / 2,
                        cy + (LIB_CELL_H - el["_h"]) / 2)
            else:
                el["_w"], el["_h"] = LIB_CELL_W, LIB_CELL_H
                el["_text_lines"] = _wrap(el["label"],
                                      LIB_CELL_W - 2 * PADDING - ICON_SPACE)
                _place(el, cx, cy)
            _draw_element(el, result)
            result.append(f'<text class="macro" x="{cx + LIB_CELL_W / 2:.0f}" '
                       f'y="{cy + LIB_CELL_H + 10}" text-anchor="middle">'
                       f'{escape(macro)}</text>')
        y += ((len(macros) - 1) // LIB_COLUMNS + 1) * row_h + 4

    y += 6
    result.append(f'<text class="hdr" x="{MARGIN}" y="{y+10.5}">'
               f'Relationships — {len(RELATIONS)} line types; the ends carry the '
               f'meaning</text>')
    y += LIB_HEADER_H
    column_w = (W - 2 * MARGIN) // LIB_REL_COLUMNS
    for i, (name, (dash, src_marker, dst_marker)) in enumerate(RELATIONS.items()):
        lx = MARGIN + (i % LIB_REL_COLUMNS) * column_w
        ly = y + (i // LIB_REL_COLUMNS) * LIB_REL_H + 9
        attrs = f' stroke-dasharray="{dash}"' if dash else ""
        if src_marker:
            attrs += f' marker-start="url(#{MARKER_PREFIX}{src_marker})"'
        if dst_marker:
            attrs += f' marker-end="url(#{MARKER_PREFIX}{dst_marker})"'
        result.append(f'<polyline class="ln" points="{lx},{ly} '
                   f'{lx+LIB_LINE_L},{ly}"{attrs}/>')
        result.append(f'<text class="lbl" x="{lx+LIB_LINE_L+13}" y="{ly+4}">'
                   f'{escape(name)}</text>')
    y += ((len(RELATIONS) - 1) // LIB_REL_COLUMNS + 1) * LIB_REL_H

    H = y + MARGIN + FOOTER_H - 10
    title = (f"Notation library — {len(TYPES)} ArchiMate 3.2 element types "
             f"and {len(RELATIONS)} relationship types")
    desc = ("Overview of all element types that archimate-view.py knows, "
            "grouped by layer, each with its shape, layer color, stereotype icon "
            "and the Archimate-PlantUML macro name you use in a spec; below "
            f"them the {len(RELATIONS)} relationship types with their line ends.")
    footer = ("Generated with archimate-view.py --library, straight from the "
              "notation data — so this diagram cannot drift from what the "
              "generator draws.")
    return "\n".join(_frame(W, H, title, desc) + result + _footer_line(H, footer)), (W, H)
