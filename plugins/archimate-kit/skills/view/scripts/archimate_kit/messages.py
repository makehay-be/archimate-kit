# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""Shared helpers for what the tools print.

- The column widths of report labels and detail lines.
- pluralize(): real singular and plural forms ("1 finding", "3 findings")
  instead of "finding(s)".
- warning(): a WARNING line on stderr, which never changes an exit code.
- migrate_hint(): the WARNING line for a file that uses names of 0.x, which
  1.0 no longer reads; it names `--migrate`, which converts them.
- error_lines(): the ERROR lines for a SpecError or UsageError, one per
  problem: `ERROR       x.json: <message>`, `ERROR       command line: <message>`;
  a message of several lines continues 12 columns in.
- run_entry_point(): how every script ends. It writes UTF-8 on stdout and
  stderr, and turns a SpecError or UsageError into its ERROR lines and exit 2.
"""
import os
import shlex
import sys

from .errors import SpecError, UsageError

LABEL_WIDTH = 12        # report labels and diagnostic prefixes end at this column
DETAIL_WIDTH = 15       # the label field of a detail line, after two spaces

_hinted = set()               # the files that got a --migrate hint
DEMO_SOURCE = "demo spec"     # how an ERROR line names the built-in demo spec
current_source = DEMO_SOURCE  # the spec being read; load_spec() sets it


def pluralize(n, singular, plural=None):
    """`1 finding`, `3 findings`; pass `plural` for irregular forms."""
    return f"{n} {singular if n == 1 else (plural or singular + 's')}"


def warning(line, stream=None):
    """A diagnostic on stderr that does not change the exit code:

        WARNING     x.json: unknown key "fotter" in the spec. Did you mean "footer"?"""
    print("WARNING".ljust(LABEL_WIDTH) + line, file=stream or sys.stderr)


def bent(line, stream=None):
    """A line that is not straight, on stderr; it does not change the exit code:

        BENT        a → b (3 legs). Align the two elements (notation.md §5.1) or keep the bend on purpose."""
    print("BENT".ljust(LABEL_WIDTH) + line, file=stream or sys.stderr)


def migrate_hint(path, olds, stream=None, run=None):
    """Once per file per process: the WARNING line for a file at `path` that
    uses the 0.x names `olds` (from data/migrate-0x.json). 1.0 does not read
    them; `--migrate` converts the file (or, with `run`, the folder or file
    named there). The line is guidance only: it never changes an exit code.

        WARNING     x.json: van, naar are 0.x names, which 1.0 does not read. Run: archimate-view.py --migrate x.json --write"""
    key = os.path.realpath(path)
    if key in _hinted or not olds:
        return
    _hinted.add(key)
    names = ", ".join(olds)
    noun = "file" if all("/" in o for o in olds) else "name"
    verb = f"is a 0.x {noun}" if len(olds) == 1 else f"are 0.x {noun}s"
    warning(f"{path}: {names} {verb}, which 1.0 does not read. "
            f"Run: archimate-view.py --migrate {shlex.quote(run or path)} --write", stream)


def set_source(path):
    """Name `path` in the ERROR lines of a SpecError without its own source."""
    global current_source
    current_source = path


def error_lines(error):
    """The ERROR lines for a SpecError or UsageError, one per problem.

        ERROR       x.json: element 'a' has no `label` as a string
        ERROR       command line: unknown flag --plat. Did you mean --view?"""
    if isinstance(error, UsageError):
        source, problems = error.source or "command line", [str(error)]
    else:
        source, problems = error.source or current_source, error.problems
    lines = []
    for problem in problems:
        first, *rest = problem.split("\n")
        lines.append("ERROR".ljust(LABEL_WIDTH) + f"{source}: {first}")
        lines += [" " * LABEL_WIDTH + line for line in rest]
    return lines


def use_utf8_streams():
    """Write stdout and stderr as UTF-8 with LF, whatever the console says.

    The output contains →, —, ⊃ and ▓; on a console with another encoding
    (cp1252 on Windows, or PYTHONIOENCODING=ascii) printing them would crash.
    The labels a parser reads are ASCII, so they come out the same either
    way. No newline translation, because `--plantuml`, `--nest` and
    `--pin-layout` print a file: redirected, it is the same on every platform.
    LF stays LF (Windows would make it CRLF), and the CRLF of a CRLF spec
    stays CRLF (Windows would make it CR CR LF)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", newline="\n")
        except (AttributeError, ValueError):
            pass                  # not a text stream that can be reconfigured


def run_entry_point(main, argv):
    """Run `main(argv)` as a script and return its exit code.

    A SpecError or UsageError becomes its message on stderr and exit 2, so
    that every script keeps the same exit codes: 0 ok, 1 findings, 2 an error
    in the spec or the invocation."""
    use_utf8_streams()
    set_source(DEMO_SOURCE)         # a spec read by an earlier call is not this one's
    try:
        return main(argv)
    except (SpecError, UsageError) as e:
        for line in error_lines(e):
            print(line, file=sys.stderr)
    return 2
