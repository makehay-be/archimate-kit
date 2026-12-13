#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_perf_compare.py — the performance gate turns red on each kind of
regression, and green again once the regression is gone.

Why this exists: tools/perf_compare.py blocks a pull request that makes the kit
slower, pushes a core doc over its reading limit, or leaves more layout
findings. A gate that never fires is worse than none, so this test builds two
small checkouts (copies of the plugin and the reading-budget test, no git),
breaks a fresh copy of the head in one way per case, and checks the exit code
and the verdict. That includes the ways a head could dodge the gate: raising,
renaming or deleting its own reading budget, hiding a finding behind a changed
summary line, or failing outright. One or two small specs and few repetitions
keep each run at a second or two.

    python3 tests/test_perf_compare.py

Exit 0 = the gate passes an identical pair and blocks each regression.
"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401
import test_reading_budget as BUDGET_TEST  # noqa: E402

GATE = os.path.join(REPO, "tools", "perf_compare.py")
SKILL_REL = os.path.join("plugins", "archimate-kit", "skills", "view")
EXAMPLES_REL = os.path.join(SKILL_REL, "references", "examples")
SPEC_REL = os.path.join(EXAMPLES_REL, "workflow.json")
VIEW_REL = os.path.join(SKILL_REL, "scripts", "archimate-view.py")
SKILL_MD_REL = os.path.join(SKILL_REL, "SKILL.md")
CHAIN_REL = os.path.join(SKILL_REL, "scripts", "archimate_kit", "chain.py")
GEOMETRY_REL = os.path.join(SKILL_REL, "scripts", "archimate_kit", "checks", "geometry.py")
BUDGET_REL = os.path.join("tests", "test_reading_budget.py")

# A second per --view call: far above both the 25% and the half-second floor,
# whatever the machine's load does to a 0.05-second render.
SLEEP_ON_VIEW = 'if "--view" in sys.argv: __import__("time").sleep(1.0)  # injected\n'
# Redefine findings() so that the first category reports one more line: a
# finding that travels the real path to GEOMETRY, the exit code and RESULT.
EXTRA_FINDING = '''

_real_findings = findings


def findings(spec):  # injected by test_perf_compare.py
    n, found = _real_findings(spec)
    first = next(iter(found))
    found[first] = list(found[first]) + ["injected finding"]
    return n, found
'''
# Ways a head could change its own reading-budget test to let an inflated doc through.
RAISE_CEILINGS = """
CEILING = {k: max(BUDGET[k], CEILING.get(k, 0)) + 5000 for k in BUDGET}  # injected
"""
RENAME_KEYS = """
_real_sizes = _sizes
def _sizes():  # injected: other keys, so base's limits find nothing to compare
    return {k + " (v2)": v for k, v in _real_sizes().items()}
BUDGET = {k + " (v2)": v + 5000 for k, v in BUDGET.items()}
CEILING = {}
"""
PADDING = "\n" + "x" * 2000 + "\n"


