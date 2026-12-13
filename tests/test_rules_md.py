#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_rules_md.py — the nesting tables in references/notation-rules.md are
generated from data/notation-rules.json and must be up to date.

Why this exists: in 0.x the table lived by hand in two places and
test_twins.py compared them row by row. Now the data is the only source
and tools/gen_rules_md.py writes the tables; this test fails when someone
edits one without running the other.

    python3 tests/test_rules_md.py

Exit 0 = the doc matches the data.
"""
import json
import os
import subprocess
import sys

from paths import REPO  # noqa: E402

TOOL = os.path.join(REPO, "tools", "gen_rules_md.py")
sys.path.insert(0, os.path.dirname(TOOL))
import gen_rules_md as G  # noqa: E402


def test_the_doc_is_up_to_date():
    r = subprocess.run([sys.executable, TOOL, "--verify"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


def test_every_row_appears_once_and_a_change_is_caught():
    with open(G.DATA, encoding="utf-8") as f:
        data = json.load(f)
    tables = G.tables(data)
    rows = [line for line in tables.splitlines() if line.startswith("| ") and "---" not in line
            and not line.startswith("| Container")]
    assert len(rows) == len(data["nesting"]) > 20, len(rows)
    data["nesting"][0]["relation"] = "assignment"
    assert G.tables(data) != tables


def test_missing_markers_are_an_error():
    try:
        G.render("no markers here", {"conformance": {}, "nesting": []})
    except ValueError:
        return
    raise AssertionError("render() accepted a doc without markers")


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
