#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_bare_check.py — the bare check (`bench.py --bare-check`) follows renames.

Why this exists: the check searches the git history by path. The move to
English renamed the examples (bestelproces → order-process); without `--follow` the check
would no longer see a diagram or layout fields under the old name, and turn
green but blind instead of red. These cases build a small repo in a temp
directory, rename a spec in it, and check that the old history still counts.

One case reads no git: the specs that list the layout fields (repo-guards,
agent-measurement) must name the same set as LAYOUT_FIELDS_* in bench.py.

    python3 tests/test_bare_check.py

Needs git; without it the test says so and passes nothing.
"""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from paths import BENCHMARKS, REPO  # noqa: E402

if BENCHMARKS not in sys.path:
    sys.path.insert(0, BENCHMARKS)
import bench  # noqa: E402

BARE = {"title": "t", "_bare": True,
        "elements": [{"id": "a", "type": "Business_Actor", "label": "A"},
                     {"id": "b", "type": "Business_Role", "label": "B"}],
        "relations": [{"from": "a", "to": "b", "type": "assignment"}]}


def _git(repo, *args):
    subprocess.run(("git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "-c", "commit.gpgsign=false") + args,
                   check=True, capture_output=True, text=True)


def _write(repo, rel, content):
    path = os.path.join(repo, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content if isinstance(content, str) else json.dumps(content, indent=2) + "\n")
    return path


def _check(repo, rel):
    """bare_check on one spec of `repo`: (number of findings, printed text)."""
    out = io.StringIO()
    old_root = bench._ROOT
    bench._ROOT = repo
    try:
        with contextlib.redirect_stdout(out):
            errors = bench.bare_check([os.path.join(repo, rel)])
    finally:
        bench._ROOT = old_root
    return errors, out.getvalue()


@contextlib.contextmanager
def _repo():
    t = tempfile.mkdtemp(prefix="bare-check-")
    try:
        _git(t, "init", "-q")
        yield t
    finally:
        shutil.rmtree(t, True)


def test_a_renamed_spec_without_history_is_clean():
    with _repo() as r:
        _write(r, "v/old.json", BARE)
        _git(r, "add", ".")
        _git(r, "commit", "-qm", "one")
        _git(r, "mv", "v/old.json", "v/new.json")
        _git(r, "commit", "-qm", "two")
        errors, text = _check(r, "v/new.json")
        assert errors == 0, text


def test_a_diagram_under_the_old_name_still_counts():
    with _repo() as r:
        _write(r, "v/old.json", BARE)
        _write(r, "v/old.svg", "<svg/>\n")
        _git(r, "add", ".")
        _git(r, "commit", "-qm", "one")
        _git(r, "rm", "-q", "v/old.svg")
        _git(r, "mv", "v/old.json", "v/new.json")
        _git(r, "commit", "-qm", "two")
        errors, text = _check(r, "v/new.json")
        assert errors == 1 and "v/old.svg" in text, text


def test_layout_fields_under_the_old_name_still_count():
    with _repo() as r:
        laid_out = json.loads(json.dumps(BARE))
        laid_out["elements"][0]["pos"] = [10, 10]
        _write(r, "v/old.json", laid_out)
        _git(r, "add", ".")
        _git(r, "commit", "-qm", "one")
        _write(r, "v/old.json", BARE)
        _git(r, "commit", "-qam", "bare again")
        _git(r, "mv", "v/old.json", "v/new.json")
        _git(r, "commit", "-qm", "renamed")
        errors, text = _check(r, "v/new.json")
        assert errors == 1 and "layout field" in text, text


def _spec_text(capability):
    """The main spec of `capability` plus the delta specs of the open changes."""
    paths = [os.path.join(REPO, "openspec", "specs", capability, "spec.md")]
    changes = os.path.join(REPO, "openspec", "changes")
    paths += [os.path.join(changes, n, "specs", capability, "spec.md")
              for n in sorted(os.listdir(changes) if os.path.isdir(changes) else []) if n != "archive"]
    texts = []
    for path in paths:
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                texts.append(f.read())
    return "\n".join(texts)


def _fields(listing):
    return set(re.findall(r"`(\w+)`", listing))


def test_the_specs_name_the_layout_fields_of_bench():
    # One set of layout fields (LAYOUT_FIELDS_* in bench.py); the specs that list them must follow.
    guards = _spec_text("repo-guards")
    for where, fields in (("on an element", bench.LAYOUT_FIELDS_ELEMENT),
                          ("on a relationship", bench.LAYOUT_FIELDS_RELATION),
                          ("on the spec itself", bench.LAYOUT_FIELDS_SPEC)):
        m = re.search(r"((?:`\w+`(?:, | and ))*`\w+`) " + where, guards)
        assert m and _fields(m.group(1)) == set(fields), (where, m and m.group(1))
    every = set(bench.LAYOUT_FIELDS_ELEMENT + bench.LAYOUT_FIELDS_RELATION + bench.LAYOUT_FIELDS_SPEC)
    m = re.search(r"`source\.json` carries no ((?:`\w+`(?:, | or ))*`\w+`)", _spec_text("agent-measurement"))
    assert m and _fields(m.group(1)) == every, m and m.group(1)


def main():
    if shutil.which("git") is None:
        print("git not found: nothing checked")
        print("0 test(s) passed")
        return 0
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
