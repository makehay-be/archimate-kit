#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""bench.py — characterize a diagram spec in fixed numbers.

Why
---
How long a diagram takes, and how good its layout is, needs evidence that can
be repeated. This script is the cheap half of that evidence. It measures **no time** and
uses **no model calls**: it characterizes what there is to *lay out* in a spec,
deterministically and repeatably at every commit. Two numbers capture that:

* the **shape** of the spec — size, nesting, and the number of containers that
  need a 2D grid. According to notation.md §8 that last one is the real cost:
  "To make the SVG route faster, work on the *placement*, not on the
  routing."
* the **baseline** — how many findings the bare auto-layout leaves behind.
  That is the work the layout loop has to clear, and so the number that drops
  as the auto-layout improves. A generator optimization shows up here without
  a single agent run.

What it does not measure, the agent runs of `benchmarks/harness.py` do:
rounds, cost, time. Those count against the usage limit, and this script
supplies the denominator for them.

The bare variant
----------------
A **bare** copy of every spec is measured as well: `_bare()` strips `pos`,
`size`, `layout` and `gap` from every element, `route` and `anchor` from every
relation, and `layout`, `width` and `gap` from the spec itself. That is exactly
the dividing line `--plantuml` already draws (what drops out is presentation
only), and it makes the two finished example specs usable as measurement
material after all — their baseline is invisible today because their layout
is already in place.

`layout`, `gap` and `width` are auto-layout hints, not coordinates, but whoever
chose them deliberately has already put layout work into them; so they are
dropped too, which keeps the baseline of a *finished* spec from being an
underestimate. What stays is `_layout` (with a leading underscore): that is the
prose key for the layout rationale, not a render field.

Usage
-----
  python3 benchmarks/bench.py                 # the whole corpus in the repo
  python3 benchmarks/bench.py spec.json …     # specific specs
  python3 benchmarks/bench.py --json          # same numbers, machine-readable
  python3 benchmarks/bench.py --bare-check    # do the bare specs stay bare?

The last one is a check, not a report: it fails (exit 1) as soon as a spec
that should stay bare starts to carry its own answer. See `bare_check()`.

