#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_chain.py — regression test for `archimate-view.py --chain`.

Why this exists: the chain does in one process what five or six standalone
scripts used to do, and must give exactly the same answer, plus three diagram
checks that exist nowhere else. What this guards: the chain counts match the
standalone scripts (parity), the exit codes 0/1/2 mean what they say (exit 1 is
never a usage error or a bug), the report stays small, and the standalone
scripts still do what they did.

The calls run as subprocesses with an explicitly built environment (the
surrounding session may have set `ARCHIMATE_METRICS_LOG` itself) and their own
`TMPDIR`, so that this test's PNGs end up in a directory of their own. Every
call gets an explicit target path in a temporary directory: `--chain` without
a target path overwrites the committed diagram next to the spec. Only the
cases with a stubbed rasterizer, and those that call `findings()` themselves,
run in-process; they load the scripts fresh each time (otherwise `sys.modules`
holds on to a stale generator).

    python3 tests/test_chain.py

Exit 0 = the chain does what the spec says.
"""
import atexit
import contextlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401
GENERATOR = os.path.join(HERE, "archimate-view.py")
CHECKER = (os.path.join(HERE, "archimate-view.py"), "--check-geometry")
NESTING = (os.path.join(HERE, "archimate-view.py"), "--check-nesting")
EXAMPLES = os.path.join(SKILL, "references", "examples")

# the eleven bundled specs, in the order of the regression set
SPECS = {
    "generator-chain": os.path.join(EXAMPLES, "generator-chain.json"),
    "workflow": os.path.join(EXAMPLES, "workflow.json"),
    "order-process": os.path.join(EXAMPLES, "order-process.json"),
    "structure": os.path.join(REPO, "docs", "structure.json"),
    "rollout": os.path.join(REPO, "docs", "rollout.json"),
    "route-check": os.path.join(REPO, "docs", "route-check.json"),
    # the responsibilities diagram as it was up to 0.14.0, with five manual routes
    # (test fixture)
    "responsibilities": os.path.join(TESTDATA, "responsibilities-routes.json"),
    "bench-floor": os.path.join(REPO, "benchmarks", "bench-floor.json"),
    "bench-median": os.path.join(REPO, "benchmarks", "bench-median.json"),
    "bench-label-dense": os.path.join(REPO, "benchmarks", "bench-label-dense.json"),
    "bench-crossing-dense": os.path.join(REPO, "benchmarks", "bench-crossing-dense.json"),
}
GREEN = ["generator-chain", "workflow", "structure", "rollout", "route-check", "responsibilities"]
# Since arrow spreading, compaction and annealing, the whole corpus, including
# the bare order-process and the bare benches, gives 0 findings. A spec listed
# here with a count expects exit 1 with exactly that many findings.
FINDINGS = {}

# One working directory for the whole test; each case gets a subdirectory of
# its own in it.
_WORK = tempfile.mkdtemp(prefix="chain-test-")
atexit.register(shutil.rmtree, _WORK, ignore_errors=True)
_counter = [0]
_CACHE = {}

# The bare specs with `layout: row`: the 1D layout from before the 2D
# autolayout. Since then a bare spec gets a diagram with hardly any findings;
# the cases that need the old, red or portrait diagram (width, metrics line,
# metrics hook, soft signals, portrait, cap per category) run on such a copy.
EXTRA = {}
for _name in ("order-process", "bench-floor", "bench-crossing-dense"):
    with open(SPECS[_name], encoding="utf-8") as _f:
        _s = json.load(_f)
    _s["layout"] = "row"
    EXTRA[_name + "-1d"] = os.path.join(_WORK, _name + ".json")
    with open(EXTRA[_name + "-1d"], "w", encoding="utf-8") as _f:
        json.dump(_s, _f)
ORDER_PROCESS_1D = EXTRA["order-process-1d"]


def _case_dir():
    """Return a fresh subdirectory of the working directory, containing an
    empty `tmp` (the `TMPDIR` of the subprocesses: their PNGs end up there)."""
    _counter[0] += 1
    case_dir = os.path.join(_WORK, f"case{_counter[0]}")
    os.makedirs(os.path.join(case_dir, "tmp"))
    return case_dir


def _environment(tmpdir, **extra):
    """Return this test's environment without any `ARCHIMATE_*`, with its own
    `TMPDIR`."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("ARCHIMATE_")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["TMPDIR"] = tmpdir
    env.update(extra)
    return env


def _command(script, args):
    """`script` is a path, or (path, mode flag) for a mode of archimate-view.py."""
    if isinstance(script, tuple):
        return [sys.executable, script[0], *args, *script[1:]]
    return [sys.executable, script, *args]


def _run(script, args, cwd, **extra):
    tmp = os.path.join(cwd, "tmp")
    os.makedirs(tmp, exist_ok=True)
    return subprocess.run(_command(script, args), cwd=cwd,
                          env=_environment(tmp, **extra), capture_output=True,
                          text=True, timeout=120)


def _chain(spec, *flags, target=None, cwd=None, **extra):
    """Run `archimate-view.py spec --chain` with an explicit target path in
    `cwd`."""
    cwd = cwd or _case_dir()
    target = target or os.path.join(cwd, "diagram.svg")
    return _run(GENERATOR, [spec, target, "--chain"] + list(flags), cwd, **extra)


def _read_log(log_path):
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf-8") as f:
        return [json.loads(r) for r in f.read().splitlines() if r.strip()]


def _corpus(name):
    """Run the chain on one bundled spec, with `--no-png` and the metrics
    hook on; cached, because several cases look at the same eleven runs."""
    if name not in _CACHE:
        cwd = _case_dir()
        log = os.path.join(cwd, "metrics.log")
        result = _chain(SPECS.get(name) or EXTRA[name], "--no-png", cwd=cwd, ARCHIMATE_METRICS_LOG=log)
        _CACHE[name] = (result, _read_log(log))
    return _CACHE[name]


