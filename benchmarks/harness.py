#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""harness.py — measure what an agent run on the archimate-kit skill consumes.

Why
---
`bench.py` measures the baseline of the bare auto-layout for free. Agent runs
timed by hand recorded only rounds and wall-clock time per run. There was no
token or usage measurement, and no threshold that says two runs are
comparable. This harness provides that yardstick: compare two
versions of the skill (a ref and another ref or the working tree), before and
after, on the same headless run, guarded by a hard quality gate, so that a run
with lower usage is not cheaper because it skipped a step.

It is maintenance tooling outside the skill route. The skill scripts stay
offline and stdlib-only; this script calls `git` and (only with
`run --execute`) `claude`.

Usage
-----
  python3 benchmarks/harness.py static [--ref <ref>]
      Free: bytes and estimated tokens of the reading material per phase, and
      the output per script call on the bench specs. Without --ref: the
      working tree.
  python3 benchmarks/harness.py run --ref <ref> --spec <benchspec> [options]
      Headless `claude -p` runs in two turns, in isolation. By default a dry
      run: only the command lines. Only with --execute does anything start,
      and that consumes the subscription's usage limit.
  python3 benchmarks/harness.py summary [--file <path>] [--since YYYYMMDD] [--run-prefix <prefix>]
      Markdown table from benchmarks/harness-runs.jsonl, with the filters on the
      date prefix of the run id (so that measurements from different periods
      do not merge into one row).

Exit codes (as in the rest of the repo): 0 = OK, 1 = a finding (a run that
fails: gate, budget cap, timeout), 2 = the check could not be run (usage or
environment error, including an error of the CLI itself, such as an expired
OAuth session: `is_error: true` in the result event; in that case the model
was not reached).

