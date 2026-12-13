# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""rasterizer.py — find this environment's rasterizer and make a PNG with it.

Why
---
Step 5 of the check chain is looking at the diagram, and that needs a PNG.
The rasterizer ladder used to be module-level code in `archimate-view.py --doctor`,
which only *detects*. The chain (`archimate-view.py --chain`) must also
*render*, with the same ladder and the same rejections (ImageMagick without
librsvg silently mangles a diagram and therefore does not count). That is why
the detection lives here, in one place: `archimate-view.py --doctor` imports it, and the
chain renders with the same rungs.

`doctor.sh` is only a thin wrapper around `archimate-view.py --doctor`, so this
is the only implementation of the detection.

The ladder
----------
`rsvg-convert`, `inkscape`, `magick`, `convert`, `qlmanage`, `chromium`,
`google-chrome`, and finally `cairosvg` (a Python package, not a program).
`qlmanage` drops out of both detection and rendering: it crops instead of
scaling (`-t -s N` gives a square `N×N` file with only the top-left corner of
the diagram), so its PNG is not an image of the diagram. The doctor check
(`--doctor`) names it when it is the only one, and then exits 1, like the chain
that makes no PNG.

Width has one meaning: the PNG is `N` px wide, never wider than the diagram
itself. To achieve that, each rung gets its own command form (`command_for`).
A rung counts as failed on an error, after a timeout, or if the PNG's aspect
ratio differs from the diagram's by more than 2%: that way a square or
cropped output is never "looked at". Then the next rung is tried.

Only the Python standard library is needed.
"""
import importlib.util
import os
import pathlib
import shutil
import struct
import subprocess
import sys


def _package_constant(name):
    """A constant from archimate_kit/constants.py, read without importing the
    package (which would load the whole generator): the PNG width and the
    layout's width limit are one constant."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "constants.py")
    spec = importlib.util.spec_from_file_location("_archimate_kit_constants", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, name)

# (command, name). Order = preference. `ImageMagick` appears twice because
# the executable is called `magick` (v7) or `convert` (v6); on Windows
# `convert` is also the system tool that converts FAT to NTFS, hence
# `is_imagemagick`.
LADDER = (("rsvg-convert", "rsvg-convert (librsvg)"),
          ("inkscape", "Inkscape"),
          ("magick", "ImageMagick"),
          ("convert", "ImageMagick"),
          ("qlmanage", "qlmanage (macOS)"),
          ("chromium", "headless Chromium"),
          ("google-chrome", "headless Chrome"))
CAIROSVG = "cairosvg (python)"
NOT_FOR_RENDER = ("qlmanage",)      # crops the diagram instead of scaling it

MAX_WIDTH = _package_constant("MAX_WIDTH")  # default PNG width: min(diagram, this)
TIME_OUT = 30                         # seconds per rung; chosen by eye, not measured
# The PNG ratio may deviate this much from the diagram, so that square or
# cropped output fails. The 2% itself is chosen by eye, not measured.
ASPECT_TOLERANCE = 0.02

WARNING_XML = (
    "ImageMagick found, but without a librsvg delegate: it then renders\n"
    "      SVG with its built-in parser, which silently mangles complex\n"
    "      diagrams. It cannot be used for step 5. Install librsvg\n"
    "      (rsvg-convert) or `pip install cairosvg`.")
WARNING_UNKNOWN = (
    "ImageMagick found, but its SVG delegate cannot be determined —\n"
    "      `-list format` shows no SVG entry. Without librsvg, ImageMagick\n"
    "      silently mangles complex diagrams, so it is not treated as\n"
    "      usable. Install librsvg (rsvg-convert) or `pip install cairosvg`.")


