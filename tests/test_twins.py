#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_twins.py — values kept in two places, machine-checked.

Why this exists: a value kept in two places drifts apart unless a test
compares them. Most former twins are gone: the maximum diagram width is one
constant, `MAX_WIDTH` in `archimate_kit/constants.py`, which `rasterizer.py`
reads; `doctor.sh` is a thin wrapper around `archimate-view.py --doctor`; and
the nesting table in `references/notation-rules.md` is generated from the
data (tests/test_rules_md.py). The tests below check what is left.

    python3 test_twins.py

The LICENSE in the skill directory must also equal the one in the repo root:
the skill directory travels on its own (install.sh, Copilot) and must carry
the GPL with it. And the minimum Python version must match in
`archimate_kit/environment.py` (MIN_PYTHON), the requirement in README.md, the first
row of the CI matrix, the Python of the CI smoke job and the container of the
performance gate (perf.yml). Last, the layout constants that depend on each other keep
their relation: `POINT_D` > `ALIGN_MIN`, `_PARALLEL_THRESHOLD` <
`AUTO_PORT_SPACING`, and 2 × `LANE_INSET` ≤ `ALIGN_MIN`.

Exit 0 = all twins are equal.
"""
import importlib.util
import json
import os
import re
import sys

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401
from archimate_kit import facade as A  # noqa: E402
from archimate_kit import rasterizer as R  # noqa: E402


def test_maximum_width_is_one_constant():
    # rasterizer.py reads MAX_WIDTH from archimate_kit/constants.py and must not
    # set a number of its own
    with open(os.path.join(HERE, "archimate_kit", "rasterizer.py"), encoding="utf-8") as f:
        own = re.search(r"(?m)^MAX_WIDTH\s*=\s*\d", f.read())
    assert not own, "rasterizer.py sets its own MAX_WIDTH; read it from constants.py"
    assert R.MAX_WIDTH == A.MAX_WIDTH, f"MAX_WIDTH {R.MAX_WIDTH} ≠ {A.MAX_WIDTH}"


def test_license_in_skill_dir_equals_root():
    # The skill directory travels separately from the repo (install.sh, the
    # Copilot copy); the GPL must go along, and it must be the same text as in
    # the repo root.
    skill = os.path.join(SKILL, "LICENSE")
    root = os.path.join(REPO, "LICENSE")
    with open(skill, "rb") as a, open(root, "rb") as b:
        assert a.read() == b.read(), "the LICENSE in the skill folder differs from the one in the repo root"


def test_copyright_holder_is_make_hay():
    # Make Hay BV holds the copyright of the project (Bart Du Bois stays the
    # author in the manifests). An outside contributor may name themselves on
    # a file of their own (CONTRIBUTING.md), so the test refuses only the old
    # holder, and a license line without a copyright line. The marketplace
    # names Make Hay BV as owner.
    old_holder = re.compile(r"SPDX-FileCopyrightText: .*\bBart Du Bois\b")
    skip = {".git", ".claude", "__pycache__", "archive", "node_modules"}
    errors = []
    for dirpath, dirnames, names in os.walk(REPO):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for n in names:
            path = os.path.join(dirpath, n)
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            rel = os.path.relpath(path, REPO)
            if rel == os.path.join("tests", "test_twins.py"):
                continue                     # the pattern above, not a header
            lines = [x.strip().lstrip("#").strip() for x in text.splitlines()
                     if "SPDX-FileCopyrightText:" in x]
            if "SPDX-License-Identifier:" in text and not lines:
                errors.append(f"{rel}: license line without a copyright line")
            errors += [f"{rel}: {x}" for x in lines if old_holder.match(x)]
    assert not errors, "copyright holder is not Make Hay BV:\n  " + "\n  ".join(errors)
    with open(os.path.join(REPO, ".claude-plugin", "marketplace.json"), encoding="utf-8") as f:
        owner = json.load(f)["owner"]["name"]
    assert owner == "Make Hay BV", f"marketplace.json: owner {owner!r}"


def test_doctor_sh_speaks_like_the_doctor_mode():
    # doctor.sh answers on its own only when python3 is missing; its heading
    # and FAIL line must read like those of `archimate-view.py --doctor`
    with open(os.path.join(HERE, "doctor.sh"), encoding="utf-8") as f:
        sh = f.read()
    with open(os.path.join(HERE, "archimate_kit", "environment.py"), encoding="utf-8") as f:
        env = f.read()
    heading = re.search(r'echo "(== .* ==)"', sh).group(1)
    assert f'out("{heading}\\n")' in env, heading
    fail = re.search(r'echo "(FAIL  )python3 is missing', sh)
    assert fail and 'out(f"FAIL  python ' in env, "the FAIL prefix differs"


def _export_excluded():
    """The paths tools/export_public.py leaves out of the public tree (EXCLUDE)."""
    spec = importlib.util.spec_from_file_location("export_public", os.path.join(REPO, "tools", "export_public.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return tuple(path for path, _ in module.EXCLUDE)


# Where an old script name may still stand (since 1.0 no script under such a
# name is left), and why. The paths the public export leaves out may hold old
# names here and below: they are not part of the public tree.
EXPORT_EXCLUDED = _export_excluded()
MIGRATE_TABLE = "plugins/archimate-kit/skills/view/scripts/archimate_kit/data/migrate-0x.json"
OLD_SCRIPT_NAMES_ALLOWED = {
    "the table of --migrate": (MIGRATE_TABLE,),
    "the tests of the old names": ("tests/test_messages.py", "tests/test_doctor.py",
                                   "tests/test_twins.py", "tests/test_migrate.py",
                                   "tests/test_spec_citations.py"),
    "the fixture in the old spec dialect, kept as it was": ("tests/testdata/old-dialect.json",),
    "the harness measures old refs with their own scripts": ("benchmarks/harness.py", "benchmarks/test_harness.py"),
    "the paths the public export leaves out": EXPORT_EXCLUDED,
    "the upgrade notes from 0.x map each old script to its mode": ("CHANGELOG.md",),
    "OpenSpec: history, and the specs until the change is archived": ("openspec/",),
}
# Single lines that may name an old script, by the text that marks them.
OLD_SCRIPT_LINES_ALLOWED = {}
OLD_SCRIPT_NAME = re.compile(r"(?<![\w-])(archimate-svg|archimate-svg-controle|archimate-nesting-toets|"
                             r"archimate-spec-naar-drawio|archimate-svg-archi-native|"
                             r"archimate-svg-keten|omgevingstest)\.(py|sh)\b")


def test_old_script_names_only_where_allowed():
    allowed = [p for paths in OLD_SCRIPT_NAMES_ALLOWED.values() for p in paths]
    skip = {".git", ".claude", "__pycache__", "node_modules"}
    errors = []
    for dirpath, dirnames, names in os.walk(REPO):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for n in names:
            path = os.path.join(dirpath, n)
            rel = os.path.relpath(path, REPO).replace(os.sep, "/")
            if any(rel == a or (a.endswith("/") and rel.startswith(a)) for a in allowed):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            errors += [f"{rel}:{i}: {m.group(0)}" for i, line in enumerate(text.splitlines(), 1)
                       for m in [OLD_SCRIPT_NAME.search(line)] if m
                       and not any(rel == f and mark in line for f, mark in OLD_SCRIPT_LINES_ALLOWED)]
    assert not errors, "old script name outside the allowed places:\n  " + "\n  ".join(errors)


# Where an old flag may still stand, and why. The old names come from
# the flag rows of the table of --migrate, so a new row is guarded at once.
OLD_FLAGS_ALLOWED = {
    "the table of --migrate": (MIGRATE_TABLE,),
    "the tests of the old flags": ("tests/test_flags.py", "tests/test_messages.py", "tests/test_migrate.py",
                                   "tests/test_twins.py", "tests/test_spec_citations.py"),
    "the harness measures old refs with their own flags": ("benchmarks/harness.py", "benchmarks/test_harness.py"),
    "the paths the public export leaves out": EXPORT_EXCLUDED,
    "the upgrade notes from 0.x map each old flag to its new name": ("CHANGELOG.md",),
    "OpenSpec: history, and the specs until the change is archived": ("openspec/",),
}


def _old_names(kind):
    with open(os.path.join(REPO, MIGRATE_TABLE), encoding="utf-8") as f:
        olds = [r["old"] for r in json.load(f)["renames"] if r["kind"] == kind]
    assert olds, f"migrate-0x.json has no {kind} rows"
    return olds


def test_old_flags_only_where_allowed():
    olds = _old_names("flag")
    old_flag = re.compile(r"(?<![\w-])(" + "|".join(map(re.escape, olds)) + r")(?![\w-])")
    allowed = [p for paths in OLD_FLAGS_ALLOWED.values() for p in paths]
    skip = {".git", ".claude", "__pycache__", "node_modules"}
    errors = []
    for dirpath, dirnames, names in os.walk(REPO):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for n in names:
            path = os.path.join(dirpath, n)
            rel = os.path.relpath(path, REPO).replace(os.sep, "/")
            if any(rel == a or (a.endswith("/") and rel.startswith(a)) for a in allowed):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            # `\n--flag` in a Python string: the escape is not a word character
            text = text.replace("\\n", "\n")
            errors += [f"{rel}:{i}: {m.group(0)}" for i, line in enumerate(text.splitlines(), 1)
                       for m in [old_flag.search(line)] if m
                       and not any(rel == f and mark in line for f, mark in OLD_SCRIPT_LINES_ALLOWED)]
    assert not errors, "old flag outside the allowed places:\n  " + "\n  ".join(errors)


# Where an old embed marker (`<!-- archimate-svg: x -->`, 0.x) may still stand, and why.
# The old names come from the embed-marker rows of the table of --migrate.
OLD_MARKERS_ALLOWED = {
    "the tests of the old markers": ("tests/test_embed.py", "tests/test_migrate.py", "tests/test_twins.py"),
    "OpenSpec: history, and the specs until the change is archived": ("openspec/",),
}


def test_old_embed_markers_only_where_allowed():
    olds = _old_names("embed-marker")
    old_marker = re.compile(r"<!-- /?(" + "|".join(map(re.escape, olds)) + r"):")
    allowed = [p for paths in OLD_MARKERS_ALLOWED.values() for p in paths]
    skip = {".git", ".claude", "__pycache__", "node_modules"}
    errors = []
    for dirpath, dirnames, names in os.walk(REPO):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for n in names:
            path = os.path.join(dirpath, n)
            rel = os.path.relpath(path, REPO).replace(os.sep, "/")
            if any(rel == a or (a.endswith("/") and rel.startswith(a)) for a in allowed):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            errors += [f"{rel}:{i}" for i, line in enumerate(text.splitlines(), 1) if old_marker.search(line)]
    assert not errors, "old embed marker outside the allowed places:\n  " + "\n  ".join(errors)


# Where the rule codes of 0.x (EA-1, EA-2, EA-3) may still stand, and why.
# Since 1.0 a rule has only its id (nesting/no-line-when-nested, …).
RULE_CODES_ALLOWED = {
    "--migrate flags them in the prose of house rules": (MIGRATE_TABLE,),
    "the guard itself": ("tests/test_twins.py",),
    "the harness reads the output of old refs": ("benchmarks/test_harness.py", "benchmarks/agentspecs/"),
    "the paths the public export leaves out": EXPORT_EXCLUDED,
    "the release notes of 0.x, and the upgrade notes": ("CHANGELOG.md",),
    "OpenSpec: history, and the specs until the change is archived": ("openspec/changes/",),
}
RULE_CODE = re.compile(r"\bEA-[123]\b")


def _open_changes():
    folder = os.path.join(REPO, "openspec", "changes")
    if not os.path.isdir(folder):        # a tree without open changes or an archive (the public export)
        return []
    return [d for d in os.listdir(folder) if d != "archive" and os.path.isdir(os.path.join(folder, d))]


def test_rule_codes_only_where_allowed():
    allowed = [p for paths in RULE_CODES_ALLOWED.values() for p in paths]
    if _open_changes():
        # an open change may still have to take them out of the main specs
        allowed.append("openspec/specs/")
    skip = {".git", ".claude", "__pycache__", "node_modules"}
    errors = []
    for dirpath, dirnames, names in os.walk(REPO):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for n in names:
            path = os.path.join(dirpath, n)
            rel = os.path.relpath(path, REPO).replace(os.sep, "/")
            if any(rel == a or (a.endswith("/") and rel.startswith(a)) for a in allowed):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            errors += [f"{rel}:{i}" for i, line in enumerate(text.splitlines(), 1) if RULE_CODE.search(line)]
    assert not errors, "rule code outside the allowed places:\n  " + "\n  ".join(errors)


def test_python_minimum_equal_everywhere():
    # The minimum appears in five places: the version check users see, the
    # requirement in the README, the CI container that actually tests it, the
    # Python of the CI smoke job, and the container of the performance gate.
    def read_file(*parts):
        with open(os.path.join(REPO, *parts), encoding="utf-8") as f:
            return f.read()

    m = re.search(r"^MIN_PYTHON = \((\d+), (\d+)\)$",
                  read_file(HERE, "archimate_kit", "environment.py"), re.M)
    assert m, "MIN_PYTHON not found in archimate_kit/environment.py"
    minimum = f"{m.group(1)}.{m.group(2)}"
    readme = re.search(r"Python (\d+\.\d+) or newer", read_file("README.md"))
    workflow = read_file(".github", "workflows", "ci.yml")
    ci = re.search(r'^\s*python: \["(\d+\.\d+)"', workflow, re.M)
    assert readme and ci, "requirement in README.md or matrix in ci.yml not found"
    assert readme.group(1) == minimum, f"README.md says {readme.group(1)}, environment.py {minimum}"
    assert ci.group(1) == minimum, f"ci.yml tests {ci.group(1)} as the minimum, environment.py {minimum}"
    # the smoke job runs on the lower bound too (actions/setup-python)
    smoke = re.findall(r'^\s*python-version: "(\d+\.\d+)"', workflow, re.M)
    assert smoke, "no python-version for the smoke job in ci.yml"
    assert set(smoke) == {minimum}, f"ci.yml runs the smoke on {smoke}, environment.py says {minimum}"
    # the performance gate runs on the lower bound too: the slowest Python the kit supports
    perf = re.search(r"^\s*container: python:(\d+\.\d+)-slim", read_file(".github", "workflows", "perf.yml"), re.M)
    assert perf, "container in perf.yml not found"
    assert perf.group(1) == minimum, f"perf.yml runs on {perf.group(1)}, environment.py {minimum}"


def test_coupled_layout_constants_keep_their_relation():
    # Constants that depend on each other: each has one name, and this test
    # guards the relation between them.
    from archimate_kit.checks import geometry as C
    # a junction must be wider than the router's alignment threshold, or a line
    # to it can never be straight
    assert A.POINT_D > A.ALIGN_MIN, f"POINT_D {A.POINT_D} ≤ ALIGN_MIN {A.ALIGN_MIN}"
    # two ports the auto-layout spreads must not count as CLOSE PARALLEL, while
    # the side has room (the corner can push them closer)
    assert C._PARALLEL_THRESHOLD < A.AUTO_PORT_SPACING, (
        f"_PARALLEL_THRESHOLD {C._PARALLEL_THRESHOLD} ≥ AUTO_PORT_SPACING {A.AUTO_PORT_SPACING}")
    # every line the router draws straight keeps a lane for port spreading
    assert 2 * A.LANE_INSET <= A.ALIGN_MIN, (
        f"2 × LANE_INSET {A.LANE_INSET} > ALIGN_MIN {A.ALIGN_MIN}")


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
