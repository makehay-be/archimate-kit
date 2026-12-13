#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_schema.py — the spec schema and what load_spec() does with it.

Why this exists: in 0.x an unknown key in a spec was dropped silently,
so a typo such as `"fotter"` cost a round without any hint. The
schema in archimate_kit/data/spec.schema.json now lists the keys the
generator knows; load_spec() warns about any other key (free `_` notes
excepted), drops the generator's own annotations from the input, and an
element without a text `label` is an error instead of a traceback.

    python3 tests/test_schema.py

Exit 0 = the warnings, the stripping and the label check behave as promised.
"""
import contextlib
import glob
import io
import json
import os
import subprocess
import sys
import tempfile

from paths import EMPTY_HOME, REPO, SCRIPTS  # noqa: E402

GENERATOR = os.path.join(SCRIPTS, "archimate-view.py")
sys.path.insert(0, SCRIPTS)
from archimate_kit import specfile as S  # noqa: E402
from archimate_kit.rules import MIGRATE_TABLE  # noqa: E402

BASE = {"title": "t", "elements": [
    {"id": "a", "type": "Application_Component", "label": "A",
     "children": [{"id": "b", "type": "Application_Service", "label": "B"}]}],
    "relations": [{"from": "a", "to": "b", "type": "realization"}]}


def _env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("ARCHIMATE_")}
    env.update(HOME=EMPTY_HOME, PYTHONDONTWRITEBYTECODE="1")
    return env


def _run(spec, *args):
    with tempfile.TemporaryDirectory() as t:
        with open(os.path.join(t, "s.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f)
        return subprocess.run([sys.executable, GENERATOR, "s.json", *args], cwd=t, env=_env(),
                              capture_output=True, text=True, timeout=120)


def _with(**changes):
    spec = json.loads(json.dumps(BASE))
    for path, value in changes.items():
        obj = spec
        *steps, key = path.split("__")
        for step in steps:
            obj = obj[int(step)] if step.isdigit() else obj[step]
        obj[key] = value
    return spec


def test_a_typo_gets_one_warning_with_a_suggestion():
    spec = _with(fotter="x", _intros="y", _note="free", elements__0__lable="x",
                 elements__0__children__0__lable="y", relations__0__kind=1)
    r = _run(spec, "--validate")
    assert r.returncode == 0, r.stderr
    assert r.stderr.splitlines() == [
        'WARNING     s.json: unknown key "fotter" in the spec. Did you mean "footer"?',
        'WARNING     s.json: unknown key "_intros" in the spec. Did you mean "_intro"?',
        'WARNING     s.json: unknown key "lable" on element \'a\' (and 1 more). Did you mean "label"?',
        'WARNING     s.json: unknown key "kind" on relationship \'a → b\'.',
    ], r.stderr


def test_known_keys_and_free_notes_are_quiet():
    spec = _with(_provenance="p", _layout="", _my_note="free", footer="f", width=900,
                 elements__0__layout="row", relations__0__nest=True)
    r = _run(spec, "--validate")
    assert r.returncode == 0 and r.stderr == "", r.stderr


# the fixture in the dialect of 0.x: the input of --migrate, unknown keys and all
OLD_DIALECT = os.path.join(REPO, "tests", "testdata", "old-dialect.json")


def test_the_repo_corpus_gives_no_warning():
    count = 0
    for path in glob.glob(os.path.join(REPO, "**", "*.json"), recursive=True):
        if os.path.samefile(path, OLD_DIALECT):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                spec = json.load(f)
        except ValueError:
            continue
        if isinstance(spec, dict) and isinstance(spec.get("elements"), list):
            count += 1
            assert S.unknown_keys(spec) == [], (path, S.unknown_keys(spec))
    assert count > 30, count


def test_the_schema_lists_no_0x_key():
    # since 1.0 the schema knows only the new names; a 0.x key is unknown, and
    # load_spec() names it in the --migrate hint
    props = {"spec": S.SCHEMA["properties"], "relationship": S.SCHEMA["$defs"]["relation"]["properties"]}
    for row in MIGRATE_TABLE["renames"]:
        if row["kind"] == "spec-key":
            assert row["old"] not in props[row["on"]], row
            assert row["new"] in props[row["on"]], row
    assert "_nest" not in props["relationship"]
    assert not any(p.get("deprecated") for kind in props.values() for p in kind.values())
    assert set(S.SCHEMA["$defs"]["layout"]["enum"]) == {"row", "column"}
    assert "until 2.0" not in json.dumps(S.SCHEMA)


def test_a_0x_spec_gets_the_migrate_hint_and_the_unknown_keys():
    with open(OLD_DIALECT, encoding="utf-8") as f:
        spec = json.load(f)
    r = _run(spec, "--validate")
    assert r.returncode == 2 and "Traceback" not in r.stderr, r.stderr
    first = r.stderr.splitlines()[0]
    assert first.startswith("WARNING     s.json: ") and "are 0.x names, which 1.0 does not read. " \
        "Run: archimate-view.py --migrate s.json --write" in first, first
    for old in ("voet", "van", "naar", "rij", "kolom", "_inleiding"):
        assert old in first, (old, first)
    # a 0.x layout value is an error like any other value; with the layouts
    # fixed, the 0.x keys are unknown keys, and a relationship lacks from/to
    assert 'the layout of the spec must be "row" or "column", not "kolom".' in r.stderr, r.stderr
    text = json.dumps(spec).replace('"rij"', '"row"').replace('"kolom"', '"column"')
    r = _run(json.loads(text), "--validate")
    assert r.returncode == 2 and 'unknown key "voet" in the spec.' in r.stderr, r.stderr
    assert 'unknown key "van" on relationship' in r.stderr and "unknown id None" in r.stderr, r.stderr
    assert "DEPRECATED" not in r.stderr


def test_internal_annotations_are_dropped_from_the_input():
    spec = _with(relations__0___autoroute=True, relations__0___nest=True, relations__0___conformance="x")
    with tempfile.TemporaryDirectory() as t:
        path = os.path.join(t, "s.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            loaded = S.load_spec(path)
    assert not any(k in loaded["relations"][0] for k in S.INTERNAL_KEYS), loaded["relations"][0]
    # a `_nest` written by hand is a 0.x habit: dropped, with the --migrate hint
    assert err.getvalue().startswith(f"WARNING     {path}: _nest is a 0.x name"), err.getvalue()


def test_an_element_without_a_text_label_is_exit_2():
    spec = _with()
    del spec["elements"][0]["children"][0]["label"]
    spec["elements"][0]["label"] = 3
    for args in (("x.svg",), ("--validate",), ("--plantuml",)):
        r = _run(spec, *args)
        assert r.returncode == 2 and "Traceback" not in r.stderr, (args, r.stderr)
        assert "ERROR       s.json: element 'b' has no `label` as a string;" in r.stderr, r.stderr
        assert "ERROR       s.json: element 'a' has no `label` as a string, but 3;" in r.stderr, r.stderr
    spec["elements"][0]["label"] = None
    assert ", but null;" in _run(spec, "--validate").stderr


def test_a_junction_may_leave_out_its_label():
    spec = {"title": "t", "elements": [
        {"id": "a", "type": "Application_Component", "label": "A"},
        {"id": "j", "type": "Junction_And"},
        {"id": "c", "type": "Application_Component", "label": "C"}],
        "relations": [{"from": "a", "to": "j", "type": "serving"},
                      {"from": "j", "to": "c", "type": "serving"}]}
    for args in (("x.svg",), ("--validate",), ("--plantuml",), ("o.archimate", "--archi"),
                 ("o.drawio", "--drawio")):
        r = _run(spec, *args)
        assert r.returncode == 0, (args, r.stderr)


def test_a_field_of_the_wrong_type_is_exit_2():
    # each of these used to stop with a traceback and exit 1
    cases = [
        (_with(width="800"), '`width` in the spec must be a number, not "800".'),
        (_with(width=True), "`width` in the spec must be a number, not true."),
        (_with(title=5), "`title` in the spec must be a string, not 5."),
        (_with(elements__0__size=[100]),
         "`size` of element 'a' must be a list of two numbers, not [100]."),
        (_with(elements__0__pos="1,2"), '`pos` of element \'a\' must be a list of two numbers, not "1,2".'),
        (_with(elements__0__gap="10"), '`gap` of element \'a\' must be a number, not "10".'),
        (_with(elements__0__id=5), "`id` of an element must be a string, not 5."),
        (_with(relations__0__label=5),
         "`label` of relationship 'a' → 'b' must be a string or a list of strings, not 5."),
        (_with(relations__0__route=[1, 2]),
         "`route` of relationship 'a' → 'b' must be a list of lists of two numbers, not [1, 2]."),
        (_with(relations__0__anchor="x"),
         '`anchor` of relationship \'a\' → \'b\' must be a list of two numbers, not "x".'),
    ]
    for spec, message in cases:
        for args in (("x.svg",), ("--validate",), ("--chain", "--no-png"), ("o.drawio", "--drawio")):
            r = _run(spec, *args)
            assert r.returncode == 2 and "Traceback" not in r.stderr, (args, r.stderr)
            assert r.stderr.startswith("ERROR       s.json: " + message), (args, r.stderr)
    # every wrong field at once, one ERROR line each
    r = _run(_with(width="800", title=5))
    assert r.stderr.count("ERROR       s.json: ") == 2, r.stderr


def test_a_route_of_one_point_is_exit_2():
    spec = {"title": "t", "layout": "row", "elements": [
        {"id": "a", "type": "Application_Component", "label": "A"},
        {"id": "b", "type": "Application_Service", "label": "B"}],
        "relations": [{"from": "a", "to": "b", "type": "serving", "route": [[200, 60]]}]}
    r = _run(spec, "x.svg")
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stderr == ("ERROR       s.json: `route` of relationship 'a' → 'b' has one point; a "
                        "route needs at least two: the first snaps to the edge of 'a', the last "
                        "to the edge of 'b'.\n"), r.stderr
    spec["relations"][0]["route"] = []          # an empty route is the automatic one
    assert _run(spec, "x.svg").returncode == 0


def test_gap_on_the_spec_sets_the_space_between_the_roots():
    spec = {"title": "t", "elements": [
        {"id": "a", "type": "Application_Component", "label": "A"},
        {"id": "b", "type": "Application_Component", "label": "B"}], "relations": []}
    sys.path.insert(0, SCRIPTS)
    from archimate_kit import facade as A
    for gap, x in ((None, 190), (60, 220), (0, 160)):
        work = json.loads(json.dumps(spec))
        if gap is not None:
            work["gap"] = gap
        A.validate(work)
        A.layout(work)
        assert work["elements"][1]["_x"] == x, (gap, work["elements"][1]["_x"])


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
