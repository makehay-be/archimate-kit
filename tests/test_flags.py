#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_flags.py — regression test for the flags of `archimate-view.py`.

Why this exists: a mistake on the command line used to fall through silently
to rendering (an unknown flag, `--validate=1`, a typo such as `--plat`), and
with several modes one of them won without a word. Now every such mistake is
exit 2 with a message, and an old (0.x) or misspelled flag fails loudly
instead of putting an SVG on stdout. This test pins the parser
down: unknown flags with a did-you-mean, a single `-`, `--`, values only with
`=`, one mode per call, options only with their mode, `--help`, `--version`,
UTF-8 output on any console and exit 2 for a spec that cannot be read.

All calls run as subprocesses with an explicitly built environment (the
surrounding session may have set `ARCHIMATE_METRICS_LOG` itself) and in a temporary
working directory, so that nothing ends up next to the example spec. The chain
itself is tested in `test_chain.py`; this test covers only the flags.

    python3 tests/test_flags.py

Exit 0 = the flags do what the spec says.
"""
import atexit
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from paths import REPO, SKILL, TESTDATA, EMPTY_HOME, SCRIPTS as HERE  # noqa: E402,F401
GENERATOR = os.path.join(HERE, "archimate-view.py")
SPEC = os.path.join(SKILL, "references", "examples", "order-process.json")
# The `--measure` cases need a diagram *with* a bend and line-through-box. Since
# the 2D autolayout a bare spec gets a diagram without them; with
# `layout: row` this copy keeps the old 1D layout.
_WORK = tempfile.mkdtemp(prefix="flags-test-")
atexit.register(shutil.rmtree, _WORK, ignore_errors=True)
with open(SPEC, encoding="utf-8") as _f:
    _s = json.load(_f)
_s["layout"] = "row"
SPEC = os.path.join(_WORK, "order-process.json")
with open(SPEC, "w", encoding="utf-8") as _f:
    json.dump(_s, _f)
GENERATOR_CHAIN_SPEC = os.path.join(SKILL, "references", "examples", "generator-chain.json")


def _environment():
    """Return this test's environment without any `ARCHIMATE_*`."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("ARCHIMATE_")}
    env["HOME"] = EMPTY_HOME            # no old install of this machine in --start
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _run(*args, cwd=None):
    with tempfile.TemporaryDirectory() as t:
        return subprocess.run([sys.executable, GENERATOR] + list(args),
                              cwd=cwd or t, env=_environment(),
                              capture_output=True, text=True, timeout=120)


def _generator():
    """Return the generator's names (for TYPES and RELATIONS)."""
    from archimate_kit import facade
    return facade


def test_types_without_spec():
    result = _run("--types")
    assert result.returncode == 0 and result.stderr == "", result.stderr
    lines = result.stdout.splitlines()
    assert len(lines) == 10, len(lines)
    assert lines[0].startswith("Motivation (10): Motivation_Stakeholder, Motivation_Driver, "
                                "Motivation_Assessment, Motivation_Goal,")
    assert lines[-1] == "Aliases: Other_Grouping = Grouping"
    assert len(result.stdout.encode("utf-8")) < 2048
    # the spec is not read: a file that does not exist does not matter
    other = _run("missing.json", "--types")
    assert (other.returncode, other.stdout) == (0, result.stdout)


def test_types_covers_all_types_and_relations():
    A = _generator()
    lines = _run("--types").stdout.splitlines()
    names_ = [A.LAYER_NAME[l] for l in A.LAYER_ORDER]
    layers = [r for r in lines if r.split(" (")[0] in set(names_)]
    assert [r.split(" (")[0] for r in layers] == names_
    counts = [int(re.match(r".*? \((\d+)\):", r).group(1)) for r in layers]
    assert counts == [10, 4, 14, 9, 13, 4, 5, 4] and sum(counts) == len(A.TYPES) == 63
    names = [n for r in layers for n in r.split(": ", 1)[1].split(", ")]
    assert sorted(names) == sorted(A.TYPES), "every type exactly once"
    assert "Other_Grouping" not in names and "Other_Grouping = Grouping" in lines[-1]
    relations_line = [r for r in lines if r.startswith("Relationships (")][0]
    assert relations_line.startswith("Relationships (11): composition, aggregation, assignment,")
    assert relations_line.split(": ", 1)[1].split(", ") == list(A.RELATIONS) and len(A.RELATIONS) == 11


