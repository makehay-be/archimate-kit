#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_spec_citations.py — every path, script and flag a spec cites still exists.

Why this exists: test_spec_coverage.py goes from the code to the specs (every
public name in the code appears in a spec). This test goes the other way: it
takes what the specs cite and looks for it in the repo. A file or a flag that
gets renamed leaves its old name behind in the specs, and nothing else notices.

What it reads: every backtick span (also a double-backtick one) in
openspec/specs/*/spec.md and in the delta specs of the open changes
(openspec/changes/*/specs/, not archive/), each file with its own line numbers.
An open change takes precedence: in the main spec, a requirement that an open
delta lists under MODIFIED, REMOVED or RENAMED is blanked (its lines stay, so
the line numbers hold), and so are the REMOVED sections of the deltas. A
change that renames a file can so be green before it is archived.

What it checks:
- a path: a span with a `/`, or one ending in .py, .sh, .md, .json, .yml,
  .yaml or .jsonl. It must be a tracked file or directory (`git ls-files`, and
  still on disk) under one of ROOTS; that holds for a bare name too, so a bare
  `SKILL.md` is the skill's, not any file of that name. `$SKILLDIR/`,
  `$CLAUDE_PLUGIN_ROOT/`, `./` and `../` in front are dropped;
- a command: a span whose first word (after `python3`, `bash` and the like)
  is a script, like `archimate-view.py spec.json --chain`, or a file, like
  `notation.md §5.1`. Only that first word is checked as a path (also when a
  later word is a placeholder), plus every flag in the span; the other
  arguments are not checked;
