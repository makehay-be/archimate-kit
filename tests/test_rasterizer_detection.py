#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_rasterizer_detection.py — tests the rasterizer detection of archimate-view.py --doctor.

Why this exists: the detection must tell whether ImageMagick renders SVG via
librsvg or via its own XML parser. That difference decides whether step 5 of
the check chain is reliable, and it cannot be tested on a machine without
ImageMagick. So here we feed the function real `-list format` output from two
environments instead of a live installation.

The detection itself lives in `rasterizer.py` (which the chain also uses for
rendering); `archimate-view.py --doctor` imports it. This test imports the same module,
and checks both separate questions (is the command ImageMagick, does it
render via librsvg) and the ladder that strings them together.

    python3 test_rasterizer_detection.py

Exit 0 = detection is correct.
"""
import importlib.util
import os
import subprocess
import sys
import types

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401

# Verbatim output of `convert -list format` in a Cowork sandbox
# (ImageMagick 6, no `magick` wrapper) — the delegate is XML, so NOT suitable.
COWORK = (
    "  SVG* SVG       rw+   Scalable Vector Graphics (XML 2.9.13)\n"
    "  SVGZ* SVG      rw+   Compressed Scalable Vector Graphics (XML 2.9.13)\n"
)
# Same output on a build *with* a librsvg delegate — this one *is* suitable.
WITH_RSVG = (
    "  SVG* SVG       rw+   Scalable Vector Graphics (RSVG 2.40.21)\n"
    "  SVGZ* SVG      rw+   Compressed Scalable Vector Graphics (RSVG 2.40.21)\n"
)
# A build without SVG support: no SVG line, so no verdict is possible.
NO_SVG = "  PNG* PNG       rw+   Portable Network Graphics (1.6.40)\n"

# --- `-version` output, for is_imagemagick -----------------------------------
# Real ImageMagick.
IM_VERSION = (
    "Version: ImageMagick 7.1.1-29 Q16-HDRI x86_64 22208 "
    "https://imagemagick.org\n"
    "Copyright: (C) 1999 ImageMagick Studio LLC\n")
# C:\WINDOWS\system32\convert.exe — the Windows FAT-to-NTFS conversion tool.
# shutil.which("convert") finds it on *every* Windows machine. Taken for a
# rasterizer, this output gave exit 0 on a machine without ImageMagick.
WINDOWS_CONVERT = "Invalid parameter - -version\n"


def _load_function():
    """Load `rasterizer.py` fresh, without putting it in `sys.modules`."""
    spec = importlib.util.spec_from_file_location(
        "rasterizer_detection", os.path.join(HERE, "archimate_kit", "rasterizer.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _mock(mod, output=None, error=None):
    """Replace subprocess in the loaded module with a fixed output or an
    error."""
    def run(*a, **k):
        if error is not None:
            raise error
        return types.SimpleNamespace(stdout=output, stderr="")
    mod.subprocess = types.SimpleNamespace(
        run=run, SubprocessError=subprocess.SubprocessError)


DELEGATE = [
    ("Cowork, ImageMagick 6 with XML delegate", COWORK, False),
    ("build with librsvg delegate", WITH_RSVG, True),
    ("build without SVG support", NO_SVG, None),
]
NAMESAKE = [
    ("real ImageMagick", IM_VERSION, True),
    ("Windows convert.exe (FAT→NTFS)", WINDOWS_CONVERT, False),
]

mod = _load_function()
failures = 0
total = 0

print("-- imagemagick_uses_rsvg: does this build render through librsvg? --")
for name, output, expected in DELEGATE:
    _mock(mod, output)
    actual = mod.imagemagick_uses_rsvg("convert")
    ok = actual is expected
    failures += not ok
    total += 1
    print(f"{'ok  ' if ok else 'FAIL'}  {name:42} → {actual!r} (expected {expected!r})")

print("\n-- is_imagemagick: is this ImageMagick, or a namesake? --")
for name, output, expected in NAMESAKE:
    _mock(mod, output)
    actual = mod.is_imagemagick("convert")
    ok = actual is expected
    failures += not ok
    total += 1
    print(f"{'ok  ' if ok else 'FAIL'}  {name:42} → {actual!r} (expected {expected!r})")

_mock(mod, error=OSError("file not found"))
actual = mod.is_imagemagick("convert")
ok = actual is False
failures += not ok
total += 1
print(f"{'ok  ' if ok else 'FAIL'}  {'command does not start':42} → {actual!r} (expected False)")



# --- the ladder itself: which rung wins, and what drops out -----------------
def _mock_ladder(mod, present, version=None, list_format=None):
    """Set up an environment with only the commands in `present`. `convert`
    and `magick` answer `-version` with `version` (default: real ImageMagick)
    and `-list format` with `list_format` (default: *with* librsvg)."""
    version = IM_VERSION if version is None else version
    list_format = WITH_RSVG if list_format is None else list_format

    def which(cmd):
        return "/stub/" + cmd if cmd in present else None

    def run(cmd, *a, **k):
        output = version if cmd[1:] == ["-version"] else list_format
        return types.SimpleNamespace(stdout=output, stderr="")
    mod.shutil = types.SimpleNamespace(which=which)
    mod.subprocess = types.SimpleNamespace(
        run=run, SubprocessError=subprocess.SubprocessError)


def _no_cairosvg():
    """Make `import cairosvg` fail (a `None` in sys.modules). Return what must
    be restored."""
    old = sys.modules.get("cairosvg", False)
    sys.modules["cairosvg"] = None
    return old


def _restore_cairosvg(old):
    if old is False:
        sys.modules.pop("cairosvg", None)
    else:
        sys.modules["cairosvg"] = old


def _check(name, actual, expected):
    global failures, total
    ok = actual == expected
    failures += not ok
    total += 1
    print(f"{'ok  ' if ok else 'FAIL'}  {name:42} → {actual!r} (expected {expected!r})")


print("\n-- detect: the order of the ladder --")
ALL = ["rsvg-convert", "inkscape", "magick", "convert", "qlmanage",
         "chromium", "google-chrome"]
# qlmanage crops instead of scaling: the chain does not render with it, so
# the detection skips it too, and the next rung counts
EXPECTED = ["rsvg-convert (librsvg)", "Inkscape", "ImageMagick + librsvg",
            "ImageMagick + librsvg", "headless Chromium", "headless Chromium",
            "headless Chrome"]
old_cairo = _no_cairosvg()
actual = []
for i in range(len(ALL)):
    _mock_ladder(mod, ALL[i:])          # each time the top rung drops out
    actual.append(mod.detect()[0])
_check("rsvg-convert, Inkscape, magick, convert, ...", actual, EXPECTED)

print("\n-- detect: an ImageMagick namesake is skipped --")
_mock_ladder(mod, ["convert", "google-chrome"], version=WINDOWS_CONVERT)
_check("Windows convert.exe, then headless Chrome", mod.detect(),
            ("headless Chrome", None))

print("\n-- detect: cairosvg comes last --")
sys.modules["cairosvg"] = types.ModuleType("cairosvg")
actual = []
for present in (["chromium"], ["qlmanage"], []):
    _mock_ladder(mod, present)
    actual.append(mod.detect()[0])
_check("a command goes before cairosvg", actual,
            ["headless Chromium", "cairosvg (python)", "cairosvg (python)"])
_restore_cairosvg(old_cairo)

print("\n-- detect: nothing found --")
old_cairo = _no_cairosvg()
_mock_ladder(mod, ["convert"], list_format=COWORK)
raster, warning = mod.detect()
_mock_ladder(mod, [])
_check("no rasterizer: None, with a warning for XML",
            (raster, bool(warning) and "without a librsvg delegate" in warning,
             mod.detect()),
            (None, True, (None, None)))
_mock_ladder(mod, ["qlmanage"])
_check("only qlmanage: None, with a warning", mod.detect(),
            (None, "qlmanage (macOS) is present, but it crops the diagram instead of "
                   "scaling it, so the chain does not use it."))
_restore_cairosvg(old_cairo)

print(f"\n{total - failures}/{total} passed")
sys.exit(1 if failures else 0)