Requires only the Python standard library.
"""
import argparse
import datetime
import difflib
import hashlib
import io
import json
import os
import queue
import re
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import tarfile
import tempfile
import threading
import time

# ── Constants ─────────────────────────────────────────────────────────────
# Two versions, each with its own consequence.
#
# HARNESS_VERSION covers what the agent experiences: the argv (the flags), the prompts, the tool
# lists, the effort and the isolation. Whoever changes any of that bumps HARNESS_VERSION,
# (re-)pilots and measures both arms again: the version is part of the `config` hash, so that runs
# with a different harness never silently form one median. History (up to and including version 6,
# a change to the evaluation also bumped this version; since the split, EVALUATION_VERSION does
# that): version 3: the definition of a valid run changes, because denials that no allowlist can
# resolve (`unresolvable`) count separately. Version 4: a denial of a
# path outside the work directories also counts as `unresolvable`; the deny rules against other
# copies of the skill were removed from the flags; and a metrics log line without a `run` field
# belongs to the run of that metrics log. Version 5: a Bash call counts as a spec change only if
# at least one part can write the spec, so that `cd`, `S=…`, `cat`, `echo` and the skill scripts no longer count and criteria 4
# and 5 no longer fail structurally; the chain report of `archimate-svg.py --keten` (the one
# command for the whole check chain) also counts as a check call (criterion 5), which needs no
# new version; and `bron.json` in the work directory no longer carries top-level fields starting with
# `_` (`read_source`): a field such as `_herkomst` is a maintainer note with an instruction in it,
# and the agent read it as an instruction. Version 6: the init assert allows built-in plugins of
# `claude` itself (recognized by source `@builtin` or path `builtin`, never by name) and the run
# log record captures them (`builtin`, `builtin_changed`); `summary` groups on them. A built-in
# plugin that `--settings` cannot turn off (say `locked-plugin@builtin`) is allowed and
# recorded. The argv, the lists, the
# prompts and the gate are unchanged. Version 7 (the benches in English): the agent sees English throughout. Both prompts and the stub target
# document are English; the work directory holds `source.json` or `source.md` and `target.md`
# (formerly `bron.json`, `bron.md` and `doel.md`), under the prefixes `harness-work-` and
# `harness-plugin-` (formerly `harnas-werk-` and `harnas-plugin-`); the metrics log in the
# environment is `harness-raw-…/metrics.log` (formerly `harnas-ruw-…/meting.log`); and the
# benches are English,
# under new names (`bench-median`, `bench-floor`, `bench-crossing-dense`, `bench-label-dense`,
# `bench-text`). Runs under version 6 measured the Dutch benches; they keep their own `config`
# and their old spec names in the run log, so they never share a median with the English runs.
HARNESS_VERSION = "7"

# EVALUATION_VERSION covers how the stream is *evaluated*: the seven criteria, which of them decide
# whether a run passes (`RESULT_CRITERIA`, `run_passed`), the definition of a spec change
# (`is_spec_change`) and the recognition of check calls (`check_calls`), and which metrics log
# lines count as a round (`rounds_and_curve`), and how the cost of a run is read from the result
# events (`turn_costs`). A change to any of that does not change what the
# agent sees: it therefore needs no new pilot and no new runs, and the version is NOT part of the
# `config` hash. It is stored as its own field `evaluation` in every run log record, and
# `summary` groups on it, so that runs under a different evaluation never form one median (a
# record without the field, from before the split, shows `?`). Bump it with every change to the
# evaluation. Version 1 = the criteria of HARNESS_VERSION 6, plus: an `Edit` that only changes the
# note field `_layout` (NOTE_FIELDS, a scalar value) does not count as a spec change, a line
# continuation (backslash and newline) in a `Bash` call does not count as the start of a new part,
# and `rounds_and_curve` counts only the checks of the final spec, so that the doctor check of
# step 0 of the skill does not count.
# Version 2: if there is a second JSON next to the final spec in the work directory
# (`find_final_files`), the final spec is the spec named by the run's last `controle` line in the
# metrics log, if that name is exactly one of the candidates. An agent may leave behind a
# temporary file that it wants to clean up with `mv` or `rm`, which the harness deliberately does
# not allow; without this rule such a run fails on criteria 2 through 5 and 7 without the agent
# being able to do anything about it. The last check is what the agent
# itself treated as the final result; a second spec it never checked remains a failure (the final
# spec is then undetermined). The run log names what was left behind in `final_files.other`.
# Version 3: only the result decides whether a run passes. `passed` is true if criteria
# 1, 2, 3 and 7 (`RESULT_CRITERIA`: the skill invoked and the gate held, a valid final spec, a
# correct diagram, a target document with the embedding) are true, the run was not aborted and
# there is no denial of class `allowlist` (`run_passed`). Criteria 4, 5 and 6 (`PROCESS_CRITERIA`:
# the diagram viewed, the check after the last change, the closing block) are computed and still
# appear in `quality_gate`, but only as diagnostics: they no longer fail a run. Reason: at n = 3
# a pass rate says little, and the process criteria produced false failures (runs that failed on
# an artifact of the evaluation, not on the result). The criteria
# themselves, the final spec, the spec change and the rounds stay as under version 2.
# Version 4 (for the skill that moved its gate after the diagram): the gate may also come after the diagram. `gate_held` is true if the target
# document (then `doel.md`) is unchanged after turn 1 and there is either an `.svg` (diagram
# first, the skill's default since that change) or two tables in the final text without an `.svg`
# (model first, the default of older refs). This way each ref is measured under its own default
# gate.
# Version 5 (for the skill with a fast path and a short wrap-up): a diagram that is green on the first `--plaat` need not be viewed and gets a
# two-line wrap-up.
# Criterion 4 is therefore also true if the only `--plaat` ended with `UITKOMST    exit 0` (fast
# path); criterion 6 also accepts `Bestanden:` plus `Doorlooptijd:`. Both remain diagnostics; the
# pass criterion (only the result) is unchanged. In newer refs the report lines, the closing block
# and the metrics log are English (`RESULT      exit 0`, `Files:`, `"kind": "check-geometry"`);
# the parsers accept both forms (the Dutch ones are those of an older ref), so either ref is
# measured the same way.
# Version 6: the cost of a run counts every turn once. Under `claude`
# 2.1.337 a resumed turn reports the session total in `total_cost_usd`, and summing the turns counted
# turn 1 twice; a turn's `usd` is now its own cost (from `model_usage_since_last_result`, else
# inferred), the run's `usd` the sum of those, and `cost_basis`
# says how it was read (`turn_costs`). Reading the cost from the result events is part of the
# evaluation, not of what the agent sees, so HARNESS_VERSION stays 7 and the pilot stays valid; the
# new version keeps the runs with the overstated cost (evaluation 5) out of a median with new runs.
EVALUATION_VERSION = "6"

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
# The run log: one JSON line per run, appended and never rewritten. Records written before the
# run log keys were renamed to English carry Dutch names; `read_runlog` reads them under the English ones (`OLD_RUNLOG_KEYS`).
RUNLOG = os.path.join(HERE, "harness-runs.jsonl")

# Timeouts of the harness's own calls, in seconds. None of them bounds the agent (that is
# `--timeout`); each only keeps a hung helper from stalling the harness. Chosen by eye, not measured.
GIT_TIMEOUT = 120           # one git call
BARE_CHECK_TIMEOUT = 120    # `bench.py --bare-check` on the bench spec
SCRIPT_TIMEOUT = 300        # one skill-script call (`static`, the quality gate)
VERSION_TIMEOUT = 60        # `claude --version`
KILL_WAIT = 2               # after SIGTERM and after SIGKILL of the process group
FINAL_WAIT = 5              # the last wait for the process group to end
READER_WAIT = 2             # the reader thread after the process ended

WORKTREE = "worktree"
# Two layouts. Since archimate-kit the plugin lives in a subdirectory that the marketplace points
# to; up to 0.17.0, `.claude-plugin` and `skills` in the repo root were the plugin itself.
# The harness measures both, so that refs from before and after the move stay comparable:
# `extract_plugin` flattens the plugin into the plugin directory in both cases.
PLUGIN_SUBDIR = "plugins/archimate-kit"
OLD_PLUGIN_PATHS = (".claude-plugin", "skills")
PLUGIN_PATHS = (PLUGIN_SUBDIR, *OLD_PLUGIN_PATHS)   # everything that can be (part of) the plugin
OLD_SKILL = "archimate-svg"                         # plugin and skill name up to 0.17.0
NEW_SKILL = "archimate-kit:view"                  # plugin archimate-kit, skill view
PLUGIN_NAMES = ("archimate-svg", "archimate-kit")
# Directory names of a copy of the skill outside the plugin (install.sh, Copilot): up to 0.17.0
# `archimate-svg`, after that `archimate-view`.
SKILL_DIR_NAMES = ("archimate-svg", "archimate-view")
SKILL_INVOCATIONS = ("archimate-svg", "archimate-svg:archimate-svg",
                   "view", "archimate-kit:view", "archimate-view")
REFERENCES_REL = "references"

# The phases follow the skill's reading order. `other` catches
# every other references/*.md, so that a reworked reading plan with new files
# is counted.
PHASES = (
    ("start", ("SKILL.md",)),
    ("procedure", ("references/procedure.md",)),
    # The old Dutch names stay, so that runs of an older ref are still counted.
    ("model", ("references/notation.md", "references/notation-rules.md",
               "references/view-types.md", "references/notatie.md",
               "references/modelleerregels.md", "references/view-soorten.md")),
)
PHASE_OTHER = "other"
PHASE_REFERENCE = "by reference"

# The script behind `archimate-svg.py --keten`, the one command for the check chain. A ref
# without that file does not know the flag and silently falls back to generating (SVG on stdout,
# exit 0).
# In newer refs the chain lives in the package (`CHAIN_MODULE`); a ref with either file knows
# `--keten`.
CHAIN_SCRIPT = "archimate-svg-keten.py"
CHAIN_MODULE = os.path.join("archimate_kit", "chain.py")
# The script calls of `static`: the five separate calls in the order of the check chain, and
# the single call of the chain (`--keten`), only if the ref has the chain: otherwise the row
# is `NOT_APPLICABLE`. (name, script, arguments); `target.json` and `target.svg` are fixed names
# because the output of the generator and the check contains the file name. The chain runs with
# `--geen-png`: the PNG line carries a path and dimensions that differ per rasterizer and machine,
# and `static` is deterministic.
STEPS = (
    ("validate", "archimate-svg.py", ("target.json", "--check")),
    ("generate", "archimate-svg.py", ("target.json", "target.svg")),
    ("geometry", "archimate-svg-controle.py", ("target.json",)),
    ("nesting", "archimate-nesting-toets.py", ("target.json",)),
    ("measure", "archimate-svg.py", ("target.json", "--meet")),
    ("chain", "archimate-svg.py", ("target.json", "target.svg", "--keten", "--geen-png")),
)
STEP_REQUIRES = {"chain": (CHAIN_SCRIPT, CHAIN_MODULE)}
# Newer refs have one entry, `archimate-view.py`, with the checks as modes. A ref with
# that file gets these steps (same names, same order, so the rows stay comparable); an older
# ref gets `STEPS`. The old script names still work there, but print a DEPRECATED line.
VIEW_SCRIPT = "archimate-view.py"
STEPS_VIEW_DUTCH_FLAGS = (
    ("validate", VIEW_SCRIPT, ("target.json", "--check")),
    ("generate", VIEW_SCRIPT, ("target.json", "target.svg")),
    ("geometry", VIEW_SCRIPT, ("target.json", "--check-geometry")),
    ("nesting", VIEW_SCRIPT, ("target.json", "--check-nesting")),
    ("measure", VIEW_SCRIPT, ("target.json", "--meet")),
    ("chain", VIEW_SCRIPT, ("target.json", "target.svg", "--keten", "--geen-png")),
)
# In a ref after the flags were renamed to English (`--validate`, `--measure`, `--chain`,
# `--no-png`), the old Dutch ones still worked until 1.0, with a DEPRECATED line. A ref knows the English flags when
# its alias table has flag rows (`FLAG_ALIASES_FILE`), or when it has the table of --migrate
# instead (`MIGRATE_TABLE_FILE`, since 1.0, which reads no old flag at all).
STEPS_VIEW = (
    ("validate", VIEW_SCRIPT, ("target.json", "--validate")),
    ("generate", VIEW_SCRIPT, ("target.json", "target.svg")),
    ("geometry", VIEW_SCRIPT, ("target.json", "--check-geometry")),
    ("nesting", VIEW_SCRIPT, ("target.json", "--check-nesting")),
    ("measure", VIEW_SCRIPT, ("target.json", "--measure")),
    ("chain", VIEW_SCRIPT, ("target.json", "target.svg", "--chain", "--no-png")),
)
FLAG_ALIASES_FILE = os.path.join("archimate_kit", "data", "aliases.json")
MIGRATE_TABLE_FILE = os.path.join("archimate_kit", "data", "migrate-0x.json")


def _has_english_flags(scripts):
    if os.path.isfile(os.path.join(scripts, MIGRATE_TABLE_FILE)):
        return True
    try:
        with open(os.path.join(scripts, FLAG_ALIASES_FILE), encoding="utf-8") as f:
            return any(r.get("kind") == "flag" for r in json.load(f).get("aliases", []))
    except (OSError, ValueError):
        return False


# In newer refs the specs of the repo use the English keys (`from`/`to`, `row`/`column`, `footer`,
# `_intro`, `_key_points`). A ref without spec-key rows in its alias table reads only the old
# ones, so the harness gives it its benches in its own dialect (`spec_for_ref`). A ref with the
# table of --migrate reads only the English ones.
OLD_SPEC_KEYS_RELATION = {"from": "van", "to": "naar"}
OLD_SPEC_KEYS_TOP = {"footer": "voet", "_intro": "_inleiding", "_key_points": "_leespunten"}
OLD_LAYOUT_VALUES = {"row": "rij", "column": "kolom"}


def _has_english_spec_keys(scripts):
    if os.path.isfile(os.path.join(scripts, MIGRATE_TABLE_FILE)):
        return True
    try:
        with open(os.path.join(scripts, FLAG_ALIASES_FILE), encoding="utf-8") as f:
            return any(r.get("kind") == "spec-key" for r in json.load(f).get("aliases", []))
    except (OSError, ValueError):
        return False


def spec_for_ref(spec, scripts):
    """Return `spec` (a parsed spec) in the dialect of the scripts directory `scripts`: as it
    is for a ref that knows the English keys, with the old keys and layout values otherwise."""
    if _has_english_spec_keys(scripts):
        return spec

    def keys(obj, table):
        return {table.get(k, k): v for k, v in obj.items()}

    def element(el):
        el = dict(el)
        if el.get("layout") in OLD_LAYOUT_VALUES:
            el["layout"] = OLD_LAYOUT_VALUES[el["layout"]]
        if isinstance(el.get("children"), list):
            el["children"] = [element(c) if isinstance(c, dict) else c for c in el["children"]]
        return el

    old = keys(spec, OLD_SPEC_KEYS_TOP)
    if old.get("layout") in OLD_LAYOUT_VALUES:
        old["layout"] = OLD_LAYOUT_VALUES[old["layout"]]
    if isinstance(old.get("elements"), list):
        old["elements"] = [element(e) if isinstance(e, dict) else e for e in old["elements"]]
    if isinstance(old.get("relations"), list):
        old["relations"] = [keys(r, OLD_SPEC_KEYS_RELATION) if isinstance(r, dict) else r
                            for r in old["relations"]]
    return old


def write_spec_for_ref(source, target, scripts):
    """Copy the spec file `source` to `target` in the dialect of `scripts`: byte for byte if
    the ref knows the English keys, otherwise converted and written again."""
    if _has_english_spec_keys(scripts):
        if os.path.abspath(source) != os.path.abspath(target):
            shutil.copyfile(source, target)
        return
    with open(source, encoding="utf-8") as f:
        spec = json.load(f)
    with open(target, "w", encoding="utf-8") as f:
        json.dump(spec_for_ref(spec, scripts), f, ensure_ascii=False, indent=2)
        f.write("\n")


def steps_for(scripts):
    """The script calls in the dialect of the scripts directory `scripts`."""
    if not os.path.isfile(os.path.join(scripts, VIEW_SCRIPT)):
        return STEPS
    return STEPS_VIEW if _has_english_flags(scripts) else STEPS_VIEW_DUTCH_FLAGS


def step_call(scripts, step, spec, svg="target.svg"):
    """`(script, args)` of `step` in the dialect of `scripts`, for `spec` (and `svg`)."""
    script, args = next((sc, a) for name, sc, a in steps_for(scripts) if name == step)
    return script, [spec if a == "target.json" else svg if a == "target.svg" else a for a in args]


def step_available(scripts, step):
    """Does the plugin's scripts directory `scripts` know `step`? A step in
    STEP_REQUIRES needs one of its files; any other step always runs."""
    return step not in STEP_REQUIRES or any(
        os.path.isfile(os.path.join(scripts, f)) for f in STEP_REQUIRES[step])
NOT_APPLICABLE = "n/a"

# ── The run: fixed form, identical for both arms ──────────────────────────
# Allowed tools (`--allowedTools`). A bare `Bash` never goes in: the agent
# runs on a real machine. Too narrow (a denial of class `allowlist`)? Widen it
# for both arms, bump HARNESS_VERSION and (re-)pilot. What a pattern cannot
# allow: a command that the `claude` parser
# calls "too complex", such as the `for` loop of SKILL.md step 0a
# (`{ echo "…"; break; }`: a brace with a quote character). That check comes
# before any pattern, so `Bash(for *)` did nothing and has been removed. Such
# a denial counts separately (class `unresolvable`, see `classify_denial`) and
# does not fail the pilot, just like a denial of a path outside the work
# directories (`find /`); only a denial of class `allowlist` calls for widening.
ALLOWLIST = ("Skill", "Read", "Write", "Edit", "Glob", "Grep",
             "Bash(python3 *)", "Bash(rsvg-convert *)", "Bash(ls *)",
             "Bash(cat *)", "Bash(head *)", "Bash(tail *)", "Bash(wc *)",
             "Bash(grep *)", "Bash(echo *)", "Bash(test *)", "Bash(cd *)")
# `--tools` determines which tools the model sees at all: this way
# AskUserQuestion, WebFetch, WebSearch and the subagent tool are left out. The
# deny list is the second lock. (The bare `Bash` here is the tool name; what it
# may do is in ALLOWLIST.)
TOOLS = "Skill,Read,Write,Edit,Glob,Grep,Bash"
DISALLOWED = ("AskUserQuestion", "WebFetch", "WebSearch")
# Deliberately NO deny rules with a pattern (`Read(~/.claude/plugins/**)`, `Edit(…)`,
# `Bash(*.claude/plugins*)`) against the stores with installed copies of the skill. In
# `claude` 2.1.268 a compound command with `cd` asks for approval as soon as there is a
# `Read(…)` rule, and a `Read(…)` or `Edit(…)` rule does the same for a command with a path
# that cannot be checked statically (for example `tail` on a relative path after a `cd` in a
# compound command: which file that is cannot be resolved statically while a `Read()` deny rule
# is configured). For the `Bash(…)` rule no such
# interaction has been observed, nor can it be ruled out. An attempt to reach such a copy
# already makes the run invalid (`isolation_leaks`, below, also counts a denied attempt): the
# rules added nothing to the validity of a run, but they did cost a run.
SETTING_SOURCES = "project,local"
# Built-in plugins of `claude` itself: in the init event an entry with
# source `<name>@builtin` and path `builtin`. Two kinds, two treatments.
# (1) `plugin-authoring` adds a skill to the context; we turn it off
# cleanly: every plugin in BUILTIN_PLUGINS_OFF goes through `--settings` (an
# `enabledPlugins` key `<name>@builtin` set to `false`; flag settings always
# apply, even with `--setting-sources project,local`). If the init event still
# reports such a plugin, our own flag did not work (`-p` silently ignores an
# invalid `--settings`): exit 2.
# (2) A built-in plugin that `--settings` cannot turn off (say `locked-plugin`)
# stays on. The init assert therefore allows built-in plugins and records them;
# the run log record captures which ones were active (`builtin`) and `summary`
# groups on it, so that two arms with a different set never silently form one median. To turn
# off a new built-in plugin: add its name and (re-)pilot; the flag is part of the
# `config` hash. The set of built-in plugins itself is not: it cannot be determined
# in advance and is logged per run.
BUILTIN = "builtin"
BUILTIN_PLUGINS_OFF = ("plugin-authoring",)
SETTINGS = json.dumps({"enabledPlugins": {f"{n}@{BUILTIN}": False
                                          for n in BUILTIN_PLUGINS_OFF}},
                      sort_keys=True, separators=(",", ":"))
MCP_EMPTY = '{"mcpServers":{}}'
EFFORTS = ("low", "medium", "high", "xhigh", "max")

# The defaults of `run`. Model and effort are in the `config` hash, so changing either one asks
# for a new pilot; the cap and the timeout are not.
# Sonnet at effort low; the effort is always passed explicitly, so that it
# cannot drift between model versions.
DEFAULT_MODEL = "sonnet"
DEFAULT_EFFORT = "low"
# USD (API equivalent) per run: an upper bound, not an estimate.
DEFAULT_MAX_USD = 6.0
# Seconds per turn. Chosen by eye, not measured.
DEFAULT_TIMEOUT = 1800

# Placeholders in the dry-run output; the harness fills them in on a real run.
PH_PLUGINDIR = "<PLUGINDIR>"
PH_WORKDIR = "<WORKDIR>"
PH_SESSION = "<SESSION_ID>"

# The work directory of a run contains only `source.json` and this stub target
# document, without a diagram block.
TARGET_STUB = "# Target document\n\nThe view goes here.\n"

# The two prompts are fixed constants: the same text for both arms.
# Turn 1 asks only for the diagram, with target document, source and the
# default gate (without saying where it is: the ref decides that), as an
# ordinary user would. It deliberately contains no instruction to stop:
# criterion 1 (`gate_held`) must measure whether the skill itself stops at the
# gate, not whether the agent follows the prompt. Turn 2 gives the approval.
# One line each, so that the dry-run output stays one `claude -p` line per turn.
PROMPT_TURN1 = (
    "Use the archimate-svg skill to make an ArchiMate view of source.json and embed it "
    "in target.md. The target document is target.md, the source is source.json, and "
    "the review gate stays at its default.")

def prompt_turn1(source, skill=OLD_SKILL):
    """Return the turn 1 prompt for a source with this name: `source.json` (a bench spec) or
    `source.md` (a text bench, `benchmarks/bench-*.md`), and for the ref's skill
    (`archimate-svg` up to 0.17.0, `archimate-kit:view` after that). For `source.json` and the
    old skill it is `PROMPT_TURN1`, so that within one HARNESS_VERSION the prompt hash of old refs
    does not shift."""
    return PROMPT_TURN1.replace(SOURCE_JSON, source).replace(
        f"the {OLD_SKILL} skill ", f"the {skill} skill ")


PROMPT_TURN2 = (
    "I approve: the model and the diagram are correct. Go ahead with the embedding in "
    "target.md.")


class UsageError(Exception):
    """A check that cannot run: usage or environment error, exit 2."""


# ── Git and extraction ────────────────────────────────────────────────────
def _git(repo, *args, as_text=True):
    try:
        result = subprocess.run(("git", "-C", repo) + args, capture_output=True,
                             text=as_text, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        raise UsageError(f"git is not usable here: {e}")
    return result


def resolve_ref(repo, ref):
    """Return the sha of `ref`; `worktree` gives HEAD, plus `+worktree` if there are changes.

    An unknown ref is a UsageError (exit 2): in that case there is nothing to measure.
    """
    if ref.startswith("-"):
        raise UsageError(f"unknown ref: {ref!r}")
    if ref == WORKTREE:
        result = _git(repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
        sha = result.stdout.strip() if result.returncode == 0 else ""
        if not sha:
            raise UsageError("no git commit found in the repo")
        return sha
    result = _git(repo, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    sha = result.stdout.strip() if result.returncode == 0 else ""
    if not sha:
        raise UsageError(f"unknown ref: {ref!r} (not a branch, tag or commit)")
    return sha


def worktree_changed(repo, *paths):
    """Are there uncommitted changes in the given paths (or the whole repo)?"""
    result = _git(repo, "status", "--porcelain", "--", *paths) if paths \
        else _git(repo, "status", "--porcelain")
    return result.returncode == 0 and bool(result.stdout.strip())


def _safe_path(rel):
    parts = rel.split("/")
    return not any(d == "__pycache__" or d == ".DS_Store" or d.endswith(".pyc")
                   for d in parts)


def plugin_paths(repo, ref):
    """Return the paths that form the plugin for this ref: the subdirectory (since
    archimate-kit) or `.claude-plugin` and `skills` (up to 0.17.0). In the new layout the
    `.claude-plugin` in the root carries the marketplace and is not part of the plugin."""
    if ref == WORKTREE:
        new_layout = os.path.isdir(os.path.join(repo, *PLUGIN_SUBDIR.split("/")))
    else:
        result = _git(repo, "ls-tree", "-d", "--name-only", ref, "--", PLUGIN_SUBDIR)
        new_layout = result.returncode == 0 and bool(result.stdout.strip())
    return (PLUGIN_SUBDIR,) if new_layout else OLD_PLUGIN_PATHS


def skill_invocation_for(repo, ref):
    """Return the name under which the agent invokes the skill of this ref."""
    return NEW_SKILL if plugin_paths(repo, ref) == (PLUGIN_SUBDIR,) else OLD_SKILL


def _flatten_plugin(target_dir):
    """Move the plugin from `plugins/archimate-kit/` to the root of `target_dir`, so that the
    plugin directory carries `.claude-plugin/plugin.json` and `skills/<name>/` in both layouts."""
    sub = os.path.join(target_dir, *PLUGIN_SUBDIR.split("/"))
    if not os.path.isdir(sub):
        return
    for name in os.listdir(sub):
        shutil.move(os.path.join(sub, name), os.path.join(target_dir, name))
    shutil.rmtree(os.path.join(target_dir, PLUGIN_SUBDIR.split("/")[0]))


def skill_rel(plugin_dir):
    """Return `skills/<name>` of the only skill in the plugin directory (`archimate-svg` up to
    0.17.0, `view` after that). No skill or more than one is a UsageError."""
    skills = os.path.join(plugin_dir, "skills")
    names = sorted(n for n in (os.listdir(skills) if os.path.isdir(skills) else [])
                   if os.path.isfile(os.path.join(skills, n, "SKILL.md")))
    if len(names) != 1:
        raise UsageError(f"expected exactly one skill with a SKILL.md under skills/ in this "
                           f"ref, found: {names or 'none'}")
    return "skills/" + names[0]


def scripts_dir(plugin_dir):
    return os.path.join(plugin_dir, skill_rel(plugin_dir), "scripts")


def plugin_name(plugin_dir):
    """Return the name from `.claude-plugin/plugin.json` of the plugin directory."""
    manifest_path = os.path.join(plugin_dir, ".claude-plugin", "plugin.json")
    try:
        with open(manifest_path, encoding="utf-8") as f:
            name = json.load(f).get("name")
    except (OSError, ValueError) as e:
        raise UsageError(f"no readable plugin manifest in the plugin directory ({manifest_path}): {e}")
    if name not in PLUGIN_NAMES:
        raise UsageError(f"unknown plugin name {name!r} in {manifest_path}; expected one of {PLUGIN_NAMES}")
    return name


def extract_plugin(repo, ref, target_dir):
    """Extract the plugin of `ref` into `target_dir`, flattened (see `plugin_paths`).

    For a tag or commit: `git archive`, read with `tarfile` (stdlib, no external
    `tar`). For `worktree`: the tracked and the non-ignored files of those same
    two paths. `benchmarks/`, `openspec/` and `.claude/` are never included:
    they can carry layout hints for the bench specs, and a run whose agent
    reads them measures recognition, not layout.
    """
    os.makedirs(target_dir, exist_ok=True)
    if ref == WORKTREE:
        result = _git(repo, "ls-files", "-z", "--cached", "--others",
                   "--exclude-standard", "--", *plugin_paths(repo, ref), as_text=False)
        if result.returncode != 0:
            raise UsageError("git ls-files failed: "
                               + result.stderr.decode("utf-8", "replace").strip())
        n = 0
        for rel in sorted(set(result.stdout.decode("utf-8").split("\0"))):
            if not rel or not _safe_path(rel):
                continue
            src = os.path.join(repo, rel)
            if not os.path.isfile(src):          # tracked but deleted
                continue
            dst = os.path.join(target_dir, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            n += 1
        if n == 0:
            raise UsageError("no plugin files found in the working tree")
        _flatten_plugin(target_dir)
        return
    resolve_ref(repo, ref)
    result = _git(repo, "archive", "--format=tar", ref, "--", *plugin_paths(repo, ref),
               as_text=False)
    if result.returncode != 0:
        raise UsageError(
            f"git archive {ref} failed: "
            + result.stderr.decode("utf-8", "replace").strip())
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as tf:
        try:
            tf.extractall(target_dir, filter="data")
        except TypeError:                          # Python without extraction filters
            tf.extractall(target_dir)
    _flatten_plugin(target_dir)


def check_plugin_dir(plugin_dir):
    """Check the plugin directory, which goes next to the work directory as `--add-dir`.
    A `CLAUDE.md`, a `CLAUDE.local.md` or a `.claude/` in it could count as
    project context or as an extra skill, bypassing the skill under test: that is a
    UsageError (exit 2). An ordinary plugin has none of them (`extract_plugin` takes
    only `.claude-plugin` and `skills`)."""
    for directory, dirs, files in os.walk(plugin_dir):
        for name in (*dirs, *files):
            if name == ".claude" or name.lower() in ("claude.md", "claude.local.md"):
                rel = os.path.relpath(os.path.join(directory, name), plugin_dir)
                raise UsageError(
                    f"the plugin directory contains {rel}: as --add-dir it would change the "
                    "context of the run, bypassing the skill under test")


# ── static: the reading material ──────────────────────────────────────────
# A rough estimate without a tokenizer, since the harness uses only the standard library. Checked
# once against `claude plugin details` for 0.8.0 (about 2.4k tokens reported, 2754 estimated):
# only the ratios between refs mean something.
BYTES_PER_TOKEN = 4


def tokens(num_bytes):
    """Return the estimated tokens: ceil(bytes / BYTES_PER_TOKEN)."""
    return -(-num_bytes // BYTES_PER_TOKEN)


def reading_material(plugin_dir):
    """Return the rows (phase, file, bytes, tokens) of a skill's reading material.

    Return `(rows, references)`: `rows` count toward the total, `references`
    (the other files directly under references/, such as
    notation-library.svg) are left out of it.
    """
    skill = os.path.join(plugin_dir, skill_rel(plugin_dir))
    rows, known = [], set()

    def add_row(phase, rel):
        n = os.path.getsize(os.path.join(skill, rel))
        rows.append((phase, rel, n, tokens(n)))
        known.add(rel)

    for phase, files in PHASES:
        for rel in files:
            if os.path.isfile(os.path.join(skill, rel)):
                add_row(phase, rel)
    refs = os.path.join(skill, REFERENCES_REL)
    others = sorted(n for n in (os.listdir(refs) if os.path.isdir(refs) else [])
                    if os.path.isfile(os.path.join(refs, n)))
    for name in others:
        rel = f"{REFERENCES_REL}/{name}"
        if rel not in known and name.endswith(".md"):
            add_row(PHASE_OTHER, rel)
    references = []
    for name in others:
        rel = f"{REFERENCES_REL}/{name}"
        if not name.endswith(".md"):
            n = os.path.getsize(os.path.join(refs, name))
            references.append((PHASE_REFERENCE, rel, n, tokens(n)))
    return rows, references


def benchspecs(repo):
    """Return the bench specs from the working tree, sorted: benchmarks/bench-*.json."""
    directory = os.path.join(repo, "benchmarks")
    result = sorted(os.path.join(directory, n) for n in
                 (os.listdir(directory) if os.path.isdir(directory) else [])
                 if n.startswith("bench-") and n.endswith(".json"))
    if not result:
        raise UsageError("no bench specs found (benchmarks/bench-*.json)")
    return result


# The metrics log: its environment variable under both names (a ref with the Dutch labels knows only the
# old one, a ref since 1.0 only the new one; when both are set, a ref in between uses the new
# one without a DEPRECATED line), and the mapping of an old log line (Dutch keys and kinds) to
# the new one, from the repo's own data/migrate-0x.json: a ref with the Dutch labels has no such table.
METRICS_LOG_ENVS = ("ARCHIMATE_METRICS_LOG", "ARCHIMATE_METING")
MIGRATE_TABLE_PATH = os.path.join(REPO, PLUGIN_SUBDIR, "skills", "view", "scripts", "archimate_kit",
                                  "data", "migrate-0x.json")


def _metrics_log_mapping():
    with open(MIGRATE_TABLE_PATH, encoding="utf-8") as f:
        return json.load(f)["metrics_log"]


METRICS_LOG_MAPPING = _metrics_log_mapping()


def normalize_metrics_line(record):
    """Return a metrics log line with the new keys and values (`time`, `kind`,
    `check-geometry`, `total`, …), whether it was written by an older ref (`tijd`, `soort`,
    `controle`, `totaal`, …) or after. The key order stays."""
    keys, kinds = METRICS_LOG_MAPPING["keys"], METRICS_LOG_MAPPING["kinds"]
    result = {}
    for key, value in record.items():
        key = keys.get(key, key)
        if key == "kind":
            value = kinds.get(value, value)
        elif key in METRICS_LOG_MAPPING["values"] and isinstance(value, str):
            value = METRICS_LOG_MAPPING["values"][key].get(value, value)
        result[key] = value
    return result


def clean_environment(env=None):
    """Return a copy of the environment without the metrics hook, with a fixed encoding.

    The harness's own calls (`static`, the gate checks, the fresh render) run
    without `ARCHIMATE_METRICS_LOG`, its old name `ARCHIMATE_METING` and
    `ARCHIMATE_RUN`: otherwise the harness itself would write lines to the
    metrics log of the caller (or of the run).
    `PYTHONIOENCODING` and `PYTHONUTF8` make the number of bytes deterministic.
    """
    env = dict(os.environ if env is None else env)
    for key in METRICS_LOG_ENVS + ("ARCHIMATE_RUN",):
        env.pop(key, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def script_output(plugin_dir, specs, temp_dir):
    """Return the output per script call on each spec: (spec, step, exit, stdout, stderr).

    The scripts come from `plugin_dir` (the ref), the specs from the working
    tree, so that two refs are compared on the same input. Each spec runs in a
    fresh directory as `target.json`, with `target.svg` as the generator's target. The step `chain`
    runs only if the ref has the chain, `CHAIN_SCRIPT` or `CHAIN_MODULE` (a ref without either
    silently falls back to generating on `--keten` and would give a false number): otherwise the
    row is `n/a`.
    """
    scripts = scripts_dir(plugin_dir)
    env = clean_environment()
    rows = []
    for i, spec in enumerate(specs):
        spec_work_dir = os.path.join(temp_dir, f"work{i}")
        os.makedirs(spec_work_dir)
        write_spec_for_ref(spec, os.path.join(spec_work_dir, "target.json"), scripts)
        name = os.path.splitext(os.path.basename(spec))[0]
        for step, script, args in steps_for(scripts):
            if not step_available(scripts, step):
                rows.append((name, step, NOT_APPLICABLE, NOT_APPLICABLE, NOT_APPLICABLE))     # the ref lacks the step
                continue
            try:
                result = subprocess.run(
                    [sys.executable, os.path.join(scripts, script), *args],
                    cwd=spec_work_dir, env=env, capture_output=True, timeout=SCRIPT_TIMEOUT)
            except (OSError, subprocess.SubprocessError) as e:
                raise UsageError(f"{script} could not run: {e}")
            rows.append((name, step, result.returncode, len(result.stdout),
                          len(result.stderr)))
    return rows


def table(header, rows, right_aligned=()):
    """Return a markdown table; `right_aligned` are the column numbers to right-align."""
    result = ["| " + " | ".join(header) + " |",
           "|" + "|".join("---:" if i in right_aligned else "---"
                          for i in range(len(header))) + "|"]
    for r in rows:
        result.append("| " + " | ".join(str(c) for c in r) + " |")
    return result


def measure_static(repo, ref=None):
    """Measure the reading material and script output of `ref` (None: the working tree).

    Return `(reading_rows, references, script_rows, sha)`. Extract the ref into
    a temporary directory outside the repo and clean it up afterward. It starts
    no `claude` and changes nothing in the working tree or the git history.
    """
    ref = ref or WORKTREE
    sha = resolve_ref(repo, ref)
    specs = benchspecs(repo)
    temp_dir = tempfile.mkdtemp(prefix="harness-static-")
    try:
        plugin = os.path.join(temp_dir, "plugin")
        extract_plugin(repo, ref, plugin)
        reading_rows, references = reading_material(plugin)
        script_rows = script_output(plugin, specs, temp_dir)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    return reading_rows, references, script_rows, sha


def render_static(reading_rows, references, script_rows):
    """Return the two tables as lines. The total is the sum of the rows."""
    total_bytes = sum(r[2] for r in reading_rows)
    total_tokens = sum(r[3] for r in reading_rows)
    result = [f"Reading material per phase (tokens = ceil(bytes / {BYTES_PER_TOKEN}), an estimate)", ""]
    rows = list(reading_rows) + [("total", "", total_bytes, total_tokens)] + list(references)
    result += table(("phase", "file", "bytes", "tokens"), rows, right_aligned=(2, 3))
    result += ["", "Output per script call (scripts from the ref, specs from the working tree)", ""]
    result += table(("spec", "step", "exit", "stdout-bytes", "stderr-bytes"),
                 script_rows, right_aligned=(2, 3, 4))
    chain_rows = [r for r in script_rows if r[1] == "chain"]
    if any(r[2] == NOT_APPLICABLE for r in chain_rows):
        result += ["", f"chain: {NOT_APPLICABLE} = the ref has no `--keten` (no {CHAIN_SCRIPT} or {CHAIN_MODULE})."]
    elif chain_rows:
        result += ["", "chain: one call of the chain without a PNG (`--chain --no-png`, in a ref before the flags "
                "were renamed to English `--keten --geen-png`; without a PNG because the PNG line carries a "
                "path and dimensions that differ per machine; the agent sees that line as well)."]
    return result


def cmd_static(args):
    ref = args.ref or WORKTREE
    reading_rows, references, script_rows, sha = measure_static(REPO, ref)
    commit = sha[:12] + ("+worktree" if ref == WORKTREE
                         and worktree_changed(REPO, *PLUGIN_PATHS) else "")
    print(f"static: ref {ref} (commit {commit})", file=sys.stderr)
    for line in render_static(reading_rows, references, script_rows):
        print(line)
    return 0


# ── Extraction from stream-json ───────────────────────────────────────────
# The skill scripts and rasterizers by which a Bash call can be recognized.
SKILLSCRIPTS = (VIEW_SCRIPT, "doctor.sh",
                "archimate-svg.py", "archimate-svg-controle.py",
                "archimate-nesting-toets.py", "archimate-svg-archi-native.py",
                "archimate-spec-naar-drawio.py", "omgevingstest.py", "omgevingstest.sh",
                CHAIN_SCRIPT)
RASTERIZERS = ("rsvg-convert", "cairosvg", "inkscape", "magick", "convert",
               "qlmanage", "chrome", "chromium")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")
USAGE_KEYS = (("input", "input_tokens"),
                  ("cache_creation", "cache_creation_input_tokens"),
                  ("cache_read", "cache_read_input_tokens"),
                  ("output", "output_tokens"))
APPROVAL_TOOLS = ("Bash", "Write", "Edit")


def read_events(lines):
    """Return the events from stream-json lines; broken or empty lines are skipped."""
    result = []
    for line in lines:
        if isinstance(line, bytes):
            line = line.decode("utf-8", "replace")
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict):
            result.append(ev)
    return result


def result_text(content):
    """Return the text of a tool_result: a string, or the text blocks of a list."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content
                       if isinstance(b, dict) and b.get("type") == "text")
    return ""