Requires only the Python standard library.
"""
import copy
import glob
import json
import os
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_SCRIPTS = os.path.join(_ROOT, "plugins", "archimate-kit", "skills", "view", "scripts")

# The geometry check and the generator come from the package, never from a
# script: one instance, so one `SpecError`. No __pycache__ in the skill folder.
sys.dont_write_bytecode = True
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)
from archimate_kit import facade as A  # noqa: E402
from archimate_kit.checks import geometry as C  # noqa: E402

# Everything that gets added after the gate. procedure.md §5 is the yardstick
# here: a spec at the gate carries `elements` with *only*
# `id`/`type`/`label`/`children`, and `relations`. Coordinates (`pos`, `size`,
# `route`, `anchor`) are clearly layout; so are `layout` (row/column), `gap` and
# `width` — they steer the auto-layout and are therefore choices the modeler
# has not made yet. `_bare()` removes them to find the baseline; `bare_check()`
# fails if a spec that should stay bare carries one of them.
#
# Note the difference from `_layout` — with a leading underscore. That is the
# prose key holding the layout rationale (procedure.md §5), not a render
# field, so it stays.
LAYOUT_FIELDS_ELEMENT = ("pos", "size", "layout", "gap")
LAYOUT_FIELDS_RELATION = ("route", "anchor")
LAYOUT_FIELDS_SPEC = ("layout", "width", "gap")

# The flag by which a spec marks itself as measurement material. Everything in
# `benchmarks/` counts as bare regardless — there the directory decides, not the
# flag — so a new bench spec cannot escape the check by forgetting the flag.
BARE_MARKER = "_bare"
# its 0.x name; the check also reads older commits, so both count for good
BARE_MARKER_OLD = "_kaal"

# The number of children at which a container can no longer be laid out in
# 1D. The auto-layout does one row *or* one column; notation.md §8 puts the
# limit at "every component with more than three children that each need
# their own arrow band".
GRID_THRESHOLD = 4

CORPUS = [
    os.path.join(_SCRIPTS, "..", "references", "examples", n + ".json")
    for n in ("order-process", "generator-chain", "workflow")
] + [
    os.path.join(_ROOT, "docs", n + ".json")
    for n in ("structure", "rollout", "route-check")
]


def _bare(spec):
    """Return a copy without coordinates: where the layout loop starts."""
    bare = copy.deepcopy(spec)

    def strip(elements):
        for el in elements:
            for v in LAYOUT_FIELDS_ELEMENT:
                el.pop(v, None)
            strip(el.get("children", []))

    strip(bare["elements"])
    for r in bare.get("relations", []):
        for v in LAYOUT_FIELDS_RELATION:
            r.pop(v, None)
    for v in LAYOUT_FIELDS_SPEC:
        bare.pop(v, None)
    return bare


def shape(spec):
    """Return structural figures, read before any layout is computed."""
    counts = {"elements": 0, "depth": 0, "grids": 0, "grid_children": 0,
              "pos": 0, "size": 0}

    def loop(elements, depth):
        # A leaf calls this with an empty list; without this guard that counts
        # as an extra nesting level and every spec comes out one level too
        # deep.
        if not elements:
            return
        counts["depth"] = max(counts["depth"], depth)
        for el in elements:
            counts["elements"] += 1
            if el.get("pos"):
                counts["pos"] += 1
            if el.get("size"):
                counts["size"] += 1
            children = el.get("children", [])
            if len(children) >= GRID_THRESHOLD:
                counts["grids"] += 1
                counts["grid_children"] += len(children)
            loop(children, depth + 1)

    loop(spec["elements"], 0)

    # `_nest` is only set by validate(), so this runs on a copy — validate()
    # and layout() modify the spec they are given.
    work = copy.deepcopy(spec)
    A.validate(work)
    rels = work.get("relations", [])
    counts["relations"] = len(rels)
    counts["nestings"] = sum(1 for r in rels if r.get("_nest"))
    counts["lines"] = counts["relations"] - counts["nestings"]
    return counts


def count_findings(spec):
    """Return the nine geometry checks as a count per category, plus the
    total."""
    n_segs, found = C.findings(copy.deepcopy(spec))
    by_category = {k: len(v) for k, v in found.items()}
    return {"segments": n_segs, "total": sum(by_category.values()), **by_category}


def measure_spec(spec_path):
    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    return {
        "spec": os.path.splitext(os.path.basename(spec_path))[0],
        "path": os.path.relpath(os.path.abspath(spec_path), _ROOT),
        "shape": shape(spec),
        "bare": count_findings(_bare(spec)),
        "now": count_findings(spec),
    }


def _layout_fields(spec):
    """Return every presentation field in the spec, with its location."""
    found = []

    def loop(elements, prefix):
        for el in elements:
            eid = el.get("id", "?")
            for v in LAYOUT_FIELDS_ELEMENT:
                if v in el:
                    found.append((prefix + eid, v))
            loop(el.get("children", []), prefix + eid + "/")

    loop(spec.get("elements", []), "")
    for r in spec.get("relations", []):
        for v in LAYOUT_FIELDS_RELATION:
            if v in r:
                # 0.x reading: a spec in the git history may still use `van`/`naar`
                found.append((f"{r.get('from', r.get('van', '?'))} → {r.get('to', r.get('naar', '?'))}", v))
    for v in LAYOUT_FIELDS_SPEC:
        if v in spec:
            found.append(("the spec itself", v))
    return found


# Seconds per git call of the bare check; not the harness's GIT_TIMEOUT. Chosen by eye, not measured.
BENCH_GIT_TIMEOUT = 30


def _git(*args):
    """Return git output, or None if git cannot tell us anything here."""
    try:
        result = subprocess.run(("git", "-C", _ROOT) + args,
                             capture_output=True, text=True, timeout=BENCH_GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def _history_names(rel):
    """Return every path this spec has had in the history, `rel` first.

    The history is searched by path, and a renamed spec (the examples got
    English names before 1.0) would otherwise make the check blind to its
    past under the old name: green, not red. `--follow` finds
    the earlier names; the check then looks at each of them."""
    out = _git("log", "--all", "--follow", "--name-only", "--format=", "--", rel) or ""
    names = [rel]
    for n in out.splitlines():
        n = n.strip()
        if n and n not in names:
            names.append(n)
    return names


def bare_check(spec_paths):
    """Check that a spec that should stay bare actually stays that way.

    Why
    ---
    A bare spec — the practice example and every bench spec — is only
    useful as long as the answer cannot be found. An agent that can read the
    solved variant confirms it instead of laying it out itself, at a fraction
    of the cost (MAINTAINING.md, "The examples"). And the damage cannot
    be undone, because git does not forget — a `git rm` or a revert leaves the
    blob reachable. Hence a check rather than a convention: the .gitignore in
    `examples/` currently covers only `order-process.svg`, not layout fields
    that end up in the spec *itself*.

    Three questions per spec:

    1. does the spec on disk carry a layout field (`LAYOUT_FIELDS_ELEMENT`,
       `LAYOUT_FIELDS_RELATION`, `LAYOUT_FIELDS_SPEC`)?
    2. has a `.svg` with the same name ever been in the history? It carries
       all coordinates and is therefore a complete answer key.
    3. did the spec carry layout fields in an earlier commit?

    A local `.svg` next to the spec is *not* an error: it is the result of a
    successful exercise, and the .gitignore keeps it out of the repo.
    """
    has_git = _git("rev-parse", "--git-dir") is not None
    errors = 0
    for spec_path in spec_paths:
        name = os.path.basename(spec_path)
        messages = []
        with open(spec_path, encoding="utf-8") as f:
            spec = json.load(f)

        for where, field in _layout_fields(spec):
            messages.append(f"LAYOUT      `{field}` on {where} — a bare spec "
                             f"carries no coordinates")

        if has_git:
            rel = os.path.relpath(os.path.abspath(spec_path), _ROOT)
            names = _history_names(rel)
            old_svgs = [os.path.splitext(n)[0] + ".svg" for n in names]
            staged_svg = next((s for s in old_svgs
                               if (_git("ls-files", "--", s) or "").strip()), None)
            seen_svg = next((s for s in old_svgs
                             if (_git("log", "--all", "--format=%H", "--", s) or "").strip()), None)
            if seen_svg:
                messages.append(
                    f"DIAGRAM     {seen_svg} has been in the history — it carries "
                    f"every coordinate. The spec can no longer serve as a benchmark")
            elif staged_svg:
                # every name the spec had, not only the current one: a diagram left
                # behind under an old folder is no longer ignored after a rename
                messages.append(
                    f"DIAGRAM     {staged_svg} is staged for commit — remove "
                    f"it from the index before you commit")
            for earlier, sha in ((n, s) for n in names
                                 for s in (_git("log", "--all", "--format=%H", "--", n) or "").split()):
                content = _git("show", f"{sha}:{earlier}")
                if content is None:
                    continue
                try:
                    old = json.loads(content)
                except ValueError:
                    continue
                fields = _layout_fields(old)
                if fields:
                    messages.append(
                        f"HISTORY     commit {sha[:8]} carries {len(fields)} "
                        f"layout field(s) in this spec — the answer is in the "
                        f"history and can no longer be removed")
                    break

        print(f"{'FAIL' if messages else '  ok'}  {name}: "
              f"{len(messages)} finding(s)")
        for m in messages:
            print(f"    {m}")
        errors += len(messages)

    if not has_git:
        print("\nNOTE: git is not usable here, so only the spec on disk "
              "was checked.\nThe history — the only contamination that cannot be undone — "
              "was NOT checked.")
    if errors:
        print(f"\n{errors} finding(s). Restoring the file does not repair a "
              f"contaminated spec;\nthe history stays readable. "
              f"Retire it and make a new one.")
    return errors


def bare_corpus():
    """Return everything that should stay bare: `benchmarks/*.json` by
    location, the rest by the `_bare` flag (`_kaal` in 0.x)."""
    result = sorted(glob.glob(os.path.join(_HERE, "*.json")))
    for spec_path in CORPUS:
        with open(spec_path, encoding="utf-8") as f:
            data = json.load(f)
            if data.get(BARE_MARKER) or data.get(BARE_MARKER_OLD):
                result.append(spec_path)
    return result


def report(measurements):
    result = ["", "Shape of the spec — what there is to lay out", ""]
    header = ("spec", "elem", "depth", "rel", "nest", "line",
              "grids", "in-grids", "pos", "size")
    rows = [(m["spec"], v["elements"], v["depth"], v["relations"],
             v["nestings"], v["lines"], v["grids"],
             v["grid_children"], v["pos"], v["size"])
            for m in measurements for v in (m["shape"],)]
    result += A._columns(header, rows, right=range(1, len(header)))
    result += [
        "",
        "  grids      = containers with >= %d children; the 1D auto-layout"
        " cannot place them" % GRID_THRESHOLD,
        "  pos/size   = coordinates set by hand in the spec as it is",
        "",
        "Baseline — findings on the bare variant (without layout fields)",
        "",
    ]
    header2 = ("spec", "bare", "cross", "thru-box", "overlap", "hdr-band",
               "outside", "on-arrow", "on-box", "parallel", "now")
    rows2 = [(m["spec"], k["total"], k["crossings"], k["lines_through_box"],
              k["overlaps"], k["in_header_band"], k["outside_parent"],
              k["labels_on_arrow"], k["labels_on_box"], k["close_parallels"],
              m["now"]["total"])
             for m in measurements for k in (m["bare"],)]
    result += A._columns(header2, rows2, right=range(1, len(header2)))
    result += [
        "",
        "  bare = the work the layout loop starts with. This number should drop",
        "         as the auto-layout improves; it is the free optimization measure.",
        "  now  = findings on the spec as it is in the repo. Should be 0,",
        "         except for a spec that deliberately stays bare (order-process).",
        "",
    ]
    return result


def main(argv):
    if any(a in ("-h", "--help") for a in argv[1:]):
        print(__doc__[__doc__.index("Usage\n"):__doc__.index("\nRequires")].rstrip())
        return 0
    flags = {a for a in argv[1:] if a.startswith("--")}
    positional = [a for a in argv[1:] if not a.startswith("--")]
    unknown = sorted(flags - {"--bare-check", "--json"})
    if unknown:
        print(f"bench.py: unknown option '{unknown[0]}' (known: --bare-check, --json, --help)",
              file=sys.stderr)
        return 2
    bare = "--bare-check" in flags
    spec_paths = positional or (bare_corpus() if bare else CORPUS)

    missing = [p for p in spec_paths if not os.path.exists(p)]
    if missing:
        for p in missing:
            print(f"not found: {p}", file=sys.stderr)
        return 2

    if bare:
        return 1 if bare_check(spec_paths) else 0

    measurements = [measure_spec(p) for p in spec_paths]
    if "--json" in flags:
        print(json.dumps(measurements, ensure_ascii=False, indent=2))
    else:
        for line in report(measurements):
            print(line)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except A.SpecError as e:
        print(f"ERROR in the spec:\n{e}", file=sys.stderr)
        sys.exit(2)
