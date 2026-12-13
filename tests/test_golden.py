#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_golden.py — the committed diagrams and the PlantUML output are
byte-identical to what the current generator produces.

Why this exists: up to 0.17.0, the diagrams in `docs/` and
`references/examples/` were only a visual reference. They fell behind
unnoticed (`workflow.svg` still carried old file names, most diagrams lacked
the `.ttl-suffix` rule), and no test caught a change to layout or rendering
that altered a diagram. Before the restructuring, every change to the output
must be visible: this test then fails, and whoever intended the change
regenerates the diagram and commits it along with the change.

    python3 test_golden.py               # compare
    python3 test_golden.py --update   # rewrite the golden files

Exit 0 = all output byte-identical.
"""
import os
import subprocess
import sys
import tempfile

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401
GEN = os.path.join(HERE, "archimate-view.py")
EXAMPLES = os.path.join(SKILL, "references", "examples")
GOLDEN = os.path.join(TESTDATA, "golden")

# (spec, committed diagram). The bare order-process deliberately has no diagram.
DIAGRAMS = [
    (os.path.join(EXAMPLES, "generator-chain.json"), os.path.join(EXAMPLES, "generator-chain.svg")),
    (os.path.join(EXAMPLES, "workflow.json"), os.path.join(EXAMPLES, "workflow.svg")),
] + [
    (os.path.join(REPO, "docs", n + ".json"), os.path.join(REPO, "docs", n + ".svg"))
    for n in ("structure", "rollout", "route-check", "responsibilities", "readme-example")
]
LIBRARY = os.path.join(SKILL, "references", "notation-library.svg")

# PlantUML: spec -> expected number of macro lines (elements + relations).
PLANTUML = {"generator-chain": 39, "workflow": 47, "order-process": 30}

UPDATE = "--update" in sys.argv[1:]
_UNKNOWN = [a for a in sys.argv[1:] if a != "--update"]
if _UNKNOWN and __name__ == "__main__":
    print(f"test_golden.py: unknown option '{_UNKNOWN[0]}' (known: --update)", file=sys.stderr)
    sys.exit(2)


def _run(*args):
    r = subprocess.run([sys.executable, GEN, *args], capture_output=True, text=True,
                       env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    assert r.returncode == 0, f"{' '.join(args)} → exit {r.returncode}\n{r.stderr}"
    return r.stdout


def _read(file_path, binary=True):
    with open(file_path, "rb" if binary else "r") as f:
        return f.read()


def _first_difference(a, b):
    la, lb = a.decode("utf-8").splitlines(), b.decode("utf-8").splitlines()
    for i, (x, y) in enumerate(zip(la, lb), 1):
        if x != y:
            return f"line {i}:\n  committed: {x[:150]}\n  now:       {y[:150]}"
    return f"length differs: {len(la)} against {len(lb)} lines"


def _compare(expected_path, new, hint):
    old = _read(expected_path)
    assert old == new, (f"{os.path.relpath(expected_path, REPO)} no longer matches what the "
                          f"generator makes — {_first_difference(old, new)}\n"
                          f"Intended? {hint}")


def test_diagrams_byte_identical():
    with tempfile.TemporaryDirectory() as t:
        for spec, diagram in DIAGRAMS:
            out = os.path.join(t, os.path.basename(diagram))
            _run(spec, out)
            new = _read(out)
            hint = (f"python3 {os.path.relpath(GEN, REPO)} "
                    f"{os.path.relpath(spec, REPO)} {os.path.relpath(diagram, REPO)}")
            if UPDATE:
                with open(diagram, "wb") as f:
                    f.write(new)
            _compare(diagram, new, hint)


def test_library_byte_identical():
    with tempfile.TemporaryDirectory() as t:
        out = os.path.join(t, "library.svg")
        _run("--library", out)
        new = _read(out)
        if UPDATE:
            with open(LIBRARY, "wb") as f:
                f.write(new)
        _compare(LIBRARY, new,
                   f"python3 {os.path.relpath(GEN, REPO)} --library "
                   f"{os.path.relpath(LIBRARY, REPO)}")


def test_plantuml_golden_and_counts():
    os.makedirs(GOLDEN, exist_ok=True)
    for name, expected in PLANTUML.items():
        block = _run(os.path.join(EXAMPLES, name + ".json"), "--plantuml").encode("utf-8")
        lines = [r for r in block.decode("utf-8").splitlines()
                  if r[:1].isalpha() and "(" in r and r.split("(")[0].replace("_", "").isalnum()]
        assert len(lines) == expected, f"{name}: {len(lines)} macro lines, expected {expected}"
        golden = os.path.join(GOLDEN, name + ".puml")
        if UPDATE or not os.path.exists(golden):
            with open(golden, "wb") as f:
                f.write(block)
        _compare(golden, block, "python3 test_golden.py --update")


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
