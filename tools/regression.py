#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""regression.py — the regression suite from MAINTAINING.md, runnable, with asserts.

Why this exists: the regression suite used to be a shell block in MAINTAINING.md,
and part of it only printed numbers that a human had to compare (the PlantUML
counts, the exit code per chain run, the bench.py columns). This script
runs the same steps, checks every expected value itself, and ends with a
single summary. It is the source of the expected values; MAINTAINING.md refers
to it.

    python3 tools/regression.py           # the full suite
    python3 tools/regression.py --fast    # without test_harness.py, test_chain.py,
                                          # test_metrics_hook.py and the chain on the corpus
    python3 tools/regression.py --serial  # one step at a time, as before

Run it from anywhere; the script finds the repo root itself. Exit 0 = all
green, 1 = at least one step fails, 2 = an unknown option. Stdlib only, no network.

The steps run side by side, one per CPU (`REGRESSION_JOBS` overrides the
number): they are independent processes, and the suite took 5 to 8 minutes
one after the other. Each step gets its own `TMPDIR`, because the scripts
write a few files under a fixed name in the temp folder (the `--doctor`
diagram, the clock file, the chain PNG) and two steps must not share them.
The longest steps start first, so they do not end up last in the queue;
`--serial` keeps the order of this file. Lines appear as steps finish.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(REPO, "plugins", "archimate-kit", "skills", "view")
S = os.path.join(SKILL, "scripts")
V = os.path.join(SKILL, "references", "examples")
T = os.path.join(REPO, "tests")
PY = sys.executable
GEN = os.path.join(S, "archimate-view.py")

if any(a in ("-h", "--help") for a in sys.argv[1:]):
    print(__doc__[__doc__.index("    python3 tools/regression.py "):__doc__.index("\nThe steps run")].rstrip())
    sys.exit(0)
_unknown = [a for a in sys.argv[1:] if a not in ("--fast", "--serial")]
if _unknown:
    print(f"regression.py: unknown option '{_unknown[0]}' (known: --fast, --serial, --help)",
          file=sys.stderr)
    sys.exit(2)
FAST = "--fast" in sys.argv[1:]
_jobs = os.environ.get("REGRESSION_JOBS") or str(os.cpu_count() or 1)
if not _jobs.isdigit() or int(_jobs) < 1:
    sys.exit(f"REGRESSION_JOBS must be a positive whole number, not {_jobs!r}")
JOBS = 1 if "--serial" in sys.argv[1:] else int(_jobs)
# Longest first (seconds, measured serially on 12 cores); the rest keep file order.
LONGEST = ("test_harness.py", "test_chain.py", "test_metrics_hook.py", "test_flags.py", "1d ", "6 ")

# The corpus for the chain (MAINTAINING.md step 1d): eleven specs, all exit 0.
CHAIN_CORPUS = [os.path.join(V, n) for n in ("generator-chain", "workflow", "order-process")] + [
    os.path.join(REPO, "docs", n) for n in ("structure", "rollout", "route-check", "responsibilities")
] + [os.path.join(REPO, "benchmarks", "bench-" + n)
     for n in ("floor", "median", "label-dense", "crossing-dense")]

SLOW = {"test_chain.py", "test_metrics_hook.py", "test_harness.py"}

results = []
steps = []                   # (name, fn), run by main()
_local = threading.local()   # the TMPDIR of the step running in this thread
_print_lock = threading.Lock()


class StepFailure(Exception):
    pass


def run_cmd(args, expected=(0,), cwd=REPO):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    if getattr(_local, "tmpdir", None):
        env["TMPDIR"] = _local.tmpdir
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env)
    if r.returncode not in expected:
        tail = (r.stdout + r.stderr).strip().splitlines()[-15:]
        raise StepFailure(f"{' '.join(os.path.relpath(a, REPO) if os.path.isabs(a) else a for a in args)}"
                   f" → exit {r.returncode}, expected {'/'.join(map(str, expected))}\n      "
                   + "\n      ".join(tail))
    return r


def step(name):
    def wrap(fn):
        steps.append((name, fn))
        return fn
    return wrap


def _run_step(name, fn):
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="regression-", ignore_cleanup_errors=True) as tmp:
        _local.tmpdir = tmp
        try:
            detail = fn() or ""
            result = (name, True, time.monotonic() - start, detail)
            line = f"ok    {name}  ({result[2]:.1f} s) {detail}"
        except (StepFailure, AssertionError) as e:
            result = (name, False, time.monotonic() - start, str(e))
            line = f"FAIL  {name}\n      {e}"
        except Exception as e:   # a bug in the step itself still counts as red
            tail = traceback.format_exc().strip().splitlines()[-6:]
            result = (name, False, time.monotonic() - start, repr(e))
            line = f"FAIL  {name} (unexpected error)\n      " + "\n      ".join(tail)
        finally:
            _local.tmpdir = None
    with _print_lock:
        results.append(result)
        print(line, flush=True)


def skip(name, reason):
    results.append((name, None, 0.0, reason))
    print(f"--    {name}: skipped ({reason})", flush=True)


# ---- 1. the finished example specs: model valid, geometry clean, nesting passes
@step("1   examples: --validate, geometry and nesting")
def _():
    for n in ("generator-chain", "workflow"):
        f = os.path.join(V, n + ".json")
        run_cmd([PY, GEN, f, "--validate"])
        run_cmd([PY, GEN, f, "--check-geometry"])
        run_cmd([PY, GEN, f, "--check-nesting"])


