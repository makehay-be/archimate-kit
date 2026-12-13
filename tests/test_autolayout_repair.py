#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_autolayout_repair.py — the rescue paths of the 2D layout: the layout
with dummy nodes and the rerouting, on a spec that does not come out green
without them.

Why this exists: every bare spec in the corpus is already green after the
first search. As a result, the second layout with dummy nodes
(`_lay_out_bare`) and the rerouting (`_reroute`, `_route_candidates`) never
ran in the regression set, and a bug in them stayed invisible until a user had
a difficult diagram. The synthetic spec `testdata/hard-bare.json` (four
layers of three, flows between neighboring layers, three associations that
skip layers) needs both.

The test counts the calls in every module that has bound the functions (the
monolith or the package), lays out the diagram in-process via `main()`, checks
that the result has no findings left, and compares the SVG with the golden
diagram.

    python3 test_autolayout_repair.py               # compare
    python3 test_autolayout_repair.py --update   # rewrite the golden diagram

Exit 0 = both rescue paths ran and the diagram is green and byte-identical.
"""
import copy
import io
import json
import os
import sys
import tempfile
import time
from contextlib import redirect_stdout

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401
GEN = os.path.join(HERE, "archimate-view.py")
SPEC = os.path.join(TESTDATA, "hard-bare.json")
GOLDEN = os.path.join(TESTDATA, "golden", "hard-bare.svg")
UPDATE = "--update" in sys.argv[1:]
_UNKNOWN = [a for a in sys.argv[1:] if a != "--update"]
if _UNKNOWN and __name__ == "__main__":
    print(f"test_autolayout_repair.py: unknown option '{_UNKNOWN[0]}' (known: --update)", file=sys.stderr)
    sys.exit(2)
MAX_SECONDS = 30     # above this the test belongs in regression.py's slow group

from archimate_kit import facade as A  # noqa: E402


def _count(name):
    """Replace `name` with a counting wrapper in every module that has bound
    the function (the monolith, or the package modules and the facade)."""
    original = getattr(A, name)
    counter = {"n": 0}

    def wrapper(*args, **kwargs):
        counter["n"] += 1
        return original(*args, **kwargs)

    for mod in list(sys.modules.values()):
        d = getattr(mod, "__dict__", {})
        if d.get(name) is original:
            d[name] = wrapper
    return counter


def test_rescue_paths_run_and_diagram_is_green():
    layouts = _count("_lay_out_bare_once")
    reroutes = _count("_reroute")
    candidates = _count("_route_candidates")
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as t:
        out = os.path.join(t, "hard-bare.svg")
        with redirect_stdout(io.StringIO()) as stdout:
            code = A.main([GEN, SPEC, out])
        assert code in (0, None), code
        assert "12 elements, 0 nestings, 18 lines" in stdout.getvalue(), stdout.getvalue()
        with open(out, "rb") as f:
            svg = f.read()
    duration = time.monotonic() - start

    # without dummy nodes a finding remains, hence a second layout
    assert layouts["n"] == 2, f"_lay_out_bare_once {layouts['n']}x, expected 2 (with dummy nodes)"
    assert reroutes["n"] == 2, f"_reroute {reroutes['n']}x, expected 2 (one per layout)"
    assert candidates["n"] > 0, "_route_candidates never called: the route repair did not run"

    # the chosen layout has no findings left (the autolayout cache returns
    # the same layout as the one main used)
    work = json.load(open(SPEC, encoding="utf-8"))
    A.validate(work)
    A.autolayout(work)
    cost = A._cost(copy.deepcopy(work))
    assert cost < A.AUTO_FINDING, f"cost {cost}: a finding remains"
    assert any(r.get("_autoroute") for r in work["relations"]), "no route was moved"

    if UPDATE or not os.path.exists(GOLDEN):
        with open(GOLDEN, "wb") as f:
            f.write(svg)
    with open(GOLDEN, "rb") as f:
        assert f.read() == svg, (f"{os.path.relpath(GOLDEN, REPO)} no longer matches what the "
                                 f"generator makes. Intended? python3 tests/"
                                 f"test_autolayout_repair.py --update")
    assert duration < MAX_SECONDS, f"{duration:.1f} s: too slow for the fast group"
    print(f"    {layouts['n']} layouts, {candidates['n']}x _route_candidates, "
          f"cost {cost}, {duration:.1f} s")


def test_spec_is_bare_and_valid():
    spec = json.load(open(SPEC, encoding="utf-8"))
    A.validate(spec)
    assert A._is_bare(spec), "hard-bare.json carries layout fields"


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