def test_measure_filter_on_order_process():
    result = _run(SPEC, "--measure=order,db")
    assert result.returncode == 0 and result.stderr == ""
    lines = result.stdout.splitlines()
    assert lines[0] == "elements (2 of 15) — computed box, sorted by x then y"
    rows = [r.split()[0] for r in lines[3:5]]
    assert rows == ["order", "db"], rows
    for heading in ("drawn relationships (1 of 7)", "bend diagnosis (1 of 1)",
                "lines through boxes (2 of 10)"):
        assert any(r.startswith(heading) for r in lines), heading
    assert "label over element" not in result.stdout
    assert len(result.stdout.encode("utf-8")) < 1600
    # a crossed element counts too: `stock_app` appears in line-through-box
    # lines
    crossed = _run(SPEC, "--measure=stock_app")
    assert crossed.returncode == 0
    assert "payment → webshop  through  stock_app" in crossed.stdout
    assert "order → db  through  stock_app" in crossed.stdout


def test_measure_without_ids_unchanged():
    result = _run(SPEC, "--measure")
    assert result.returncode == 0
    lines = result.stdout.splitlines()
    assert lines[0] == "elements (15) — computed box, sorted by x then y"
    assert any(r.startswith("lines through boxes (10)") for r in lines)
    assert any(r.startswith("labels over elements (2)") for r in lines)
    assert " of " not in lines[0]


def test_measure_unknown_id_is_exit_2():
    result = _run(SPEC, "--measure=nosuchid")
    assert result.returncode == 2 and result.stdout == ""
    assert result.stderr.startswith("ERROR       command line: unknown element id 'nosuchid' for --measure."), \
        result.stderr
    # one unknown id among valid ones is enough
    assert _run(SPEC, "--measure=db,nosuchid").returncode == 2


def test_measure_empty_id_is_exit_2():
    for flag in ("--measure=", "--measure=db,", "--measure=db,,req"):
        result = _run(SPEC, flag)
        assert result.returncode == 2 and result.stdout == "", flag
        assert result.stderr.startswith("ERROR       command line: `--measure=` needs one or more element ids"), \
            (flag, result.stderr)


def _usage_error(result, text):
    assert result.returncode == 2 and result.stdout == "", (result.returncode, result.stdout[:80])
    assert result.stderr.startswith("ERROR       command line: "), result.stderr
    assert text in result.stderr, result.stderr


def test_two_modes_are_exit_2_and_write_nothing():
    for args in ((GENERATOR_CHAIN_SPEC, "--legend", "--plantuml"),
                 (GENERATOR_CHAIN_SPEC, "--validate", "--measure"),
                 (GENERATOR_CHAIN_SPEC, "--validate", "--measure=order"),
                 (GENERATOR_CHAIN_SPEC, "--chain", "--legend"),
                 (GENERATOR_CHAIN_SPEC, "--view", "--chain", "--no-png"),
                 ("--types", "--library", "b.svg")):
        with tempfile.TemporaryDirectory() as t:
            result = subprocess.run([sys.executable, GENERATOR] + list(args), cwd=t,
                                    env=_environment(), capture_output=True, text=True, timeout=120)
            _usage_error(result, "cannot be combined: choose one mode per call.")
            assert os.listdir(t) == [], (args, os.listdir(t))
    result = _run(GENERATOR_CHAIN_SPEC, "--plantuml", "--legend")
    assert result.stderr == "ERROR       command line: --legend and --plantuml cannot be combined: " \
                            "choose one mode per call.\n", result.stderr


def test_library_writes_its_file():
    with tempfile.TemporaryDirectory() as t:
        result = subprocess.run(
            [sys.executable, GENERATOR, "--library", "b.svg"],
            cwd=t, env=_environment(), capture_output=True, text=True, timeout=120)
        assert result.returncode == 0
        assert result.stdout.strip() == "b.svg written — 1014x1434, 63 types (1 alias), 11 relationship types"
        assert os.listdir(t) == ["b.svg"]


def test_unknown_flag_is_exit_2_with_did_you_mean():
    _usage_error(_run(SPEC, "--plat"), "unknown flag --plat. Did you mean --plantuml?")
    _usage_error(_run(SPEC, "--foo", "--validate"), "unknown flag --foo.")
    _usage_error(_run(SPEC, "--verbose", "--measure"), "unknown flag --verbose.")
    result = _run(SPEC, "--chain=1")
    _usage_error(result, "--chain takes no value (--chain=1).")
    _usage_error(_run(GENERATOR_CHAIN_SPEC, "--validate=1"), "--validate takes no value (--validate=1).")