def imagemagick_uses_rsvg(cmd):
    """Does this ImageMagick render SVG via librsvg, or via its own parser?

    Without a librsvg delegate, ImageMagick falls back to its internal
    MSVG/XML renderer. That renderer silently mangles complex SVGs — fonts,
    paths and markers come out differently. For step 5 that is worse than *no*
    render: you would then be judging a diagram that is not what the generator
    drew.
    """
    try:
        r = subprocess.run([cmd, "-list", "format"], capture_output=True,
                           encoding="utf-8", errors="replace", timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    for line in r.stdout.splitlines():
        if line.strip().startswith(("SVG ", "SVG*")):
            return "RSVG" in line.upper()
    return None


def is_imagemagick(cmd):
    """Is this really ImageMagick, or a namesake?

    On Windows, `convert` is *also* the name of the system tool that converts
    FAT to NTFS: C:\\WINDOWS\\system32\\convert.exe. shutil.which() always
    finds it, and without this check it was taken for a rasterizer — exit 0
    on a machine without ImageMagick.
    """
    try:
        r = subprocess.run([cmd, "-version"], capture_output=True,
                           encoding="utf-8", errors="replace", timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    return "imagemagick" in ((r.stdout or "") + (r.stderr or "")).lower()


def _probe_rung(cmd, name):
    """One rung of the ladder: `(name, None)` if it is usable,
    `(None, message)` if it was rejected, where `message` explains why and is
    shown when no rung is usable, and `(None, None)` if the command is not
    there (or is a namesake)."""
    if not shutil.which(cmd):
        return None, None
    if name == "ImageMagick":
        if not is_imagemagick(cmd):
            return None, None             # namesake (Windows convert.exe), not a rasterizer
        via_rsvg = imagemagick_uses_rsvg(cmd)
        if via_rsvg is False:
            return None, WARNING_XML
        if via_rsvg is None:
            # This used to be reported as "delegate unknown" and counted
            # as usable. That is the wrong side to fail on: unknown here means
            # that `-list format` lists no SVG line, and if you do not know
            # whether a rasterizer mangles the diagram, it is worthless for
            # step 5.
            return None, WARNING_UNKNOWN
        return "ImageMagick + librsvg", None
    return name, None


def _has_cairosvg():
    try:
        import cairosvg                                   # noqa: F401
    except ImportError:
        return False
    return True


WARNING_CROPS = ("{name} is present, but it crops the diagram instead of scaling "
                 "it, so the chain does not use it.")


def detect():
    """The first rasterizer on the ladder that the chain renders with:
    `(name, warning)`.

    `name` is `None` if there is none. `warning` is the message of the most
    recently rejected rung (an ImageMagick without librsvg, or `qlmanage`)
    and is only meaningful if `name` is `None`: then the reader knows *why* a
    detected command does not count."""
    warning = None
    for cmd, name in LADDER:
        if cmd in NOT_FOR_RENDER:
            if shutil.which(cmd):
                warning = warning or WARNING_CROPS.format(name=name)
            continue
        chosen, message = _probe_rung(cmd, name)
        if message:
            warning = message
        if chosen:
            return chosen, warning
    if _has_cairosvg():
        return CAIROSVG, warning
    return None, warning


def rungs():
    """The rungs to render with, in ladder order and lazily (a generator):
    `(cmd, name)`.

    Skips `qlmanage` (it crops). `cairosvg` comes last, with `cmd` set to
    `None` because it is a Python package and not a program."""
    for cmd, name in LADDER:
        if cmd in NOT_FOR_RENDER:
            continue
        chosen, _ = _probe_rung(cmd, name)
        if chosen:
            yield cmd, chosen
    if _has_cairosvg():
        yield None, CAIROSVG


_CAIROSVG_CODE = ("import sys, cairosvg; "
                  "cairosvg.svg2png(url=sys.argv[1], write_to=sys.argv[2], "
                  "output_width=int(sys.argv[3]))")


def command_for(cmd, name, svg, png, width, diagram_w, diagram_h):
    """The command line that turns `svg` into a PNG `width` px wide.

    Each rung has its own form, because every tool expresses "N px wide"
    differently. These are the forms the rungs are given; a wrong form yields
    an error or a deviating PNG when used, and the render then safely falls
    through to the next rung."""
    if name == CAIROSVG:
        return [sys.executable, "-c", _CAIROSVG_CODE, svg, png, str(width)]
    if name.startswith("rsvg-convert"):
        return [cmd, "-w", str(width), "-o", png, svg]
    if name == "Inkscape":
        return [cmd, f"--export-width={width}", "--export-type=png",
                f"--export-filename={png}", svg]
    if name.startswith("ImageMagick"):
        # render at double density first, then scale back to N: stays sharp
        return [cmd, "-density", "192", svg, "-resize", f"{width}x", png]
    if name.startswith("headless"):
        scale = width / diagram_w
        return [cmd, "--headless", "--disable-gpu", "--hide-scrollbars",
                f"--screenshot={png}",
                f"--window-size={int(round(diagram_w))},{int(round(diagram_h))}",
                f"--force-device-scale-factor={scale:.6g}",
                pathlib.Path(svg).resolve().as_uri()]
    return None


def read_png_size(path):
    """`(width, height)` from the PNG header, or `None` if it is not a PNG.

    A PNG starts with the signature, then the chunk length and `IHDR`, then
    width and height as two big-endian 32-bit integers: bytes 16 to 24."""
    try:
        with open(path, "rb") as f:
            header = f.read(24)
    except OSError:
        return None
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        return None
    b, h = struct.unpack(">II", header[16:24])
    return (b, h) if b > 0 and h > 0 else None


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def render(svg, png, width, diagram_w, diagram_h, time_out=TIME_OUT, rung_list=None):
    """Make a PNG from `svg` with the first rung that yields a usable PNG.

    Returns `(name, (width, height), failed)`: the rung that succeeded, with
    the dimensions from the PNG header, and the names of the rungs that were
    tried and failed. If none succeeds: `(None, None, failed)`; if `failed` is
    then empty, there was no rung at all. A rung counts as failed on an error,
    a timeout of `time_out` seconds, or a PNG whose aspect ratio deviates by
    more than 2% from the diagram (`diagram_w` x `diagram_h`). A failed or
    stale PNG is never left behind at `png`."""
    failed = []
    _remove(png)
    for cmd, name in (rungs() if rung_list is None else rung_list):
        command = command_for(cmd, name, svg, png, width, diagram_w, diagram_h)
        if command is None:
            continue
        try:
            r = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL,
                               timeout=time_out)
            ok = r.returncode == 0
        except (OSError, subprocess.SubprocessError):
            ok = False
        size = read_png_size(png) if ok else None
        if size:
            ratio, diagram_ratio = size[0] / size[1], diagram_w / diagram_h
            if abs(ratio - diagram_ratio) > ASPECT_TOLERANCE * diagram_ratio:
                size = None           # square or cropped: not an image of the diagram
        if size:
            return name, size, failed
        failed.append(name)
        _remove(png)
    return None, None, failed