def _checkout(root):
    """A checkout with only what the gate reads: the plugin (without the slow
    order-process.json, so the default corpus is two fast examples), the
    reading-budget test with its paths.py, and the source text."""
    if os.path.isdir(root):
        shutil.rmtree(root)
    shutil.copytree(os.path.join(REPO, "plugins"), os.path.join(root, "plugins"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.svg", "*.png"))
    os.remove(os.path.join(root, EXAMPLES_REL, "order-process.json"))
    os.makedirs(os.path.join(root, "tests"))
    os.makedirs(os.path.join(root, "benchmarks"))
    for rel in ("tests/test_reading_budget.py", "tests/paths.py", "benchmarks/bench-text.md"):
        shutil.copyfile(os.path.join(REPO, rel), os.path.join(root, rel))
    return root


def _gate(base, head, *args, reps=1, spec=True, env=None):
    cmd = [sys.executable, GATE, base, head, "--reps", str(reps), *args]
    if spec:
        cmd += ["--spec", os.path.join(head, SPEC_REL)]
    env = dict(os.environ if env is None else env, PYTHONDONTWRITEBYTECODE="1")
    env.pop("GITHUB_STEP_SUMMARY", None)
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    return r.returncode, r.stdout, r.stderr


def _edit(root, rel, edit):
    path = os.path.join(root, rel)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    new = edit(text)
    assert new != text, f"the edit of {rel} changed nothing: update the test"
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)


def _replace(old, new):
    def edit(text):
        assert old in text, f"not found, update the test: {old!r}"
        return text.replace(old, new, 1)
    return edit


def _before_imports(code):
    # right before the first import of archimate-view.py, after its docstring
    return lambda text: text.replace("\nimport ", "\nimport sys\n" + code + "import ", 1)


def _expect(result, code, *needles):
    got, out, err = result
    assert got == code, f"exit {got}, expected {code}\n{out}{err}"
    for n in needles:
        assert n in out, f"{n!r} not in the report:\n{out}"
    return out


def _limit(key):
    return max(BUDGET_TEST.BUDGET[key], BUDGET_TEST.CEILING.get(key, 0))


def test_gate_red_then_green():
    tmp = tempfile.mkdtemp(prefix="perf-compare-test-")
    try:
        base, head = _checkout(os.path.join(tmp, "base")), os.path.join(tmp, "head")

        _checkout(head)
        _expect(_gate(base, head, reps=2), 0, "**Verdict: pass (exit 0)**",
                "| findings: workflow.json | 0 | 0 | 0 |")

        # time: the total, and one spec on its own
        _edit(_checkout(head), VIEW_REL, _before_imports(SLEEP_ON_VIEW))
        _expect(_gate(base, head, reps=2), 1, "slower in total median script time")
        _expect(_gate(base, head, "--min-slowdown", "100", "--spec-floor", "0", reps=2), 1,
                "- workflow.json: head is ")

        # the reading budget: inflated, and inflated with the head's own test bent
        size = os.path.getsize(os.path.join(SKILL, "SKILL.md")) + len(PADDING)
        over = f"- reading budget exceeded: SKILL.md {size:,} B > {_limit('SKILL.md'):,} B"
        _edit(_checkout(head), SKILL_MD_REL, lambda t: t + PADDING)
        _expect(_gate(base, head), 1, over)
        _edit(head, BUDGET_REL, lambda t: t + RAISE_CEILINGS)
        limit = _limit("SKILL.md")
        _expect(_gate(base, head), 1, over,
                f"| reading limit: SKILL.md (B) | {limit:,} | {limit + 5000:,} | +5,000 |")
        _edit(head, BUDGET_REL, lambda t: t + RENAME_KEYS)
        _expect(_gate(base, head), 1, over)
        os.remove(os.path.join(head, BUDGET_REL))
        _expect(_gate(base, head), 1, over)

        # findings: one more, or hidden behind a changed summary line
        _edit(_checkout(head), GEOMETRY_REL, lambda t: t + EXTRA_FINDING)
        _expect(_gate(base, head), 1, "- workflow.json: 1 finding(s) on head, 0 on base")
        _checkout(head)
        _edit(head, CHAIN_REL, _replace("    outside, title_hits, portrait = diagram_checks(spec_r, W, H)\n",
                                        "    outside, title_hits, portrait = diagram_checks(spec_r, W, H)\n"
                                        "    outside = list(outside) + ['injected']\n"))
        _edit(head, CHAIN_REL, _replace('f"{len(outside)} off canvas · ', 'f"{len(outside)} outside · '))
        _expect(_gate(base, head), 1, "- workflow.json: --view exits 1 on head, 0 on base",
                "- workflow.json: head prints no CANVAS line, base does")

        # --start fails on head only
        _edit(_checkout(head), VIEW_REL,
              _before_imports('if "--start" in sys.argv: sys.exit(2)  # injected\n'))
        _expect(_gate(base, head), 1, "- --start exit 2 on head, not on base")

        # the union corpus: a new spec that only head can run (and slowly), and
        # a removed one, block nothing
        _edit(_checkout(head), VIEW_REL, _before_imports(
            'if "--view" in sys.argv and "bench-new.json" in sys.argv:'
            ' __import__("time").sleep(1.0)  # injected\n'))
        shutil.copyfile(os.path.join(head, SPEC_REL), os.path.join(head, "benchmarks", "bench-new.json"))
        os.remove(os.path.join(head, EXAMPLES_REL, "generator-chain.json"))
        base_new = _checkout(os.path.join(tmp, "base-new"))
        _edit(base_new, VIEW_REL, _before_imports(
            'if "bench-new.json" in sys.argv: sys.exit(2)  # injected\n'))
        _expect(_gate(base_new, head, spec=False), 0, "**Verdict: pass (exit 0)**",
                "| findings: bench-new.json | exit 2 | 0 |",
                "| corpus: generator-chain.json | present | removed | not gated |")

        # every break removed: green again
        _checkout(head)
        _expect(_gate(base, head, reps=2), 0, "**Verdict: pass (exit 0)**")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_broken_gate_exits_3():
    tmp = tempfile.mkdtemp(prefix="perf-compare-test-")
    try:
        side = _checkout(os.path.join(tmp, "side"))
        code, out, err = _gate(side, side, "--output", tmp)    # a folder, not a file
        assert code == 3, f"exit {code}\n{out}{err}"
        assert "perf_compare.py: the gate itself broke: " in err, err
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_sigterm_cleans_up():
    if os.name == "nt":            # no SIGTERM handler on Windows
        print("    skipped: no SIGTERM on Windows")
        return
    tmp = tempfile.mkdtemp(prefix="perf-compare-test-")
    try:
        base, head = _checkout(os.path.join(tmp, "base")), _checkout(os.path.join(tmp, "head"))
        _edit(head, VIEW_REL, _before_imports(
            'if "--view" in sys.argv: __import__("time").sleep(30)  # injected\n'))
        gate_tmp = os.path.join(tmp, "gate-tmp")
        os.mkdir(gate_tmp)
        env = dict(os.environ, TMPDIR=gate_tmp, PYTHONDONTWRITEBYTECODE="1")
        p = subprocess.Popen([sys.executable, GATE, base, head, "--reps", "1",
                              "--spec", os.path.join(head, SPEC_REL)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not os.listdir(gate_tmp):
            time.sleep(0.05)
        time.sleep(1.0)            # base's call is long done; head's sleeps
        assert p.poll() is None, "the gate ended before the signal"
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=20)
        assert p.returncode == 143, f"exit {p.returncode} after SIGTERM"
        assert os.listdir(gate_tmp) == [], f"left behind: {os.listdir(gate_tmp)}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_usage_errors_exit_2():
    for args in ([], ["only-one"], [REPO, REPO, "--reps", "0"], [REPO, REPO, "--step-summary"],
                 [REPO, "no-such-folder-or-ref"], [REPO, REPO, "--spec", "missing.json"]):
        env = dict(os.environ)
        env.pop("GITHUB_STEP_SUMMARY", None)
        r = subprocess.run([sys.executable, GATE, *args], capture_output=True, text=True, env=env)
        assert r.returncode == 2, f"{args}: exit {r.returncode}\n{r.stdout}{r.stderr}"
        assert not r.stdout, f"{args}: printed a report on a usage error"


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
