#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_messages.py — the shared helpers for what the tools print.

Why this exists: 1.0 renamed what users and agents see, and reads none of
the 0.x names. That only stays manageable if three things have exactly
one home, and this test pins them down:

- load_spec() is the only place in the plugin scripts that reads a spec from
  disk; no other function there parses JSON, except an agreed list of
  (file, function) pairs that read the package's own data, the house rules
  and the --estimate clock.
- messages.migrate_hint() is the only channel for the hint that a file uses
  0.x names: stderr and never stdout, one WARNING line per file per process.
- data/migrate-0x.json, the table of --migrate, has the agreed structure,
  and no script under a 0.x name is left.

    python3 tests/test_messages.py

Exit 0 = all three hold.
"""
import ast
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile

from paths import SCRIPTS  # noqa: E402

sys.path.insert(0, SCRIPTS)
from archimate_kit import messages  # noqa: E402
from archimate_kit.specfile import load_spec  # noqa: E402

DATA = os.path.join(SCRIPTS, "archimate_kit", "data")


def test_pluralize_uses_real_plurals():
    assert messages.pluralize(1, "finding") == "1 finding"
    assert messages.pluralize(3, "finding") == "3 findings"
    assert messages.pluralize(0, "finding") == "0 findings"
    assert messages.pluralize(2, "child", "children") == "2 children"
    assert messages.pluralize(1, "child", "children") == "1 child"


def test_migrate_hint_goes_to_stderr_once_per_file():
    messages._hinted.clear()
    out, err = io.StringIO(), io.StringIO()
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "my spec.json")
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            messages.migrate_hint(p, ["van", "naar"])
            # the same file again, under another spelling of its path
            messages.migrate_hint(os.path.join(t, ".", "my spec.json"), ["rij"])
            messages.migrate_hint(os.path.join(t, "other.json"), [])
            messages.migrate_hint(os.path.join(t, "house-rules.md"), ["nesting-regels"], run=t)
        assert out.getvalue() == "", out.getvalue()
        assert err.getvalue().splitlines() == [
            f"WARNING     {p}: van, naar are 0.x names, which 1.0 does not read. "
            f"Run: archimate-view.py --migrate '{p}' --write",
            f"WARNING     {os.path.join(t, 'house-rules.md')}: nesting-regels is a 0.x name, which "
            f"1.0 does not read. Run: archimate-view.py --migrate {t} --write",
        ], err.getvalue()
    assert messages.LABEL_WIDTH == 12
    assert not hasattr(messages, "deprecated"), "the DEPRECATED channel is gone since 1.0"


KINDS = {"script", "flag", "spec-key", "spec-value", "house-rules-path", "block", "row-key",
         "row-value", "embed-marker"}


def _row_problem(row, kinds):
    """What is wrong with one row of migrate-0x.json, or None."""
    fields = {"kind", "old", "new"} | ({"on"} if row.get("kind") == "spec-key" else set())
    if set(row) != fields:
        return f"fields {sorted(set(row) ^ fields)} are wrong"
    if row["kind"] not in kinds:
        return f"unknown kind {row['kind']!r}"
    if not (row["old"] and row["new"] and row["old"] != row["new"]):
        return "old and new must differ and must not be empty"
    if row["kind"] == "spec-key" and row["on"] not in ("spec", "relationship"):
        return "on is spec or relationship"
    return None


def test_the_migrate_table_has_the_agreed_structure():
    with open(os.path.join(DATA, "migrate-0x.json"), encoding="utf-8") as f:
        data = json.load(f)
    assert set(data) == {"about", "kinds", "review_terms", "metrics_log", "renames"}, sorted(data)
    assert set(data["kinds"]) == KINDS, data["kinds"]
    kinds = set(data["kinds"])
    for row in data["renames"]:
        assert _row_problem(row, kinds) is None, (row, _row_problem(row, kinds))
    assert {r["kind"] for r in data["renames"]} == kinds, "a kind without rows"
    olds = [(r["kind"], r["old"]) for r in data["renames"]]
    assert len(olds) == len(set(olds)), "an old name appears twice in migrate-0x.json"
    assert data["review_terms"] and all(isinstance(term, str) for term in data["review_terms"])
    assert {"keys", "kinds", "values"} <= set(data["metrics_log"])
    # the validator itself
    good = {"kind": "flag", "old": "--plaat", "new": "--view"}
    assert _row_problem(good, kinds) is None
    for bad in ({**good, "kind": "switch"}, {**good, "new": "--plaat"}, {**good, "accepted": True},
                {**good, "kind": "spec-key"}, {**good, "kind": "spec-key", "on": "element"}):
        assert _row_problem(bad, kinds), bad
    # the old alias table is gone, and with it the DEPRECATED notices
    assert not os.path.exists(os.path.join(DATA, "aliases.json"))


def test_no_script_under_a_0x_name_is_left():
    with open(os.path.join(DATA, "migrate-0x.json"), encoding="utf-8") as f:
        olds = [r["old"] for r in json.load(f)["renames"] if r["kind"] == "script"]
    assert olds and not [o for o in olds if os.path.exists(os.path.join(SCRIPTS, o))], olds
    with tempfile.TemporaryDirectory() as t:
        r = _script("archimate-svg.py", "--version", cwd=t)
        assert r.returncode == 2 and r.stdout == b"", (r.returncode, r.stdout)


def test_load_spec_reads_a_spec():
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "s.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"title": "naïve café", "elements": [{"id": "a", "type": "Grouping", "label": "a"}]}, f,
                      ensure_ascii=False)
        assert load_spec(p)["title"] == "naïve café"


# (file, function) pairs that may parse JSON: the spec reader itself, the
# package's own data files, the house-rules block and the --estimate clock
ALLOWED_JSON_READERS = {
    ("specfile.py", "load_spec"),
    ("notation.py", "_load_json"),
    ("rules.py", "_read_house_rules"),  # the notation-rules block of the house rules
    ("migrate.py", "drop_nest"),        # the spec text --migrate has just rewritten, not a file
    ("migrate.py", "migrate_house_rules_text"),  # the 0.x block of the house rules
    ("embed.py", "clock"),
    ("cli.py", "_version"),             # the plugin version, for --version
    ("environment.py", "old_installs"), # the plugin registry, for the old-install hint
    ("migrate.py", "_string"),          # --migrate reads the tokens itself, to keep the layout
    ("migrate.py", "_looks_like_spec"), # --migrate skips JSON files that are not specs
}


def _json_reads(tree):
    """`(function, line)` for every call that parses JSON in `tree`: json.load
    or json.loads under any module alias, or load/loads imported from json.
    `json.loads(json.dumps(x))` is a deep copy, not a read, and is skipped."""
    modules, functions = set(), {}          # functions: local name -> name in json
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {a.asname or a.name for a in node.names if a.name == "json"}
        elif isinstance(node, ast.ImportFrom) and node.module == "json":
            functions.update({a.asname or a.name: a.name for a in node.names})

    def is_json(call, names):
        f = call.func
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
            return f.value.id in modules and f.attr in names
        return isinstance(f, ast.Name) and functions.get(f.id) in names

    found = []

    def visit(node, function):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
        if isinstance(node, ast.Call) and is_json(node, {"load", "loads"}):
            copy = (len(node.args) == 1 and isinstance(node.args[0], ast.Call)
                    and is_json(node.args[0], {"dumps"}))
            if not copy:
                found.append((function, node.lineno))
        for child in ast.iter_child_nodes(node):
            visit(child, function)

    visit(tree, "<module>")
    return found


def test_no_script_reads_a_spec_itself():
    offenders = []
    for root, _, files in os.walk(SCRIPTS):
        for name in files:
            if not name.endswith(".py"):
                continue
            with open(os.path.join(root, name), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for function, line in _json_reads(tree):
                if (name, function) not in ALLOWED_JSON_READERS:
                    offenders.append(f"{name}:{line} ({function})")
    assert not offenders, f"read JSON without load_spec(): {offenders}"
    # the detector itself catches the detours
    for detour in ("import json as j\ndef f(p):\n    return j.loads(open(p).read())\n",
                   "from json import load\ndef f(p):\n    return load(open(p))\n",
                   "from json import loads as ld\ndef f(p):\n    return ld(open(p).read())\n",
                   "import json\nspec = json.load(open('x.json'))\n"):
        assert _json_reads(ast.parse(detour)), detour
    assert _json_reads(ast.parse("from json import loads as ld\ndef f(p):\n    return ld(ld(open(p).read()))\n"))
    assert not _json_reads(ast.parse("import json\ndef f(s):\n    return json.loads(json.dumps(s))\n"))


def _script(name, *args, cwd, env=None):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, name)] + list(args), cwd=cwd,
                          env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **(env or {})),
                          capture_output=True, timeout=300)


def test_every_script_reports_a_bad_spec_with_exit_2():
    # every script that reads a spec ends through run_entry_point(): exit 2
    # with a message, never a traceback, for a spec that is missing or broken
    calls = (("archimate-view.py", "{}", "--validate"), ("archimate-view.py", "{}", "out.svg"),
             ("archimate-view.py", "{}", "--check-geometry"),
             ("archimate-view.py", "{}", "--check-nesting"),
             ("archimate-view.py", "{}", "out.drawio", "--drawio"),
             ("archimate-view.py", "{}", "out.archimate", "--archi"))
    with tempfile.TemporaryDirectory() as t:
        with open(os.path.join(t, "broken.json"), "w", encoding="utf-8") as f:
            f.write('{"elements": "abc"}')
        for spec, start in (("missing.json", b"ERROR       command line: cannot read the spec 'missing.json'"),
                            ("broken.json", b"ERROR       broken.json: a spec must be a JSON object")):
            for name, *args in calls:
                r = _script(name, *[a.replace("{}", spec) for a in args], cwd=t)
                assert r.returncode == 2 and r.stdout == b"", (name, spec, r.returncode, r.stderr)
                assert r.stderr.startswith(start) and b"Traceback" not in r.stderr, (name, r.stderr)
        assert sorted(os.listdir(t)) == ["broken.json"], os.listdir(t)


def test_every_script_writes_utf8_on_an_ascii_console():
    ascii_console = {"PYTHONIOENCODING": "ascii"}
    with tempfile.TemporaryDirectory() as t:
        r = _script("archimate-view.py", "--doctor", cwd=t, env=ascii_console)
        assert r.returncode in (0, 1, 2) and b"Traceback" not in r.stderr, r.stderr
        assert "—".encode("utf-8") in r.stdout + r.stderr, r.stdout[:200]
        r = _script("archimate-view.py", "missing.json", "--check-geometry", cwd=t,
                    env=ascii_console)
        assert r.returncode == 2 and b"Traceback" not in r.stderr, r.stderr


def test_the_mode_stays_a_mode_after_a_double_dash():
    # the mode may come before `--`, so a path that starts with - stays a path
    example = os.path.join(SCRIPTS, "..", "references", "examples", "generator-chain.json")
    with tempfile.TemporaryDirectory() as t:
        dashed = os.path.join(t, "-b.json")
        with open(example, encoding="utf-8") as src, open(dashed, "w", encoding="utf-8") as dst:
            dst.write(src.read())
        new = _script("archimate-view.py", "--check-geometry", "--", "-b.json", cwd=t)
        assert new.returncode == 0, new.stderr
        assert b"segments" in new.stdout and not os.path.exists(os.path.join(t, "--check-geometry"))
        for mode, out in (("--drawio", "x.drawio"), ("--archi", "x.archimate")):
            r = _script("archimate-view.py", mode, "--", "-b.json", out, cwd=t)
            assert r.returncode == 0 and os.path.exists(os.path.join(t, out)), (mode, r.stderr)


def test_error_lines_name_the_source_and_indent_continuation_lines():
    from archimate_kit.errors import SpecError, UsageError
    messages.set_source(messages.DEMO_SOURCE)
    assert messages.error_lines(SpecError(["first", "second\nmore"])) == [
        "ERROR       demo spec: first",
        "ERROR       demo spec: second",
        "            more"]
    assert messages.error_lines(UsageError("bad")) == ["ERROR       command line: bad"]
    assert messages.error_lines(UsageError("gone", source="x.svg")) == ["ERROR       x.svg: gone"]


def test_a_second_call_does_not_inherit_the_source_of_the_first():
    from archimate_kit.errors import SpecError
    with tempfile.TemporaryDirectory() as t:
        path = os.path.join(t, "ok.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"elements": [{"id": "a", "type": "Business_Actor", "label": "A"}]}, f)
        err = io.StringIO()

        def first(argv):
            load_spec(path)
            return 0

        def second(argv):
            raise SpecError("broken")
        with contextlib.redirect_stderr(err):
            assert messages.run_entry_point(first, []) == 0
            assert messages.run_entry_point(second, []) == 2
        assert err.getvalue() == "ERROR       demo spec: broken\n", err.getvalue()


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