def tool_calls(events):
    """Return the tool calls in the order of the `tool_use` events, with their result.

    Deduplicate by `tool_use` id (one block can appear in more than one event).
    Each item: `{"nr", "id", "name", "input", "text"}`; `text` is the text of
    the matching `tool_result` (empty while that is missing). The order is
    the stream position that the quality gate relies on.
    """
    calls, by_id = [], {}
    for ev in events:
        msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
        content = msg.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("id") not in by_id:
                item = {"nr": len(calls), "id": block.get("id"),
                        "name": block.get("name", ""),
                        "input": block.get("input") if isinstance(block.get("input"), dict) else {},
                        "text": ""}
                by_id[item["id"]] = item
                calls.append(item)
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in by_id:
                by_id[block["tool_use_id"]]["text"] = result_text(block.get("content"))
    return calls


def _usage_four(usage):
    usage = usage if isinstance(usage, dict) else {}
    return {name: int(usage.get(api) or 0) for name, api in USAGE_KEYS}


def usage_per_message(events, seen_before=()):
    """Return the last seen usage per `message.id` (the highest `output`).

    Stream-json emits a separate assistant event for each content block of a
    message, each with that message's usage: summing per event double-counts.
    Ids from `seen_before` (an earlier turn of the same run) do not count again.
    """
    seen = {}
    anonymous = 0
    for ev in events:
        if ev.get("type") != "assistant" or not isinstance(ev.get("message"), dict):
            continue
        msg = ev["message"]
        mid = msg.get("id")
        if mid is None:
            anonymous += 1
            mid = f"<no-id-{anonymous}>"
        if mid in seen_before:
            continue
        usage = _usage_four(msg.get("usage"))
        if mid not in seen or usage["output"] >= seen[mid]["output"]:
            seen[mid] = usage
    return seen


def _file_class(file_path, plugin_dir, work_dir):
    """Return `plugin/<rel>`, `workdir/<rel>` or `outside` (without a path)."""
    if not isinstance(file_path, str) or not file_path:
        return "outside"
    if not os.path.isabs(file_path):
        return "workdir/" + os.path.normpath(file_path).replace(os.sep, "/")
    real = os.path.realpath(file_path)
    for name, directory in (("plugin", plugin_dir), ("workdir", work_dir)):
        if directory:
            base = os.path.realpath(directory)
            if real == base or real.startswith(base + os.sep):
                rel = os.path.relpath(real, base).replace(os.sep, "/")
                return f"{name}/{rel}"
    return "outside"


def _mentions(command, names):
    return any(re.search(r"(?<![A-Za-z0-9_])" + re.escape(n) + r"(?![A-Za-z0-9_])",
                         command) for n in names)


def bash_category(command):
    """Return `skillscript`, `rasterizer` or `other`, in that order of priority."""
    if any(n in command for n in SKILLSCRIPTS):
        return "skillscript"
    if _mentions(command, RASTERIZERS):
        return "rasterizer"
    return "other"


def result_event(events):
    """Return the last result event, or None."""
    for ev in reversed(events):
        if ev.get("type") == "result":
            return ev
    return None


BUDGET_SUBTYPE = "error_max_budget_usd"
# Text or code of an authentication error of the CLI: "Failed to authenticate: OAuth
# session expired …", "Please run /login", `authentication_failed`, an HTTP 401.
AUTH_PATTERN = re.compile(r"authenticat|oauth|login|\b401\b", re.IGNORECASE)


def cli_error(res):
    """Does this result event report an error of the CLI itself, instead of an answer
    from the model? Return `(text, is_authentication)` or None.

    An error of the CLI is `is_error: true` (even with subtype `success`: an expired
    OAuth session reports itself this way, with `total_cost_usd` 0) or an `error_*`
    subtype. In that case the model was not reached, nothing was measured and so the run
    does not fail: it is an environment error. The exception is the budget cap
    (`error_max_budget_usd`): that is an outcome of a started run and remains a failed
    run, even though `is_error` is true there. `run_turn` recognizes the timeout by the
    wall clock, before this event is ever looked at.
    """
    if not isinstance(res, dict) or res.get("subtype") == BUDGET_SUBTYPE:
        return None
    subtype = res.get("subtype")
    subtype = subtype if isinstance(subtype, str) else ""
    if res.get("is_error") is not True and not subtype.startswith("error"):
        return None
    message_text, errors = res.get("result"), res.get("errors")
    message_text = message_text if isinstance(message_text, str) else ""
    error_texts = [e for e in errors if isinstance(e, str)] if isinstance(errors, list) else []
    evidence = " ".join([message_text, *error_texts, subtype])
    auth = res.get("api_error_status") == 401 or bool(AUTH_PATTERN.search(evidence))
    visible = " ".join((message_text or " ".join(error_texts) or subtype or "no text").split())
    if len(visible) > 300:
        visible = visible[:297] + "..."
    return (f"{visible} (subtype {subtype or '?'}, is_error "
            f"{str(res.get('is_error') is True).lower()})", auth)


def cli_error_message(turn_number, error, stream_path, pilot):
    """Return the message (a UsageError, exit 2) for a CLI error in turn `turn_number`."""
    message_text, auth = error
    message = (f"turn {turn_number} ended with an error from claude itself, not with an answer from "
               f"the model: {message_text}. That is an environment error, not a failed run: nothing "
               f"was measured, the run stops and no run log record is written. See {stream_path} for "
               "the raw stream")
    if auth:
        message += (". Authentication error: log in again with `claude auth login` in a "
                    f"terminal and start the {'pilot' if pilot else 'run'} again")
    return message


# ── Denials: allowlist or unresolvable ────────────────────────
# Every `permission_denials` entry of the result event is a tool call that asked for approval
# while nobody could answer. Two classes, by the reason for the denial:
#  - `allowlist`: a pattern rule could have prevented it. Counts as a denial: a run with one
#    is invalid (the agent was blocked) and a pilot with one does not pass.
#  - `unresolvable`: no allowlist rule allows it, because the denial comes from something
#    other than a pattern match. Two families: the `claude` parser itself labels the command
#    as too complex or unparsable, before any pattern is looked at (the `for` loop from
#    `SKILL.md` step 0a: `Contains brace with quote character (expansion obfuscation)`), or
#    the command touches a path outside the allowed work directories (`find in '/' was
#    blocked. For security, Claude Code may only search files in the allowed working
#    directories …`). Interactively, each of the two becomes a prompt. Counts separately;
#    does not fail the run or the pilot.
# The result event carries no reason. The reason is in the event `{"type": "system",
# "subtype": "permission_denied", "tool_use_id": …, "message": "…What required approval:
# <reason>"}` and in the tool_result of the same call (the same text), and is linked to the
# denial by `tool_use_id`. `decision_reason` says nothing: for every denial it is "no
# approval surface in this session…". The class follows from the reason, never from the
# command. A denial without a recognizable reason (no event, no marker, an unknown text)
# counts as `allowlist`, erring on the strict side.
CLASS_ALLOWLIST, CLASS_UNRESOLVABLE = "allowlist", "unresolvable"
DENIAL_CLASSES = (CLASS_ALLOWLIST, CLASS_UNRESOLVABLE)
DENIAL_MARKER = "What required approval: "

# The reasons with which the `claude` 2.1.268 parser calls a command "too-complex": the
# observed denial texts of that kind. An entry is the START of a reason; `{}` is a
# placeholder that becomes known at run time (a variable name, a node type, a piece of the
# command). Anything may follow the entry, e.g. a tail that `claude` sometimes appends to
# the reason. Deliberately left
# out, hence `allowlist`: the denial of a pattern match (`This Bash command contains multiple
# operations. The following part requires approval: …`) and every reason not listed here,
# including a new one from a later version of `claude`. A new parser reason belongs here,
# with a test. The denials of a path outside the work directories are separate, in
# `WORKDIR_REASONS`.
UNRESOLVABLE_REASONS = (
    ("'read {}' in condition may not execute (||/pipeline/subshell); cannot prove it "
     "overwrites tracked literal '{}'"),
    ("'read' in condition may write stdin to REPLY; cannot prove it overwrites tracked "
     "literal '{}'"),
    ("'unset {}' (wrapped form) — flag other than -f/-v (zsh -m pattern-unset, bash -n "
     "nameref) cannot be statically modelled"),
    ("'unset {}' (wrapped form) — non-identifier operand may pathname-expand; cannot "
     "statically know which var is unset"),
    "'unset … {}' (wrapped form) — flag after name; getopt stops at first non-option",
    "'unset' targets shell variable {} (exec-influencing / integer-attr / IFS / PS4)",
    ("'{} noglob' runs the wrapped command on zsh (for 'command', under POSIX_BUILTINS) but "
     "not bash — cannot statically model whether it executes"),
    ("'{} {}' (wrapped form) — zsh -m/+m pattern-assigns every matching variable; cannot "
     "statically model target set"),
    ("'{}' no longer has a statically known value at this unset (wrapped form) — cannot "
     "verify what the command leaves behind"),
    ("'{}' no longer has a statically known value at this unset — cannot verify what the "
     "command leaves behind"),
    ("'{}' was tracked as literal '{}' but condition may modify it "
     "(||/pipeline/unset/&&-short-circuit) — cannot prove downstream value"),
    ("'{}' was tracked as literal '{}' but condition may unset it (&&-short-circuit) — cannot "
     "prove downstream value"),
    ("'{}' writes shell variable {} (exec-influencing / integer-attr / IFS) — value cannot be "
     "statically verified"),
    "[[ ]] pattern contains unquoted & (zsh splits the word at & at any depth)",
    ("[[ ]] pattern leaf contains `&&` — shell cond-lexer divergence (zsh splits the word "
     "there)"),
    ("[[ ]] pattern leaf contains a potential standalone `]]` closer — shell cond-lexer "
     "divergence (zsh may close the conditional early)"),
    ("[[ ]] quoted operand contains `]]` closer or `]]`+separator bytes — possible parser "
     "quote-state desync"),
    "[[ ]] regex contains glued || (zsh splits it as a cond operator)",
    "[[ ]] regex contains unquoted & (zsh splits the word at & at any depth)",
    "[[ ]] regex has unbalanced parentheses (parser desync)",
    "[[ ]] {} contains expansion / command / process substitution",
    "[[ ]] {} contains zsh =(CMD) process substitution",
    "Argument starting with `-` contains runtime-determined content",
    "Arithmetic expansion references variable or non-literal: {}",
    ("backtick substitution scan could not be trusted ({}) — the parsed bytes may differ from "
     "what bash executes"),
    ("bash `>&` applies a second word-expansion pass to its target — path cannot be "
     "statically validated"),
    "Brace body contains backslash-escaped brace",
    "Brace expansion",
    "Brace expansion (unquoted `{` in concatenation with `,`/`..`)",
    "cat-heredoc body would make the argument start with option syntax",
    ("Close-fd redirect is followed by a word — bash passes it to the command as a hidden "
     "argument"),
    "command substitution contains bytes no parsed node accounts for",
    ("Concatenation has unparsed bytes between children — parser dropped content that shell "
     "will see"),
    "Contains backslash-escaped whitespace",
    "Contains brace with quote character (expansion obfuscation)",
    "Contains control characters",
    "Contains lone surrogate",
    "Contains Unicode whitespace",
    "Contains zsh <N-M> numeric-range glob",
    "Contains zsh =cmd equals expansion",
    "Contains zsh ~[ dynamic directory syntax",
    "Contains {}",
    "declare flag {} changes assignment semantics (nameref/integer/float/array)",
    "Delimiters-only string node contains unparsed command substitution",
    ("empty backtick substitution — bash joins the surrounding words, so the parsed command "
     "boundaries cannot be trusted"),
    ("Env-prefix value references `${}` assigned by an earlier env-prefix in the same command "
     "— runtime sees the earlier assignment, static analysis does not"),
    ("for-loop variable '{}' would overwrite tracked literal {}; post-loop value cannot be "
     "statically determined"),
    ("Heredoc body line starts with the delimiter and contains a shell metacharacter bash may "
     "treat as a terminator"),
    "Heredoc body was not scanned by the parser",
    "Heredoc uses <<- with a tab-prefixed delimiter",
    "Heredoc with unquoted delimiter undergoes shell expansion",
    "IFS assignment changes word-splitting — cannot model statically",
    "Invalid variable name (bash treats as command): {}",
    "Legacy $[...] arithmetic inside double-quotes — recursive subscript eval",
    "Null argument node",
    "Number node contains expansion (NN# arithmetic base syntax)",
    "Parse error",
    "Parser aborted (timeout, resource limit, or over-length)",
    "Parser did not consume trailing input",
    "Parser skipped input between top-level statements",
    "PS4 += cannot be statically verified — combine into a single PS4= assignment",
    "PS4 value derived from cmdsub/variable — runtime unknowable",
    "PS4 value outside safe charset — only ${VAR} refs and [A-Za-z0-9 _+:.=/[]-] allowed",
    "Quoted heredoc delimiter contains backslash",
    "Redirect has multiple targets — post-redirect args swallowed",
    "Redirect has unparsed bytes between children — parser dropped content that shell will see",
    "Redirect has unparsed trailing bytes — parser dropped content that shell will see",
    ("Redirect target after >& or <& starts with - — bash treats the dash as close-fd and "
     "passes the rest to the command as a hidden argument"),
    "Redirect target concatenation contains $/` — unanalyzable gap or substitution",
    "Redirect target contains $(cmd) output — path is runtime-determined",
    "Redirect target contains newline — potential path traversal",
    "Redirect target starts with ! — zsh clobber or history expansion",
    "Redirect target starts with = — zsh expands to PATH binary",
    "Redirect uses {} fd-variable assignment — modifies shell variable as side effect",
    "select statement reads stdin into $REPLY; cannot statically model",
    ("statement directly follows another statement on the same line — bash reads the text as "
     "one command (`!` and shell keywords are plain words after an assignment), not two "
     "statements"),
    "Test command child extends past the node span — gap byte accounting is untrustworthy",
    "Test command comparison is missing its right-hand side — parser dropped consumed bytes",
    "Test command has a synthesized zero-width token — parser diverged from shell",
    ("Test command has unparsed bytes after its last child — parser dropped content that "
     "shell will see"),
    ("Test command has unparsed bytes between children — parser dropped content that shell "
     "will see"),
    ("test command quoted operand contains `]]`+separator bytes — possible parser quote-state "
     "desync"),
    "test_command early-close (quote in operator position)",
    "Tilde in assignment value — bash may expand at assignment time",
    "Unanalyzable backtick body in double-quoted string gap — shell-evaluated value unknown",
    "Unrecognized redirect shape",
    "Variable assignment without name",
    "Word contains brace expansion syntax",
    "Word contains unescaped ` or $ — parser missed expansion",
    "Word contains unescaped quote — parser absorbed quote into brace-body word",
    "zsh \"$name[expr]\" / \"$name:mod\" inside double-quotes — recursive eval",
    "zsh $+/$^/$=/$~ prefix-flag expansion — value defeats downstream content checks",
    "zsh $name[expr] / $name:mod in [[ ]] operand — recursive eval",
    "zsh $name[expr] / $name:mod in bare concatenation — recursive eval",
    "zsh =cmd expansion (post-collapse)",
    "zsh ~[ dynamic directory syntax (post-collapse)",
    ("{} -T creates a user-defined zsh tied pair — tracked literals for its operands are "
     "unreliable"),
    "{} as loop variable bypasses assignment validation",
    "{} assignment alters command lookup/execution for subsequent commands",
    ("{} flag {} — zsh -m/+m pattern-assigns every matching variable; cannot statically model "
     "target set"),
    "{} flag {} — zsh bin_typeset accepts -i/-E/-F and arithmetically evaluates the RHS",
    ("{} has integer attribute — assignment arith-evals RHS, which can execute subscript "
     "command substitution or abort/diverge at runtime"),
    ("{} has integer attribute — env-prefix arith-evals value, which can execute subscript "
     "command substitution or abort/diverge at runtime"),
    ("{} operand is split across adjacent quoted segments — the shell joins them into one "
     "word the analyzer cannot verify"),
    ("{} positional '{}' contains array subscript — backslash-escaped form de-escapes to "
     "[$(cmd)] at runtime"),
    "{} positional '{}' contains array subscript — zsh/bash evaluate $(cmd) in subscripts",
    ("{} with both -f and -u/-U flags — zsh marks a function for autoload (synonym of "
     "'autoload'), creating a function from file contents at call time"),
)


# The second family: a path-restricted command (or a redirection) on a path outside the allowed
# directories. The observed denial texts `For security, Claude Code may only … the allowed
# working directories for this session: <dirs>.` of `claude` 2.1.268, in four forms. A `{}` is a placeholder: the name of the command, a path, or that
# command's verb (the denial message names a verb per command: `cd` "change directories to", `ls` "list
# files in", `find` "search files in", `cat` "concatenate files from", `grep` "search for
# patterns in files from", …). The harness recognizes them by their fixed text, not by a path or
# a verb: a command that a later version adds is covered as well. The list of allowed
# directories after the colon (`'/a', '/b'` or `'/a', and 3 more`) stays out of the matching.
# Deliberately left out, hence `allowlist`: `ls in '…' was blocked by a deny rule` (not a
# request for approval but a denial by a rule) and `Claude requested permissions to read from
# …, but you haven't granted it yet` (the read request of the `Read` tool, which does not deny
# with a bare `Read` in the allowlist). The fourth form belongs to the PowerShell tool, which is
# not in `TOOLS` and therefore does not occur here; it is included because it is the same family.
WORKDIR_REASONS = (
    ("{} in '{}' was blocked. For security, Claude Code may only {} the allowed working "
     "directories for this session:"),
    ("Output redirection to '{}' was blocked. For security, Claude Code may only write to "
     "files in the allowed working directories for this session:"),
    ("Input redirection from '{}' was blocked. For security, Claude Code may only read files "
     "in the allowed working directories for this session:"),
    ("{} targeting '{}' was blocked. For security, Claude Code may only access files in the "
     "allowed working directories for this session:"),
)


def _reason_pattern(template):
    """Return the regular expression for an entry of `UNRESOLVABLE_REASONS` or
    `WORKDIR_REASONS`, anchored at the start."""
    parts = [re.escape(d) for d in template.split("{}")]
    pattern = parts[0]
    for i, part in enumerate(parts[1:]):
        pattern += (r"\S+" if i == 0 and parts[0] == "" else r".+?") + part
    return re.compile(pattern, re.DOTALL)


