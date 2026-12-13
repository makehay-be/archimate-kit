# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""`archimate-view.py --drawio`: turns a spec into a draw.io file.

The spec is the JSON that `archimate-view.py` reads. If not every element carries
`pos` and `size`, the script computes the layout on a copy, as `--archi` and the SVG
do; the spec on disk stays unchanged. The result is a `.drawio` file (XML) with
ArchiMate 3.2 shapes from the draw.io library: the generic frame shape
`shape=mxgraph.archimate3.application` with `appType` (icon), `archiType`
(outline) and `fillColor` (layer).

Usage:
    python3 archimate-view.py <spec.json> <out.drawio> --drawio

Rules
-----
* Coordinates in the spec are absolute. A child (`children`) gets
  `parent=<container>` in draw.io and an x/y relative to the top-left corner of
  that container.
* The spec first goes through the validation of `archimate-view.py` (types and
  the three notation rules). A relationship that counts as a nesting there
  (`_nest`) gets NO edge: the containment replaces the line
  (nesting/no-line-when-nested), as in the SVG.
* A `route` with two points on one x or one y becomes a straight line: the edge
  gets exit/entry anchors from the geometry. Any other `route` becomes the path
  of the edge (waypoints, `orthogonalEdgeStyle`). Without a `route`, the script
  picks anchors when the boxes overlap by more than `ALIGN_MIN` px in x or y,
  the same rule as the SVG router, and otherwise lets draw.io route
  orthogonally.
* Nothing is compressed and nothing goes over a network: the output is readable
  XML.

