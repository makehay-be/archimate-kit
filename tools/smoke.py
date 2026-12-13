#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""smoke.py — the main modes of archimate-view.py, once, on any operating system.

Why this exists: the regression suite runs in Linux containers only. A user on
macOS or Windows runs the same script, and a path separator, a console
encoding or a missing tool there would go unnoticed. This script runs each
main mode once on a temporary copy of `order-process.json` (a plain render,
`--view`, `--embed` into an LF document, the exports), checks the exit code
and the files it writes (LF line endings, on Windows too), and leaves the
repo untouched. CI runs it on Linux, macOS and Windows.

    python3 tools/smoke.py

Exit 0 = every mode gave the expected exit code and wrote its file; 1 = at
least one did not. Stdlib only, no network. `--doctor` may give 0 or 1: 1 only
means there is no rasterizer for the PNG.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(REPO, "plugins", "archimate-kit", "skills", "view")
VIEW = os.path.join(SKILL, "scripts", "archimate-view.py")
SPEC = os.path.join(SKILL, "references", "examples", "order-process.json")

# The output has →, — and ·; a console in another encoding (cp1252 on
# Windows) must not stop the smoke from reporting.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


class SmokeFailure(Exception):
    """A check that failed. `with_output` is True when the message already
    holds the tail of the mode's output; otherwise main() adds it."""

    def __init__(self, message, with_output=False):
        super().__init__(message)
        self.with_output = with_output


_last_output = [""]     # the output of the last call, for a failure after it


def _tail(output):
    return "\n      ".join(output.strip().splitlines()[-10:])


def run(*args, expected=(0,)):
    """Run archimate-view.py with `args`; return the completed process, with
    stdout and stderr as text. They are decoded as UTF-8, which is what the
    script writes on every platform (a Windows parent would read cp1252), and
    without newline translation, so a CR in the output stays visible."""
    r = subprocess.run([sys.executable, VIEW] + list(args), capture_output=True,
                       stdin=subprocess.DEVNULL)
    r.stdout = r.stdout.decode("utf-8", errors="replace")
    r.stderr = r.stderr.decode("utf-8", errors="replace")
    output = _last_output[0] = r.stdout + r.stderr
    if r.returncode not in expected:
        raise SmokeFailure(f"exit {r.returncode}, expected {'/'.join(map(str, expected))}\n"
                           f"      {_tail(output)}", with_output=True)
    if "Traceback (most recent call last)" in output:
        raise SmokeFailure(f"a traceback in the output\n      {_tail(output)}", with_output=True)
    return r


def written(path, starts=None):
    """The file at `path` exists, is not empty and has no CR (generated files
    are LF on every platform); with `starts`, its text (after leading white
    space) begins with one of those strings."""
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise SmokeFailure(f"{os.path.basename(path)} was not written")
    with open(path, "rb") as f:
        data = f.read()
    if b"\r" in data:
        raise SmokeFailure(f"{os.path.basename(path)} has CR line endings; generated files are LF")
    if starts:
        head = data[:200].decode("utf-8", errors="replace").lstrip()
        if not head.startswith(starts):
            raise SmokeFailure(f"{os.path.basename(path)} starts with {head[:40]!r}")


def is_xml(path):
    try:
        ET.parse(path)
    except ET.ParseError as e:
        raise SmokeFailure(f"{os.path.basename(path)} is not valid XML: {e}")


def checks(work):
    spec = os.path.join(work, "order-process.json")
    shutil.copyfile(SPEC, spec)

    def version():
        r = run("--version")
        if not r.stdout.startswith("archimate-view "):
            raise SmokeFailure(f"unexpected output {r.stdout.strip()!r}")
        return r.stdout.strip()

    def doctor():
        r = run("--doctor", expected=(0, 1))
        if "RESULT:" not in r.stdout:
            raise SmokeFailure("no RESULT line in the output")
        return f"exit {r.returncode}"

    def validate():
        run(spec, "--validate")

    def render():
        svg = os.path.join(work, "bare.svg")
        run(spec, svg)
        written(svg, starts=("<svg", "<?xml"))
        is_xml(svg)

    def view():
        svg = os.path.join(work, "order-process.svg")
        run(spec, svg, "--view", "--no-png")
        written(svg, starts=("<svg", "<?xml"))
        is_xml(svg)

    def embed():
        # after view(): the diagram next to the spec matches it
        target = os.path.join(work, "target.md")
        with open(target, "wb") as f:
            f.write(b"# Target document\n\nThe view goes here.\n")
        run(spec, target, "--embed")
        with open(target, "rb") as f:
            data = f.read()
        if b"\r" in data:
            raise SmokeFailure("target.md has a CR; an LF document must stay LF")
        if b"<!-- archimate-kit: order-process -->" not in data:
            raise SmokeFailure("no block order-process in target.md")

    def plantuml():
        r = run(spec, "--plantuml")
        puml = os.path.join(work, "order-process.puml")
        with open(puml, "wb") as f:             # as a redirect would: the bytes as printed
            f.write(r.stdout.encode("utf-8"))
        written(puml)
        if "@startuml" not in r.stdout or "@enduml" not in r.stdout:
            raise SmokeFailure("no @startuml … @enduml block in the output")

    def drawio():
        target = os.path.join(work, "order-process.drawio")
        run(spec, target, "--drawio")
        written(target)
        is_xml(target)

    def archi():
        target = os.path.join(work, "order-process.archimate")
        run(spec, target, "--archi")
        written(target)
        is_xml(target)

    return [("--version", version), ("--doctor", doctor), ("--validate", validate),
            ("render to a file", render), ("--view --no-png", view), ("--embed", embed),
            ("--plantuml", plantuml), ("--drawio", drawio), ("--archi", archi)]


def main():
    if len(sys.argv) > 1:
        print(__doc__.strip().splitlines()[0] if sys.argv[1] in ("-h", "--help")
              else f"smoke.py: unknown option '{sys.argv[1]}' (known: --help)")
        return 0 if sys.argv[1] in ("-h", "--help") else 2
    print(f"python {sys.version.split()[0]} on {sys.platform}")
    failed = 0
    with tempfile.TemporaryDirectory(prefix="smoke-", ignore_cleanup_errors=True) as work:
        steps = checks(work)
        for name, fn in steps:
            _last_output[0] = ""
            try:
                detail = fn() or ""
                print(f"ok    {name}  {detail}".rstrip(), flush=True)
            except SmokeFailure as e:
                failed += 1
                extra = "" if e.with_output else f"\n      {_tail(_last_output[0])}"
                print(f"FAIL  {name}\n      {e}{extra}", flush=True)
    if failed:
        print(f"{failed} of {len(steps)} check(s) failed")
        return 1
    print(f"{len(steps)} check(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