def _line(result, start):
    """Return the first line of `result.stdout` that starts with `start`."""
    for r in result.stdout.splitlines():
        if r.startswith(start):
            return r
    raise AssertionError(f"no line starting with {start!r} in:\n{result.stdout}")


def _write_spec(folder, name, spec):
    spec_path = os.path.join(folder, name + ".json")
    with open(spec_path, "w", encoding="utf-8") as f:
        json.dump(spec, f)
    return spec_path


def _comp(eid, pos=None, **extra):
    el = {"id": eid, "type": "Application_Component", "label": eid}
    if pos:
        el["pos"] = pos
    el.update(extra)
    return el


def _two(title="test", a=None, b=None, **rel):
    """Return two separate components `a` and `b` with a `flow` between them
    (label `serves`)."""
    relation = {"from": "a", "to": "b", "type": "flow", "label": "serves"}
    relation.update(rel)
    return {"title": title, "elements": [_comp("a", a), _comp("b", b)],
            "relations": [relation]}


def _load_fresh():
    """Import the chain fresh, with the generator, check, nesting check and
    rasterizer; return the chain module. `sys.modules` is first cleared of
    every `archimate_kit` module."""
    for name in [n for n in sys.modules if n == "archimate_kit" or n.startswith("archimate_kit.")]:
        del sys.modules[name]
    return importlib.import_module("archimate_kit.chain")


@contextlib.contextmanager
def _in_workdir():
    """Use an empty working directory as cwd (the house rules are looked up
    from the cwd) and an environment without `ARCHIMATE_*`; restore both
    afterward."""
    old_cwd = os.getcwd()
    old_env = {k: v for k, v in os.environ.items() if k.startswith("ARCHIMATE_")}
    for k in old_env:
        del os.environ[k]
    cwd = _case_dir()
    os.chdir(cwd)
    try:
        yield cwd
    finally:
        os.chdir(old_cwd)
        os.environ.update(old_env)


def _stub_rasterizer(outcome=None):
    """Return a rasterizer that renders nothing and remembers the width it was
    asked for."""
    requested = []

    def render(svg, png, width, diagram_w, diagram_h, **k):
        requested.append(width)
        return outcome if outcome else (None, None, [])
    return types.SimpleNamespace(render=render, requested=requested)


# ---- the cases ----------------------------------------------------------------
def test_parity_with_the_standalone_scripts():
    for name, spec_path in SPECS.items():
        result, log = _corpus(name)
        assert len(log) == 2, (name, log)
        check_record, chain_record = log
        cwd = _case_dir()
        standalone_log = os.path.join(cwd, "standalone.log")
        _run(CHECKER, [spec_path], cwd, ARCHIMATE_METRICS_LOG=standalone_log)
        standalone = _read_log(standalone_log)[0]
        # the nine counts and the total: identical to the standalone check,
        # except for `time`
        assert {k: v for k, v in check_record.items() if k != "time"} == \
            {k: v for k, v in standalone.items() if k != "time"}, name
        # open nesting cases and justified lines: identical to the standalone
        # nesting check
        n = _run(NESTING, [spec_path], cwd).stdout
        nesting_counts = re.search(r": (\d+) open, (\d+) drawn as (?:a )?lines?", n)
        assert (chain_record["nesting_open"], chain_record["nesting_as_line"]) == \
            (int(nesting_counts.group(1)), int(nesting_counts.group(2))), name
        # not-1D and label warnings: identical to what --validate reports on
        # stderr
        c = _run(GENERATOR, [spec_path, "--validate"], cwd)
        stderr_lines = c.stderr.splitlines()
        assert chain_record["bent_lines"] == sum(1 for line in stderr_lines
                                              if line.startswith("BENT        ")), name
        # label warnings only: a policy warning is a WARNING line too
        assert chain_record["label_warnings"] == sum(
            1 for line in stderr_lines
            if line.startswith("WARNING     ") and not line.endswith("(policy: warn)")), name


def test_exit_codes_per_spec():
    for name in SPECS:
        result, log = _corpus(name)
        expected = 1 if name in FINDINGS else 0
        assert result.returncode == expected, (name, result.returncode)
        assert log[1]["exit"] == expected
        if name in FINDINGS:
            assert log[1]["findings"] == FINDINGS[name], name
            assert _line(result, "RESULT").startswith(
                f"RESULT      exit 1 — {FINDINGS[name]} findings: "
                f"fix them together in one edit")


def test_one_open_case_on_a_bare_spec_is_named_in_the_singular():
    cwd = _case_dir()
    spec = _write_spec(cwd, "one.json", {"title": "t", "elements": [
        {"id": "k", "type": "Application_Component", "label": "K",
         "children": [{"id": "f", "type": "Application_Function", "label": "F"}]},
        {"id": "d", "type": "Application_DataObject", "label": "D"}],
        "relations": [{"from": "k", "to": "f", "type": "assignment"},
                      {"from": "f", "to": "d", "type": "access"}]})
    result = _chain(spec, "--no-png", cwd=cwd)
    last = result.stdout.strip().splitlines()[-1]
    assert last == ("RESULT      exit 1 — 1 finding: fix it — the spec is bare: fix the open "
                    "nesting case in the model first (`--nest`, without `--pin-layout`) and run "
                    "again"), last


