#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_shared_instance.py — regression test for the shared generator instance.

Why this exists: the 0.x scripts for the geometry check, the nesting check and
the chain each loaded `archimate-view.py` themselves via importlib, without `sys.modules`. So
two scripts in one process ended up with two modules, each with its own
`SpecError` class and its own house-rules cache. Observed: `except SpecError` in one
instance did not catch a `SpecError` raised by the other, so a broken
house-rules block in the middle of a combined chain ended with a traceback and
exit 1 — and exit 1 is meant to signal a finding, not a bug.

Now the checks live in the package (`archimate_kit.checks`) and
reach the generator through `archimate_kit.facade`, with ordinary imports: one
module, one instance. This test keeps it that way. It imports the package
fresh each time, after removing every `archimate_kit` entry from
`sys.modules`: a stale module from an earlier case would otherwise skew the
result.

    python3 tests/test_shared_instance.py

Exit 0 = there is one generator instance.
"""
import importlib
import os
import sys
import tempfile

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401

BROKEN_BLOCK = "# House rules\n\n```json notation-rules\n{ this is not json\n```\n"
VALID_BLOCK = ("# House rules\n\n```json notation-rules\n"
               '{"nesting": [{"container": ["Technology_SystemSoftware"], "nested": '
               '["Application_Component"], "relation": "assignment", '
               '"direction": "source"}]}\n```\n')

# two separate components and one relation: no nesting, so no project rows needed
# for validation
SPEC = {
    "title": "test — instance",
    "elements": [
        {"id": "a", "type": "Application_Component", "label": "a"},
        {"id": "b", "type": "Application_Component", "label": "b"},
    ],
    "relations": [{"from": "a", "to": "b", "type": "flow"}],
}


def _load_fresh():
    """Import the geometry check and the nesting check fresh; return
    (check, nesting check)."""
    for name in [n for n in sys.modules if n == "archimate_kit" or n.startswith("archimate_kit.")]:
        del sys.modules[name]
    return (importlib.import_module("archimate_kit.checks.geometry"),
            importlib.import_module("archimate_kit.checks.nesting"))


def _in_dir_with_house_rules(content, func):
    """Run `func` with a working directory that contains
    `.archimate-kit/house-rules.md`."""
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, ".archimate-kit"))
        with open(os.path.join(t, ".archimate-kit", "house-rules.md"), "w",
                  encoding="utf-8") as f:
            f.write(content)
        old_cwd = os.getcwd()
        os.chdir(t)
        try:
            return func()
        finally:
            os.chdir(old_cwd)


def test_check_and_nesting_check_share_a_generator():
    C, N = _load_fresh()
    assert C.A is N.A is sys.modules["archimate_kit.facade"], "two instances"
    assert C.A.SpecError is N.A.SpecError is sys.modules["archimate_kit.errors"].SpecError


def test_spec_error_from_nesting_check_is_caught_by_check():
    C, N = _load_fresh()

    def broken():
        # the house rules load lazily: nothing touches them until the
        # nesting check
        try:
            N.check_spec(SPEC)
        except C.A.SpecError as e:       # the `except` in run_entry_point()
            return str(e)
        return None

    message = _in_dir_with_house_rules(BROKEN_BLOCK, broken)
    assert message is not None, "the SpecError from the nesting check was not caught"
    assert "the notation-rules block is not valid JSON" in message, message


def test_project_rows_cache_is_filled_once():
    C, N = _load_fresh()

    def load():
        assert C.A._house_rules_cache == {}
        first = C.A._load_project_nesting_rules()
        second = N.A._load_project_nesting_rules()
        return first, second

    first, second = _in_dir_with_house_rules(VALID_BLOCK, load)
    assert len(first) == 1 and first[0][3] == "deviation", first
    assert second is first, "the cache was filled twice"
    assert [rows for rows, _, _ in C.A._house_rules_cache.values()] == [first]


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
