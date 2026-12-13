#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""perf_compare.py — the performance gate: does a change make the kit slower,
push a core doc over its reading limit, or leave more layout findings?

    python3 tools/perf_compare.py BASE HEAD [--reps N] [--spec PATH ...]
                                  [--output FILE] [--step-summary]
                                  [--max-slowdown FRACTION] [--min-slowdown SECONDS]
                                  [--spec-floor SECONDS]

BASE and HEAD are each a checkout folder or a git ref. A ref is checked out
into a temporary worktree of the repo this script lives in, and removed
afterward. Both sides run on the same input. The corpus is the union of both
sides' examples and `benchmarks/bench-*.json` (head's copy where both have
one); a spec that head removed is listed but not gated. Every call runs on a
fresh copy of its spec, in its own temporary folder with its own TMPDIR, so
nothing is written into either checkout and no start clock carries over.

What it measures:

1. Script time: `archimate-view.py <spec> out.svg --view --no-png` on every
   spec, `--reps` times per side. The median per spec, and the total as the
   sum of the medians of the specs that run on both sides.
2. The core docs, as base's `tests/test_reading_budget.py` defines them (its
   `FILES` and its sums), measured on both trees by base's own code. The bytes
   that `--start` and `--view` print are reported without a threshold.
3. The outcome of `--estimate` on `benchmarks/bench-text.md`.
4. Layout findings per spec: the counts on the `GEOMETRY`, `NESTING` and
   `CANVAS` lines of `--view`, its exit code, and its `Metrics:` line.

It prints a Markdown table (base, head, delta), then a verdict. Exit 1
(blocking) when:

- a core doc or sum of head exceeds its limit: base's limit, or head's where
  that is stricter, because the ceilings only ever go down;
- a spec has more findings on head than on base, `--view` exits 1 on head and
  0 on base, head no longer prints a summary line that base prints, or
  `--view`, `--start` or `--estimate` fails on head and not on base;
- head is more than `--max-slowdown` slower in total median time (and at
  least `--min-slowdown` seconds), or on one spec whose base median is at
  least `--spec-floor` seconds.

Exit 0 otherwise, 2 on a usage error, and 3 when the gate itself broke.

