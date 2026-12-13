# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""Turnaround time (--estimate, --start), progress, and embedding in a
document (--embed), plus the measurement hook."""
import copy
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from .errors import UsageError, SpecError
from .rules import _find_house_rules_path, old_names, project_language
from .validate import validate
from .layout import layout
from .legend import legend, type_names
from .messages import LABEL_WIDTH, migrate_hint, pluralize


# ---- turnaround time and embedding ---------------------------------------------
# The expected turnaround time of a diagram, from the English baseline on the
# text bench (benchmarks/harness.py, HARNESS_VERSION 7,
# n = 3, claude-sonnet-5-5 at low effort): the median of turn 1 (up to the
# gate) and of turn 2 (the embedding). The numbers hold for that model. The
# Dutch bench on claude-sonnet-5 took three to four and a half times as long
# on an older version of the kit; most of that is likely, but not provably,
# down to the model and the CLI. One bench gives one data point, so
# the model is simple: a fixed cost (loading the skill, reading the procedure,
# the gate) plus a cost per word of the source, chosen so that the bench lands
# on its median, rounded to ESTIMATE_STEP. A new measurement updates the
# numbers. No measurement carries ESTIMATE_FIXED, ESTIMATE_AFTER_DIAGRAM or
# ESTIMATE_ROUND on its own: ESTIMATE_FIXED and ESTIMATE_ROUND keep roughly
# their old share of ESTIMATE_DIAGRAM. ESTIMATE_AFTER_DIAGRAM is printed, so
# it is a multiple of ESTIMATE_STEP; because 5 is the smallest step, its share
# rose from 16% to 24%.
BENCH_WORDS = 254            # words in benchmarks/bench-text.md, as estimate() counts them
ESTIMATE_DIAGRAM = 21        # s to the gate: median of turn 1 (21.2 s)
ESTIMATE_FIXED = 13          # s of that, independent of the source;
                             # chosen by eye, not measured
ESTIMATE_EMBED = 4           # s from approval to the embedded diagram: median of
                             # turn 2 (4.3 s)
ESTIMATE_AFTER_DIAGRAM = 5   # s from the last --view to the gate (reporting);
                             # chosen by eye, not measured
ESTIMATE_ROUND = 5           # s for an extra round (fixing, --view);
                             # chosen by eye, not measured
ESTIMATE_STEP = 5            # every estimate is rounded to this many s;
                             # chosen by eye, not measured


def _round5(s):
    return max(ESTIMATE_STEP, int(ESTIMATE_STEP * round(s / ESTIMATE_STEP)))


CLOCK_MAX_AGE = 1800  # s: an older start clock belongs to a previous diagram;
                      # the 30 minutes are chosen by eye, not measured


def _clock_path():
    """The start clock of the diagram in this working directory, in the
    system's temp directory."""
    key = hashlib.sha1(os.path.abspath(os.getcwd()).encode("utf-8")).hexdigest()[:12]
    return os.path.join(tempfile.gettempdir(), f"archimate-kit-clock-{key}.json")


# The keys of the clock file
CLOCK_KEYS = ("diagram", "embed")


def clock():
    """The seconds elapsed since `--estimate` in this working directory, with
    the estimate alongside (`(elapsed, diagram, embedding)`), or None without
    a valid start clock."""
    try:
        with open(_clock_path(), encoding="utf-8") as f:
            k = json.load(f)
    except (OSError, ValueError):
        return None
    try:
        elapsed = time.time() - float(k["start"])
        if not 0 <= elapsed <= CLOCK_MAX_AGE:
            return None
        return elapsed, int(k[CLOCK_KEYS[0]]), int(k[CLOCK_KEYS[1]])
    except (ValueError, KeyError, TypeError):
        return None


def estimate(source):
    """`--estimate source`: the expected time to the diagram and to the
    embedding, from the size of the source (a file; `File#Heading` counts the
    whole file). Without a readable source: the median of the bench. Also
    sets the start clock, so `--view` and `--embed` can show the elapsed
    time."""
    source_path = source.split("#")[0] if source and not os.path.exists(source) else source
    try:
        with open(source_path, encoding="utf-8") as f:
            words = len(f.read().split())
        note = ""
    except (OSError, TypeError, UnicodeDecodeError):
        words, note = BENCH_WORDS, " (source not read: median of the text bench)"
    diagram_s = ESTIMATE_FIXED + (ESTIMATE_DIAGRAM - ESTIMATE_FIXED) * words / BENCH_WORDS
    diagram_s, embed_s = _round5(diagram_s), _round5(diagram_s + ESTIMATE_EMBED)
    try:
        with open(_clock_path(), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"start": time.time(), CLOCK_KEYS[0]: diagram_s, CLOCK_KEYS[1]: embed_s}, f)
    except OSError:
        pass
    return f"expected: ~{diagram_s} s to the diagram, ~{embed_s} s to embedding{note}"


