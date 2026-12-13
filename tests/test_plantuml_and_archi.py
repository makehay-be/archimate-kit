#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_plantuml_and_archi.py — the outputs other than SVG: PlantUML and the Archi export.

Why this exists:

* The PlantUML output promises that every macro name exists in
  Archimate-PlantUML. That cannot be tested without Java and plantuml.jar,
  and those do not belong in a stdlib-only skill. So this test compares every
  element macro (TYPES and ALIASES) and every relation macro (`Rel_<Type>`)
  with a fixed list, taken from Archimate-PlantUML 3.2.1
  (dist/plantuml-stdlib/stdlib/archimate/Archimate.puml). A new type that is
  not in there fails here instead of silently in a PlantUML render.
* The Archi-native export (`archimate-view.py --archi`) had no test at
  all. This test does a round trip: valid XML, as many elements and relations
  as the spec, and a `--link` that decodes back to the same document.

    python3 test_plantuml_and_archi.py

Exit 0 = both outputs keep their promise.
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401
EXAMPLES = os.path.join(SKILL, "references", "examples")


from archimate_kit import facade as A  # noqa: E402

# Element macros of Archimate-PlantUML 3.2.1, without the layout and frame
# macros.
PLANTUML_ELEMENTS = set("""
Strategy_Resource Strategy_Capability Strategy_CourseOfAction Strategy_ValueStream
Business_Actor Business_Role Business_Collaboration Business_Interface Business_Process
Business_Function Business_Interaction Business_Event Business_Service Business_Object
Business_Contract Business_Representation Business_Product Business_Location
Application_Component Application_Collaboration Application_Interface Application_Function
Application_Interaction Application_Process Application_Event Application_Service
Application_DataObject
Technology_Node Technology_Device Technology_SystemSoftware Technology_Collaboration
Technology_Interface Technology_Path Technology_CommunicationNetwork Technology_Function
Technology_Process Technology_Interaction Technology_Event Technology_Service
Technology_Artifact
Physical_Equipment Physical_Facility Physical_DistributionNetwork Physical_Material
Motivation_Stakeholder Motivation_Driver Motivation_Assessment Motivation_Goal
Motivation_Outcome Motivation_Principle Motivation_Requirement Motivation_Constraint
Motivation_Meaning Motivation_Value
Implementation_WorkPackage Implementation_Deliverable Implementation_Event
Implementation_Plateau Implementation_Gap
Grouping Other_Grouping Other_Location Junction_And Junction_Or
""".split())

# Relation macros without a direction variant (_Up, _Down, …) or access
# flavor (_r, _w, _rw).
PLANTUML_RELATIONS = set("""
Rel_Access Rel_Aggregation Rel_Assignment Rel_Association Rel_Composition Rel_Flow
Rel_Influence Rel_Realization Rel_Serving Rel_Specialization Rel_Triggering
""".split())

SPECS = ["generator-chain", "workflow", "order-process"]