# ---- 1b. bare practice spec: model valid, nesting passes (geometry should be red)
@step("1b  order-process: --validate and nesting")
def _():
    f = os.path.join(V, "order-process.json")
    run_cmd([PY, GEN, f, "--validate"])
    run_cmd([PY, GEN, f, "--check-nesting"])


# ---- 1c. PlantUML lossless — checked in test_golden.py (39/47/30 + golden)

# ---- 1d. the chain on the whole corpus, with an explicit target path in a temp dir
if FAST:
    skip("1d  chain on 11 specs", "--fast")
else:
    @step("1d  chain on 11 specs, all exit 0")
    def _():
        with tempfile.TemporaryDirectory() as t:
            for f in CHAIN_CORPUS:
                run_cmd([PY, GEN, f + ".json", os.path.join(t, os.path.basename(f) + ".svg"), "--chain"])
        return f"{len(CHAIN_CORPUS)} specs"


# ---- 2. all test scripts
for script in sorted(os.path.join(T, n) for n in os.listdir(T) if n.startswith("test_") and n.endswith(".py")) + [
        os.path.join(REPO, "benchmarks", "test_harness.py")]:
    name = os.path.basename(script)
    if FAST and name in SLOW:
        skip(f"2   {name}", "--fast")
        continue

    @step(f"2   {name}")
    def _(script=script):
        r = run_cmd([PY, script])
        summary_lines = [l for l in r.stdout.splitlines() if "passed" in l]
        assert summary_lines, f"no 'passed' line in the output of {os.path.basename(script)}"
        return summary_lines[-1].strip()


# ---- 3. the environment as a whole: usable (0) or no visual check (1), never 2
@step("3   archimate-view.py --doctor: exit 0 or 1")
def _():
    r = run_cmd([PY, GEN, "--doctor"], expected=(0, 1))
    return f"exit {r.returncode}"


# ---- 4. no references to the source environment
@step("4   leak_check.py")
def _():
    r = run_cmd([PY, os.path.join(REPO, "tools", "leak_check.py"), REPO])
    # which patterns ran: without the owner's private file, only the structural ones
    ran = next((l for l in r.stdout.splitlines() if l.startswith("patterns: ")), "")
    # The private repo (the one that still holds benchmarks/register.md) is where the named
    # patterns matter most: there a run without the owner's file is red, not a note.
    # The public tree has no register.md, so a contributor runs on the structural patterns.
    if os.path.exists(os.path.join(REPO, "benchmarks", "register.md")):
        m = re.search(r"(\d+) private pattern\(s\) from", ran)
        assert m and int(m.group(1)) > 0, (
            f"{ran}; this is the private repo (benchmarks/register.md exists), so the private "
            f"pattern file is required, with at least one pattern: see MAINTAINING.md, "
            f"\"The leak check\"")
    return ran


# ---- 4b. the manifests (only if the claude CLI is present)
if shutil.which("claude"):
    @step("4b  claude plugin validate (manifests and skills)")
    def _():
        for target in (".", "plugins/archimate-kit/.claude-plugin/plugin.json",
                     "plugins/archimate-kit/skills"):
            run_cmd(["claude", "plugin", "validate", target, "--strict"])
else:
    skip("4b  claude plugin validate", "claude CLI not found")


# ---- 5. our own diagrams meet our own standard
@step("5   docs/structure and docs/rollout: --validate and geometry")
def _():
    for n in ("structure", "rollout"):
        f = os.path.join(REPO, "docs", n + ".json")
        run_cmd([PY, GEN, f, "--validate"])
        run_cmd([PY, GEN, f, "--check-geometry"])


# ---- 6. the corpus in numbers: columns `bare` and `now` are 0 everywhere
if FAST:
    skip("6   bench.py: bare and now 0 everywhere", "--fast")
else:
    @step("6   bench.py: bare and now 0 everywhere")
    def _():
        r = run_cmd([PY, os.path.join(REPO, "benchmarks", "bench.py"), "--json"])
        measurements = json.loads(r.stdout)
        red = [f"{m['spec']} {col}={m[col]['total']}" for m in measurements
               for col in ("bare", "now") if m.get(col) and m[col].get("total")]
        assert not red, "findings in the corpus: " + ", ".join(red)
        return f"{len(measurements)} specs"


# ---- 6b. the bare specs are still bare, in the git history too
@step("6b  bench.py --bare-check")
def _():
    run_cmd([PY, os.path.join(REPO, "benchmarks", "bench.py"), "--bare-check"])


def main():
    start = time.monotonic()
    def rank(item):
        hits = [i for i, n in enumerate(LONGEST) if n in item[0]]
        return hits[0] if hits else len(LONGEST)
    order = steps if JOBS == 1 else sorted(steps, key=rank)
    pool = ThreadPoolExecutor(max_workers=JOBS)
    try:
        for future in [pool.submit(_run_step, name, fn) for name, fn in order]:
            future.result()
    except BaseException:   # Ctrl-C: drop the queued steps instead of running them all
        pool.shutdown(wait=False, cancel_futures=True)
        raise
    pool.shutdown()
    wall = time.monotonic() - start
    passed = sum(1 for _, ok, _, _ in results if ok)
    failed = [n for n, ok, _, _ in results if ok is False]
    skipped = sum(1 for _, ok, _, _ in results if ok is None)
    total = sum(d for _, _, d, _ in results)
    print(f"\nregression suite: {passed} green, {len(failed)} red, {skipped} skipped"
          f" — {wall:.0f} s ({total:.0f} s summed, {max(1, JOBS)} at a time)")
    for n in failed:
        print(f"  red: {n}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