def test_bare_spec_gives_exit_1_svg_and_a_png_attempt():
    cwd = _case_dir()
    result = _chain(ORDER_PROCESS_1D, cwd=cwd)
    assert result.returncode == 1 and result.stderr == ""
    lines = [r.split()[0] for r in result.stdout.splitlines() if r and r[0].isupper()]
    order = [r for r in lines if r in ("SPEC", "DIAGRAM", "GEOMETRY", "NESTING", "CANVAS", "PNG")]
    assert order == ["SPEC", "DIAGRAM", "GEOMETRY", "NESTING", "CANVAS", "PNG"], order
    with open(os.path.join(cwd, "diagram.svg"), encoding="utf-8") as f:
        assert 'viewBox="0 0 1579 226"' in f.read()
    # the PNG was attempted, even on exit 1: a path, or a NONE with the reason
    png = _line(result, "PNG")
    assert png.startswith("PNG         ") and ("NONE —" in png or ".png" in png), png


def test_unknown_type_gives_exit_2_without_svg():
    cwd = _case_dir()
    spec = {"title": "t", "elements": [{"id": "w", "type": "Application_Widget", "label": "w"}],
            "relations": []}
    spec_path = _write_spec(cwd, "widget", spec)
    result = _chain(spec_path, cwd=cwd)
    assert result.returncode == 2 and result.stdout == ""
    assert result.stderr.startswith(f"ERROR       {spec_path}: unknown element type 'Application_Widget'"), \
        result.stderr
    assert sorted(os.listdir(cwd)) == ["tmp", "widget.json"], "something was written after all"
    assert os.listdir(os.path.join(cwd, "tmp")) == []


def test_usage_errors_give_exit_2_without_writing():
    cwd = _case_dir()
    spec = _write_spec(cwd, "diagram", _two())
    with open(os.path.join(cwd, "notes.md"), "w", encoding="utf-8") as f:
        f.write("original")
    cases = [
        ([], "no spec"),
        (["schema.txt"], "no .json"),
        ([spec, "notes.md"], "target path without .svg"),
        ([spec, "out.svg", "--png-width=abc"], "width abc"),
        ([spec, "out.svg", "--png-width=0"], "width 0"),
        ([spec, "out.svg", "--png-width"], "width without a value"),
        ([os.path.join(cwd, "missing.json"), "out.svg"], "spec does not exist"),
    ]
    before = sorted(os.listdir(cwd))
    for args, what in cases:
        result = _run(GENERATOR, args + ["--chain"], cwd)
        assert result.returncode == 2 and result.stdout == "", (what, result.returncode, result.stdout)
        assert result.stderr.startswith("ERROR       command line: "), (what, result.stderr)
    assert sorted(os.listdir(cwd)) == before, "a usage error still wrote something"
    assert open(os.path.join(cwd, "notes.md"), encoding="utf-8").read() == "original"
    assert os.listdir(os.path.join(cwd, "tmp")) == []
    assert "spec.json" in _run(GENERATOR, ["--chain"], cwd).stderr


def test_default_path_next_to_the_spec_and_png_not_next_to_the_spec():
    cwd = _case_dir()
    os.makedirs(os.path.join(cwd, "schema"))
    shutil.copy(SPECS["generator-chain"], os.path.join(cwd, "schema", "diagram.json"))
    result = _run(GENERATOR, [os.path.join("schema", "diagram.json"), "--chain"], cwd)
    assert result.returncode == 0, result.stderr
    assert os.path.exists(os.path.join(cwd, "schema", "diagram.svg"))
    assert _line(result, "DIAGRAM").split()[1] == os.path.join("schema", "diagram.svg")
    assert sorted(os.listdir(os.path.join(cwd, "schema"))) == ["diagram.json", "diagram.svg"]
    # the PNG sits in the system's temporary directory and is overwritten every
    # round
    png = _line(result, "PNG")
    if "NONE —" not in png:                       # a suitable rasterizer exists here
        png_path = png.split()[1]
        assert os.path.realpath(png_path).startswith(os.path.realpath(os.path.join(cwd, "tmp")))
        assert os.path.exists(png_path)
        again = _run(GENERATOR, [os.path.join("schema", "diagram.json"), "--chain"], cwd)
        assert _line(again, "PNG").split()[1] == png_path
    # "A given target path": then diagram.svg next to the spec does not exist
    cwd2 = _case_dir()
    shutil.copy(SPECS["generator-chain"], os.path.join(cwd2, "diagram.json"))
    _run(GENERATOR, ["diagram.json", "out.svg", "--chain", "--no-png"], cwd2)
    assert sorted(os.listdir(cwd2)) == ["diagram.json", "out.svg", "tmp"]


def test_without_rasterizer_the_viewer_or_not_run_message_appears():
    K = _load_fresh()
    with _in_workdir() as cwd:
        spec_path = ORDER_PROCESS_1D
        target = os.path.join(cwd, "b.svg")
        with_png = K.run_chain([spec_path, target], None, False, rasterizer=_stub_rasterizer())
        without_png = K.run_chain([spec_path, target], None, True)
        png = [r for r in with_png[1].splitlines() if r.startswith("PNG")][0]
        assert png.startswith("PNG         NONE — no suitable rasterizer found"), png
        assert "viewer" in png and "NOT DONE" in png
        assert with_png[0] == without_png[0] == 1                 # the exit code does not change
    # and with an empty PATH in a real subprocess: the same message, the same
    # exit code
    cwd = _case_dir()
    empty_dir = os.path.join(cwd, "empty")
    os.makedirs(empty_dir)
    result = subprocess.run(
        [sys.executable, GENERATOR, SPECS["generator-chain"], os.path.join(cwd, "g.svg"), "--chain"],
        cwd=cwd, env=_environment(cwd, PATH=empty_dir), capture_output=True, text=True, timeout=120)
    assert result.returncode == 0
    assert _line(result, "PNG").startswith("PNG         NONE — no suitable rasterizer found")