The gate is meant for one runner that runs base and head back to back. The
runs are interleaved (base, head, then head, base in the next repetition) and
compared by their medians, because timing noise is real: a loaded machine can
make a 5-second test take 40. Times from two machines or two moments do not
compare.
"""
import argparse
import glob
import importlib.util
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import traceback

sys.dont_write_bytecode = True

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_REL = os.path.join("plugins", "archimate-kit", "skills", "view")
SCRIPT_REL = os.path.join(SKILL_REL, "scripts", "archimate-view.py")
EXAMPLES_REL = os.path.join(SKILL_REL, "references", "examples")
BUDGET_TEST_REL = os.path.join("tests", "test_reading_budget.py")
SOURCE_REL = os.path.join("benchmarks", "bench-text.md")

# Five repetitions: the median of five shrugs off two outliers per spec, and
# five passes over the corpus take about a minute per side on a laptop.
REPS = 5
# Head may be at most 25% slower in total median time. Back-to-back runs of the
# same code on one machine differ by about 1%; 25% stays well clear of that.
# It catches a change that slows the whole corpus by a quarter, not every
# change: a step that doubles in cost but is a small share of the run time
# can stay below it in total (the per-spec check narrows that gap).
MAX_SLOWDOWN = 0.25
# ... and the total must also be at least half a second slower. On a corpus of
# tiny specs, Python's start-up jitter alone exceeds 25%; on the default
# corpus (about 12 s per pass) the 25% is the binding limit.
MIN_SLOWDOWN_SECONDS = 0.5
# The same 25% also applies per spec, but only to a spec whose base median is
# at least a second: below that, start-up noise dominates a single spec.
SPEC_FLOOR_SECONDS = 1.0
# One call of the script. The slowest spec takes about 6 s; a call that runs
# ten times longer hangs, and its side skips the remaining repetitions.
CALL_TIMEOUT = 60
# The exit code after SIGTERM (128 + 15), as a shell reports it.
SIGTERM_EXIT = 143

SUMMARY_RES = {
    "GEOMETRY": re.compile(r"^GEOMETRY\s+(\d+) finding", re.M),
    "NESTING": re.compile(r"^NESTING\s+(\d+) open", re.M),
    "CANVAS": re.compile(r"^CANVAS\s+(\d+) off canvas · (\d+) on the title · "
                         r"portrait: (yes|no)", re.M),
}
METRICS_RE = re.compile(r"^Metrics:\s+(.*)$", re.M)
ESTIMATE_RE = re.compile(r"~(\d+) s to the diagram, ~(\d+) s to embedding")
# The counts of the Metrics line that the table sums over the corpus.
METRICS_COUNTS = (("crossings", r"(\d+) crossings?"),
                  ("lines through boxes", r"(\d+) lines? through box"),
                  ("overlapping box pairs", r"(\d+) overlapping box pairs?"),
                  ("straight lines", r"(\d+)/\d+ straight"))
TIMED_OUT = "timed out"


class UsageError(Exception):
    pass


def _plural(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


# ── checkouts ─────────────────────────────────────────────────────────────

class Checkout:
    """A side of the comparison: a folder, or a ref in a temporary worktree."""

    def __init__(self, arg, label):
        self.arg, self.label, self.worktree = arg, label, None
        if os.path.isdir(arg):
            self.root = os.path.abspath(arg)
            self.name = arg
        else:
            self.root = self._add_worktree(arg)
            self.name = f"{arg} ({self.sha[:12]})"
        if not os.path.isfile(os.path.join(self.root, SCRIPT_REL)):
            self.close()
            raise UsageError(f"{label} {arg}: no {SCRIPT_REL} in it")

    def _add_worktree(self, ref):
        try:
            sha = subprocess.run(["git", "-C", REPO, "rev-parse", "--verify", "--quiet",
                                  ref + "^{commit}"], capture_output=True, text=True)
        except OSError as e:
            raise UsageError(f"{self.label} {ref}: git could not run ({e})")
        if sha.returncode:
            raise UsageError(f"{self.label} {ref}: neither a folder nor a git ref in {REPO}")
        self.sha = sha.stdout.strip()
        self.worktree = tempfile.mkdtemp(prefix=f"perf-{self.label}-")
        r = subprocess.run(["git", "-C", REPO, "worktree", "add", "--detach", "--quiet",
                            self.worktree, self.sha], capture_output=True, text=True)
        if r.returncode:
            shutil.rmtree(self.worktree, ignore_errors=True)
            self.worktree = None
            raise UsageError(f"{self.label} {ref}: git worktree add failed: {r.stderr.strip()}")
        return self.worktree

    def close(self):
        if self.worktree:
            subprocess.run(["git", "-C", REPO, "worktree", "remove", "--force", self.worktree],
                           capture_output=True)
            shutil.rmtree(self.worktree, ignore_errors=True)
            self.worktree = None


def default_corpus(root):
    """The bundled examples and the bench specs, by file name: what a user
    renders first, and the specs built to span the sizes the layout must handle."""
    paths = (sorted(glob.glob(os.path.join(root, EXAMPLES_REL, "*.json")))
             + sorted(glob.glob(os.path.join(root, "benchmarks", "bench-*.json"))))
    return {os.path.basename(p): p for p in paths}


def union_corpus(base, head):
    """Return (specs to gate, names that head removed). A spec in both corpora
    runs from head's copy; a spec only in base is listed, not gated."""
    b, h = default_corpus(base.root), default_corpus(head.root)
    removed = sorted(n for n in b if n not in h)
    return list(h.values()), removed


# ── running the script ────────────────────────────────────────────────────