def _row(label, text):
    """A summary line: the label in a field of LABEL_WIDTH, then the text. A
    label of 11 characters (ENVIRONMENT, HOUSE RULES) still gets one space."""
    return label.ljust(LABEL_WIDTH) + text


def start(source):
    """`--start source`: everything the agent needs before modeling, in one
    call: the start clock and the estimate (`--estimate`), the outcome of the
    doctor check, the house rules *with* their content (`--house-rules`
    plus the Read), and the vocabulary (`--types`). Why: each of these used to
    be a turn of its own, and a turn costs time regardless of what it says."""
    result = [_row("START", estimate(source))]
    report = []
    try:
        # in-process: the doctor check as a module, not another Python
        from . import environment as env_test
        code = env_test.check(out=report.append, timeout=60)
    except subprocess.TimeoutExpired as err:
        code, report = None, [f"RESULT: the environment check did not run ({err})"]
    except Exception:                    # noqa: BLE001 — as when it ran as a separate
        code = 1                         # process: a crash is exit 1, and --start goes on
    # the summary line starts with RESULT (RESULTAAT in 0.x; the prefix matches both)
    line = next((x for x in "\n".join(report).splitlines() if x.startswith("RESULT")),
                f"RESULT: unknown (exit {code})")
    line = re.sub(r"\s*\n\s*", " ", line)  # always one line, whatever an error message holds
    result.append(_row("ENVIRONMENT", line.split(':', 1)[1].strip()))
    try:
        from . import environment
        for where, advice in environment.old_installs():
            result.append(f"WARNING     old {environment.OLD_NAME} install at {where}: {advice}")
    except Exception:                    # noqa: BLE001 — a hint, never a reason to fail
        pass
    rules_path = _find_house_rules_path()
    if rules_path:
        with open(rules_path, encoding="utf-8") as f:
            content = f.read().rstrip()
        result += [_row("HOUSE RULES", f"{rules_path} — these override the defaults in references/:"),
                   content]
    else:
        result.append(_row("HOUSE RULES", "none — the defaults of references/procedure.md §8"))
    result.append("TYPES")
    result += ["  " + r for r in type_names()]
    return result


def _elapsed():
    """` · N s elapsed (expected ~M s to the diagram)` from the start clock, or
    empty."""
    k = clock()
    if not k:
        return ""
    return f" · {int(round(k[0]))} s elapsed (expected ~{k[1]} s to the diagram)"


BAR_WIDTH = 10  # characters in the progress bar; chosen by eye, not measured


def progress_bar(done, what):
    """The progress line: BAR_WIDTH characters (`▓` done, `░` to go) and what
    is still to come."""
    n = min(BAR_WIDTH, max(0, round(BAR_WIDTH * done)))
    return "▓" * n + "░" * (BAR_WIDTH - n) + " " + what


# The moment the agent sees a green diagram is when it decides whether to
# embed: that is where the gate belongs, not only in the procedure.
GATE_HINT = " · stop now: show the diagram, --embed only after confirmation"


def diagram_progress(exit_code):
    total = ESTIMATE_DIAGRAM + ESTIMATE_EMBED
    note = _elapsed()
    if exit_code == 0:
        return progress_bar((ESTIMATE_DIAGRAM - ESTIMATE_AFTER_DIAGRAM) / total,
                    f"diagram ready · ~{ESTIMATE_AFTER_DIAGRAM} s to the review gate{note}"
                    + GATE_HINT)
    rest = ESTIMATE_ROUND + ESTIMATE_AFTER_DIAGRAM
    return progress_bar((ESTIMATE_DIAGRAM - rest) / total,
                f"diagram with findings · ~{rest} s to the review gate: fix them and run "
                f"--view again{note}")