def test_no_png_skips_the_step():
    cwd = _case_dir()
    with_png = _chain(ORDER_PROCESS_1D, cwd=cwd)
    without_png = _chain(ORDER_PROCESS_1D, "--no-png", cwd=_case_dir())
    assert _line(without_png, "PNG") == "PNG         skipped (--no-png)"
    assert without_png.returncode == with_png.returncode == 1
    cwd2 = _case_dir()
    _chain(SPECS["order-process"], "--no-png", cwd=cwd2)
    assert os.listdir(os.path.join(cwd2, "tmp")) == [], "a PNG was made after all"


def test_width_default_and_override():
    K = _load_fresh()
    with _in_workdir() as cwd:
        target = os.path.join(cwd, "p.svg")
        for name, width, expected in (("order-process-1d", None, 1400),    # 1579 wide: scaled down
                                        ("generator-chain", None, 935),   # 935 wide: never stretched
                                        ("generator-chain", "700", 700),  # "A custom width"
                                        ("order-process-1d", "2000", 2000)):
            stub = _stub_rasterizer()
            K.run_chain([SPECS.get(name) or EXTRA[name], target], width, False, rasterizer=stub)
            assert stub.requested == [expected], (name, width, stub.requested)
        # with a rasterizer that succeeds, the line names the dimensions and
        # the rung used
        stub = _stub_rasterizer(("stub-rasterizer", (700, 580), []))
        _, report = K.run_chain([SPECS["generator-chain"], target], "700", False, rasterizer=stub)
        png = [r for r in report.splitlines() if r.startswith("PNG")][0]
        assert png.endswith("· 700x580 · stub-rasterizer") and "archimate-kit-generator-chain-" in png


def test_outside_canvas_for_element_and_labels():
    cwd = _case_dir()
    # "An element with a negative position"
    neg = _write_spec(cwd, "neg", _two(a=[-20, 42], b=[300, 42]))
    result = _chain(neg, "--no-png", cwd=cwd)
    assert result.returncode == 1
    line = _line(result, "  OFF CANVAS")
    assert line.startswith("  OFF CANVAS     a (box) sticks out of the canvas 460x114 by 20px on the left")
    assert line.endswith("move it ≥20px right")
    assert _line(result, "CANVAS").startswith("CANVAS      1 off canvas")
    # the standalone check does not see this: exit 0 and not a single finding
    standalone = _run(CHECKER, [neg], cwd)
    assert standalone.returncode == 0 and " 0 parallel lines too close" in standalone.stdout
    # a label that sticks out of the canvas on the left
    left = _write_spec(cwd, "left", _two(a=[26, 42], b=[300, 42], anchor=[-30, 60]))
    result = _chain(left, "--no-png", cwd=cwd)
    assert result.returncode == 1
    assert _line(result, "  OFF CANVAS").startswith(
        "  OFF CANVAS     a → b (label) sticks out of the canvas 460x114 by 52px on the left")
    # a label on the right does not stick out: the canvas grows to fit it
    # (it used to stop at 496 and report 60px on the right)
    right = _write_spec(cwd, "right", _two(a=[26, 42], b=[300, 42], anchor=[470, 60],
                                                label="sends the order data to beta"))
    result = _chain(right, "--no-png", cwd=cwd)
    assert result.returncode == 0, result.stdout
    assert _line(result, "chain").endswith(" · 582x114"), result.stdout
    assert _line(result, "CANVAS").startswith("CANVAS      0 off canvas"), result.stdout
    # "A diagram with nothing sticking out"
    result, _ = _corpus("generator-chain")
    assert _line(result, "CANVAS") == "CANVAS      0 off canvas · 0 on the title · portrait: no"


def test_the_canvas_fits_the_title_and_a_junction_label():
    cwd = _case_dir()
    title = "A very long title that runs far beyond the two small boxes below it"
    spec = {"title": title, "layout": "row", "elements": [
        _comp("a"), {"id": "j", "type": "Junction_And", "label": "a rather long junction label"}],
        "relations": [{"from": "a", "to": "j", "type": "flow"}]}
    result = _chain(_write_spec(cwd, "canvas", spec), "--no-png", cwd=cwd)
    assert result.returncode == 0, result.stdout
    # before: 234x114, the title cut off and the junction label 35px off the canvas
    assert _line(result, "chain").endswith(" · 690x116"), result.stdout
    assert _line(result, "CANVAS").startswith("CANVAS      0 off canvas"), result.stdout


def test_outside_parent_names_the_real_cause():
    cwd = _case_dir()
    spec = {"title": "t", "elements": [
        {"id": "p", "type": "Application_Component", "label": "P", "pos": [26, 42], "children": [
            {"id": "c", "type": "Application_Function", "label": "C", "pos": [300, 80]}]},
        {"id": "q", "type": "Application_Component", "label": "Q", "pos": [26, 300],
         "size": [100, 60], "children": [{"id": "d", "type": "Application_Function", "label": "D"}]}],
        "relations": [{"from": "p", "to": "c", "type": "assignment"},
                      {"from": "q", "to": "d", "type": "assignment"}]}
    result = _run(CHECKER, [_write_spec(cwd, "outside", spec)], cwd)
    lines = [r for r in result.stdout.splitlines() if r.startswith("  OUTSIDE PARENT")]
    assert lines == [
        "  OUTSIDE PARENT c sticks out 261px past p (right, bottom) — 'c' has its own `pos`, "
        "and a container does not grow around a child with `pos`",
        "  OUTSIDE PARENT d sticks out 60px past q (right, bottom) — 'q' has its own `size` "
        "and so does not grow with its children"], result.stdout