def test_single_dash_is_exit_2_and_double_dash_ends_the_options():
    _usage_error(_run(SPEC, "-chain"), "unknown argument -chain: a flag starts with `--`. "
                                       "Did you mean --chain?")
    _usage_error(_run(SPEC, "-"), "unknown argument -")
    with tempfile.TemporaryDirectory() as t:
        result = subprocess.run([sys.executable, GENERATOR, SPEC, "--", "-out.svg"], cwd=t,
                                env=_environment(), capture_output=True, text=True, timeout=120)
        assert result.returncode == 0 and os.listdir(t) == ["-out.svg"], result.stderr
        # after --, a flag is a path too
        result = subprocess.run([sys.executable, GENERATOR, SPEC, "--", "--validate"], cwd=t,
                                env=_environment(), capture_output=True, text=True, timeout=120)
        assert result.returncode == 0 and "--validate" in os.listdir(t), result.stderr


def test_a_value_only_comes_with_equals():
    _usage_error(_run(SPEC, "--chain", "--png-width", "900"),
                 "--png-width takes its value only with `=`: use --png-width=900.")
    _usage_error(_run(SPEC, "--chain", "--png-width"), "use --png-width=<value>.")
    _usage_error(_run(SPEC, "--measure", "order"), "use --measure=order.")
    # a bare --measure still measures every element, with the spec before or
    # after it and a target path that the mode ignores
    for args in ((SPEC, "--measure"), ("--measure", SPEC), (SPEC, "--measure", "out.svg")):
        result = _run(*args)
        assert result.returncode == 0 and result.stdout.startswith("elements (15)"), \
            (args, result.stdout[:40], result.stderr)


def test_options_only_with_their_mode():
    _usage_error(_run(GENERATOR_CHAIN_SPEC, "--validate", "--png-width=abc"),
                 "--png-width belongs to --chain or --view.")
    _usage_error(_run(GENERATOR_CHAIN_SPEC, "--no-png"), "--no-png belongs to --chain or --view.")


def test_argument_counts_per_mode():
    # too many paths for a mode, or too few for one that needs them: exit 2
    # and nothing written, instead of an argument silently ignored
    with tempfile.TemporaryDirectory() as t:
        for args, message in (((SPEC, "out.svg", "extra.svg"), "too many arguments. Usage: "
                                                               "archimate-view.py spec.json [out.svg]"),
                              ((SPEC, "a.svg", "b.svg", "--chain"), "too many arguments"),
                              (("a", "b", "--types"), "too many arguments"),
                              ((SPEC, "--doctor"), "--doctor takes no arguments"),
                              (("--check-geometry",), "too few arguments. Usage: archimate-view.py "
                                                      "spec.json [spec.json …] --check-geometry"),
                              (("--check-nesting",), "too few arguments"),
                              ((SPEC, "--drawio"), "too few arguments. Usage: archimate-view.py "
                                                   "spec.json out.drawio --drawio"),
                              ((SPEC, "a", "b", "--archi"), "too many arguments")):
            _usage_error(_run(*args, cwd=t), message)
        assert os.listdir(t) == [], os.listdir(t)
    # a check takes any number of specs
    result = _run(SPEC, SPEC, "--check-nesting")
    assert result.returncode in (0, 1) and result.stdout.count(os.path.basename(SPEC)) == 2


def test_a_value_flag_given_twice_is_exit_2():
    _usage_error(_run(SPEC, "--measure=a", "--measure=b"), "--measure is given twice: give one value.")
    _usage_error(_run(SPEC, "--measure", "--measure=a"), "--measure is given twice: give one value.")
    _usage_error(_run(SPEC, "--measure=a", "--measure"), "--measure is given twice: give one value.")
    _usage_error(_run(SPEC, "--chain", "--png-width=600", "--png-width=900"),
                 "--png-width is given twice: give one value.")


def test_link_only_with_archi():
    _usage_error(_run(SPEC, "--link"), "--link belongs to --archi.")


