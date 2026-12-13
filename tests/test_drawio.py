#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_drawio.py — regression test for archimate-view.py --drawio.

A small neutral spec with layout (Customer, Web shop with a nested Order management, an
order database and a customer preference) checks that:
  * the XML parses, the ids are unique and the number of cells is right;
  * a nested child gets `parent` and a relative x/y, and the nesting relation
    gets no edge (nesting/no-line-when-nested);
  * a straight route (two points on the same x) becomes an edge with exit/entry
    anchors, a route with a bend becomes waypoints with orthogonalEdgeStyle;
  * without a route, anchors follow the SVG router: only when the boxes overlap
    by more than ALIGN_MIN, otherwise an orthogonal edge;
  * the type table covers every type and every layer of the generator;
  * a missing pos/size and an unknown type give a clear error.
Optional (only if `drawio` is on PATH): a render to PNG succeeds.

    python3 test_drawio.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401


from archimate_kit.exporters import drawio as D  # noqa: E402
from archimate_kit import facade as A  # noqa: E402

SPEC = {
    "title": "test — drawio",
    "elements": [
        {"id": "customer", "type": "Business_Actor", "label": "Customer",
         "pos": [20, 20], "size": [140, 60]},
        {"id": "webshop", "type": "Application_Component", "label": "Web shop",
         "pos": [20, 160], "size": [300, 160], "children": [
             {"id": "order", "type": "Application_Service", "label": "Order management",
              "pos": [40, 210], "size": [140, 60]}]},
        {"id": "db", "type": "Application_DataObject", "label": "Orders",
         "pos": [20, 400], "size": [140, 60]},
        {"id": "preference", "type": "Business_Object", "label": "Preference",
         "pos": [400, 20], "size": [140, 60]},
    ],
    "relations": [
        {"from": "webshop", "to": "order", "type": "composition"},
        {"from": "order", "to": "customer", "type": "serving", "label": "serves",
         "route": [[90, 210], [90, 80]]},
        {"from": "order", "to": "db", "type": "access", "route": [[100, 270], [100, 400]]},
        {"from": "customer", "to": "preference", "type": "association",
         "route": [[160, 50], [160, 100], [470, 100], [470, 80]]},
    ],
}

done = 0


def ensure(condition, message):
    global done
    if not condition:
        print(f"FAIL: {message}")
        sys.exit(1)
    done += 1


def error_of(spec):
    try:
        D.to_drawio(spec)
    except A.SpecError as e:
        return str(e)
    return ""


xml, ne, nr, ng = D.to_drawio(SPEC)
root = ET.fromstring(xml)
cells = {c.get("id"): c for c in root.iter("mxCell")}
ensure(len(list(root.iter("mxCell"))) == len(cells), "cell ids are unique")
ensure((ne, nr, ng) == (5, 3, 1), f"5 elements, 3 edges, 1 nesting (got {(ne, nr, ng)})")
ensure(sum(1 for c in cells.values() if c.get("vertex")) == 5, "five vertices")
ensure(sum(1 for c in cells.values() if c.get("edge")) == 3, "three edges")

child = cells["order"]
ensure(child.get("parent") == "webshop", "the child hangs from the container")
g = child.find("mxGeometry")
ensure((g.get("x"), g.get("y")) == ("20", "50"), "the child's x/y are relative to the container")
ensure(not any(c.get("source") == "webshop" and c.get("target") == "order" for c in cells.values()),
      "a nesting gets no edge (nesting/no-line-when-nested)")
ensure("appType=comp" in cells["webshop"].get("style") and "container=1" in cells["webshop"].get("style"),
      "a component is a container with the component icon")
ensure("fillColor=#99ffff" in cells["db"].get("style") and "fillColor=#ffff99" in cells["customer"].get("style"),
      "layer colors")

serving = next(c for c in cells.values() if c.get("target") == "customer")
style = serving.get("style")
ensure("exitX=" in style and "entryX=" in style and "exitY=0" in style and "entryY=1" in style,
      "a straight route gets anchors (upward)")
ensure(serving.find("mxGeometry").find("Array") is None, "a straight route has no waypoints")
ensure(serving.get("value") == "serves", "label on the edge")

bend = next(c for c in cells.values() if c.get("target") == "preference")
ensure("orthogonalEdgeStyle" in bend.get("style"), "a bent route is orthogonal")
points = bend.find("mxGeometry").find("Array").findall("mxPoint")
ensure(len(points) == 4 and points[1].get("x") == "160" and points[2].get("x") == "470",
      "a bent route keeps its waypoints")

# an element id of the form e<n> moves the edge ids along, but not the count
taken = json.loads(json.dumps(SPEC))
taken["elements"].append({"id": "e1", "type": "Business_Actor", "label": "e1", "pos": [600, 300],
                          "size": [120, 55]})
xml, ne, nr, ng = D.to_drawio(taken)
edges = [c for c in ET.fromstring(xml).iter("mxCell") if c.get("edge")]
ensure((ne, nr, ng) == (6, 3, 1) and len(edges) == 3,
       f"6 elements and 3 edges, also with an element e1 (got {(ne, nr, ng)}, {len(edges)} edges)")
ensure("e1" not in {c.get("id") for c in edges}, "no edge gets the id of an element")

# every type of the generator has a style, and every layer a color
for t in A.TYPES:
    ensure(t in D.TYPE or t in D.JUNCTION, f"type {t} is in the table")