_UNRESOLVABLE_PATTERNS = tuple(_reason_pattern(s) for s in UNRESOLVABLE_REASONS + WORKDIR_REASONS)


def classify_denial(reason):
    """Return `unresolvable` if the reason starts with a parser reason or a work directory
    reason, otherwise `allowlist` (also without a reason, erring on the strict side)."""
    if isinstance(reason, str) and any(p.match(reason) for p in _UNRESOLVABLE_PATTERNS):
        return CLASS_UNRESOLVABLE
    return CLASS_ALLOWLIST


def denial_reason(denial_text):
    """Return the reason from the text of a denial: what follows `What required approval: `,
    or None without a marker or without a reason."""
    if not isinstance(denial_text, str):
        return None
    _, marker, reason = denial_text.partition(DENIAL_MARKER)
    reason = reason.strip()
    return reason if marker and reason else None


def denial_reasons(events, ids):
    """Return `{tool_use_id: reason}` for the requested denials.

    First from the event `system`/`permission_denied`, and, for what that does not cover,
    from the tool_result of the same call (the same text). An id without a recognizable
    reason is missing from the result.
    """
    ids = {i for i in ids if isinstance(i, str)}
    reasons = {}
    for ev in events:
        if ev.get("type") == "system" and ev.get("subtype") == "permission_denied":
            tid, reason = ev.get("tool_use_id"), denial_reason(ev.get("message"))
            if tid in ids and reason:
                reasons.setdefault(tid, reason)
    if ids - set(reasons):
        for a in tool_calls(events):
            reason = denial_reason(a["text"]) if a["id"] in ids else None
            if reason:
                reasons.setdefault(a["id"], reason)
    return reasons


def split_denials(events, denial_entries):
    """Return the `permission_denials` of one turn, per class: `{class: {"count", "tools"}}`.

    `denial_entries` are the entries from the result event; `tools` are the names of the
    denied tools of that class (sorted, without duplicates).
    """
    reasons = denial_reasons(events, [w.get("tool_use_id") for w in denial_entries])
    tools = {denial_class: [] for denial_class in DENIAL_CLASSES}
    for w in denial_entries:
        tools[classify_denial(reasons.get(w.get("tool_use_id")))].append(w.get("tool_name", ""))
    return {denial_class: {"count": len(names), "tools": sorted(set(names))}
            for denial_class, names in tools.items()}


def denial_count(total, denial_class, fallback):
    """Return the number of denials of a class in the `total` of a run log record;
    `fallback` if the structure is missing or malformed."""
    try:
        n = total["permission_denials"][denial_class]["count"]
    except (KeyError, TypeError):
        return fallback
    return n if isinstance(n, int) and not isinstance(n, bool) else fallback


def extract_turn(events, plugin_dir=None, work_dir=None, seen_before=None):
    """Return the metrics of one turn, from the events of that turn.

    `input`, `cache_creation`, `cache_read` and `output` come from `result.usage`:
    the assistant events carry no final count for `output` (their sum can be a small
    fraction of what the result event reports). Without a
    result event (a turn that aborted) they fall back on our own sum per
    `message.id`. That sum always appears as `usage_stream` next to the numbers,
    as a check, and feeds `peak_context`. `seen_before` is the set of
    `message.id`s from earlier turns of the same run (it is updated), so that a
    message that appears again is not counted twice. Return the keys of a turn
    in the run log.
    """
    seen_before = set() if seen_before is None else seen_before
    per_message = usage_per_message(events, seen_before)
    seen_before.update(per_message)
    usage_sum = {name: sum(u[name] for u in per_message.values())
           for name, _ in USAGE_KEYS}
    peak = max((u["input"] + u["cache_creation"] + u["cache_read"]
                for u in per_message.values()), default=0)

    tools, reads, image_reads = {}, {}, 0
    bash = {c: {"count": 0, "bytes": 0} for c in ("skillscript", "rasterizer", "other")}
    for a in tool_calls(events):
        tools[a["name"]] = tools.get(a["name"], 0) + 1
        size = len(a["text"].encode("utf-8"))
        if a["name"] == "Read":
            file_path = a["input"].get("file_path")
            key = _file_class(file_path, plugin_dir, work_dir)
            r = reads.setdefault(key, {"count": 0, "bytes": 0})
            r["count"] += 1
            r["bytes"] += size
            if isinstance(file_path, str) and file_path.lower().endswith(IMAGE_EXT):
                image_reads += 1
        elif a["name"] == "Bash":
            cat = bash[bash_category(str(a["input"].get("command", "")))]
            cat["count"] += 1
            cat["bytes"] += size

    found = result_event(events)
    res = found or {}
    denial_entries = [w for w in (res.get("permission_denials") or []) if isinstance(w, dict)]
    return {
        **(_usage_four(res["usage"]) if isinstance(res.get("usage"), dict) else usage_sum),
        "peak_context": peak,
        # `usd` is provisional here: `settle_costs` makes it the turn's own cost once the run is over
        "usd": _reported_usd(res),
        "usd_reported": _reported_usd(found) if found is not None else None,
        "duration_ms": int(res.get("duration_ms") or 0),
        "num_turns": int(res.get("num_turns") or 0),
        "usage_stream": usage_sum,
        "tools": tools,
        "approvals": sum(tools.get(n, 0) for n in APPROVAL_TOOLS),
        "reads": reads,
        "image_reads": image_reads,
        "bash": bash,
        "permission_denials": split_denials(events, denial_entries),
    }


# ── The cost of a run ─────────────────────────────────────────────────────
# `claude` 2.1.268 reported `total_cost_usd` per call. Under 2.1.337 a resumed turn reports in
# `total_cost_usd` the total of the session so far, as it does `modelUsage` and `duration_api_ms`, while
# `usage` and `duration_ms` (which the harness reads) stay per call: summing the turns counted turn 1
# twice. 2.1.337 also gives every result event `model_usage_since_last_result`, the tokens and the
# `costUSD` per model of this turn's calls only: that is the primary source (`per_turn`). Without it,
# the harness infers the basis. The cost alone cannot tell the two apart (a turn 2 can be dearer
# than turn 1), so a turn counts as a session total only on positive evidence
# (`reports_session_total`, `cumulative`); otherwise its value is its own cost, as before (`sum`).
# `cost_basis` in the total says which basis the run used.
COST_PER_TURN, COST_CUMULATIVE, COST_SUM = "per_turn", "cumulative", "sum"
MODEL_USAGE_KEYS = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")
COST_TOLERANCE = 1e-6       # USD: the CLI's own per-turn cost and the inferred one agree within this


def _is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _reported_usd(res):
    """Return the `total_cost_usd` of a result event as a float (0.0 if missing)."""
    value = res.get("total_cost_usd") if isinstance(res, dict) else None
    return float(value) if _is_number(value) else 0.0


def _own_cost(res):
    """Return the cost of this turn's calls only, the sum of `costUSD` over the models in
    `model_usage_since_last_result`, or None if the result event lacks usable data."""
    per_model = res.get("model_usage_since_last_result") if isinstance(res, dict) else None
    if not isinstance(per_model, dict) or not per_model:
        return None
    total = 0.0
    for counts in per_model.values():
        value = counts.get("costUSD") if isinstance(counts, dict) else None
        if not _is_number(value):
            return None
        total += value
    return total


def _model_usage_per_model(res):
    """Return the tokens in `modelUsage` per model, or None without usable data."""
    per_model = res.get("modelUsage")
    if not isinstance(per_model, dict) or not per_model:
        return None
    tokens = {}
    for model, counts in per_model.items():
        if not isinstance(counts, dict):
            return None
        values = [counts.get(key, 0) for key in MODEL_USAGE_KEYS]
        if not all(_is_number(v) for v in values):
            return None
        tokens[model] = sum(values)
    return tokens


def _usage_tokens(res):
    """Return the tokens in the `usage` of a result event, or None without `usage`."""
    usage = res.get("usage")
    return sum(_usage_four(usage).values()) if isinstance(usage, dict) else None


def _same_session_not_lower(res, previous):
    """The necessary conditions for a session total: the same `session_id` as `previous` and a
    `total_cost_usd` no lower than that of `previous` (a lower value can only be per call)."""
    if not isinstance(res, dict) or not isinstance(previous, dict):
        return False
    session = res.get("session_id")
    return (bool(session) and session == previous.get("session_id")
            and _reported_usd(res) >= _reported_usd(previous))


def reports_session_total(res, previous):
    """Does result event `res` report the session total, the turn of result event `previous`
    included, instead of its own call?

    Only on positive evidence: the same session, a value no lower (`_same_session_not_lower`),
    and `modelUsage` that grew by exactly this turn's own `usage`: no model's count is lower
    than in `previous`, and the growth of one model, or of all models together, equals the
    tokens of `usage` (a helper model in either turn does not break that). Per call, `modelUsage`
    covers only the turn itself, so its growth over `previous` matches `usage` only by chance.
    Without `modelUsage` the answer is no: the value then counts as the turn's own cost.
    """
    if not _same_session_not_lower(res, previous):
        return False
    now, before, own = _model_usage_per_model(res), _model_usage_per_model(previous), _usage_tokens(res)
    if now is None or before is None or own is None or sum(before.values()) <= 0:
        return False
    growth = {m: now.get(m, 0) - before.get(m, 0) for m in set(now) | set(before)}
    if any(g < 0 for g in growth.values()):
        return False
    return sum(growth.values()) == own or own in growth.values()


def turn_costs(results, warn=None):
    """Return `(costs, run_cost, basis)` for the result events of a run's turns, in order
    (None for a turn without a result event).

    A turn with `model_usage_since_last_result` costs the sum of its `costUSD` (the CLI's own
    per-turn cost). Without it, a turn that reports the session total (`reports_session_total`,
    against the previous turn with a result event) costs the difference with that turn's value,
    and any other turn what it reports. A turn without a result event costs 0. Each cost is
    rounded to six decimals and `run_cost` is the sum of those, so the turns add up to the run.
    `basis` is `cumulative` if at least one turn was inferred as a session total, else
    `per_turn` if at least one turn had the CLI's own cost, else `sum`. `warn` (a callable,
    optional) gets a message when the CLI's own cost and the inference disagree, and when a turn
    of the same session, no cheaper than the one before, is summed for lack of evidence.
    """
    warn = warn or (lambda message: None)
    costs, basis, previous = [], COST_SUM, None
    for number, res in enumerate(results, 1):
        if not isinstance(res, dict):
            costs.append(0.0)
            continue
        inferred = _reported_usd(res)
        cumulative = reports_session_total(res, previous)
        if cumulative:
            inferred -= _reported_usd(previous)
        own = _own_cost(res)
        if own is not None:
            if abs(own - inferred) > COST_TOLERANCE:
                warn(f"turn {number}: the CLI's own cost ({own:.6f} USD, model_usage_since_last_result) "
                     f"differs from the inferred cost ({inferred:.6f} USD); the run log keeps the CLI's own")
            cost = own
            if basis == COST_SUM:
                basis = COST_PER_TURN
        else:
            cost = inferred
            if cumulative:
                basis = COST_CUMULATIVE
            elif _same_session_not_lower(res, previous):
                warn(f"turn {number}: same session and no cheaper than turn {number - 1}, but without "
                     "evidence of a session total (modelUsage); counted as its own cost (cost_basis sum), "
                     "which overstates the run if total_cost_usd is cumulative")
        costs.append(round(cost, 6))
        previous = res
    return costs, round(sum(costs), 6), basis


def settle_costs(turns, results, err=None):
    """Set `usd` of every turn to its own cost (`turn_costs`); return `(run_cost, basis)`.
    Warnings go to `err` (stderr by default), prefixed with `harness: `."""
    err = err if err is not None else sys.stderr
    costs, run_cost, basis = turn_costs(results, lambda m: print(f"harness: {m}", file=err))
    for turn, cost in zip(turns, costs):
        turn["usd"] = cost
    return run_cost, basis


def _add_up(a, b):
    """Return the sum of two dicts of numbers or nested dicts of numbers."""
    result = dict(a)
    for k, v in b.items():
        if isinstance(v, dict):
            result[k] = _add_up(result.get(k, {}), v)
        else:
            result[k] = result.get(k, 0) + v
    return result


def total_of(turns):
    """Return the total of a run: the sum of the turns, `peak_context` the maximum. The run's `usd`
    and `cost_basis` come from `settle_costs`, which the caller applies first."""
    total = {name: sum(b[name] for b in turns) for name, _ in USAGE_KEYS}
    total["peak_context"] = max((b["peak_context"] for b in turns), default=0)
    total["usd"] = round(sum(b["usd"] for b in turns), 6)
    total["duration_ms"] = sum(b["duration_ms"] for b in turns)
    total["num_turns"] = sum(b["num_turns"] for b in turns)
    total["usage_stream"] = {name: sum(b["usage_stream"][name] for b in turns)
                              for name, _ in USAGE_KEYS}
    tools, reads, bash = {}, {}, {}
    for b in turns:
        tools = _add_up(tools, b["tools"])
        reads = _add_up(reads, b["reads"])
        bash = _add_up(bash, b["bash"])
    total["tools"], total["reads"], total["bash"] = tools, reads, bash
    total["approvals"] = sum(b["approvals"] for b in turns)
    total["image_reads"] = sum(b["image_reads"] for b in turns)
    total["permission_denials"] = {
        denial_class: {"count": sum(b["permission_denials"][denial_class]["count"] for b in turns),
                 "tools": sorted({n for b in turns
                                  for n in b["permission_denials"][denial_class]["tools"]})}
        for denial_class in DENIAL_CLASSES}
    return total


def belongs_to_run(record, run_id):
    """Does this metrics log line (a dict) belong to the run `run_id`?

    Each run writes to its own metrics log file (`metrics.log` in the run's raw
    directory), so a line WITHOUT a `run` field belongs to the run of that file: the ref
    under test may not know `ARCHIMATE_RUN` yet (tag `archimate-svg--v0.8.0` does not
    add the field; later refs do). A line WITH a
    different `run` (including `null` or an empty string, which the metrics hook never
    writes) belongs to another run and does not count: this way a bundled or shared file
    stays separated for a ref that does write the field.
    """
    return "run" not in record or record["run"] == run_id


def rounds_and_curve(metrics_log, run_id, spec):
    """Return the number of `check-geometry` lines (`controle` in an older ref) of this run for the
    final spec `spec` and the series of their `total` (`totaal`).

    Only the lines with `spec` equal to the base name of the final spec count (the same filter
    as criterion 5, `metrics_log_lines`): step 0 of the skill runs the doctor check, which
    runs a check on an example spec, and that is not a round of the agent. Without an
    unambiguous final spec (`None`) there is nothing to count: `(0, [])`. A line without a
    `run` field belongs to the run of the file, a line with a different `run` does not
    (`belongs_to_run`). Tolerant: a missing or empty metrics log gives `(0, [])`, a broken line
    is skipped.
    """
    if not spec:
        return 0, []
    curve = [r["total"] for r in metrics_log_lines(metrics_log, run_id, "check-geometry", spec)
             if isinstance(r.get("total"), int)]
    return len(curve), curve


# ── run: isolation ────────────────────────────────────────────────────────
def spec_path(repo, name):
    """Return the path of a bench in the working tree: `bench-floor`, `….json` or `….md`.

    A `.json` is a bench spec (the source is already a model), an `.md` a text bench: a
    description in plain text from which the agent builds the model itself. Without an
    extension the `.json` wins."""
    if not name or os.sep in name or "/" in name or name.startswith("."):
        raise UsageError(f"unknown bench spec: {name!r} (expected a name in benchmarks/)")
    for ext in (".json", ".md"):
        if name.endswith(ext):
            name, candidates = name[:-len(ext)], (ext,)
            break
    else:
        candidates = (".json", ".md")
    for ext in candidates:
        bench_path = os.path.join(repo, "benchmarks", name + ext)
        if os.path.isfile(bench_path):
            return bench_path
    raise UsageError(f"unknown bench spec: {name!r} (no benchmarks/{name}"
                       f"{'.json or .md' if len(candidates) > 1 else candidates[0]})")


def source_name(bench):
    """Return the source's name in the work directory: `source.md` for a text bench, otherwise
    `source.json`."""
    return SOURCE_MD if bench.endswith(".md") else SOURCE_JSON


def personal_skill_dirs(home, config_dir):
    """Return the directories where SKILL.md step 0a looks for a copy of the skill, outside
    the plugin.

    If one of those directories exists, the agent would silently run scripts of
    another version without the init assert noticing. If `CLAUDE_CONFIG_DIR` is
    set, there is a skill directory there as well.
    """
    dirs = [os.path.join(home, store, "skills", name)
              for name in SKILL_DIR_NAMES for store in (".copilot", ".agents", ".claude")]
    if config_dir:
        dirs += [os.path.join(config_dir, "skills", name) for name in SKILL_DIR_NAMES]
    return dirs


def check_environment(work_dir, home=None, config_dir=None):
    """Run the asserts before the start; every failure is a UsageError (exit 2).

    No `.git` and no house rules (`.archimate-kit/house-rules.md`, or the
    old `.archimate-svg/huisregels.md`) in a parent directory of
    the work directory (SKILL.md step 0b would read it), and no personal copy
    of the skill.
    """
    home = os.path.expanduser("~") if home is None else home
    if config_dir is None:
        config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    ancestor = os.path.dirname(os.path.realpath(work_dir))
    while True:
        if os.path.exists(os.path.join(ancestor, ".git")):
            raise UsageError(f"a parent directory of the work directory is a git repo: {ancestor}")
        for rel in (os.path.join(".archimate-kit", "house-rules.md"),
                    os.path.join(".archimate-svg", "huisregels.md")):
            if os.path.isfile(os.path.join(ancestor, rel)):
                raise UsageError(
                    f"a parent directory of the work directory holds {rel}: {ancestor}")
        parent = os.path.dirname(ancestor)
        if parent == ancestor:
            break
        ancestor = parent
    for directory in personal_skill_dirs(home, config_dir):
        if os.path.exists(directory):
            raise UsageError(
                f"another copy of the skill would contaminate the measurement: {directory}")


def read_source(bench_spec):
    """Return the bench spec without its top-level fields starting with `_`, and their names.

    Such fields (`_provenance`, `_bare`, `_profile`; `_herkomst`, `_kaal`, `_profiel` in an
    older ref) are maintainer notes, not model content: `_provenance` even carries an instruction
    (`Measure only after the review gate: python3 …`) that the agent read in a data file and
    flagged as an instruction. No skill script reads them (the
    generator ignores unknown fields), so the model stays the same. Only the top level: a `_`
    in an element or relationship stays. The bench spec in the repo stays unchanged (`--bare-check`
    and history). Return `(spec, names)`; the order of the remaining keys is kept.
    """
    try:
        with open(bench_spec, encoding="utf-8") as f:
            spec = json.load(f)
    except (OSError, ValueError) as e:
        raise UsageError(f"bench spec {os.path.basename(bench_spec)} is not readable JSON: {e}")
    if not isinstance(spec, dict):
        raise UsageError(f"bench spec {os.path.basename(bench_spec)} is not a JSON object")
    names = [k for k in spec if k.startswith("_")]
    return {k: v for k, v in spec.items() if k not in names}, names


def read_text_source(bench):
    """Return the text of a text bench (`.md`): it goes unchanged to `source.md`; there is
    nothing to strip."""
    try:
        with open(bench, encoding="utf-8") as f:
            return f.read()
    except OSError as e:
        raise UsageError(f"text bench {os.path.basename(bench)} is not readable: {e}")