def _spec(name):
    with open(os.path.join(EXAMPLES, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def test_every_type_is_a_plantuml_macro():
    unknown = sorted(t for t in list(A.TYPES) + list(A.ALIASES) if t not in PLANTUML_ELEMENTS)
    assert not unknown, f"types without a macro in Archimate-PlantUML: {unknown}"


def test_every_relation_is_a_plantuml_macro():
    # plantuml() builds the macro name as "Rel_" + type.capitalize()
    unknown = sorted(r for r in A.RELATIONS if "Rel_" + r.capitalize() not in PLANTUML_RELATIONS)
    assert not unknown, f"relations without a macro in Archimate-PlantUML: {unknown}"


def test_plantuml_block_uses_only_known_macros():
    for name in SPECS:
        block = A.plantuml(_spec(name))
        for line in block.splitlines():
            head = line.split("(")[0]
            if "(" in line and head.replace("_", "").isalnum():
                assert head in PLANTUML_ELEMENTS | PLANTUML_RELATIONS, f"{name}: {head}"


def _archi(name, *extra):
    with tempfile.TemporaryDirectory() as t:
        out = os.path.join(t, name + ".archimate")
        r = subprocess.run([sys.executable, os.path.join(HERE, "archimate-view.py"),
                            os.path.join(EXAMPLES, name + ".json"), out, "--archi", *extra],
                           capture_output=True, text=True,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        assert r.returncode == 0, r.stderr
        with open(out, encoding="utf-8") as f:
            return f.read(), r.stdout


def test_archi_export_escapes_quotes_and_ampersands():
    spec = {"title": 'Say "hi" & <go>', "elements": [
        {"id": "a&b", "type": "Application_Component", "label": 'The "A"'},
        {"id": "c", "type": "Application_Service", "label": "C"}],
        "relations": [{"from": "a&b", "to": "c", "type": "serving", "label": 'x"y'}]}
    with tempfile.TemporaryDirectory() as t:
        spec_path, out = os.path.join(t, "s.json"), os.path.join(t, "s.archimate")
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        r = subprocess.run([sys.executable, os.path.join(HERE, "archimate-view.py"), spec_path,
                            out, "--archi"], capture_output=True, text=True,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        assert r.returncode == 0, r.stderr
        root = ET.parse(out).getroot()           # used to be invalid XML, with exit 0
    assert root.get("name") == 'Say "hi" & <go>'
    names = {e.get("id"): e.get("name") for e in root.iter("element")}
    assert names["a&b"] == 'The "A"' and names["rel-0"] == 'x"y', names
    rel = next(e for e in root.iter("element") if e.get("id") == "rel-0")
    assert (rel.get("source"), rel.get("target")) == ("a&b", "c")
    conn = next(root.iter("sourceConnection"))
    assert (conn.get("source"), conn.get("target")) == ("view-a&b", "view-c")


def test_plantuml_aliases_stay_unique():
    spec = {"title": "t", "elements": [
        {"id": "a-b", "type": "Application_Component", "label": "A"},
        {"id": "a_b", "type": "Application_Service", "label": "B"},
        {"id": "a.b", "type": "Application_Service", "label": "C"},
        {"id": "a_b_2", "type": "Application_Service", "label": "D"}],
        "relations": [{"from": "a-b", "to": "a_b", "type": "serving"},
                      {"from": "a-b", "to": "a.b", "type": "serving"}]}
    lines = [r for r in A.plantuml(spec, "en").splitlines() if "(" in r]
    # an id that is a valid alias keeps it; the others get a free suffix
    assert lines == ['Application_Component(a_b_3, "A")', 'Application_Service(a_b, "B")',
                     'Application_Service(a_b_4, "C")', 'Application_Service(a_b_2, "D")',
                     "Rel_Serving(a_b_3, a_b)", "Rel_Serving(a_b_3, a_b_4)"], lines


def _count_spec(spec):
    n = 0
    stack = list(spec.get("elements", []))
    while stack:
        el = stack.pop()
        n += 1
        stack.extend(el.get("children", []))
    return n, len(spec.get("relations", []))


def test_archi_export_is_valid_and_complete():
    xsi = "{http://www.w3.org/2001/XMLSchema-instance}type"
    for name in SPECS:
        xml, _ = _archi(name)
        root = ET.fromstring(xml)
        type_names = [e.get(xsi) for e in root.iter("element")]
        elements = [t for t in type_names if t and not t.endswith(("Relationship", "DiagramModel"))]
        relations = [t for t in type_names if t and t.endswith("Relationship")]
        expected_el, expected_rel = _count_spec(_spec(name))
        assert len(elements) == expected_el, f"{name}: {len(elements)} elements, expected {expected_el}"
        assert len(relations) == expected_rel, f"{name}: {len(relations)} relations, expected {expected_rel}"


def test_archi_export_is_deterministic():
    for name in SPECS:
        assert _archi(name)[0] == _archi(name)[0], f"{name}: two runs differ"


def test_archi_link_decodes_to_the_same_document():
    xml, stdout = _archi("generator-chain", "--link")
    link = [r for r in stdout.splitlines() if r.startswith("https://archi-online.com/")]
    assert len(link) == 1, stdout
    payload = link[0].split("#m=", 1)[1].split("&", 1)[0]
    raw = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
    assert zlib.decompress(raw, -zlib.MAX_WBITS).decode("utf-8") == xml


def test_archi_wrong_call_is_exit_2():
    script = os.path.join(HERE, "archimate-view.py")
    spec = os.path.join(EXAMPLES, "generator-chain.json")
    with tempfile.TemporaryDirectory() as t:
        for args in ([spec], [spec, os.path.join(t, "o.archimate"), "--lnk"],
                     [os.path.join(t, "missing.json"), os.path.join(t, "o.archimate")]):
            r = subprocess.run([sys.executable, script] + args + ["--archi"], capture_output=True,
                               text=True,
                               env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
            assert r.returncode == 2 and r.stdout == "", (args, r.returncode, r.stderr)
            assert r.stderr.startswith("ERROR       command line: "), r.stderr
            assert "Traceback" not in r.stderr
        assert os.listdir(t) == []


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