def test_title_overlap_and_rollout_stays_clear():
    cwd = _case_dir()
    title = "A reasonably long title for this synthetic test diagram"
    assert len(title) == 55
    spec_path = _write_spec(cwd, "title", _two(title=title, a=[26, 10], b=[300, 10]))
    result = _chain(spec_path, "--no-png", cwd=cwd)
    assert result.returncode == 1
    lines = [r for r in result.stdout.splitlines() if r.startswith("  ON TITLE")]
    assert len(lines) == 2 and lines[0].split()[2] == "a" and lines[1].split()[2] == "b"
    assert all("move it ≥32px down (y ≥ 42)" in r for r in lines), lines
    assert _run(CHECKER, [spec_path], cwd).returncode == 0
    # `repo` sits at [26, 34] in docs/rollout.json, two pixels below the title
    # zone
    result, _ = _corpus("rollout")
    assert result.returncode == 0
    assert _line(result, "CANVAS") == "CANVAS      0 off canvas · 0 on the title · portrait: no"


def test_portrait_is_soft():
    result, log = _corpus("bench-floor-1d")
    assert result.returncode == 0
    assert _line(result, "CANVAS").startswith("CANVAS      0 off canvas · 0 on the title · portrait: yes")
    assert _line(result, "  PORTRAIT").startswith("  PORTRAIT       443x791")
    assert log[1]["portrait"] is True and (log[1]["width"], log[1]["height"]) == (443, 791)
    # a bare portrait diagram: green with one soft warning and no `--pin-layout` tail
    # (geometry-check, "A bare portrait diagram"): one element per layer, stacked
    cwd = _case_dir()
    tall = {"title": "t", "elements": [
        {"id": "g", "type": "Motivation_Goal", "label": "Fast delivery"},
        {"id": "s", "type": "Business_Service", "label": "Delivery"},
        {"id": "a", "type": "Application_Service", "label": "Planning"},
        {"id": "t", "type": "Technology_Service", "label": "Hosting"}], "relations": [
        {"from": "s", "to": "g", "type": "realization"},
        {"from": "a", "to": "s", "type": "serving"},
        {"from": "t", "to": "a", "type": "serving"}]}
    result = _chain(_write_spec(cwd, "tall", tall), "--no-png", cwd=cwd)
    assert result.returncode == 0
    assert _line(result, "CANVAS").endswith("portrait: yes")
    assert _line(result, "  PORTRAIT").startswith("  PORTRAIT       186x342")
    assert _line(result, "RESULT") == "RESULT      exit 0 — green, but 1 soft warning: mention it at the review gate"
    # "A square diagram is not portrait"
    square = {"title": "t", "elements": [_comp("a", size=[116, 100])], "relations": []}
    result = _chain(_write_spec(cwd, "square", square), "--no-png", cwd=cwd)
    assert _line(result, "chain ").endswith("168x168")
    assert _line(result, "CANVAS").endswith("portrait: no") and "  PORTRAIT" not in result.stdout


def test_soft_signals_with_remedy_and_empty_stderr():
    result, _ = _corpus("order-process-1d")
    assert _line(result, "SPEC").startswith("SPEC        valid · 1 bent line")
    line = _line(result, "  BENT")
    assert line.startswith("  BENT           order → db (2 legs): ")
    assert line.endswith("Closest is the y axis: ~32px short. Move one of the two 32px along y, "
                          "or stretch one with `size` (notation.md §5.1, principles 2/3).")
    assert result.stderr == ""
    # "A label that overflows its box": soft, so exit 0
    cwd = _case_dir()
    long_spec = {"title": "t", "elements": [_comp("a", size=[100, 46], label="WarehouseInventoryReconciliationEngine")],
            "relations": []}
    result = _chain(_write_spec(cwd, "long", long_spec), "--no-png", cwd=cwd)
    assert result.returncode == 0 and result.stderr == ""
    assert "line 'WarehouseInventoryReconciliationEngine' is ~241px wide, but the box has room for ~53px" \
        in _line(result, "  WIDE LABEL")
    # a deliberately chosen route does not count as a soft warning
    result, _ = _corpus("responsibilities")
    assert _line(result, "  BENT") == "  BENT           check → layout (3 legs): manual `route`, intentional"
    assert _line(result, "RESULT") == "RESULT      exit 0 — green"
    # and an automatic line with a bend does not leave a green run silent
    result, _ = _corpus("bench-floor-1d")
    assert _line(result, "RESULT") == ("RESULT      exit 0 — green, but 2 soft warnings: "
                                     "mention them at the review gate")


def test_nesting_open_and_justified_line():
    cwd = _case_dir()
    rel = lambda src: {"from": src, "to": "d", "type": "access"}
    data = {"id": "d", "type": "Application_DataObject", "label": "d"}
    open_ = {"title": "t", "elements": [_comp("c"), data], "relations": [rel("c")]}
    spec_path = _write_spec(cwd, "open", open_)
    result = _chain(spec_path, "--no-png", cwd=cwd)
    assert result.returncode == 1
    assert _line(result, "NESTING") == "NESTING     1 open · 0 drawn as lines"
    assert _line(result, "  OPEN").startswith("  OPEN           data object 'd' touches only c")
    assert _run(CHECKER, [spec_path], cwd).returncode == 0       # the check does not see it
    justified = {"title": "t", "elements": [_comp("c1"), data, _comp("c2")],
               "relations": [rel("c1"), rel("c2")]}
    result = _chain(_write_spec(cwd, "justified", justified), "--no-png", cwd=cwd)
    assert _line(result, "NESTING") == "NESTING     0 open · 1 drawn as a line"
    assert "  OPEN" not in result.stdout and "shared" not in result.stdout