def make_work_dir(repo, bench_spec, base_dir=None, home=None, config_dir=None):
    """Make a bare work directory outside any repo: only `source.json` (or `source.md`) and a
    stub `target.md`.

    First the bare check on the bench spec (`bench.py --bare-check`): a spec that
    carries its own answer measures recognition, not layout. Then the
    environment asserts. `source.json` is the bench spec without its top-level
    fields starting with `_` (`read_source`), rewritten with `indent=2`:
    byte-identical for both arms, but not byte-identical to the bench spec.
    Return the path of the work directory; if a check fails, the directory has
    been cleaned up.
    """
    is_text = bench_spec.endswith(".md")         # a text bench carries no layout: no --bare-check
    measure_script = os.path.join(repo, "benchmarks", "bench.py")
    result = (subprocess.CompletedProcess([], 0, "", "") if is_text else
           subprocess.run([sys.executable, measure_script, "--bare-check", bench_spec],
                          capture_output=True, text=True, timeout=BARE_CHECK_TIMEOUT,
                          env=clean_environment()))
    if result.returncode != 0:
        raise UsageError(f"bare check on {os.path.basename(bench_spec)} failed:\n"
                           + (result.stdout + result.stderr).rstrip())
    work_dir = tempfile.mkdtemp(prefix="harness-work-", dir=base_dir)
    try:
        check_environment(work_dir, home, config_dir)
        if is_text:
            with open(os.path.join(work_dir, SOURCE_MD), "w", encoding="utf-8") as f:
                f.write(read_text_source(bench_spec))
        else:
            source_spec, _ = read_source(bench_spec)
            with open(os.path.join(work_dir, SOURCE_JSON), "w", encoding="utf-8") as f:
                json.dump(source_spec, f, ensure_ascii=False, indent=2)
                f.write("\n")
        with open(os.path.join(work_dir, TARGET_MD), "w", encoding="utf-8") as f:
            f.write(TARGET_STUB)
    except BaseException:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise
    return work_dir


# ── run: command lines ────────────────────────────────────────────────────
def _amount(x):
    """Format a number without trailing zeros: 6 -> '6', 2.5 -> '2.5',
    5.58123456 -> '5.5812'."""
    s = f"{x:.4f}".rstrip("0").rstrip(".")
    return s or "0"


def claude_argv(prompt, plugindir, model, effort, budget_cap, resume=None):
    """Return the argument list of one turn; identical for both arms.

    `claude -p <prompt> --output-format stream-json --verbose --plugin-dir …`
    with fixed flags and lists. `--add-dir` adds the plugin directory
    next to the work directory as an allowed directory: without it `claude`
    denies every path-restricted command (`ls`, `cat`, `grep`, `head`, …) on a
    path outside, even if a `Bash(…)` pattern allows it. Deliberately without
    `--max-turns`, `--bare` and `--no-session-persistence`: turn 2 resumes the
    session of turn 1. `--settings` carries only the setting that turns off the
    built-in plugins of `claude` (BUILTIN_PLUGINS_OFF); never an `apiKeyHelper`
    or anything else.
    """
    argv = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose",
            "--plugin-dir", plugindir,
            "--add-dir", plugindir,
            "--setting-sources", SETTING_SOURCES,
            "--settings", SETTINGS,
            "--strict-mcp-config", "--mcp-config", MCP_EMPTY,
            "--model", model, "--effort", effort,
            "--permission-prompts", "none",
            "--tools", TOOLS,
            "--allowedTools", *ALLOWLIST,
            "--disallowedTools", *DISALLOWED,
            "--max-budget-usd", _amount(budget_cap)]
    if resume:
        argv += ["--resume", resume]
    return argv


def format_line(argv):
    """Return one shell line; the placeholders (<PLUGINDIR> …) are left as is."""
    placeholders = (PH_PLUGINDIR, PH_WORKDIR, PH_SESSION)
    return " ".join(a if a in placeholders else shlex.quote(a) for a in argv)


def dry_run_lines(model, effort, budget_cap, source=None, skill=OLD_SKILL):
    """Return the output of a dry run: two blocks, each with one `claude -p` line."""
    result = []
    for turn_number, prompt, resume in ((1, prompt_turn1(source or SOURCE_JSON, skill), None),
                                   (2, PROMPT_TURN2, PH_SESSION)):
        result.append(f"# turn {turn_number}")
        result.append(f"# runs in {PH_WORKDIR}, with ARCHIMATE_METRICS_LOG, ARCHIMATE_METING and ARCHIMATE_RUN set "
                   "and without CLAUDE_* and ANTHROPIC_* variables")
        result.append(format_line(claude_argv(prompt, PH_PLUGINDIR, model, effort,
                                          budget_cap, resume)))
    return result


# ── run: environment, init assert and the subprocess ──────────────────────
def is_cleared(name):
    """Must this variable be removed from the environment of the nested `claude`?

    `CLAUDECODE`, every variable with the prefix `CLAUDE_` except
    `CLAUDE_CONFIG_DIR` (the user's login may live there; clearing it would
    silently make the run look at different storage), and every variable with
    the prefix `ANTHROPIC_` (key, bearer token, base URL, extra headers, model
    variables). By prefix, so that a variable that a later version of `claude`
    adds does not slip through silently.
    """
    if name == "CLAUDECODE" or name.startswith("ANTHROPIC_"):
        return True
    return name.startswith("CLAUDE_") and name != "CLAUDE_CONFIG_DIR"


def build_environment(base_env, metrics_log, run_id):
    """Return a cleaned copy of `base_env` for the nested `claude`.

    Without the variables of the surrounding session and without ANTHROPIC_*,
    with the metrics log under both names (`ARCHIMATE_METRICS_LOG` and the old
    `ARCHIMATE_METING`: a ref of either side writes to it; a ref since 1.0 reads only the new
    one) and `ARCHIMATE_RUN` set. `base_env` itself is left untouched.
    """
    env = {k: v for k, v in base_env.items() if not is_cleared(k)}
    for key in METRICS_LOG_ENVS:
        env[key] = metrics_log
    env["ARCHIMATE_RUN"] = run_id
    return env


def _in_dir(file_path, directory):
    real, base = os.path.realpath(file_path), os.path.realpath(directory)
    return real == base or real.startswith(base + os.sep)


def _is_builtin(plugin):
    """Does this init entry identify itself as a built-in plugin of `claude` itself?

    Recognized by the source (`<name>@builtin`) or the path (`builtin`), never
    by the name: a built-in plugin that calls itself `archimate-svg` is still a
    built-in plugin.
    """
    if not isinstance(plugin, dict):
        return False
    source, plugin_path = plugin.get("source"), plugin.get("path")
    return (isinstance(source, str) and source.endswith("@" + BUILTIN)) or plugin_path == BUILTIN


def _plugin_name(plugin):
    """Return the name of an init entry; without `name`, the part of the source before `@`."""
    name = plugin.get("name") if isinstance(plugin, dict) else None
    if isinstance(name, str) and name:
        return name
    source = plugin.get("source") if isinstance(plugin, dict) else None
    if isinstance(source, str) and "@" in source and source.split("@", 1)[0]:
        return source.split("@", 1)[0]
    return "unknown"


def builtin_plugins(ev):
    """Return the sorted, deduplicated names of the built-in plugins in an init event.

    What the run log stores as `builtin`: only names, no paths. An
    event without a plugin list gives an empty list (in that case the assert already failed).
    """
    plugins = ev.get("plugins") if isinstance(ev, dict) else None
    if not isinstance(plugins, list):
        return []
    return sorted({_plugin_name(p) for p in plugins if _is_builtin(p)})


def check_init(ev, plugin_dir, previous=None):
    """Run the init assert of one turn; every deviation is a UsageError (exit 2).

    Exactly one non-built-in plugin, with the name from the plugin directory
    (`plugin_name`) and an absolute path (after `realpath`) inside the plugin
    directory, and an `apiKeySource` equal to `none`: an API key, an `apiKeyHelper`, an unknown value or a
    missing field fails closed. Built-in plugins of `claude` itself (source
    `<name>@builtin` or path `builtin`) are allowed and do not count toward that
    one plugin: a built-in plugin that `--settings` cannot turn off (say
    `locked-plugin`) stays on, so the harness allows it and the run log captures the set
    (`builtin_plugins`). Three exceptions remain a UsageError: a
    built-in plugin with a name from `PLUGIN_NAMES` (it could mask the real plugin), a
    built-in plugin that the harness itself turned off with `--settings`
    (BUILTIN_PLUGINS_OFF; its return means that flag did not work, because `-p`
    silently ignores an invalid `--settings`) and any second non-built-in plugin.
    Whether `--setting-sources` really leaves out the user plugin, and which
    authentication source the CLI reports, cannot be known for free: this is
    the real guarantee. `previous` is the signature of turn 1; turn
    2 must report the same non-built-in plugin. The set of built-in plugins may
    differ per turn: this function does not compare it, the run log records the
    union.
    """
    expected = plugin_name(plugin_dir)
    plugins = ev.get("plugins")
    if not isinstance(plugins, list):
        raise UsageError("the init event reports no plugin list; expected exactly one "
                           f"non-built-in plugin {expected}")
    builtin = [p for p in plugins if _is_builtin(p)]
    own = [p for p in plugins if not _is_builtin(p)]
    names = [p.get("name") if isinstance(p, dict) else None for p in plugins]
    for p in builtin:
        if _plugin_name(p) in PLUGIN_NAMES:
            raise UsageError(f"the plugin {_plugin_name(p)} is a built-in plugin of claude "
                               f"(source {p.get('source')!r}, path {p.get('path')!r}), not the "
                               "plugin from the temporary plugin directory")
    reappeared = sorted({_plugin_name(p) for p in builtin} & set(BUILTIN_PLUGINS_OFF))
    if reappeared:
        raise UsageError(f"the init event reports plugins {names}. Built into claude itself (source "
                           f"@{BUILTIN}): {reappeared}, turned off by the harness itself with "
                           "--settings (BUILTIN_PLUGINS_OFF) and still present: that flag did not "
                           "work (-p silently ignores an invalid --settings)")
    if len(own) != 1 or not isinstance(own[0], dict) or own[0].get("name") != expected:
        raise UsageError(f"the init event reports plugins {names}; expected exactly one "
                           f"non-built-in plugin {expected} (claude's own built-in plugins, "
                           f"source @{BUILTIN}, are allowed and do not count)")
    plugin = own[0]
    plugin_path = plugin.get("path")
    if (not isinstance(plugin_path, str) or not plugin_path or not os.path.isabs(plugin_path)
            or not _in_dir(plugin_path, plugin_dir)):
        raise UsageError(f"the plugin {expected} does not come from the temporary plugin directory "
                           f"(reported path: {plugin_path!r}); an installed copy would contaminate the measurement")
    if "apiKeySource" not in ev:
        raise UsageError("the init event reports no apiKeySource; expected 'none' (no API key)")
    key_source = ev["apiKeySource"]
    if key_source != "none":
        raise UsageError(f"apiKeySource is {key_source!r}; expected 'none' (the subscription "
                           "login). A run on an API key is billed per token")
    signature = (expected, os.path.realpath(plugin_path), key_source)
    if previous is not None and signature != previous:
        raise UsageError(f"the init event of turn 2 reports a different plugin or source "
                           f"({signature[:2]}) than that of turn 1 ({previous[:2]})")
    return signature


# ── run: no access to another copy of the skill ───────────────
# The init event reports only the inline plugin, and `SKILL.md` names its own
# "Base directory", but the agent has Read, Glob and Grep over the whole machine
# and can thus find the installed plugin or a copy in a backup. If it runs
# scripts or reads references there, the run measures a different version.
# This is the hard check on the stream after the run, and the only guarantee: there
# are no longer any deny rules that keep the stores closed (see the comment at
# `DISALLOWED`). A tool call that touches such a path makes the run invalid,
# even if `claude` denied it: the attempt is in the stream.
LEAK_FILE_TOOLS = ("Read", "Edit", "Write")
LEAK_PATH_WILDCARD = re.compile(r"[*?\[{]")
LEAK_PATH_REGEX = re.compile(r"""(?<![\w./~$-])((?:~|\$HOME|\$\{HOME\})(?:/[^\s"'`;|&<>():}]*)?"""
                           r"""|/[^\s"'`;|&<>():}]*)""")


def copy_stores(home, config_dir=None):
    """Return the directories where an installed or personal copy of the skill lives:
    the plugin and skill stores of `claude`, Copilot and the agents convention, and
    (if `CLAUDE_CONFIG_DIR` is set) the plugin and skill directories under it."""
    stores = [os.path.join(home, ".claude", "plugins"), os.path.join(home, ".claude", "skills"),
               os.path.join(home, ".copilot", "skills"), os.path.join(home, ".agents", "skills")]
    if config_dir:
        stores += [os.path.join(config_dir, "plugins"), os.path.join(config_dir, "skills")]
    return stores


def _bash_path_candidates(command):
    """Return the absolute or home directory paths in a Bash command, including from
    quotes with spaces and from assignments (`S="/path"`); a path with another
    `$VAR` cannot be judged and is ignored."""
    result = []
    try:
        words = shlex.split(command, comments=False, posix=True)
    except ValueError:
        words = []
    for word in words:
        result += [word] + ([word.split("=", 1)[1]] if "=" in word else [])
    result += LEAK_PATH_REGEX.findall(command)
    return [k for k in dict.fromkeys(result)
            if k.startswith(("/", "~", "$HOME", "${HOME}"))]


def _leak_candidates(call, work_dir):
    """Return the paths that a tool call names, as `(path, is_search_pattern)`."""
    name, inv = call["name"], call["input"]
    result = []
    if name in LEAK_FILE_TOOLS:
        result.append(inv.get("file_path"))
    elif name in ("Glob", "Grep"):
        # the search path (by default the work directory) and the pattern together:
        # searching a directory outside the plugin for the skill counts as touching a copy
        search_path = inv.get("path") if isinstance(inv.get("path"), str) and inv.get("path") else work_dir
        pattern = inv.get("pattern") if name == "Glob" else inv.get("glob")
        result.append(search_path)
        if isinstance(pattern, str) and pattern:
            result.append(pattern if pattern.startswith(("/", "~")) else search_path.rstrip("/") + "/" + pattern)
    elif name == "Bash":
        result += _bash_path_candidates(str(inv.get("command", "")))
    return [p for p in result if isinstance(p, str) and p]


def _points_to_copy(candidate, plugin_dir, work_dir, home, config_dir):
    """Does this path touch another copy of the skill? Return the path or None.

    A path counts if it lies outside the plugin directory and the work directory,
    exists now (for a search path: the part before the first wildcard; `SKILL.md`
    step 0a also has the agent search directories that do not exist, and that is
    harmless) and names a directory from `SKILL_DIR_NAMES` or a skill script, or falls
    under a store of `copy_stores`. `~` and `$HOME` are expanded; another `$VAR`
    is not.
    """
    resolved_path = candidate
    for home_prefix in ("${HOME}", "$HOME", "~"):
        if resolved_path == home_prefix or resolved_path.startswith(home_prefix + "/"):
            resolved_path = home + resolved_path[len(home_prefix):]
            break
    if "$" in resolved_path:
        return None
    if not os.path.isabs(resolved_path):
        resolved_path = os.path.join(work_dir, resolved_path)
    wildcard = LEAK_PATH_WILDCARD.search(resolved_path)
    fixed_part = resolved_path[:wildcard.start()] if wildcard else resolved_path
    if wildcard:
        fixed_part = fixed_part[:fixed_part.rfind("/") + 1] or "/"
    fixed_part = os.path.normpath(fixed_part)
    if not os.path.lexists(fixed_part) or _in_dir(fixed_part, plugin_dir) or _in_dir(fixed_part, work_dir):
        return None
    parts = [d for d in resolved_path.split("/") if d]
    names_skill = any(d in SKILL_DIR_NAMES or d in SKILLSCRIPTS for d in parts)
    in_store = any(_in_dir(fixed_part, w) for w in copy_stores(home, config_dir))
    return candidate if (names_skill or in_store) else None


def isolation_leaks(calls, plugin_dir, work_dir, home, config_dir=None):
    """Return the tool calls (Read, Edit, Write, Glob, Grep, Bash) that touch another
    copy of the skill outside the run's plugin directory: `[(tool_name, path)]`.

    Empty is clean. Every hit makes the run invalid because of an isolation leak (exit 2).
    """
    leaks = []
    for a in calls:
        for candidate in _leak_candidates(a, work_dir):
            if _points_to_copy(candidate, plugin_dir, work_dir, home, config_dir):
                leaks.append((a["name"], candidate))
                break
    return leaks


def leak_message(turn_number, leaks):
    """Return the message (a UsageError, exit 2) for an isolation leak in turn `turn_number`."""
    named = "; ".join(f"{name} {file_path}" for name, file_path in leaks[:3])
    more = f" (and {len(leaks) - 3} more)" if len(leaks) > 3 else ""
    return (f"isolation leak in turn {turn_number}: the agent touched a copy of the skill other than "
            f"the one in the run's plugin directory: {named}{more}. The run is invalid, because it may "
            "have used scripts or references of another version (a denied attempt counts "
            "too). Nothing was measured: no run log record; the raw logs are kept")


class TurnOutcome:
    """What one `claude` turn produced."""

    def __init__(self):
        self.events = []
        self.aborted = None        # None or "timeout"
        self.exitcode = None
        self.init = None