def test_every_0x_flag_is_an_unknown_flag():
    # since 1.0 a 0.x flag is a flag like any other unknown one: exit 2, an
    # ERROR line, nothing on stdout and nothing written. Which did-you-mean it
    # gets is up to the parser; the rows come from the table of --migrate.
    with open(os.path.join(HERE, "archimate_kit", "data", "migrate-0x.json"), encoding="utf-8") as f:
        flags = [r["old"] for r in json.load(f)["renames"] if r["kind"] == "flag"]
    rows = {r["old"]: r["new"] for r in json.load(open(os.path.join(HERE, "archimate_kit", "data",
                                                                    "migrate-0x.json"), encoding="utf-8"))["renames"]
            if r["kind"] == "flag"}
    assert len(flags) == 14 and "--inbedden" in flags and "--check" in flags, flags
    for old in flags:
        t = os.path.join(_WORK, "old-flag")
        shutil.rmtree(t, ignore_errors=True)
        os.makedirs(t)
        shutil.copy(GENERATOR_CHAIN_SPEC, t)
        r = subprocess.run([sys.executable, GENERATOR, "generator-chain.json", old], cwd=t,
                           env=_environment(), capture_output=True, text=True, timeout=120)
        assert r.returncode == 2 and r.stdout == "", (old, r.returncode, r.stdout[-200:])
        # guidance, not an alias: the 1.0 name is in the message, and nothing runs
        assert r.stderr == (f"ERROR       command line: unknown flag {old} (a 0.x flag; the 1.0 flag "
                            f"is {rows[old]}).\n"), (old, r.stderr)
        assert "DEPRECATED" not in r.stderr, (old, r.stderr)
        assert os.listdir(t) == ["generator-chain.json"], (old, os.listdir(t))