def test_nesting_check_b_counts_only_components():
    cwd = _case_dir()
    data = {"id": "d", "type": "Application_DataObject", "label": "d"}
    proc = {"id": "p", "type": "Business_Process", "label": "p"}
    # an object that only a process touches is no candidate (it used to be
    # OPEN): composition nesting in a process does not exist, and --nest
    # could not fix it
    only_process = {"title": "t", "elements": [proc, data],
                    "relations": [{"from": "p", "to": "d", "type": "access"}]}
    result = _chain(_write_spec(cwd, "process", only_process), "--no-png", cwd=cwd)
    assert _line(result, "NESTING") == "NESTING     0 open · 0 drawn as lines", result.stdout
    # an object without a single relationship is not drawn as a line
    alone = {"title": "t", "elements": [_comp("c"), data, _comp("e")],
             "relations": [{"from": "c", "to": "e", "type": "flow"}]}
    result = _run(NESTING, [_write_spec(cwd, "alone", alone)], cwd)
    assert result.returncode == 0 and "0 open, 0 drawn as lines" in result.stdout, result.stdout
    assert "touches 0" not in result.stdout, result.stdout
    # a component and a process: still OPEN, and the line names the process
    mixed = {"title": "t", "elements": [_comp("c"), proc, data],
             "relations": [{"from": "c", "to": "d", "type": "access"},
                           {"from": "p", "to": "d", "type": "access"}]}
    result = _run(NESTING, [_write_spec(cwd, "mixed", mixed)], cwd)
    assert result.returncode == 1 and (
        "OPEN         data object 'd' touches only c of the components; p also touches it — "
        "candidate for composition nesting") in result.stdout, result.stdout


def test_metrics_hook_two_records():
    result, log = _corpus("order-process-1d")
    assert [r["kind"] for r in log] == ["check-geometry", "chain"]
    check_record, chain_record = log
    assert list(check_record) == ["time", "kind", "spec", "total", "segments", "crossings",
                              "lines_through_box", "overlaps", "in_header_band", "outside_parent",
                              "labels_on_arrow", "labels_on_box", "detached_ends", "close_parallels"]
    assert list(chain_record) == ["time", "kind", "spec", "exit", "findings", "bent_lines",
                           "label_warnings", "nesting_open", "nesting_as_line", "nesting_standard",
                           "nesting_tolerated", "nesting_deviation", "off_canvas", "on_title",
                           "portrait", "width", "height", "png", "rasterizer"]
    assert (chain_record["exit"], chain_record["findings"], chain_record["bent_lines"]) == (1, 20, 1)
    assert (chain_record["width"], chain_record["height"], chain_record["png"]) == (1579, 226, "skipped")
    # "The round count stays correct": three rounds, three `check-geometry` lines;
    # and with a run id
    cwd = _case_dir()
    log_path = os.path.join(cwd, "m.log")
    for _ in range(3):
        _chain(SPECS["generator-chain"], "--no-png", cwd=cwd, ARCHIMATE_METRICS_LOG=log_path, ARCHIMATE_RUN="r1")
    lines = _read_log(log_path)
    assert [r["kind"] for r in lines].count("check-geometry") == 3 and len(lines) == 6
    assert all(list(r)[:4] == ["time", "kind", "spec", "run"] and r["run"] == "r1" for r in lines)
    # "An error in the spec leaves nothing behind"
    bad_spec = _write_spec(cwd, "bad", {"title": "t", "elements": [{"id": "w", "type": "Nope", "label": "w"}]})
    empty_log = os.path.join(cwd, "empty.log")
    assert _chain(bad_spec, cwd=cwd, ARCHIMATE_METRICS_LOG=empty_log).returncode == 2
    assert not os.path.exists(empty_log)
    # "Without an environment variable": no log file is created
    cwd2 = _case_dir()
    _chain(SPECS["generator-chain"], "--no-png", cwd=cwd2)
    assert sorted(os.listdir(cwd2)) == ["diagram.svg", "tmp"]


def test_broken_project_rows_block_gives_exit_2_without_svg():
    cwd = _case_dir()
    os.makedirs(os.path.join(cwd, ".archimate-kit"))
    with open(os.path.join(cwd, ".archimate-kit", "house-rules.md"), "w", encoding="utf-8") as f:
        f.write("# House rules\n\n```json notation-rules\n{ broken\n```\n")
    spec_path = _write_spec(cwd, "spec", _two())           # a spec without nesting
    result = _chain(spec_path, cwd=cwd)
    assert result.returncode == 2 and result.stdout == ""
    assert result.stderr.startswith("ERROR       "), result.stderr
    assert (os.path.join(".archimate-kit", "house-rules.md")
            + ": the notation-rules block is not valid JSON") in result.stderr, result.stderr
    assert not os.path.exists(os.path.join(cwd, "diagram.svg"))


def test_report_size():
    # with a short target path and the PNG line included, the way a user runs
    # the chain
    cwd = _case_dir()
    for name in GREEN:
        result = _run(GENERATOR, [SPECS[name], "p.svg", "--chain"], cwd)
        assert len(result.stdout.encode("utf-8")) <= 1536, (name, len(result.stdout.encode("utf-8")))
    result = _run(GENERATOR, [SPECS["order-process"], "p.svg", "--chain"], cwd)
    assert len(result.stdout.encode("utf-8")) <= 5632, len(result.stdout.encode("utf-8"))
    result = _run(GENERATOR, [SPECS["bench-crossing-dense"], "p.svg", "--chain"], cwd)
    assert len(result.stdout.encode("utf-8")) <= 10240, len(result.stdout.encode("utf-8"))