Limitations: see `references/drawio.md`.
"""
import html
import json
from xml.sax.saxutils import quoteattr

from .. import facade as gen
from ..notation import _NOTATION
from ..messages import pluralize

PREFIX = "html=1;outlineConnect=0;whiteSpace=wrap;"
# The page reaches PAGE_MARGIN px past the outermost right and bottom edges of
# the elements; chosen by eye, not measured.
PAGE_MARGIN = 40
SHAPE = "shape=mxgraph.archimate3.application;"

# The type tables come from the shared notation data
# (archimate_kit/data/archimate-3.2.json), so every type the generator knows is
# covered: per layer the fill from draw.io's ArchiMate 3.2 palettes, per type
# the appType/archiType (archiType None = deliberately omitted, as in the
# palettes) and an own color style where the layer color does not apply, per
# junction its point style, and per relation the edge style.

# layer -> fillColor (the layer of a type comes from the same data)
LAYER = {k: layer["drawio_fill"] for k, layer in _NOTATION["layers"].items()
         if "drawio_fill" in layer}
# type -> (appType, archiType)
TYPE = {k: (t["drawio"]["app_type"], t["drawio"]["archi_type"])
        for k, t in _NOTATION["types"].items() if "app_type" in t["drawio"]}
# type -> color style that replaces the layer fill (Grouping, Location)
COLOR_STYLE = {k: t["drawio"]["color_style"] for k, t in _NOTATION["types"].items()
               if "color_style" in t["drawio"]}
# Junctions are not a box but a point (an ellipse)
JUNCTION = {k: t["drawio"]["junction_style"] for k, t in _NOTATION["types"].items()
            if "junction_style" in t["drawio"]}
EDGE = {k: r["drawio"] for k, r in _NOTATION["relations"].items()}


def cell_id(eid):
    """draw.io reserves the ids 0 and 1 for the root cells."""
    return f"el-{eid}" if str(eid) in ("0", "1") else str(eid)


def element_style(e):
    t = e["type"]
    if t in JUNCTION:
        return f"{PREFIX}ellipse;{JUNCTION[t]}verticalLabelPosition=bottom;verticalAlign=top;labelBackgroundColor=#ffffff;"
    app, arch = TYPE[t]
    color = COLOR_STYLE.get(t) or f"fillColor={LAYER[_NOTATION['types'][t]['layer']]};"
    style = f"{PREFIX}{color}{SHAPE}appType={app};" + (f"archiType={arch};" if arch else "")
    if e.get("children"):
        style += ("container=1;collapsible=0;verticalAlign=top;align=left;"
                  "spacingLeft=8;spacingTop=4;recursiveResize=0;")
    else:
        style += "spacingRight=20;"   # room for the icon at the top right
    return style


def label(e):
    text = e.get("label", "")
    lines = text if isinstance(text, list) else [text]
    return "<br>".join(html.escape(str(r), quote=False) for r in lines)


def anchors(a, b, straight=None):
    """Exit/entry anchors so the line runs straight. `straight` is
    ("x", value) or ("y", value) from a two-point route; otherwise the middle
    of the overlap between both boxes, by the router's own rule (`_overlap`:
    more than ALIGN_MIN px), so draw.io draws a straight line exactly where
    the SVG does. Return "" otherwise: draw.io then routes orthogonally, as
    the SVG draws an L route."""
    ax, ay = a["pos"]; aw, ah = a["size"]; bx, by = b["pos"]; bw, bh = b["size"]
    mx = gen._overlap(ax, ax + aw, bx, bx + bw)
    my = gen._overlap(ay, ay + ah, by, by + bh)
    if straight and straight[0] == "x":
        x, vert = straight[1], True
    elif straight and straight[0] == "y":
        y, vert = straight[1], False
    elif mx is not None and (ay + ah <= by or by + bh <= ay):
        x, vert = mx, True
    elif my is not None and (ax + aw <= bx or bx + bw <= ax):
        y, vert = my, False
    else:
        return ""
    if vert:
        below = ay + ah <= by
        return (f"exitX={(x - ax) / aw:.3f};exitY={1 if below else 0};exitPerimeter=0;"
                f"entryX={(x - bx) / bw:.3f};entryY={0 if below else 1};entryPerimeter=0;")
    right_of = ax + aw <= bx
    return (f"exitX={1 if right_of else 0};exitY={(y - ay) / ah:.3f};exitPerimeter=0;"
            f"entryX={0 if right_of else 1};entryY={(y - by) / bh:.3f};entryPerimeter=0;")


def _with_layout(spec):
    """The spec with `pos` and `size` on every element. A spec that already
    has them comes back unchanged. Otherwise the layout is computed on a copy,
    as for the SVG, and its geometry is written into a second copy, together
    with the routes that arrow spreading set: the same diagram as the SVG.
    The spec itself is never changed."""
    gen.validate(json.loads(json.dumps(spec)))          # spec errors first, unchanged
    if all("pos" in e and "size" in e for e in _walk(spec["elements"])):
        return spec
    work = json.loads(json.dumps(spec))
    gen.validate(work)
    gen.layout(work)
    geometry = {e["id"]: ([e["_x"], e["_y"]], [e["_w"], e["_h"]]) for e in _walk(work["elements"])}
    pinned = json.loads(json.dumps(spec))
    for e in _walk(pinned["elements"]):
        e["pos"], e["size"] = geometry[e["id"]]
    for r, w in zip(pinned.get("relations", []), work.get("relations", [])):
        if w.get("_autoroute") and "route" not in r:
            r["route"] = json.loads(json.dumps(w["route"]))
    return pinned


def to_drawio(spec):
    """Return (xml, element_count, edge_count, nesting_count)."""
    spec = _with_layout(spec)
    by_id, parents, relations = gen.validate(json.loads(json.dumps(spec)))
    # the script works on the validated copy: aliases are already resolved there
    tree = json.loads(json.dumps(spec))
    for e in _walk(tree["elements"]):
        e["type"] = gen.ALIASES.get(e["type"], e["type"])
    cells = []

    def emit(elements, parent):
        for e in elements:
            x, y = e["pos"]
            if parent:
                x, y = x - parent["pos"][0], y - parent["pos"][1]
            w, h = e["size"]
            cells.append(
                f'<mxCell id={quoteattr(cell_id(e["id"]))} value={quoteattr(label(e))} '
                f'style={quoteattr(element_style(e))} vertex="1" parent={quoteattr(cell_id(parent["id"]) if parent else "1")}>'
                f'<mxGeometry x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" as="geometry"/></mxCell>')
            emit(e.get("children", []), e)

    emit(tree["elements"], None)
    used = {cell_id(i) for i in by_id} | {"0", "1"}
    n = nested = edges = 0          # n: the last edge id; it skips ids already in use
    for r, source in zip(relations, spec["relations"]):
        if r["_nest"]:
            nested += 1   # the containment replaces the line
            continue
        edges += 1
        n += 1
        while f"e{n}" in used:
            n += 1
        used.add(f"e{n}")
        a, b = by_id[r["from"]], by_id[r["to"]]
        route = [list(p) for p in (r.get("route") or [])]
        style = EDGE[r["type"]]
        points = ""
        if len(route) == 2 and route[0][0] == route[1][0]:
            style += anchors(a, b, ("x", route[0][0]))
        elif len(route) == 2 and route[0][1] == route[1][1]:
            style += anchors(a, b, ("y", route[0][1]))
        elif route:
            style = "edgeStyle=orthogonalEdgeStyle;rounded=0;" + style
            points = '<Array as="points">' + "".join(
                f'<mxPoint x="{x:g}" y="{y:g}"/>' for x, y in route) + "</Array>"
        else:
            straight = anchors(a, b)
            style += straight if straight else "edgeStyle=orthogonalEdgeStyle;rounded=0;"
        style += "labelBackgroundColor=#ffffff;"
        text = r.get("label", "")
        text = "<br>".join(html.escape(str(x), quote=False) for x in (text if isinstance(text, list) else [text]))
        cells.append(
            f'<mxCell id="e{n}" value={quoteattr(text)} style={quoteattr(style)} edge="1" parent="1" '
            f'source={quoteattr(cell_id(r["from"]))} target={quoteattr(cell_id(r["to"]))}>'
            f'<mxGeometry relative="1" as="geometry">{points}</mxGeometry></mxCell>')
    width = max(e["pos"][0] + e["size"][0] for e in by_id.values()) + PAGE_MARGIN
    height = max(e["pos"][1] + e["size"][1] for e in by_id.values()) + PAGE_MARGIN
    xml = ('<mxfile host="app.diagrams.net" agent="archimate-kit">'
           '<diagram id="archimate" name="Page-1">'
           '<mxGraphModel dx="800" dy="600" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" '
           f'arrows="1" fold="1" page="1" pageScale="1" pageWidth="{width:g}" pageHeight="{height:g}" '
           'math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
           + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>\n")
    return xml, len(by_id), edges, nested


def _walk(elements):
    for e in elements:
        yield e
        yield from _walk(e.get("children", []))


def main(argv):
    if len(argv) != 2:
        raise gen.UsageError("usage: archimate-view.py spec.json out.drawio --drawio")
    spec = gen.load_spec(argv[0])
    xml, ne, nr, ng = to_drawio(spec)
    gen.write_output(argv[1], xml)
    print(f"{argv[1]}: {pluralize(ne, 'element')}, {pluralize(nr, 'edge')} "
          f"({pluralize(ng, 'relationship')} as nesting, without a line)")
    return 0
