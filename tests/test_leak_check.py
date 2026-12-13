#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_leak_check.py — the leak check sees what it must, and skips the rest.

Why this exists: `tools/leak_check.py` is the gate before every push, and a
clean run on the repo proves only that nothing is reported, not that a leak
would be. These cases build a small tree in a temp directory, run the script
on it and check the hits: each structural pattern fires, the private pattern
file adds its own, the skipped places stay skipped, and the report has the
form the spec describes.

The named patterns live in a private file outside the repo. These tests never
read the owner's file: every run gets a pattern file of dummy names in a temp
directory, or an empty HOME without one. The probe strings are built at run
time from pieces (`"/ho" + "me/"`): the leak check scans `tests/` too, and a
literal home path in this file would make the repo itself red.

    python3 tests/test_leak_check.py
"""
import atexit
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

from paths import EMPTY_HOME, REPO  # noqa: E402

SCRIPT = os.path.join(REPO, "tools", "leak_check.py")

HOME_MAC = "/Us" + "ers/"
HOME_LINUX = "/ho" + "me/"
LEAK = "see " + HOME_MAC + "someone/notes for this"

# A private pattern file with dummy names, as the owner keeps one outside the repo.
DUMMY_PATTERNS = """# dummy names, for the tests only

[internal name] \\bAcmeCorp\\b
[internal system] \\b(Zorblax|Quuxwerk)\\b
"""


def _load():
    spec = importlib.util.spec_from_file_location("leak_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tree(files):
    """A temp directory with `files` ({relative path: text or bytes})."""
    root = tempfile.mkdtemp(prefix="leak-")
    atexit.register(shutil.rmtree, root, True)
    for rel, content in files.items():
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(content if isinstance(content, bytes) else content.encode("utf-8"))
    return root


def _pattern_file(text=DUMMY_PATTERNS):
    return os.path.join(_tree({"leak-patterns.txt": text}), "leak-patterns.txt")


def _run(root, cwd=None, patterns=None, home=None):
    """Run the leak check on `root`, with the dummy pattern file unless `patterns` says otherwise.

    `patterns=False` leaves $LEAK_CHECK_PATTERNS unset and runs with an empty HOME (`home`)."""
    env = {k: v for k, v in os.environ.items() if k != "LEAK_CHECK_PATTERNS"}
    if patterns is False:
        env["HOME"] = home or EMPTY_HOME
    else:
        env["LEAK_CHECK_PATTERNS"] = patterns or _pattern_file()
    args = [sys.executable, SCRIPT] + ([] if cwd else [root])
    result = subprocess.run(args, capture_output=True, text=True, cwd=cwd or REPO, env=env)
    return result.returncode, result.stdout


def _hits(out):
    return [line.split()[0] for line in out.splitlines() if line.startswith("  ") and "  [" in line]


def _reasons(out):
    """{line number: reason} of the hits in `a.md`."""
    found = {}
    for line in out.splitlines():
        if line.startswith("  a.md:"):
            where, reason = line.strip().split("  [", 1)
            found[int(where.split(":")[1])] = reason.rstrip("]")
    return found


# One probe per structural pattern, and per dummy pattern, each built from pieces, with its reason.
PROBES = [
    ("see [" + "[Some note]]", "wikilink to a vault note"),
    ("at " + HOME_MAC + "someone/x", "absolute path on a development machine"),
    ("at " + HOME_MAC + "someone", "absolute path on a development machine"),
    ("at " + HOME_LINUX + "someone and more", "absolute path on a development machine"),
    ("Toege" + "voegd op 2026-01-02 voor het X-schema", "dated provenance claim pointing to an external schema"),
    ("Aanlei" + "ding: het Foo-schema", "stated cause that opens with a proper noun"),
    ("Cau" + "se: the Foo–routing", "stated cause that opens with a proper noun"),   # an en dash
    ("the Acme" + "Corp team", "internal name"),
    ("the Zorb" + "lax system", "internal system"),
    ("the Quux" + "werk system", "internal system"),
]


def test_every_pattern_fires_with_its_reason():
    code, out = _run(_tree({"a.md": "\n".join(p for p, _ in PROBES) + "\n"}))
    assert code == 1, out
    found = _reasons(out)
    for i, (probe, reason) in enumerate(PROBES, 1):
        assert found.get(i) == reason, (probe, found.get(i), reason)


def test_the_exemptions_hold_and_stay_narrow():
    exempt = ["embed it as ![" + "[name.svg]]", "or as ![" + "[naam.svg]]",
              "route: [" + "[x,y]]", "pairs [" + "[x,y]], …]"]
    code, out = _run(_tree({"a.md": "\n".join(exempt) + "\n"}))
    assert code == 0, out
    # without the exemption each of these lines would be a wikilink; another name stays a hit
    narrow = ["embed it as ![" + "[plan.svg]]", "pairs [" + "[x,y]] and more", "route: [" + "[Alpha]]"]
    code, out = _run(_tree({"a.md": "\n".join(narrow) + "\n"}))
    assert code == 1 and _reasons(out) == {1: "wikilink to a vault note",
                                           2: "wikilink to a vault note",
                                           3: "wikilink to a vault note"}, out


def test_a_known_false_positive_of_the_cause_pattern():
    # The cause pattern also matches ordinary prose (see its comment in leak_check.py): such a
    # line is a hit, and the remedy is an exemption with a reason, not a narrower pattern.
    code, out = _run(_tree({"a.md": "Reas" + "on: SVG-route is shorter\n"}))
    assert code == 1 and _reasons(out) == {1: "stated cause that opens with a proper noun"}, out


def test_extensions_hidden_folders_svg_puml_and_html():
    names = ["a.md", "b.py", "c.sh", "d.json", "e.txt", "f.yml", "g.yaml", "h.toml", "noext",
             "L.PY", "M.MD", ".claude/o.md", "p.svg", "q.html", "r.puml"]
    code, out = _run(_tree({n: LEAK + "\n" for n in names}))
    assert code == 1, out
    assert "leak_check — 15 text files scanned" in out, out
    assert sorted(h.rsplit(":", 1)[0] for h in _hits(out)) == sorted(names), out


def test_skipped_places_and_the_worktree_git_file():
    files = {n: LEAK + "\n" for n in (".git/x.md", "__pycache__/x.md", ".venv/x.md",
                                      "node_modules/x.md", "sub/settings.local.json",
                                      "j.png", "k.css", "runs.jsonl")}
    files["bad.md"] = b"\xff\xfe " + LEAK.encode("utf-8")
    # in a git worktree, `.git` is a file with one `gitdir:` line holding an absolute path
    files["wt/.git"] = "gitdir: " + HOME_MAC + "someone/repo/.git/worktrees/wt\n"
    code, out = _run(_tree(files))
    assert code == 0, out
    assert "leak_check — 0 text files scanned" in out, out
    assert _load().IGNORE_FILES == {"settings.local.json", ".git"}


def test_the_paths_the_export_excludes_are_left_out():
    """In the private repo (it holds register.md) they never ship; the list comes from export_public.EXCLUDE."""
    excluded = _load().private_paths()
    assert "benchmarks/register.md" in excluded and "openspec/changes/archive/" in excluded, excluded
    files = {"benchmarks/register.md": LEAK, "benchmarks/harness-runs.jsonl": LEAK,
             "openspec/changes/archive/x/proposal.md": LEAK,
             # a sibling or a look-alike is still scanned
             "openspec/changes/live/proposal.md": LEAK, "benchmarks/register.md.bak.md": LEAK}
    code, out = _run(_tree(files))
    assert code == 1 and sorted(_hits(out)) == ["benchmarks/register.md.bak.md:1",
                                                "openspec/changes/live/proposal.md:1"], out
    assert ("left out: benchmarks/harness-runs.jsonl, benchmarks/register.md, "
            "openspec/changes/archive/ (private: the public export excludes them)") in out, out
    code, out = _run(_tree({"a.md": "clean\n"}))
    assert code == 0 and "left out" not in out, out
    # in a tree without register.md, such as the public repo, the archived changes are scanned
    code, out = _run(_tree({"openspec/changes/archive/x/proposal.md": LEAK}))
    assert code == 1 and _hits(out) == ["openspec/changes/archive/x/proposal.md:1"], out
    assert "left out" not in out, out
    # the marker alone is not enough: anyone can commit a register.md, so without the private
    # patterns (public CI), or with a file that holds none, everything is scanned
    marked = {"benchmarks/register.md": "notes\n", "openspec/changes/archive/x/proposal.md": LEAK}
    for patterns in (False, _pattern_file("# only a comment\n")):
        code, out = _run(_tree(marked), patterns=patterns)
        assert code == 1 and _hits(out) == ["openspec/changes/archive/x/proposal.md:1"], out
        assert "left out" not in out, out


def test_another_name_next_to_settings_local_is_scanned():
    code, out = _run(_tree({"s/settings.local.json": LEAK, "s/settings.json": LEAK}))
    assert code == 1 and _hits(out) == ["s/settings.json:1"], out


def test_home_paths_in_any_casing():
    lines = [HOME_MAC + "someone/x", HOME_MAC + "Someone/x", HOME_MAC + "Some.One/x",
             HOME_LINUX + "someone/x", HOME_LINUX + "Some_One/x"]
    code, out = _run(_tree({"a.md": "\n".join(lines) + "\n"}))
    assert code == 1 and len(_hits(out)) == len(lines), out
    assert out.count("[absolute path on a development machine]") == len(lines), out


def test_provenance_and_cause_in_dutch_and_english():
    lines = ["Toege" + "voegd 2026-01-02 voor het X-schema",
             "Add" + "ed 2026-01-02 for the X schema",
             "Add" + "ed on 2026-01-02 for the X schema",
             "Aanlei" + "ding: het Foo-schema",
             "Cau" + "se: the Foo-routing",
             "Reas" + "on: Foo-divergence"]
    code, out = _run(_tree({"a.md": "\n".join(lines) + "\n"}))
    assert code == 1 and len(_hits(out)) == len(lines), out
    assert out.count("[dated provenance claim pointing to an external schema]") == 3, out
    assert out.count("[stated cause that opens with a proper noun]") == 3, out


def test_ordinary_english_is_not_a_hit():
    lines = ["Added a check for the layout.", "Cause: a stale cache.", "Reason: too wide",
             "the path ~/notes", "/usr/share/x and /tmp/x", "/var/someone/x"]
    code, out = _run(_tree({"a.md": "\n".join(lines) + "\n"}))
    assert code == 0, out


def test_the_spec_quotes_the_fragment_width():
    width = _load().FRAGMENT_WIDTH
    paths = [os.path.join(REPO, "openspec", "specs", "repo-guards", "spec.md")]
    changes = os.path.join(REPO, "openspec", "changes")
    paths += [os.path.join(changes, n, "specs", "repo-guards", "spec.md")
              for n in sorted(os.listdir(changes) if os.path.isdir(changes) else []) if n != "archive"]
    text = ""
    for path in paths:
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                text += f.read()
    for phrase in (f"longer than {width} characters", f"the first {width} characters"):
        assert phrase in text, f"repo-guards does not quote {phrase}"


def test_report_form_one_line_once_and_truncation():
    module = _load()
    long_line = "    " + LEAK + " Acme" + "Corp " + "x" * 200
    code, out = _run(_tree({"sub/n.md": long_line + "\n"}))
    assert code == 1, out
    lines = out.splitlines()
    # the first pattern in the list wins: the structural ones come before the private ones
    i = lines.index("  sub/n.md:1  [absolute path on a development machine]")
    assert lines[i + 1] == "      " + long_line.strip()[:module.FRAGMENT_WIDTH], lines[i + 1]
    assert out.count("sub/n.md:1") == 1, out
    assert lines[-2:] == ["1 finding(s). Remove them, or — if a hit does belong",
                          "here — add it to EXEMPTIONS with its reason."], lines[-2:]


def test_without_an_argument_the_current_folder():
    root = _tree({"sub/n.md": LEAK})
    code, out = _run(root, cwd=root)
    assert code == 1 and _hits(out) == ["sub/n.md:1"], out


def test_the_script_itself_is_scanned_and_names_nothing():
    # the script ships, so it holds only structural patterns and is scanned like any other file
    module = _load()
    assert [reason for _, reason in module.PATTERNS] == [
        "wikilink to a vault note", "absolute path on a development machine",
        "dated provenance claim pointing to an external schema",
        "stated cause that opens with a proper noun"], module.PATTERNS
    with open(SCRIPT, encoding="utf-8") as f:
        code, out = _run(_tree({"tools/leak_check.py": f.read()}))
    assert code == 0 and "leak_check — 1 text file scanned" in out, out


def test_without_the_private_file_only_the_structural_patterns_run():
    lines = ["the Acme" + "Corp team", LEAK]
    code, out = _run(_tree({"a.md": "\n".join(lines) + "\n"}), patterns=False)
    assert code == 1 and _reasons(out) == {2: "absolute path on a development machine"}, out
    note = [line for line in out.splitlines() if line.startswith("patterns: ")]
    expected = "~" + os.sep + os.path.join(".config", "archimate-kit", "leak-patterns.txt")
    assert note == [f"patterns: 4 structural, no private pattern file at {expected}: only the "
                    "structural patterns ran (set LEAK_CHECK_PATTERNS to use another file)"], out
    # the default place under HOME is read when it exists
    home = _tree({os.path.join(".config", "archimate-kit", "leak-patterns.txt"): DUMMY_PATTERNS})
    code, out = _run(_tree({"a.md": "\n".join(lines) + "\n"}), patterns=False, home=home)
    assert code == 1 and _reasons(out) == {1: "internal name",
                                           2: "absolute path on a development machine"}, out
    assert "patterns: 4 structural, 2 private pattern(s) from " in out, out


def test_a_named_file_that_is_missing_or_wrong_stops_with_exit_2():
    root = _tree({"a.md": "clean\n"})
    missing = os.path.join(root, "no-such-file.txt")
    code, out = _run(root, patterns=missing)
    assert code == 2 and out == "", out
    for text in ("AcmeCorp without a reason\n", "[reason] (unclosed\n"):
        code, out = _run(root, patterns=_pattern_file(text))
        assert code == 2 and out == "", (text, out)
    # comments and blank lines are not patterns
    code, out = _run(root, patterns=_pattern_file("# only a comment\n\n"))
    assert code == 0 and "patterns: 4 structural, 0 private pattern(s) from " in out, out


def test_a_pattern_file_inside_the_root_stops_with_exit_2():
    """A copy in the tree would be committed, and published, with the names it guards."""
    root = _tree({"a.md": "clean\n", "private/leak-patterns.txt": DUMMY_PATTERNS})
    code, out = _run(root, patterns=os.path.join(root, "private", "leak-patterns.txt"))
    assert code == 2 and out == "", out
    # also at the default place, when the scanned tree is the home folder itself
    home = _tree({"a.md": "clean\n", ".config/archimate-kit/leak-patterns.txt": DUMMY_PATTERNS})
    code, out = _run(home, patterns=False, home=home)
    assert code == 2 and out == "", out
    # the root spelled in another case (on a case-insensitive file system) or reached through
    # a symlink is still the same folder: compared by device and inode, not by path text
    other_case = root.upper() if os.path.basename(root) != os.path.basename(root).upper() else root.lower()
    if os.path.exists(other_case) and os.path.samefile(other_case, root):
        code, out = _run(other_case, patterns=os.path.join(root, "private", "leak-patterns.txt"))
        assert code == 2 and out == "", out
    link = os.path.join(_tree({}), "link")
    os.symlink(root, link)
    code, out = _run(link, patterns=os.path.join(root, "private", "leak-patterns.txt"))
    assert code == 2 and out == "", out
    code, out = _run(root, patterns=os.path.join(link, "private", "leak-patterns.txt"))
    assert code == 2 and out == "", out
    # next to the tree is fine
    code, out = _run(_tree({"a.md": "clean\n"}), patterns=_pattern_file())
    assert code == 0, out


def test_exemptions_have_a_reason():
    for pattern, reason in _load().EXEMPTIONS:
        assert pattern and reason.strip(), pattern


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