def test_cap_per_category_and_advice_tail_once():
    result, _ = _corpus("bench-crossing-dense-1d")
    lines = result.stdout.splitlines()
    assert _line(result, "GEOMETRY").startswith("GEOMETRY    98 findings: 4 crossings · 48 lines through boxes")
    assert sum(r.startswith("  THROUGH BOX    ") for r in lines) == 12
    assert sum(r.startswith("  CLOSE PARALLEL ") for r in lines) == 12
    assert any(r.startswith("  (+36 more lines through boxes — full list: archimate-view.py --check-geometry)") for r in lines)
    assert any(r.startswith("  (+26 more parallel lines too close — ") for r in lines)
    # the advice tail appears once under the category and not in the lines
    # themselves
    advice = [r for r in lines if r.startswith("  (parallel lines too close: move a box on one side "
                                                "of one of the two relationships")]
    assert len(advice) == 1
    assert not any("An auto-routed line follows" in r for r in lines)
    # the markers the chain splits on still occur in the check on all eleven
    # specs (and their 1D copies)
    K = _load_fresh()
    synthetic = {"title": "t", "elements": [_comp("a", [26, 42]), _comp("b", [60, 50])], "relations": []}
    specs = [json.load(open(p, encoding="utf-8"))
             for p in list(SPECS.values()) + list(EXTRA.values())] + [synthetic]
    seen = set()
    for spec in specs:
        _, found = K.C.findings(spec)
        for key, name, _singular, _plural, advice in K.CATEGORIES:
            for line in found[key]:
                seen.add(key)
                if advice:
                    assert advice[0] in line, (name, line)
    assert {"crossings", "overlaps", "labels_on_arrow", "close_parallels"} <= seen, seen


def test_box_table():
    result, _ = _corpus("order-process-1d")
    lines = result.stdout.splitlines()
    i = [n for n, r in enumerate(lines) if r.startswith("BOXES")][0]
    assert lines[i].startswith("BOXES       12 of 13 (id x y w h)")
    rows = lines[i + 1:i + 13]
    assert rows[0].startswith("  goal") and rows[0].endswith("26 42 238 102")
    assert all(re.match(r"  \S+ +\d+ \d+ \d+ \d+$", r) for r in rows), rows
    assert lines[i + 13] == "  (+1 not shown: --measure=db)"
    # and that is the call that gives the missing box
    measure = _run(GENERATOR, [ORDER_PROCESS_1D, "--measure=db"], _case_dir())
    assert measure.returncode == 0 and measure.stdout.startswith("elements (1 of 15)")
    # "A green spec has no table"
    result, _ = _corpus("generator-chain")
    assert "BOXES" not in result.stdout


def test_measure_line_always_and_legend_line_only_when_green():
    result, _ = _corpus("generator-chain")
    assert _line(result, "Metrics:") == ("Metrics:    935x774 · 10/10 straight lines · 0 crossings · "
                                       "0 lines through boxes · 0 overlapping box pairs · "
                                       "0 route overrides · nesting: 10 standard, 1 tolerated, "
                                       "0 deviation, 0 open")
    legend = _run(GENERATOR, [SPECS["generator-chain"], "--legend"], _case_dir()).stdout.strip()
    assert result.stdout.splitlines()[-2] == legend
    assert legend.startswith("> Legend for the stereotype icons (Driver, Goal, Requirement")
    assert _line(result, "RESULT") == "RESULT      exit 0 — green" and result.stdout.splitlines()[-1].startswith("RESULT")
    result, _ = _corpus("order-process-1d")
    assert _line(result, "Metrics:") == ("Metrics:    1579x226 · 6/7 straight lines · 0 crossings · "
                                       "10 lines through boxes · 0 overlapping box pairs · "
                                       "0 route overrides · nesting: 8 standard, 0 tolerated, "
                                       "0 deviation, 0 open")
    assert "> Legend for the stereotype icons" not in result.stdout
    result, _ = _corpus("responsibilities")
    measure_line = _line(result, "Metrics:")
    assert measure_line.startswith("Metrics:    671x518 · 10/11 straight lines")
    assert "5 route overrides" in measure_line


def test_standalone_scripts_unchanged():
    cwd = _case_dir()
    spec_path = ORDER_PROCESS_1D
    checker = _run(CHECKER, [spec_path], cwd)
    nesting = _run(NESTING, [spec_path], cwd)
    check = _run(GENERATOR, [spec_path, "--validate"], cwd)
    assert (checker.returncode, nesting.returncode, check.returncode) == (1, 0, 0)
    assert checker.stdout.startswith("order-process.json: 8 segments")
    assert "0 open, 0 drawn as lines" in nesting.stdout
    assert "BENT        order → db (2 legs)." in check.stderr
    # "findings() still returns nine keys", in the same order, with
    # the same counts
    K = _load_fresh()
    n_segs, found = K.C.findings(json.load(open(spec_path, encoding="utf-8")))
    assert n_segs == 8 and list(found) == [
        "crossings", "lines_through_box", "overlaps", "in_header_band", "outside_parent",
        "labels_on_arrow", "labels_on_box", "detached_ends", "close_parallels"]
    assert [len(v) for v in found.values()] == [0, 10, 0, 0, 0, 2, 2, 0, 6]


def test_stderr_empty_except_on_exit_2():
    for name in SPECS:
        result, _ = _corpus(name)
        assert result.stderr == "", (name, result.stderr)
    cwd = _case_dir()
    for args in ([], ["x.txt"], ["spec.json"]):
        result = _run(GENERATOR, args + ["--chain"], cwd)
        assert result.returncode == 2 and result.stdout == "" and result.stderr.startswith("ERROR       command line: ")


