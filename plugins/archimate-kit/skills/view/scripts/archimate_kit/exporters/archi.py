# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""archimate-view.py --archi — translates an archimate-kit spec into
Archi's own native .archimate file format (NOT the ArchiMate Open Exchange
Format — that is a different target, with its own export path that is yet
to be written).

Why
---
Archi Online (https://archi-online.com, a browser-based ArchiMate modeler)
and the Archi desktop app expect this format via "Open .archimate file…".
Unlike Open Exchange XML (where a tool such as archimate-renderer detects
containment purely geometrically), Archi's own format models nesting as
real XML structure — nested elements as <child> inside <child> — and it
supports explicit <bendpoint> coordinates for bent relations.

Layout and routing do NOT come from a reimplementation of our own — this
module takes `validate()`/`layout()`/`route_of()` from the generator itself,
through the package's `facade` (as `A.<name>`), just like the geometry check.
This module used to
contain its own simplified `resolve()` reimplementation of the layout — it
lacked, among other things, text-wrap-based sizing and the equalization of
"stretchable" siblings from `_measure()`, so it could compute a different
absolute position than the SVG render itself for the same spec. By
reusing the real, mutated element dicts (with their `_x`/`_y`/`_w`/`_h`) and
the real `route_of()`, this script by definition draws exactly what
the SVG render itself would draw — no second, possibly diverging
layout/routing engine to keep in sync.

Usage
-----
    python3 archimate-view.py <spec.json> <output.archimate> --archi
    # then: archi-online.com -> "Open .archimate file…" -> output.archimate

    python3 archimate-view.py <spec.json> <output.archimate> --archi --link
    # also prints an archi-online.com/?mode=viewer#m=... link to stdout
    # that carries the FULL document itself — share without a file or
    # upload, see to_share_link().

`A.validate()` reads the house rules (`.archimate-kit/house-rules.md`, with
the project rows) from the folder of the spec upward, and only then from the
working directory. An earlier version searched from the working directory
alone, so a valid spec failed on nesting/needs-allowed-relation when the
script ran from another folder.

Verified by opening generated exports by hand in Archi Online
(archi-online.com, "Open .archimate file…"): nesting, labels and routing
render as expected.

connectionRouterType on the view element is "0" (manual) — Archi Online's
built-in Manhattan auto-router is not reused. Our own route avoidance
(`route_of()`) is written out here as explicit <bendpoint> elements
(GEF-style offsets relative to the source/target center, see
toRelativeBendpoint() in archi-online's own src/canvas/geometry.ts), so
Archi Online draws exactly the same bends as our own SVG.

Known residual error: Archi's anchor function for connections (rectAnchor,
a radial center→toward projection) falls back to the box *center* as soon
as the given anchor point lies exactly on the edge — and a <bendpoint>
can only store integer coordinates. `_nudge_outward()` below therefore
pushes every edge/anchor point slightly outward along the same ray from the
box center, which reduces the error to a structural, negligible residual
deviation (≤ ~1px, measured on an element with a width/height ratio of
~9:1, measured while developing this export).

TYPE_MAP covers every element type in A.TYPES (every ArchiMate 3.x layer) —
proven by translating a spec with every type from the notation library
(the same content as references/notation-library.svg) to .archimate with
this script: each type yields its own Archi class, and none falls back to
the "Grouping" default. The layer/folder assignment (LAYER_FOLDER) follows
automatically from A.TYPES; the exact Archi class name is a column of the
notation data (archimate_kit/data/archimate-3.2.json, field `archi`),
because it does not follow a fixed pattern from our own type name (e.g.
"Technology_SystemSoftware" → "SystemSoftware", but "Business_Actor" →
"BusinessActor" — the layer prefix is not dropped consistently). Junction is
a SINGLE class in Archi; the OR variant gets a type="or" attribute instead
of its own xsi:type (JUNCTION_EXTRA_ATTR).

Requires only the Python standard library.
"""
import base64
import zlib
from xml.sax.saxutils import escape

from .. import facade as A


def _attr(value):
    """Text as the value of an XML attribute between double quotes: `&`, `<`,
    `>` and `"` escaped. An id or label with one of them would otherwise make
    the file invalid XML."""
    return escape(str(value), {'"': "&quot;"})

# The Archi class per type comes from the shared notation data
# (archimate_kit/data/archimate-3.2.json, field `archi`) and covers every
# type — every ArchiMate 3.x layer in full, plus Grouping/Location/Junction
# from "Other". The Archi class name does not follow a fixed pattern from our own type name (e.g.
# "Business_Object" → "BusinessObject", but "Business_Contract" → "Contract"
# without a layer prefix, and "Application_DataObject" → "DataObject"
# without one too) — verified against com.archimatetool.model (Archi's own
# model classes), not guessed.
TYPE_MAP = {k: t["archi"]["class"] for k, t in A._NOTATION["types"].items()}

# Extra XML attributes per type, besides xsi:type — only Junction (Or) needs
# one (field `archi.xml_attr` in the notation data).
JUNCTION_EXTRA_ATTR = {k: t["archi"]["xml_attr"] for k, t in A._NOTATION["types"].items()
                       if "xml_attr" in t["archi"]}

# relation -> Archi class; association has none (`null`) and falls back to
# AssociationRelationship where it is used.
REL_TYPE_MAP = {k: r["archi"] for k, r in A._NOTATION["relations"].items() if r["archi"]}

# archimate-view.py's TYPES[type] = (layer, shape, icon, display name) — only
# the first three layers get their own Archi folder; the rest (motivation,
# strategy, implementation, …) falls back to "Other", just as Archi itself
# provides a generic folder for whatever does not fit in the core layers.
LAYER_FOLDER = {
    "business": "business",
    "application": "application",
    "technology": "technology",
    "physical": "technology",
}

FOLDER_META = {
    "business": ("Business", "id-folder-business"),
    "application": ("Application", "id-folder-application"),
    "technology": ("Technology &amp; Physical", "id-folder-technology"),
    "other": ("Other", "id-folder-other"),
}


# How far the first and last route points move outward, along the ray from
# the box center, so Archi does not snap them to the center. The direction is
# measured (see below); the distance is chosen by eye, not measured.
NUDGE = 4


def _nudge_outward(pt, rect, dist=NUDGE):
    """Push `pt` (which lies exactly on the edge of `rect`) `dist` pixels
    outward, ALONG THE SAME RAY from the box center — see the module
    docstring §Known residual error.

    Why the center ray and not the edge normal: Archi Online does NOT use
    our first/last <bendpoint> directly as the line end. It computes a
    separate anchor point itself via `rectAnchor(bounds, mids[0])` — a radial
    projection from the box CENTER through that bendpoint
    (src/canvas/geometry.ts, resolve() function, lines 142-148 and 223-237).
    Points on the same center→edge-point ray reproject through that function
    back to exactly the same edge point (scale-invariant along the ray), so
    this is the only nudge direction that matches Archi's own anchor
    mechanism. An edge-normal nudge (tried earlier) did keep our own
    bendpoints collinear, but for wide, short boxes (e.g. 787x89) it deviated
    strongly from the center ray — Archi then recomputed an anchor point up
    to 23px away from the intended edge point, a visible bend right next to
    the box."""
    rx, ry, rw, rh = rect
    cx, cy = rx + rw / 2, ry + rh / 2
    dx, dy = pt[0] - cx, pt[1] - cy
    length = (dx * dx + dy * dy) ** 0.5
    if length == 0:
        return pt
    return (pt[0] + dx / length * dist, pt[1] + dy / length * dist)


def bendpoints_xml(by_id, r, indent):
    """<bendpoint> lines for the full route of a relation (including the
    edge/anchor points themselves, not just the bends in between — see the
    module docstring §Known residual error for why that is needed)."""
    pts, _manual = A.route_of(by_id, r)
    if len(pts) < 2:
        return []
    src, tgt = by_id[r["from"]], by_id[r["to"]]
    scx, scy = src["_x"] + src["_w"] / 2, src["_y"] + src["_h"] / 2
    tcx, tcy = tgt["_x"] + tgt["_w"] / 2, tgt["_y"] + tgt["_h"] / 2
    pts = list(pts)
    pts[0] = _nudge_outward(pts[0], A._rect(src))
    pts[-1] = _nudge_outward(pts[-1], A._rect(tgt))
    pad = " " * indent
    return [
        f'{pad}<bendpoint startX="{round(px - scx)}" startY="{round(py - scy)}" '
        f'endX="{round(px - tcx)}" endY="{round(py - tcy)}"/>'
        for px, py in pts
    ]


def archi_type_for(el_type):
    return TYPE_MAP.get(el_type, "Grouping")


def folder_for(el_type):
    layer = A.TYPES.get(el_type, (None,))[0]
    return LAYER_FOLDER.get(layer, "other")


def render_view_child(el, relations_by_source, by_id, indent=8, parent_x=0, parent_y=0):
    # Archi's native .archimate format gives a nested <child> coordinates
    # RELATIVE to the parent <child>'s own bounds, not absolute within the
    # view — confirmed in a real Archi test file.
    rel_x = el["_x"] - parent_x
    rel_y = el["_y"] - parent_y
    children = el.get("children", [])
    pad = " " * indent
    # textPosition="0" (TOP) for elements with children of their own —
    # otherwise Archi renders the label at CENTRE (the default), where it
    # overlaps the nested elements. ITextPosition: TOP=0, CENTRE=1, BOTTOM=2
    # (archimatetool/archi, com.archimatetool.model/ITextPosition.java).
    text_position_attr = ' textPosition="0"' if children else ""
    lines = [f'{pad}<child xsi:type="archimate:DiagramObject" id="view-{_attr(el["id"])}" archimateElement="{_attr(el["id"])}"{text_position_attr}>']
    lines.append(f'{pad}  <bounds x="{round(rel_x)}" y="{round(rel_y)}" width="{round(el["_w"])}" height="{round(el["_h"])}"/>')
    for rel_id, target_id, r in relations_by_source.get(el["id"], []):
        conn_id = f"conn-{rel_id}"
        source, target = _attr(f"view-{el['id']}"), _attr(f"view-{target_id}")
        bend_lines = bendpoints_xml(by_id, r, indent + 4)
        if bend_lines:
            lines.append(
                f'{pad}  <sourceConnection xsi:type="archimate:Connection" id="{conn_id}" '
                f'source="{source}" target="{target}" archimateRelationship="{rel_id}">'
            )
            lines.extend(bend_lines)
            lines.append(f'{pad}  </sourceConnection>')
        else:
            lines.append(
                f'{pad}  <sourceConnection xsi:type="archimate:Connection" id="{conn_id}" '
                f'source="{source}" target="{target}" archimateRelationship="{rel_id}"/>'
            )
    for c in children:
        lines.append(render_view_child(c, relations_by_source, by_id, indent + 2, el["_x"], el["_y"]))
    lines.append(f'{pad}</child>')
    return "\n".join(lines)


def to_archi_native_xml(spec):
    by_id, parents, relations = A.validate(spec)
    A.layout(spec)

    by_folder = {}
    for eid, el in by_id.items():
        by_folder.setdefault(folder_for(el["type"]), []).append(el)

    elements_xml_by_folder = {}
    for folder, items in by_folder.items():
        lines = [
            f'    <element xsi:type="archimate:{archi_type_for(el["type"])}"'
            f'{JUNCTION_EXTRA_ATTR.get(el["type"], "")} '
            f'name="{_attr(el.get("label", ""))}" id="{_attr(el["id"])}"/>'
            for el in items
        ]
        elements_xml_by_folder[folder] = "\n".join(lines)

    relations_xml = []
    relations_by_source = {}
    for i, rel in enumerate(relations):
        rel_id = f"rel-{i}"
        archi_type = REL_TYPE_MAP.get(rel["type"], "AssociationRelationship")
        rel_label = rel.get("label", "")
        # label may be str or list[str] (multi-line, see the label
        # handling in archimate_kit/render_svg.py). A literal \n in an XML attribute value is normalized to
        # a space during parsing (attribute-value normalization) — &#10;
        # (a character reference) does survive it as a real newline, so we
        # use that instead of "\n".join().
        rel_label_lines = rel_label if isinstance(rel_label, list) else [rel_label]
        rel_label_txt = "&#10;".join(_attr(l) for l in rel_label_lines if l)
        name_attr = f' name="{rel_label_txt}"' if rel_label_txt else ""
        relations_xml.append(
            f'    <element xsi:type="archimate:{archi_type}"{name_attr} id="{rel_id}" source="{_attr(rel["from"])}" target="{_attr(rel["to"])}"/>'
        )
        # nest:true relations (rel["_nest"]) get no sourceConnection in the
        # view — the containment is already visible through real XML nesting
        # (<child> in <child>), just as Archi itself stores it.
        if not rel["_nest"]:
            relations_by_source.setdefault(rel["from"], []).append((rel_id, rel["to"], rel))

    view_children = [
        render_view_child(el, relations_by_source, by_id)
        for el in spec.get("elements", [])
    ]

    folder_blocks = []
    for folder_key in ("business", "application", "technology", "other"):
        name, fid = FOLDER_META[folder_key]
        content = elements_xml_by_folder.get(folder_key, "")
        folder_blocks.append(f'  <folder name="{name}" id="{fid}" type="{folder_key}">\n{content}\n  </folder>' if content else f'  <folder name="{name}" id="{fid}" type="{folder_key}"/>')

    return f'''<?xml version="1.0" encoding="UTF-8"?>
<archimate:model xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:archimate="http://www.archimatetool.com/archimate" name="{_attr(spec.get("title", "Model"))}" id="model-root" version="5.0.0">
{chr(10).join(folder_blocks)}
  <folder name="Relations" id="id-folder-relations" type="relations">
{chr(10).join(relations_xml)}
  </folder>
  <folder name="Views" id="id-folder-views" type="diagrams">
    <element xsi:type="archimate:ArchimateDiagramModel" name="{_attr(spec.get("title", "Model"))}" id="view-root" connectionRouterType="0">
{chr(10).join(view_children)}
    </element>
  </folder>
</archimate:model>
'''


def to_share_link(xml, base_href="https://archi-online.com/", view_id="view-root"):
    """Build an archi-online.com viewer link that carries the FULL .archimate
    document itself — no upload, no server, no file needed to share it.
    Replicates `encodeModelToInlineShare()`/`shareFragment()` from
    archi-online's own src/persistence/share.ts: raw DEFLATE (NO zlib or
    gzip header — fflate's `deflateSync`, verified via a round trip with the
    real fflate `Inflate` in Node, not just our own decoder) + base64url, in
    the `#m=` fragment. `view=` is only a hint for which view opens
    initially — for this export always "view-root" (the single fixed view id
    that to_archi_native_xml() writes out).

    Above `INLINE_SHARE_THRESHOLD` (8KB compressed, the same limit the app
    uses), archi-online.com falls back to a gist link (`#gist=`) — this
    function does not handle that path and always returns the inline form;
    for a large model the URL simply gets long (no hard upper limit here)."""
    co = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
    raw = co.compress(xml.encode("utf-8")) + co.flush()
    payload = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    return f"{base_href}?mode=viewer#m={payload}&view={view_id}"


def main(paths, link=False):
    """`paths` are the two paths the command line gave (spec, target); `link`
    also prints the archi-online.com viewer link."""
    if len(paths) != 2:
        raise A.UsageError("usage: archimate-view.py spec.json out.archimate --archi [--link]")
    in_path, out_path = paths
    spec = A.load_spec(in_path)
    xml = to_archi_native_xml(spec)
    A.write_output(out_path, xml)
    print(f"OK {out_path}")
    if link:
        print(to_share_link(xml))
    return 0