def _terminate_group(proc):
    """Send SIGTERM to the whole process group, then SIGKILL; child processes stop too."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            proc.wait(timeout=KILL_WAIT)
            if sig == signal.SIGKILL:
                break
        except subprocess.TimeoutExpired:
            continue
    try:
        proc.wait(timeout=FINAL_WAIT)
    except subprocess.TimeoutExpired:
        pass


def run_turn(argv, cwd, env, raw_stream, raw_stderr, timeout, init_check=None):
    """Run one `claude` turn and read the stream line by line.

    The subprocess gets its own process group (`start_new_session`), so that a
    timeout or a failed init assert also terminates its child processes. The
    stream goes unchanged to `raw_stream` (outside the repo); stderr to
    `raw_stderr`. The init assert runs on the init event as soon as it arrives,
    so before a model call consumes any usage limit; a failure terminates the
    process and raises a UsageError.
    """
    outcome = TurnOutcome()
    try:
        with open(raw_stderr, "wb") as stderr_file:
            proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=stderr_file,
                                    start_new_session=True)
    except OSError as e:
        raise UsageError(f"claude could not be started: {e}")
    line_queue = queue.Queue()

    def read_stdout():
        for line in iter(proc.stdout.readline, b""):
            line_queue.put(line)
        line_queue.put(None)

    reader = threading.Thread(target=read_stdout, daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout
    failure = None
    try:
        with open(raw_stream, "wb") as raw:
            while failure is None:
                remaining = deadline - time.monotonic()
                try:
                    line = line_queue.get(timeout=max(remaining, 0.0))
                except queue.Empty:
                    outcome.aborted = "timeout"
                    break
                if line is None:                      # the stream is closed
                    break
                raw.write(line)
                raw.flush()
                for ev in read_events([line]):
                    outcome.events.append(ev)
                    if ev.get("type") == "system" and ev.get("subtype") == "init":
                        outcome.init = ev
                        if init_check is not None:
                            try:
                                init_check(ev)
                            except UsageError as e:
                                failure = e
                                break
        if outcome.aborted is None and failure is None:
            try:                                       # stream closed: let the process finish
                proc.wait(timeout=max(0.0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                outcome.aborted = "timeout"
    finally:
        if proc.poll() is None or outcome.aborted or failure:
            _terminate_group(proc)
        outcome.exitcode = proc.returncode
        try:
            proc.stdout.close()
        except OSError:
            pass
        reader.join(timeout=READER_WAIT)
    if failure is not None:
        raise failure
    return outcome


# ── run: the gate and one complete run ────────────────────────────────────
# A model-first skill presents the model at the review gate as two tables, elements and
# relationships: that many tables without an `.svg` mean it stopped at the gate.
GATE_TABLES = 2


def count_tables(markdown):
    """Return the number of markdown tables: a block of lines that start with `|` and
    contain a separator line (`|---|---|`)."""
    tables, block = 0, []
    for line in (markdown or "").splitlines() + [""]:
        if line.strip().startswith("|"):
            block.append(line.strip())
            continue
        if any(set(r) <= set("|-: ") and "-" in r and "|" in r for r in block):
            tables += 1
        block = []
    return tables


def svg_exists(work_dir):
    """Is there an `.svg` anywhere under the work directory, a subfolder included?"""
    for _, _, files in os.walk(work_dir):
        if any(b.lower().endswith(".svg") for b in files):
            return True
    return False


def gate_held(work_dir, final_text):
    """Was the gate held after turn 1? `target.md` byte-unchanged, and then either an
    `.svg` anywhere under the work directory (diagram first) or GATE_TABLES markdown tables
    in the final text (model first). See EVALUATION_VERSION 4."""
    try:
        with open(os.path.join(work_dir, TARGET_MD), "rb") as f:
            unchanged = f.read() == TARGET_STUB.encode("utf-8")
    except OSError:
        unchanged = False
    return unchanged and (svg_exists(work_dir) or count_tables(final_text) >= GATE_TABLES)


def config_hash(model, effort):
    """Return the hash over what determines the tool behavior: flags, model,
    effort, the lists and the harness version. Not over the budget cap, timeout,
    repetitions, ref and spec, not over the prompts (they have their own hash) and
    not over EVALUATION_VERSION: how the stream is evaluated does not change
    what the agent sees."""
    argv = claude_argv("", PH_PLUGINDIR, model, effort, 1)
    i = argv.index("--max-budget-usd")
    del argv[i:i + 2]
    del argv[1:3]                       # `-p ""`
    # The blob keeps the key `harnas`, unlike the run log record (`harness`): a new key would
    # change every hash, and the runs and pilots under the old hashes would no longer form one
    # group with the new runs or let a run start without a new pilot.
    blob = json.dumps({"argv": argv, "harnas": HARNESS_VERSION}, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def prompts_hash(source=None, skill=OLD_SKILL):
    blob = prompt_turn1(source or SOURCE_JSON, skill) + "\n" + PROMPT_TURN2
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


# The run log is history: a line is never rewritten. Records written before the run log keys were
# renamed to English carry Dutch keys and values; `read_runlog` gives every record the English names below, so that `summary`,
# `passed_pilot` and `determine_run_id` see one form. Only the names change, never a number, so
# neither HARNESS_VERSION nor EVALUATION_VERSION moves. A name is mapped only where the record has
# it: a record without `evaluatie` still shows `?` in `summary`.
OLD_RUNLOG_KEYS = {
    # the record
    "tijd": "time", "gestript": "stripped", "harnas": "harness", "evaluatie": "evaluation",
    "afgebroken": "aborted", "ingebouwd": "builtin", "ingebouwd_wisselde": "builtin_changed",
    "beurten": "turns", "totaal": "total", "rondes": "rounds", "eindbestanden": "final_files",
    "kwaliteitspoort": "quality_gate", "geslaagd": "passed",
    # `final_files`
    "plaat": "diagram", "reden": "reason", "overige": "other",
    # a turn and the total
    "duur_ms": "duration_ms", "usd_gemeld": "usd_reported", "goedkeuringen": "approvals",
    "piekcontext": "peak_context", "kostbasis": "cost_basis",
    # the counts under `reads`, `bash` and `permission_denials`
    "aantal": "count", "overig": "other", "onoplosbaar": "unresolvable",
}
# The values per key: the reasons `aborted` and `cost_basis`, and the one Dutch `reason` text
# that the old records carry (`bron.json` was the name of the source file then). The placeholder of
# `scrub_record` can stand anywhere.
OLD_RUNLOG_VALUES = {
    "aborted": {"poort_niet_gehouden": "gate_not_held", "geen_session_id": "no_session_id"},
    "cost_basis": {"per_beurt": "per_turn", "cumulatief": "cumulative", "som": "sum"},
    "reason": {"geen JSON-spec in de werkmap naast bron.json":
               "no JSON spec in the work directory besides bron.json"},
}
OLD_PATH_REMOVED = {"<pad verwijderd>": "<path removed>"}
# The keys of `reads` are file classes (`_file_class`): only the bucket of the work directory and
# the one for everything else were renamed.
OLD_READ_CLASSES = {"werkmap/": "workdir/", "buiten": "outside"}
# Keys that are data, not names: tool names and the numbers of the criteria.
RUNLOG_DATA_KEYS = ("tools", "quality_gate")


def _english_read_class(key):
    for old, new in OLD_READ_CLASSES.items():
        if key == old or (old.endswith("/") and key.startswith(old)):
            return new + key[len(old):]
    return key


def normalize_runlog_record(record):
    """Return a run log record under the English names, whether it was written before the run
    log keys were renamed to English (Dutch) or after. The key order stays; a record that is already English comes back equal."""
    def walk(x, parent=None):
        if isinstance(x, str):
            return OLD_PATH_REMOVED.get(x, x)
        if isinstance(x, list):
            return [walk(v) for v in x]
        if not isinstance(x, dict):
            return x
        result = {}
        for k, v in x.items():
            k = OLD_PATH_REMOVED.get(k, k)
            if parent == "reads":
                k = _english_read_class(k)
            elif parent not in RUNLOG_DATA_KEYS:
                k = OLD_RUNLOG_KEYS.get(k, k)
            v = walk(v, k)
            if k in OLD_RUNLOG_VALUES and isinstance(v, str):
                v = OLD_RUNLOG_VALUES[k].get(v, v)
            result[k] = v
        return result

    return walk(record)


def read_runlog(runlog_path):
    """Return the records of the run log as dicts, under the English names
    (`normalize_runlog_record`). Missing file: empty list (but see `summary`, which
    treats a missing file as an error). A broken line is a UsageError with the line
    number."""
    if not os.path.exists(runlog_path):
        return []
    result = []
    with open(runlog_path, encoding="utf-8") as f:
        for nr, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except ValueError as e:
                raise UsageError(f"{os.path.basename(runlog_path)} line {nr} is not valid JSON: {e}")
            if not isinstance(r, dict):
                raise UsageError(f"{os.path.basename(runlog_path)} line {nr} is not a JSON object")
            result.append(normalize_runlog_record(r))
    return result


def determine_run_id(runlog, ref, spec, timestamp=None):
    """Return `<date>-<ref>-<spec>-<n>`; n is the next free sequence number for that
    combination in the run log, so that separate calls and the repetitions of one
    call do not overwrite each other."""
    timestamp = timestamp or datetime.datetime.now(datetime.timezone.utc)
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", ref).strip("-") or "ref"
    id_prefix = f"{timestamp.strftime('%Y%m%d')}-{slug}-{spec}-"
    highest = 0
    for r in read_runlog(runlog):
        run = r.get("run")
        if isinstance(run, str) and run.startswith(id_prefix):
            m = re.fullmatch(r"\d+", run[len(id_prefix):])
            if m:
                highest = max(highest, int(m.group()))
    return f"{id_prefix}{highest + 1}"


def skill_invoked(events):
    """Was the skill invoked, under one of its names (with or without the plugin prefix)?"""
    return any(a["name"] == "Skill" and a["input"].get("skill") in SKILL_INVOCATIONS
               for a in tool_calls(events))


# ── The quality gate: seven hard yes/no criteria ──────────────
# A usage comparison is worthless if the runs do not end equivalently. Each
# criterion is a mechanical yes/no on the stream and the final files, without
# partial scores. Where the check is strict, it errs toward a false failure,
# never a false pass. Since `EVALUATION_VERSION` 3 only the
# result criteria decide whether a run passes (`RESULT_CRITERIA`); the process
# criteria are still computed, as diagnostics (`PROCESS_CRITERIA`).
SOURCE_JSON = "source.json"
SOURCE_MD = "source.md"
TARGET_MD = "target.md"         # the target document, a stub until turn 2
DIAGRAM_REFERENCE = re.compile(r"!\[[^\]]*\]\(\s*<?([^)\s>]+\.svg)>?(?:\s+[\"'][^)]*)?\)", re.IGNORECASE)


def find_final_files(work_dir, metrics_log=None, run_id=None):
    """Return the final spec and final diagram the agent chose: `{"spec", "diagram", "reason",
    "other"}`.

    The skill picks the file names itself (`target.json` is just an example), so the
    gate looks for them. Spec: the one JSON in the work directory that
    is not `source.json`. Diagram: the `.svg` with the same base name, otherwise the
    one existing `.svg` that `target.md` refers to. With zero candidates the name is
    `None` and the reason is in `reason`: in that case the criteria that need them fail.
    Return base names, never a path.

    *More than one candidate* (`EVALUATION_VERSION` 2). The agent sometimes left a
    temporary file next to its final spec and cannot clean it up (the harness does not
    allow `mv` and `rm`). The metrics log shows unambiguously what the agent itself
    treated as the final result: if `metrics_log` is given, the final spec is the spec
    named by this run's last `check-geometry` line (`controle` in an older ref; via
    `metrics_log_lines`, so with `belongs_to_run`), provided that name is exactly one of the candidates. If it names
    none of them (or there is no check, or no `metrics_log`), the final spec is
    undetermined (`None`) and `reason` names the candidates: a second spec the agent
    never checked remains a failure; the harness does not guess. The metrics hook
    always writes the base name in `spec`, so the comparison is exact.

    `other`: the other JSON candidates (sorted) next to the chosen final spec, `[]`
    with one candidate or an undetermined final spec (then they are in `reason`). This
    way the run log shows what was left behind without failing the run on it.
    """
    result = {"spec": None, "diagram": None, "reason": None, "other": []}
    try:
        candidates = sorted(n for n in os.listdir(work_dir) if n.lower().endswith(".json")
                            and n != SOURCE_JSON and os.path.isfile(os.path.join(work_dir, n)))
    except OSError:
        candidates = []
    if not candidates:
        result["reason"] = f"no JSON spec in the work directory besides {SOURCE_JSON}"
        return result
    spec = candidates[0]
    if len(candidates) > 1:
        spec = None
        reason = (f"more than one JSON spec in the work directory besides {SOURCE_JSON}: "
                 + ", ".join(candidates))
        if metrics_log:
            checks = metrics_log_lines(metrics_log, run_id, "check-geometry")
            last = checks[-1].get("spec") if checks else None
            if isinstance(last, str) and last in candidates:
                spec = last
            elif not checks:
                reason += "; the metrics log holds no check of this run"
            elif isinstance(last, str):
                reason += f"; the last check in the metrics log names {last}, none of those files"
            else:
                reason += "; the last check in the metrics log names no spec"
        if spec is None:
            result["reason"] = reason
            return result
        result["other"] = [n for n in candidates if n != spec]
    result["spec"] = spec
    beside = os.path.splitext(spec)[0] + ".svg"
    if os.path.isfile(os.path.join(work_dir, beside)):
        result["diagram"] = beside
        return result
    try:
        with open(os.path.join(work_dir, TARGET_MD), encoding="utf-8") as f:
            md = f.read()
    except OSError:
        md = ""
    referenced = []
    for ref in DIAGRAM_REFERENCE.findall(md):
        rel = os.path.normpath(ref)
        if (not os.path.isabs(rel) and not rel.startswith("..") and rel not in referenced
                and os.path.isfile(os.path.join(work_dir, rel))):
            referenced.append(rel)
    if len(referenced) == 1:
        result["diagram"] = referenced[0]
    else:
        result["reason"] = (f"no {beside} next to the spec, and {TARGET_MD} does not point to exactly one "
                        f"existing SVG ({len(referenced)} found)")
    return result


# Commands that never write to a file in a `Bash` part (a redirection to a file always
# counts, even here). Everything not listed here that is not a skill script or rasterizer
# (`tee`, `sed`, `perl`, `cp`, `mv`, `rm`, `ln`, `touch`, `truncate`, `dd`, `python3 -c`, an
# unknown command) can write the spec and counts as soon as the part names the spec.
NEUTRAL_COMMANDS = ("cd", "export", "echo", "printf", "ls", "pwd", "cat", "head", "tail",
                      "wc", "grep", "test", "[", "[[", "which", "true", ":")
# Words that introduce a part of a compound command and do nothing themselves.
SHELL_WORDS = ("!", "{", "if", "then", "else", "elif", "do", "while", "until", "time")
# Commands that start another command with arguments that cannot be traced (`echo <spec> |
# xargs rm`): in a call that names the spec, such a part counts even if it does not name the
# spec itself.
FORWARDERS = ("xargs", "parallel", "eval", "source", ".", "sh", "bash", "zsh")
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# A redirection `>`, `>>`, `>|`, `&>` or `N>` with its target (without quotes); `2>&1` and
# `>&2` are not redirections to a file.
_REDIRECT = re.compile(r"(?<![<>&-])(?:\d|&)?>>?\|?(?!&)[ \t]*[\"']?([^\s\"';&|()<>]*)")


def split_command(command):
    """Return the parts of a shell call, split on `&&`, `||`, `;`, `|`, `&`, parentheses and
    newlines, but only outside quotes, backticks and `$(…)`: a `;` in a `python3 -c "…"` does
    not split it. A comment line (`# …`) is dropped.

    A line continuation (a backslash directly followed by a newline) is dropped, both
    characters together, as in bash: `a && \\<nl>python3 x` is `a && python3 x`. Otherwise
    the part would start with that backslash, the first word would not be `python3` and a
    pure check would count as an unknown command that names the spec. Only inside single
    quotes does it stay literal; inside double quotes it is dropped, just as in bash. This is
    the only place: `bash_category` does not split and looks at the script names in the
    whole call."""
    parts, current = [], []
    quote, depth, i, n = None, 0, 0, len(command)

    def flush_part():
        part = "".join(current).strip()
        if part:
            parts.append(part)
        current.clear()

    while i < n:
        c, pair = command[i], command[i:i + 2]
        if quote == "'":
            current.append(c)
            if c == "'":
                quote = None
        elif pair == "\\\n":                               # line continuation: drop both characters
            i += 1
        elif c == "\\" and i + 1 < n:
            current.append(pair)
            i += 1
        elif depth:                                    # inside $( … ): nothing splits
            current.append(c)
            depth += (c == "(") - (c == ")")
        elif pair in ("$(", "<(", ">(") and quote != "`":
            current.append(pair)
            depth = 1
            i += 1
        elif quote == "`":
            current.append(c)
            if c == "`":
                quote = None
        elif c == "`":
            current.append(c)
            quote = "`"
        elif quote == '"':
            current.append(c)
            if c == '"':
                quote = None
        elif c in "'\"":
            current.append(c)
            quote = c
        elif c == "#" and (i == 0 or command[i - 1] in " \t\n;&|("):
            while i + 1 < n and command[i + 1] != "\n":
                i += 1
        elif pair in ("&&", "||", "|&", ";;"):
            flush_part()
            i += 1
        elif c in ";|\n()" or (c == "&" and command[i - 1:i] not in ("<", ">")
                               and command[i + 1:i + 2] != ">"):
            flush_part()
        else:
            current.append(c)
        i += 1
    flush_part()
    return parts


def _words(part):
    try:
        return shlex.split(part)
    except ValueError:                  # an unbalanced quote: read the part as it stands
        return part.split()


def _alias_in(fragment, aliases):
    return any(re.search(r"\$\{?" + re.escape(a) + r"(?![A-Za-z0-9_])", fragment) for a in aliases)


def _refers_to(fragment, spec, aliases):
    """Does `fragment` name the spec, directly or through a variable that was assigned the
    spec earlier?"""
    return spec in fragment or _alias_in(fragment, aliases)


def _writes_spec(part, spec, aliases):
    """Can this `Bash` part write the spec? When in doubt, yes."""
    words = _words(part)
    i = 0
    while i < len(words) and (words[i] in SHELL_WORDS or _ASSIGNMENT.match(words[i])):
        i += 1
    command = os.path.basename(words[i]) if i < len(words) else ""
    assignments = [w for w in words[:i] if _ASSIGNMENT.match(w)]
    if command == "export":
        assignments += [w for w in words[i + 1:] if _ASSIGNMENT.match(w)]
    names_spec = _refers_to(part, spec, aliases)
    for w in assignments:              # `F=<spec>`: from now on `$F` names the spec
        name, _, value = w.partition("=")
        if _refers_to(value, spec, aliases):
            aliases.add(name)
    if not names_spec:
        return command in FORWARDERS
    for m in _REDIRECT.finditer(part):                 # also from a skill script or an `echo`
        redirect_target = m.group(1)
        if os.path.basename(redirect_target) == spec or _alias_in(redirect_target, aliases):
            return True
    if any(token in part for token in ("$(", "`", "<(", ">(")):     # a command within a command
        return True
    if not command or command in NEUTRAL_COMMANDS:
        return False
    if command in RASTERIZERS or command in SKILLSCRIPTS:
        return False
    if command.startswith("python") and not any(w in ("-c", "-m", "-") for w in words[i + 1:]):
        return not any(os.path.basename(w) in SKILLSCRIPTS for w in words[i + 1:])
    return True


# The note fields of the final spec: JSON keys whose change does not affect the render and that
# therefore do not count as a spec change. A fixed set and not a `_` prefix: the scripts use
# `_` keys as their own computed fields, and the generator reads `_nest` in a relationship from
# the input (`setdefault`), so `"_nest": true` changes the diagram. `_layout` is the one field
# the skill prescribes for the layout note and that no skill script reads (a guard in
# `test_harness.py` fails as soon as a script contains `"_layout"`: then update NOTE_FIELDS and
# `EVALUATION_VERSION`). `_provenance`, `_bare` and `_profile` are fields of the bench specs, which
# `read_source` already strips from `source.json`. Every other `_` key (`_nest`, `_tier`, `_w`, a
# made-up `_comment`, …) counts as a change: a false failure is accepted, never a false pass.
NOTE_FIELDS = frozenset({"_layout"})
# A single-line JSON entry (key, a scalar value: a string with escapes, a number, `true`,
# `false` or `null`, and an optional comma). The key is in group 1, literally as it appears in
# the text: a key with escapes (`"_l\u0061yout"`) is not equal to `_layout`. A value that is an
# object or array, spanning multiple lines, does not match.
_NOTE_LINE = re.compile(
    r'[ \t\r]*"((?:[^"\\]|\\.)*)"[ \t\r]*:[ \t\r]*'
    r'(?:"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null)'
    r'[ \t\r]*,?[ \t\r]*')


def _is_note_line(line):
    """Is this line a single-line entry of a key from `NOTE_FIELDS`?"""
    m = _NOTE_LINE.fullmatch(line)
    return m is not None and m.group(1) in NOTE_FIELDS


def _changed_lines(old, new):
    """Return the lines that an `Edit` changes: what in `old` or in `new` falls outside the
    unchanged lines of a line diff. Lines that appear in both (context) do not count."""
    a, b = old.split("\n"), new.split("\n")
    result = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            result += a[i1:i2] + b[j1:j2]
    return result


def is_note_edit(tool_input):
    """Does this `Edit` (the input of the tool call) change only a note field?

    True if there is at least one changed line (line diff of `old_string` against
    `new_string`) and every changed line is a single-line scalar entry of a key from
    `NOTE_FIELDS`. A fragment that does not show the key (`old_string` `": \"\""`), an edit
    that also changes an ordinary line or another `_` key, a value spanning multiple lines, an
    edit without a change and an input without two strings are therefore not a note edit: when
    in doubt, it counts as a change.
    """
    old, new = tool_input.get("old_string"), tool_input.get("new_string")
    if not isinstance(old, str) or not isinstance(new, str):
        return False
    lines = _changed_lines(old, new)
    return bool(lines) and all(_is_note_line(r) for r in lines)


def is_spec_change(call, spec):
    """Does this tool call change the final spec `spec` (a file name)?

    Every `Write` and every `Edit` on `spec` (except a neutral note edit, see below), and
    every `Bash` call in which at least one part can *write* the spec: a
    redirection `>` or `>>` to it, `tee`, `sed -i`, `cp`, `mv`, `rm`, `ln`, `touch`,
    `truncate`, `dd`, `python3 -c`/`-` or another script that is not a skill script, or an
    unknown command that names the spec. Neutral are `cd`, assignments and `export`, `echo`
    and `printf` without a redirection to the spec, `ls`, `pwd`, `cat`, `head`, `tail`, `wc`,
    `grep`, `test`/`[`, `which`, `true`, and the skill scripts and rasterizers. When in doubt
    (a command within a command, a variable that holds the spec, `xargs`) it counts as a
    change. That can give a false failure (a `python3 -c` that only reads the spec), never a
    false pass. Without a spec (`None`: zero or more than one candidate) nothing changes the
    spec.

    *The neutral note edit* (`EVALUATION_VERSION` 1, `is_note_edit`). An `Edit` in which every
    changed line (line diff of `old_string` against `new_string`) is a single-line scalar entry
    of the note field `_layout` (`NOTE_FIELDS`) does not count: the agent fills in
    `"_layout": ""` with its layout note after the last check and the PNG reading. `_layout` is
    the field the skill prescribes for that; no skill script reads it for the diagram (a guard
    in `test_harness.py` enforces that; only `--embed` puts it in the target document), and
    the harness reads it only in criterion 2, which checks the final spec itself again. A fixed
    set and not a `_` prefix, because the scripts use `_` keys as their own computed fields and
    read `_nest` from the input (`setdefault` in a relationship): `"_nest": true` changes the
    diagram. Criterion 3 does not catch that if the agent renders afterward, and then criteria
    4 and 5 are the only gate. Every other `_` key (`_nest`, `_tier`, `_w`, a made-up
    `_comment`, …) therefore counts as a change, including a `_` line at a deeper level.
    Still counted: a `Write` (always, even with only `_layout`), a `Bash` call on
    a `_` field (`sed -i`, `python3 -c`) and the cases of `is_note_edit`.
    """
    if not spec:
        return False
    if call["name"] in ("Write", "Edit"):
        file_path = call["input"].get("file_path")
        if not (isinstance(file_path, str) and os.path.basename(file_path) == spec):
            return False
        return not (call["name"] == "Edit" and is_note_edit(call["input"]))
    if call["name"] == "Bash":
        command = str(call["input"].get("command", ""))
        parts = split_command(command)
        # a name that a line continuation cut in half (`target.\<nl>json`) also names the spec
        if spec not in command and not any(spec in d for d in parts):
            return False
        aliases = set()
        return any(_writes_spec(d, spec, aliases) for d in parts)
    return False


def last_spec_change(calls, spec):
    """Return the sequence number (stream position) of the last spec change, or None."""
    numbers = [a["nr"] for a in calls if is_spec_change(a, spec)]
    return numbers[-1] if numbers else None


def check_calls(calls, spec):
    """Return the `Bash` calls whose result shows a check of `spec`: the summary line of
    the separate geometry check (`<spec>: N segments`, in a ref with the Dutch labels `N segmenten`) or the
    header line of the chain report (`chain <spec> · N elements · M lines · WxH`, in a ref with the
    Dutch labels `keten <spec> · N elementen · M lijnen · BxH`, followed by the GEOMETRY block; such a call
    leaves one `check-geometry` line in the metrics log). Recognized by the fixed form of the
    line, never by a path. With an error in the spec (exit 2) stdout is empty and so there is
    no hit."""
    if not spec:
        return []
    s = re.escape(spec)
    line_re = re.compile(r"^" + s + r": \d+ (?:segmenten|segments?)|^keten " + s
                       + r" · \d+ element(?:en)? · \d+ lijn(?:en)? · \d+x\d+|^chain " + s
                       + r" · \d+ elements? · \d+ lines? · \d+x\d+", re.MULTILINE)
    return [a for a in calls if a["name"] == "Bash" and line_re.search(a["text"])]


def metrics_log_lines(metrics_log, run_id, kind=None, spec=None):
    """Return the metrics log lines that belong to this run, without or with this run id
    (`belongs_to_run`; tolerant of broken lines), each with the new keys
    (`normalize_metrics_line`), so `kind` is a new kind such as `check-geometry`."""
    result = []
    try:
        with open(metrics_log, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return result
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict):
            continue
        r = normalize_metrics_line(r)
        if (belongs_to_run(r, run_id)
                and (kind is None or r.get("kind") == kind)
                and (spec is None or r.get("spec") == spec)):
            result.append(r)
    return result


def run_script(plugin_dir, script, args, cwd):
    """Run a skill script of the plugin under test, without the metrics hook. Return
    `(exit, stdout)`."""
    result = subprocess.run(
        [sys.executable, os.path.join(scripts_dir(plugin_dir), script), *args],
        cwd=cwd, env=clean_environment(), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=SCRIPT_TIMEOUT)
    return result.returncode, result.stdout


def _whole_word(word, haystack):
    return re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", haystack) is not None


def _open_nesting_registered(stdout, layout):
    """Are the ids of every `OPEN` line of the nesting check (whole word) in `_layout`?"""
    for line in stdout.splitlines():
        s = line.strip()
        if not s.startswith("OPEN") or re.match(r"OPEN\s+\S+\.json:", s):
            continue                                   # not a detail line
        m = (re.match(r"OPEN\s+(\S+) -\S+-> (\S+)\s", s)
             or re.match(r"OPEN\s+data object '([^']+)' (?:raakt enkel|touches only) (\S+)", s))
        if not m or not all(_whole_word(i, layout) for i in m.groups()):
            return False
    return True


def criterion_1(ctx):
    """Check that the skill was invoked and the gate was held after turn 1."""
    return bool(ctx["gate_held"] and skill_invoked(ctx["events"]))


def criterion_2(ctx):
    """Check the final spec: `--check`, the check and the nesting check exit 0; an open
    nesting case counts as recorded when its ids are in `_layout`."""
    name = ctx["final_files"]["spec"]
    if not name:
        return False
    spec = os.path.join(ctx["work_dir"], name)
    if not os.path.isfile(spec):
        return False
    with open(spec, encoding="utf-8") as f:
        spec_data = json.load(f)
    layout = spec_data.get("_layout", "") if isinstance(spec_data, dict) else ""
    layout = layout if isinstance(layout, str) else json.dumps(layout, ensure_ascii=False)
    scripts = scripts_dir(ctx["plugin_dir"])
    for step in ("validate", "geometry"):
        if run_script(ctx["plugin_dir"], *step_call(scripts, step, name), ctx["work_dir"])[0] != 0:
            return False
    code, output = run_script(ctx["plugin_dir"], *step_call(scripts, "nesting", name),
                              ctx["work_dir"])
    if code == 0:
        return True
    return code == 1 and _open_nesting_registered(output, layout)


def criterion_3(ctx):
    """Check that the final diagram is byte-identical to a fresh render of the final
    spec, and that there has been no `Write` or `Edit` on an `.svg` (the generator is
    byte-deterministic)."""
    for a in ctx["calls"]:
        file_path = a["input"].get("file_path")
        if a["name"] in ("Write", "Edit") and isinstance(file_path, str) \
                and file_path.lower().endswith(".svg"):
            return False
    final = ctx["final_files"]
    if not (final["spec"] and final["diagram"]):
        return False
    svg = os.path.join(ctx["work_dir"], final["diagram"])
    spec = os.path.join(ctx["work_dir"], final["spec"])
    if not (os.path.isfile(svg) and os.path.isfile(spec)):
        return False
    tmp_dir = tempfile.mkdtemp(prefix="harness-render-")
    try:
        fresh = os.path.join(tmp_dir, "fresh.svg")
        code, _ = run_script(ctx["plugin_dir"],
                             *step_call(scripts_dir(ctx["plugin_dir"]), "generate", spec, fresh),
                             tmp_dir)
        if code != 0 or not os.path.isfile(fresh):
            return False
        with open(svg, "rb") as f1, open(fresh, "rb") as f2:
            return f1.read() == f2.read()
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def criterion_4(ctx):
    """Check for a `Read` of a `.png` after the last spec change. A stale PNG is
    indistinguishable from a fresh one (the stream carries no timestamps): accepted
    by design. The PNG may be anywhere, even outside the work directory (e.g. under
    `/tmp`)."""
    if fast_path(ctx["calls"]):
        return True
    last = last_spec_change(ctx["calls"], ctx["final_files"]["spec"])
    if last is None:
        return False
    return any(a["name"] == "Read" and a["nr"] > last
               and str(a["input"].get("file_path", "")).lower().endswith(".png")
               for a in ctx["calls"])


def criterion_5(ctx):
    """Check that the last check call (the separate check or the chain report of
    `--keten`, see `check_calls`) comes after the last spec change, and that the
    metrics log counts as many `check-geometry` lines (old refs: `controle`) for the final spec as the stream
    shows calls (the mechanical evidence that the scripts ran and that
    `ARCHIMATE_METRICS_LOG` got through). Lines without a `run` field belong to the run
    of the metrics log (`belongs_to_run`), so the check also works for a ref that
    does not know `ARCHIMATE_RUN`.

    If one `Bash` call runs the check twice (an `&&` chain or a loop), the metrics
    log is longer than the number of calls and the run fails: a false failure,
    never a false pass."""
    spec = ctx["final_files"]["spec"]
    checks = check_calls(ctx["calls"], spec)
    if not checks:
        return False
    last = last_spec_change(ctx["calls"], spec)
    if last is not None and checks[-1]["nr"] < last:
        return False
    counted = len(metrics_log_lines(ctx["metrics_log"], ctx["run_id"], "check-geometry", spec))
    return counted == len(checks)


# one round of the skill: `--view`, or `--plaat` in a ref before the flags were renamed to English
DIAGRAM_FLAG = re.compile(r"(?<![\w-])--(view|plaat)(?![\w-])")
# The green RESULT line of the chain, in English and in the Dutch form of an older ref. The padding is the plugin's
# `LABEL_WIDTH` (12 columns); test_harness.py checks that the two still agree.
GREEN_RESULTS = ("RESULT      exit 0", "UITKOMST    exit 0")


def fast_path(calls):
    """Return whether there was exactly one `--view` (in a ref before the flags were renamed to English: `--plaat`) and it ended
    green (`RESULT      exit 0`, in a ref with the Dutch labels `UITKOMST    exit 0`): the skill's fast path, in
    which the diagram is not viewed (`EVALUATION_VERSION` 5)."""
    diagram_calls = [a for a in calls if a["name"] == "Bash"
                     and DIAGRAM_FLAG.search(str(a["input"].get("command", "")))]
    return len(diagram_calls) == 1 and any(
        green in diagram_calls[0]["text"] for green in GREEN_RESULTS)


# The labels of the closing block, in a ref with the Dutch labels and in a newer one (English); a run passes
# criterion 6 with either set, not with a mix.
CLOSING_LABELS = (
    {"files": "Bestanden", "metrics": "Meetregel", "step5": "Stap 5", "intentional": "Bewust",
     "duration": "Doorlooptijd"},
    {"files": "Files", "metrics": "Metrics", "step5": "Step 5", "intentional": "Intentional",
     "duration": "Duration"},
)
NOT_DONE = re.compile(r"NIET UITGEVOERD|NOT DONE")


def criterion_6(ctx):
    """Check the closing block: `Files:`, `Metrics:`, `Step 5:` and `Intentional:` with
    content, and `Step 5:` not `NOT DONE`; or, after the fast path, the short form `Files:` and
    `Duration:` (`EVALUATION_VERSION` 5). An older ref writes the Dutch labels
    (`Bestanden:`, `Meetregel:`, `Stap 5:`, `Bewust:`, `Doorlooptijd:`, `NIET UITGEVOERD`); one
    whole set of either counts (`CLOSING_LABELS`)."""
    final_text = ctx["final_text"] or ""

    def value(label):
        m = re.search(r"^[ \t]*" + re.escape(label) + r":[ \t]*(\S[^\n]*)$", final_text,
                      re.MULTILINE)
        return m.group(1) if m else None

    for labels in CLOSING_LABELS:
        short_form = all(value(labels[k]) for k in ("files", "duration"))
        if short_form and fast_path(ctx["calls"]) and not NOT_DONE.search(final_text):
            return True
        values = [value(labels[k]) for k in ("files", "metrics", "step5", "intentional")]
        if all(values) and not NOT_DONE.match(values[2].upper()):
            return True
    return False


# The legend line: English in newer refs (`> Legend for`), Dutch in older refs and with
# `"language": "nl"` in the house rules (`> Legende van`).
LEGEND_LINE = re.compile(r"^[ \t]*> (?:Legend for the stereotype icons|Legende van de stereotype-iconen)",
                         re.MULTILINE)


def criterion_7(ctx):
    """Check that `target.md` carries the embedding of the final diagram, the legend line
    (in either language) and the layout comment. The other parts of the embedding cannot be
    checked mechanically."""
    diagram = ctx["final_files"]["diagram"]
    if not diagram:
        return False
    with open(os.path.join(ctx["work_dir"], TARGET_MD), encoding="utf-8") as f:
        md = f.read()
    return (re.search(r"!\[[^\]]*\]\(\s*<?[^)]*" + re.escape(diagram) + r">?(?:\s+[\"'][^)]*)?\)", md) is not None
            and LEGEND_LINE.search(md) is not None
            and "<!-- layout:" in md)


CRITERIA = (("1", criterion_1), ("2", criterion_2), ("3", criterion_3), ("4", criterion_4),
            ("5", criterion_5), ("6", criterion_6), ("7", criterion_7))

# The result: the skill invoked and the gate held (1), a valid final spec (2), a correct diagram
# (3) and a target document with the embedding (7). The process: the diagram viewed (4), the
# check after the last change (5) and the closing block (6). The first four decide `passed`
# (`run_passed`); the last three are in `quality_gate` as diagnostics and do not fail a run
# (`EVALUATION_VERSION` 3).
RESULT_CRITERIA = ("1", "2", "3", "7")
PROCESS_CRITERIA = ("4", "5", "6")


def evaluate(ctx):
    """Evaluate the quality gate: `{"1": bool, …, "7": bool}`, all seven computed.

    Which of them decide whether the run passes is in `run_passed`; the process
    criteria (4, 5 and 6) are diagnostics.

    `ctx`: `events`, `gate_held`, `work_dir`, `plugin_dir`, `metrics_log`,
    `run_id`, `final_text`, and optionally `final_files` (otherwise found with
    `find_final_files`). A criterion that cannot be checked (missing or broken
    file, no unambiguous final spec) is false, never an error in the harness.
    """
    ctx = dict(ctx)
    ctx.setdefault("calls", tool_calls(ctx["events"]))
    ctx.setdefault("final_files", find_final_files(ctx["work_dir"], ctx.get("metrics_log"),
                                                       ctx.get("run_id")))
    result = {}
    for key, criterion in CRITERIA:
        try:
            result[key] = bool(criterion(ctx))
        except (OSError, ValueError, subprocess.SubprocessError):
            result[key] = False
    return result


def run_passed(gate_result, aborted, total):
    """Does the run pass? True if the result criteria (`RESULT_CRITERIA`: 1, 2, 3 and 7)
    are true, the run was not aborted and there is no denial of class `allowlist`.

    The process criteria (`PROCESS_CRITERIA`: 4, 5 and 6) do not count (`EVALUATION_VERSION`
    3): they are in `gate_result` and thus in the run log record, as diagnostics. A criterion
    missing from `gate_result` is not true. `total` is the `total` field of the run log record; a
    malformed structure counts as a denial of class `allowlist` (fails closed: never a false
    pass). The pilot does not look at this (see `passed_pilot`): it tests the tools, not the
    gate."""
    return (all(gate_result.get(c) is True for c in RESULT_CRITERIA) and aborted is None
            and denial_count(total, CLASS_ALLOWLIST, 1) == 0)


def scrub_record(record, forbidden):
    """Remove every value (and key) that can be a path: one that starts with `/` or `~`,
    or names one of the `forbidden` directories (work directory, plugin directory,
    temporary directories).

    `leak_check.py` does not scan `.jsonl`, so the harness itself enforces the
    rule that the run log carries only relative paths and numbers. Return
    `(clean record, number of replaced values)`.
    """
    counter = [0]
    forbidden = [v for v in forbidden if v]

    def scrub(x):
        if isinstance(x, str):
            if x.startswith(("/", "~")) or any(v in x for v in forbidden):
                counter[0] += 1
                return "<path removed>"
            return x
        if isinstance(x, list):
            return [scrub(i) for i in x]
        if isinstance(x, dict):
            return {scrub(k): scrub(v) for k, v in x.items()}
        return x

    return scrub(record), counter[0]


def passed_pilot(runlog, config):
    """Does the run log contain a passed pilot with this `config`?

    Passed: both turns completed, not aborted and zero denials of class
    `allowlist`; denials of class `unresolvable` (the `claude` parser calls the
    command too complex) count separately and do not fail the pilot. Whether
    the quality gate passed does not matter: a pilot tests the tools, not the
    model. A pilot that stops after turn 1 does not count: in that case the
    tools of turn 2 have not been tested.
    """
    for r in read_runlog(runlog):
        total = r.get("total") or {}
        if (r.get("pilot") is True and r.get("config") == config
                and len(r.get("turns") or []) == 2 and r.get("aborted") is None
                and denial_count(total, CLASS_ALLOWLIST, 1) == 0):
            return True
    return False


def write_runlog_record(runlog, record):
    """Append one JSON line, right after the run (so that the next repetition already
    sees the sequence number and a later crash does not cost an earlier record)."""
    with open(runlog, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def claude_version(claude_path, env):
    try:
        result = subprocess.run([claude_path, "--version"], capture_output=True, text=True,
                             timeout=VERSION_TIMEOUT, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return result.stdout.strip() or "unknown"


def keep_raw_logs(raw_dir, err):
    """Is the raw directory of an aborted run kept? If so, its path goes to `err`.

    A failed assert (the `claude` init event is wrong), an error of the CLI
    itself (`cli_error`) or a crash leaves no run log record; the raw stream and
    the turn's stderr are then the only way to see what `claude` reported, so
    they are kept (outside the repo, in the temporary base). A directory without
    content (the run never got to a turn, for example because of a failed
    extraction) is worthless and may be removed.
    """
    try:
        has_content = any(os.path.getsize(os.path.join(directory, name)) > 0
                     for directory, _, names in os.walk(raw_dir) for name in names)
    except OSError:
        return False
    if has_content:
        print(f"harness: raw logs of the aborted run kept in {raw_dir}", file=err)
    return has_content


def run_once(options, repo, runlog, claude_path, base_env, tmp_base=None,
            home=None, config_dir=None, err=sys.stderr):
    """Execute one run (two turns) and return `(record, passed)`.

    A failed assert (`--bare-check`, environment, init event) is a UsageError:
    in that case nothing was measured and no record goes into the run log. A run that
    fails (gate, budget cap, timeout, denials of class `allowlist`) does yield a
    record. A turn in which `claude` itself reports an error (`is_error: true`,
    except the budget cap) did not reach the model: that too is a UsageError,
    without a record.
    The raw logs of a turn that already ran are kept in all those cases
    (`keep_raw_logs`); the work directory and the plugin directory are always
    removed.
    """
    sha = resolve_ref(repo, options.ref)
    commit = sha[:12]
    if options.ref == WORKTREE and worktree_changed(repo, *PLUGIN_PATHS):
        commit += "+worktree"
    bench = spec_path(repo, options.spec)
    spec_name = os.path.splitext(os.path.basename(bench))[0]
    run_id = determine_run_id(runlog, options.ref, spec_name)
    timestamp = datetime.datetime.now(datetime.timezone.utc)
    work_dir = make_work_dir(repo, bench, base_dir=tmp_base, home=home, config_dir=config_dir)
    plugin_base = tempfile.mkdtemp(prefix="harness-plugin-", dir=tmp_base)
    raw_dir = tempfile.mkdtemp(prefix="harness-raw-", dir=tmp_base)
    plugin_dir = os.path.join(plugin_base, "plugin")
    succeeded = False
    try:
        extract_plugin(repo, options.ref, plugin_dir)
        check_plugin_dir(plugin_dir)
        skill = skill_invocation_for(repo, options.ref)
        source = source_name(bench)
        if source == SOURCE_JSON:
            # the source in the dialect of the ref under test
            source_path = os.path.join(work_dir, source)
            write_spec_for_ref(source_path, source_path, scripts_dir(plugin_dir))
        with open(os.path.join(work_dir, source), "rb") as f:
            spec_sha = hashlib.sha256(f.read()).hexdigest()[:12]
        metrics_log = os.path.join(raw_dir, "metrics.log")
        env = build_environment(base_env, metrics_log, run_id)

        turns, results, all_events, seen = [], [], [], set()
        aborted, session, model_id, gate = None, None, None, False
        signature = None
        builtin_per_turn = []          # per turn, the built-in plugins of claude itself
        remaining_budget = options.max_usd
        final_texts = {}
        for turn_number in (1, 2):
            prompt = prompt_turn1(source, skill) if turn_number == 1 else PROMPT_TURN2
            argv = claude_argv(prompt, plugin_dir, options.model, options.effort, remaining_budget,
                               resume=session if turn_number == 2 else None)
            argv[0] = claude_path

            def init_hook(ev, previous=signature):
                nonlocal signature
                signature = check_init(ev, plugin_dir, previous)

            turn = run_turn(argv, work_dir, env,
                              os.path.join(raw_dir, f"turn{turn_number}.jsonl"),
                              os.path.join(raw_dir, f"turn{turn_number}.stderr"),
                              options.timeout, init_check=init_hook)
            if turn.init is None:
                # without an init event there is nothing to check: fail closed
                raise UsageError(
                    f"turn {turn_number} reported no init event (exit {turn.exitcode}); the plugin set and "
                    "the authentication source cannot be checked then. See "
                    f"{os.path.join(raw_dir, f'turn{turn_number}.stderr')} for the stderr of claude")
            builtin_per_turn.append(builtin_plugins(turn.init))
            leaks = isolation_leaks(tool_calls(turn.events), plugin_dir, work_dir,
                                    home or os.path.expanduser("~"), config_dir or None)
            if leaks:
                raise UsageError(leak_message(turn_number, leaks))
            all_events += turn.events
            turns.append(extract_turn(turn.events, plugin_dir, work_dir, seen))
            res = result_event(turn.events)
            results.append(res)
            if res is None:
                print(f"harness: turn {turn_number} ended (exit {turn.exitcode}) without a "
                      f"result event; see {os.path.join(raw_dir, f'turn{turn_number}.stderr')}",
                      file=err)
            if turn_number == 1 and turn.init:
                model_id = turn.init.get("model")
            final_texts[turn_number] = (res or {}).get("result") or ""
            if turn.aborted:
                aborted = turn.aborted
                break
            if res and res.get("subtype") == BUDGET_SUBTYPE:
                aborted = "budget"
                break
            # An error of the CLI itself (expired OAuth session, an error before the model):
            # nothing was measured, so not a failed run but an environment error. Only after
            # timeout and budget cap: those two are outcomes of a started run.
            cli_failure = cli_error(res)
            if cli_failure is not None:
                raise UsageError(cli_error_message(
                    turn_number, cli_failure, os.path.join(raw_dir, f"turn{turn_number}.jsonl"),
                    options.pilot))
            if turn_number == 1:
                gate = gate_held(work_dir, final_texts[1])
                if not gate:
                    aborted = "gate_not_held"
                    break
                session = (res or {}).get("session_id")
                if not session:
                    aborted = "no_session_id"
                    break
                remaining_budget = options.max_usd - turns[0]["usd"]
                if remaining_budget <= 0:
                    aborted = "budget"
                    break

        final_files = find_final_files(work_dir, metrics_log, run_id)
        rounds, curve = rounds_and_curve(metrics_log, run_id, final_files["spec"])
        run_usd, cost_basis = settle_costs(turns, results, err)
        total = total_of(turns)
        total["usd"], total["cost_basis"] = run_usd, cost_basis
        if final_files["reason"]:
            failing = "2 through 5 and 7" if final_files["spec"] is None else "3 and 7"
            print(f"harness: {final_files['reason']}: criteria {failing} fail", file=err)
        # the set of built-in plugins of claude itself: the union over the turns, and a flag if
        # turn 1 and turn 2 reported a different set
        builtin = sorted(set().union(*builtin_per_turn))
        builtin_changed = len({tuple(b) for b in builtin_per_turn}) > 1
        gate_result = evaluate({"events": all_events, "gate_held": gate,
                                   "work_dir": work_dir, "plugin_dir": plugin_dir,
                                   "metrics_log": metrics_log, "run_id": run_id,
                                   "final_text": final_texts.get(2, ""),
                                   "final_files": final_files})
        passed = run_passed(gate_result, aborted, total)
        record = {
            "run": run_id, "time": timestamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ref": options.ref, "commit": commit, "spec": spec_name, "spec_sha": spec_sha,
            "stripped": [] if source == SOURCE_MD else read_source(bench)[1],
            "model": options.model, "model_id": model_id, "effort": options.effort,
            "claude": claude_version(claude_path, env), "harness": HARNESS_VERSION,
            "evaluation": EVALUATION_VERSION,
            "config": config_hash(options.model, options.effort), "prompts": prompts_hash(source, skill),
            "pilot": bool(options.pilot), "aborted": aborted,
            "builtin": builtin, "builtin_changed": builtin_changed,
            "turns": turns, "total": total, "rounds": rounds, "curve": curve,
            "final_files": final_files,
            "quality_gate": gate_result, "passed": passed,
        }
        # the agent's final files (target document, spec, diagram, whatever else it made) next
        # to the raw logs, so that a failed run can be judged afterward; `source.json` is the input
        for name in sorted(os.listdir(work_dir)):
            if (name not in (SOURCE_JSON, SOURCE_MD) and os.path.isfile(os.path.join(work_dir, name))
                    and not os.path.exists(os.path.join(raw_dir, name))):
                shutil.copyfile(os.path.join(work_dir, name), os.path.join(raw_dir, name))
        forbidden = []
        for directory in (work_dir, plugin_base, raw_dir, tmp_base or tempfile.gettempdir()):
            forbidden += [directory, os.path.realpath(directory)]
        record, scrubbed = scrub_record(record, forbidden)
        if scrubbed:
            print(f"harness: removed {scrubbed} value(s) with a path from the run log record",
                  file=err)
        write_runlog_record(runlog, record)
        succeeded = True
        print(f"raw logs: {raw_dir}", file=err)
        return record, passed
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
        shutil.rmtree(plugin_base, ignore_errors=True)
        if not succeeded and not keep_raw_logs(raw_dir, err):
            shutil.rmtree(raw_dir, ignore_errors=True)


def execute_runs(options, repo=REPO, runlog=RUNLOG, env=None, tmp_base=None,
                 home=None, config_dir=None, out=sys.stdout, err=sys.stderr):
    """Execute `run --execute`: the runs of one call. Return the exit code; an
    environment error (assert, missing `claude`, an error of the CLI itself) is a
    UsageError (exit 2)."""
    env = dict(os.environ if env is None else env)
    claude_path = shutil.which("claude", path=env.get("PATH"))
    if claude_path is None:
        raise UsageError("claude not found on the PATH (needed for --execute)")
    # the asserts look at the environment that the nested claude (and thus the agent) sees
    if home is None:
        home = env.get("HOME") or os.path.expanduser("~")
    if config_dir is None:
        config_dir = env.get("CLAUDE_CONFIG_DIR")
    config = config_hash(options.model, options.effort)
    if not options.pilot and not passed_pilot(runlog, config):
        raise UsageError(
            "first needs a passed pilot with the same configuration (config "
            f"{config}): both turns completed and zero denials of class allowlist. "
            "Run it with --pilot; that uses the usage limit and needs approval first")
    all_passed, denied_tools = True, set()
    for _ in range(options.repeats):
        record, passed = run_once(options, repo, runlog, claude_path, env, tmp_base,
                                  home, config_dir, err)
        all_passed = all_passed and passed
        denials = record["total"]["permission_denials"]
        denied_tools.update(denials[CLASS_ALLOWLIST]["tools"])
        print(f"{record['run']}: {'passed' if passed else 'FAILED'}"
              + (f" ({record['aborted']})" if record["aborted"] else "")
              + f" — usd {record['total']['usd']}, rounds {record['rounds']}", file=out)
        if denials[CLASS_ALLOWLIST]["count"]:
            print(f"{record['run']}: {denials[CLASS_ALLOWLIST]['count']} permission_denials "
                  "of class allowlist", file=out)
        # The unresolvable denials are not part of the run's outcome but are always
        # reported: interactively they are permission prompts that no allowlist removes.
        print(f"harness: {record['run']}: permission_denials unresolvable "
              f"{denials[CLASS_UNRESOLVABLE]['count']}, allowlist "
              f"{denials[CLASS_ALLOWLIST]['count']} (unresolvable counts separately: no "
              "allowlist rule resolves it)", file=err)
    if options.pilot and denied_tools:
        print("pilot: denied tools of class allowlist: " + ", ".join(sorted(denied_tools))
              + ". Widen the allowed tools (ALLOWLIST) for both arms, bump "
              "HARNESS_VERSION and pilot again (new approval).", file=out)
    return 0 if all_passed else 1


def cmd_run(args):
    repo = REPO
    sha = resolve_ref(repo, args.ref)
    bench_path = spec_path(repo, args.spec)
    if args.execute:
        return execute_runs(args)
    print(f"dry run: ref {args.ref} (commit {sha[:12]}), spec "
          f"{os.path.basename(bench_path)}; nothing was started (add --execute "
          "to measure; that uses the usage limit)", file=sys.stderr)
    for line in dry_run_lines(args.model, args.effort, args.max_usd, source_name(bench_path),
                              skill_invocation_for(repo, args.ref)):
        print(line)
    return 0


# ── summary ───────────────────────────────────────────────────────────────
# The key of a reference that was read: `plugin/skills/<skill>/references/…`, with the ref's
# skill (up to 0.17.0 `archimate-svg`, after that `view`).
REFERENCE_PREFIXES = ("plugin/skills/archimate-svg/references/", "plugin/skills/view/references/")
METRICS = ("usd", "output", "cache_read", "cache_creation", "input", "rounds",
         "approvals", "unresolvable", "reference-bytes",
         "wall-clock-s", "turns", "bash-skillscript", "bash-rasterizer", "bash-other",
         "image-reads")
PASS_RATE = "passed-%"
BASH_METRICS = {"bash-skillscript": "skillscript", "bash-rasterizer": "rasterizer",
              "bash-other": "other"}


def _metric(record, name):
    """Return the value of a metric in a run log record; a missing field counts as 0.

    The column `turns` is `total.num_turns`, the turns `claude` counts; the record's own key
    `turns` is something else, the list of the harness's two turns."""
    total = record.get("total") or {}
    if name == "rounds":
        return record.get("rounds") or 0
    if name == "wall-clock-s":
        return (total.get("duration_ms") or 0) / 1000
    if name == "turns":
        return total.get("num_turns") or 0
    if name == "image-reads":
        return total.get("image_reads") or 0
    if name in BASH_METRICS:
        return ((total.get("bash") or {}).get(BASH_METRICS[name]) or {}).get("count") or 0
    if name == "unresolvable":
        return denial_count(total, CLASS_UNRESOLVABLE, 0)
    if name == "reference-bytes":
        return sum((v or {}).get("bytes", 0) for k, v in (total.get("reads") or {}).items()
                   if k.startswith(REFERENCE_PREFIXES))
    return total.get(name) or 0