def _obsidian_root(directory):
    """The directory containing `.obsidian`, in `directory` or above it,
    otherwise None."""
    directory = os.path.abspath(directory)
    while True:
        if os.path.isdir(os.path.join(directory, ".obsidian")):
            return directory
        parent = os.path.dirname(directory)
        if parent == directory:
            return None
        directory = parent


# The embed marker. A block between the markers of 0.x (the embed-marker row
# of data/migrate-0x.json) is not read: --embed names it in a WARNING with
# the --migrate hint, and appends a new block.
EMBED_MARKER = "archimate-kit"
OLD_EMBED_MARKER = next(iter(old_names("embed-marker")))

# The provenance line under the diagram: it lands in the user's document, so
# its language follows the house rules, like the legend line.
PROVENANCE = {
    "en": "*Generated from `{source}` with archimate-kit. Do not edit the SVG by hand; edit the spec.*",
    "nl": ("*Herkomst: gegenereerd uit `{source}` met archimate-kit; de SVG wordt niet met "
           "de hand bewerkt, wijzig de spec.*"),
}


def find_blocks(text, base, marker=EMBED_MARKER):
    """The spans `(start, end)` of every block for `base` in `text`, between
    the markers `marker`, in document order."""
    pattern = re.compile(r"<!-- " + re.escape(marker) + r": " + re.escape(base) + r" -->.*?"
                         r"<!-- /" + re.escape(marker) + r": " + re.escape(base) + r" -->", re.DOTALL)
    return [m.span() for m in pattern.finditer(text)]


def embed(spec, spec_path, target):
    """`--embed`: write the six parts of procedure §8 into `target`,
    between `<!-- archimate-kit: <base> -->` and
    `<!-- /archimate-kit: <base> -->`.

    An existing block with that name is replaced, otherwise the block goes at
    the end; the rest of the document stays byte-identical. With more than
    one block for the same name, the first is replaced and the others are
    removed. A block between the 0.x markers is not one: it stays, with the
    --migrate hint on stderr. The diagram must
    already exist and match the spec (a fresh render, byte-identical):
    updating a `_` field after the diagram is fine, since that does not
    change the render. Format: Obsidian (`.obsidian` in the directory of the
    target document or above it), otherwise Markdown."""
    # Concise: the intro is `_intro`, otherwise
    # `desc`; takeaways are optional. Explanation can come later, on request,
    # without slowing down the diagram.
    validate(copy.deepcopy(spec))         # a wrong `_intro` is named as such, not as a missing `desc`
    intro = spec.get("_intro") or ""
    if not intro.strip():                 # an `_intro` of only whitespace falls back to `desc`
        intro = spec.get("desc") or ""
    if not isinstance(intro, str) or not intro.strip():
        raise SpecError("`desc` is missing or empty: write one sentence in the spec about "
                       "what the diagram shows (procedure §5) and run again")
    takeaways = spec.get("_key_points") or []
    if not isinstance(takeaways, list):
        raise SpecError("`_key_points` must be a list of strings (procedure §8, part 6)")
    base = os.path.splitext(os.path.basename(spec_path))[0]
    svg_path = os.path.splitext(spec_path)[0] + ".svg"
    if not os.path.isfile(target):
        raise UsageError("the target document does not exist", source=target)
    from . import chain
    svg, metrics_line = chain.diagram_and_metrics_line(spec)
    try:
        with open(svg_path, encoding="utf-8") as f:
            up_to_date = f.read() == svg + "\n"
    except OSError:
        up_to_date = None
    if not up_to_date:
        raise UsageError(("missing" if up_to_date is None else
                          "does not match the spec (stale or edited by hand)")
                         + ": run --view first", source=svg_path)

    target_dir = os.path.dirname(os.path.abspath(target))
    root = _obsidian_root(target_dir)
    try:
        rel = os.path.relpath(os.path.abspath(svg_path), root or target_dir).replace(os.sep, "/")
    except ValueError:
        # Windows: the diagram and the target are on different drives, so no
        # relative link reaches it, and an absolute one breaks once the
        # document moves.
        raise UsageError("is on another drive than the target document; put the spec on that drive",
                         source=svg_path) from None
    if root:
        diagram_link = "![" + "[" + rel + "]" + "]"
    else:
        diagram_link = f"![{spec.get('title', base)}]({rel})"
    layout = spec.get("_layout", "")
    if not isinstance(layout, str):
        layout = " ".join(map(str, layout)) if isinstance(layout, list) else str(layout)
    layout = layout.strip().replace("-->", "→")
    begin, end = f"<!-- {EMBED_MARKER}: {base} -->", f"<!-- /{EMBED_MARKER}: {base} -->"
    block = "\n".join([
        begin,
        intro.strip(),
        "",
        diagram_link,
        "<!-- layout: " + (layout + "\n" if layout else "") + f"Metrics: {metrics_line} -->",
        "",
        legend(spec),
        "",
        PROVENANCE[project_language()].format(source=os.path.basename(spec_path)),
        *([""] + [f"- {p.strip()}" for p in takeaways] if takeaways else []),
        end])
    with open(target, encoding="utf-8", newline="") as f:
        doc_text = f.read()
    # CRLF if the document holds any CRLF (a mixed document becomes CRLF),
    # else LF; a lone CR (old Mac) is a line break too and becomes LF.
    newline = "\r\n" if "\r\n" in doc_text else "\n"
    doc_text = doc_text.replace("\r\n", "\n").replace("\r", "\n")
    if find_blocks(doc_text, base, OLD_EMBED_MARKER):
        migrate_hint(target, [OLD_EMBED_MARKER])
    spans = find_blocks(doc_text, base)
    if spans:
        new, last = [], 0
        for i, (start, stop) in enumerate(spans):
            if i == 0:
                new += [doc_text[last:start], block]
            else:
                # a duplicate goes, with the blank lines in front of it
                new.append(doc_text[last:start].rstrip("\n"))
            last = stop
        new = "".join(new + [doc_text[last:]])
        what = "replaced" + (f" ({len(spans)} blocks found, merged)" if len(spans) > 1 else "")
    else:
        new = (doc_text.rstrip("\n") + "\n\n" if doc_text.strip() else "") + block + "\n"
        what = "appended (no existing block found)"
    with open(target, "w", encoding="utf-8", newline=newline) as f:
        f.write(new)
    flavor = "Obsidian" if root else "Markdown"
    k = clock()
    status = (f"embedded after {int(round(k[0]))} s · expected ~{k[2]} s" if k
             else "embedded · done")
    return [progress_bar(1, status),
            f"{target}: block {base} {what} · {flavor} · {pluralize(len(takeaways), 'key point')}"]


