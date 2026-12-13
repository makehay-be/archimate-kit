# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""`archimate-view.py --doctor` — can this environment fully run the skill?

Run this once in every new environment (Copilot, Claude Code, Cowork, CI).
doctor.sh is a thin wrapper around it for environments where python3 may be
missing: it says so with exit 2, and otherwise runs `archimate-view.py
--doctor`. `archimate-view.py --start` calls check() in-process.

Two questions:
  1. Is there a python3 with a complete standard library? Without it the
     generator does not work and the skill offers only the modeling
     discipline, not a diagram.
  2. Is there a rasterizer? Without a raster image nobody — human or model —
     can *look* at the diagram, and that is step 5 of the check chain: the
     only step that catches errors no script sees.

The rasterizer detection (question 2) lives in `rasterizer.py`, which the
chain (`archimate-view.py --chain`) also uses to make the PNG. Besides, the
check looks for an old install under the former name `archimate-svg`
(old_installs()); finding one changes no exit code.

Exit 0 = fully usable. 1 = usable without the visual check. 2 = not usable.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

# This module also runs standalone, without the package (archimate-view.py --doctor
# loads it by path): on a Python that is too old, the package itself may not
# load, and this test must still say so. So it imports nothing from the
# package at the top.
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
SPEC = os.path.join(SCRIPTS, "..", "references", "examples", "generator-chain.json")
OUT_SVG = os.path.join(tempfile.gettempdir(), "archimate-kit-doctor.svg")


def run_script(out, *args, timeout=None):
    """Run one of our scripts; True on exit 0."""
    env = dict(os.environ)
    # UTF-8, not the locale: the scripts write UTF-8 on every platform, and
    # Windows would otherwise read their → and — as cp1252.
    r = subprocess.run([sys.executable] + list(args), capture_output=True,
                       encoding="utf-8", errors="replace", timeout=timeout, env=env)
    for stream in (r.stdout, r.stderr):
        if stream.strip():
            out("   " + stream.strip().replace("\n", "\n   "))
    return r.returncode == 0


# The lower bound is the oldest CPython version that upstream still supports
# (devguide.python.org/versions). After each end-of-life in October it is
# raised in the next minor release; test_twins.py keeps README and CI in
# sync.
MIN_PYTHON = (3, 11)


OLD_NAME = "archimate-svg"


def old_installs(cwd=None):
    """Where an install under the former name `archimate-svg` still lives:
    the Claude Code plugin in ~/.claude/plugins/installed_plugins.json, a
    skill folder in ~/.copilot/skills, ~/.agents/skills or ~/.claude/skills,
    and .github/skills/archimate-svg in the repo around `cwd`. Returns
    `(where, advice)` pairs: each kind is removed in its own way. `~` comes
    from HOME, so a test can point it at an empty folder. Reads local files
    only."""
    home = os.path.expanduser("~")
    found = []
    registry = os.path.join(home, ".claude", "plugins", "installed_plugins.json")
    try:
        with open(registry, encoding="utf-8") as f:
            plugins = json.load(f).get("plugins", {})
    except (OSError, ValueError, AttributeError):
        plugins = {}
    if isinstance(plugins, dict):
        found += [(f"{registry} ({key})", f"remove it with /plugin uninstall {key}")
                  for key in sorted(plugins) if key.split("@")[0] == OLD_NAME]
    for parent in (".copilot", ".agents", ".claude"):
        folder = os.path.join(home, parent, "skills", OLD_NAME)
        if os.path.isdir(folder):
            found.append((folder, "delete this folder"))
    here = os.path.abspath(cwd or os.getcwd())
    while True:
        folder = os.path.join(here, ".github", "skills", OLD_NAME)
        if os.path.isdir(folder):
            found.append((folder, "delete this folder"))
            break
        if os.path.exists(os.path.join(here, ".git")) or os.path.dirname(here) == here:
            break
        here = os.path.dirname(here)
    return found


def check(out=print, timeout=None):
    """Run the environment check; return the exit code (0, 1 or 2).

    `out` receives every report line (print by default); `timeout` limits
    the chain as a whole, in seconds. The checks themselves are below."""

    out("== archimate-kit — environment check ==\n")
    for where, advice in old_installs():
        out(f"WARN  old {OLD_NAME} install at {where}: {advice}")

    # --- 1. python3 ---------------------------------------------------------
    out(f"ok    python3 → {sys.version.split()[0]}  ({sys.executable})")
    if sys.version_info < MIN_PYTHON:
        out(f"FAIL  python {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer is required.")
        return 2

    try:
        import json, math                                    # noqa: F401
        import importlib.util                                # noqa: F401
        from xml.sax.saxutils import escape                  # noqa: F401
    except ImportError as e:
        out(f"FAIL  the standard library is incomplete: {e}")
        return 2
    out("ok    standard library is complete — no pip install needed")

    if not os.path.exists(SPEC):
        out(f"FAIL  example spec not found at {SPEC}")
        out("      Run the check from the skill folder, not from a loose copy of the script.")
        return 2

    # --- 2. the check chain, steps 1 through 4 ------------------------------
    out("\n-- chain on the example spec --")
    view = os.path.join(SCRIPTS, "archimate-view.py")
    steps = [
        ("validate", [view, SPEC, "--validate"]),
        ("render",   [view, SPEC, OUT_SVG]),
        ("geometry", [view, SPEC, "--check-geometry"]),
        ("nesting",  [view, SPEC, "--check-nesting"]),
    ]
    deadline = None if timeout is None else time.monotonic() + timeout
    for name, cmd in steps:
        left = None if deadline is None else max(1, deadline - time.monotonic())
        if not run_script(out, *cmd, timeout=left):
            out(f"FAIL  step '{name}' failed — see the message above.")
            return 2

    # --- 3. rasterizer for step 5 -------------------------------------------
    out("\n-- rasterizer for the visual check (step 5) --")

    # The detection (is the command present, is it really ImageMagick, does it
    # render via librsvg) lives in rasterizer.py: the chain renders with the
    # same ladder.
    if __package__:
        from . import rasterizer
    else:                               # standalone: load the file next to this one
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "archimate_kit_rasterizer", os.path.join(HERE, "rasterizer.py"))
        rasterizer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rasterizer)

    chosen, warning = rasterizer.detect()
    if chosen is None and warning:
        out("WARN  " + warning)

    if chosen is None:
        out("WARN  no rasterizer found.")
        out("      The chain runs here on 5 of its 6 steps. Step 5, looking at")
        out("      the diagram, cannot run, and it is the step that catches")
        out("      errors no script can see. Say so explicitly; do not skip it")
        out("      silently.")
        out("      Install one: librsvg (rsvg-convert) or `pip install cairosvg`.")
        out("\nRESULT: usable, but without the visual check.  (exit 1)")
        return 1

    out(f"ok    rasterizer → {chosen}")
    out(f"\nRESULT: fully usable.  (exit 0)\nDiagram: {OUT_SVG}")
    return 0
