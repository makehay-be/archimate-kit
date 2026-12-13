#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_embed.py — regression test for `archimate-view.py spec.json target.md --embed`.

Why this exists: the agent wrote the six parts of procedure §8 by hand into
the target document, four of them mechanical (diagram, layout comment with
metrics line, legend, provenance). `--embed` does that in one call,
between markers, so that a second embedding replaces the block. This test
covers the four cases of the spec `markdown-embedding`: a first embedding, a second one
that replaces it, the Obsidian form and the refusal without a diagram; and
that `--validate` rejects a `_key_points` that is not a list. Also:
duplicate blocks are merged, and `"language": "nl"` in the house rules keeps
the Dutch legend and provenance lines. Since 1.0 a block between the 0.x
markers and a start clock of 0.x are not read.

    python3 tests/test_embed.py

Exit 0 = the embedding does what the spec says.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401
GENERATOR = os.path.join(HERE, "archimate-view.py")
EXAMPLE = os.path.join(SKILL, "references", "examples", "generator-chain.json")
TARGET = "# Target document\n\nThe view goes here.\n"


def _run(*args, cwd):
    env = {k: v for k, v in os.environ.items() if not k.startswith("ARCHIMATE_")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run([sys.executable, GENERATOR] + list(args), cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=120)


def _workdir(t, takeaways=("One.", "Two.")):
    with open(EXAMPLE, encoding="utf-8") as f:
        spec = json.load(f)
    spec["_intro"] = "Worked out from the note; the SVG route because the nesting carries the message."
    spec["_key_points"] = list(takeaways)
    with open(os.path.join(t, "spec.json"), "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False)
    with open(os.path.join(t, "target.md"), "w", encoding="utf-8") as f:
        f.write(TARGET)
    return spec


def _read(t, name="target.md"):
    with open(os.path.join(t, name), encoding="utf-8") as f:
        return f.read()


def test_first_embedding_in_markdown():
    with tempfile.TemporaryDirectory() as t:
        spec = _workdir(t)
        assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
        result = _run("spec.json", "target.md", "--embed", cwd=t)
        assert result.returncode == 0 and result.stderr == "", result.stderr
        assert result.stdout.startswith("▓▓▓▓▓▓▓▓▓▓ embedded · done\n"), result.stdout
        md = _read(t)
        assert md.startswith(TARGET), "the text before the block stays unchanged"
        block = md[len(TARGET):].strip().splitlines()
        assert block[0] == "<!-- archimate-kit: spec -->" and block[-1] == "<!-- /archimate-kit: spec -->"
        # the six parts, in this order
        positions = [md.index(spec["_intro"]), md.index(f"![{spec['title']}](spec.svg)"),
                    md.index("<!-- layout: "), md.index("> Legend for the stereotype icons ("),
                    md.index("*Generated from `spec.json` with archimate-kit. Do not edit the SVG by hand; "
                             "edit the spec.*"), md.index("- One."),
                    md.index("- Two.")]
        assert positions == sorted(positions), positions
        assert "\nMetrics: " in md[positions[2]:positions[3]]


def test_concise_without_intro_and_takeaways():
    """Concise: `desc` as intro, no list."""
    with tempfile.TemporaryDirectory() as t:
        spec = _workdir(t)
        del spec["_intro"], spec["_key_points"]
        with open(os.path.join(t, "spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False)
        assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
        result = _run("spec.json", "target.md", "--embed", cwd=t)
        assert result.returncode == 0 and "0 key points" in result.stdout, result.stdout + result.stderr
        block = _read(t)[len(TARGET):].strip().splitlines()
        assert block[1] == spec["desc"].strip(), block[:2]
        assert not any(r.startswith("- ") for r in block), block
        assert block[-2].startswith("*Generated from "), block[-3:]


def test_embedding_again_replaces():
    with tempfile.TemporaryDirectory() as t:
        _workdir(t)
        assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
        assert _run("spec.json", "target.md", "--embed", cwd=t).returncode == 0
        # update the takeaways after the diagram: the render does not change,
        # so no new --view is needed
        spec = json.loads(_read(t, "spec.json"))
        spec["_key_points"] = ["Three."]
        with open(os.path.join(t, "spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False)
        result = _run("spec.json", "target.md", "--embed", cwd=t)
        assert result.returncode == 0, result.stderr
        assert "block spec replaced" in result.stdout, result.stdout
        md = _read(t)
        assert md.count("<!-- archimate-kit: spec -->") == 1 and md.count("<!-- /archimate-kit: spec -->") == 1
        assert "- Three." in md and "- One." not in md
        assert md.startswith(TARGET)


def test_obsidian():
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, ".obsidian"))
        notes = os.path.join(t, "notes")
        os.makedirs(notes)
        _workdir(notes)
        assert _run("spec.json", "--view", "--no-png", cwd=notes).returncode == 0
        result = _run("spec.json", "target.md", "--embed", cwd=notes)
        assert result.returncode == 0 and "Obsidian" in result.stdout, result.stdout
        embed = "!" + "[" * 2 + "notes/spec.svg" + "]" * 2      # the embed syntax, path relative to the directory containing .obsidian
        md = _read(notes)
        assert embed in md.splitlines(), md
        assert "](spec.svg)" not in md


def test_refusal_without_diagram():
    with tempfile.TemporaryDirectory() as t:
        _workdir(t)
        result = _run("spec.json", "target.md", "--embed", cwd=t)
        assert result.returncode == 2 and "ERROR       spec.svg: missing: run --view first" in result.stderr, result.stderr
        assert _read(t) == TARGET
        # a diagram that does not match the spec (or no longer does) is
        # refused too
        with open(os.path.join(t, "spec.svg"), "w", encoding="utf-8") as f:
            f.write("<svg/>\n")
        result = _run("spec.json", "target.md", "--embed", cwd=t)
        assert result.returncode == 2 and "ERROR       spec.svg: does not match the spec" in result.stderr \
            and "run --view first" in result.stderr, result.stderr
        assert _read(t) == TARGET


def test_the_target_keeps_its_line_endings():
    # A CRLF document stays CRLF, on every platform, also when the block is
    # replaced; an LF document stays LF, on Windows too.
    for newline in ("\r\n", "\n"):
        with tempfile.TemporaryDirectory() as t:
            _workdir(t)
            with open(os.path.join(t, "target.md"), "wb") as f:
                f.write(TARGET.replace("\n", newline).encode("utf-8"))
            assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
            for _ in range(2):          # appended, then replaced
                result = _run("spec.json", "target.md", "--embed", cwd=t)
                assert result.returncode == 0, result.stderr
                with open(os.path.join(t, "target.md"), "rb") as f:
                    raw = f.read().decode("utf-8")
                assert raw.startswith(TARGET.replace("\n", newline)), repr(raw[:60])
                if newline == "\r\n":
                    assert raw.count("\r\n") == raw.count("\n") and "\r\r" not in raw, \
                        f"{raw.count(chr(10)) - raw.count(chr(13) + chr(10))} line(s) without CR"
                else:
                    assert "\r" not in raw, "CR in an LF document"
            assert raw.count("<!-- archimate-kit: spec -->") == 1


def test_cr_only_becomes_lf_and_mixed_becomes_crlf():
    # The rule: CRLF if the document holds any CRLF, else LF. A lone CR (an
    # old Mac file) is a line break too, so a CR-only document becomes LF;
    # a document with both CRLF and LF becomes CRLF. Both stay so on a
    # second run.
    cases = (("cr-only", TARGET.replace("\n", "\r"), TARGET),
             ("mixed", "# Target document\r\n\nThe view goes here.\n", TARGET.replace("\n", "\r\n")))
    for name, before, start in cases:
        with tempfile.TemporaryDirectory() as t:
            _workdir(t)
            with open(os.path.join(t, "target.md"), "wb") as f:
                f.write(before.encode("utf-8"))
            assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
            outcomes = []
            for _ in range(2):
                assert _run("spec.json", "target.md", "--embed", cwd=t).returncode == 0
                with open(os.path.join(t, "target.md"), "rb") as f:
                    outcomes.append(f.read().decode("utf-8"))
            raw = outcomes[-1]
            assert raw.startswith(start), f"{name}: {raw[:60]!r}"
            assert outcomes[0] == outcomes[1], f"{name}: the second run changed the document"
            if name == "cr-only":
                assert "\r" not in raw, f"{name}: a CR is left"
            else:
                assert raw.count("\r\n") == raw.count("\n") and "\r\r" not in raw, f"{name}: not all CRLF"
            assert raw.count("<!-- archimate-kit: spec -->") == 1, name


def test_a_diagram_on_another_drive_is_refused():
    # Windows: os.path.relpath raises ValueError for paths on two drives.
    # Simulated here, so it is tested on every platform.
    from archimate_kit import embed as embed_module
    from archimate_kit.errors import UsageError
    from archimate_kit.messages import error_lines
    with tempfile.TemporaryDirectory() as t:
        _workdir(t)
        assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
        spec_path, target = os.path.join(t, "spec.json"), os.path.join(t, "target.md")
        with open(spec_path, encoding="utf-8") as f:
            spec = json.load(f)
        real = os.path.relpath

        def other_drive(path, start=os.curdir):
            raise ValueError("path is on mount 'D:', start on mount 'C:'")
        os.path.relpath = other_drive
        try:
            embed_module.embed(spec, spec_path, target)
            raise AssertionError("no UsageError for a diagram on another drive")
        except UsageError as e:
            lines = error_lines(e)
        finally:
            os.path.relpath = real
        svg = os.path.join(t, "spec.svg")
        assert lines == [f"ERROR       {svg}: is on another drive than the target document; "
                         "put the spec on that drive"], lines
        assert _read(t) == TARGET, "the target document was changed"


def test_check_rejects_takeaways_that_are_not_a_list():
    with tempfile.TemporaryDirectory() as t:
        spec = _workdir(t)
        spec["_key_points"] = "one point"
        with open(os.path.join(t, "spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False)
        result = _run("spec.json", "--validate", cwd=t)
        assert result.returncode == 2 and "ERROR       spec.json: `_key_points` must be a list of strings" in result.stderr, result.stderr


def test_an_intro_that_is_not_text_is_named_as_such():
    with tempfile.TemporaryDirectory() as t:
        spec = _workdir(t)
        spec["_intro"] = 5                       # `desc` is there
        with open(os.path.join(t, "spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False)
        result = _run("spec.json", "target.md", "--embed", cwd=t)
        # it used to say that `desc` is missing or empty
        assert result.returncode == 2 and result.stderr == (
            "ERROR       spec.json: `_intro` must be a string (procedure §8, part 1)\n"), result.stderr
        assert _read(t) == TARGET
        # an `_intro` of only whitespace falls back to `desc`
        spec["_intro"] = "   "
        with open(os.path.join(t, "spec.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False)
        assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
        result = _run("spec.json", "target.md", "--embed", cwd=t)
        assert result.returncode == 0, result.stderr
        assert spec["desc"] in _read(t), _read(t)


def test_the_provenance_names_the_spec_file_as_it_is():
    # a spec in capitals is a spec; the block names that file, not `My.json`
    with tempfile.TemporaryDirectory() as t:
        _workdir(t)
        os.rename(os.path.join(t, "spec.json"), os.path.join(t, "My.JSON"))
        assert _run("My.JSON", "--view", "--no-png", cwd=t).returncode == 0
        result = _run("My.JSON", "target.md", "--embed", cwd=t)
        assert result.returncode == 0, result.stderr
        assert "*Generated from `My.JSON` with archimate-kit." in _read(t), _read(t)


def _clock_path(t, old=False):
    """Return the path of the start clock for working directory `t`, as the
    generator computes it; with `old`, the name 0.x used, which 1.0 does not
    read."""
    key = hashlib.sha1(os.path.realpath(t).encode("utf-8")).hexdigest()[:12]
    name = f"archimate-svg-klok-{key}.json" if old else f"archimate-kit-clock-{key}.json"
    return os.path.join(tempfile.gettempdir(), name)


def test_start_clock_shows_elapsed_time():
    with tempfile.TemporaryDirectory() as t:
        _workdir(t)
        try:
            assert "expected: ~" in _run("--estimate", cwd=t).stdout
            result = _run("spec.json", "--view", "--no-png", cwd=t)
            first = result.stdout.splitlines()[0]
            assert " s elapsed (expected ~" in first and "to the diagram)" in first, first
            result = _run("spec.json", "target.md", "--embed", cwd=t)
            assert re.match(r"▓{10} embedded after \d+ s · expected ~\d+ s\n", result.stdout), result.stdout
        finally:
            if os.path.exists(_clock_path(t)):
                os.remove(_clock_path(t))


def test_old_start_clock_does_not_count():
    with tempfile.TemporaryDirectory() as t:
        _workdir(t)
        with open(_clock_path(t), "w", encoding="utf-8") as f:
            json.dump({"start": time.time() - 4000, "diagram": 100, "embed": 115}, f)
        try:
            assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
            result = _run("spec.json", "target.md", "--embed", cwd=t)
            assert result.stdout.startswith("▓▓▓▓▓▓▓▓▓▓ embedded · done\n"), result.stdout
        finally:
            os.remove(_clock_path(t))


def test_a_0x_clock_does_not_count():
    """A clock under the 0.x name, with the 0.x keys, is not read: the
    embedding shows no elapsed time."""
    with tempfile.TemporaryDirectory() as t:
        _workdir(t)
        assert not os.path.exists(_clock_path(t))
        with open(_clock_path(t, old=True), "w", encoding="utf-8") as f:
            json.dump({"start": time.time() - 30, "plaat": 100, "inbedding": 115}, f)
        try:
            assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
            result = _run("spec.json", "target.md", "--embed", cwd=t)
            assert result.stdout.startswith("▓▓▓▓▓▓▓▓▓▓ embedded · done\n"), result.stdout
        finally:
            os.remove(_clock_path(t, old=True))


OLD_BLOCK = "<!-- archimate-svg: spec -->\nold content\n<!-- /archimate-svg: spec -->"
BLOCK = OLD_BLOCK.replace("archimate-svg", "archimate-kit")


def test_0x_markers_are_not_read():
    """A block between the 0.x markers is not a block: it stays as it is, the
    new block is appended, and stderr names --migrate, which converts it."""
    with tempfile.TemporaryDirectory() as t:
        _workdir(t)
        with open(os.path.join(t, "target.md"), "w", encoding="utf-8") as f:
            f.write(TARGET + "\n" + OLD_BLOCK + "\n\nAfter the block.\n")
        assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
        result = _run("spec.json", "target.md", "--embed", cwd=t)
        assert result.returncode == 0 and "block spec appended (no existing block found) ·" \
            in result.stdout, result.stdout
        assert result.stderr == ("WARNING     target.md: archimate-svg is a 0.x name, which 1.0 does "
                                 "not read. Run: archimate-view.py --migrate target.md --write\n"), result.stderr
        md = _read(t)
        assert md.startswith(TARGET + "\n" + OLD_BLOCK + "\n\nAfter the block.\n\n"
                             "<!-- archimate-kit: spec -->\n"), md


def test_duplicate_blocks_are_merged():
    """Two blocks for the same name (someone appended a second one): the
    first is replaced, the other goes."""
    with tempfile.TemporaryDirectory() as t:
        _workdir(t)
        other = "<!-- archimate-kit: other -->\nstays\n<!-- /archimate-kit: other -->"
        with open(os.path.join(t, "target.md"), "w", encoding="utf-8") as f:
            f.write(TARGET + "\n" + BLOCK + "\n\nMiddle.\n\n" + other + "\n\n" + BLOCK + "\n")
        assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
        result = _run("spec.json", "target.md", "--embed", cwd=t)
        assert result.returncode == 0, result.stderr
        assert "block spec replaced (2 blocks found, merged) ·" in result.stdout, result.stdout
        md = _read(t)
        assert md.count("<!-- archimate-kit: spec -->") == 1 and "old content" not in md, md
        assert md.index("<!-- archimate-kit: spec -->") < md.index("Middle."), "the first block stays in place"
        assert md.endswith("Middle.\n\n" + other + "\n"), md


def test_language_nl_in_the_house_rules():
    """`"language": "nl"` in the notation-rules block: the legend line and the
    provenance line stay Dutch; the layout comment says Metrics: in both."""
    with tempfile.TemporaryDirectory() as t:
        _workdir(t)
        os.makedirs(os.path.join(t, ".archimate-kit"))
        with open(os.path.join(t, ".archimate-kit", "house-rules.md"), "w", encoding="utf-8") as f:
            f.write('# House rules\n\n```json notation-rules\n{"language": "nl"}\n```\n')
        assert _run("spec.json", "--view", "--no-png", cwd=t).returncode == 0
        result = _run("spec.json", "target.md", "--embed", cwd=t)
        assert result.returncode == 0 and result.stderr == "", result.stderr
        md = _read(t)
        assert "\n> Legende van de stereotype-iconen (" in md, md
        assert ("\n*Herkomst: gegenereerd uit `spec.json` met archimate-kit; de SVG wordt niet met de hand "
                "bewerkt, wijzig de spec.*\n") in md, md
        assert "\nMetrics: " in md and "Legend for" not in md
        legend = _run("spec.json", "--legend", cwd=t)
        assert legend.stdout.startswith("> Legende van de stereotype-iconen ("), legend.stdout
        puml = _run("spec.json", "--plantuml", cwd=t).stdout
        assert "\n' Gegenereerd uit de diagramspecificatie met --plantuml.\n" in puml, puml


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