# The environment variable of the metrics log.
METRICS_LOG_ENV = "ARCHIMATE_METRICS_LOG"


def metrics_log_path():
    """The path in `$ARCHIMATE_METRICS_LOG`, or None."""
    return os.environ.get(METRICS_LOG_ENV) or None


def log_metrics(kind, spec_path=None, **fields):
    """Write one JSON line per script call to `$ARCHIMATE_METRICS_LOG`.

    Why
    ---
    The cost of this route lies in the layout loop, and the unit of that loop
    is the **round**: generate, check, adjust. Anyone who wants to know
    whether an optimization works therefore has to count rounds — and an
    agent that reports its own rounds has to be taken at its word. This hook
    counts them mechanically: every call to the generator or the checker
    leaves a line behind, and the sequence of lines for one diagram *is* the
    loop, including the convergence curve of the findings (14 → 6 → 2 → 0).

    Every line starts with `time`, `kind` (the mode without `--`: render,
    validate, measure, legend, plantuml, embed, chain, check-geometry,
    check-nesting, drawio, archi, migrate) and `spec` (the base name, or
    null), then the fields of that mode. The keys of a line written by 0.x
    map to these in `metrics_log` of data/migrate-0x.json.

    Inert by default. Without the environment variable nothing happens, and a
    write error must never break a run — hence the broad `except`: a
    measurement that makes the measured run fail is worse than no measurement.

    If `$ARCHIMATE_RUN` is also set and non-empty, every line carries the field
    `run` with that value, right after `spec`. That way a shared log file can
    be attributed to a single run (the measurement harness,
    `benchmarks/harness.py`, sets both variables). Without `ARCHIMATE_RUN` the
    line is the same as before this field existed; `ARCHIMATE_RUN` alone does
    nothing.
    """
    log_path = metrics_log_path()
    if not log_path:
        return
    try:
        record = {"time": datetime.datetime.now().isoformat(timespec="seconds"),
                 "kind": kind,
                 "spec": os.path.basename(spec_path) if spec_path else None}
        run = os.environ.get("ARCHIMATE_RUN")
        if run:
            record["run"] = run
        record.update(fields)
        with open(log_path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass
