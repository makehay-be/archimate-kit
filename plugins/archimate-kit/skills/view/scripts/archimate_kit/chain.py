# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The chain (`archimate-view.py --chain`): the whole check chain in a single call.

Why
---
A layout round used to take five or six separate script calls (`--validate`,
generating, the check, the nesting check, the legend and a rasterizer), each
costing an approval and a model turn, while the whole chain runs in under half
a second. And the `&&` chain stopped when the check exited 1, so precisely the
rounds with findings got no PNG. This script does everything in one process
and writes one compact report; the turns and approvals are the real cost, not
the compute time.

Usage
-----
Not run directly: the generator loads this script for `--chain`.

  python3 archimate-view.py spec.json [out.svg] --chain [--png-width=N] [--no-png]

Without `out.svg` the diagram is written as `<basename>.svg` next to the spec.
Beware: this overwrites a committed diagram; pass a target path to avoid
that.

The steps, in a fixed order: validate (including the project rows from the house rules), the
soft signals (labels that overflow their box, arrows that are not
one-dimensional — with the remedy in pixels), write the SVG, the nine geometry
checks of `archimate-view.py --check-geometry`, the nesting check, three diagram checks
(`OFF CANVAS`, `ON TITLE`, `PORTRAIT`) and the PNG.

Exit codes: 0 = green, 1 = geometry findings, an open nesting case or a hard
diagram finding, 2 = error in the spec or the call (then nothing is on stdout
and nothing has been written). Soft signals and a missing PNG do not change the
exit code; the last line says explicitly how many there were, so that "green
proves nothing" does not depend on stderr. Only an error in the spec stops the
chain early: findings never stop it, because that is exactly when you want the
PNG.

Why the diagram checks live here and not in `findings()`
--------------------------------------------------------
A tenth key in that dict would break the key order that `check_file()` and
`benchmarks/bench.py` rely on, change the baseline of the bare specs, push a
soft judgment (`PORTRAIT`) into a count that is meant as the baseline of the
autolayout, and measure something that only exists after `render()`: the
canvas. The nine checks measure the model's geometry and the diagram checks
measure the diagram; they share the chain, not the dict.