for alias in A.ALIASES:
    ensure(A.ALIASES[alias] in A.TYPES, f"alias {alias} points to a known type")
for rel in A.RELATIONS:
    ensure(rel in D.EDGE, f"relationship {rel} has an edge style")
for t in D.TYPE:
    ensure(t in A.TYPES, f"{t} exists in the generator")

# junction and an id clash with the root cells
j = {"title": "j", "elements": [
    {"id": "1", "type": "Business_Actor", "label": "A", "pos": [0, 0], "size": [100, 50]},
    {"id": "j", "type": "Junction_Or", "label": "", "pos": [150, 20], "size": [12, 12]},
    {"id": "b", "type": "Business_Actor", "label": "B", "pos": [250, 0], "size": [100, 50]}],
    "relations": [{"from": "1", "to": "j", "type": "flow"}, {"from": "j", "to": "b", "type": "flow"}]}
x2 = ET.fromstring(D.to_drawio(j)[0])
ids = [c.get("id") for c in x2.iter("mxCell")]
ensure(len(ids) == len(set(ids)) and "el-1" in ids, "id '1' does not clash with the root cell")
ensure("ellipse" in next(c for c in x2.iter("mxCell") if c.get("id") == "j").get("style"), "a junction is an ellipse")

# without a route, draw.io follows the SVG router: anchors only when the boxes
# overlap by more than ALIGN_MIN, otherwise an orthogonal edge (the SVG's L)
def edge_without_route(dy):
    spec = {"title": "o", "elements": [
        {"id": "a", "type": "Application_Component", "label": "a", "pos": [26, 42], "size": [100, 40]},
        {"id": "b", "type": "Application_Component", "label": "b", "pos": [326, 42 + dy],
         "size": [100, 40]}],
        "relations": [{"from": "a", "to": "b", "type": "flow"}]}
    return next(c for c in ET.fromstring(D.to_drawio(spec)[0]).iter("mxCell")
                if c.get("edge")).get("style")


for dy in (30, 40 - A.ALIGN_MIN):            # 10px and exactly ALIGN_MIN of overlap
    style = edge_without_route(dy)
    ensure("orthogonalEdgeStyle" in style and "exitX" not in style,
           f"{40 - dy}px of y overlap: an orthogonal edge, as the SVG's L route (got {style})")
style = edge_without_route(40 - A.ALIGN_MIN - 1)  # one px more than ALIGN_MIN
ensure("exitX=1;" in style and "entryX=0;" in style and "orthogonalEdgeStyle" not in style,
       f"{A.ALIGN_MIN + 1}px of y overlap: an anchored straight edge (got {style})")
ensure(D.anchors({"pos": [0, 0], "size": [100, 46]}, {"pos": [200, 20], "size": [100, 46]})
       == "exitX=1;exitY=0.717;exitPerimeter=0;entryX=0;entryY=0.283;entryPerimeter=0;",
       "26px of y overlap: anchors through the middle of the overlap")

# clear errors
# a spec without a full layout is laid out on a copy, as for the SVG
bare = json.loads(json.dumps(SPEC))
del bare["elements"][0]["size"]
before = json.dumps(bare, sort_keys=True)
x3 = ET.fromstring(D.to_drawio(bare)[0])
ensure(all(c.find("mxGeometry") is not None for c in x3.iter("mxCell")
           if c.get("vertex") == "1"), "missing size: every shape gets a geometry")
ensure(json.dumps(bare, sort_keys=True) == before, "the spec itself stays unchanged")
unknown = json.loads(json.dumps(SPEC))
unknown["elements"][0]["type"] = "Business_Nonsense"
ensure("unknown element type" in error_of(unknown), "an unknown type gives a clear error")

# CLI + optional render
with tempfile.TemporaryDirectory() as tmp:
    sp, out = os.path.join(tmp, "s.json"), os.path.join(tmp, "s.drawio")
    with open(sp, "w", encoding="utf-8") as f:
        json.dump(SPEC, f)
    r = subprocess.run([sys.executable, os.path.join(HERE, "archimate-view.py"), sp, out, "--drawio"],
                       capture_output=True, text=True)
    ensure(r.returncode == 0 and os.path.exists(out), f"the CLI writes the file ({r.stderr.strip()})")
    ET.parse(out)
    # exit 2 for an error in the spec or the invocation, never a traceback
    with open(sp, "w", encoding="utf-8") as f:
        json.dump(unknown, f)
    script = os.path.join(HERE, "archimate-view.py")
    for args, start in (([sp, out], f"ERROR       {sp}: unknown element type "),
                        ([sp], "ERROR       command line: too few arguments. Usage: "),
                        ([os.path.join(tmp, "missing.json"), out], "ERROR       command line: cannot read the spec ")):
        r = subprocess.run([sys.executable, script] + args + ["--drawio"], capture_output=True,
                           text=True)
        ensure(r.returncode == 2 and r.stdout == "" and r.stderr.startswith(start),
               f"{args}: exit 2 with {start.splitlines()[0]} (got {r.returncode}: {r.stderr[:80]!r})")
    if shutil.which("drawio"):
        png = os.path.join(tmp, "s.png")
        r = subprocess.run(["drawio", "-x", "-f", "png", "-o", png, out], capture_output=True, text=True)
        ensure(os.path.exists(png) and os.path.getsize(png) > 0, "draw.io Desktop renders the file")
    else:
        print("(draw.io Desktop not found: render step skipped)")

print(f"test_drawio.py: {done} check(s) passed.")
