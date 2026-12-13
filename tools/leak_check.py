#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""leak_check.py — does anything in this repo point to where it came from?

The repo must hold no confidential or third-party content: no internal
names, private paths or notes. This script makes sure it stays that way:
run it before every push, not after.

    python3 tools/leak_check.py [repo-root]

Exit 0 = clean. Exit 1 = something is in there that does not belong.
Exit 2 = the private pattern file named in $LEAK_CHECK_PATTERNS is missing,
holds a line that is not a pattern, or lies inside the scanned tree (a copy
there would be committed, and published, with the names it guards).

In the private repo, recognized by `benchmarks/register.md`, and only when
the private pattern file ran, the paths that `tools/export_public.py` leaves
out of the public tree (its `EXCLUDE` list) are not scanned: they are
private working files that never ship. The list is
imported, not copied, so the two cannot drift. Everywhere else, such as the
public repo with its own archived changes or a run without the private
file, those paths are scanned like the rest: a committed marker file alone
cannot turn the scan off.

Two kinds of patterns. The structural ones below hold no names: wikilinks,
home-folder paths, dated provenance claims and stated causes. The named ones
would leak the very names they guard against, so they live in a private file
outside the repo: $LEAK_CHECK_PATTERNS, or by default
~/.config/archimate-kit/leak-patterns.txt. One pattern per line, the reason
in square brackets and then a Python regular expression:

    [internal name] \\bExampleCorp\\b

Blank lines and lines that start with `#` are skipped. Without that file the
structural patterns still run, and the report says so in one line.