def clean_env(tmpdir):
    """The environment for one call: no metrics hook, a private TMPDIR (the start
    clock and the chain's PNG live there), and a fixed encoding so the byte
    counts do not depend on the console. HOME is left alone."""
    env = dict(os.environ)
    for key in ("ARCHIMATE_METRICS_LOG", "ARCHIMATE_METING", "ARCHIMATE_RUN"):
        env.pop(key, None)
    env.update(TMPDIR=tmpdir, TEMP=tmpdir, TMP=tmpdir, PYTHONDONTWRITEBYTECODE="1",
               PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    return env


def run_script(checkout, args, files=()):
    """Run archimate-view.py of `checkout` in a fresh folder holding copies of
    `files`. Return (exit code or TIMED_OUT, stdout bytes, seconds)."""
    work = tempfile.mkdtemp(prefix="perf-call-")
    try:
        tmp = os.path.join(work, "tmp")
        os.mkdir(tmp)
        for f in files:
            shutil.copyfile(f, os.path.join(work, os.path.basename(f)))
        start = time.perf_counter()
        try:
            r = subprocess.run([sys.executable, os.path.join(checkout.root, SCRIPT_REL), *args],
                               cwd=work, env=clean_env(tmp), capture_output=True,
                               timeout=CALL_TIMEOUT)
        except subprocess.TimeoutExpired:
            return TIMED_OUT, b"", float(CALL_TIMEOUT)
        return r.returncode, r.stdout, time.perf_counter() - start
    finally:
        shutil.rmtree(work, ignore_errors=True)


def parse_view(code, out):
    """The summary of one `--view` call: exit code, the summary lines it printed,
    the findings on them, the Metrics line and the output size."""
    text = out.decode("utf-8", "replace")
    found = {k: r.search(text) for k, r in SUMMARY_RES.items()}
    findings = None
    if code in (0, 1) and found["GEOMETRY"]:
        findings = int(found["GEOMETRY"].group(1))
        if found["NESTING"]:
            findings += int(found["NESTING"].group(1))
        c = found["CANVAS"]
        if c:
            findings += int(c.group(1)) + int(c.group(2)) + (c.group(3) == "yes")
    m = METRICS_RE.search(text)
    return {"exit": code, "findings": findings, "lines": {k for k, v in found.items() if v},
            "metrics": m.group(1).strip() if m else None, "bytes": len(out)}


def _failed(entry):
    """Why `--view` failed on this side, or None: a timeout, exit 2, or no
    GEOMETRY line."""
    view = entry["view"]
    if entry["timed_out"]:
        return TIMED_OUT
    if view is None or view["findings"] is None:
        return f"exit {view['exit'] if view else '?'}"
    return None


def measure_corpus(sides, corpus, reps):
    """Run `--view` on every spec, interleaved: base then head in odd
    repetitions, head then base in even ones. After a timeout, that side skips
    the spec's remaining repetitions. Return per side {spec: entry}."""
    result = {s.label: {os.path.basename(p): {"times": [], "view": None, "timed_out": False,
                                              "exits": set()} for p in corpus}
              for s in sides}
    for rep in range(reps):
        order = sides if rep % 2 == 0 else sides[::-1]
        for spec in corpus:
            name = os.path.basename(spec)
            for side in order:
                entry = result[side.label][name]
                if entry["timed_out"]:
                    continue
                code, out, secs = run_script(side, [name, "out.svg", "--view", "--no-png"],
                                             [spec])
                if code == TIMED_OUT:
                    entry["timed_out"] = True
                    continue
                entry["times"].append(secs)
                entry["exits"].add(code)
                if entry["view"] is None:
                    entry["view"] = parse_view(code, out)
    return result


def measure_start(side, source):
    """`--start` and `--estimate` on the source text: (start bytes, estimate,
    failure). The failure names the call that timed out or exited 2."""
    name = os.path.basename(source)
    code, out, _ = run_script(side, ["--start", name], [source])
    if code not in (0, 1):
        return None, None, f"--start {code if code == TIMED_OUT else f'exit {code}'}"
    start_bytes = len(out)
    code, out, _ = run_script(side, ["--estimate", name], [source])
    m = ESTIMATE_RE.search(out.decode("utf-8", "replace")) if code == 0 else None
    if not m:
        what = code if code == TIMED_OUT else f"exit {code}"
        return start_bytes, None, f"--estimate {what}" + (", no estimate" if code == 0 else "")
    return start_bytes, (int(m.group(1)), int(m.group(2))), None


# ── the reading budget, from base's own test ──────────────────────────────

class _PathMissingIsZero:
    """`os.path` for the budget test, where a missing file measures 0 bytes:
    a core doc that head deletes must not crash the measurement."""

    def __getattr__(self, name):
        return getattr(os.path, name)

    @staticmethod
    def getsize(path):
        return os.path.getsize(path) if os.path.isfile(path) else 0


class _OsMissingIsZero:
    path = _PathMissingIsZero()

    def __getattr__(self, name):
        return getattr(os, name)


def load_budget_test(side):
    """Load `tests/test_reading_budget.py` of the checkout. Return (module, note):
    (None, None) without the test, (None, note) when it does not load."""
    path = os.path.join(side.root, BUDGET_TEST_REL)
    if not os.path.isfile(path):
        return None, None
    saved_path, saved_paths = list(sys.path), sys.modules.pop("paths", None)
    sys.path.insert(0, os.path.dirname(path))
    try:
        spec = importlib.util.spec_from_file_location(f"reading_budget_{side.label}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        limits(module)
        return module, None
    except Exception as e:    # a broken test in head must not break the gate
        return None, f"{side.label}'s {BUDGET_TEST_REL} does not load: {type(e).__name__}: {e}"
    finally:
        sys.path[:] = saved_path
        sys.modules.pop("paths", None)
        if saved_paths is not None:
            sys.modules["paths"] = saved_paths


def limits(module):
    """The limit per key, as the test enforces it: the larger of BUDGET and CEILING."""
    return {k: max(v, module.CEILING.get(k, 0)) for k, v in module.BUDGET.items()}


def sizes_of(module, side):
    """The sizes of `side`'s core docs, measured by `module`'s own `_sizes()`."""
    module.SKILL = os.path.join(side.root, SKILL_REL)
    module.os = _OsMissingIsZero()
    try:
        return module._sizes()
    finally:
        module.os = os


# ── the report ────────────────────────────────────────────────────────────

def _fmt(v, digits=0):
    if v is None:
        return "n/a"
    if isinstance(v, str):
        return v
    text = f"{v:,.{digits}f}" if isinstance(v, float) else f"{v:,}"
    return text.lstrip("-") if float(text.replace(",", "")) == 0 else text


def _delta(b, h, digits=0, percent=False):
    if not isinstance(b, (int, float)) or not isinstance(h, (int, float)):
        return "n/a"
    d = h - b
    text = f"{d:+,.{digits}f}" if isinstance(d, float) else f"{d:+,}"
    if float(text.replace(",", "")) == 0:
        text = text[1:]
    if percent and b:
        p = f"{d / b:+.1%}"
        text += f" ({p[1:] if float(p[:-1]) == 0 else p})"
    return text


def compare(base, head, corpus, removed, reps, max_slowdown, min_slowdown, spec_floor):
    """Measure both sides; return (table lines, blocking reasons, notes)."""
    sides = [base, head]
    rows, blocking, notes = [], [], []

    def row(measure, b, h, digits=0, percent=False):
        rows.append((measure, _fmt(b, digits), _fmt(h, digits), _delta(b, h, digits, percent)))

    runs = measure_corpus(sides, corpus, reps)
    names = [os.path.basename(p) for p in corpus]
    failed = {k: {n: _failed(runs[k][n]) for n in names} for k in runs}
    both_ok = [n for n in names if not failed["base"][n] and not failed["head"][n]]

    # 1. script time, over the specs that run on both sides
    median = {k: {n: statistics.median(runs[k][n]["times"]) for n in both_ok} for k in runs}
    total = {k: sum(v.values()) for k, v in median.items()}
    row(f"script time, total of medians (s, {_plural(reps, 'rep')})",
        total["base"], total["head"], 2, True)
    for n in names:
        b, h = (failed[k][n] or statistics.median(runs[k][n]["times"]) for k in ("base", "head"))
        row(f"script time: {n} (s)", b, h, 2, True)
    slower = total["head"] - total["base"]
    if total["base"] and slower > max_slowdown * total["base"] and slower >= min_slowdown:
        blocking.append(f"head is {slower / total['base']:.0%} slower in total median script time "
                        f"({total['base']:.2f} s → {total['head']:.2f} s; the limit is "
                        f"{max_slowdown:.0%} and at least {min_slowdown} s)")
    for n in both_ok:
        b, h = median["base"][n], median["head"][n]
        if b >= spec_floor and h - b > max_slowdown * b:
            blocking.append(f"{n}: head is {(h - b) / b:.0%} slower ({b:.2f} s → {h:.2f} s; the "
                            f"limit is {max_slowdown:.0%} for a spec of at least {spec_floor} s)")
    for n in removed:
        rows.append((f"corpus: {n}", "present", "removed", "not gated"))

    # 2. the core docs, measured on both trees by base's test
    module, limit, note = {}, {}, {}
    for s in sides:
        module[s.label], note[s.label] = load_budget_test(s)
        if note[s.label]:
            notes.append(note[s.label])
    ref = module["base"] or module["head"]
    if ref is None:
        notes.append(f"neither side has a loadable {BUDGET_TEST_REL}: the core docs were not checked")
    else:
        if module["base"] is None:
            notes.append(f"base has no {BUDGET_TEST_REL}: head's own limits apply")
        size = {s.label: sizes_of(ref, s) for s in sides}
        limit = {k: limits(m) for k, m in module.items() if m}
        applied = dict(limits(ref))
        if module["base"] and module["head"]:
            for k, v in limit["head"].items():
                if k in applied:
                    if v != applied[k]:
                        row(f"reading limit: {k} (B)", applied[k], v)
                    applied[k] = min(applied[k], v)
        for k in size["head"]:
            row(f"reading: {k} (B)", size["base"][k], size["head"][k])
        over = [f"{k} {size['head'][k]:,} B > {applied[k]:,} B" for k in size["head"]
                if k in applied and size["head"][k] > applied[k]]
        if over:
            blocking.append("reading budget exceeded: " + "; ".join(over))

    # 3. --start and --estimate on the source text, from head
    source = os.path.join(head.root, SOURCE_REL)
    if not os.path.isfile(source):
        source = os.path.join(base.root, SOURCE_REL)
    start = {s.label: measure_start(s, source) if os.path.isfile(source) else (None, None, None)
             for s in sides}
    if start["head"][2] and not start["base"][2]:
        blocking.append(f"{start['head'][2]} on head, not on base")
    elif start["head"][2]:
        notes.append(f"{start['head'][2]} on both sides")
    view_bytes = {k: sum(runs[k][n]["view"]["bytes"] for n in both_ok) for k in runs}
    row("output: --start (B, no threshold)", start["base"][0], start["head"][0])
    row("output: --view, all specs (B, no threshold)", view_bytes["base"], view_bytes["head"])
    est = {k: v[1] for k, v in start.items()}
    fmt_est = {k: (f"~{v[0]} s / ~{v[1]} s" if v else "n/a") for k, v in est.items()}
    rows.append(("--estimate: diagram / embedding", fmt_est["base"], fmt_est["head"],
                 "same" if est["base"] == est["head"] else
                 (_delta(est["base"][0], est["head"][0]) + " s / "
                  + _delta(est["base"][1], est["head"][1]) + " s"
                  if est["base"] and est["head"] else "n/a")))

    # 4. layout findings and the exit code of --view
    for n in names:
        vb, vh = runs["base"][n]["view"], runs["head"][n]["view"]
        fb, fh = failed["base"][n], failed["head"][n]
        row(f"findings: {n}", fb or vb["findings"], fh or vh["findings"])
        if fh and fb:
            notes.append(f"{n}: --view fails on both sides (base {fb}, head {fh})")
            continue
        if fh:
            blocking.append(f"{n}: --view fails on head ({fh}), not on base")
            continue
        if fb:
            continue                       # a spec that only head can run
        if vh["findings"] > vb["findings"]:
            blocking.append(f"{n}: {vh['findings']} finding(s) on head, {vb['findings']} on base")
        if 1 in runs["head"][n]["exits"] and runs["base"][n]["exits"] == {0}:
            blocking.append(f"{n}: --view exits 1 on head, 0 on base")
        for line in sorted(vb["lines"] - vh["lines"]):
            blocking.append(f"{n}: head prints no {line} line, base does")
        if vb["metrics"] != vh["metrics"]:
            notes.append(f"{n}: Metrics line changed\n  base: {vb['metrics']}\n"
                         f"  head: {vh['metrics']}")
    for label, pattern in METRICS_COUNTS:
        sums = {}
        for k in runs:
            values = [re.search(pattern, runs[k][n]["view"]["metrics"] or "") for n in both_ok]
            sums[k] = sum(int(m.group(1)) for m in values) if all(values) else None
        row(f"metrics: {label}, all specs", sums["base"], sums["head"])

    lines = ["| measure | base | head | delta |", "|---|---:|---:|---:|"]
    lines += [f"| {m} | {b} | {h} | {d} |" for m, b, h, d in rows]
    return lines, blocking, notes


def report(base, head, table, blocking, notes, n_specs):
    out = ["## Performance gate", "",
           f"base `{base.name}` · head `{head.name}` · {_plural(n_specs, 'spec')}", ""]
    out += table + [""]
    if blocking:
        out.append("**Verdict: blocking (exit 1)**")
        out += [f"- {b}" for b in blocking]
    else:
        out.append("**Verdict: pass (exit 0)**")
    if notes:
        out += ["", "Notes:", "", "```text"] + notes + ["```"]
    return "\n".join(out) + "\n"


def parse_args(argv):
    p = argparse.ArgumentParser(prog="perf_compare.py",
                                description="Compare the kit's speed, core docs and layout "
                                            "findings between two checkouts.")
    p.add_argument("base", help="the base: a checkout folder or a git ref")
    p.add_argument("head", help="the head: a checkout folder or a git ref")
    p.add_argument("--reps", type=int, default=REPS,
                   help=f"repetitions per spec and side (default {REPS})")
    p.add_argument("--spec", action="append", metavar="PATH",
                   help="a spec for the corpus, repeatable (default: the examples and "
                        "benchmarks/bench-*.json of both sides)")
    p.add_argument("--output", metavar="FILE", help="also write the report to FILE")
    p.add_argument("--step-summary", action="store_true",
                   help="also append the report to $GITHUB_STEP_SUMMARY")
    p.add_argument("--max-slowdown", type=float, default=MAX_SLOWDOWN, metavar="FRACTION",
                   help=f"blocking slowdown, in total and per spec (default {MAX_SLOWDOWN})")
    p.add_argument("--min-slowdown", type=float, default=MIN_SLOWDOWN_SECONDS, metavar="SECONDS",
                   help=f"a total slowdown below this many seconds never blocks "
                        f"(default {MIN_SLOWDOWN_SECONDS})")
    p.add_argument("--spec-floor", type=float, default=SPEC_FLOOR_SECONDS, metavar="SECONDS",
                   help=f"the per-spec check applies from this base median on "
                        f"(default {SPEC_FLOOR_SECONDS})")
    try:
        args = p.parse_args(argv)
    except SystemExit as e:      # argparse has printed its message (exit 2) or the help (0)
        if e.code:
            raise UsageError("") from None
        raise
    if args.reps < 1:
        raise UsageError("--reps must be at least 1")
    if min(args.max_slowdown, args.min_slowdown, args.spec_floor) < 0:
        raise UsageError("--max-slowdown, --min-slowdown and --spec-floor must not be negative")
    if args.step_summary and not os.environ.get("GITHUB_STEP_SUMMARY"):
        raise UsageError("--step-summary needs $GITHUB_STEP_SUMMARY")
    return args


def _on_sigterm(_signum, _frame):
    # raise SystemExit, so the `finally` blocks remove the worktrees and temp folders
    sys.exit(SIGTERM_EXIT)


def main(argv=None):
    signal.signal(signal.SIGTERM, _on_sigterm)
    sides = []
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
        sides.append(Checkout(args.base, "base"))
        sides.append(Checkout(args.head, "head"))
        base, head = sides
        if args.spec:
            corpus, removed = [os.path.abspath(s) for s in args.spec], []
            missing = [s for s in corpus if not os.path.isfile(s)]
            if missing:
                raise UsageError("spec not found: " + ", ".join(missing))
        else:
            corpus, removed = union_corpus(base, head)
            if not corpus:
                raise UsageError("empty corpus")
        table, blocking, notes = compare(base, head, corpus, removed, args.reps,
                                         args.max_slowdown, args.min_slowdown, args.spec_floor)
        text = report(base, head, table, blocking, notes, len(corpus))
        print(text, end="")
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(text)
        if args.step_summary:
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
                f.write(text)
        return 1 if blocking else 0
    except UsageError as e:
        if str(e):
            print(f"perf_compare.py: {e}", file=sys.stderr)
        return 2
    except Exception as e:      # anything else: the gate itself broke, not the change
        print(f"perf_compare.py: the gate itself broke: {type(e).__name__}: {e}", file=sys.stderr)
        traceback.print_exc()
        return 3
    finally:
        for side in sides:
            side.close()


if __name__ == "__main__":
    sys.exit(main())