def test_chain_with_another_mode_is_exit_2():
    # one mode per call: the chain next to another mode writes nothing
    gk = SPECS["generator-chain"]
    empty_dir = _case_dir()
    for other in ("--validate", "--measure", "--plantuml", "--legend", "--types"):
        result = _run(GENERATOR, [gk, os.path.join(empty_dir, "p.svg"), other, "--chain",
                                  "--no-png"], empty_dir)
        assert result.returncode == 2 and result.stdout == "", (other, result.stdout[:60])
        assert result.stderr.startswith("ERROR       command line: ") and "cannot be combined" in result.stderr
    assert sorted(os.listdir(empty_dir)) == ["tmp"], "something was written after all"


def test_singular_and_plural_come_from_the_category_table():
    """Every geometry category carries its own singular and plural; the
    GEOMETRY summary, the Metrics line and --check-geometry read them from
    CATEGORIES, never from `label.lower()`."""
    K = _load_fresh()
    assert [(key, label, singular, plural) for key, label, singular, plural, _ in K.CATEGORIES] == [
        ("crossings", "CROSSING", "crossing", "crossings"),
        ("lines_through_box", "THROUGH BOX", "line through a box", "lines through boxes"),
        ("overlaps", "OVERLAP", "overlapping box pair", "overlapping box pairs"),
        ("in_header_band", "IN HEADER BAND", "child in a header band", "children in a header band"),
        ("outside_parent", "OUTSIDE PARENT", "child outside its parent", "children outside their parent"),
        ("labels_on_arrow", "LABEL ON ARROW", "label covering its arrow", "labels covering their arrows"),
        ("labels_on_box", "LABEL ON BOX", "label over another element", "labels over other elements"),
        ("detached_ends", "DETACHED END", "detached route end", "detached route ends"),
        ("close_parallels", "CLOSE PARALLEL", "parallel line too close", "parallel lines too close")]
    for key, _, singular, plural, _ in K.CATEGORIES:
        assert K.C.count_text(key, 1) == f"1 {singular}" and K.C.count_text(key, 2) == f"2 {plural}"
    # one finding: singular everywhere, and the detail text starts at column 18
    cwd = _case_dir()
    spec = {"title": "t", "elements": [_comp("a", [20, 50], size=[120, 60]),
                                       _comp("b", [100, 60], size=[120, 60])], "relations": []}
    spec_path = _write_spec(cwd, "one", spec)
    result = _chain(spec_path, "--no-png", cwd=cwd)
    assert result.returncode == 1, result.stdout
    assert _line(result, "GEOMETRY") == "GEOMETRY    1 finding: 1 overlapping box pair"
    assert _line(result, "  OVERLAP").startswith("  OVERLAP        a × b  (40x50px) — ")
    assert _line(result, "RESULT") == "RESULT      exit 1 — 1 finding: fix it"
    assert " · 0 crossings · 0 lines through boxes · 1 overlapping box pair · 0 route overrides · " \
        in _line(result, "Metrics:")
    assert _line(result, "chain ") .startswith("chain one.json · 2 elements · 0 lines · ")
    assert _line(result, "SPEC") == "SPEC        valid · 0 bent lines · 0 label warnings"
    check = _run(CHECKER, [spec_path], cwd)
    lines = check.stdout.splitlines()
    assert check.returncode == 1 and lines[0] == (
        "one.json: 0 segments · 0 crossings · 0 lines through boxes · 1 overlapping box pair · "
        "0 children in a header band · 0 children outside their parent · 0 labels covering their "
        "arrows · 0 labels over other elements · 0 detached route ends · 0 parallel lines too close")
    assert lines[1].startswith("  OVERLAP        a × b  (40x50px) — "), lines
    assert len(lines) == 2, "one finding: no `→ N findings` line"


def test_metrics_line_counts_nestings_per_conformance():
    """`nesting: S standard, T tolerated, D deviation, O open` in the Metrics
    line, and the same counts in the `chain` line of the metrics log; an
    implicit nesting has no conformance and is not counted."""
    cwd = _case_dir()
    spec = {"title": "t", "elements": [
        {"id": "n", "type": "Technology_Node", "label": "n", "children": [
            {"id": "c", "type": "Application_Component", "label": "c", "children": [
                {"id": "f", "type": "Application_Function", "label": "f"}]}]},
        {"id": "r", "type": "Business_Role", "label": "r", "children": [
            {"id": "c2", "type": "Application_Component", "label": "c2"}]},
        {"id": "d", "type": "Application_DataObject", "label": "d"}],
        "relations": [{"from": "n", "to": "c", "type": "serving"},
                      {"from": "c", "to": "f", "type": "assignment"},
                      {"from": "r", "to": "c2", "type": "association"},
                      {"from": "n", "to": "f", "type": "serving"},
                      {"from": "c2", "to": "d", "type": "access"}]}
    log = os.path.join(cwd, "m.log")
    result = _chain(_write_spec(cwd, "conf", spec), "--no-png", cwd=cwd, ARCHIMATE_METRICS_LOG=log)
    metrics = _line(result, "Metrics:")
    assert metrics.endswith(" · nesting: 1 standard, 1 tolerated, 1 deviation, 1 open"), metrics
    assert _line(result, "NESTING") == "NESTING     1 open · 0 drawn as lines"
    chain_record = _read_log(log)[1]
    assert (chain_record["nesting_standard"], chain_record["nesting_tolerated"],
            chain_record["nesting_deviation"], chain_record["nesting_open"],
            chain_record["nesting_as_line"]) == (1, 1, 1, 1, 0), chain_record
    # --embed puts the same line in the layout comment
    K = _load_fresh()
    with open(os.path.join(cwd, "conf.json"), encoding="utf-8") as f:
        assert K.diagram_and_metrics_line(json.load(f))[1] == metrics[len("Metrics:    "):]


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