Requires only the Python standard library.
"""
import copy
import hashlib
import math
import os
import re
import shutil
import tempfile

from . import facade as A
from . import rasterizer as R
from .checks import geometry as C
from .checks import nesting as N
from .messages import LABEL_WIDTH, pluralize

# Detail lines per category, any more become `(+K more …)`, and also the rows of
# the box table: a category never names more elements than the table can show.
# Chosen by eye, not measured.
MAX_DETAIL = 12

# The nine geometry checks: key, detail label, singular, plural and advice
# marker and tail, in the reading order of `findings()`. The table lives with
# the checks (`checks/geometry.py`), so the check texts and the advice markers
# are kept together; if a marker is no longer found, the whole line is kept,
# so rewording the check never loses information (`test_chain.py` checks that
# the markers are correct).
CATEGORIES = C.CATEGORIES


def _summary_row(label, text):
    """A summary line: the label in a 12-column field, then the value."""
    return f"{label:<{LABEL_WIDTH}}{text}"


_detail = C.detail_line     # two spaces, the label in a field of 15, the text


def _px(value):
    """Whole pixels, rounded up: a remedy of `≥Npx` must be enough."""
    return math.ceil(value - 1e-9)


def _category(name, plural, items, advice=None, full_list="archimate-view.py --check-geometry"):
    """The detail lines of one category: at most MAX_DETAIL, then a line for
    the rest, and the advice tail once. `plural` names the category in those
    two lines (`crossings`). Returns `(lines, texts)`; `texts` are the detail
    lines without formatting, for the box table."""
    lines, texts, truncated = [], [], False
    for text in items[:MAX_DETAIL]:
        if advice:
            i = text.find(advice[0])
            if i >= 0:
                text, truncated = text[:i], True
        lines.append(_detail(name, text))
        texts.append(text)
    if len(items) > MAX_DETAIL:
        lines.append(f"  (+{len(items) - MAX_DETAIL} more {plural} — "
                      f"full list: {full_list})")
    if truncated:
        lines.append(f"  ({plural}: {advice[1]})")
    return lines, texts


# ---- the call and the spec ---------------------------------------------------
def _check_args(args, width):
    """Check the call. Return `(spec_path, target, width)`; `target` and
    `width` are `None` when not given. Every error is a `UsageError`
    (exit 2), so that exit 1 never means a usage error."""
    if not args or not A.is_spec_path(args[0]):
        raise A.UsageError(
            "--chain needs a `spec.json` as its first argument; the built-in "
            "demo spec is not used in this mode. Usage: "
            "archimate-view.py spec.json [out.svg] --chain")
    if len(args) > 2:
        raise A.UsageError(f"too many arguments: {' '.join(args[2:])!r}. "
                            f"Usage: archimate-view.py spec.json [out.svg] --chain")
    target = args[1] if len(args) > 1 else None
    if target is not None and not target.lower().endswith(".svg"):
        raise A.UsageError(
            f"the target path {target!r} does not end in .svg; the chain writes the "
            f"diagram there, and refuses to overwrite a spec or a note this way")
    if width is not None:
        if not re.fullmatch(r"[0-9]+", width) or int(width) < 1:
            raise A.UsageError(f"--png-width={width} is not a positive integer (e.g. --png-width=900)"
                               if width else "--png-width needs a value (e.g. --png-width=900)")
        width = int(width)
    return args[0], target, width


def _read_spec(spec_path):
    """The spec, or a UsageError/SpecError (exit 2): load_spec() checks it."""
    return A.load_spec(spec_path)


# ---- the diagram checks ------------------------------------------------------
def _overhangs(x0, y0, x1, y1, W, H):
    """How far an area sticks out of the canvas `[0,W]×[0,H]`, per side, as
    `[(px, side, direction)]` (empty if it lies inside)."""
    result = []
    for value, side, direction in ((-x0, "on the left", "right"), (-y0, "at the top", "down"),
                                   (x1 - W, "on the right", "left"), (y1 - H, "at the bottom", "up")):
        if value > A.PX_TOLERANCE:
            result.append((_px(value), side, direction))
    return result


def _outside_msg(name, kind, overhang, W, H):
    parts = " and ".join(f"{px}px {side}" for px, side, _ in overhang)
    shift = " and ".join(f"≥{px}px {direction}" for px, _, direction in overhang)
    return (f"{name} ({kind}) sticks out of the canvas {W:.0f}x{H:.0f} by {parts} — "
            f"move it {shift}")


def diagram_checks(spec, W, H):
    """The three diagram checks on a rendered spec (with layout) and its canvas.

    Returns `(outside, title_hits, portrait)`: two lists of lines and a bool.
    `OFF CANVAS` tests every box and every label area (a relation label as
    `render()` draws it, or the text below a junction) against the canvas. The
    canvas grows to fit every box, label and the title on the right and at the
    bottom, so only what lies left of or above the origin (a negative `pos`,
    `route` or `anchor`) can stick out. `ON TITLE` tests the boxes against the title zone, with the
    same width estimate that `_frame()` uses to place `title_suffix`; a child
    of a box already hit is not reported separately. `PORTRAIT` is soft: taller
    than wide."""
    by_id, parents, rels = A.validate(spec)
    outside, title_hits = [], []

    for eid, el in by_id.items():
        x, y, w, h = A._rect(el)
        overhang = _overhangs(x, y, x + w, y + h, W, H)
        if overhang:
            outside.append(_outside_msg(eid, "box", overhang, W, H))
        box = A.junction_label_box(el) if A.TYPES[el["type"]][1] == "point" else None
        if box:                 # the text below a junction sits outside its own box
            overhang = _overhangs(*box, W, H)
            if overhang:
                outside.append(_outside_msg(eid, "label", overhang, W, H))

    for r in rels:
        box = A.label_box(by_id, r)
        if box:
            overhang = _overhangs(*box, W, H)
            if overhang:
                outside.append(_outside_msg(f"{r['from']} → {r['to']}", "label", overhang, W, H))

    right = A.title_right(spec)
    hit = set()
    for eid, el in by_id.items():
        x, y, w, h = A._rect(el)
        if not (x < right and x + w > A.MARGIN and y < A.TITLE_Y1 and y + h > A.TITLE_Y0):
            continue
        if (A.self_and_ancestors(parents, eid) - {eid}) & hit:
            continue                      # a child of a box already hit
        hit.add(eid)
        title_hits.append(f"{eid} (box) touches the title zone — move it ≥{_px(A.TITLE_H - y)}px "
                     f"down (y ≥ {A.TITLE_H}), or to the right of the title (x ≥ {_px(right)})")

    return outside, title_hits, round(H) > round(W)


# ---- the box table -----------------------------------------------------------
def _box_table(by_id, texts):
    """The `BOXES` table: `id x y w h` of every element named in a detail line,
    in document order, at most MAX_DETAIL rows. An id counts as named if it
    appears as a whole word; an id like `door` can therefore add an extra row,
    which is harmless and kept in check by the cap."""
    text = "\n".join(texts)
    named = [eid for eid in by_id
               if re.search(r"(?<![\w-])" + re.escape(eid) + r"(?![\w-])", text)]
    if not named:
        return []
    shown, rest = named[:MAX_DETAIL], named[MAX_DETAIL:]
    header = (f"{len(shown)} of {len(named)}" if rest else str(len(named))) + " (id x y w h)"
    id_w = max(len(eid) for eid in shown)
    lines = [_summary_row("BOXES", header)]
    for eid in shown:
        x, y, w, h = A._rect(by_id[eid])
        lines.append(f"  {eid:<{id_w}} {x:.0f} {y:.0f} {w:.0f} {h:.0f}")
    if rest:
        lines.append(f"  (+{len(rest)} not shown: --measure={','.join(rest)})")
    return lines


# ---- the chain ---------------------------------------------------------------
def _bent_lines(spec):
    """The bent lines (not one-dimensional): `(rels, [(name, legs, manual,
    diagnosis)])`, laid out on a fresh copy of the spec the same way as the
    diagram."""
    by_id_k, _, rels_k = A.validate(spec)
    A.layout(spec)
    bends = []
    for r in rels_k:
        if r["_nest"]:
            continue
        pts, manual = A.route_of(by_id_k, r)
        if len(pts) > 2:
            bends.append((f"{r['from']} → {r['to']}", len(pts) - 1, manual,
                             None if manual else A.bend_diagnosis(by_id_k, r)))
    return rels_k, bends


def nesting_counts(rels):
    """The nested relationships per conformance: `{"standard": n, "tolerated":
    n, "deviation": n}`, from the `_conformance` that validate() sets on each
    relationship it draws as nesting. An implicit nesting (a relationship to
    something nested deeper) has no table row and so no conformance; it is not
    counted."""
    counts = {c: 0 for c in A.CONFORMANCE}
    for r in rels:
        if r["_nest"] and r.get("_conformance") in counts:
            counts[r["_conformance"]] += 1
    return counts


def _metrics_line(W, H, n_line, bends, found, open_, rels_k):
    """`1200x800 · 12/15 straight lines · 4 crossings · … · nesting: 5
    standard, 2 tolerated, 1 deviation, 2 open`."""
    route_overrides = sum(1 for r in rels_k if not r["_nest"] and r.get("route")
                          and not r.get("_autoroute"))
    nesting = ", ".join(f"{n} {c}" for c, n in nesting_counts(rels_k).items())
    return (f"{W:.0f}x{H:.0f} · {n_line - len(bends)}/{n_line} straight lines · "
            + " · ".join(C.count_text(key, len(found[key]))
                         for key in ("crossings", "lines_through_box", "overlaps"))
            + f" · {pluralize(route_overrides, 'route override')} · "
            f"nesting: {nesting}, {len(open_)} open")


def diagram_and_metrics_line(spec0):
    """`(svg, metrics_line)` of this spec, as the chain produces them, but
    without writing anything or adding to the metrics log. Used by
    `--embed`, which compares the diagram next to the spec with a fresh
    render and puts the metrics line in the layout comment. A `check-geometry`
    line here would count a round that was not one."""
    fresh = lambda: copy.deepcopy(spec0)
    rels = A.validate(fresh())[2]
    n_line = sum(1 for r in rels if not r["_nest"])
    rels_k, bends = _bent_lines(fresh())
    svg, (W, H) = A.render(fresh())
    _, found = C.findings(fresh())
    open_, _ = N.check_spec(fresh())
    return svg, _metrics_line(W, H, n_line, bends, found, open_, rels_k)


def run_chain(args, width=None, no_png=False, rasterizer=None):
    """Run the whole chain and return `(exit_code, report)`.

    `args` are the positional arguments (`spec.json` and optionally `out.svg`),
    `width` is the raw value of `--png-width=` (`None` if the flag is missing,
    `""` for a bare `--png-width`). An error in the spec or the call is a
    `SpecError` or `UsageError` and so exit 2; no report is produced then.
    `rasterizer` can be injected for tests (an object with `render`)."""
    rasterizer = R if rasterizer is None else rasterizer
    spec_path, target, png_width = _check_args(args, width)
    spec0 = _read_spec(spec_path)
    fresh = lambda: copy.deepcopy(spec0)           # each step reads the spec like the standalone script

    # 1 — validate, including the house rules: a broken project-rows block is an
    # error in the spec and should surface before anything is written, not
    # halfway through (otherwise loading is lazy).
    by_id, _parents, rels = A.validate(fresh())
    A._load_project_nesting_rules()
    policy = A.policy_warnings(rels)       # soft: to be named at the review gate
    for line in policy:
        A.warning(line)
    n_nest = sum(1 for r in rels if r["_nest"])
    n_line = len(rels) - n_nest

    # 2 — the soft signals of --validate, here with a remedy
    labels = A.check_labels(fresh())
    rels_k, bends = _bent_lines(fresh())           # (name, legs, manual, diagnosis)
    n_deliberate = sum(1 for k in bends if k[2])
    # on a bare spec the 2D layout has already weighed the bends against all
    # other findings: moving things can only make it worse, so no soft warning
    laid_out = A._is_bare(fresh()) and n_line > 0
    n_laid_out = len(bends) - n_deliberate if laid_out else 0

    # 3 — write the SVG, even if findings follow
    spec_r = fresh()
    svg, (W, H) = A.render(spec_r)
    svg_path = target or os.path.splitext(spec_path)[0] + ".svg"
    try:
        with open(svg_path, "w", encoding="utf-8", newline="\n") as f:   # LF on Windows too
            f.write(svg + "\n")
    except OSError as e:
        raise A.UsageError(f"cannot write it ({e.strerror or e})", source=svg_path)

    # 4 — the nine geometry checks, 5 — the nesting check, 6 — the diagram checks
    n_segs, found = C.findings(fresh())
    open_, justified = N.check_spec(fresh())
    outside, title_hits, portrait = diagram_checks(spec_r, W, H)
    by_id_r = A.validate(spec_r)[0]

    geometry = sum(len(v) for v in found.values())
    hard = geometry + len(open_) + len(outside) + len(title_hits)
    soft = (len(labels) + (len(bends) - n_deliberate - n_laid_out) + (1 if portrait else 0)
            + len(policy))
    exit_code = 1 if hard else 0

    # 7 — the PNG, even if there are findings
    png_status, png_name = "skipped", None
    if no_png:
        png_line = _summary_row("PNG", "skipped (--no-png)")
    else:
        base = os.path.splitext(os.path.basename(spec_path))[0]
        short_hash = hashlib.sha1(os.path.realpath(spec_path).encode("utf-8")).hexdigest()[:8]
        png_path = os.path.join(tempfile.gettempdir(), f"archimate-kit-{base}-{short_hash}.png")
        px_width = png_width or min(round(W), R.MAX_WIDTH)
        png_name, size, failed = rasterizer.render(svg_path, png_path, px_width, W, H)
        if png_name:
            png_status = "ok"
            note = f" (first failed: {', '.join(failed)})" if failed else ""
            png_line = _summary_row("PNG", f"{png_path} · {size[0]}x{size[1]} · {png_name}{note}")
        else:
            png_status = "failed" if failed else "no_rasterizer"
            what = (f"{', '.join(failed)} produced no usable PNG" if failed
                   else "no suitable rasterizer found")
            ql = (" (qlmanage is on PATH, but it crops the diagram, so it is not used)"
                  if shutil.which("qlmanage") else "")
            png_line = _summary_row("PNG", f"NONE — {what}{ql}. Open {svg_path} in a viewer and "
                                     f"look at it, or report step 5 as NOT DONE.")

    # ---- the report ----
    texts = []                                  # detail lines for the box table
    result = [f"chain {os.path.basename(spec_path)} · {pluralize(len(by_id), 'element')} · "
           f"{pluralize(n_line, 'line')} · {W:.0f}x{H:.0f}"]

    notes = ([f"{n_deliberate} intentional"] if n_deliberate else []) \
        + (["laid out by the generator"] if n_laid_out else [])
    result.append(_summary_row("SPEC", f"valid · {pluralize(len(bends), 'bent line')}"
                             + (f" ({'; '.join(notes)})" if notes else "")
                             + f" · {pluralize(len(labels), 'label warning')}"))
    lines, t = _category("WIDE LABEL", "wide labels", labels,
                         full_list="archimate-view.py --validate")
    result += lines
    texts += t
    bent = [f"{name} ({legs} legs): " + ("manual `route`, intentional" if manual
                                          else "laid out by the generator, accepted" if laid_out
                                          else diagnosis)
            for name, legs, manual, diagnosis in bends]
    lines, t = _category("BENT", "bent lines", bent, full_list="archimate-view.py --measure")
    result += lines
    texts += t

    result.append(_summary_row("DIAGRAM", f"{svg_path} · {W:.0f}x{H:.0f}"))

    summary = [C.count_text(key, len(found[key])) for key, *_ in CATEGORIES if found[key]]
    result.append(_summary_row("GEOMETRY", pluralize(geometry, "finding")
                                  + (": " + " · ".join(summary) if summary else "")))
    for key, name, _singular, plural, advice in CATEGORIES:
        lines, t = _category(name, plural, found[key], advice)
        result += lines
        texts += t

    result.append(_summary_row("NESTING", f"{len(open_)} open · "
                               + pluralize(len(justified), "drawn as a line", "drawn as lines")))
    for o in open_:                               # every open case gets a detail line
        text = re.sub(r"^OPEN\s+", "", o)
        result.append(_detail("OPEN", text))
        texts.append(text)

    result.append(_summary_row("CANVAS", f"{len(outside)} off canvas · {len(title_hits)} on the "
                               f"title · portrait: {'yes' if portrait else 'no'}"))
    for cat, items in (("OFF CANVAS", outside), ("ON TITLE", title_hits)):
        result += [_detail(cat, i) for i in items]
        texts += items
    if portrait:
        result.append(_detail("PORTRAIT", f"{W:.0f}x{H:.0f} — taller than wide: a portrait "
                                          f"diagram runs down the page in a document. Lay the "
                                          f"chain out as a band from left to right, or fold it "
                                          f"(notation.md §5.1, landscape tip)"))

    result += _box_table(by_id_r, texts)
    result.append(png_line)

    metrics_line = _metrics_line(W, H, n_line, bends, found, open_, rels_k)
    result.append(_summary_row("Metrics:", metrics_line))
    if not exit_code:
        result.append(A.legend(fresh()))
    if exit_code:
        outcome = (f"exit 1 — {pluralize(hard, 'finding')}: "
                   + ("fix them together in one edit" if hard > 1 else "fix it"))
    elif soft:
        outcome = (f"exit 0 — green, but {pluralize(soft, 'soft warning')}: mention "
                   + ("them" if soft > 1 else "it") + " at the review gate")
    else:
        outcome = "exit 0 — green"
    if open_ and A._is_bare(fresh()):
        # an open nesting case is a modeling error: fix it in the bare spec and
        # let the generator lay it out again; pinning would freeze the layout
        # of the wrong model
        cases = "the open nesting case" if len(open_) == 1 else "the open nesting cases"
        outcome += (f" — the spec is bare: fix {cases} in the model first "
                    "(`--nest`, without `--pin-layout`) and run again")
    elif exit_code and A._is_bare(fresh()):
        # a single `pos` on a bare spec sends the whole diagram back to the 1D
        # layout; a soft warning needs no edit (fast path), so no hint there
        outcome += " — the spec is bare: `--pin-layout` first, only then move things"
    result.append(_summary_row("RESULT", outcome))

    # The metrics hook runs only now, never on exit 2: one `check-geometry`
    # line (via the shared helper, so with the same keys as the standalone
    # check) and one `chain` line.
    C.log_check_metrics(spec_path, n_segs, found)
    conformance = nesting_counts(rels_k)
    A.log_metrics("chain", spec_path, exit=exit_code, findings=hard, bent_lines=len(bends),
              label_warnings=len(labels), nesting_open=len(open_),
              nesting_as_line=len(justified), nesting_standard=conformance["standard"],
              nesting_tolerated=conformance["tolerated"],
              nesting_deviation=conformance["deviation"], off_canvas=len(outside),
              on_title=len(title_hits), portrait=portrait, width=round(W), height=round(H),
              png=png_status, rasterizer=png_name)
    return exit_code, "\n".join(result)