def test_help_and_version():
    with open(os.path.join(REPO, "plugins", "archimate-kit", ".claude-plugin", "plugin.json"),
              encoding="utf-8") as f:
        version = json.load(f)["version"]
    for args in (("--version",), ("-h",), ("--help",), (SPEC, "--chain", "--help")):
        result = _run(*args)
        assert result.returncode == 0 and result.stderr == "", (args, result.stderr)
        assert result.stdout.splitlines()[0] == f"archimate-view {version}", (args, result.stdout)
    lines = _run("--help").stdout.splitlines()
    assert max(len(line) for line in lines) <= 79
    gen = _generator()
    for flag, usage, _ in gen.MODES:
        assert any(line.startswith(f"  {usage} ") for line in lines), usage
    for flag, usage, _, _ in gen.OPTIONS:
        assert any(line.startswith(f"  {usage} ") for line in lines), usage
    text = " ".join(" ".join(lines).split())
    assert "--chain render to a file and run every check (does not open a viewer)" in text
    # a mistake on the line still wins over --help
    _usage_error(_run("--plat", "--help"), "unknown flag --plat.")
    # a copy of the skill without plugin.json (Copilot) still answers, also
    # inside a project with a plugin.json of its own higher up
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, ".claude-plugin"))
        with open(os.path.join(t, ".claude-plugin", "plugin.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "other-plugin", "version": "9.9.9"}, f)
        copy = os.path.join(t, ".claude", "skills", "archimate-view", "scripts")
        shutil.copytree(HERE, copy)
        result = subprocess.run([sys.executable, os.path.join(copy, "archimate-view.py"),
                                 "--version"], cwd=t, env=_environment(), capture_output=True,
                                text=True, timeout=120)
        assert result.returncode == 0 and result.stdout == \
            "archimate-view (version unknown: no plugin.json next to this copy)\n", result.stdout


def test_output_is_utf8_on_any_console():
    env = dict(_environment(), PYTHONIOENCODING="ascii")
    with tempfile.TemporaryDirectory() as t:
        result = subprocess.run([sys.executable, GENERATOR, SPEC, "--validate"], cwd=t, env=env,
                                capture_output=True, timeout=120)
        assert result.returncode == 0, result.stderr
        assert "spec is valid".encode() in result.stdout
        # the BENT line carries an arrow: stderr is UTF-8 too
        assert "BENT        order → db".encode("utf-8") in result.stderr, result.stderr
        result = subprocess.run([sys.executable, GENERATOR, SPEC, "--validate", "--measure"], cwd=t,
                                env=env, capture_output=True, timeout=120)
        assert b"choose one mode per call" in result.stderr, result.stderr


def test_a_spec_that_cannot_be_read_is_exit_2():
    with tempfile.TemporaryDirectory() as t:
        for name, content in (("empty.json", "{}"), ("list.json", "[]"),
                              ("no-elements.json", '{"elements": []}'), ("broken.json", "{"),
                              ("text.json", '{"elements": "abc"}'),
                              ("object.json", '{"elements": {"a": 1}}'),
                              ("number.json", '{"elements": [1]}'),
                              ("children.json", '{"elements": [{"id": "a", "children": "x"}]}'),
                              ("relations.json", '{"elements": [{"id": "a"}], "relations": "x"}')):
            with open(os.path.join(t, name), "w", encoding="utf-8") as f:
                f.write(content)
            for mode in ((), ("--validate",), ("--legend",), ("--measure",)):
                result = subprocess.run([sys.executable, GENERATOR, name] + list(mode), cwd=t,
                                        env=_environment(), capture_output=True, text=True,
                                        timeout=120)
                assert result.returncode == 2 and result.stdout == "", (name, mode, result.stderr)
                assert result.stderr.startswith(f"ERROR       {name}: "), result.stderr
        # a byte order mark is fine
        with open(SPEC, encoding="utf-8") as f, \
                open(os.path.join(t, "bom.json"), "w", encoding="utf-8-sig") as g:
            g.write(f.read())
        result = subprocess.run([sys.executable, GENERATOR, "bom.json", "--validate"], cwd=t,
                                env=_environment(), capture_output=True, text=True, timeout=120)
        assert result.returncode == 0 and result.stdout.startswith("spec is valid"), result.stderr
        result = subprocess.run([sys.executable, GENERATOR, "missing.json", "--validate"], cwd=t,
                                env=_environment(), capture_output=True, text=True, timeout=120)
        assert result.returncode == 2 and result.stderr.startswith(
            "ERROR       command line: cannot read the spec 'missing.json': "), result.stderr


def test_nest_applies_the_deviation_remedy():
    spec = {"title": "t", "desc": "d",
            "elements": [{"id": "k", "type": "Application_Component", "label": "K",
                          "children": [{"id": "f", "type": "Application_Function", "label": "F"}]},
                         {"id": "cap", "type": "Strategy_Capability", "label": "Cap"}],
            "relations": [{"from": "k", "to": "f", "type": "assignment"},
                          {"from": "f", "to": "cap", "type": "realization"}]}
    with tempfile.TemporaryDirectory() as t:
        spec_path = os.path.join(t, "s.json")
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        result = _run(spec_path, spec_path, "--nest")
        assert result.returncode == 0 and result.stderr == "", result.stderr
        assert result.stdout.strip() == (f"{spec_path} written — 1 fix: "
                                      f"cap in k (+ realization k → cap), f in cap")
        with open(spec_path, encoding="utf-8") as f:
            updated = json.load(f)
        k = updated["elements"][0]
        assert [c["id"] for c in k["children"]] == ["cap"]
        assert [c["id"] for c in k["children"][0]["children"]] == ["f"]
        assert {"from": "k", "to": "cap", "type": "realization"} in updated["relations"]
        result = _run(spec_path, spec_path, "--nest")                 # second time: nothing left to do
        assert result.stdout.startswith("nothing to nest — "), result.stdout


def test_diagram_nests_first_and_shows_progress():
    spec = {"title": "t", "desc": "d",
            "elements": [{"id": "k", "type": "Application_Component", "label": "K",
                          "children": [{"id": "f", "type": "Application_Function", "label": "F"}]},
                         {"id": "cap", "type": "Strategy_Capability", "label": "Cap"},
                         {"id": "a", "type": "Business_Actor", "label": "A"}],
            "relations": [{"from": "k", "to": "f", "type": "assignment"},
                          {"from": "f", "to": "cap", "type": "realization"},
                          {"from": "k", "to": "a", "type": "serving"}]}
    with tempfile.TemporaryDirectory() as t:
        spec_path = os.path.join(t, "s.json")
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        result = _run(spec_path, "--view", "--no-png")
        assert result.returncode == 0 and result.stderr == "", result.stderr
        lines = result.stdout.splitlines()
        assert re.fullmatch(r"[▓░]{10} diagram ready · ~\d+ s to the review gate · stop now: show the diagram, --embed only after confirmation", lines[0]), lines[0]
        assert lines[1] == ("NEST        1 fix: cap in k (+ realization k → cap), "
                             "f in cap"), lines[1]
        assert lines[2].startswith("chain s.json · 4 elements · 1 line · "), lines[2]
        assert lines[-1].startswith("RESULT      exit 0 — green"), lines[-1]
        assert os.path.isfile(os.path.join(t, "s.svg"))
        with open(spec_path, encoding="utf-8") as f:
            assert [c["id"] for c in json.load(f)["elements"][0]["children"]] == ["cap"]
        # a second round: nothing left to nest
        result = _run(spec_path, "--view", "--no-png")
        assert result.stdout.splitlines()[1].startswith("NEST        nothing to nest — ")


def test_estimate_on_the_text_bench():
    bench = os.path.join(REPO, "benchmarks", "bench-text.md")
    result = _run(bench, "--estimate")
    assert result.returncode == 0 and result.stderr == "", result.stderr
    m = re.fullmatch(r"expected: ~(\d+) s to the diagram, ~(\d+) s to embedding\n", result.stdout)
    assert m, result.stdout
    # the median (21.2 s) rounds to 20; allow one ESTIMATE_STEP either side
    assert 15 <= int(m.group(1)) <= 25 and int(m.group(2)) > int(m.group(1)), result.stdout
    # a source that cannot be read: the median, and the output says so
    assert "source not read" in _run("missing.md", "--estimate").stdout


def test_house_rules_searches_upward():
    with tempfile.TemporaryDirectory() as t:
        deep = os.path.join(t, "a", "b")
        os.makedirs(deep)
        result = _run("--house-rules", cwd=deep)
        assert result.returncode == 0 and result.stdout.startswith("no house rules — "), result.stdout
        assert result.stdout.rstrip().endswith(" upward") and "the old" not in result.stdout, result.stdout
        # the 0.x place does not count: a WARNING with the --migrate hint
        os.makedirs(os.path.join(t, ".archimate-svg"))
        old_path = os.path.join(t, ".archimate-svg", "huisregels.md")
        with open(old_path, "w", encoding="utf-8") as f:
            f.write("# huisregels\n")
        result = _run("--house-rules", cwd=deep)
        assert result.returncode == 0 and result.stdout.startswith("no house rules — "), result.stdout
        assert result.stderr.startswith("WARNING     ") and ".archimate-svg/huisregels.md is a 0.x file" \
            in result.stderr and "--migrate" in result.stderr, result.stderr
        # the new place, in the same folder, is read without a word about the old one
        os.makedirs(os.path.join(t, ".archimate-kit"))
        rules_path = os.path.join(t, ".archimate-kit", "house-rules.md")
        with open(rules_path, "w", encoding="utf-8") as f:
            f.write("# house rules\n")
        result = _run("--house-rules", cwd=deep)
        assert os.path.realpath(result.stdout.strip()) == os.path.realpath(rules_path), result.stdout
        assert result.stderr == "", result.stderr


def test_freeze_keeps_the_2d_layout_byte_identical():
    bench = os.path.join(REPO, "benchmarks", "bench-median.json")
    with tempfile.TemporaryDirectory() as t:
        target = os.path.join(t, "pinned.json")
        result = _run(bench, target, "--pin-layout")
        assert result.returncode == 0 and result.stderr == "", result.stderr
        assert result.stdout.strip() == (f"{target} written — 20 elements pinned with "
                                      f"pos and size, 6 relationships with route")
        with open(target, encoding="utf-8") as f:
            frozen = json.load(f)
        elements, stack = [], list(frozen["elements"])
        while stack:
            el = stack.pop()
            elements.append(el)
            stack += el.get("children", [])
        assert len(elements) == 20 and all("pos" in e and "size" in e for e in elements)
        assert frozen["_bare"] is True, "the prose keys stay"
        # the arrow spreading comes along as a plain `route`, without an
        # internal flag
        routes = [r for r in frozen["relations"] if "route" in r]
        assert len(routes) == 6 and not any("_autoroute" in r for r in frozen["relations"])
        # the frozen spec renders byte-identical to the bare one
        bare_svg, frozen_svg = os.path.join(t, "bare.svg"), os.path.join(t, "pinned.svg")
        assert _run(bench, bare_svg).returncode == 0
        assert _run(target, frozen_svg).returncode == 0
        with open(bare_svg, encoding="utf-8") as a, open(frozen_svg, encoding="utf-8") as b:
            assert a.read() == b.read()
        # without a target path, to stdout; a spec with layout fields has
        # nothing to freeze
        assert json.loads(_run(bench, "--pin-layout").stdout) == frozen
        again = _run(target, "--pin-layout")
        assert again.returncode == 0 and again.stdout == (
            "nothing to pin — the spec already has layout fields (pos, size, route)\n"), again.stdout
        # the message names what it found, `width` too
        with open(bench, encoding="utf-8") as f:
            wide = dict(json.load(f), width=900)
        wide_path = os.path.join(t, "wide.json")
        with open(wide_path, "w", encoding="utf-8") as f:
            json.dump(wide, f)
        assert _run(wide_path, "--pin-layout").stdout == (
            "nothing to pin — the spec already has layout fields (width)\n")


def test_view_keeps_the_style_of_the_spec():
    compact = (
        '{"_provenance": "", "_layout": "",\n'
        ' "title": "t", "desc": "d",\n'
        ' "elements": [\n'
        '  {"id": "k", "type": "Application_Component", "label": "K"},\n'
        '  {"id": "f", "type": "Application_Function", "label": "F"},\n'
        '  {"id": "a", "type": "Business_Actor", "label": "A"}],\n'
        ' "relations": [\n'
        '  {"from": "k", "to": "f", "type": "assignment"},\n'
        '  {"from": "k", "to": "a", "type": "serving", "label": "x"}]}\n')
    with tempfile.TemporaryDirectory() as t:
        spec_path = os.path.join(t, "s.json")
        with open(spec_path, "w", encoding="utf-8") as f:
            f.write(compact)
        result = _run(spec_path, "--view", "--no-png")
        assert result.stdout.splitlines()[1] == "NEST        1 fix: f in k", result.stdout
        with open(spec_path, encoding="utf-8") as f:
            text = f.read()
        # compact stays compact: one element or relationship per line, the
        # child in `children` too, indented by the file's own unit (one space)
        assert text == (
            '{\n'
            ' "_provenance": "",\n'
            ' "_layout": "",\n'
            ' "title": "t",\n'
            ' "desc": "d",\n'
            ' "elements": [\n'
            '  {\n'
            '   "id": "k",\n'
            '   "type": "Application_Component",\n'
            '   "label": "K",\n'
            '   "children": [\n'
            '    {"id": "f", "type": "Application_Function", "label": "F"}\n'
            '   ]\n'
            '  },\n'
            '  {"id": "a", "type": "Business_Actor", "label": "A"}\n'
            ' ],\n'
            ' "relations": [\n'
            '  {"from": "k", "to": "f", "type": "assignment"},\n'
            '  {"from": "k", "to": "a", "type": "serving", "label": "x"}\n'
            ' ]\n'
            '}\n'), text
        # an indented spec keeps its indent unit (four spaces here), a spec on
        # one line stays on one line
        for dump, check in ((lambda d: json.dumps(d, indent=4), lambda x: '\n    "title"' in x),
                            (json.dumps, lambda x: x.count("\n") == 1)):
            with open(spec_path, "w", encoding="utf-8") as f:
                f.write(dump(json.loads(compact)) + "\n")
            assert _run(spec_path, "--view", "--no-png").returncode == 0
            with open(spec_path, encoding="utf-8") as f:
                text = f.read()
            assert check(text) and '"children"' in text, text
        # --pin-layout writes in the style of its source too
        target = os.path.join(t, "pinned.json")
        for dump, check in ((lambda d: json.dumps(d, indent=4), lambda x: '\n    "title"' in x),
                            (json.dumps, lambda x: x.count("\n") == 1)):
            with open(spec_path, "w", encoding="utf-8") as f:
                f.write(dump(json.loads(compact)) + "\n")
            assert _run(spec_path, target, "--pin-layout").returncode == 0
            with open(target, encoding="utf-8") as f:
                text = f.read()
            assert check(text) and '"pos"' in text, text
        # an indented spec with one relationship on one line stays indented,
        # and CRLF line endings stay CRLF
        indented = json.dumps(json.loads(compact), indent=2).replace(
            '{\n      "from": "k",\n      "to": "a",\n      "type": "serving",\n      "label": "x"\n    }',
            '{"from": "k", "to": "a", "type": "serving", "label": "x"}')
        assert indented.count('{"from"') == 1, indented
        with open(spec_path, "w", encoding="utf-8", newline="") as f:
            f.write(indented.replace("\n", "\r\n") + "\r\n")
        nested = os.path.join(t, "nested.json")
        assert _run(spec_path, nested, "--nest").returncode == 0
        with open(nested, encoding="utf-8", newline="") as f:
            text = f.read()
        assert '"children"' in text and '\r\n    {\r\n      "id": "a",\r\n' in text, text
        assert "\n" not in text.replace("\r\n", ""), text
        # to stdout, the same bytes: CRLF to the end, the last line included
        printed = subprocess.run([sys.executable, GENERATOR, spec_path, "--nest"], env=_environment(),
                                 capture_output=True, timeout=120).stdout.decode("utf-8")
        assert printed == text, (printed[-40:], text[-40:])


def test_a_spec_in_capitals_is_still_a_spec():
    with tempfile.TemporaryDirectory() as t:
        shutil.copy(SPEC, os.path.join(t, "Spec.JSON"))
        with open(SPEC, encoding="utf-8") as f:
            before = f.read()
        result = _run("Spec.JSON", "--validate", cwd=t)
        assert result.returncode == 0 and result.stdout.startswith("spec is valid: "), result.stdout
        # it used to be taken as a target path and overwritten with the demo
        result = _run("Spec.JSON", "out.svg", cwd=t)
        assert result.returncode == 0 and "Demo" not in open(os.path.join(t, "out.svg")).read()
        with open(os.path.join(t, "Spec.JSON"), encoding="utf-8") as f:
            assert f.read() == before
        assert _run("Spec.JSON", "Out.SVG", "--chain", "--no-png", cwd=t).returncode in (0, 1)


def test_a_target_in_a_missing_folder_is_exit_2():
    with tempfile.TemporaryDirectory() as t:
        missing = os.path.join(t, "missing")
        flat = os.path.join(t, "flat.json")         # one nesting for --nest to apply
        with open(flat, "w", encoding="utf-8") as f:
            json.dump({"title": "t", "elements": [
                {"id": "k", "type": "Application_Component", "label": "K"},
                {"id": "f", "type": "Application_Function", "label": "F"}],
                "relations": [{"from": "k", "to": "f", "type": "assignment"}]}, f)
        cases = [(SPEC, os.path.join(missing, "x.svg")),
                 ("--library", os.path.join(missing, "x.svg")),
                 (SPEC, os.path.join(missing, "x.drawio"), "--drawio"),
                 (SPEC, os.path.join(missing, "x.archimate"), "--archi"),
                 (os.path.join(REPO, "benchmarks", "bench-median.json"),
                  os.path.join(missing, "x.json"), "--pin-layout"),
                 (flat, os.path.join(missing, "x.json"), "--nest")]
        for args in cases:
            result = _run(*args)
            target = next(a for a in args if a.startswith(missing))
            assert result.returncode == 2 and "Traceback" not in result.stderr, (args, result.stderr)
            assert result.stderr == (f"ERROR       {target}: cannot write it "
                                     f"(No such file or directory)\n"), result.stderr
        assert not os.path.exists(missing)


def test_measure_shows_what_the_spec_pins_and_no_pixel_advice_on_a_bare_spec():
    agent = os.path.join(REPO, "benchmarks", "agentspecs", "agent-26.json")
    lines = _run(agent, "--measure").stdout.splitlines()
    crm = next(r for r in lines if r.startswith("  crm "))
    assert crm.split()[-1] == "—", crm          # the 2D layout pins nothing in the spec
    bends = [r for r in lines if " → " in r and "overlap" in r]
    assert not bends, bends                      # no pixel remedy for a bend it laid itself
    assert any(r.endswith("run `--pin-layout` first, then move things.") for r in lines), lines
    # two boxes that overlap: say so, instead of "neither axis comes close"
    spec = {"title": "t", "elements": [
        {"id": "a", "type": "Application_Component", "label": "A", "pos": [26, 42]},
        {"id": "b", "type": "Application_Service", "label": "B", "pos": [60, 60]}],
        "relations": [{"from": "a", "to": "b", "type": "serving"}]}
    with tempfile.TemporaryDirectory() as t:
        spec_path = os.path.join(t, "s.json")
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        out = _run(spec_path, "--measure").stdout
    assert ("  a → b: x overlap 100px (enough) · y overlap 28px (enough). The two boxes overlap "
            "each other, so no straight line fits between them: move them apart (OVERLAP).") in out, out
    assert "  a   Application_Component  26  42  134  46       —  —       pos" in out, out


def test_start_gives_everything_for_modeling():
    with tempfile.TemporaryDirectory() as t:
        deep = os.path.join(t, "a")
        os.makedirs(deep)
        result = _run("--start", "missing.md", cwd=deep)
        assert result.returncode == 0, result.stderr
        lines = result.stdout.splitlines()
        assert lines[0].startswith("START       expected: ~"), lines[0]
        assert lines[1].startswith("ENVIRONMENT "), lines[1]
        assert lines[2].startswith("HOUSE RULES none"), lines[2]
        assert "TYPES" in lines and any("Strategy_Capability" in r for r in lines), result.stdout
        # "With house rules": the path *and* the content, so no separate Read is
        # needed
        os.makedirs(os.path.join(t, ".archimate-kit"))
        with open(os.path.join(t, ".archimate-kit", "house-rules.md"), "w", encoding="utf-8") as f:
            f.write("# house rules\nEmbedding: the diagram only.\n")
        result = _run("--start", "missing.md", cwd=deep)
        assert "house-rules.md — these override" in result.stdout and "Embedding: the diagram only." in result.stdout, result.stdout


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
