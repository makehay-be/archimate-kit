#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_modeling_rules.py — the error paths of `validate()`: the three
notation rules and the structural errors that reject a spec before anything is drawn.

Why this exists: the whole corpus is valid, so the regression set only
exercised the green path of validation. The messages that reject an invalid
model (and the remedy they suggest) were not tested anywhere. Agents read
those messages to repair the spec, so this test pins down what is reported
and the remedy it names.

The test only talks to the facade (`archimate-view.py`), in-process via
`validate()`, plus the CLI once. It runs in an empty working directory, so
that no house rules from a parent directory come into play.

    python3 test_modeling_rules.py

Exit 0 = every error is reported as expected.
"""
import json
import os
import subprocess
import sys
import tempfile

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401
GEN = os.path.join(HERE, "archimate-view.py")

from archimate_kit import facade as A  # noqa: E402


def _spec(elements, relations=(), **extra):
    return dict({"title": "test — modeling rules", "elements": elements,
                 "relations": list(relations)}, **extra)


def _el(eid, typ, label=None, children=None):
    el = {"id": eid, "type": typ, "label": label if label is not None else eid}
    if children:
        el["children"] = children
    return el


def _rel(src, dst, typ, **extra):
    return dict({"from": src, "to": dst, "type": typ}, **extra)


def _error_message(spec):
    """Return the message of the SpecError that `validate` raises; fail if none
    is raised."""
    try:
        A.validate(spec)
    except A.SpecError as e:
        return str(e)
    raise AssertionError(f"no SpecError for {json.dumps(spec)[:200]}")


def _contains(message, *parts):
    for s in parts:
        assert s in message, f"{s!r} is missing from the message:\n{message}"


# ---- the green path: what delimits the error paths below --------------------
def test_valid_nesting_gets_nest_and_conformance():
    rels = [_rel("c", "f", "assignment")]
    A.validate(_spec([_el("c", "Application_Component",
                          children=[_el("f", "Application_Function")])], rels))
    assert rels[0]["_nest"] is True and rels[0]["_conformance"] == "standard", rels[0]
    # container = target: the Requirement realizes the Goal it sits in
    rels = [_rel("r", "g", "realization")]
    A.validate(_spec([_el("g", "Motivation_Goal",
                          children=[_el("r", "Motivation_Requirement")])], rels))
    assert rels[0]["_nest"] is True and rels[0]["_conformance"] == "standard", rels[0]
    # tolerated and deviation rows carry their own conformance
    rels = [_rel("n", "c", "serving")]
    A.validate(_spec([_el("n", "Technology_Node",
                          children=[_el("c", "Application_Component")])], rels))
    assert rels[0]["_conformance"] == "tolerated", rels[0]
    rels = [_rel("a", "c", "association")]
    A.validate(_spec([_el("a", "Business_Actor",
                          children=[_el("c", "Application_Component")])], rels))
    assert rels[0]["_conformance"] == "deviation", rels[0]


def test_unnested_relation_stays_a_line():
    rels = [_rel("a", "b", "flow")]
    A.validate(_spec([_el("a", "Application_Component"), _el("b", "Application_Component")], rels))
    assert rels[0]["_nest"] is False and "_implicit" not in rels[0], rels[0]


# ---- structural errors in the element tree ----------------------------------
def test_element_tree_errors():
    _contains(_error_message(_spec([{"type": "Application_Component", "label": "x"}])), "element without id")
    _contains(_error_message(_spec([_el("a", "Application_Component"), _el("a", "Application_Service")])),
           "duplicate element id: 'a'")
    _contains(_error_message(_spec([_el("a", "Application_Thing")])),
           "unknown element type 'Application_Thing' on 'a'", "Application_Component")
    _contains(_error_message(_spec([_el("j", "Junction_And", children=[_el("a", "Application_Component")])])),
           "'j' is a junction and cannot have children")


def test_alias_becomes_canonical():
    el = _el("g", "Other_Grouping")
    A.validate(_spec([el]))
    assert el["type"] == "Grouping", el


# ---- relations and document fields: reported before the modeling rules ------
def test_unknown_id_and_relation_type_together():
    m = _error_message(_spec([_el("a", "Application_Component")],
                    [_rel("a", "x", "flow"), _rel("a", "a", "uses")]))
    _contains(m, "relationship refers to unknown id 'x'",
           "unknown relationship type 'uses' between 'a' and 'a'", "Valid: ", "serving")


def test_introduction_and_reading_points_of_the_right_type():
    els = [_el("a", "Application_Component")]
    _contains(_error_message(_spec(els, _intro=["not a string"])),
           "`_intro` must be a string (procedure §8, part 1)")
    _contains(_error_message(_spec([_el("a", "Application_Component")], _key_points="not a list")),
           "`_key_points` must be a list of strings (procedure §8, part 6)")
    _contains(_error_message(_spec([_el("a", "Application_Component")], _key_points=["ok", 2])),
           "`_key_points` must be a list of strings")
    A.validate(_spec([_el("a", "Application_Component")],
                     _intro="text", _key_points=["one", "two"]))


# ---- label/no-type-suffix: no (Type) suffix in labels ----------------------
def test_no_type_suffix_full_and_short():
    m = _error_message(_spec([_el("p", "Application_Component", "Customer Portal (Application Component)")]))
    _contains(m, "label/no-type-suffix — the label of 'p' ends in a type suffix '(application component)'",
           "'Customer Portal (Application Component)'", "--legend")
    # the last type term alone counts too, regardless of case
    _contains(_error_message(_spec([_el("s", "Business_Service", "Place Order (SERVICE)")])),
           "label/no-type-suffix — the label of 's'", "'(service)'")
    # a suffix of a *different* type is just as much a type suffix
    _contains(_error_message(_spec([_el("n", "Application_Component", "Server (Node)")])), "label/no-type-suffix — ", "'(node)'")


def test_no_type_suffix_no_false_alarm():
    # parentheses without a type name, and the tail of a junction type
    # ("And"/"Or")
    A.validate(_spec([
        _el("a", "Application_Component", "Portal (v2)"),
        _el("b", "Business_Process", "Choose (and)"),
        _el("c", "Business_Process", "Choose (or)"),
        _el("j", "Junction_And", ""),
    ]))


# ---- nesting/needs-allowed-relation: every nesting carries a relation from the table
def test_needs_allowed_relation_without_relation_suggests_relations():
    m = _error_message(_spec([_el("c", "Application_Component",
                         children=[_el("f", "Application_Function")])]))
    _contains(m, "nesting/needs-allowed-relation — 'f' is nested in 'c', but the spec has no relationship",
           "(nesting/no-line-when-nested drops the line, not the relationship)", "`--nest` adds the first one")
    # specific row first, then composition and aggregation (at most three)
    options = m.split("Add one that the nesting table allows: ")[1]
    assert options.startswith('{"from": "c", "to": "f", "type": "assignment"}'), options
    _contains(options, '"type": "composition"', '"type": "aggregation"')
    # container = target: the suggestion reverses the direction
    m = _error_message(_spec([_el("g", "Motivation_Goal", children=[_el("r", "Motivation_Requirement")])]))
    options = m.split("Add one that the nesting table allows: ")[1]
    assert options.startswith('{"from": "r", "to": "g", "type": "realization"}'), options


def test_needs_allowed_relation_wrong_direction():
    m = _error_message(_spec([_el("g", "Motivation_Goal", children=[_el("r", "Motivation_Requirement")])],
                    [_rel("g", "r", "realization")]))
    _contains(m, "nesting/needs-allowed-relation — nesting Motivation_Goal ⊃ Motivation_Requirement ('g' ⊃ 'r') is not "
              "allowed", "realization from g to r",
           "realization (container = target, standard)",
           "composition (container = source, standard)",
           "```json notation-rules``` block in " + os.path.join(".archimate-kit", "house-rules.md"))


def test_needs_allowed_relation_pair_outside_the_table():
    # serving between a component and an actor: only the wildcard rows apply
    m = _error_message(_spec([_el("c", "Application_Component", children=[_el("a", "Business_Actor")])],
                    [_rel("c", "a", "serving")]))
    _contains(m, "nesting/needs-allowed-relation — nesting Application_Component ⊃ Business_Actor",
           "serving from c to a", "the nesting table and the project rows allow: "
           "composition (container = source, standard), aggregation (container = source, standard).")


def test_needs_allowed_relation_one_valid_candidate_suffices():
    # besides the nesting relation, a second relation between the same pair is
    # allowed; it is not drawn but made implicit (current behavior: also for a
    # direct child, not only for a grandchild as the comment says)
    rels = [_rel("c", "f", "assignment"), _rel("f", "c", "flow")]
    A.validate(_spec([_el("c", "Application_Component",
                          children=[_el("f", "Application_Function")])], rels))
    assert rels[0]["_nest"] is True and "_implicit" not in rels[0], rels
    assert rels[1]["_nest"] is True and rels[1].get("_implicit") is True, rels


# ---- nesting/no-line-when-nested: nest:true only on containment ------------
def test_no_line_when_nested_nest_flag_on_a_line():
    m = _error_message(_spec([_el("a", "Application_Component"), _el("b", "Application_Component")],
                    [_rel("a", "b", "flow", nest=True)]))
    _contains(m, "nesting/no-line-when-nested — relationship 'a' → 'b' has nest: true, but 'b' is not a child of 'a'")
    # on a real nesting the flag is redundant but valid
    rels = [_rel("c", "f", "assignment", nest=True)]
    A.validate(_spec([_el("c", "Application_Component",
                          children=[_el("f", "Application_Function")])], rels))
    assert rels[0]["_nest"] is True


def test_multiple_errors_in_one_message():
    m = _error_message(_spec([
        _el("p", "Application_Component", "Portal (Component)",
            children=[_el("f", "Application_Function")]),
        _el("x", "Application_Component"),
    ], [_rel("p", "x", "flow", nest=True)]))
    _contains(m, "label/no-type-suffix — the label of 'p'", "nesting/needs-allowed-relation — 'f' is nested in 'p'", "nesting/no-line-when-nested — relationship 'p' → 'x'")
    lines = m.splitlines()
    assert [r.split(" — ")[0] for r in lines] == [
        "label/no-type-suffix", "nesting/needs-allowed-relation", "nesting/no-line-when-nested"], lines
    assert "EA-" not in m, "the messages name the rule id, without a code"


# ---- a relation to a grandchild: implicit, not drawn ------------------------
def test_relation_to_grandchild_is_implicit():
    rels = [_rel("n", "m", "composition"), _rel("m", "a", "assignment"),
            _rel("n", "a", "serving"), _rel("a", "n", "flow")]
    A.validate(_spec([_el("n", "Technology_Node", children=[
        _el("m", "Technology_Node", children=[_el("a", "Technology_Artifact")])])], rels))
    for r in rels[:2]:
        assert r["_nest"] is True and "_implicit" not in r, r
    for r in rels[2:]:
        assert r["_nest"] is True and r.get("_implicit") is True, r


# ---- deployment: system software and device are nodes too -------------------
def test_artifact_deployed_on_system_software_or_device():
    rels = [_rel("db", "rec", "assignment"), _rel("dev", "pkg", "assignment")]
    A.validate(_spec([
        _el("db", "Technology_SystemSoftware", children=[_el("rec", "Technology_Artifact")]),
        _el("dev", "Technology_Device", children=[_el("pkg", "Technology_Artifact")])], rels))
    for r in rels:
        assert r["_nest"] is True and "_implicit" not in r, r


# ---- the CLI: exit 2 with the message on stderr -----------------------------
def test_cli_check_rejects_with_exit_2():
    with tempfile.TemporaryDirectory() as t:
        spec_path = os.path.join(t, "bad.json")
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(_spec([_el("p", "Application_Component", "Portal (Application Component)")]),
                      f)
        r = subprocess.run([sys.executable, GEN, spec_path, "--validate"], capture_output=True, text=True,
                           cwd=t, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert r.stderr.startswith(f"ERROR       {spec_path}: label/no-type-suffix — the label of 'p'"), r.stderr
    assert r.stdout == "", r.stdout


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    old_cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as t:
        os.chdir(t)          # no house rules from a parent directory
        try:
            for test in tests:
                test()
                print(f"ok  {test.__name__}")
        finally:
            os.chdir(old_cwd)
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
