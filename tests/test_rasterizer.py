#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_rasterizer.py — tests the render function and ladder of rasterizer.py.

Why this exists: the chain (`archimate-view.py --chain`) makes the PNG with the
first rung of the rasterizer ladder that delivers a usable PNG, and on a
failing, slow or cropping rung falls through to the next one. That cannot be
tested with real rasterizers (they are not on every machine), so this test runs
on **PATH stubs**: executable scripts in a temporary directory that log their
arguments and write a valid PNG (or deliberately fail, hang or write a square
PNG). The test sets `PATH` in-process to that directory, so that only the
stubs exist, and restores it after each case.

    python3 tests/test_rasterizer.py

Exit 0 = the ladder and the render function do what the spec says.
"""
import contextlib
import importlib.util
import os
import sys
import tempfile
import types

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401

# The diagram the stubs make their PNGs for: the same as `order-process.json`.
DIAGRAM_W, DIAGRAM_H = 1579, 226

# What a stub does. `BEHAVIOR` and `NAME` are defined above it; the rest is the
# same for all stubs.
STUB = '''
import os, struct, sys, time, zlib

args = sys.argv[1:]
if os.environ.get("STUB_LOG"):
    with open(os.environ["STUB_LOG"], "a") as f:
        f.write(" ".join([NAME] + args) + "\\n")

# ImageMagick detection: `-version` and `-list format`
if args[:1] == ["-version"]:
    print("Version: ImageMagick 7.1.1-29 Q16-HDRI https://imagemagick.org")
    sys.exit(0)
if args[:2] == ["-list", "format"]:
    print("  SVG* SVG       rw+   Scalable Vector Graphics (RSVG 2.40.21)")
    sys.exit(0)


def png(path, w, h):
    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    raw = b"".join(b"\\x00" + b"\\xff" * w for _ in range(h))
    with open(path, "wb") as f:
        f.write(b"\\x89PNG\\r\\n\\x1a\\n"
                + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def value(prefix):
    return [a.split("=", 1)[1] for a in args if a.startswith(prefix)][0]


pb, ph = (int(x) for x in os.environ["STUB_DIAGRAM"].split("x"))
if NAME == "rsvg-convert":
    n, out = int(args[args.index("-w") + 1]), args[args.index("-o") + 1]
    h = round(n * ph / pb)
elif NAME == "inkscape":
    n, out = int(value("--export-width=")), value("--export-filename=")
    h = round(n * ph / pb)
elif NAME in ("magick", "convert"):
    n, out = int(args[args.index("-resize") + 1].rstrip("x")), args[-1]
    h = round(n * ph / pb)
else:                                    # headless Chromium or Chrome
    width, height = (int(x) for x in value("--window-size=").split(","))
    scale = float(value("--force-device-scale-factor="))
    n, h, out = round(width * scale), round(height * scale), value("--screenshot=")

if BEHAVIOR == "fail":
    sys.exit(1)
if BEHAVIOR == "sleep":
    time.sleep(10)
if BEHAVIOR == "square":
    png(out, n, n)
elif BEHAVIOR == "fixed":
    png(out, 700, 100)
else:
    png(out, n, h)
'''


def _load():
    """Return rasterizer.py, loaded fresh (not in `sys.modules`)."""
    spec = importlib.util.spec_from_file_location(
        "rasterizer_test", os.path.join(HERE, "archimate_kit", "rasterizer.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _stub(bin_, name, behavior="ok"):
    stub_path = os.path.join(bin_, name)
    with open(stub_path, "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nNAME = {name!r}\nBEHAVIOR = {behavior!r}\n{STUB}")
    os.chmod(stub_path, 0o755)


@contextlib.contextmanager
def _environment(stubs, cairosvg=False):
    """Set `PATH` to only a directory with the requested stubs
    `{name: behavior}`; yield (directory, log, svg, png).

    `cairosvg` cannot be imported at the start of the case (`None` in
    `sys.modules`), unless `cairosvg=True`: then an empty fake module is in
    its place."""
    with tempfile.TemporaryDirectory() as t:
        bin_ = os.path.join(t, "bin")
        os.makedirs(bin_)
        for name, behavior in stubs.items():
            _stub(bin_, name, behavior)
        log = os.path.join(t, "log.txt")
        svg = os.path.join(t, "diagram.svg")
        with open(svg, "w", encoding="utf-8") as f:
            f.write("<svg/>")
        old_env = {k: os.environ.get(k) for k in ("PATH", "STUB_LOG", "STUB_DIAGRAM")}
        old_cairo = sys.modules.get("cairosvg", False)
        os.environ.update(PATH=bin_, STUB_LOG=log, STUB_DIAGRAM=f"{DIAGRAM_W}x{DIAGRAM_H}")
        sys.modules["cairosvg"] = types.ModuleType("cairosvg") if cairosvg else None
        try:
            yield bin_, log, svg, os.path.join(t, "diagram.png")
        finally:
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            if old_cairo is False:
                sys.modules.pop("cairosvg", None)
            else:
                sys.modules["cairosvg"] = old_cairo


def _log(log_path):
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf-8") as f:
        return f.read().splitlines()


def test_order_of_the_rungs():
    R = _load()
    everything = {n: "ok" for n in ("rsvg-convert", "inkscape", "magick", "convert",
                               "qlmanage", "chromium", "google-chrome")}
    with _environment(everything, cairosvg=True):
        names = [name for _cmd, name in R.rungs()]
    assert names == ["rsvg-convert (librsvg)", "Inkscape", "ImageMagick + librsvg",
                     "ImageMagick + librsvg", "headless Chromium", "headless Chrome",
                     "cairosvg (python)"], names
    assert not any("qlmanage" in n for n in names)


def test_a_failing_rung_passes_to_the_next():
    R = _load()
    with _environment({"rsvg-convert": "fail", "inkscape": "ok"}) as (_, log, svg, png):
        name, dims, failed = R.render(svg, png, 700, DIAGRAM_W, DIAGRAM_H)
        assert name == "Inkscape" and dims == (700, 100), (name, dims)
        assert failed == ["rsvg-convert (librsvg)"]
        assert os.path.exists(png)
        assert [r.split()[0] for r in _log(log)] == ["rsvg-convert", "inkscape"]


def test_a_square_png_for_a_non_square_diagram_is_rejected():
    R = _load()
    with _environment({"rsvg-convert": "square", "inkscape": "ok"}) as (_, log, svg, png):
        name, dims, failed = R.render(svg, png, 700, DIAGRAM_W, DIAGRAM_H)
        assert name == "Inkscape" and dims == (700, 100)
        assert failed == ["rsvg-convert (librsvg)"]
        assert _log(log)[0].startswith("rsvg-convert "), "the square rung did start"
    # and if *all* rungs write a square PNG, no PNG is left behind
    with _environment({"rsvg-convert": "square"}) as (_, _log_, svg, png):
        assert R.render(svg, png, 700, DIAGRAM_W, DIAGRAM_H) == (None, None, ["rsvg-convert (librsvg)"])
        assert not os.path.exists(png)


def test_a_timeout_counts_as_failed():
    R = _load()
    with _environment({"rsvg-convert": "sleep", "inkscape": "ok"}) as (_, log, svg, png):
        name, dims, failed = R.render(svg, png, 700, DIAGRAM_W, DIAGRAM_H, time_out=0.5)
        assert name == "Inkscape" and failed == ["rsvg-convert (librsvg)"]
        assert _log(log)[0].startswith("rsvg-convert "), "the slow rung did start"


def test_qlmanage_is_never_called():
    R = _load()
    with _environment({"qlmanage": "ok"}) as (_, log, svg, png):
        assert list(R.rungs()) == []
        assert R.render(svg, png, 700, DIAGRAM_W, DIAGRAM_H) == (None, None, [])
        assert _log(log) == [], "qlmanage was called after all"
        assert not os.path.exists(png)
        # the doctor check does not count it either: it names it, and
        # finds no rasterizer (so --doctor exits 1, like the chain makes no PNG)
        assert R.detect() == (None, R.WARNING_CROPS.format(name="qlmanage (macOS)"))


def test_the_png_dimensions_come_from_the_header():
    R = _load()
    with _environment({"rsvg-convert": "fixed"}) as (_, _log_, svg, png):
        name, dims, failed = R.render(svg, png, 1400, DIAGRAM_W, DIAGRAM_H)
        assert (name, dims, failed) == ("rsvg-convert (librsvg)", (700, 100), [])
        assert R.read_png_size(png) == (700, 100)
        with open(svg, "wb") as f:                      # and an SVG is not a PNG
            f.write(b"<svg/>")
        assert R.read_png_size(svg) is None and R.read_png_size(png + ".missing") is None


def test_headless_chrome_gets_window_size_and_scale_factor():
    R = _load()
    with _environment({"google-chrome": "ok"}) as (_, log, svg, png):
        name, dims, failed = R.render(svg, png, 700, DIAGRAM_W, DIAGRAM_H)
        assert (name, dims, failed) == ("headless Chrome", (700, 100), [])
        line = _log(log)[0]
        assert "--headless" in line and f"--window-size={DIAGRAM_W},{DIAGRAM_H}" in line
        assert "--force-device-scale-factor=0.4433" in line and "--screenshot=" in line
        assert line.rstrip().endswith("diagram.svg") and "file://" in line


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