Why a script rather than a one-line grep: a handful of hits do belong here
(the Obsidian embed syntax is a documented target environment, and the
waypoints of a route are pairs in nested square brackets). Unless those
exceptions are recorded explicitly, someone has to reassess every time
whether a hit is a problem, and then "zero leaks" is no longer a hard
criterion but a gut feeling.
"""
import importlib.util
import os
import re
import sys

# Patterns that point to the source environment without naming it. Deliberately
# broader than paths alone: a wikilink names a note without any folder in it.
PATTERNS = [
    (r"\[\[[A-Za-z][^\]]*\]\]", "wikilink to a vault note"),
    # A home folder on macOS (`/Users/<name>`) or Linux (`/home/<name>`), with
    # any casing (a user name with a capital is still a user name), also at the
    # end of a line or before a space. Deliberately out of scope: `~/…`, a
    # lowercase `/users/` and a Windows `C:\Users\` path.
    (r"(?:/Users|/home)/[A-Za-z0-9._-]+(?![A-Za-z0-9._-])", "absolute path on a development machine"),
    # A structural pattern instead of a list of names: a name nobody can list
    # in advance still tends to come with a dated provenance claim that points
    # to an external schema, and that shape a pattern can match. It matches the
    # Dutch wording and its English counterpart. Deliberately out of scope:
    # other cue words and a lowercase "added" or "toegevoegd".
    (r"(?:Toegevoegd|Added)\s+(?:on\s+|op\s+)?\d{4}-\d{2}-\d{2}\s+(?:voor|for)\b",
     "dated provenance claim pointing to an external schema"),
    # A known trade-off: this also matches ordinary prose such as "Reason:
    # SVG-route …", the kind of false positive that makes a generic pattern for
    # UPPERCASE words unusable. A leak costs more than an exemption, so the
    # pattern stays: give such a line an exemption with its reason.
    (r"(?:Aanleiding|Cause|Reason):\s*(?:het|de|een|the|a|an)?\s*[A-Z][A-Za-z]*[-–]",
     "stated cause that opens with a proper noun"),
]

# The private file with the named patterns, and the variable that moves it.
PATTERNS_ENV = "LEAK_CHECK_PATTERNS"
DEFAULT_PATTERNS_FILE = os.path.join("~", ".config", "archimate-kit", "leak-patterns.txt")
_PATTERN_LINE = re.compile(r"\[([^\]]+)\]\s+(\S.*)$")

# Hits that do belong here. Each comes with its reason, because an exemption
# without one will sooner or later become a loophole.
EXEMPTIONS = [
    (r"!\[\[(?:name|naam)\.svg\]\]",
     "Obsidian embed syntax — a documented target environment, not a vault reference "
     "(`naam.svg` is the 0.x spelling of the placeholder)"),
    (r"route\s*:\s*\[\[x,y\]",
     "JSON notation for waypoints, not a wikilink"),
    (r"\[\[x,y\]\], …\]",
     "same, in the spec field documentation"),
]

IGNORE_DIRS = {".git", "__pycache__", ".venv", "node_modules"}
IGNORE_FILES = {
    "settings.local.json",  # local Claude Code permissions: gitignored, holds machine paths, never ships
    ".git",                 # in a git worktree a file with a `gitdir:` line: git's bookkeeping, not repo content
}
# `.svg` carries visible text (labels, titles) and ships in the plugin
# (references/examples/*.svg); `.puml` carries the same labels as text. `.html`
# carries visible text too and is scanned as well, although none is tracked or
# generated today.
TEXT_EXT = {".md", ".py", ".sh", ".json", ".txt", ".yml", ".yaml", ".toml", ".svg", ".puml",
            ".html", ""}
# The width of the hit line in the report. Chosen by eye, not measured.
FRAGMENT_WIDTH = 110


class PatternFileError(Exception):
    pass


def private_paths():
    """The paths that the public export leaves out, from tools/export_public.py next to this script."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "export_public.py")
    spec = importlib.util.spec_from_file_location("export_public", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return [p for p, _reason in module.EXCLUDE]


def _private(rel, excluded):
    return any(rel == e or (e.endswith("/") and rel.startswith(e)) for e in excluded)


def patterns_file():
    """Return (path, named): the private pattern file, and whether $LEAK_CHECK_PATTERNS named it."""
    named = os.environ.get(PATTERNS_ENV)
    return os.path.expanduser(named or DEFAULT_PATTERNS_FILE), bool(named)


def _shown(path):
    """`path` for the report, with the home folder as `~`, so the report carries no user name."""
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if home not in ("", "~") and path.startswith(home + os.sep) else path


def read_patterns(path):
    """The (pattern, reason) pairs of a private pattern file."""
    found = []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = _PATTERN_LINE.match(line)
            if not m:
                raise PatternFileError(f"{path}:{lineno}: expected `[reason] pattern`")
            try:
                re.compile(m.group(2))
            except re.error as e:
                raise PatternFileError(f"{path}:{lineno}: not a regular expression ({e})") from None
            found.append((m.group(2), m.group(1).strip()))
    return found


def _inside(path, root):
    """Does `path` lie inside `root`? Compared by device and inode while walking up the
    parents of `path`, both as given and resolved, so neither case-insensitive file
    systems nor symlinks hide a pattern file in the tree."""
    try:
        top = os.stat(root)
    except OSError:
        return False
    for start in (os.path.abspath(path), os.path.realpath(path)):
        current = os.path.dirname(start)
        while True:
            try:
                st = os.stat(current)
            except OSError:
                st = None
            if st is not None and (st.st_dev, st.st_ino) == (top.st_dev, top.st_ino):
                return True
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent
    return False


def is_exempt(line):
    for pat, _reason in EXEMPTIONS:
        if re.search(pat, line):
            return True
    return False


def main():
    root = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
    path, named = patterns_file()
    try:
        if os.path.isfile(path):
            private = read_patterns(path)
            note = f"{len(private)} private pattern(s) from {_shown(path)}"
        elif named:
            raise PatternFileError(f"{PATTERNS_ENV} names {_shown(path)}, which is not a file")
        else:
            private = []
            note = (f"no private pattern file at {_shown(path)}: only the structural patterns ran "
                    f"(set {PATTERNS_ENV} to use another file)")
    except (OSError, UnicodeDecodeError, PatternFileError) as e:
        print(f"leak_check: {e}", file=sys.stderr)
        return 2
    if os.path.isfile(path) and _inside(path, root):
        print(f"leak_check: the private pattern file {_shown(path)} lies inside {_shown(root)}; "
              f"a commit there would publish the names it guards. Move it out of the tree, "
              f"or point {PATTERNS_ENV} at a file elsewhere.", file=sys.stderr)
        return 2
    patterns = PATTERNS + private
    # Only the private repo holds paths that stay private, and only a run with the private
    # patterns may skip them: the marker is a file anyone can commit, so in public CI (no
    # pattern file) it never turns the scan of those paths off.
    private_repo = os.path.isfile(os.path.join(root, "benchmarks", "register.md"))
    excluded = private_paths() if private_repo and private else []
    findings = []
    scanned = 0
    left_out = set()

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [m for m in dirnames if m not in IGNORE_DIRS]
        rel_dir = os.path.relpath(dirpath, root).replace(os.sep, "/")
        for m in list(dirnames):
            rel = (m if rel_dir == "." else f"{rel_dir}/{m}") + "/"
            if _private(rel, excluded):
                dirnames.remove(m)
                left_out.add(rel)
        for name in filenames:
            rel = name if rel_dir == "." else f"{rel_dir}/{name}"
            if _private(rel, excluded):
                left_out.add(rel)
                continue
            if name in IGNORE_FILES:
                continue
            if os.path.splitext(name)[1].lower() not in TEXT_EXT:
                continue
            file_path = os.path.join(dirpath, name)
            try:
                with open(file_path, encoding="utf-8") as f:
                    lines = f.readlines()
            except (OSError, UnicodeDecodeError):
                continue
            scanned += 1
            for lineno, line in enumerate(lines, 1):
                if is_exempt(line):
                    continue
                for pat, reason in patterns:
                    if re.search(pat, line):
                        rel = os.path.relpath(file_path, root)
                        findings.append((rel, lineno, reason, line.strip()[:FRAGMENT_WIDTH]))
                        break

    print(f"leak_check — {scanned} text file{'' if scanned == 1 else 's'} scanned")
    if left_out:
        print(f"left out: {', '.join(sorted(left_out))} (private: the public export excludes them)")
    print(f"patterns: {len(PATTERNS)} structural, {note}\n")
    if not findings:
        print("clean: no confidential or third-party content found.")
        return 0

    for rel, lineno, reason, fragment in findings:
        print(f"  {rel}:{lineno}  [{reason}]")
        print(f"      {fragment}")
    print(f"\n{len(findings)} finding(s). Remove them, or — if a hit does belong"
          f"\nhere — add it to EXEMPTIONS with its reason.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