- a flag: every `--flag` (also `--flag=value`) in any span, a placeholder or a
  quoted output line included. It must be a flag the code knows: MODES and
  OPTIONS of cli.py (read the way test_spec_coverage.py reads them), the 0.x
  flags in data/migrate-0x.json, the flag strings of benchmarks/harness.py,
  benchmarks/bench.py and tools/*.py, the flags in install.sh, and EXTERNAL
  (flags of other programs the specs quote). The flags of harness.py, bench.py
  and tools/ form one shared pool, not one set per command: `--no-png` stays
  known through harness.py even if cli.py drops it, and a flag cited with the
  wrong command passes;
- an old name: a 0.x flag or script name (the `flag` and `script` rows of
  data/migrate-0x.json, which 1.0 does not answer to) counts as stale unless its line marks
  it as old (`formerly`, `→`, `deprecated`, `alias`) or is a scenario step
  (GIVEN, WHEN, THEN, AND): a requirement must use the current name.

What it skips, each counted on the last line:
- a span whose first word has a placeholder (`<…>`, `…`, `*`, `{`), a URL, a
  JSON fragment, a span with spaces that is not a command, an extension on its
  own (`.json`);
- a location outside the repo: a span that starts with `~`, `/` or `$`, or
  with one of the USER_SIDE prefixes (the house rules, the install targets)
  and not tracked here;
- a fixture: a name inside a scenario that this repo has never tracked
  (`git log HEAD`), in a directory the repo does not have. A name the repo
  *did* track once is not a fixture but a stale citation, so a rename cannot
  hide behind the scenario it is quoted in; nor is a name in a tracked
  directory (`references/procedur.md`), so a typo there goes red. A limit: a
  typo in a bare name in a scenario (`procedur.md`) still passes as a fixture;
- an ALLOWED span: a former name, a deliberate typo, a name that only exists
  at an old ref. The key is the whole span, so the same name in another span
  is still checked. Each has its reason, and an entry that is no longer
  needed fails, as in test_spec_coverage.py.

The history check needs a full clone; on a shallow clone the test fails with
a message instead of passing quietly (CI checks out with `fetch-depth: 0`).

The self-tests run the check on a synthetic spec, a synthetic open change and
mutated repo state (a renamed file, a renamed flag, a renamed script), in
memory. They run also when the specs have stale citations.

    python3 tests/test_spec_citations.py

Exit 0 = every citation exists and every self-test passes; 1 = otherwise.
Each stale citation gets one line, `<spec>:<line>: <span> — <kind> not found`
or `… — <kind> is an old name`, followed by ` (<item>)` when the span holds
more than the item.
"""
import ast
import glob
import os
import re
import subprocess
import sys
import tempfile
import traceback

from paths import REPO, SCRIPTS  # noqa: E402
import test_spec_coverage as spec_coverage  # noqa: E402

# The directories a path in a spec can be relative to: the repo root, the
# plugin, the skill, its references and examples, its scripts, the package and
# its data, and the folders of the maintainer scripts (a spec names
# `leak_check.py` or `harness.py` bare).
ROOTS = ("", "plugins/archimate-kit/", "plugins/archimate-kit/skills/view/",
         "plugins/archimate-kit/skills/view/references/",
         "plugins/archimate-kit/skills/view/references/examples/",
         "plugins/archimate-kit/skills/view/scripts/",
         "plugins/archimate-kit/skills/view/scripts/archimate_kit/",
         "plugins/archimate-kit/skills/view/scripts/archimate_kit/data/",
         "benchmarks/", "tests/", "tools/")

PATH_SUFFIXES = (".py", ".sh", ".md", ".json", ".yml", ".yaml", ".jsonl")

# Locations in the user's project or home folder, not in this repo: the house
# rules, the install targets of install.sh, the folders the skill looks in.
# A tracked path under one of them (the repo's own .claude/skills/) is still
# checked.
USER_SIDE = {
    ".archimate-kit/": "the house rules in the user's project",
    ".archimate-svg/": "the old house rules in the user's project",
    ".github/skills/": "the install target of `install.sh <path>` in the user's project",
    ".claude/skills/": "a project copy of the skill in the user's project",
    ".agents/skills/": "a project copy of the skill in the user's project",
    ".claude/plugins/": "Claude Code's plugin folder in the user's home",
    ".obsidian/": "the marker folder of an Obsidian vault the user embeds in",
}

# Flags of other programs that the specs quote, with the program.
EXTERNAL = {
    "--max-turns": "claude CLI: a flag the harness leaves out on purpose",
    "--bare": "claude CLI: a flag the harness leaves out on purpose",
    "--no-session-persistence": "claude CLI: a flag the harness leaves out on purpose",
    "--amend": "git: the fix dco_check.py prints for the last commit (git commit --amend -s)",
    "--signoff": "git: the fix dco_check.py prints for every commit (git rebase --signoff)",
}

# Spans whose citations need not exist, each with its reason. A key is the
# whole span as the spec writes it (so the same name in another span is still
# checked), or (capability, span) to allow it in one capability only.
ALLOWED = {
    # former names, quoted as such ("formerly …", "one of the old names …")
    "metingen/harnas.py": "former name of benchmarks/harness.py",
    "metingen/meting.py --kaaltoets": "former name of benchmarks/bench.py --bare-check",
    "archimate-svg-keten.py": "an old script name, quoted as one the harness recognizes at old refs",
    "bestelproces.json": "former name of order-process.json, the example of a spec's earlier name",
    # files at an old ref that the harness measures (archimate-svg--v0.8.0, layout up to 0.17.0)
    ("agent-measurement", "references/modelleerregels.md"): "a file at the old ref the scenario measures",
    ("agent-measurement", "references/notatiebibliotheek.svg"): "a file at the old ref the scenario measures",
    ("agent-measurement", "references/notatie.md"): "a file at the old ref the scenario measures (renamed before 1.0)",
    ("agent-measurement", "references/view-soorten.md"): "a file at the old ref the scenario measures (renamed before 1.0)",
    ("agent-measurement", "skills/archimate-svg/SKILL.md"): "the skill in the layout up to 0.17.0",
    ("agent-measurement", "skills/archimate-svg/references/procedure.md"): "the skill in the layout up to 0.17.0",
    # fixed example names outside the repo, quoted in requirement text
    "source.json": "the source spec in the harness's work directory",
    "source.md": "the source text in the harness's work directory",
    "target.json": "the spec the agent writes in the harness's work directory; also an example spec name",
    "target.md": "the target document of the harness and of the embedding examples",
    "settings.local.json": "a file name the leak check skips wherever it is; never committed",
    ("agent-measurement", "benchmarks/harness-runs.jsonl"):
        "the run log, which `run --execute` starts; the public tree does not hold one",
    ("repo-guards", "benchmarks/register.md"): "a path the public export leaves out, named as such",
    ("repo-guards", "benchmarks/harness-runs.jsonl"): "a path the public export leaves out, named as such",
    ("repo-guards", "openspec/changes/archive/"): "a path the public export leaves out, named as such",
    "n/a": "not a path: what the harness reports for a step that a ref does not have",
    # fixtures in a directory the repo does have
    ("repo-guards", "benchmarks/old.svg"): "a diagram the bare-check scenario commits and deletes",
    ("repo-guards", "benchmarks/staged.svg"): "a diagram the bare-check scenario stages",
    ("repo-guards", "benchmarks/clean.svg"): "a diagram the bare-check scenario never stages",
    ("repo-guards", "benchmarks/hist.json"): "a spec the bare-check scenario commits with a layout field",
    ("repo-guards", ".claude/o.md"): "a file the leak-check scenario puts in a hidden folder",
    ("skill-procedure", "docs/architecture/"): "the user's working folder in the artifact example",
    ("skill-procedure", "docs/architecture.json"): "an artifact the agent writes in the example",
    ("skill-procedure", "docs/architecture.svg"): "an artifact the agent writes in the example",
    ("agent-measurement", "references/new.md"): "an extra file the scenario adds to a ref",
    ("agent-measurement", "aliases.json"): "the table of old names at refs before 1.0, which the harness "
                                           "reads to pick a ref's dialect",
    ("agent-measurement", "archimate-svg.py"): "an old script name the harness recognizes in a call at old refs",
    ("agent-measurement", "archimate-svg-controle.py"): "an old script name the harness recognizes in a call at old refs",
    ("agent-measurement", "archimate-nesting-toets.py"): "an old script name the harness recognizes in a call at old refs",
    ("agent-measurement", "archimate-svg-archi-native.py"):
        "an old script name the harness recognizes in a call at old refs",
    ("agent-measurement", "archimate-spec-naar-drawio.py"):
        "an old script name the harness recognizes in a call at old refs",
    ("agent-measurement", "omgevingstest.py"): "an old script name the harness recognizes in a call at old refs",
    ("agent-measurement", "omgevingstest.sh"): "an old script name the harness recognizes in a call at old refs",
    # rule ids: a slash, but not a path
    "nesting/no-line-when-nested": "the id of a notation rule, not a path",
    "nesting/needs-allowed-relation": "the id of a notation rule, not a path",
    "label/no-type-suffix": "the id of a notation rule, not a path",
    # old names in requirement text that describe the old interface itself
    ("agent-measurement", "--plaat"): "the fast-path flag at refs before 1.0",
    # flags that do not exist on purpose
    "python3 archimate-view.py spec.json --plat": "a deliberate typo in a command-line-error scenario",
    "unknown flag --plat. Did you mean --plantuml?": "the error message for that typo",
    "--flag": "a placeholder for any flag",
}

_SCENARIO = re.compile(r"^#### Scenario:")
_HEADING = re.compile(r"^#{1,4} ")
_STEP = re.compile(r"^\s*- \*\*(?:GIVEN|WHEN|THEN|AND)\*\*")
_OLD_MARK = re.compile(r"formerly|→|deprecated|alias", re.I)
_TICKS = re.compile(r"`+")
_CLOSE = {}                     # run length → the pattern of the closing run
_FLAG = re.compile(r"(?<![\w-])--[A-Za-z][A-Za-z0-9-]*")
_FLAG_STRING = re.compile(r"(--[A-Za-z][A-Za-z0-9-]*)(?:=.*)?", re.S)
_PLACEHOLDER = re.compile(r"<[^<>]*>|…|\*|\{")
_URL = re.compile(r"://|^(?:www\.)?[\w-]+(?:\.[\w-]+)*\.(?:com|org|io|be|ai|net|dev)(?:/|$)")
_PATHLIKE = re.compile(r"[A-Za-z0-9_.@+-]+(?:/[A-Za-z0-9_.@+-]*)*")
_ROOT_VAR = re.compile(r'^"?\$?\{?(?:SKILLDIR|CLAUDE_PLUGIN_ROOT)\}?"?/')
_SUFFIX = re.compile(r"(?:#.*|:\d+(?:-\d+)?)$")
_ASSIGNMENT = re.compile(r"[A-Z_][A-Z0-9_]*=\S*")
_EXTENSION = re.compile(r"\.[A-Za-z]+")
_INTERPRETERS = {"python3", "python", "bash", "sh", "env", "npx", "uv", "run"}
_SECTION = re.compile(r"^## (ADDED|MODIFIED|REMOVED|RENAMED) Requirements\s*$")
_FROM = re.compile(r"^\s*-\s*FROM:\s*`?### Requirement:\s*(.+?)`?\s*$", re.M)


# ---- the specs ------------------------------------------------------------------
def spec_files(root=REPO):
    """The main specs and the delta specs of every open change, as paths
    relative to `root`."""
    main = glob.glob(os.path.join(root, "openspec", "specs", "*", "spec.md"))
    deltas = [p for p in glob.glob(os.path.join(root, "openspec", "changes", "*", "specs", "*", "spec.md"))
              if os.sep + "archive" + os.sep not in p]
    return [os.path.relpath(p, root) for p in sorted(main) + sorted(deltas)]


def _capability(rel):
    return os.path.basename(os.path.dirname(rel))


def _is_delta(rel):
    return rel.replace(os.sep, "/").startswith("openspec/changes/")


def _blank(lines, start, stop):
    for i in range(start, stop):
        lines[i] = ""


def _section_end(lines, start):
    """The index of the next `## ` or `### ` heading after `start`."""
    for i in range(start + 1, len(lines)):
        if lines[i].startswith(("## ", "### ")):
            return i
    return len(lines)


def apply_open_changes(docs):
    """The docs with what the open changes replace blanked, line numbers kept:
    in a main spec, every requirement an open delta of its capability lists
    under MODIFIED, REMOVED or RENAMED; in a delta, its REMOVED section."""
    replaced = {}
    for rel, text in docs:
        if not _is_delta(rel):
            continue
        sections = spec_coverage._sections(text)
        titles = replaced.setdefault(_capability(rel), set())
        for kind in ("MODIFIED", "REMOVED"):
            titles.update(spec_coverage._blocks(sections.get(kind, "")))
        titles.update(t.strip() for t in _FROM.findall(sections.get("RENAMED", "")))
    out = []
    for rel, text in docs:
        lines = text.split("\n")
        if _is_delta(rel):
            for i, line in enumerate(lines):
                m = _SECTION.match(line)
                if m and m.group(1) == "REMOVED":
                    end = next((j for j in range(i + 1, len(lines)) if lines[j].startswith("## ")), len(lines))
                    _blank(lines, i, end)
        else:
            titles = replaced.get(_capability(rel), set())
            for i, line in enumerate(lines):
                if line.startswith("### Requirement: ") and line[len("### Requirement: "):].strip() in titles:
                    _blank(lines, i, _section_end(lines, i))
        out.append((rel, "\n".join(lines)))
    return out


def read_docs(root=REPO):
    out = []
    for rel in spec_files(root):
        with open(os.path.join(root, rel), encoding="utf-8") as f:
            out.append((rel, f.read()))
    return apply_open_changes(out)


def spans(text):
    """`(line number, span, in_scenario, line)` for every code span: a run of
    N backticks up to the next run of exactly N, on one line, as in CommonMark."""
    in_scenario = False
    for n, line in enumerate(text.split("\n"), 1):
        if _SCENARIO.match(line):
            in_scenario = True
        elif _HEADING.match(line):
            in_scenario = False
        i = 0
        while True:
            m = _TICKS.search(line, i)
            if not m:
                break
            ticks = m.group(0)
            if ticks not in _CLOSE:
                _CLOSE[ticks] = re.compile(r"(?<!`)" + ticks + r"(?!`)")
            close = _CLOSE[ticks].search(line, m.end())
            if not close:
                i = m.end()
                continue
            s = line[m.end():close.start()]
            if len(s) > 2 and s[0] == " " and s[-1] == " ":
                s = s[1:-1]
            yield n, s, in_scenario, line
            i = close.end()


# ---- the repo ---------------------------------------------------------------------
def _git(*args):
    r = subprocess.run(["git", "-c", "core.quotepath=off", "-C", REPO, *args],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"test_spec_citations.py: git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def _with_dirs(paths):
    out = set(paths)
    for p in paths:
        while "/" in p:
            p = p.rsplit("/", 1)[0]
            out.add(p)
    return out


def tracked():
    """Every tracked file that is still on disk, and every directory above one."""
    files = [p for p in _git("ls-files").splitlines() if os.path.lexists(os.path.join(REPO, p))]
    return _with_dirs(files)


def ever_tracked():
    """Every path HEAD's history has ever tracked, with its directories."""
    if _git("rev-parse", "--is-shallow-repository").strip() == "true":
        raise SystemExit("test_spec_citations.py: this is a shallow clone, so the history is "
                         "incomplete and a stale name could pass as a fixture; "
                         "run `git fetch --unshallow` first")
    return _with_dirs([p for p in _git("log", "HEAD", "--no-renames", "--name-only", "--format=")
                       .splitlines() if p])


# ---- the flags and old names ----------------------------------------------------
def _flag_strings(path):
    """The string constants in a Python file that are a flag (`--x`, `--x=…`)."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            m = _FLAG_STRING.fullmatch(node.value)
            if m:
                out.add(m.group(1))
    return out


def old_names():
    """`(old flags, old script names)` from data/migrate-0x.json."""
    rows = spec_coverage.old_names(spec_coverage.read_data("migrate-0x.json"))
    return ({old for kind, old in rows if kind == "flag"},
            {old for kind, old in rows if kind == "script"})


def known_flags():
    """`{flag: source}` for every flag the code knows. MODES and OPTIONS come
    first, so a flag is attributed to the CLI when it has one."""
    out = {}
    modes, options = spec_coverage.flags(spec_coverage.read_sources())
    for flag in modes + options:
        out.setdefault(flag, "cli.py MODES/OPTIONS")
    for flag in sorted(old_names()[0]):
        out.setdefault(flag, "data/migrate-0x.json")
    pool = [os.path.join(REPO, "benchmarks", "harness.py"), os.path.join(REPO, "benchmarks", "bench.py")]
    pool += sorted(glob.glob(os.path.join(REPO, "tools", "*.py")))
    for path in pool:
        for flag in sorted(_flag_strings(path)):
            out.setdefault(flag, os.path.relpath(path, REPO))
    with open(os.path.join(REPO, "install.sh"), encoding="utf-8") as f:
        for flag in _FLAG.findall(f.read()):
            out.setdefault(flag, "install.sh")
    for flag in EXTERNAL:
        out.setdefault(flag, "EXTERNAL")
    return out


# ---- the check ------------------------------------------------------------------
class Repo:
    """What the check compares against: the tracked paths now, the paths ever
    tracked, the known flags, and the old flags and script names."""

    def __init__(self, now, ever, flags, old_flags=(), old_scripts=()):
        self.now, self.ever, self.flags = set(now), set(ever), set(flags)
        self.old_flags, self.old_scripts = set(old_flags), set(old_scripts)

    def has(self, item, ever=False):
        paths = self.ever if ever else self.now
        return any(root + item in paths for root in ROOTS)


def _allowed(cap, span, allowed, used):
    for key in ((cap, span), span):
        if key in allowed:
            used.add(key)
            return True
    return False


def _clean_path(token):
    """The path in a token: without quotes, a trailing `:`, `,` or `;`, an
    anchor or a line number, a leading `$SKILLDIR/`, `./` or `../`, and a
    trailing `/`."""
    token = _ROOT_VAR.sub("", token.strip("'\"").rstrip(":,;"))
    token = _SUFFIX.sub("", token)
    while token.startswith(("./", "../")):
        token = token.split("/", 1)[1]
    return token if token == "/" else token.rstrip("/")


def _is_path(token):
    return "/" in token or token.endswith(PATH_SUFFIXES)


def check(docs, repo, allowed=None):
    """Check every span of `docs` (`[(relpath, text)]`) against `repo`.
    Returns `(stale, counts, used)`: stale as `(relpath, line, span, item,
    kind, problem)`, counts as `{kind: n}` for what was checked and what was
    skipped, and the ALLOWED keys that were needed."""
    allowed = ALLOWED if allowed is None else allowed
    stale, counts, used = [], {}, set()

    def count(kind):
        counts[kind] = counts.get(kind, 0) + 1

    for rel, text in docs:
        cap = _capability(rel)

        def path(n, span, item, kind, in_scenario, line):
            item = _clean_path(item)
            if item in ("", "/") or item.startswith(("~", "/", "$")):
                return count("skipped: outside the repo")
            if _EXTENSION.fullmatch(item):
                return count("skipped: extension")
            if not _PATHLIKE.fullmatch(item):
                return count("skipped: not a path")
            if not repo.has(item) and any(item.startswith(p) or item + "/" == p for p in USER_SIDE):
                return count("skipped: user side")
            count(kind)
            if _allowed(cap, span.strip(), allowed, used):
                return
            if repo.has(item):
                if item.rsplit("/", 1)[-1] in repo.old_scripts and not (
                        _OLD_MARK.search(line) or _STEP.match(line)):
                    stale.append((rel, n, span, item, kind, "is an old name"))
                return
            parent = item.rsplit("/", 1)[0] if "/" in item else None
            if in_scenario and not repo.has(item, ever=True) and not (parent and repo.has(parent)):
                return count("skipped: fixture")
            stale.append((rel, n, span, item, kind, "not found"))

        for n, span, in_scenario, line in spans(text):
            s = span.strip()
            for flag in _FLAG.findall(s):
                count("flag")
                if flag not in repo.flags:
                    if not _allowed(cap, s, allowed, used):
                        stale.append((rel, n, span, flag, "flag", "not found"))
                elif flag in repo.old_flags and not (_OLD_MARK.search(line) or _STEP.match(line)):
                    if not _allowed(cap, s, allowed, used):
                        stale.append((rel, n, span, flag, "flag", "is an old name"))
            if _URL.search(s):
                count("skipped: URL")
                continue
            if s.startswith("![") or s.startswith("[") and "](" in s:
                count("skipped: not a path")
                continue
            if s[:1] in ('"', "[", "{"):
                count("skipped: JSON")
                continue
            words = s.split()
            if not words or (len(words) == 1 and s.startswith("-")):
                continue
            if len(words) > 1:
                while words and (words[0] in _INTERPRETERS or _ASSIGNMENT.fullmatch(words[0])):
                    words = words[1:]
            first = words[0] if words else ""
            if _PLACEHOLDER.search(first):
                count("skipped: placeholder")
                continue
            cleaned = _clean_path(first)
            if len(s.split()) == 1:
                if _is_path(first):
                    path(n, span, first, "path" if "/" in cleaned else "file name", in_scenario, line)
                continue
            # A command starts with a script, a citation with a file name; a
            # first word with only a `/` (a rule id, a fraction) is prose.
            if first.startswith("-") or not cleaned.endswith(PATH_SUFFIXES):
                count("skipped: prose")
                continue
            kind = "script" if cleaned.endswith((".py", ".sh")) else "path" if "/" in cleaned else "file name"
            path(n, span, first, kind, in_scenario, line)
    return stale, counts, used


def repo_state():
    flags, scripts = old_names()
    return Repo(tracked(), ever_tracked(), known_flags(), flags, scripts)


def report(stale):
    return "\n".join(f"{rel}:{n}: {span} — {kind} {problem}" + (f" ({item})" if item != span.strip() else "")
                     for rel, n, span, item, kind, problem in stale)


# ---- tests ------------------------------------------------------------------------
_STATE = {}


def _state():
    if not _STATE:
        _STATE["docs"] = read_docs()
        _STATE["repo"] = repo_state()
    return _STATE["docs"], _STATE["repo"]


def test_the_enumeration_finds_the_flags():
    """The flag set is not empty by accident: it holds what we know is there,
    and the CLI's flags come from MODES and OPTIONS only."""
    flags = known_flags()
    for flag, source in (("--chain", "cli.py MODES/OPTIONS"), ("--png-width", "cli.py MODES/OPTIONS"),
                         ("--write", "cli.py MODES/OPTIONS"),
                         ("--fast", "tools/regression.py"), ("--serial", "tools/regression.py"),
                         ("--uninstall", "install.sh"), ("--bare", "EXTERNAL")):
        assert flags.get(flag) == source, (flag, flags.get(flag), source)
    olds, scripts = old_names()
    assert olds and all(flags.get(old) == "data/migrate-0x.json" for old in olds), olds
    assert "--verwijder" not in flags, "install.sh has no 0.x flag since 1.0"
    assert "archimate-svg.py" in scripts, scripts
    for flag in ("--bare-check", "--json", "--ref", "--repeats", "--setting-sources", "--help"):
        assert flag in flags, (flag, sorted(flags))
    assert not any(source.endswith(("cli.py", "archimate-view.py")) and source != "cli.py MODES/OPTIONS"
                   for source in flags.values()), flags


def test_every_citation_exists():
    docs, repo = _state()
    stale, counts, _ = check(docs, repo)
    assert not stale, "stale citations:\n" + report(stale)
    assert counts.get("path", 0) > 50 and counts.get("flag", 0) > 500 and counts.get("script", 0) > 50, counts


def test_allowed_entries_are_still_needed():
    """An ALLOWED or EXTERNAL entry that no spec needs any more is dead weight,
    and so is an EXTERNAL flag the code now knows itself."""
    docs, repo = _state()
    _, _, used = check(docs, repo)
    unused = set(ALLOWED) - used
    assert not unused, f"ALLOWED holds entries that are no longer needed: {sorted(unused, key=str)}"
    assert all(reason.strip() for reason in list(ALLOWED.values()) + list(EXTERNAL.values()))
    cited = {flag for _, text in docs for _, span, _, _ in spans(text) for flag in _FLAG.findall(span)}
    assert set(EXTERNAL) <= cited, f"EXTERNAL holds flags no spec cites: {sorted(set(EXTERNAL) - cited)}"
    flags = known_flags()
    from_code = sorted(f for f in EXTERNAL if flags[f] != "EXTERNAL")
    assert not from_code, f"EXTERNAL holds flags the code now knows: {from_code}"


SYNTHETIC = """# x

## Requirements

### Requirement: A
The script SHALL read `references/gone.md` and accept `--frobnicate`.
It SHALL also take `python3 archimate-view.py <spec>.json --chain` and `metingen/harnas.py`.
The allowed span does not cover `python3 metingen/harnas.py run`.
It SHALL run `python3 tools/gone.py <root>` and `<path>/x.py`, and see `$SKILLDIR/scripts/archimate-view.py`.

#### Scenario: B
- **WHEN** `input.json` exists and `old/diagram.json` was once in the repo
- **THEN** `archimate-view.py input.json --chain` exits 0, and `references/procedur.md` is read
"""


def test_a_synthetic_spec():
    """A stale path and a stale flag are found; a placeholder, an allowlisted
    span and a fixture are skipped; the allowlisted name in another span, a
    script before a placeholder, a once-tracked name in a scenario and a typo
    in a tracked directory are stale."""
    repo = Repo(_with_dirs(["plugins/archimate-kit/skills/view/scripts/archimate-view.py",
                            "plugins/archimate-kit/skills/view/references/procedure.md"]),
                _with_dirs(["old/diagram.json"]), {"--chain"})
    stale, counts, used = check([("openspec/specs/x/spec.md", SYNTHETIC)], repo,
                                allowed={"metingen/harnas.py": "former name"})
    found = [(n, item, kind) for _, n, _, item, kind, _ in stale]
    assert found == [(6, "references/gone.md", "path"), (6, "--frobnicate", "flag"),
                     (8, "metingen/harnas.py", "script"), (9, "tools/gone.py", "script"),
                     (12, "old/diagram.json", "path"), (13, "references/procedur.md", "path")], found
    assert counts["skipped: placeholder"] == 1 and counts["skipped: fixture"] == 1, counts
    assert used == {"metingen/harnas.py"}, used
    lines = report(stale).splitlines()
    assert lines[0] == "openspec/specs/x/spec.md:6: references/gone.md — path not found", lines[0]
    assert lines[3] == ("openspec/specs/x/spec.md:9: python3 tools/gone.py <root> — script not found "
                        "(tools/gone.py)"), lines[3]


OLD_NAMES = """### Requirement: A
It SHALL take `--archi --keten` and run `python3 archimate-svg.py x.json`.
The old flag `--keten` is an alias of `--chain`, and `archimate-svg.py` → `archimate-view.py`.

#### Scenario: B
- **WHEN** `python3 archimate-svg.py x.json --keten` runs
"""


def test_an_old_name_needs_a_mark():
    """An old flag or script name in requirement text is stale, unless its
    line marks it as old or it is a scenario step."""
    repo = Repo(_with_dirs(["plugins/archimate-kit/skills/view/scripts/archimate-view.py",
                            "plugins/archimate-kit/skills/view/scripts/archimate-svg.py"]),
                set(), {"--archi", "--chain", "--keten"}, {"--keten"}, {"archimate-svg.py"})
    stale, _, _ = check([("openspec/specs/x/spec.md", OLD_NAMES)], repo, allowed={})
    found = [(n, item, problem) for _, n, _, item, _, problem in stale]
    assert found == [(2, "--keten", "is an old name"), (2, "archimate-svg.py", "is an old name")], found
    assert report(stale).splitlines()[0] == \
        "openspec/specs/x/spec.md:2: --archi --keten — flag is an old name (--keten)"


def test_the_span_parser():
    got = [(n, s, sc) for n, s, sc, _ in spans(
        "`a` and ``b `c` d`` and ```` ```e ```` and `unclosed\n#### Scenario: s\n- `f`\n### Requirement: r\n`g`")]
    assert got == [(1, "a", False), (1, "b `c` d", False), (1, "```e", False), (3, "f", True),
                   (5, "g", False)], got


def test_paths_resolve_under_the_roots_only():
    """A bare name is looked up under ROOTS, not anywhere in the repo; the
    repo's own tracked `.claude/skills/` is checked, the user's is not."""
    repo = Repo(_with_dirs([".claude/skills/openspec-x/SKILL.md", "docs/x.py"]), set(), set())
    docs = [("openspec/specs/x/spec.md", "`SKILL.md` and `x.py` and `.claude/skills/openspec-x/SKILL.md` "
                                         "and `.claude/skills/archimate-view/` and `../../scripts/x.py`\n")]
    stale, counts, _ = check(docs, repo, allowed={})
    assert [item for _, _, _, item, _, _ in stale] == ["SKILL.md", "x.py", "scripts/x.py"], stale
    assert counts["skipped: user side"] == 1, counts


# (what changes, the citation that must then be stale)
def _renamed(repo, old, new):
    now = {p for p in repo.now if p != old and not p.startswith(old + "/")} | _with_dirs([new])
    return Repo(now, repo.ever | {old}, repo.flags, repo.old_flags, repo.old_scripts)


def test_a_rename_goes_red():
    """Renaming a cited file, a cited script or a cited flag turns the test red,
    also where the old name is quoted bare in a scenario or before a placeholder."""
    docs, repo = _state()

    def new_stale(changed):
        before = {(rel, n, item) for rel, n, _, item, _, _ in check(docs, repo)[0]}
        return {(_capability(rel), item, kind) for rel, n, _, item, kind, _ in check(docs, changed)[0]
                if (rel, n, item) not in before}

    procedure = "plugins/archimate-kit/skills/view/references/procedure.md"
    hits = new_stale(_renamed(repo, procedure, procedure.replace("procedure.md", "steps.md")))
    assert ("skill-procedure", "references/procedure.md", "path") in hits, hits
    assert ("skill-procedure", "procedure.md", "file name") in hits, hits
    hits = new_stale(_renamed(repo, "benchmarks/bench.py", "benchmarks/measure.py"))
    assert ("repo-guards", "benchmarks/bench.py", "script") in hits, hits
    hits = new_stale(_renamed(repo, "tools/leak_check.py", "tools/leak_scan.py"))
    assert ("repo-guards", "tools/leak_check.py", "script") in hits, hits
    hits = new_stale(Repo(repo.now, repo.ever, repo.flags - {"--pin-layout"}))
    assert ("geometry-check", "--pin-layout", "flag") in hits, hits


OPEN_MAIN = """# a

## Requirements

### Requirement: Kept
SHALL read `kept.md`.

### Requirement: Changed
SHALL read `old.md`.

### Requirement: Gone
SHALL read `gone.md`.

### Requirement: Renamed
SHALL read `renamed.md`.
"""

OPEN_DELTA = """## MODIFIED Requirements

### Requirement: Changed
SHALL read `new.md`.

## REMOVED Requirements

### Requirement: Gone
**Reason**: `gone.md` is gone.

## RENAMED Requirements

- FROM: `### Requirement: Renamed`
- TO: `### Requirement: Renamed again`
"""


def test_an_open_change_takes_precedence():
    """The requirements an open delta modifies, removes or renames are blanked
    in the main spec, line numbers kept, and so is the delta's REMOVED section;
    an archived change is not read at all."""
    docs = apply_open_changes([("openspec/specs/a/spec.md", OPEN_MAIN),
                               ("openspec/changes/c/specs/a/spec.md", OPEN_DELTA),
                               ("openspec/specs/b/spec.md", OPEN_MAIN)])
    cited = [(i, n, s) for i, (_, text) in enumerate(docs) for n, s, _, _ in spans(text) if s.endswith(".md")]
    assert cited == [(0, 6, "kept.md"), (1, 4, "new.md"),
                     (2, 6, "kept.md"), (2, 9, "old.md"), (2, 12, "gone.md"), (2, 15, "renamed.md")], cited
    assert len(docs[0][1].split("\n")) == len(OPEN_MAIN.split("\n"))
    with tempfile.TemporaryDirectory() as root:
        for rel in ("openspec/specs/a/spec.md", "openspec/changes/c/specs/a/spec.md",
                    "openspec/changes/archive/old/specs/a/spec.md"):
            os.makedirs(os.path.dirname(os.path.join(root, rel)))
            with open(os.path.join(root, rel), "w", encoding="utf-8") as f:
                f.write("`x`\n")
        assert spec_files(root) == ["openspec/specs/a/spec.md", "openspec/changes/c/specs/a/spec.md"], \
            spec_files(root)


def main():
    docs, repo = _state()
    stale, counts, _ = check(docs, repo)
    n_spans = sum(1 for _, text in docs for _ in spans(text))
    checked = {k: v for k, v in counts.items() if not k.startswith("skipped")}
    skipped = {k.split(": ", 1)[1]: v for k, v in counts.items() if k.startswith("skipped")}
    summary = (f"{n_spans} span(s) in {len(docs)} spec file(s), {sum(checked.values())} citation(s) "
               "checked (" + ", ".join(f"{k} {v}" for k, v in sorted(checked.items())) + "), skipped ("
               + ", ".join(f"{k} {v}" for k, v in sorted(skipped.items())) + ")")
    if stale:
        print(report(stale))
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    failed = []
    for t in tests:
        if t is test_every_citation_exists and stale:
            failed.append(t.__name__)
            print(f"FAIL  {t.__name__}: {len(stale)} stale citation(s), listed above")
            continue
        try:
            t()
            print(f"ok  {t.__name__}")
        except AssertionError:
            failed.append(t.__name__)
            print(f"FAIL  {t.__name__}\n" + traceback.format_exc().strip())
    if failed:
        print(f"FAIL  {len(failed)} of {len(tests)} test(s), {len(stale)} stale citation(s) — {summary}")
        return 1
    print(f"{len(tests)} test(s) passed — {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