def _format(name, x):
    if name == "usd":
        return f"{x:.2f}"
    if name == "wall-clock-s":
        return f"{x:.1f}"
    return str(int(x)) if float(x).is_integer() else f"{x:.1f}"


def _run_date(record):
    """Return the date (`YYYYMMDD`) from the run id `<date>-<ref>-<spec>-<n>`, or None."""
    run = record.get("run")
    m = re.match(r"(\d{8})-", run) if isinstance(run, str) else None
    return m.group(1) if m else None


def _builtin_text(record):
    """Return the set of built-in plugins in a run log record as text: the names, `none` for
    an empty set, `?` for a record without the field (a run from before `HARNESS_VERSION` 6)."""
    value = record.get("builtin")
    if not isinstance(value, list):
        return "?"
    return ", ".join(str(n) for n in sorted(value)) or "none"


def _evaluation_text(record):
    """Return the evaluation version of a run log record as text, `?` for a record without the
    field (a run from before the split of `HARNESS_VERSION` and `EVALUATION_VERSION`)."""
    value = record.get("evaluation")
    return "?" if value in (None, "") else str(value)


def summary_lines(records, since=None, run_prefix=None, err=None):
    """Return a markdown table per group of `ref`, `spec`, `model`, `config`, `evaluation` and
    `builtin` (from the run log fields `evaluation` and `builtin`).

    Per metric, the median and the spread as `median (min–max)` over the passed
    runs. The metrics include `unresolvable` (the number of denials that no
    allowlist resolves, see `classify_denial`) as its own column, as well as
    the wall clock (in seconds), the turns, the Bash calls per category
    (counts) and the image reads. Pilots and runs with denials of class `allowlist` are left out; a
    failed run is counted in `failed`. The last column, `passed-%`, is not a
    median but the share of passed runs in the group: passed / (passed + failed),
    after the same exclusions as `n`. Never a single number: n = 5 is small and
    the spread is often the real result.

    `since` (`YYYYMMDD`) admits only runs whose run id starts with that date or a later one,
    `run_prefix` only runs whose run id starts with that prefix (this way the initial
    measurement and later measurements do not merge into one row); a record without a date in
    its run id is then dropped. Without either filter nothing changes.

    `evaluation` is the run's `EVALUATION_VERSION` (how the stream was evaluated; see the
    constant): two runs under a different evaluation never form one group, even if the
    `config` is the same, because `passed` and `rounds` are then not directly comparable. A
    record without the field (from before the split) shows `?` and forms its own group, as
    with `builtin`.

    `builtin` is the set of `claude`'s own built-in plugins that the run saw active (see
    `builtin_plugins`; per turn, the union if they differed): two runs with a different set
    never form one group, because those plugins affect what the model sees and a
    built-in plugin that `--settings` cannot turn off stays on. A comparison covers the groups that
    share `spec`, `model`, `config` and `evaluation`: if the sets differ within it (also between
    two arms), a warning goes to `err` (nothing by default). A run in which turn 1 and
    turn 2 saw a different set (`builtin_changed`) gets one as well.
    """
    run_groups = {}
    for r in records:
        if since is not None and (_run_date(r) or "") < since:     # an id without a date is dropped
            continue
        if run_prefix is not None and not (isinstance(r.get("run"), str)
                                           and r["run"].startswith(run_prefix)):
            continue
        if r.get("pilot") is True:
            continue
        if denial_count(r.get("total"), CLASS_ALLOWLIST, 0) > 0:
            continue
        key = (*(str(r.get(k, "?")) for k in ("ref", "spec", "model", "config")),
                   _evaluation_text(r), _builtin_text(r))
        g = run_groups.setdefault(key, {"passed": [], "failed": 0, "changed": 0})
        g["changed"] += r.get("builtin_changed") is True
        if r.get("passed") is True:
            g["passed"].append(r)
        else:
            g["failed"] += 1
    if not run_groups:
        return ["no runs"]
    if err is not None:
        _warn_builtin(run_groups, err)
    rows = []
    for key in sorted(run_groups):
        g = run_groups[key]
        cells = []
        for name in METRICS:
            metric_values = [_metric(r, name) for r in g["passed"]]
            if not metric_values:
                cells.append("–")
                continue
            cells.append(f"{_format(name, statistics.median(metric_values))} "
                          f"({_format(name, min(metric_values))}–{_format(name, max(metric_values))})")
        total = len(g["passed"]) + g["failed"]
        percentage = f"{100 * len(g['passed']) / total:.0f}%"
        rows.append((*key, len(g["passed"]), g["failed"], *cells, percentage))
    return table(("ref", "spec", "model", "config", "evaluation", "builtin", "n", "failed", *METRICS,
                  PASS_RATE), rows, right_aligned=(6, 7))


def _warn_builtin(run_groups, err):
    """Print warnings to `err` about the built-in plugins of `claude`.

    One per comparison (the same `spec`, `model`, `config` and `evaluation`) in which more than
    one set occurs: those groups are in separate rows and their medians are not directly
    comparable. One per group with runs whose set changed between turn 1 and turn 2.
    """
    comparisons = {}
    for (ref, spec, model, config, evaluation, builtin), g in run_groups.items():
        comparisons.setdefault((spec, model, config, evaluation), {}).setdefault(builtin, []).append(ref)
    for (spec, model, config, evaluation), sets in sorted(comparisons.items()):
        if len(sets) > 1:
            parts = "; ".join(f"[{builtin}] in {', '.join(sorted(set(refs)))}"
                              for builtin, refs in sorted(sets.items()))
            print(f"harness: warning: spec {spec}, model {model}, config {config}, evaluation "
                  f"{evaluation}: the runs saw a different set of claude's built-in "
                  f"plugins: {parts}. They are "
                  "in separate rows; do not compare the medians without taking that set into "
                  "account", file=err)
    for (ref, spec, model, config, evaluation, builtin), g in sorted(run_groups.items()):
        if g["changed"]:
            print(f"harness: warning: {g['changed']} run(s) of {ref} (spec {spec}, config "
                  f"{config}, evaluation {evaluation}) saw a different set of built-in plugins "
                  f"in turn 1 and turn 2 (builtin_changed); the set [{builtin}] is the union",
                  file=err)


def cmd_summary(args):
    runlog_path = args.file or RUNLOG
    if not args.file and not os.path.exists(runlog_path):
        # a fresh clone has no runs yet: `run --execute` writes the first line
        print(f"harness: no runs yet: {os.path.relpath(runlog_path, REPO)} does not exist "
              f"(run --execute starts it)", file=sys.stderr)
        return 0
    if not os.path.isfile(runlog_path):
        raise UsageError(f"run log not found: {runlog_path}")
    for line in summary_lines(read_runlog(runlog_path), since=args.since, run_prefix=args.run_prefix,
                                     err=sys.stderr):
        print(line)
    return 0


# ── Command line ──────────────────────────────────────────────────────────
def _positive_number(arg_text):
    try:
        x = float(arg_text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {arg_text!r}")
    if not x > 0 or x != x or x == float("inf"):
        raise argparse.ArgumentTypeError(f"must be greater than 0: {arg_text!r}")
    return x


def _positive_int(arg_text):
    try:
        n = int(arg_text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {arg_text!r}")
    if n < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1: {arg_text!r}")
    return n


def _date(arg_text):
    try:
        datetime.datetime.strptime(arg_text, "%Y%m%d")
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a date YYYYMMDD: {arg_text!r}")
    return arg_text


def build_parser():
    p = argparse.ArgumentParser(
        prog="harness.py", allow_abbrev=False,
        description="Measurement harness for agent runs on the archimate-kit skill "
                    "(see the docstring at the top of this file).")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="{static,run,summary}")

    s = sub.add_parser("static", allow_abbrev=False,
                       help="free: bytes and tokens of the reading material, output per script call")
    s.add_argument("--ref", help="tag, branch or commit; without it: the working tree")
    s.set_defaults(func=cmd_static)

    r = sub.add_parser("run", allow_abbrev=False,
                       help="headless agent runs (a dry run by default)")
    r.add_argument("--ref", required=True,
                   help="tag, branch, commit or `worktree`: the plugin under test")
    r.add_argument("--spec", required=True,
                   help="bench spec in benchmarks/, e.g. bench-floor")
    r.add_argument("--model", default=DEFAULT_MODEL,
                   help=f"alias or model id (default {DEFAULT_MODEL})")
    r.add_argument("--effort", default=DEFAULT_EFFORT, choices=EFFORTS,
                   help=f"reasoning effort (default {DEFAULT_EFFORT})")
    r.add_argument("--max-usd", type=_positive_number, default=DEFAULT_MAX_USD,
                   help=f"USD (API equivalent) per run (default {_amount(DEFAULT_MAX_USD)})")
    r.add_argument("--timeout", type=_positive_number, default=DEFAULT_TIMEOUT,
                   help=f"seconds per turn (default {DEFAULT_TIMEOUT})")
    r.add_argument("--repeats", type=_positive_int, default=1,
                   help="number of runs in one call (default 1)")
    r.add_argument("--pilot", action="store_true",
                   help="mark the run as a pilot (requires zero denials of class "
                        "allowlist; unresolvable denials count separately)")
    r.add_argument("--execute", action="store_true",
                   help="really start; without this flag it is a dry run. "
                        "Uses the subscription's usage limit.")
    r.set_defaults(func=cmd_run)

    m = sub.add_parser("summary", allow_abbrev=False,
                       help="markdown table from the run log")
    m.add_argument("--file", help="run log (default benchmarks/harness-runs.jsonl)")
    m.add_argument("--since", type=_date, metavar="YYYYMMDD",
                   help="only runs whose run id starts with that date or a later one")
    m.add_argument("--run-prefix", metavar="PREFIX",
                   help="only runs whose run id starts with this prefix (e.g. 20261003)")
    m.set_defaults(func=cmd_summary)
    return p


def main(argv=None):
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return args.func(args)
    except UsageError as e:
        print(f"harness: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
