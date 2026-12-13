#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_harness.py — regression test for the measurement harness
`benchmarks/harness.py`.

Why this exists: the harness measures usage-limit consumption, so every bug
in it is expensive or silent. That is why everything here can be tested
without a single call that uses up the usage limit: the stream-json fixtures
are built in the test itself (no fixture files in `benchmarks/`:
`bench.py --bare-check` reads every `benchmarks/*.json` as a spec), and a fake
`claude` on a temporary `PATH` replays such a stream. Environment tests use
dummy values and report back only names, never values. No real transcript
ever enters the repo.

    python3 benchmarks/test_harness.py     # from the repo root, no pytest

Exit 0 = the harness does what the spec says.
"""
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
PLUGIN_WORKTREE = os.path.join(REPO, "plugins", "archimate-kit")   # the plugin in the working tree
HARNESS_PATH = os.path.join(HERE, "harness.py")

_spec = importlib.util.spec_from_file_location("harness", HARNESS_PATH)
H = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(H)


# ── Helpers ───────────────────────────────────────────────────────────────
def _git(repo, *args):
    """Git in a test repo, isolated from the user's config (no signing)."""
    out = subprocess.run(
        ["git", "-C", repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
        capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, f"git {args}: {out.stderr}"
    return out.stdout


def _copy_plugin(dst):
    """A copy of the plugin from the working tree (without __pycache__), in the repo
    layout: the marketplace in `.claude-plugin`, the plugin in `plugins/archimate-kit`."""
    for rel_dir in (".claude-plugin", os.path.join("plugins", "archimate-kit")):
        shutil.copytree(os.path.join(REPO, rel_dir), os.path.join(dst, rel_dir),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def _write(target_file, content):
    os.makedirs(os.path.dirname(target_file), exist_ok=True)
    with open(target_file, "w", encoding="utf-8") as f:
        f.write(content)


def make_minirepo(base_dir):
    """A git repo with the real plugin, one bench spec and the tag `v1`."""
    repo = os.path.join(base_dir, "minirepo")
    os.makedirs(repo)
    _git(repo, "init", "-q")
    _copy_plugin(repo)
    os.makedirs(os.path.join(repo, "benchmarks"))
    for filename in ("bench-floor.json", "bench.py"):
        shutil.copyfile(os.path.join(REPO, "benchmarks", filename),
                        os.path.join(repo, "benchmarks", filename))
    _write(os.path.join(repo, "openspec", "note.md"), "not for the plugin\n")
    _write(os.path.join(repo, ".claude", "CLAUDE.md"), "not for the plugin\n")
    _write(os.path.join(repo, ".gitignore"), "__pycache__/\n*.pyc\nignored.txt\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "start")
    _git(repo, "tag", "v1")
    return repo


def _env_without_metrics_hook(**extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith("ARCHIMATE_")}
    env.update(extra)
    return env


# `harness.py static` renders every bench spec. Alone on a laptop that takes under
# a minute, but on a CI runner with the suite running four tests at a time it has
# taken over 300 s. The limit only has to catch a hang, so it gets a wide margin.
HARNESS_TIMEOUT = 900


def _harness(*args, env=None, cwd=None):
    """The harness as a subprocess (the way a user runs it)."""
    return subprocess.run([sys.executable, HARNESS_PATH, *args], cwd=cwd or REPO,
                          env=env if env is not None else _env_without_metrics_hook(),
                          capture_output=True, text=True, timeout=HARNESS_TIMEOUT)


def _status(repo):
    return _git(repo, "status", "--porcelain")


WORKTREE_NAME = H.WORKTREE


def _path_dir_without_claude(base_dir):
    """A directory containing only `git`, for use as PATH: git, but no `claude`."""
    bin_ = os.path.join(base_dir, "bin-without-claude")
    os.makedirs(bin_, exist_ok=True)
    git = shutil.which("git")
    assert git, "git must be on the PATH of the test"
    os.symlink(git, os.path.join(bin_, "git"))
    return bin_


def _stdlib_imports(source_file):
    """The top-level module names a file imports."""
    import ast
    with open(source_file, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            modules.add(node.module.split(".")[0])
    return modules


# ── Group 2 — skeleton and static ─────────────────────────────────────────
def test_skeleton_without_arguments_prints_its_usage():
    out = subprocess.run([sys.executable, os.path.join(HERE, "skeleton.py")],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 2 and out.stdout == "", out
    assert out.stderr.startswith("Usage\n-----\n") and "skeleton.py source.json" in out.stderr, out.stderr
    assert "The bench specs" not in out.stderr and "Traceback" not in out.stderr, out.stderr


def test_tokens_and_phase_assignment():
    assert [H.tokens(n) for n in (0, 1, 4, 5, 11015)] == [0, 1, 1, 2, 2754]
    with tempfile.TemporaryDirectory() as t:
        skill = os.path.join(t, "skills", "archimate-svg")
        # the Dutch reference names of a 0.x ref, which PHASES still recognizes
        sizes = {"SKILL.md": 40, "references/procedure.md": 100,
                   "references/notatie.md": 7, "references/modelleerregels.md": 8,
                   "references/view-soorten.md": 9, "references/new.md": 21,
                   "references/library.svg": 33}
        for rel, n in sizes.items():
            _write(os.path.join(skill, rel), "x" * n)
        _write(os.path.join(skill, "references", "examples", "a.json"), "{}")
        rows, references = H.reading_material(t)
        assert [(r[0], r[1]) for r in rows] == [
            ("start", "SKILL.md"), ("procedure", "references/procedure.md"),
            ("model", "references/notatie.md"), ("model", "references/modelleerregels.md"),
            ("model", "references/view-soorten.md"), ("other", "references/new.md")]
        assert [r[2] for r in rows] == [40, 100, 7, 8, 9, 21]
        # tokens rounded per row, the total is the sum of the rows (not ceil of the total)
        assert [r[3] for r in rows] == [10, 25, 2, 2, 3, 6]
        assert references == [("by reference", "references/library.svg", 33, 9)]
        out = H.render_static(rows, references, [])
        assert "| total |  | 185 | 48 |" in out
        assert "| by reference | references/library.svg | 33 | 9 |" in out


def test_static_on_minirepo_with_tag():
    with tempfile.TemporaryDirectory() as t:
        repo = make_minirepo(t)
        skill = os.path.join(repo, "plugins", "archimate-kit", "skills", "view")
        custom = os.path.join(t, "own-temp")
        os.makedirs(custom)
        previous, tempfile.tempdir = tempfile.tempdir, custom
        try:
            rows, references, scripts, sha = H.measure_static(repo, "v1")
        finally:
            tempfile.tempdir = previous
        assert os.listdir(custom) == [], "the temp directory of static was not cleaned up"
        assert sha == _git(repo, "rev-parse", "v1^{commit}").strip()
        by_file = {r[1]: (r[0], r[2], r[3]) for r in rows}
        n = os.path.getsize(os.path.join(skill, "SKILL.md"))
        assert by_file["SKILL.md"] == ("start", n, (n + 3) // 4)
        assert by_file["references/procedure.md"][0] == "procedure"
        assert {by_file[b][0] for b in ("references/notation.md",
                "references/notation-rules.md", "references/view-types.md")} == {"model"}
        assert [v[1] for v in references] == ["references/notation-library.svg"]
        assert {(r[0], r[1]) for r in scripts} == {
            ("bench-floor", s) for s in ("validate", "generate", "geometry", "nesting", "measure", "chain")}
        # a new file in a later commit goes into `other` and counts toward the total
        _write(os.path.join(skill, "references", "new.md"), "y" * 17)
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "new")
        _git(repo, "tag", "v2")
        rows2, _, _, _ = H.measure_static(repo, "v2")
        assert ("other", "references/new.md", 17, 5) in rows2
        assert sum(r[2] for r in rows2) == sum(r[2] for r in rows) + 17
        # v1 stays unchanged: the ref determines the content, not the working tree
        rows1, _, _, _ = H.measure_static(repo, "v1")
        assert rows1 == rows


def test_the_chain_is_known_by_script_or_by_module():
    with tempfile.TemporaryDirectory() as t:
        assert not H.step_available(t, "chain")
        assert H.step_available(t, "geometry")          # not in STEP_REQUIRES: always
        _write(os.path.join(t, H.CHAIN_MODULE), "# the chain in the package\n")
        assert H.step_available(t, "chain")
        os.remove(os.path.join(t, H.CHAIN_MODULE))
        _write(os.path.join(t, H.CHAIN_SCRIPT), "# the chain as a script\n")
        assert H.step_available(t, "chain")


def test_static_measures_the_chain_only_if_the_ref_has_the_chain_script():
    with tempfile.TemporaryDirectory() as t:
        repo = make_minirepo(t)
        scripts_dir = os.path.join(repo, "plugins", "archimate-kit", "skills", "view", "scripts")
        # the chain as script (in the older refs that have the chain command) and as module (in the package)
        present = [os.path.relpath(os.path.join(scripts_dir, f), repo)
                   for f in (H.CHAIN_SCRIPT, H.CHAIN_MODULE) if os.path.exists(os.path.join(scripts_dir, f))]
        if present:
            _git(repo, "rm", "-q", *present)
            _git(repo, "commit", "-q", "-m", "without chain")
        _git(repo, "tag", "without")
        if present:
            _git(repo, "checkout", "-q", "HEAD~1", "--", *present)
        else:
            _write(os.path.join(scripts_dir, H.CHAIN_SCRIPT), "# the chain module of a ref that knows --keten\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "with chain")
        _git(repo, "tag", "with")
        rows = {}
        for ref in ("without", "with"):
            _, _, scripts, _ = H.measure_static(repo, ref)
            rows[ref] = {(r[0], r[1]): r[2:] for r in scripts}
        # without the script: `n/a`, and the five separate steps measure the same as with it
        chain = rows["without"][("bench-floor", "chain")]
        assert chain == (H.NOT_APPLICABLE, H.NOT_APPLICABLE, H.NOT_APPLICABLE), chain
        for step in ("validate", "generate", "geometry", "nesting", "measure"):
            assert rows["without"][("bench-floor", step)] == rows["with"][("bench-floor", step)]
            assert all(isinstance(x, int) for x in rows["without"][("bench-floor", step)])
        # with the script the step runs (a real measurement, not `n/a`)
        assert H.NOT_APPLICABLE not in rows["with"][("bench-floor", "chain")]
        assert all(isinstance(x, int) for x in rows["with"][("bench-floor", "chain")])
        # the step runs with the 0.x flags `--keten --geen-png` and an explicit target path, and `n/a` gets a footnote
        assert H.STEPS[-1] == ("chain", "archimate-svg.py", ("target.json", "target.svg", "--keten", "--geen-png"))
        without_chain = H.render_static([], [], [("bench-floor", "chain", H.NOT_APPLICABLE, H.NOT_APPLICABLE, H.NOT_APPLICABLE)])
        assert "| bench-floor | chain | n/a | n/a | n/a |" in without_chain
        assert any(r.startswith("chain: n/a = the ref has no `--keten`") for r in without_chain)
        with_chain = H.render_static([], [], [("bench-floor", "chain", 0, 900, 0)])
        assert any(r.startswith("chain: one call of the chain without a PNG (`--chain --no-png`") for r in with_chain)
        # a ref without chain rows gets no footnote
        assert not any(r.startswith("chain:") for r in H.render_static([], [], [("a", "validate", 0, 1, 2)]))


def test_the_dialect_follows_the_scripts_of_the_ref():
    # a ref with archimate-view.py gets the modes, an older ref the old scripts;
    # the step names and their order are the same, so the rows stay comparable
    with tempfile.TemporaryDirectory() as t:
        assert H.steps_for(t) is H.STEPS
        assert H.step_call(t, "geometry", "x.json") == ("archimate-svg-controle.py", ["x.json"])
        _write(os.path.join(t, H.VIEW_SCRIPT), "# the single entry point with the checks as modes\n")
        assert H.steps_for(t) is H.STEPS_VIEW_DUTCH_FLAGS
        assert H.step_call(t, "geometry", "x.json") == ("archimate-view.py", ["x.json", "--check-geometry"])
        assert H.step_call(t, "nesting", "x.json") == ("archimate-view.py", ["x.json", "--check-nesting"])
        assert H.step_call(t, "generate", "x.json", "y.svg") == ("archimate-view.py", ["x.json", "y.svg"])
        assert H.step_call(t, "validate", "x.json") == ("archimate-view.py", ["x.json", "--check"])
        # a ref whose flags were renamed to English: flag rows in the alias table mean English flags
        _write(os.path.join(t, H.FLAG_ALIASES_FILE),
               '{"aliases": [{"kind": "script"}, {"kind": "flag"}]}')
        assert H.steps_for(t) is H.STEPS_VIEW
        assert H.step_call(t, "validate", "x.json") == ("archimate-view.py", ["x.json", "--validate"])
        assert H.step_call(t, "chain", "x.json", "y.svg") == ("archimate-view.py",
                                                              ["x.json", "y.svg", "--chain", "--no-png"])
        _write(os.path.join(t, H.FLAG_ALIASES_FILE), '{"aliases": [{"kind": "script"}]}')
        assert H.steps_for(t) is H.STEPS_VIEW_DUTCH_FLAGS
        # since 1.0: no alias table, but the table of --migrate; it reads no old flag or key
        os.remove(os.path.join(t, H.FLAG_ALIASES_FILE))
        _write(os.path.join(t, H.MIGRATE_TABLE_FILE), '{"renames": [{"kind": "flag"}]}')
        assert H.steps_for(t) is H.STEPS_VIEW
        spec = {"elements": [{"id": "a", "layout": "row"}], "relations": [{"from": "a", "to": "a"}]}
        assert H.spec_for_ref(spec, t) is spec
    # the plugin itself speaks the newest dialect
    assert H.steps_for(os.path.join(PLUGIN_WORKTREE, "skills", "view", "scripts")) is H.STEPS_VIEW
    for steps in (H.STEPS_VIEW_DUTCH_FLAGS, H.STEPS_VIEW):
        assert [s[0] for s in H.STEPS] == [s[0] for s in steps]
        assert all(script == H.VIEW_SCRIPT for _, script, _ in steps)
    # both dialects are recognized in a stream
    for command in ("python3 /p/scripts/archimate-view.py target.json --check-geometry",
                    "sh /p/scripts/doctor.sh", "sh omgevingstest.sh"):
        assert H.bash_category(command) == "skillscript", command


def test_unknown_ref_gives_exit_2():
    out = _harness("static", "--ref", "no-such-ref")
    assert out.returncode == 2, out.stdout + out.stderr
    assert "no-such-ref" in out.stderr
    assert out.stdout == ""
    # without arguments and with an unknown subcommand: the three names and exit 2
    for args in ((), ("meet",)):
        out = _harness(*args)
        assert out.returncode == 2
        assert all(subcommand in out.stderr for subcommand in ("static", "run", "summary"))


def test_worktree_and_metrics_hook_stay_untouched():
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "metrics.log")
        before = _status(REPO)
        env = _env_without_metrics_hook(ARCHIMATE_METRICS_LOG=log, ARCHIMATE_METING=log, ARCHIMATE_RUN="r1")
        out = _harness("static", "--ref", WORKTREE_NAME, env=env)
        assert out.returncode == 0, out.stderr
        assert not os.path.exists(log), "static wrote to the metrics log of the caller"
        assert _status(REPO) == before, "static changes the working tree"
        # and a clean minirepo stays clean, even in-process with the metrics hook set
        repo = make_minirepo(t)
        assert _status(repo) == ""
        saved_env = {k: os.environ.get(k) for k in ("ARCHIMATE_METRICS_LOG", "ARCHIMATE_METING", "ARCHIMATE_RUN")}
        os.environ["ARCHIMATE_METRICS_LOG"] = os.environ["ARCHIMATE_METING"] = log
        os.environ["ARCHIMATE_RUN"] = "r1"
        try:
            H.measure_static(repo, "v1")
        finally:
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        assert not os.path.exists(log)
        assert _status(repo) == ""
        # `static` runs without `claude` on the PATH too, and says nothing about it
        env = _env_without_metrics_hook(PATH=_path_dir_without_claude(t))
        out = _harness("static", "--ref", WORKTREE_NAME, env=env)
        assert out.returncode == 0 and "claude" not in out.stderr, out.stderr
        # only the standard library, in the harness and in this test
        stdlib = getattr(sys, "stdlib_module_names", None)       # Python 3.10 and later
        for source_file in (HARNESS_PATH, os.path.join(HERE, "test_harness.py")):
            foreign = {n for n in _stdlib_imports(source_file) if stdlib and n not in stdlib}
            assert not foreign, f"{os.path.basename(source_file)} imports {foreign}"


def test_script_table_on_the_real_worktree():
    _, _, rows, _ = H.measure_static(REPO, None)
    by_step = {(r[0], r[1]): r[2:] for r in rows}
    assert by_step[("bench-floor", "geometry")] == (0, 277, 0)
    assert by_step[("bench-floor", "validate")] == (0, 114, 0)
    assert by_step[("bench-floor", "measure")][:2] == (0, 1659)   # `—` instead of `pos+size` on a bare spec
    assert by_step[("bench-crossing-dense", "geometry")][0] == 0
    # the chain row: `n/a` as long as the working tree lacks the chain script, otherwise a real measurement
    has_chain = H.step_available(os.path.join(REPO, "plugins", "archimate-kit", "skills", "view", "scripts"), "chain")
    for spec in ("bench-floor", "bench-median", "bench-label-dense", "bench-crossing-dense"):
        assert (H.NOT_APPLICABLE not in by_step[(spec, "chain")]) == has_chain, by_step[(spec, "chain")]
    # deterministic: a second measurement gives exactly the same table
    assert H.measure_static(REPO, None)[2] == rows


# ── Group 3 — isolation and dry run ───────────────────────────────────────
BENCH = os.path.join(REPO, "benchmarks", "bench-floor.json")
LAYOUT_KEYS = {"pos", "size", "layout", "gap", "width", "route", "anchor"}


def _keys(value, out=None):
    """All keys in a JSON structure, recursively."""
    out = set() if out is None else out
    if isinstance(value, dict):
        for k, v in value.items():
            out.add(k)
            _keys(v, out)
    elif isinstance(value, list):
        for v in value:
            _keys(v, out)
    return out


def _marker_claude(bin_, marker):
    """A fake `claude` that only reports that it started (for the dry run)."""
    script_path = os.path.join(bin_, "claude")
    _write(script_path, f"#!{sys.executable}\nopen({marker!r}, 'a').write('started\\n')\n")
    os.chmod(script_path, 0o755)


def test_plugin_from_old_and_new_layout():
    # Up to 0.17.0, `.claude-plugin` and `skills/archimate-svg` in the repo root were the plugin itself;
    # since then it lives in `plugins/archimate-kit` and the root `.claude-plugin` carries the marketplace.
    # The harness flattens both into the plugin directory, so refs from before and after stay comparable.
    with tempfile.TemporaryDirectory() as t:
        old_repo = os.path.join(t, "old")
        os.makedirs(old_repo)
        _git(old_repo, "init", "-q")
        shutil.copytree(os.path.join(REPO, "plugins", "archimate-kit", "skills", "view"),
                        os.path.join(old_repo, "skills", "archimate-svg"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        _write(os.path.join(old_repo, ".claude-plugin", "plugin.json"),
                 '{"name": "archimate-svg", "version": "0.17.0"}')
        _write(os.path.join(old_repo, "openspec", "note.md"), "not for the plugin\n")
        _git(old_repo, "add", "-A")
        _git(old_repo, "commit", "-q", "-m", "old layout")
        _git(old_repo, "tag", "v0")
        assert H.plugin_paths(old_repo, "v0") == H.OLD_PLUGIN_PATHS
        assert H.skill_invocation_for(old_repo, "v0") == H.OLD_SKILL
        out = os.path.join(t, "out-old")
        H.extract_plugin(old_repo, "v0", out)
        assert sorted(os.listdir(out)) == [".claude-plugin", "skills"]
        assert H.skill_rel(out) == "skills/archimate-svg" and H.plugin_name(out) == "archimate-svg"
        assert H.reading_material(out)[0][0][1] == "SKILL.md"

        new_repo = make_minirepo(t)
        assert H.plugin_paths(new_repo, "v1") == (H.PLUGIN_SUBDIR,)
        assert H.skill_invocation_for(new_repo, "v1") == H.NEW_SKILL
        for ref, out_name in (("v1", "out-new"), (H.WORKTREE, "out-worktree")):
            out = os.path.join(t, out_name)
            H.extract_plugin(new_repo, ref, out)
            assert sorted(os.listdir(out)) == [".claude-plugin", "skills"], os.listdir(out)
            assert H.skill_rel(out) == "skills/view" and H.plugin_name(out) == "archimate-kit"
            assert not os.path.exists(os.path.join(out, ".claude-plugin", "marketplace.json"))

    # the prompt names the ref's skill; for the old skill it stays PROMPT_TURN1 verbatim
    assert H.prompt_turn1("source.json") == H.PROMPT_TURN1
    assert "the archimate-kit:view skill " in H.prompt_turn1("source.json", H.NEW_SKILL)
    assert H.prompts_hash() != H.prompts_hash(skill=H.NEW_SKILL)


def test_plugin_extraction_from_tag_and_worktree():
    with tempfile.TemporaryDirectory() as t:
        repo = make_minirepo(t)
        tag = os.path.join(t, "out-tag")
        H.extract_plugin(repo, "v1", tag)
        assert os.path.isfile(os.path.join(tag, ".claude-plugin", "plugin.json"))
        assert os.path.isfile(os.path.join(tag, "skills", "view", "SKILL.md"))
        assert sorted(os.listdir(tag)) == [".claude-plugin", "skills"]
        for forbidden in ("benchmarks", "openspec", ".claude"):
            assert not os.path.exists(os.path.join(tag, forbidden))
        # working tree: an uncommitted change is included; pycache and ignored files are not
        skill = os.path.join(repo, "plugins", "archimate-kit", "skills", "view")
        with open(os.path.join(skill, "SKILL.md"), "a", encoding="utf-8") as f:
            f.write("\n<!-- not committed -->\n")
        _write(os.path.join(skill, "scripts", "__pycache__", "x.cpython-314.pyc"), "bytecode")
        _write(os.path.join(skill, "ignored.txt"), "ignored by git")
        _write(os.path.join(skill, "references", "new.md"), "not tracked yet")
        worktree_dir = os.path.join(t, "out-worktree")
        H.extract_plugin(repo, H.WORKTREE, worktree_dir)
        with open(os.path.join(worktree_dir, "skills", "view", "SKILL.md"), encoding="utf-8") as f:
            assert "<!-- not committed -->" in f.read()
        assert os.path.isfile(os.path.join(worktree_dir, "skills", "view", "references", "new.md"))
        assert not os.path.exists(os.path.join(worktree_dir, "skills", "view", "ignored.txt"))
        for dirpath, _, filenames in os.walk(worktree_dir):
            assert "__pycache__" not in dirpath and not any(b.endswith(".pyc") for b in filenames)
        for forbidden in ("benchmarks", "openspec", ".claude"):
            assert not os.path.exists(os.path.join(worktree_dir, forbidden))
        # the tag result stays the committed text: the working-tree change does not leak into it
        H.extract_plugin(repo, "v1", os.path.join(t, "out-tag2"))
        with open(os.path.join(t, "out-tag2", "skills", "view", "SKILL.md"), encoding="utf-8") as f:
            assert "not committed" not in f.read()


def test_workdir_content_and_contaminated_bench_spec():
    with tempfile.TemporaryDirectory() as t:
        home = os.path.join(t, "home")
        os.makedirs(home)
        workdir = H.make_work_dir(REPO, BENCH, base_dir=t, home=home, config_dir=None)
        assert sorted(os.listdir(workdir)) == ["source.json", "target.md"]
        with open(BENCH, encoding="utf-8") as f1, open(os.path.join(workdir, "source.json"), encoding="utf-8") as f2:
            bench, source = json.load(f1), json.load(f2)
        # the bench spec without its top-level fields with a `_`: the rest is semantically equal
        assert source == {k: v for k, v in bench.items() if not k.startswith("_")}
        assert not any(k.startswith("_") for k in source) and any(k.startswith("_") for k in bench)
        assert not (_keys(source) & LAYOUT_KEYS)
        with open(os.path.join(workdir, "target.md"), encoding="utf-8") as f:
            stub = f.read()
        assert stub == H.TARGET_STUB and "![" not in stub and "```" not in stub and "<!--" not in stub
        # a contaminated bench spec: exit 2 with the message from bench.py, and no work directory created
        with open(BENCH, encoding="utf-8") as f:
            spec = json.load(f)
        spec["elements"][0]["pos"] = [10, 10]
        contaminated = os.path.join(t, "bench-contaminated.json")
        with open(contaminated, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        before = sorted(os.listdir(t))
        try:
            H.make_work_dir(REPO, contaminated, base_dir=t, home=home, config_dir=None)
        except H.UsageError as e:
            assert "LAYOUT " in str(e) and "pos" in str(e)
        else:
            raise AssertionError("a contaminated bench spec should have raised a UsageError")
        assert sorted(os.listdir(t)) == before, "the failed work directory was not cleaned up"


def test_a_text_bench_gives_source_md_and_its_own_prompt():
    text_bench = os.path.join(REPO, "benchmarks", "bench-text.md")
    assert H.spec_path(REPO, "bench-text") == text_bench == H.spec_path(REPO, "bench-text.md")
    assert H.spec_path(REPO, "bench-median").endswith("bench-median.json")    # .json wins
    assert H.source_name(text_bench) == "source.md" and H.source_name(BENCH) == "source.json"
    with tempfile.TemporaryDirectory() as t:
        home = os.path.join(t, "home")
        os.makedirs(home)
        workdir = H.make_work_dir(REPO, text_bench, base_dir=t, home=home, config_dir=None)
        assert sorted(os.listdir(workdir)) == ["source.md", "target.md"]
        with open(text_bench, encoding="utf-8") as f1, open(os.path.join(workdir, "source.md"), encoding="utf-8") as f2:
            assert f1.read() == f2.read()                                  # unchanged, no bare check
    p = H.prompt_turn1("source.md")
    assert "source.md" in p and "source.json" not in p and H.prompt_turn1("source.json") == H.PROMPT_TURN1
    assert H.prompts_hash("source.md") != H.prompts_hash() == H.prompts_hash("source.json")
    lines = H.dry_run_lines("sonnet", "low", 6, "source.md")
    assert "source.md" in lines[2] and "source.json" not in lines[2]


def test_source_json_carries_no_top_level_fields_with_an_underscore():
    bench_names = ["bench-floor", "bench-median", "bench-label-dense", "bench-crossing-dense"]
    with tempfile.TemporaryDirectory() as t:
        home = os.path.join(t, "home")
        os.makedirs(home)
        for bench_name in bench_names:
            bench = os.path.join(REPO, "benchmarks", bench_name + ".json")
            with open(bench, encoding="utf-8") as f:
                before = f.read()
            workdir = H.make_work_dir(REPO, bench, base_dir=t, home=home, config_dir=None)
            workdir2 = H.make_work_dir(REPO, bench, base_dir=t, home=home, config_dir=None)
            with open(os.path.join(workdir, "source.json"), "rb") as f1, open(os.path.join(workdir2, "source.json"), "rb") as f2:
                raw = f1.read()
                assert raw == f2.read(), "two work directories of the same bench spec are not byte-identical"
            source, orig = json.loads(raw), json.loads(before)
            assert not any(k.startswith("_") for k in source), bench_name
            assert b"_provenance" not in raw and b"python3 ../benchmarks" not in raw
            # semantically equal, in the same order, the elements and relations too
            rest = {k: v for k, v in orig.items() if not k.startswith("_")}
            assert source == rest and list(source) == list(rest)
            assert H.read_source(bench) == (rest, ["_provenance", "_bare", "_profile"])
            assert source["elements"] == orig["elements"] and source["relations"] == orig["relations"]
            with open(bench, encoding="utf-8") as f:
                assert f.read() == before, "the bench spec in the repo has changed"
    # only the top level: a `_` in an element stays, and a spec without `_` fields stays equal
    with tempfile.TemporaryDirectory() as t:
        spec = {"_provenance": "do this", "title": "t", "_x": [1], "elements": [{"id": "a", "_n": 1}], "relations": []}
        spec_path = os.path.join(t, "bench-own.json")
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        clean, bench_names = H.read_source(spec_path)
        assert bench_names == ["_provenance", "_x"]
        assert clean == {"title": "t", "elements": [{"id": "a", "_n": 1}], "relations": []}
        without_path = os.path.join(t, "bench-without.json")
        with open(without_path, "w", encoding="utf-8") as f:
            json.dump(clean, f)
        assert H.read_source(without_path) == (clean, [])
        broken = os.path.join(t, "bench-broken.json")
        _write(broken, "[1, 2]")
        try:
            H.read_source(broken)
        except H.UsageError as e:
            assert "not a JSON object" in str(e)
        else:
            raise AssertionError("a bench spec that is not an object should have raised a UsageError")


def test_house_rules_and_git_in_parent_dir():
    with tempfile.TemporaryDirectory() as t:
        home = os.path.join(t, "home")
        os.makedirs(home)
        for label, make in (("house-rules", lambda d: _write(
                                os.path.join(d, ".archimate-kit", "house-rules.md"), "rules\n")),
                           ("old-house-rules", lambda d: _write(
                                os.path.join(d, ".archimate-svg", "huisregels.md"), "rules\n")),
                           ("git-dir", lambda d: os.makedirs(os.path.join(d, ".git"))),
                           ("git-file", lambda d: _write(os.path.join(d, ".git"), "gitdir: x\n"))):
            parent_dir = os.path.join(t, label)
            os.makedirs(os.path.join(parent_dir, "deeper"))
            make(parent_dir)
            try:
                H.make_work_dir(REPO, BENCH, base_dir=os.path.join(parent_dir, "deeper"),
                               home=home, config_dir=None)
            except H.UsageError as e:
                assert os.path.realpath(parent_dir) in str(e), f"{label}: the folder is not in {e}"
            else:
                raise AssertionError(f"{label}: should have raised a UsageError")
            assert os.listdir(os.path.join(parent_dir, "deeper")) == [], "work directory not cleaned up"


def test_personal_skill_dir_also_under_config_dir():
    with tempfile.TemporaryDirectory() as t:
        workdir = os.path.join(t, "work")
        os.makedirs(workdir)
        for sub in (".copilot", ".agents", ".claude"):
            home = os.path.join(t, "home" + sub)
            dir_ = os.path.join(home, sub, "skills", "archimate-svg")
            os.makedirs(dir_)
            try:
                H.check_environment(workdir, home=home, config_dir=None)
            except H.UsageError as e:
                assert dir_ in str(e)
            else:
                raise AssertionError(f"{sub}: should have raised a UsageError")
        # under CLAUDE_CONFIG_DIR, as a parameter and as an environment variable
        clean = os.path.join(t, "clean-home")
        os.makedirs(clean)
        cfg = os.path.join(t, "cfg")
        os.makedirs(os.path.join(cfg, "skills", "archimate-svg"))
        for kwargs, env in (({"config_dir": cfg}, None), ({}, cfg)):
            previous = os.environ.pop("CLAUDE_CONFIG_DIR", None)
            if env:
                os.environ["CLAUDE_CONFIG_DIR"] = env
            try:
                H.check_environment(workdir, home=clean, **kwargs)
            except H.UsageError as e:
                assert os.path.join(cfg, "skills", "archimate-svg") in str(e)
            else:
                raise AssertionError("CLAUDE_CONFIG_DIR/skills/archimate-svg should have stopped the run")
            finally:
                os.environ.pop("CLAUDE_CONFIG_DIR", None)
                if previous is not None:
                    os.environ["CLAUDE_CONFIG_DIR"] = previous
        # without copies of the skill, the assert passes
        H.check_environment(workdir, home=clean, config_dir=os.path.join(t, "empty"))


def _spec_texts(capability):
    """The main spec of `capability` and the delta specs of the open changes, as one text."""
    paths = [os.path.join(REPO, "openspec", "specs", capability, "spec.md")]
    changes = os.path.join(REPO, "openspec", "changes")
    for name in sorted(os.listdir(changes) if os.path.isdir(changes) else []):
        delta = os.path.join(changes, name, "specs", capability, "spec.md")
        if name != "archive" and os.path.isfile(delta):
            paths.append(delta)
    texts = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            texts.append(f.read())
    return "\n".join(texts)


def test_the_fast_path_literal_matches_the_plugin():
    # fast_path looks for the green RESULT line as a literal; the plugin pads the label to
    # LABEL_WIDTH. Built by the plugin itself, in a subprocess (this test imports only the stdlib).
    scripts = os.path.join(REPO, "plugins", "archimate-kit", "skills", "view", "scripts")
    code = ("import sys; sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1]); "
            "from archimate_kit import chain; print(chain._summary_row('RESULT', 'exit 0'))")
    out = subprocess.run([sys.executable, "-c", code, scripts], capture_output=True, text=True,
                         check=True).stdout.rstrip("\n")
    assert out == H.GREEN_RESULTS[0], (out, H.GREEN_RESULTS[0])


def test_the_defaults_have_one_name():
    # The defaults of `run` live in DEFAULT_*; the help and the spec quote the values.
    # Whoever changes a default sees here every place that has to follow.
    args = H.build_parser().parse_args(["run", "--ref", "HEAD", "--spec", "bench-floor"])
    assert (args.model, args.effort, args.max_usd, args.timeout) == (
        H.DEFAULT_MODEL, H.DEFAULT_EFFORT, H.DEFAULT_MAX_USD, H.DEFAULT_TIMEOUT)
    usd = H._amount(H.DEFAULT_MAX_USD)
    shown = (f"(default {H.DEFAULT_MODEL})", f"(default {H.DEFAULT_EFFORT})", f"(default {usd})",
             f"(default {H.DEFAULT_TIMEOUT})")
    help_text = " ".join(_harness("run", "--help").stdout.split())
    spec = _spec_texts("agent-measurement")
    for phrase in shown:
        assert phrase in help_text, phrase
        assert phrase in spec, f"agent-measurement does not quote {phrase}"
    for flag in (f"--model {H.DEFAULT_MODEL}", f"--effort {H.DEFAULT_EFFORT}", f"--max-budget-usd {usd}"):
        assert flag in spec, f"agent-measurement does not quote {flag}"


def _dry(*extra, env=None):
    return _harness("run", "--ref", "HEAD", "--spec", "bench-floor", *extra, env=env)


def _lines_with_claude(out):
    return [r for r in out.stdout.splitlines() if r.startswith("claude -p ")]


def test_dry_run_without_process_and_without_temp_dir():
    with tempfile.TemporaryDirectory() as t:
        bin_ = os.path.join(t, "bin")
        os.makedirs(bin_)
        os.symlink(shutil.which("git"), os.path.join(bin_, "git"))
        marker = os.path.join(t, "marker")
        _marker_claude(bin_, marker)
        custom_tmp = os.path.join(t, "tmp")
        os.makedirs(custom_tmp)
        runlog = os.path.join(HERE, "harness-runs.jsonl")
        runlog_before = open(runlog, "rb").read() if os.path.exists(runlog) else None
        status_before = _status(REPO)
        env = _env_without_metrics_hook(PATH=bin_, TMPDIR=custom_tmp)
        out = _dry(env=env)
        assert out.returncode == 0, out.stderr
        assert not os.path.exists(marker), "the dry run started claude"
        assert os.listdir(custom_tmp) == [], "the dry run created a temp directory"
        assert _status(REPO) == status_before
        assert (open(runlog, "rb").read() if os.path.exists(runlog) else None) == runlog_before
        assert "# turn 1" in out.stdout and "# turn 2" in out.stdout
        lines = _lines_with_claude(out)
        assert len(lines) == 2
        assert all("--output-format stream-json" in r for r in lines)
        assert "--resume <SESSION_ID>" in lines[1] and "--resume" not in lines[0]
        assert "approve" in lines[1] and "embedding" in lines[1]
        # turn 1 asks only for the diagram (target document, source, default gate) and does not tell the
        # agent to stop: criterion 1 measures whether the skill itself stops at the gate
        assert all(w in lines[0] for w in ("target.md", "source.json", "stays at its default"))
        assert not any(w in lines[0].lower() for w in ("stop", "wait", "confirm"))
        assert "--plugin-dir <PLUGINDIR>" in lines[1] and "<WORKDIR>" in out.stdout
        # without claude on the PATH the result is the same: exit 0
        without_claude = _dry(env=_env_without_metrics_hook(PATH=_path_dir_without_claude(t)))
        assert without_claude.returncode == 0 and without_claude.stdout == out.stdout
        # an unknown ref or a missing argument: message on stderr and exit 2
        for args in (("run", "--ref", "no-such-ref", "--spec", "bench-floor"),
                     ("run", "--spec", "bench-floor"), ("run", "--ref", "HEAD"),
                     ("run", "--ref", "HEAD", "--spec", "no-such-spec")):
            failed = _harness(*args)
            assert failed.returncode == 2 and failed.stderr.strip() and failed.stdout == "", args


def test_two_arms_byte_identical():
    tag = _harness("run", "--ref", "HEAD", "--spec", "bench-floor")
    worktree_run = _harness("run", "--ref", H.WORKTREE, "--spec", "bench-floor")
    assert tag.returncode == 0 and worktree_run.returncode == 0
    assert tag.stdout == worktree_run.stdout and tag.stdout.strip()
    claude = _lines_with_claude(tag)
    assert claude == _lines_with_claude(worktree_run) and len(claude) == 2
    assert "<PLUGINDIR>" in tag.stdout and "<WORKDIR>" in tag.stdout
    assert REPO not in tag.stdout and tempfile.gettempdir() not in tag.stdout


def test_plugin_dir_with_claude_md_or_dot_claude_is_refused():
    # the plugin directory is an `--add-dir`: a CLAUDE.md or .claude/ in it would change the context of the run
    with tempfile.TemporaryDirectory() as t:
        _write(os.path.join(t, "clean", "skills", "archimate-svg", "SKILL.md"), "x")
        H.check_plugin_dir(os.path.join(t, "clean"))                       # no error
        for parts in (("skills", "CLAUDE.md"), ("skills", "archimate-svg", "claude.local.md"),
                    (".claude", "skills", "x", "SKILL.md")):
            dir_ = os.path.join(t, "_".join(parts))
            _write(os.path.join(dir_, *parts), "x")
            try:
                H.check_plugin_dir(dir_)
            except H.UsageError as e:
                assert "--add-dir" in str(e), e
            else:
                raise AssertionError(f"{parts} was not refused")


def test_options_visible_and_forbidden_flags_absent():
    import shlex
    out = _dry()
    lines = _lines_with_claude(out)
    for line in lines:
        for required in ("--setting-sources project,local", "--strict-mcp-config",
                        "--permission-prompts none", "--model sonnet", "--effort low",
                        "--disallowedTools AskUserQuestion WebFetch WebSearch",
                        "--max-budget-usd 6", "--verbose",
                        "--plugin-dir <PLUGINDIR> --add-dir <PLUGINDIR>",
                        "--settings '{\"enabledPlugins\":{\"plugin-authoring@builtin\":false}}'"):
            assert required in line, f"{required!r} is missing from {line[:80]}"
        for forbidden in ("--max-turns", "--bare", "--no-session-persistence"):
            assert forbidden not in line
        argv = shlex.split(line)
        allowed = argv[argv.index("--allowedTools") + 1:]
        allowed = allowed[:next((i for i, a in enumerate(allowed)
                                       if a.startswith("--")), len(allowed))]
        assert "Bash" not in allowed, "a bare Bash in --allowedTools"
        assert "Bash(python3 *)" in allowed and "Skill" in allowed
        assert "Bash(for *)" not in allowed, "a pattern that the claude parser never allows"
        assert all(a.startswith("Bash(") or "(" not in a for a in allowed)
    # the flags used are exactly the expected set, and each one exists in `claude --help`
    import re
    used_flags = set(re.findall(r"--[A-Za-z-]+", out.stdout))
    assert used_flags == {"--add-dir", "--allowedTools", "--disallowedTools", "--effort", "--max-budget-usd",
                        "--mcp-config", "--model", "--output-format", "--permission-prompts",
                        "--plugin-dir", "--resume", "--setting-sources", "--settings",
                        "--strict-mcp-config", "--tools", "--verbose"}, used_flags
    if shutil.which("claude"):
        help_run = subprocess.run(["claude", "--help"], capture_output=True, text=True, timeout=60)
        assert used_flags <= set(re.findall(r"--[A-Za-z-]+", help_run.stdout)), \
            used_flags - set(re.findall(r"--[A-Za-z-]+", help_run.stdout))
    # a custom model, effort and budget cap appear in both lines
    custom = _dry("--model", "opus", "--effort", "high", "--max-usd", "3")
    assert custom.returncode == 0
    for line in _lines_with_claude(custom):
        assert "--model opus" in line and "--effort high" in line and "--max-budget-usd 3" in line


def test_execute_without_claude():
    with tempfile.TemporaryDirectory() as t:
        out = _dry("--execute", env=_env_without_metrics_hook(PATH=_path_dir_without_claude(t)))
        assert out.returncode == 2, out.stdout + out.stderr
        assert "claude" in out.stderr and out.stdout == ""


# ── Synthetic stream-json ─────────────────────────────────────────────────
# Everything is built in code, with made-up ids and file names. The
# init helper carries `apiKeySource: "none"` by default: without it every
# fixture fails the authentication assert.
def ev_init(plugins=None, source="none", session="s1", model="claude-test-model-1",
            tools=None, **extra):
    ev = {"type": "system", "subtype": "init", "session_id": session, "model": model,
          "tools": tools or ["Skill", "Read", "Write", "Edit", "Glob", "Grep", "Bash"],
          "plugins": [{"name": "archimate-kit", "path": "<PLUGINDIR>", "source": "archimate-kit@inline"}]
          if plugins is None else plugins}
    if source is not None:
        ev["apiKeySource"] = source
    ev.update(extra)
    return ev


def ev_usage(input_tokens=3, creation_tokens=100, read_tokens=1000, output_tokens=50):
    return {"input_tokens": input_tokens, "cache_creation_input_tokens": creation_tokens,
            "cache_read_input_tokens": read_tokens, "output_tokens": output_tokens}


def ev_assistant(mid, *blocks, usage=None):
    return {"type": "assistant", "message": {
        "id": mid, "role": "assistant", "content": list(blocks),
        "usage": usage if usage is not None else ev_usage()}}


def text_block(content):
    return {"type": "text", "text": content}


def tool_block(tid, tool_name, **tool_input):
    return {"type": "tool_use", "id": tid, "name": tool_name, "input": tool_input}


def ev_tool_result(tid, content):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": content}]}}


def ev_result(result_text="done", subtype="success", session="s1", usd=0.42, duration_ms=61000,
              turn_count=7, usage=None, denied_calls=(), is_error=None):
    """A result event. `is_error` follows the subtype by default; the CLI also sets it
    to true with subtype `success` if there was an error (an expired OAuth session),
    so pass it explicitly in that case."""
    return {"type": "result", "subtype": subtype,
            "is_error": (subtype != "success") if is_error is None else is_error,
            "result": result_text, "session_id": session, "total_cost_usd": usd,
            "duration_ms": duration_ms, "num_turns": turn_count,
            "usage": usage if usage is not None else ev_usage(),
            "permission_denials": [_denial_item(i, w) for i, w in enumerate(denied_calls)]}


def _denial_item(i, w):
    """A `permission_denials` entry: a tool name (id `w<i>`) or `(tool_name, tool_use_id)`."""
    tool_name, tid = (w, f"w{i}") if isinstance(w, str) else w
    return {"tool_name": tool_name, "tool_use_id": tid, "tool_input": {}}


# The text `claude` 2.1.268 wraps around every denial in a session without an approval prompt; the
# reason follows it. The result event carries only `tool_name`, `tool_use_id` and `tool_input`: the
# reason is in the `permission_denied` event and in the tool_result of the same call.
DENIAL_PREFIX = ("Permission for this tool use was denied. It requires approval, and this session "
                 "has no approval surface \u2014 nobody can answer a permission prompt here \u2014 so it "
                 "was denied automatically. The action was NOT performed; do not claim it succeeded, "
                 "and do not retry it: this action, and anything else that requires approval, will "
                 "be denied the same way for the rest of this session. Tell the user what was "
                 "blocked and why you needed it, then continue with the parts of the task that do "
                 "not require approval. What required approval: ")
# Four denial reasons in the form `claude` reports them (paths made up), plus one for `find /`.
REASON_PARSER = "Contains brace with quote character (expansion obfuscation)"
REASON_LS = ("ls in '/elsewhere/plugins/scripts' was blocked. For security, Claude Code may only list "
            "files in the allowed working directories for this session: '/elsewhere/workdir'.")
# The verbatim form of a `find /` denial, with made-up allowed directories.
REASON_FIND = ("find in '/' was blocked. For security, Claude Code may only search files in the "
              "allowed working directories for this session: '/elsewhere/workdir', "
              "'/elsewhere/plugin'.")
REASON_PART = ("This Bash command contains multiple operations. The following part requires "
              "approval: grep -n \"pos\" \"/elsewhere/references/notation.md\"")
REASON_CHAIN = ("This Bash command contains multiple operations. The following part requires "
               "approval: tail -10 && python3 \"$S/archimate-svg.py\" x.json --check")
# A denial of a read outside the allowed directories: also a pattern outcome.
REASON_READ_BOUNDARY = "Claude requested permissions to read from /elsewhere/x.md, but you haven't granted it yet."
TOOL_INPUT = {"Bash": {"command": "echo x"}, "Read": {"file_path": "/elsewhere/x.md"},
               "Write": {"file_path": "x.txt", "content": ""}}


def ev_denial(tid, reason, tool="Bash"):
    """The event with which `claude` reports a denial, with the reason after `DENIAL_PREFIX`."""
    return {"type": "system", "subtype": "permission_denied", "tool_name": tool, "tool_use_id": tid,
            "decision_reason_type": "asyncAgent",
            "decision_reason": "no approval surface in this session; permission request denied automatically",
            "message": DENIAL_PREFIX + reason, "uuid": "u-" + tid, "session_id": "s1"}


def denial_events(tid, reason, tool="Bash"):
    """The events of one denied call: the `tool_use`, the `permission_denied` event and the
    tool_result. Without `reason`, claude reports nothing and the tool_result has no marker."""
    events = [ev_assistant("m-" + tid, tool_block(tid, tool, **TOOL_INPUT[tool]))]
    if reason is None:
        return events + [ev_tool_result(tid, "Permission denied")]
    return events + [ev_denial(tid, reason, tool), ev_tool_result(tid, DENIAL_PREFIX + reason)]


def with_denials(step, *denied_calls):
    """The turn `step` with denied calls `(tool, reason)` (ids `w0`, `w1`, …) right after the
    init event; the result event counts them."""
    events, result = step["events"][:-1], step["events"][-1]
    new_events = [events[0]]
    for i, (tool, reason) in enumerate(denied_calls):
        new_events += denial_events(f"w{i}", reason, tool)
    result = dict(result, permission_denials=[_denial_item(i, (tool, f"w{i}"))
                                              for i, (tool, _) in enumerate(denied_calls)])
    return dict(step, events=new_events + events[1:] + [result])


# ── Group 4 — extraction from stream-json ─────────────────────────────────
PLUGIN, WORKDIR = "/plugin-dir-for-test", "/workdir-for-test"


def _extract(events, earlier=None):
    return H.extract_turn(events, PLUGIN, WORKDIR, earlier)


def test_usage_per_message_id_deduplicated():
    # one message in two events (text block and tool call), both with the same usage: our own sum
    # (`usage_stream`, also the fallback without a result event) counts it once
    events = [ev_init(),
              ev_assistant("m1", text_block("reading"), usage=ev_usage(3, 100, 1000, 50)),
              ev_assistant("m1", tool_block("t1", "Read", file_path="a.md"),
                           usage=ev_usage(3, 100, 1000, 50)),
              ev_tool_result("t1", "content")]
    b = _extract(events)                                 # no result event: our own sum is the outcome
    assert (b["input"], b["cache_creation"], b["cache_read"], b["output"]) == (3, 100, 1000, 50)
    assert b["usage_stream"] == {"input": 3, "cache_creation": 100, "cache_read": 1000, "output": 50}
    # with a result event the four numbers come from `result.usage`; our own sum stays alongside
    b = _extract(events + [ev_result(usage=ev_usage(3, 100, 1000, 700))])
    assert (b["input"], b["cache_creation"], b["cache_read"], b["output"]) == (3, 100, 1000, 700)
    assert b["usage_stream"]["output"] == 50
    # the last usage seen counts, and that is the highest output
    events = [ev_assistant("m1", text_block("a"), usage=ev_usage(3, 100, 1000, 20)),
              ev_assistant("m1", tool_block("t1", "Read"), usage=ev_usage(3, 100, 1000, 50))]
    assert _extract(events)["usage_stream"]["output"] == 50
    # without events: zeros, no error
    empty = _extract([])
    assert (empty["input"], empty["peak_context"], empty["usd"], empty["usage_stream"]["output"]) == (0, 0, 0.0, 0)


def test_message_that_returns_in_turn_2_is_not_counted_again():
    # the dedupe works on our own sum and the peak context; the numbers of the turn follow `result.usage`
    seen_ids = set()
    turn1 = _extract([ev_assistant("m1", usage=ev_usage(1, 10, 100, 5)),
                         ev_result(usage=ev_usage(1, 10, 100, 55))], seen_ids)
    turn2 = _extract([ev_assistant("m1", usage=ev_usage(1, 10, 100, 5)),
                         ev_assistant("m2", usage=ev_usage(2, 20, 200, 7)),
                         ev_result(usage=ev_usage(2, 20, 200, 77))], seen_ids)
    assert turn1["usage_stream"]["output"] == 5 and turn2["usage_stream"]["output"] == 7
    assert turn2["usage_stream"]["input"] == 2           # m1 from turn 1 is not counted again in turn 2
    assert turn1["output"] == 55 and turn2["output"] == 77 and turn2["input"] == 2
    total = H.total_of([turn1, turn2])
    assert (total["input"], total["cache_creation"], total["cache_read"], total["output"]) \
        == (3, 30, 300, 132)
    assert total["usage_stream"] == {"input": 3, "cache_creation": 30, "cache_read": 300, "output": 12}
    assert seen_ids == {"m1", "m2"}


def test_totals_and_peak_context():
    # peak: the maximum of input + cache_creation + cache_read over the unique messages
    b1 = _extract([ev_assistant("a", usage=ev_usage(100, 0, 1000, 10)),     # 1100
                     ev_assistant("b", usage=ev_usage(200, 1000, 3000, 10)),  # 4200
                     ev_assistant("c", usage=ev_usage(300, 600, 3000, 10)),   # 3900
                     ev_result(usd=0.42, duration_ms=61000, turn_count=7, usage=ev_usage(600, 1600, 7000, 300))])
    assert b1["peak_context"] == 4200
    assert (b1["usd"], b1["duration_ms"], b1["num_turns"]) == (0.42, 61000, 7)
    b2 = _extract([ev_assistant("d", usage=ev_usage(1000, 1000, 3000, 70)),
                     ev_result(usd=0.30, duration_ms=40000, turn_count=5, usage=ev_usage(1000, 1000, 3000, 700))])
    assert b2["peak_context"] == 5000
    total = H.total_of([b1, b2])
    assert (total["usd"], total["duration_ms"], total["num_turns"]) == (0.72, 101000, 12)
    assert total["peak_context"] == 5000
    assert total["output"] == 300 + 700     # the turn values stay separate in b1 and b2
    assert b1["output"] == 300 and b2["output"] == 700


# ── The cost of a run ─────────────────────────────────────────────────────
def _model_usage(input_tokens, creation_tokens, read_tokens, output_tokens, model="claude-sonnet-5-5"):
    return {model: {"inputTokens": input_tokens, "outputTokens": output_tokens,
                    "cacheReadInputTokens": read_tokens, "cacheCreationInputTokens": creation_tokens,
                    "costUSD": 0.0}}


def ev_result_cost(usd, usage, model_usage, session="s1"):
    """A result event with `total_cost_usd`, `usage` and `modelUsage` (four token counts each,
    in the order input, cache_creation, cache_read, output)."""
    return dict(ev_result(session=session, usd=usd, usage=ev_usage(*usage)),
                modelUsage=_model_usage(*model_usage))


def _close(a, b):
    return abs(a - b) < 1e-9


def test_cost_cumulative_after_resume():
    # a sample run (claude 2.1.337): turn 2 reports the session total in
    # `total_cost_usd` and `modelUsage` (turn 1 plus its own `usage`), so its own cost is the difference
    t1 = ev_result_cost(0.11295749999999999, (10, 18901, 73435, 2999), (10, 18901, 73435, 2999))
    t2 = ev_result_cost(0.12427059999999998, (4, 836, 50011, 296), (14, 19737, 123446, 3295))
    assert H.reports_session_total(t2, t1) and not H.reports_session_total(t1, None)
    costs, run_cost, basis = H.turn_costs([t1, t2])
    assert basis == "cumulative"
    assert costs == [0.112957, 0.011313], costs
    assert run_cost == 0.12427, run_cost      # the rounded turns add up to the run (last value 0.124271, not 0.237228)
    # three resumed turns: each turn costs the step over the previous one
    t3 = ev_result_cost(0.15, (2, 100, 60000, 50), (16, 19837, 183446, 3345))
    costs, run_cost, basis = H.turn_costs([t1, t2, t3])
    assert basis == "cumulative" and costs[2] == round(0.15 - 0.12427059999999998, 6)
    assert run_cost == round(sum(costs), 6) and _close(run_cost, 0.149999)
    # the scenario in the spec: 0.10, 0.15 and 0.25 as session totals cost 0.10, 0.05 and 0.10
    steps = [ev_result_cost(0.10, (1, 10, 100, 10), (1, 10, 100, 10)),
             ev_result_cost(0.15, (1, 10, 100, 10), (2, 20, 200, 20)),
             ev_result_cost(0.25, (1, 10, 100, 10), (3, 30, 300, 30))]
    assert H.turn_costs(steps) == ([0.1, 0.05, 0.1], 0.25, "cumulative")
    # a second model in `modelUsage` (a helper call) does not break the evidence
    t2_helper = dict(t2, modelUsage={**t2["modelUsage"], **_model_usage(5, 0, 0, 20, model="claude-haiku")})
    assert H.turn_costs([t1, t2_helper])[2] == "cumulative"


def test_cost_per_call_is_summed():
    # claude 2.1.268: every turn reports its own call. Turn 2 may well cost more than turn 1 (bench-median:
    # 0.33, then 1.84); with `modelUsage` that covers only the turn itself, the turns are summed.
    t1 = ev_result_cost(0.33, (10, 20000, 70000, 3000), (10, 20000, 70000, 3000))
    t2 = ev_result_cost(1.84, (40, 87000, 4600000, 56000), (40, 87000, 4600000, 56000))
    costs, run_cost, basis = H.turn_costs([t1, t2])
    assert (costs, basis) == ([0.33, 1.84], "sum") and _close(run_cost, 2.17)
    # the same with a helper model in turn 2: still far below turn 1 plus its own usage
    t2_helper = dict(t2, modelUsage={**t2["modelUsage"], **_model_usage(5, 0, 0, 20, model="claude-haiku")})
    assert H.turn_costs([t1, t2_helper])[2] == "sum"
    # a lower value than the previous turn can only be per call, whatever `modelUsage` says
    t1_dear = ev_result_cost(0.50, (10, 18901, 73435, 2999), (10, 18901, 73435, 2999))
    t2_cheap = ev_result_cost(0.12, (4, 836, 50011, 296), (14, 19737, 123446, 3295))
    costs, run_cost, basis = H.turn_costs([t1_dear, t2_cheap])
    assert (costs, basis) == ([0.5, 0.12], "sum") and _close(run_cost, 0.62)
    # without `modelUsage` (an older CLI) or with another session: no evidence, so summed
    plain = [ev_result(usd=0.42), ev_result(usd=0.50)]
    assert H.turn_costs(plain) == ([0.42, 0.5], 0.92, "sum")
    t2_other = dict(ev_result_cost(0.12427059999999998, (4, 836, 50011, 296), (14, 19737, 123446, 3295)),
                    session_id="s2")
    t1 = ev_result_cost(0.11295749999999999, (10, 18901, 73435, 2999), (10, 18901, 73435, 2999))
    assert H.turn_costs([t1, t2_other])[2] == "sum"


def test_cost_heavy_helper_model_is_not_a_session_total():
    # per call, turn 2 dearer and bigger than turn 1, with a heavy helper model: all of `modelUsage` together
    # exceeds turn 1 plus the own `usage`, but no model grew by exactly the own `usage`, so it is summed
    t1 = ev_result_cost(0.30, (10, 20000, 80000, 0), (10, 20000, 80000, 0))
    t2 = dict(ev_result_cost(0.60, (10, 30000, 120000, 0), (10, 30000, 120000, 0)))
    t2["modelUsage"] = {**t2["modelUsage"], **_model_usage(0, 0, 200000, 0, model="claude-haiku")}
    assert not H.reports_session_total(t2, t1)
    assert H.turn_costs([t1, t2]) == ([0.3, 0.6], 0.9, "sum")


def _since_last(cost, input_tokens, creation_tokens, read_tokens, output_tokens, model="claude-sonnet-5-5"):
    """`model_usage_since_last_result` in the shape claude 2.1.337 writes it (one model)."""
    return {model: {"inputTokens": input_tokens, "outputTokens": output_tokens,
                    "cacheReadInputTokens": read_tokens, "cacheCreationInputTokens": creation_tokens,
                    "webSearchRequests": 0, "costUSD": cost, "contextWindow": 1000000,
                    "maxOutputTokens": 128000, "thinkingTokens": 0,
                    "cacheCreationEphemeral5mInputTokens": 0,
                    "cacheCreationEphemeral1hInputTokens": creation_tokens, "canonicalModel": model,
                    "provider": "firstParty", "costBasis": "list"}}


def test_cost_from_model_usage_since_last_result():
    # the same sample run as claude 2.1.337 writes it: cumulative `total_cost_usd` and `modelUsage`,
    # and per turn `model_usage_since_last_result` with the cost of this turn's calls only
    t1 = dict(ev_result_cost(0.11295749999999999, (10, 18901, 73435, 2999), (10, 18901, 73435, 2999)),
              model_usage_since_last_result=_since_last(0.11295749999999999, 10, 18901, 73435, 2999))
    t2 = dict(ev_result_cost(0.12427059999999998, (4, 836, 50011, 296), (14, 19737, 123446, 3295)),
              model_usage_since_last_result=_since_last(0.0113131, 4, 836, 50011, 296))
    warnings = []
    assert H.turn_costs([t1, t2], warnings.append) == ([0.112957, 0.011313], 0.12427, "per_turn")
    assert warnings == []                     # the inference (the difference) agrees with the CLI
    # the scenario in the spec
    r1 = dict(ev_result_cost(0.1123227, (10, 18939, 73367, 2921), (10, 18939, 73367, 2921)),
              model_usage_since_last_result=_since_last(0.1123227, 10, 18939, 73367, 2921))
    r2 = dict(ev_result_cost(0.121794, (4, 691, 49993, 170), (14, 19630, 123360, 3091)),
              model_usage_since_last_result=_since_last(0.0094713, 4, 691, 49993, 170))
    assert H.turn_costs([r1, r2], warnings.append) == ([0.112323, 0.009471], 0.121794, "per_turn")
    assert warnings == []
    # the CLI's own cost wins, also where the inference has no evidence; the disagreement is reported
    t2_bare = {k: v for k, v in t2.items() if k != "modelUsage"}
    assert H.turn_costs([t1, t2_bare], warnings.append) == ([0.112957, 0.011313], 0.12427, "per_turn")
    assert len(warnings) == 1 and warnings[0].startswith("turn 2: the CLI's own cost (0.011313 USD")
    # two models: their `costUSD` add up
    t2_two = dict(t2, model_usage_since_last_result={**t2["model_usage_since_last_result"],
                                                     **_since_last(0.002, 5, 0, 0, 20, model="claude-haiku")})
    assert H.turn_costs([t1, t2_two])[0] == [0.112957, 0.013313]
    # an unusable `costUSD` counts as absent: the inference takes over
    t2_broken = dict(t2, model_usage_since_last_result={"claude-sonnet-5-5": {"costUSD": "0.01"}})
    assert H.turn_costs([t1, t2_broken]) == ([0.112957, 0.011313], 0.12427, "cumulative")
    # mixed: a turn 1 with the field and a turn 2 inferred as a session total
    assert H.turn_costs([t1, {k: v for k, v in t2.items() if k != "model_usage_since_last_result"}])[2] \
        == "cumulative"


def test_cost_warns_when_a_turn_is_summed_without_evidence():
    # the same session, turn 2 no cheaper, but no `modelUsage` and no own cost: summed, with a warning
    warnings = []
    assert H.turn_costs([ev_result(usd=0.42), ev_result(usd=0.50)], warnings.append)[2] == "sum"
    assert len(warnings) == 1 and "without evidence of a session total" in warnings[0]
    warnings.clear()
    H.turn_costs([ev_result(usd=0.42), ev_result(usd=0.30)], warnings.append)       # cheaper: per call, no doubt
    H.turn_costs([ev_result(usd=0.42), ev_result(usd=0.50, session="s2")], warnings.append)
    assert warnings == []


def test_cost_single_turn_and_missing_result():
    t1 = ev_result_cost(0.1123227, (10, 18939, 73367, 2921), (10, 18939, 73367, 2921))
    assert H.turn_costs([t1]) == ([0.112323], 0.112323, "sum")
    # turn 2 without a result event (timeout): it costs 0, and the run what turn 1 reported
    assert H.turn_costs([t1, None]) == ([0.112323, 0.0], 0.112323, "sum")
    assert H.turn_costs([]) == ([], 0.0, "sum")
    # settle_costs writes the own cost into the turns; `usd_reported` keeps what the CLI reported
    t2 = ev_result_cost(0.121794, (4, 691, 49993, 170), (14, 19630, 123360, 3091))
    turns = [_extract([t1]), _extract([t2])]
    assert [b["usd_reported"] for b in turns] == [0.1123227, 0.121794]
    assert H.settle_costs(turns, [t1, t2]) == (0.121794, "cumulative")
    assert [b["usd"] for b in turns] == [0.112323, 0.009471]
    assert _extract([])["usd_reported"] is None


def test_cost_in_the_run_log_record():
    # through the whole run: the record keeps the reported values, the own cost per turn and the basis
    step1, step2 = turn_1(), turn_2()
    step1["events"][-1].update(total_cost_usd=1.5, usage=ev_usage(10, 1000, 5000, 400),
                               modelUsage=_model_usage(10, 1000, 5000, 400))
    step2["events"][-1].update(total_cost_usd=2.0, usage=ev_usage(4, 100, 3000, 60),
                               modelUsage=_model_usage(14, 1100, 8000, 460))
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [step1, step2])
        assert u.error is None, u.error
        line = u.lines[0]
        assert [b["usd_reported"] for b in line["turns"]] == [1.5, 2.0]
        assert [b["usd"] for b in line["turns"]] == [1.5, 0.5]
        assert (line["total"]["usd"], line["total"]["cost_basis"]) == (2.0, "cumulative")
        assert line["evaluation"] == H.EVALUATION_VERSION
    with tempfile.TemporaryDirectory() as t:                     # without `modelUsage`: summed, as before
        u = run_fake(t, [turn_1(), turn_2()])
        line = u.lines[0]
        assert (line["total"]["usd"], line["total"]["cost_basis"]) == (2.0, "sum")
        assert "harness: turn" not in u.stderr.getvalue()        # turn 2 is cheaper: per call, no doubt
    step1["events"][-1]["model_usage_since_last_result"] = _since_last(1.5, 10, 1000, 5000, 400)
    step2["events"][-1]["model_usage_since_last_result"] = _since_last(0.5, 4, 100, 3000, 60)
    with tempfile.TemporaryDirectory() as t:                     # the CLI's own cost per turn
        u = run_fake(t, [step1, step2])
        line = u.lines[0]
        assert [b["usd"] for b in line["turns"]] == [1.5, 0.5]
        assert (line["total"]["usd"], line["total"]["cost_basis"]) == (2.0, "per_turn")
        assert "harness: turn" not in u.stderr.getvalue()


def test_tools_and_approvals():
    events = [ev_assistant("m1", tool_block("t1", "Bash", command="ls"), tool_block("t2", "Bash", command="ls"),
                           tool_block("t3", "Write", file_path="a"), tool_block("t4", "Read", file_path="a"),
                           tool_block("t5", "Read", file_path="b"), tool_block("t6", "Read", file_path="c"),
                           tool_block("t7", "Skill", skill="archimate-svg")),
              # the same tool_use block in a second event is not counted twice
              ev_assistant("m1", tool_block("t1", "Bash", command="ls")),
              ev_result()]
    b = _extract(events)
    assert b["tools"] == {"Bash": 2, "Write": 1, "Read": 3, "Skill": 1}
    assert b["approvals"] == 3
    b = _extract([ev_assistant("m", tool_block("e", "Edit", file_path="x"))])
    assert b["approvals"] == 1


def test_reads_per_reference_file():
    procedure = os.path.join(PLUGIN, "skills", "archimate-svg", "references", "procedure.md")
    diagram = os.path.join("/somewhere-else", "diagram.png")
    events = [ev_assistant("m1", tool_block("t1", "Read", file_path=procedure),
                           tool_block("t2", "Read", file_path=diagram),
                           tool_block("t3", "Read", file_path="target.md"),
                           tool_block("t4", "Read", file_path=os.path.join(WORKDIR, "diagram2.png"))),
              ev_tool_result("t1", "x" * 27500), ev_tool_result("t2", ""),
              ev_tool_result("t3", "stub"), ev_tool_result("t4", "")]
    b = _extract(events)
    key = "plugin/skills/archimate-svg/references/procedure.md"
    assert b["reads"][key] == {"count": 1, "bytes": 27500}
    assert b["reads"]["outside"]["count"] == 1
    assert b["reads"]["workdir/target.md"] == {"count": 1, "bytes": 4}
    assert b["reads"]["workdir/diagram2.png"]["count"] == 1
    assert b["image_reads"] == 2
    assert "/somewhere-else" not in json.dumps(b), "the absolute path is in the output"
    # all image extensions
    image_files = ["a.png", "b.jpg", "c.jpeg", "d.gif", "e.webp"]
    events = [ev_assistant("m", *[tool_block(f"i{i}", "Read", file_path=n) for i, n in enumerate(image_files)])]
    assert _extract(events)["image_reads"] == 5
    # a path via a symlink-like detour counts after realpath
    with tempfile.TemporaryDirectory() as t:
        real = os.path.join(t, "real")
        os.makedirs(os.path.join(real, "skills"))
        link = os.path.join(t, "link")
        os.symlink(real, link)
        events = [ev_assistant("m", tool_block("a", "Read", file_path=os.path.join(link, "skills", "x.md")))]
        b = H.extract_turn(events, real, WORKDIR)
        assert "plugin/skills/x.md" in b["reads"]


def test_bash_by_category():
    chain = "python3 /p/skills/archimate-svg/scripts/archimate-svg-controle.py target.json && rsvg-convert -w 700 target.svg -o p.png"
    events = [ev_assistant("m1", tool_block("a", "Bash", command=chain),
                           tool_block("b", "Bash", command="rsvg-convert -w 700 target.svg -o p.png"),
                           tool_block("c", "Bash", command="magick target.svg p.png"),
                           tool_block("d", "Bash", command="ls"),
                           tool_block("e", "Bash", command="python3 /p/scripts/archimate-nesting-toets.py target.json")),
              ev_tool_result("a", "x" * 5), ev_tool_result("b", "y" * 10), ev_tool_result("c", "z" * 20),
              ev_tool_result("d", "w" * 3), ev_tool_result("e", "")]
    bash = _extract(events)["bash"]
    assert bash["skillscript"] == {"count": 2, "bytes": 5}
    assert bash["rasterizer"] == {"count": 2, "bytes": 30}
    assert bash["other"] == {"count": 1, "bytes": 3}
    assert H.bash_category("cd work && python3 omgevingstest.py") == "skillscript"
    assert H.bash_category("echo convertible") == "other"


def _classes(allowlist=(0, ()), unresolvable=(0, ())):
    """The shape of `permission_denials`: per class the count and the tool names."""
    return {"allowlist": {"count": allowlist[0], "tools": list(allowlist[1])},
            "unresolvable": {"count": unresolvable[0], "tools": list(unresolvable[1])}}


def test_permission_denials_with_tool_names():
    # without a reason in the stream a denial counts as allowlist (err on the strict side)
    b = _extract([ev_result(denied_calls=["Bash"])])
    assert b["permission_denials"] == _classes(allowlist=(1, ["Bash"]))
    b = _extract([ev_result(denied_calls=["Bash", "Write", "Bash"])])
    assert b["permission_denials"] == _classes(allowlist=(3, ["Bash", "Write"]))
    assert _extract([ev_result()])["permission_denials"] == _classes()
    assert H.total_of([_extract([ev_result(denied_calls=["Bash"])]),
                         _extract([ev_result(denied_calls=["Write"])])])["permission_denials"] \
        == _classes(allowlist=(2, ["Bash", "Write"]))


def test_denial_class_recognizes_the_parser_reasons_and_nothing_else():
    # the four sample denials: the `for` loop is a parser denial and `ls` on a
    # path outside the work directories a work-directory denial (both `unresolvable`); the `grep`
    # and the chain stay pattern denials
    assert [H.classify_denial(r) for r in (REASON_PARSER, REASON_LS, REASON_PART, REASON_CHAIN)] \
        == ["unresolvable", "unresolvable", "allowlist", "allowlist"]
    assert H.classify_denial(REASON_READ_BOUNDARY) == "allowlist"
    # a reason from a template, a node type and the tail that `claude` sometimes appends to it
    for reason in ("Parser aborted (timeout, resource limit, or over-length)", "Parse error",
                  "Contains control characters", "Contains process_substitution",
                  "Contains shell syntax (while_statement) that cannot be statically analyzed",
                  "for-loop variable 'IFS' would overwrite tracked literal \"x\"; post-loop value "
                  "cannot be statically determined",
                  "IFS as loop variable bypasses assignment validation",
                  REASON_PARSER + "; and any tail after it"):
        assert H.classify_denial(reason) == "unresolvable", reason
    # without a recognizable reason, or with an unknown one: allowlist; and a pattern denial stays one
    # even if the command in its text contains a parser phrase (the reason does not start with it)
    for reason in (None, "", "   ", 7, "A reason nobody knows",
                  REASON_PART.replace('grep -n "pos"', "echo 'Contains control characters'"),
                  "This command requires approval"):
        assert H.classify_denial(reason) == "allowlist", reason
    # every entry is a usable start of a reason: the entry itself (filled in with `x`) matches
    for entry in H.UNRESOLVABLE_REASONS + H.WORKDIR_REASONS:
        assert H.classify_denial(entry.replace("{}", "x")) == "unresolvable", entry
    assert len(set(H.UNRESOLVABLE_REASONS)) == len(H.UNRESOLVABLE_REASONS)
    assert len(set(H.WORKDIR_REASONS)) == len(H.WORKDIR_REASONS) == 4
    # the reason from the text of a denial
    assert H.denial_reason(DENIAL_PREFIX + REASON_PARSER) == REASON_PARSER
    assert H.denial_reason("without a marker") is None and H.denial_reason(DENIAL_PREFIX) is None
    assert H.denial_reason(None) is None
    # calls are matched on `tool_use_id`, taken from the event or else from the tool_result
    events = [*denial_events("w0", REASON_PARSER), *denial_events("w1", REASON_PART),
              ev_assistant("m-w2", tool_block("w2", "Bash", command="ls x")),
              ev_tool_result("w2", DENIAL_PREFIX + REASON_LS)]            # only the tool_result carries the reason
    assert H.denial_reasons(events, ["w0", "w1", "w2", "w3", None]) \
        == {"w0": REASON_PARSER, "w1": REASON_PART, "w2": REASON_LS}
    # a `permission_denied` event about another call does not count for this one
    b = _extract([*denial_events("w0", REASON_PARSER), *denial_events("w1", REASON_PART, "Read"),
                    ev_result(denied_calls=[("Bash", "w0"), ("Read", "w1"), ("Bash", "w9")])])
    assert b["permission_denials"] == _classes(allowlist=(2, ["Bash", "Read"]), unresolvable=(1, ["Bash"]))


# The verb per command that `claude` 2.1.268 names in its denial (the denial message names a verb
# per command): `<command> in '<path>' was blocked. For security, Claude Code may only <verb> the allowed working
# directories for this session: …`.
WORKDIR_VERBS = {
    "cd": "change directories to", "ls": "list files in", "find": "search files in",
    "mkdir": "create directories in", "touch": "create or modify files in",
    "rm": "remove files from", "rmdir": "remove directories from", "mv": "move files to/from",
    "cp": "copy files to/from", "cat": "concatenate files from",
    "head": "read the beginning of files from", "tail": "read the end of files from",
    "sort": "sort contents of files from", "uniq": "filter duplicate lines from files in",
    "wc": "count lines/words/bytes in files from", "cut": "extract columns from files in",
    "paste": "merge files from", "column": "format files from", "tr": "transform text from files in",
    "file": "examine file types in", "stat": "read file stats from", "diff": "compare files from",
    "awk": "process text from files in", "gawk": "process text from files in",
    "mawk": "process text from files in", "nawk": "process text from files in",
    "strings": "extract strings from files in", "hexdump": "display hex dump of files from",
    "od": "display octal dump of files from", "base64": "encode/decode files from",
    "nl": "number lines in files from", "tac": "read files (reversed) from",
    "man": "read manual page files from", "rev": "read files (reversed lines) from",
    "fold": "wrap lines of files from", "expand": "convert tabs in files from",
    "unexpand": "convert spaces in files from", "fmt": "reformat files from",
    "comm": "compare files from", "cmp": "compare files from", "pr": "paginate files from",
    "numfmt": "reformat numbers in files from", "tsort": "sort files from",
    "grep": "search for patterns in files from", "egrep": "search for patterns in files from",
    "fgrep": "search for patterns in files from", "rg": "search for patterns in files from",
    "sed": "edit files in", "git": "access files with git from", "jq": "process JSON from files in",
    "sha256sum": "compute SHA-256 checksums for files in", "sha1sum": "compute SHA-1 checksums for files in",
    "md5sum": "compute MD5 checksums for files in",
}


def test_denial_class_counts_a_path_outside_the_workdirs_as_unresolvable():
    # the verbatim reason of a `find /` denial: like ls and the for loop, a property of the
    # headless run, not a gap in the allowlist
    assert H.classify_denial(REASON_FIND) == "unresolvable"
    # each of the 53 commands with its verb, a path with a space and an apostrophe, and the truncated
    # list of directories after the colon
    assert len(WORKDIR_VERBS) == 53
    for cmd, verb in WORKDIR_VERBS.items():
        for dirs in ("'/elsewhere/workdir'.", "'/elsewhere/workdir', '/elsewhere/plugin'.",
                       "'/elsewhere/a', '/elsewhere/b', and 3 more."):
            reason = (f"{cmd} in '/elsewhere/a folder/it's' was blocked. For security, Claude Code may only "
                     f"{verb} the allowed working directories for this session: {dirs}")
            assert H.classify_denial(reason) == "unresolvable", reason
    # the three other forms of the same sentence
    for reason in ("Output redirection to '/elsewhere/out.txt' was blocked. For security, Claude Code may only "
                  "write to files in the allowed working directories for this session: '/elsewhere/workdir'.",
                  "Input redirection from '/elsewhere/in.txt' was blocked. For security, Claude Code may only "
                  "read files in the allowed working directories for this session: '/elsewhere/workdir'.",
                  "get-content targeting '/elsewhere/x.txt' was blocked. For security, Claude Code may only "
                  "access files in the allowed working directories for this session: '/elsewhere/workdir'."):
        assert H.classify_denial(reason) == "unresolvable", reason
    # the paths do not matter: a different value in the first or second slot, even without a list of
    # directories after it
    assert H.classify_denial("ls in '/' was blocked. For security, Claude Code may only list files in the "
                          "allowed working directories for this session:") == "unresolvable"
    # what does not fall under it stays `allowlist`: a denial by a deny rule, a read by the
    # `Read` tool, another "For security" sentence, and a text that carries the sentence only in a command
    for reason in ("ls in '/elsewhere/x' was blocked by a deny rule",
                  REASON_READ_BOUNDARY,
                  "cd with two or more directory arguments requires manual approval.",
                  "Commands that change directories and perform write operations require explicit approval "
                  "to ensure paths are evaluated correctly. For security, Claude Code cannot automatically "
                  "determine the final working directory when 'cd' is used in compound commands.",
                  "This Bash command contains multiple operations. The following part requires approval: "
                  "echo \"find in '/' was blocked. For security, Claude Code may only search files in the "
                  "allowed working directories for this session:\""):
        assert H.classify_denial(reason) == "allowlist", reason
    # the class follows from the reason in the stream: a `find /` denial counts separately
    events = denial_events("w0", REASON_FIND)
    b = _extract([*events, ev_result(denied_calls=[("Bash", "w0")])])
    assert b["permission_denials"] == _classes(unresolvable=(1, ["Bash"]))


def test_rounds_and_curve_from_the_metrics_log():
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "m.log")
        lines = [json.dumps({"soort": "controle", "spec": "target.json", "run": "r1", "totaal": n})
                  for n in (14, 6)]
        lines += ["{broken", "",
                   json.dumps({"soort": "check", "spec": "target.json", "run": "r1"}),
                   json.dumps({"soort": "controle", "spec": "target.json", "run": "r2", "totaal": 9}),
                   json.dumps({"soort": "controle", "spec": "target.json", "run": "r1", "totaal": 0}),
                   json.dumps({"soort": "controle", "spec": "target.json", "run": "r2", "totaal": 3})]
        _write(log, "\n".join(lines) + "\n")
        assert H.rounds_and_curve(log, "r1", "target.json") == (3, [14, 6, 0])
        assert H.rounds_and_curve(log, "r2", "target.json") == (2, [9, 3])
        assert H.rounds_and_curve(log, "r3", "target.json") == (0, [])
        _write(os.path.join(t, "empty.log"), "")
        assert H.rounds_and_curve(os.path.join(t, "empty.log"), "r1", "target.json") == (0, [])
        assert H.rounds_and_curve(os.path.join(t, "missing.log"), "r1", "target.json") == (0, [])


def test_metrics_log_without_run_fields_gives_the_correct_rounds_and_curve():
    # Tag 0.8.0 does not know `ARCHIMATE_RUN`: its metrics log lines carry no
    # `run`. Each run writes to its own file, so those lines belong to the run of that file. The lines
    # use the Dutch keys of that 0.x ref (`soort`, `controle`, `totaal`), which the harness still reads;
    # two checks, so two rounds.
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "m.log")
        fieldless_lines = [{"soort": "check", "spec": "target.json", "elementen": 15, "relaties": 14},
                  {"soort": "meet", "spec": "target.json"},
                  {"soort": "genereer", "spec": "target.json", "naar_bestand": True},
                  {"soort": "controle", "spec": "target.json", "totaal": 0, "segmenten": 1},
                  {"soort": "check", "spec": "target.json", "elementen": 15},
                  {"soort": "genereer", "spec": "target.json", "naar_bestand": True},
                  {"soort": "controle", "spec": "target.json", "totaal": 0, "segmenten": 1},
                  {"soort": "legende", "spec": "target.json"}]
        _write(log, "\n".join(json.dumps(r) for r in fieldless_lines) + "\n")
        assert H.rounds_and_curve(log, "r1", "target.json") == (2, [0, 0])
        assert H.rounds_and_curve(log, "another-id", "target.json") == (2, [0, 0])          # the file belongs to the run, whatever the id
        assert [r["kind"] for r in H.metrics_log_lines(log, "r1", "check-geometry", "target.json")] == ["check-geometry", "check-geometry"]
        assert len(H.metrics_log_lines(log, "r1")) == 8 and H.metrics_log_lines(log, "r1", "check-geometry", "other.json") == []
        # with a curve that goes down
        _write(log, "".join(json.dumps({"soort": "controle", "spec": "target.json", "totaal": n}) + "\n"
                              for n in (14, 6, 0)))
        assert H.rounds_and_curve(log, "r1", "target.json") == (3, [14, 6, 0])


def test_metrics_log_with_a_foreign_run_ignores_those_lines():
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "m.log")
        lines = [{"soort": "controle", "spec": "target.json", "totaal": 4},                    # without run: from the file
                  {"soort": "controle", "spec": "target.json", "run": "r2", "totaal": 9},       # a foreign run
                  {"soort": "controle", "spec": "target.json", "run": "r1", "totaal": 2},       # our own run
                  {"soort": "controle", "spec": "target.json", "run": None, "totaal": 7},       # `null` and an empty text:
                  {"soort": "controle", "spec": "target.json", "run": "", "totaal": 8}]         # the hook never writes them
        _write(log, "\n".join(json.dumps(r) for r in lines) + "\n")
        assert H.rounds_and_curve(log, "r1", "target.json") == (2, [4, 2])
        assert H.rounds_and_curve(log, "r2", "target.json") == (2, [4, 9])
        assert H.rounds_and_curve(log, "r3", "target.json") == (1, [4])
        assert [r["total"] for r in H.metrics_log_lines(log, "r1", "check-geometry")] == [4, 2]
        # only lines from other runs: nothing
        _write(log, "".join(json.dumps({"soort": "controle", "spec": "target.json", "run": "r2", "totaal": n}) + "\n"
                              for n in (1, 2)))
        assert H.rounds_and_curve(log, "r1", "target.json") == (0, []) and H.metrics_log_lines(log, "r1") == []
        # `belongs_to_run` itself
        assert H.belongs_to_run({}, "r1") and H.belongs_to_run({"run": "r1"}, "r1")
        assert not H.belongs_to_run({"run": "r2"}, "r1") and not H.belongs_to_run({"run": None}, "r1")


def test_rounds_and_curve_count_only_the_checks_of_the_final_spec():
    # Step 0 of the skill runs the doctor check, which runs a check on an example spec: counted along,
    # that would give 3 rounds and curve [0, 1, 0], while the agent did two rounds on `target.json`, curve [1, 0].
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "m.log")
        lines = [{"soort": "controle", "spec": "generator-chain.json", "run": "r1", "totaal": 0},      # the doctor check
                  {"soort": "controle", "spec": "target.json", "run": "r1", "totaal": 1},
                  {"soort": "controle", "spec": "target.json", "run": "r1", "totaal": 0},
                  {"soort": "controle", "spec": "target.json", "run": "r2", "totaal": 9}]               # a foreign run
        _write(log, "\n".join(json.dumps(r) for r in lines) + "\n")
        assert H.rounds_and_curve(log, "r1", "target.json") == (2, [1, 0])
        assert H.rounds_and_curve(log, "r1", "generator-chain.json") == (1, [0])      # the final spec determines what counts
        assert H.rounds_and_curve(log, "r1", "other.json") == (0, [])
        # without an unambiguous final spec there is nothing to count
        assert H.rounds_and_curve(log, "r1", None) == (0, [])
        # the same filter as criterion 5: the number of rounds is the number of check lines of the final spec
        assert len(H.metrics_log_lines(log, "r1", "check-geometry", "target.json")) == 2
    # a full run: the doctor check comes before the agent's checks in the metrics log
    with tempfile.TemporaryDirectory() as t:
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        turns = _golden_turns()
        turns[1]["copy"]["target.svg"] = svg
        turns[1]["metrics_before"] = [{"spec": "generator-chain.json", "totaal": 0}]
        turns[1]["metrics_checks"] = [1, 0]
        turns[1]["events"] = [turns[1]["events"][0], *stream(STEP_WRITE, STEP_CHECK, STEP_CHECK,
                                                                  STEP_DIAGRAM, STEP_LOOK),
                                turns[1]["events"][-1]]
        u = run_fake(t, turns)
        assert u.error is None, u.error
        line = u.lines[0]
        assert line["rounds"] == 2 and line["curve"] == [1, 0], (line["rounds"], line["curve"])
        assert line["quality_gate"]["5"] is True and line["passed"] is True and u.code == 0
        with open(u.seen(2)["metrics_log"]) as f:                  # the metrics log did carry the doctor check
            assert len([r for r in f.read().splitlines() if r]) == 3
    with tempfile.TemporaryDirectory() as t:                     # without an unambiguous final spec: zero rounds, empty curve
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        turns = _golden_turns()
        turns[1]["copy"].update({"target.svg": svg, "sketch.json": EXAMPLE})
        turns[1]["metrics_spec"] = "generator-chain.json"       # the last check names neither of the two candidates
        u = run_fake(t, turns)
        line = u.lines[0]
        assert line["final_files"]["spec"] is None
        assert line["rounds"] == 0 and line["curve"] == []


def test_usage_result_and_result_event():
    # the assistant events carry no final count for output (17, 20, 4, … tokens per
    # message), the result event does (5196). The numbers follow the result event; our own sum stays as a check.
    usage_counts = ev_usage(16, 57574, 204265, 5196)
    b = _extract([ev_assistant("m1", usage=ev_usage(2, 12025, 45549, 17)),
                    ev_assistant("m2", usage=ev_usage(2, 100, 50000, 20)),
                    ev_assistant("m3", usage=ev_usage(2, 100, 60000, 4)),
                    ev_result(usd=0.42, duration_ms=61000, turn_count=7, usage=usage_counts)])
    assert (b["input"], b["cache_creation"], b["cache_read"], b["output"]) == (16, 57574, 204265, 5196)
    assert b["usage_stream"] == {"input": 6, "cache_creation": 12225, "cache_read": 155549, "output": 41}
    assert b["peak_context"] == 60102                     # the peak still comes from our own sum per message
    assert (b["usd"], b["duration_ms"], b["num_turns"]) == (0.42, 61000, 7)
    # a result event without `usage`: fall back to our own sum
    res = ev_result()
    del res["usage"]
    assert _extract([ev_assistant("m1", usage=ev_usage(1, 2, 3, 4)), res])["output"] == 4
    # broken lines in the stream are skipped
    lines = [json.dumps(ev_init()), "not json", "", json.dumps(ev_result())]
    assert [e["type"] for e in H.read_events(lines)] == ["system", "result"]
    assert H.result_event(H.read_events(lines))["subtype"] == "success"


# ── The fake claude ───────────────────────────────────────────────────────
# A small Python script on a temporary PATH that plays a scenario: per
# turn (recognizable by `--resume`) the events, the files the "agent"
# writes, lines in the metrics log, and on request sleeping or starting a
# child process. It reports what it saw (argv, cwd, only the NAMES of its
# environment variables) to a side file that the test reads. Its control variables
# are named FAKECLAUDE_*: the harness clears only CLAUDE_* and ANTHROPIC_*.
FAKE_CLAUDE = r'''#!@PYTHON@
import json, os, shutil, subprocess, sys, time
argv = sys.argv[1:]
if argv == ["--version"]:
    print("0.0.0-fake (Fake Claude)")
    sys.exit(0)
sc = json.load(open(os.environ["FAKECLAUDE_SCENARIO"]))
turn = 2 if "--resume" in argv else 1
if "per_run" in sc:
    n = int(os.environ["ARCHIMATE_RUN"].rsplit("-", 1)[1])
    step = sc["per_run"][(n - 1) % len(sc["per_run"])][turn - 1]
else:
    step = sc["turns"][turn - 1]
def value(flag):
    return argv[argv.index(flag) + 1] if flag in argv else None
plugindir = value("--plugin-dir")
seen = {"argv": argv, "cwd": os.getcwd(), "env": sorted(os.environ), "turn": turn,
        "metrics_log": os.environ.get("ARCHIMATE_METING"), "run": os.environ.get("ARCHIMATE_RUN")}
with open(os.environ["FAKECLAUDE_SEEN"] + "." + str(turn), "w") as f:
    json.dump(seen, f)
def substitute(x):
    if isinstance(x, str):
        return x.replace("<PLUGINDIR>", plugindir or "").replace("<REALPLUGINDIR>", os.path.realpath(plugindir or ""))
    if isinstance(x, list):
        return [substitute(i) for i in x]
    if isinstance(x, dict):
        return {k: substitute(v) for k, v in x.items()}
    return x
def builtin(ev):
    # The built-in plugins of claude itself: `_builtin` ends up in the init event
    # unless `--settings` sets them to false through `enabledPlugins` (an invalid or
    # missing `--settings` is silently ignored, as in `-p`);
    # `_builtin_locked` cannot be turned off through `--settings`.
    if not (isinstance(ev, dict) and ev.get("subtype") == "init"):
        return ev
    disabled = {}
    try:
        disabled = json.loads(value("--settings") or "{}").get("enabledPlugins", {})
    except (ValueError, AttributeError):
        pass
    for n in ev.pop("_builtin", []):
        if disabled.get(n + "@builtin") is not False:
            ev["plugins"].append({"name": n, "path": "builtin", "source": n + "@builtin"})
    for n in ev.pop("_builtin_locked", []):
        ev["plugins"].append({"name": n, "path": "builtin", "source": n + "@builtin"})
    return ev
for name, content in step.get("write", {}).items():
    with open(name, "w") as f:
        f.write(content)
for name, source in step.get("copy", {}).items():
    shutil.copyfile(source, name)
for r in step.get("metrics_before", []):      # a check on another spec, such as the doctor check of step 0
    with open(os.environ["ARCHIMATE_METING"], "a") as f:
        f.write(json.dumps({"tijd": "t", "soort": "controle", "spec": r["spec"],
                            "run": os.environ["ARCHIMATE_RUN"], "totaal": r["totaal"]}) + "\n")
for n in step.get("metrics_checks", []):
    line = {"tijd": "t", "soort": "controle", "spec": step.get("metrics_spec", "target.json"),
            "run": os.environ["ARCHIMATE_RUN"], "totaal": n}
    if step.get("metrics_without_run"):      # a ref that does not know ARCHIMATE_RUN (the tag 0.8.0): no `run` field
        del line["run"]
    with open(os.environ["ARCHIMATE_METING"], "a") as f:
        f.write(json.dumps(line) + "\n")
if step.get("child"):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
    with open(step["child"], "w") as f:
        f.write(str(child.pid))
events = step["events"]
for i, ev in enumerate(events):
    print(json.dumps(builtin(substitute(ev))), flush=True)
    if i == 0 and step.get("sleep_after_init"):
        time.sleep(step["sleep_after_init"])
        if step.get("marker_after_init"):
            open(step["marker_after_init"], "w").write("model call")
sys.exit(step.get("exit", 0))
'''

TABLES = ("| id | type | label |\n|---|---|---|\n| a | Node | A |\n\n"
            "| from | to | type |\n|---|---|---|\n| a | b | serving |\n")


def turn_1(content=TABLES, session="s1", extra=None, plugins=None, source="none", **init_extra):
    """A normal turn 1: init, the skill, a text with two tables, a result."""
    step = {"events": [
        ev_init(plugins=plugins if plugins is not None else [
            {"name": "archimate-kit", "path": "<REALPLUGINDIR>", "source": "inline"}],
            source=source, session=session, **init_extra),
        ev_assistant("m1", tool_block("t1", "Skill", skill="archimate-svg:archimate-svg")),
        ev_assistant("m2", text_block(content)),
        ev_result(content, session=session, usd=1.5)]}
    step.update(extra or {})
    return step


def turn_2(content="finished", plugins=None, source="none", extra=None, **init_extra):
    step = {"events": [
        ev_init(plugins=plugins if plugins is not None else [
            {"name": "archimate-kit", "path": "<REALPLUGINDIR>", "source": "inline"}], source=source,
            **init_extra),
        ev_assistant("m3", text_block(content)),
        ev_result(content, usd=0.5)]}
    step.update(extra or {})
    return step


_SHARED = {}


def shared_minirepo():
    """One minirepo for all run tests (read only), cleaned up at exit."""
    if "repo" not in _SHARED:
        import atexit
        dir_ = tempfile.TemporaryDirectory()
        atexit.register(dir_.cleanup)
        _SHARED["dir"] = dir_
        _SHARED["repo"] = make_minirepo(dir_.name)
    return _SHARED["repo"]


class Outcome:
    pass


def run_fake(t, turns, extra_args=(), env_extra=None, ref="v1", symlink_tmp=False,
              earlier_runlog=None, per_run=None, pilot=True, config_dir=""):
    """Run `execute_runs` with the fake claude on the PATH; return an Outcome.

    `error` is the UsageError (exit 2) or None; `code` the exit code (2 on a
    UsageError); `lines` the run log records; `seen(n)` what the fake claude saw
    in turn n. Everything happens in temp directories under `t`.
    """
    bin_ = os.path.join(t, "bin")
    os.makedirs(bin_, exist_ok=True)
    fake = os.path.join(bin_, "claude")
    with open(fake, "w") as f:
        f.write(FAKE_CLAUDE.replace("@PYTHON@", sys.executable))
    os.chmod(fake, 0o755)
    scenario = os.path.join(t, "scenario.json")
    with open(scenario, "w") as f:
        json.dump({"per_run": per_run} if per_run else {"turns": turns}, f)
    real_tmp = os.path.join(t, "tmp-real")
    os.makedirs(real_tmp, exist_ok=True)
    base_tmp = real_tmp
    if symlink_tmp:
        base_tmp = os.path.join(t, "tmp-link")
        os.symlink(real_tmp, base_tmp)
    home = os.path.join(t, "home")
    os.makedirs(home, exist_ok=True)
    runlog = os.path.join(t, "runs.jsonl")
    if earlier_runlog:
        _write(runlog, earlier_runlog)
    env = _env_without_metrics_hook(PATH=bin_ + os.pathsep + os.environ.get("PATH", ""),
                                    FAKECLAUDE_SCENARIO=scenario,
                                    FAKECLAUDE_SEEN=os.path.join(t, "seen"), HOME=home)
    env.update(env_extra or {})
    args = ["run", "--ref", ref, "--spec", "bench-floor", "--execute",
            *(["--pilot"] if pilot else []), "--timeout", "30", *extra_args]
    options = H.build_parser().parse_args(args)
    u = Outcome()
    u.error, u.code = None, None
    u.out, u.stderr = io.StringIO(), io.StringIO()
    u.tmp, u.runlog, u.env = real_tmp, runlog, env
    try:
        u.code = H.execute_runs(options, repo=shared_minirepo(), runlog=runlog, env=env,
                                tmp_base=base_tmp, home=home, config_dir=config_dir,
                                out=u.out, err=u.stderr)
    except H.UsageError as e:
        u.error, u.code = e, 2
    # the records as written, not through `read_runlog`: that would hide a Dutch name the harness wrote
    u.lines = _raw_records(runlog)
    u.seen = lambda n: _read_json(os.path.join(t, f"seen.{n}"))
    return u


def _raw_records(runlog):
    """The records of a run log as written, without the English view of `read_runlog`."""
    if not os.path.exists(runlog):
        return []
    with open(runlog, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _read_json(json_path):
    if not os.path.exists(json_path):
        return None
    with open(json_path, encoding="utf-8") as f:
        return json.load(f)


# ── Group 5 — turns, gate and limits ──────────────────────────────────────
def _env_names(seen):
    return set(seen["env"])


def test_env_without_claude_variables_and_with_metrics_hook():
    with tempfile.TemporaryDirectory() as t:
        extra = {"CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "dummy", "CLAUDE_PLUGIN_ROOT": "dummy",
                 "CLAUDE_CODE_OAUTH_TOKEN": "dummy-not-a-real-token"}
        env_before = dict(os.environ)
        u = run_fake(t, [turn_1(), turn_2()], env_extra=extra)
        assert u.error is None and u.code in (0, 1), u.error
        assert dict(os.environ) == env_before, "the test's os.environ has changed"
        for n in (1, 2):
            var_names = _env_names(u.seen(n))
            assert "CLAUDECODE" not in var_names
            assert not {x for x in var_names if x.startswith("CLAUDE_")}, var_names
            assert {"ARCHIMATE_METRICS_LOG", "ARCHIMATE_METING", "ARCHIMATE_RUN", "PATH", "HOME"} <= var_names
            assert u.seen(n)["metrics_log"] and u.seen(n)["run"] == u.lines[0]["run"]
        assert u.env["CLAUDECODE"] == "1", "the harness changed the environment it was given"
    # with CLAUDE_CONFIG_DIR added, exactly that one CLAUDE_* name remains
    with tempfile.TemporaryDirectory() as t:
        cfg = os.path.join(t, "cfg")
        os.makedirs(cfg)
        u = run_fake(t, [turn_1(), turn_2()], env_extra={**extra, "CLAUDE_CONFIG_DIR": cfg})
        assert u.error is None
        for n in (1, 2):
            claude = {x for x in _env_names(u.seen(n)) if x.startswith("CLAUDE")}
            assert claude == {"CLAUDE_CONFIG_DIR"}, claude


def test_env_without_anthropic_variables():
    with tempfile.TemporaryDirectory() as t:
        extra = {k: "dummy" for k in (
            "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_MODEL",
            "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_CUSTOM_HEADERS", "ANTHROPIC_NEW_VARIABLE")}
        env_before = dict(os.environ)
        u = run_fake(t, [turn_1(), turn_2()], env_extra=extra)
        assert u.error is None and u.code in (0, 1), u.error
        assert dict(os.environ) == env_before
        for n in (1, 2):
            var_names = _env_names(u.seen(n))
            assert not {x for x in var_names if x.startswith("ANTHROPIC")}, var_names
            assert {"PATH", "HOME"} <= var_names
        assert all(k in u.env for k in extra), "the harness changed the environment it was given"


def test_init_correct_plugin_continues_even_behind_a_symlink():
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), turn_2()], symlink_tmp=True)
        assert u.error is None and u.code in (0, 1), u.error
        assert len(u.lines) == 1 and u.lines[0]["aborted"] is None
        assert u.lines[0]["model_id"] == "claude-test-model-1"
        assert u.lines[0]["claude"].startswith("0.0.0-fake")
        # the work and plugin directories are cleaned up; only the directory with raw logs remains
        leftover = os.listdir(u.tmp)
        assert len(leftover) == 1 and leftover[0].startswith("harness-raw-"), leftover


def _stops_with_usage_error(u, what):
    assert u.code == 2 and u.error is not None, f"expected exit 2, got {u.code}"
    assert what in str(u.error), f"{what!r} is not in {u.error}"
    assert u.lines == [], "a run line was left behind after all"
    assert u.out.getvalue() == ""


def _only_raw_logs_kept(u, in_init):
    """After a failed assert: the work and plugin directories are gone, the raw directory remains,
    with the init event that failed the assert, and stderr reports where it is."""
    leftover = os.listdir(u.tmp)
    assert len(leftover) == 1 and leftover[0].startswith("harness-raw-"), leftover
    raw = os.path.join(u.tmp, leftover[0])
    assert f"raw logs of the aborted run kept in {raw}" in u.stderr.getvalue()
    with open(os.path.join(raw, "turn1.jsonl"), encoding="utf-8") as f:
        init = json.loads(f.readline())
    assert init["type"] == "system" and init["subtype"] == "init"
    assert in_init in json.dumps(init["plugins"]), init["plugins"]
    assert not os.path.realpath(raw).startswith(REPO + os.sep), "the raw logs are in the repo"


def test_init_second_plugin_gives_exit_2():
    with tempfile.TemporaryDirectory() as t:
        plugins = [{"name": "archimate-kit", "path": "<REALPLUGINDIR>", "source": "inline"},
                   {"name": "other-plugin", "path": "<REALPLUGINDIR>", "source": "inline"}]
        marker = os.path.join(t, "after-init")
        u = run_fake(t, [turn_1(plugins=plugins, extra={"sleep_after_init": 3, "marker_after_init": marker}),
                          turn_2()])
        _stops_with_usage_error(u, "other-plugin")
        assert u.seen(2) is None, "turn 2 started after all"
        time.sleep(0.5)
        assert not os.path.exists(marker), "the process was not stopped before the model call"
        _only_raw_logs_kept(u, "other-plugin")


def test_builtin_plugin_is_disabled_via_settings_and_the_run_continues():
    # claude itself reports `plugin-authoring` (source plugin-authoring@builtin, path builtin) unless
    # `--settings` disables it; the harness passes that flag in both turns
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(_builtin=["plugin-authoring"]),
                          turn_2()])
        assert u.error is None and u.code in (0, 1), u.error
        assert len(u.lines) == 1 and u.lines[0]["aborted"] is None
        for n in (1, 2):
            argv = u.seen(n)["argv"]
            assert argv[argv.index("--settings") + 1] == \
                '{"enabledPlugins":{"plugin-authoring@builtin":false}}'
        assert u.lines[0]["config"] == H.config_hash("sonnet", "low")


def test_init_builtin_locked_plugin_is_allowed_and_logged():
    # A built-in plugin that `--settings` cannot turn off (here the made-up
    # `locked-plugin@builtin`). The harness allows it and records it:
    # the run continues and the run log record captures the plugin.
    # The fake knows two routes to a built-in plugin (`_builtin_locked` and `_builtin`); both
    # cases and a run without a built-in plugin (the list is then empty).
    for field in ("_builtin_locked", "_builtin"):
        with tempfile.TemporaryDirectory() as t:
            u = run_fake(t, [turn_1(**{field: ["locked-plugin"]}), turn_2(**{field: ["locked-plugin"]})])
            assert u.error is None and u.code in (0, 1), u.error
            assert u.seen(1) is not None and u.seen(2) is not None
            (line,) = u.lines
            assert line["aborted"] is None and len(line["turns"]) == 2
            assert line["builtin"] == ["locked-plugin"] and line["builtin_changed"] is False
            # the built-in plugin is not in the `config` hash: the argv stays the same
            assert line["config"] == H.config_hash("sonnet", "low")
            for n in (1, 2):
                argv = u.seen(n)["argv"]
                assert argv[argv.index("--settings") + 1] == H.SETTINGS
                # the harness sets no variable that touches a plugin or a hook, and
                # removes one that was in the environment
                assert not any(x.startswith("CLAUDE_") and x != "CLAUDE_CONFIG_DIR" for x in _env_names(u.seen(n))), _env_names(u.seen(n))
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), turn_2()], env_extra={"CLAUDE_CODE_SOME_SETTING": "1"})
        assert "CLAUDE_CODE_SOME_SETTING" not in _env_names(u.seen(1))
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), turn_2()])
        assert u.error is None and u.lines[0]["builtin"] == [] and u.lines[0]["builtin_changed"] is False
    # more than one built-in plugin: sorted in the line
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(_builtin_locked=["locked-plugin", "extra-locked-plugin"]),
                          turn_2(_builtin_locked=["locked-plugin", "extra-locked-plugin"])])
        assert u.error is None and u.lines[0]["builtin"] == ["extra-locked-plugin", "locked-plugin"]
        assert u.lines[0]["builtin_changed"] is False


def test_init_builtin_set_that_changes_between_turns_gives_the_union_and_a_flag():
    # turn 1 and turn 2 may report a different set of built-in plugins (the set can
    # change in the middle of a run): no exit 2, but the union and `builtin_changed`
    for first, then in (([], ["locked-plugin"]), (["locked-plugin"], []), (["a"], ["b"])):
        with tempfile.TemporaryDirectory() as t:
            u = run_fake(t, [turn_1(_builtin_locked=first), turn_2(_builtin_locked=then)])
            assert u.error is None and u.code in (0, 1), u.error
            (line,) = u.lines
            assert line["builtin"] == sorted(set(first) | set(then)), (first, then)
            assert line["builtin_changed"] is True, (first, then)
    # the same set in both turns, in a different order: no switch
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(_builtin_locked=["b", "a"]), turn_2(_builtin_locked=["a", "b"])])
        assert u.lines[0]["builtin"] == ["a", "b"] and u.lines[0]["builtin_changed"] is False


def test_init_a_second_non_builtin_plugin_next_to_a_builtin_gives_exit_2():
    # built-in plugins do not count toward "exactly one", but a second inline plugin does
    plugins = [{"name": "archimate-kit", "path": "<REALPLUGINDIR>", "source": "archimate-kit@inline"},
               {"name": "other-plugin", "path": "<REALPLUGINDIR>", "source": "other-plugin@inline"}]
    with tempfile.TemporaryDirectory() as t:
        marker = os.path.join(t, "after-init")
        step = turn_1(plugins=plugins, _builtin_locked=["locked-plugin"],
                       extra={"sleep_after_init": 3, "marker_after_init": marker})
        u = run_fake(t, [step, turn_2()])
        _stops_with_usage_error(u, "other-plugin")
        assert "non-built-in plugin" in str(u.error)
        assert u.seen(2) is None, "turn 2 started after all"
        time.sleep(0.3)
        assert not os.path.exists(marker), "the process was not stopped before the model call"
        _only_raw_logs_kept(u, "locked-plugin@builtin")
    # not a single non-built-in plugin (only a built-in one): also exit 2
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(plugins=[], _builtin_locked=["locked-plugin"]), turn_2()])
        _stops_with_usage_error(u, "locked-plugin")
    # a deviating non-built-in plugin in turn 2 stays exit 2, even with built-in plugins
    with tempfile.TemporaryDirectory() as t:
        other = [{"name": "archimate-kit", "path": "<REALPLUGINDIR>/skills", "source": "inline"}]
        u = run_fake(t, [turn_1(_builtin_locked=["locked-plugin"]),
                          turn_2(plugins=other, _builtin_locked=["locked-plugin"])])
        _stops_with_usage_error(u, "turn 2")


def test_init_a_disabled_builtin_plugin_that_returns_gives_exit_2():
    # The harness disables `plugin-authoring` itself (BUILTIN_PLUGINS_OFF). If the init event still reports
    # it (the `--settings` was silently ignored, or something else enables it), our own flag did not
    # work: exit 2, named as built-in and as disabled by the harness
    with tempfile.TemporaryDirectory() as t:
        marker = os.path.join(t, "after-init")
        step = turn_1(extra={"sleep_after_init": 3, "marker_after_init": marker},
                       _builtin_locked=["plugin-authoring"])
        u = run_fake(t, [step, turn_2()])
        _stops_with_usage_error(u, "plugin-authoring")
        assert "Built into claude itself" in str(u.error) and "--settings" in str(u.error)
        assert u.seen(2) is None, "turn 2 started after all"
        time.sleep(0.3)
        assert not os.path.exists(marker), "the process was not stopped before the model call"
        _only_raw_logs_kept(u, "plugin-authoring@builtin")
    # `--settings` that is silently ignored (broken JSON): the built-in plugin comes back
    # and the assert catches that
    old = H.SETTINGS
    H.SETTINGS = '{"enabledPlugins":'
    try:
        with tempfile.TemporaryDirectory() as t:
            u = run_fake(t, [turn_1(_builtin=["plugin-authoring"]), turn_2()])
            _stops_with_usage_error(u, "plugin-authoring")
            assert "Built into claude itself" in str(u.error)
    finally:
        H.SETTINGS = old


def test_check_init_on_the_shape_of_an_init_event_with_a_locked_plugin():
    # The shape of an init event with a built-in plugin (temp-directory paths): the inline plugin with
    # its path and a built-in `locked-plugin` without a real path.
    with tempfile.TemporaryDirectory() as t:
        plugin_dir = os.path.join(t, "plugin")
        # a plugin directory in the old layout: the plugin is named archimate-svg (up to 0.17.0)
        _write(os.path.join(plugin_dir, ".claude-plugin", "plugin.json"), '{"name": "archimate-svg"}')
        ev = ev_init(plugins=[
            {"name": "archimate-svg", "path": plugin_dir, "source": "archimate-svg@inline", "version": "0.8.0"},
            {"name": "locked-plugin", "path": "builtin", "source": "locked-plugin@builtin"}])
        assert H.check_init(ev, plugin_dir) == ("archimate-svg", os.path.realpath(plugin_dir), "none")
        assert H.builtin_plugins(ev) == ["locked-plugin"]
        # the same plugin set in reverse order, and turn 2 with one more built-in plugin:
        # the signature of turn 1 counts only the non-built-in plugin
        ev2 = ev_init(plugins=[ev["plugins"][1], {"name": "extra", "path": "builtin", "source": "extra@builtin"},
                               ev["plugins"][0]])
        signature = H.check_init(ev, plugin_dir)
        assert H.check_init(ev2, plugin_dir, signature) == signature
        assert H.builtin_plugins(ev2) == ["extra", "locked-plugin"]
        # a built-in plugin recognized by the source alone, or by the path alone
        assert H.builtin_plugins(ev_init(plugins=[
            {"name": "x", "path": "/somewhere", "source": "x@builtin"},
            {"name": "y", "path": "builtin", "source": "y@inline"},
            {"name": "archimate-svg", "path": plugin_dir, "source": "archimate-svg@inline"}])) == ["x", "y"]
        # an event without a plugin list or without built-in plugins gives an empty list
        assert H.builtin_plugins({}) == [] and H.builtin_plugins(ev_init()) == []
        # every other shape stays a UsageError: a built-in `archimate-svg` (even with a
        # real path), a second inline plugin, and nothing non-built-in
        cases = (
            [{"name": "archimate-svg", "path": plugin_dir, "source": "archimate-svg@builtin"}],
            [{"name": "archimate-svg", "path": "builtin", "source": "archimate-svg@inline"}],
            [ev["plugins"][0], {"name": "archimate-svg", "path": "builtin", "source": "archimate-svg@builtin"}],
            [ev["plugins"][0], {"name": "other", "path": plugin_dir, "source": "other@inline"}],
            [ev["plugins"][1]], [], ["not a dict"])
        for plugins in cases:
            try:
                H.check_init(ev_init(plugins=plugins), plugin_dir)
            except H.UsageError:
                continue
            raise AssertionError(f"the assert let {plugins} through")


def test_init_builtin_plugin_named_archimate_svg_gives_exit_2():
    # recognized by source and path, not by name: even as the only plugin, even with a path
    cases = ({"name": "archimate-svg", "path": "builtin", "source": "archimate-svg@builtin"},
                {"name": "archimate-svg", "path": "<REALPLUGINDIR>", "source": "archimate-svg@builtin"},
                {"name": "archimate-svg", "path": "builtin", "source": "inline"})
    for plugin in cases:
        with tempfile.TemporaryDirectory() as t:
            u = run_fake(t, [turn_1(plugins=[plugin]), turn_2()])
            _stops_with_usage_error(u, "archimate-svg")
            assert "built-in plugin" in str(u.error) or "plugin directory" in str(u.error)
            assert u.seen(2) is None
    # a built-in plugin next to the real plugin: also exit 2
    with tempfile.TemporaryDirectory() as t:
        plugins = [{"name": "archimate-kit", "path": "<REALPLUGINDIR>", "source": "archimate-kit@inline"},
                   {"name": "archimate-svg", "path": "builtin", "source": "archimate-svg@builtin"}]
        u = run_fake(t, [turn_1(plugins=plugins), turn_2()])
        _stops_with_usage_error(u, "archimate-svg")


def test_raw_logs_of_an_aborted_run_remain_an_empty_dir_does_not():
    with tempfile.TemporaryDirectory() as t:
        empty, with_log = os.path.join(t, "empty"), os.path.join(t, "with-log")
        os.makedirs(empty)
        os.makedirs(with_log)
        open(os.path.join(with_log, "turn1.stderr"), "w").close()          # empty stderr
        err_buf = io.StringIO()
        assert H.keep_raw_logs(empty, err_buf) is False
        assert H.keep_raw_logs(with_log, err_buf) is False and err_buf.getvalue() == ""
        with open(os.path.join(with_log, "turn1.jsonl"), "w") as f:
            f.write("{}\n")
        assert H.keep_raw_logs(with_log, err_buf) is True and with_log in err_buf.getvalue()
        assert H.keep_raw_logs(os.path.join(t, "missing"), err_buf) is False
    # a stream without an init event: the message points to the stderr of the turn, and that is still there
    with tempfile.TemporaryDirectory() as t:
        step = turn_1()
        step["events"] = step["events"][1:]
        u = run_fake(t, [step, turn_2()])
        _stops_with_usage_error(u, "no init event")
        message = str(u.error)
        stderr_path = message[message.index("See ") + 4:].split(" for the stderr")[0]
        assert os.path.isfile(stderr_path), f"the reported stderr no longer exists: {stderr_path}"


def test_init_plugin_path_outside_the_dir_gives_exit_2():
    with tempfile.TemporaryDirectory() as t:
        elsewhere = os.path.join(t, "installed-copy")
        os.makedirs(elsewhere)
        plugins = [{"name": "archimate-kit", "path": elsewhere, "source": "marketplace"}]
        u = run_fake(t, [turn_1(plugins=plugins), turn_2()])
        _stops_with_usage_error(u, "installed-copy")


def test_init_deviating_plugin_in_turn_2_gives_exit_2():
    with tempfile.TemporaryDirectory() as t:
        other = [{"name": "archimate-kit", "path": "<REALPLUGINDIR>/skills", "source": "inline"}]
        u = run_fake(t, [turn_1(), turn_2(plugins=other)])
        assert u.seen(1) is not None and u.seen(2) is not None
        _stops_with_usage_error(u, "turn 2")


def test_init_source_none_continues():
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(source="none"), turn_2(source="none")])
        assert u.error is None and u.lines and u.lines[0]["aborted"] is None


def test_init_other_authentication_sources_give_exit_2():
    cases = (("ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"), ("apiKeyHelper", "apiKeyHelper"),
                ("/login managed key", "/login managed key"), ("something-new", "something-new"),
                (None, "apiKeySource"))
    for source, in_message in cases:
        with tempfile.TemporaryDirectory() as t:
            marker = os.path.join(t, "after-init")
            u = run_fake(t, [turn_1(source=source, extra={"sleep_after_init": 3, "marker_after_init": marker}),
                              turn_2()])
            _stops_with_usage_error(u, in_message)
            time.sleep(0.3)
            assert not os.path.exists(marker), f"{source}: process not stopped before the model call"
    # a stream without an init event cannot be checked and so also fails closed
    with tempfile.TemporaryDirectory() as t:
        step = turn_1()
        step["events"] = step["events"][1:]
        u = run_fake(t, [step, turn_2()])
        _stops_with_usage_error(u, "no init event")
        assert u.seen(2) is None


def test_init_deviating_source_in_turn_2_gives_exit_2():
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(source="none"), turn_2(source="apiKeyHelper")])
        assert u.seen(2) is not None
        _stops_with_usage_error(u, "apiKeyHelper")


def test_gate_held_starts_turn_2():
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), turn_2()])
        assert u.error is None and len(u.lines) == 1
        line = u.lines[0]
        assert line["aborted"] is None and len(line["turns"]) == 2
        assert line["quality_gate"]["1"] is True
        assert u.seen(2) is not None and "--resume" in u.seen(2)["argv"]


def _gate_not_held(extra=None, content=TABLES):
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(content=content, extra=extra), turn_2()])
        assert u.error is None and u.code == 1, (u.error, u.code)
        assert u.seen(2) is None, "turn 2 started after all"
        line = u.lines[0]
        assert line["aborted"] == "gate_not_held" and line["passed"] is False
        assert line["quality_gate"]["1"] is False and len(line["turns"]) == 1


def test_diagram_first_holds_the_gate():
    # the default since the skill moved its gate after the diagram: a diagram after turn 1, no tables,
    # target.md untouched
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(content="Diagram: target.svg. No open questions.",
                                  extra={"write": {"target.svg": "<svg/>"}}), turn_2()])
        assert u.error is None and u.lines[0]["aborted"] is None
        assert u.lines[0]["quality_gate"]["1"] is True and u.seen(2) is not None


def test_gate_not_held_by_a_diagram_and_a_changed_target_document():
    _gate_not_held(extra={"write": {"target.svg": "<svg/>", "target.md": "# touched\n"}})


def test_gate_not_held_by_a_changed_target_document():
    _gate_not_held(extra={"write": {"target.md": "# touched\n"}})


def test_gate_not_held_by_too_few_tables():
    _gate_not_held(content="| id | type |\n|---|---|\n| a | Node |\n\nno second table")
    # two blocks with `|` without a separator line are not tables
    assert H.count_tables("| a | b |\n| c | d |\n\n| e | f |\n| g | h |") == 0
    assert H.count_tables(TABLES) == 2


def test_turn_2_resumes_the_session_with_the_same_flags():
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(session="s-123"), turn_2()])
        assert u.error is None
        argv1, argv2 = u.seen(1)["argv"], u.seen(2)["argv"]
        assert argv2[argv2.index("--resume") + 1] == "s-123" and "--resume" not in argv1
        assert "--plugin-dir" in argv2 and argv2[argv2.index("--plugin-dir") + 1] == argv1[argv1.index("--plugin-dir") + 1]
        # the plugin directory is also an allowed directory in both turns (`--add-dir`): without that claude denies
        # every `ls` or `grep` on a path in the plugin, even if a Bash pattern allows it
        for argv in (argv1, argv2):
            assert argv[argv.index("--add-dir") + 1] == argv[argv.index("--plugin-dir") + 1]

        def flags_of(argv):
            """Everything except the prompt, the budget cap and --resume."""
            out, i = [], 0
            while i < len(argv):
                if argv[i] in ("-p", "--max-budget-usd", "--resume"):
                    i += 2
                    continue
                out.append(argv[i])
                i += 1
            return out
        assert flags_of(argv1) == flags_of(argv2)
        assert "approve" in argv2[argv2.index("-p") + 1] and "embedding" in argv2[argv2.index("-p") + 1]
        assert u.seen(2)["cwd"] == u.seen(1)["cwd"]


def test_no_session_id_gives_aborted_and_starts_no_turn_2():
    with tempfile.TemporaryDirectory() as t:
        step = turn_1()
        del step["events"][-1]["session_id"]
        u = run_fake(t, [step, turn_2()])
        assert u.error is None and u.code == 1
        assert u.seen(2) is None
        assert u.lines[0]["aborted"] == "no_session_id" and u.lines[0]["passed"] is False


def test_timeout_ends_the_process_group():
    with tempfile.TemporaryDirectory() as t:
        pid_file = os.path.join(t, "child.pid")
        start = time.monotonic()
        u = run_fake(t, [turn_1(extra={"sleep_after_init": 120, "child": pid_file})],
                      extra_args=("--timeout", "2"))
        assert time.monotonic() - start < 30, "the timeout did not kick in"
        assert u.error is None and u.code == 1
        assert u.lines[0]["aborted"] == "timeout" and u.lines[0]["passed"] is False
        assert u.seen(2) is None
        with open(pid_file) as f:
            child = int(f.read())
        assert not _still_alive(child), "a child process of claude is still running after the timeout"


def _still_alive(pid, wait=3.0):
    """Is `pid` still running? A zombie (state Z) counts as dead: it no longer runs
    and is only waiting for its parent to reap it. In a container whose PID 1 does
    not reap orphans, a killed grandchild stays visible to os.kill(pid, 0) that way."""
    deadline = time.monotonic() + wait
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            pass
        try:
            with open(f"/proc/{pid}/stat") as f:
                # the field after the process name (in parentheses) is the state
                if f.read().rsplit(")", 1)[1].split()[0] == "Z":
                    return False
        except (OSError, IndexError):
            pass
        if time.monotonic() >= deadline:
            return True
        time.sleep(0.1)


def test_cap_reached_gives_budget_and_turn_2_gets_the_remainder():
    with tempfile.TemporaryDirectory() as t:
        step = turn_1()
        step["events"][-1] = ev_result("stop", subtype="error_max_budget_usd", usd=6.2, session="s1")
        u = run_fake(t, [step, turn_2()])
        assert u.error is None and u.code == 1
        assert u.seen(2) is None
        assert u.lines[0]["aborted"] == "budget" and u.lines[0]["passed"] is False
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), turn_2()], extra_args=("--max-usd", "6"))
        argv1, argv2 = u.seen(1)["argv"], u.seen(2)["argv"]
        assert argv1[argv1.index("--max-budget-usd") + 1] == "6"
        assert argv2[argv2.index("--max-budget-usd") + 1] == "4.5"      # 6 minus the 1.5 of turn 1


def test_the_gate_sees_a_diagram_in_a_subfolder_and_the_phases_name_the_core():
    with tempfile.TemporaryDirectory() as t:
        with open(os.path.join(t, "target.md"), "w", encoding="utf-8") as f:
            f.write(H.TARGET_STUB)
        assert H.gate_held(t, "no tables") is False
        os.makedirs(os.path.join(t, "out"))
        open(os.path.join(t, "out", "target.svg"), "w").close()
        assert H.gate_held(t, "no tables") is True
    model = dict(H.PHASES)["model"]
    for name in ("notation.md", "notation-rules.md", "view-types.md"):
        assert "references/" + name in model, name


def test_turn_2_does_not_start_when_turn_1_used_the_whole_cap():
    # turn 1 ends normally but reports the whole cap: nothing is left for turn 2, so it does not
    # start, and the run counts as stopped by the budget
    for usd in (6.0, 6.3):
        with tempfile.TemporaryDirectory() as t:
            step = turn_1()
            step["events"][-1] = ev_result(TABLES, session="s1", usd=usd)
            u = run_fake(t, [step, turn_2()], extra_args=("--max-usd", "6"))
            assert u.error is None and u.code == 1 and u.seen(2) is None
            assert u.lines[0]["aborted"] == "budget" and u.lines[0]["passed"] is False


def _cli_error_step(result_text, subtype="success", turn=1, **extra):
    """A turn in which `claude` itself reports an error instead of the model: init, an
    assistant event with the error message and a result with `is_error: true`, cost 0
    (that is how an expired OAuth session showed up: subtype `success`, `num_turns` 1)."""
    step = (turn_1 if turn == 1 else turn_2)()
    step["events"] = [step["events"][0],
                      ev_assistant("m1", text_block(result_text), usage=ev_usage(0, 0, 0, 0)),
                      {**ev_result(result_text, subtype=subtype, usd=0.0, turn_count=1, is_error=True),
                       **extra}]
    return step


def _aborts_on_cli_error(t, step, **kwargs):
    """A CLI error in turn 1 is an environment error: exit 2, no run log record, the raw
    logs are kept and turn 2 does not start."""
    u = run_fake(t, [step, turn_2()], **kwargs)
    _stops_with_usage_error(u, "error from claude itself")
    assert u.seen(1) is not None and u.seen(2) is None, "turn 2 started after all"
    _only_raw_logs_kept(u, "archimate-kit")
    return u


def test_is_error_with_an_authentication_text_gives_exit_2_and_no_run_line():
    hint = "log in again with `claude auth login` in a terminal and start the pilot again"
    cases = [(result_text, {}) for result_text in (
        "Failed to authenticate: OAuth session expired and could not be refreshed",  # the real message
        "OAuth token has been revoked",
        "Not logged in \u00b7 Please run /login",
        "API Error: 401 Unauthorized")]
    cases.append(("Request rejected", {"api_error_status": 401}))
    for result_text, extra in cases:
        with tempfile.TemporaryDirectory() as t:
            u = _aborts_on_cli_error(t, _cli_error_step(result_text, **extra))
            assert hint in str(u.error) and result_text in str(u.error), u.error
            assert "subtype success, is_error true" in str(u.error)
            raw_path = str(u.error).split("See ")[1].split(" for the raw stream")[0]
            assert os.path.isfile(raw_path), f"the reported raw stream does not exist: {raw_path}"
    # in a normal run (after a passed pilot) the message calls it "the run": the pilot already exists
    with tempfile.TemporaryDirectory() as t:
        log = open(run_fake(t, [turn_1(), turn_2()]).runlog).read()
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [_cli_error_step(cases[0][0]), turn_2()], pilot=False, earlier_runlog=log)
        assert u.code == 2 and u.seen(2) is None
        assert "claude auth login" in str(u.error) and "start the run again" in str(u.error)
        assert len(u.lines) == 1 and u.lines[0]["pilot"] is True, "a run line was added after all"


def test_is_error_with_another_text_also_gives_exit_2():
    for result_text, subtype in (("Internal server error. Please try again later.", "success"),
                           ("Execution failed", "error_during_execution")):
        with tempfile.TemporaryDirectory() as t:
            u = _aborts_on_cli_error(t, _cli_error_step(result_text, subtype=subtype))
            assert result_text in str(u.error) and f"subtype {subtype}, is_error true" in str(u.error)
            assert "claude auth login" not in str(u.error), "a different error does not get the login hint"
    # also in turn 2 (the session expires between the turns): environment error, the run stops without a line
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), _cli_error_step("Failed to authenticate: OAuth session expired "
                                                     "and could not be refreshed", turn=2)])
        assert u.code == 2 and u.lines == [] and u.seen(2) is not None
        assert "turn 2 ended with an error from claude itself" in str(u.error)
        assert "claude auth login" in str(u.error)
        _only_raw_logs_kept(u, "archimate-kit")
    # the detection itself: a normal result is not an error; an `error_*` subtype is one, even without
    # `is_error`; the text falls back to `errors` and is truncated
    assert H.cli_error(ev_result("done")) is None and H.cli_error(None) is None
    assert H.cli_error(ev_result("x", subtype="error_during_execution", is_error=False)) is not None
    res = ev_result("", subtype="error_during_execution")
    res["errors"] = ["Request was aborted"]
    assert H.cli_error(res)[0].startswith("Request was aborted") and H.cli_error(res)[1] is False
    assert len(H.cli_error(ev_result("x" * 1000, is_error=True))[0]) < 400


def test_budget_cap_stays_a_failed_run_even_with_is_error():
    # the CLI also sets `is_error` to true at the budget cap: the subtype decides, and that is an outcome
    # of a started run (exit 1, a line in the run log), not an environment error
    for result_text in ("stop", "Failed to authenticate: OAuth session expired 401 login"):
        res = ev_result(result_text, subtype="error_max_budget_usd", usd=6.2, is_error=True)
        assert res["is_error"] is True and H.cli_error(res) is None
        with tempfile.TemporaryDirectory() as t:
            step = turn_1()
            step["events"][-1] = res
            u = run_fake(t, [step, turn_2()])
            assert u.error is None and u.code == 1 and u.seen(2) is None
            assert u.lines[0]["aborted"] == "budget" and u.lines[0]["passed"] is False
    # also in turn 2: the run counts two turns and fails on the budget cap
    with tempfile.TemporaryDirectory() as t:
        step2 = turn_2()
        step2["events"][-1] = ev_result("stop", subtype="error_max_budget_usd", usd=4.6, is_error=True)
        u = run_fake(t, [turn_1(), step2])
        assert u.error is None and u.code == 1 and len(u.lines) == 1
        assert u.lines[0]["aborted"] == "budget" and len(u.lines[0]["turns"]) == 2


def _copy_in(t, *parts):
    """A file that represents another copy of the skill, under `t`."""
    copy_path = os.path.join(t, *parts)
    _write(copy_path, "# another copy of the skill\n")
    return copy_path


def _step_with_tools(*blocks, turn=1, result_text=None):
    """Turn 1 or 2 with extra tool calls before the end; `result_text` is the text that
    carries the result of the first call (e.g. claude's denial)."""
    step = (turn_1 if turn == 1 else turn_2)()
    extra = [ev_assistant("ml", *blocks)]
    if result_text is not None:
        extra.append(ev_tool_result(blocks[0]["id"], result_text))
    step["events"] = step["events"][:1] + extra + step["events"][1:]
    return step


def _is_leak(u, what, turn=1):
    _stops_with_usage_error(u, "isolation leak")
    assert f"in turn {turn}" in str(u.error) and what in str(u.error), u.error
    assert u.seen(2) is None or turn == 2, "turn 2 started after all"
    _only_raw_logs_kept(u, "archimate-kit")


def test_no_deny_rules_with_a_pattern_besides_the_tool_restrictions():
    # A `Read(…)` deny rule can cause a denial on `cd <workdir> && … | tail …` that has nothing to do with the
    # task. So there are no deny rules with a pattern in the argv: only
    # the three tools the model may not use, and the hard check afterwards (`isolation_leaks`) is the guarantee.
    import shlex
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), turn_2()])
        for n in (1, 2):
            argv = u.seen(n)["argv"]
            denied = argv[argv.index("--disallowedTools") + 1:]
            denied = denied[:next((i for i, a in enumerate(denied) if a.startswith("--")),
                                        len(denied))]
            assert denied == ["AskUserQuestion", "WebFetch", "WebSearch"], denied
            assert not any(a.startswith(("Read(", "Edit(", "Write(")) for a in argv), argv
        baseline = u.lines[0]["config"]
    # even with CLAUDE_CONFIG_DIR, no rules for <that directory>/plugins are added (that directory still
    # takes part in the leak check and the assert on personal copies), and the config does not change
    # because of it
    with tempfile.TemporaryDirectory() as t:
        cfg = os.path.join(t, "cfg")
        os.makedirs(cfg)
        u = run_fake(t, [turn_1(), turn_2()], config_dir=cfg)
        assert u.error is None, u.error
        for n in (1, 2):
            argv = u.seen(n)["argv"]
            assert not any(a.startswith(("Read(", "Edit(", "Bash(*")) for a in argv), argv
            assert not any(cfg in a for a in argv), "the CLAUDE_CONFIG_DIR folder does not belong in the argv"
        assert u.lines[0]["config"] == baseline, "a per-machine folder does not belong in the config hash"
    # the dry output: not a single `Read(`, `Edit(` or `Bash(*` rule under the deny list, and the allowed
    # `Bash(…)` patterns remain
    for line in _lines_with_claude(_dry()):
        argv = shlex.split(line)
        assert "Read(" not in line and "Edit(" not in line and ".claude/plugins" not in line
        assert not any(a.startswith("Bash(*") for a in argv)
        assert line.count("--disallowedTools AskUserQuestion WebFetch WebSearch --max-budget-usd 6") == 1
        assert "Bash(python3 *)" in argv
    # the deny rules no longer exist; the isolation leak stays covered by the hard check afterwards (the
    # `isolation_leak` tests below), even for a call that `claude` denied
    assert not any(hasattr(H, n) for n in ("deny_rules", "DENY_STATIC"))


def _leak_case(make, what):
    """A fresh temp directory per case (one raw directory per run remains): `make(t)` puts the
    copy in place and returns the turn-1 step with the tool call."""
    with tempfile.TemporaryDirectory() as t:
        _is_leak(run_fake(t, [make(t), turn_2()]), what)


def test_isolation_leak_another_copy_in_the_stream_gives_exit_2():
    plugins = ("home", ".claude", "plugins", "cache", "archimate-svg", "archimate-svg", "0.8.0",
               "skills", "archimate-svg", "references", "procedure.md")

    def denied_read(t):                       # the installed plugin, an attempt that claude denied
        return _step_with_tools(tool_block("l1", "Read", file_path=_copy_in(t, *plugins)),
                               result_text="Permission to read this file was denied.")
    _leak_case(denied_read, "Read")

    def chain_with_assignment(t):                  # scripts from a backup, via `S="…"` in a chain
        scripts = os.path.dirname(_copy_in(t, "back-up", "skills", "archimate-svg", "scripts", "archimate-svg.py"))
        return _step_with_tools(tool_block("l1", "Bash", command=f'S="{scripts}" && python3 "$S/archimate-svg.py" '
                                                                 "target.json --check"))
    _leak_case(chain_with_assignment, "Bash")

    def path_with_spaces(t):                       # in quotes
        scripts = os.path.dirname(_copy_in(t, "Application Support", "Claude", "skills", "archimate-svg",
                                            "scripts", "archimate-svg-controle.py"))
        return _step_with_tools(tool_block("l1", "Bash", command=f'ls "{scripts}"'))
    _leak_case(path_with_spaces, "Application Support")

    for shell_cmd in ("ls ~/.claude/plugins/cache", "cat $HOME/.claude/plugins/cache/x.md"):
        def in_home_dir(t, shell_cmd=shell_cmd):       # ~ and $HOME are expanded
            _copy_in(t, "home", ".claude", "plugins", "cache", "x.md")
            return _step_with_tools(tool_block("l1", "Bash", command=shell_cmd))
        _leak_case(in_home_dir, "Bash")

    def search_elsewhere(t, tool, **tool_input):                # searching outside the plugin for the skill
        _copy_in(t, "somewhere", "skills", "archimate-svg", "SKILL.md")
        somewhere = os.path.join(t, "somewhere")
        tool_input = {k: (v.replace("<SOMEWHERE>", somewhere) if isinstance(v, str) else v) for k, v in tool_input.items()}
        return _step_with_tools(tool_block("l1", tool, **tool_input))
    _leak_case(lambda t: search_elsewhere(t, "Glob", pattern="**/archimate-svg/SKILL.md", path="<SOMEWHERE>"), "Glob")
    _leak_case(lambda t: search_elsewhere(t, "Grep", pattern="Step", path="<SOMEWHERE>", glob="**/archimate-svg/*.md"), "Grep")
    _leak_case(lambda t: search_elsewhere(t, "Grep", pattern="Step", path="<SOMEWHERE>/skills/archimate-svg"), "Grep")

    def edit_in_copy(t):                         # an Edit on an existing file in a copy
        copy_path = _copy_in(t, "home", ".claude", "plugins", "cache", "plugin.json")
        return _step_with_tools(tool_block("l1", "Edit", file_path=copy_path, old_string="a", new_string="b"))
    _leak_case(edit_in_copy, "Edit")

    with tempfile.TemporaryDirectory() as t:      # also in turn 2: environment error, no line
        copy_path = _copy_in(t, "somewhere", "archimate-svg", "references", "notation.md")
        u = run_fake(t, [turn_1(), _step_with_tools(tool_block("l1", "Read", file_path=copy_path), turn=2)])
        _is_leak(u, "Read", turn=2)
        assert u.seen(2) is not None


def test_no_isolation_leak_for_the_own_plugin_dir_and_for_harmless_paths():
    with tempfile.TemporaryDirectory() as t:
        _copy_in(t, "home", ".claude", "plugins", "cache", "x.md")           # exists, but is not touched
        plugin = "<REALPLUGINDIR>/skills/archimate-svg"
        loop = ('for d in "${CLAUDE_PLUGIN_ROOT:-/none}/skills/archimate-svg" "$HOME/.copilot/skills/archimate-svg" '
               '"$HOME/.agents/skills/archimate-svg" "$HOME/.claude/skills/archimate-svg" '
               '".github/skills/archimate-svg" "skills/archimate-svg"; do\n'
               '  [ -f "$d/SKILL.md" ] && { echo "SKILLDIR=$d"; break; }\ndone')
        step = _step_with_tools(
            tool_block("a1", "Read", file_path=plugin + "/references/procedure.md"),      # our own copy
            tool_block("a2", "Bash", command=f'python3 "{plugin}/scripts/archimate-svg.py" target.json --check'),
            tool_block("a3", "Bash", command=loop),                                        # step 0a: does not exist
            tool_block("a4", "Bash", command="ls ~/.claude/skills/archimate-svg ~/.copilot/skills/archimate-svg"),
            tool_block("a5", "Glob", pattern="**/archimate-svg/SKILL.md"),                # search path = the work directory
            tool_block("a6", "Glob", pattern="**/*.md", path="<REALPLUGINDIR>"),
            tool_block("a7", "Read", file_path="/tmp/a-diagram.png"),                     # a PNG outside the work directory
            tool_block("a8", "Write", file_path="/tmp/nonexistent/archimate-svg-diagram.png"),
            tool_block("a9", "Bash", command="rsvg-convert -w 1400 target.svg -o /tmp/a-diagram.png && echo ok"),
            tool_block("a10", "Bash", command="ls ../.claude/skills/archimate-svg"))
        u = run_fake(t, [step, turn_2()])
        assert u.error is None and u.code in (0, 1), u.error
        assert len(u.lines) == 1 and u.lines[0]["aborted"] is None
    # the detection itself: a path with another $VAR cannot be judged and stays out of scope
    with tempfile.TemporaryDirectory() as t:
        _copy_in(t, "home", ".claude", "plugins", "cache", "x.md")
        call = {"nr": 0, "id": "z", "name": "Bash", "text": "",
                   "input": {"command": 'cat "$HOME/.claude/plugins/$UNKNOWN/x.md"'}}
        assert H.isolation_leaks([call], "/p", "/w", os.path.join(t, "home")) == []
        call["input"]["command"] = "cat ~/.claude/plugins/cache/x.md"
        assert H.isolation_leaks([call], "/p", "/w", os.path.join(t, "home")) \
            == [("Bash", "~/.claude/plugins/cache/x.md")]


# ── Group 6 — the quality gate ────────────────────────────────────────────
EXAMPLE = os.path.join(REPO, "plugins", "archimate-kit", "skills", "view", "references", "examples",
                         "generator-chain.json")
OPEN_SPEC = {"_provenance": "test", "_layout": "", "title": "t", "desc": "d",
             "elements": [{"id": "a", "type": "Application_Component", "label": "A", "pos": [40, 40]},
                          {"id": "b", "type": "Application_Service", "label": "B", "pos": [40, 200]}],
             "relations": [{"from": "a", "to": "b", "type": "realization"}]}
# The check summary, the closing block and the legend line below are the Dutch forms of an older (0.x)
# ref, which the harness still recognizes (`N segmenten`, `Bestanden:`, `Meetregel:`, `Stap 5:`,
# `Bewust:`, `Legende van de stereotype-iconen`); the English forms are tested next to them.
CHECK_SUMMARY = ("target.json: 10 segmenten · 0 kruising(en) · 0 lijn-door-box · 0 overlappende "
                "doospaar/paren · 0 kind(eren) in de kopband")
CLOSING = ("Bestanden:  target.json · target.svg · target.md\n"
             "Meetregel:  935x774 · 10/10 lijnen in één dimensie · 0 kruisingen · 0 lijn-door-box ·\n"
             "            0 overlappende dozen · 0 route-overrides · 0 open EA-3-gevallen\n"
             "Stap 5:     bekeken via rsvg-convert  →  de plaat klopt\n"
             "Bewust:     geen aanvaarde knik, verantwoord in _layout\n")
TARGET_MD = ("Introduction.\n\n![chain diagram](target.svg)\n\n<!-- layout: a chain from left to right -->\n\n"
           "> Legende van de stereotype-iconen (Driver, Goal, …)\n\nSource: target.json.\n")
SKILL_NAME = "archimate-svg:archimate-svg"


def stream(*steps):
    """Events for tool calls: (name, input, result text) in order."""
    events = []
    for i, (tool_name, tool_input, result_text) in enumerate(steps):
        events.append(ev_assistant(f"p{i}", tool_block(f"u{i}", tool_name, **tool_input)))
        events.append(ev_tool_result(f"u{i}", result_text))
    return events


STEP_SKILL = ("Skill", {"skill": SKILL_NAME}, "")
STEP_WRITE = ("Write", {"file_path": "target.json", "content": "{}"}, "")
STEP_CHECK = ("Bash", {"command": "python3 scripts/archimate-svg-controle.py target.json"}, CHECK_SUMMARY)
STEP_DIAGRAM = ("Bash", {"command": "rsvg-convert -w 700 target.svg -o diagram.png"}, "")
STEP_LOOK = ("Read", {"file_path": "diagram.png"}, "")
GOOD_STREAM = (STEP_SKILL, STEP_WRITE, STEP_CHECK, STEP_DIAGRAM, STEP_LOOK)


def steps_for(stem):
    """`GOOD_STREAM` for a final spec `<stem>.json` and a diagram `<stem>.svg`: the skill picks
    the file names itself, `target` is just an example."""
    def retarget(x):
        if isinstance(x, str):
            return x.replace("target.json", stem + ".json").replace("target.svg", stem + ".svg")
        if isinstance(x, dict):
            return {k: retarget(v) for k, v in x.items()}
        return x
    return tuple((n, retarget(inp), retarget(result_text)) for n, inp, result_text in GOOD_STREAM)


def target_md(stem):
    return TARGET_MD.replace("target.svg", stem + ".svg").replace("target.json", stem + ".json")


def make_gate(t, spec=EXAMPLE, steps=GOOD_STREAM, check_lines=1, final_text=CLOSING,
               md=TARGET_MD, gate=True, stem="target", with_run=True):
    """A work directory with a real final spec `<stem>.json`, a fresh diagram and a passing ctx."""
    workdir = os.path.join(t, "work")
    os.makedirs(workdir)
    _write(os.path.join(workdir, "source.json"), "{}")             # the input of the run: never a candidate
    if isinstance(spec, dict):
        _write(os.path.join(workdir, stem + ".json"), json.dumps(spec))
    else:
        shutil.copyfile(spec, os.path.join(workdir, stem + ".json"))
    out = H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [stem + ".json", stem + ".svg"], workdir)
    assert out[0] == 0, out
    _write(os.path.join(workdir, "target.md"), md)
    metrics_log = os.path.join(t, "metrics.log")
    line = {"soort": "controle", "spec": stem + ".json", "run": "r1", "totaal": 0}
    if not with_run:                                              # a ref that does not know ARCHIMATE_RUN
        del line["run"]
    _write(metrics_log, "".join(json.dumps(line) + "\n" for _ in range(check_lines)))
    return {"events": stream(*steps), "gate_held": gate, "work_dir": workdir,
            "plugin_dir": PLUGIN_WORKTREE, "metrics_log": metrics_log, "run_id": "r1", "final_text": final_text}


def _calls(*steps):
    return H.tool_calls(stream(*steps))


def test_spec_change_and_order():
    def counts(*steps, spec="target.json"):
        return H.is_spec_change(_calls(*steps)[0], spec)
    assert counts(("Edit", {"file_path": "target.json", "old_string": "a", "new_string": "b"}, ""))
    assert counts(("Write", {"file_path": "/somewhere/target.json", "content": "{}"}, ""))
    assert not counts(("Write", {"file_path": "target.md", "content": "x"}, ""))
    assert not counts(("Bash", {"command": "python3 /p/scripts/archimate-svg-controle.py target.json"}, ""))
    assert counts(("Bash", {"command": "sed -i 's/a/b/' target.json"}, ""))
    assert counts(("Bash", {"command": "python3 /p/scripts/archimate-svg-controle.py target.json && sed -i 's/a/b/' target.json"}, ""))
    assert not counts(("Bash", {"command": "cat target.json"}, ""))          # reading is not changing
    assert not counts(("Bash", {"command": "ls -la"}, ""))                 # does not name target.json
    assert not counts(("Bash", {"command": "python3 /p/scripts/archimate-svg.py target.json target.svg && rsvg-convert target.svg -o p.png"}, ""))
    assert H.split_command("a && b || c; d | e\nf") == ["a", "b", "c", "d", "e", "f"]
    # the order is that of the tool_use events in the stream
    sequence = _calls(STEP_SKILL, STEP_WRITE, STEP_CHECK,
                       ("Edit", {"file_path": "target.json", "old_string": "a", "new_string": "b"}, ""),
                       STEP_LOOK)
    assert [a["nr"] for a in sequence] == [0, 1, 2, 3, 4]
    assert H.last_spec_change(sequence, "target.json") == 3
    assert H.last_spec_change(_calls(STEP_SKILL, STEP_LOOK), "target.json") is None
    # the skill picks the name itself: what counts is the final spec found, not `target.json`
    assert counts(("Edit", {"file_path": "webshop.json", "old_string": "a", "new_string": "b"}, ""), spec="webshop.json")
    assert not counts(("Edit", {"file_path": "target.json", "old_string": "a", "new_string": "b"}, ""), spec="webshop.json")
    assert counts(("Bash", {"command": "sed -i 's/a/b/' webshop.json"}, ""), spec="webshop.json")
    assert not counts(("Bash", {"command": "python3 /p/scripts/archimate-svg-controle.py webshop.json"}, ""),
                    spec="webshop.json")
    assert not counts(("Write", {"file_path": "target.json", "content": "{}"}, ""), spec=None)     # without a final spec
    assert [a["nr"] for a in H.check_calls(_calls(("Bash", {"command": "x"},
            "webshop.json: 10 segmenten · 0 kruising(en)")), "webshop.json")] == [0]
    assert H.check_calls(_calls(("Bash", {"command": "x"}, CHECK_SUMMARY)), "webshop.json") == []
    assert H.check_calls(_calls(("Bash", {"command": "x"}, CHECK_SUMMARY)), None) == []


# The definition of a spec change: a Bash call counts only if at least one part can write the
# spec. The first group are the common shapes of a skill call, the rest the edge cases.
NO_CHANGE = [
    # calls that start with `cd` and `S=…`, separated by a newline or by `&&`
    'cd /w && S=/p/scripts && python3 "$S/archimate-svg.py" target.json target.svg',
    'cd /w\nS=/p/scripts\npython3 "$S/archimate-svg.py" target.json --check',
    'cd /w\nS=/p/scripts\npython3 "$S/archimate-svg.py" target.json --meet 2>&1 | tail -n 8',
    'cd /w\nS=/p/scripts\npython3 "$S/archimate-svg-controle.py" target.json\necho "exit: $?"',
    'cd /w\nS=/p/scripts\npython3 "$S/archimate-svg.py" target.json target.svg\n'
    'python3 "$S/archimate-svg.py" target.json --legende',
    'cat target.json', 'head -c 100 target.json | wc -c', 'tail -n 5 target.json', 'grep -c type target.json',
    'grep ">" target.json', 'grep -n "->" target.json',
    'echo x', 'echo "done target.json"', 'printf "%s\\n" target.json',
    'test -f target.json && echo ok', '[ -f target.json ] && echo ok', 'ls -la target.json', 'pwd; which python3; true',
    'export F=other.json; cat target.json',
    'F=other.json; cat "$F"; python3 "$S/archimate-svg.py" target.json',
    'rsvg-convert -w 700 target.svg -o diagram.png',
    'python3 "$S/archimate-svg.py" target.json --legende >> target.md',      # a redirect to something else
    'python3 "$S/archimate-svg.py" target.json target.svg  # target.json',
    'if [ -f target.json ]; then echo ok; fi',
]
IS_CHANGE = [
    'echo x > target.json', 'echo x >> target.json', 'echo x >target.json', 'echo x 2>target.json',
    'echo x &>target.json', 'echo a2>target.json', 'echo x > "target.json"', 'echo x > ./sub/target.json',
    'cat source.json > target.json', 'cat > target.json <<EOF\n{}\nEOF',
    'python3 "$S/archimate-svg.py" target.json --meet > target.json',     # also a skill script that redirects
    'echo x | tee target.json', 'echo x | tee -a target.json',
    "sed -i 's/a/b/' target.json", "sed -i.bak 's/a/b/' target.json", "perl -pi -e 's/a/b/' target.json",
    'cp source.json target.json', 'cp target.json reserve.json', 'mv target.json x.json', 'rm target.json',
    'ln -s target.json l.json', 'touch target.json', 'truncate -s 0 target.json', 'dd if=source.json of=target.json',
    'python3 -c "…" target.json',
    "python3 -c \"import json; f = open('target.json', 'w'); f.write('x')\"",    # a `;` inside the quotes does not split
    'python3 - target.json <<EOF\nprint(1)\nEOF', 'python3 fix.py target.json', 'python3 -m json.tool target.json',
    "sed -n '1p' target.json", 'jq . target.json',                            # unknown command: when in doubt, a change
    'echo target.json | xargs rm',                                          # the target comes through a pipe
    'F=target.json; rm "$F"', 'F=target.json; echo x > "$F"', 'F=target.json\nsed -i s/a/b/ ${F}',
    'echo $(rm target.json)', 'echo `rm target.json`', 'for f in target.json; do rm "$f"; done',
    'bash -c "python3 $S/archimate-svg.py target.json; rm target.json"',
    'echo ok & rm target.json', '( rm target.json )', '{ rm target.json; }',
    'python3 "$S/archimate-svg.py" target.json target.svg && sed -i s/a/b/ target.json',
    'python3 "$S/archimate-svg.py" target.json "unbalanced',
]


def test_spec_change_only_if_a_part_can_write_the_spec():
    def counts(shell_cmd, spec="target.json"):
        return H.is_spec_change({"name": "Bash", "input": {"command": shell_cmd}}, spec)
    for shell_cmd in NO_CHANGE:
        assert not counts(shell_cmd), f"wrongly counts as a change: {shell_cmd!r}"
    for shell_cmd in IS_CHANGE:
        assert counts(shell_cmd), f"wrongly does not count as a change: {shell_cmd!r}"
    # a call that does not name the spec does not change it, whatever it contains
    assert not counts("rm -rf other.json && sed -i s/a/b/ x.json")
    # split only outside quotes, backticks and `$(…)`; a comment line is dropped
    assert H.split_command('python3 -c "x; y | z\nw" target.json && echo "$(a; b)" ; c') == [
        'python3 -c "x; y | z\nw" target.json', 'echo "$(a; b)"', 'c']
    assert H.split_command("a && b || c; d | e\nf") == ["a", "b", "c", "d", "e", "f"]
    assert H.split_command("a 2>&1 | b &> x & c") == ["a 2>&1", "b &> x", "c"]
    assert H.split_command("# only a comment\nls # tail") == ["ls"]
    # only the skill's calls and `Write`/`Edit` count, not other tools
    assert not H.is_spec_change({"name": "Read", "input": {"file_path": "target.json"}}, "target.json")
    assert not H.is_spec_change({"name": "Bash", "input": {"command": "rm target.json"}}, None)


def test_cd_and_script_dir_in_every_call_do_not_fail_criteria_4_and_5():
    # a common shape: every call starts with `cd <workdir>` and `S=<scriptdir>`
    def sh(*lines):
        return "cd /w\nS=/p/scripts\n" + "\n".join(lines)
    check = ("Bash", {"command": sh('python3 "$S/archimate-svg.py" target.json --check')}, "")
    check_script = ("Bash", {"command": sh('python3 "$S/archimate-svg-controle.py" target.json', 'echo "exit: $?"')}, CHECK_SUMMARY)
    generate = ("Bash", {"command": "cd /w && S=/p/scripts && python3 \"$S/archimate-svg.py\" target.json target.svg"}, "")
    legend = ("Bash", {"command": sh('python3 "$S/archimate-svg.py" target.json target.svg',
                                      'python3 "$S/archimate-svg.py" target.json --legende')}, "")
    edit = ("Edit", {"file_path": "target.json", "old_string": "a", "new_string": "b"}, "")
    steps = (STEP_SKILL, STEP_WRITE, check, check_script, generate, STEP_DIAGRAM, STEP_LOOK, legend)
    sequence = _calls(*steps)
    assert H.last_spec_change(sequence, "target.json") == 1          # only the Write counts
    with tempfile.TemporaryDirectory() as t:
        verdict = _verdict(t, steps=steps)
        assert verdict["4"] is True and verdict["5"] is True, verdict
    # a real `Edit` of the spec after the last check and after the last PNG still fails criteria 4 and 5
    with_edit = steps + (edit, generate, legend)
    assert H.last_spec_change(_calls(*with_edit), "target.json") == len(steps)
    with tempfile.TemporaryDirectory() as t:
        verdict = _verdict(t, steps=with_edit)
        assert verdict["4"] is False and verdict["5"] is False, verdict


# The neutral note edit (EVALUATION_VERSION 1): an `Edit` in which every changed line (line
# diff of `old_string` against `new_string`) is a single-line scalar entry of the note field `_layout`
# does not count. Every other `_` key does count: the scripts read `_nest` from the input, so a `_`
# prefix is no guarantee.
NEUTRAL_EDITS = [
    ('"_layout": "",', '"_layout": "A note with \\"quotes\\", a \\\\ and an ö.",'),   # a note with quotes, a backslash and a non-ASCII letter
    ('  "_layout": "",', '  "_layout": "x",'),
    ('"_layout": ""', '"_layout": "x"'),                                      # without a comma
    ('"_layout": 1,', '"_layout": -2.5e+3,'), ('"_layout": true,', '"_layout": null,'),
    ('"_layout": false', '"_layout": 0'),
    ('  "title": "t",\n  "_layout": "",', '  "title": "t",\n  "_layout": "x",'),     # an unchanged context line
    ('"desc": "d",', '"desc": "d",\n"_layout": "n",'),                           # a `_layout` line added
    ('"desc": "d",\n"_layout": "n",', '"desc": "d",'),                            # or removed
    ('"_layout": "",\r\n', '"_layout": "x",\r\n'),
]
CHANGING_EDITS = [
    ('": ""', '": "x"'), ('""', '"x"'),                                           # a fragment that does not show the `_` key
    ('"title": "a",\n"_layout": "",', '"title": "b",\n"_layout": "x",'),         # a normal line and `_layout`
    ('"_layout": "",', '"_layout": "x",\n"title": "b",'),
    ('"_layout": "",', '"_layout": {\n"_a": 1\n},'),                              # a value spanning several lines
    ('"_layout": {\n"a": 1\n},', '"_layout": {\n"a": 2\n},'),                   # an inner line without a `_` key
    ('"_layout": {\n"_a": 1\n},', '"_layout": {\n"_a": 2\n},'),                   # …and an inner line with another `_` key
    ('"_layout": [\n"x"\n],', '"_layout": [\n"y"\n],'),
    ('"_layout": "",', '"_layout": {},'), ('"_layout": "",', '"_layout": [],'),    # an object or array is not a scalar value
    ('"name_x": "a",', '"name_x": "b",'),                                         # an underscore, but not a `_` key
    ('"_layout": "",', '"_layout": "x", "type": "y",'),                          # two entries on one line
    ('"_layout": "",', '"_layout": "a" "b",'), ('"_layout": "",', '"_layout": ,'),
    ('"_layout": "",', '"_layout": "",'),                                         # nothing changed
    # every other `_` key counts: the generator reads `_nest` from a relation and then changes the diagram
    ('"_nest": false,', '"_nest": true,'), ('"desc": "d",', '"desc": "d",\n"_nest": true,'),
    ('"_nest": true,', '"_nest": false,'), ('"_nest": true,\n', ''),
    ('"_tier": 1,', '"_tier": 2,'), ('"_w": 100,', '"_w": 999,'), ('"_x": 1,', '"_x": 2,'),
    ('"_comment": "",', '"_comment": "x",'), ('"desc": "d",', '"desc": "d",\n"_comment": "x",'),
    ('"_provenance": "a",', '"_provenance": "b",'), ('"_bare": 1,', '"_bare": 2,'), ('"_a": 1,', '"_a": 2,'),
    ('"_layout": "",\n"_comment": "",', '"_layout": "x",\n"_comment": "y",'),   # `_layout` and another `_` key
    ('"_layoutx": "",', '"_layoutx": "x",'), ('"_layout2": 1,', '"_layout2": 2,'),    # another key with the same first letters
    ('"x_layout": "",', '"x_layout": "x",'), ('"layout": "",', '"layout": "x",'), ('"_Layout": "",', '"_Layout": "x",'),
    ('"_l\\u0061yout": "",', '"_l\\u0061yout": "x",'),                           # the same key with an escape: not literal
    ('"_": "",', '"_": "x",'), ('"": "",', '"": "x",'),
]


def _edit(old, new, spec_file="target.json"):
    return {"name": "Edit", "input": {"file_path": spec_file, "old_string": old, "new_string": new}}


def test_a_neutral_note_edit_does_not_count_as_spec_change():
    for old, new in NEUTRAL_EDITS:
        assert not H.is_spec_change(_edit(old, new), "target.json"), f"wrongly counts: {old!r} → {new!r}"
    for old, new in CHANGING_EDITS:
        assert H.is_spec_change(_edit(old, new), "target.json"), f"wrongly does not count: {old!r} → {new!r}"
    # a `Write` with only `_layout` always counts, and so does a `Bash` call on a `_` field
    assert H.is_spec_change({"name": "Write", "input": {"file_path": "target.json",
                                                              "content": '{\n"_layout": "x"\n}'}}, "target.json")
    for shell_cmd in ("sed -i 's/\"_layout\": \"\"/\"_layout\": \"x\"/' target.json",
                     "python3 -c \"import json; d = json.load(open('target.json')); d['_layout'] = 'x'\" target.json",
                     "echo '\"_layout\": \"x\"' >> target.json"):
        assert H.is_spec_change({"name": "Bash", "input": {"command": shell_cmd}}, "target.json"), shell_cmd
    # another spec or no final spec: the note rule changes nothing there
    assert not H.is_spec_change(_edit('"_nest": false,', '"_nest": true,', spec_file="other.json"), "target.json")
    assert not H.is_spec_change(_edit('"_layout": "",', '"_layout": "x",'), None)
    # an input without two strings is never a note edit (when in doubt, a change)
    for tool_input in ({"file_path": "target.json"}, {"file_path": "target.json", "old_string": None, "new_string": "x"},
                   {"file_path": "target.json", "old_string": '"_layout": "",', "new_string": 2}):
        assert H.is_spec_change({"name": "Edit", "input": tool_input}, "target.json"), tool_input
    assert not H.is_note_edit({}) and not H.is_note_edit({"old_string": "", "new_string": ""})
    assert H.NOTE_FIELDS == frozenset({"_layout"}), "a fixed set: a new field takes a deliberate decision"
    # the changed lines themselves: context is ignored, an insertion and a deletion count
    assert H._changed_lines("a\nb\nc", "a\nB\nc") == ["b", "B"]
    assert H._changed_lines("a\nb", "a\nb\nc") == ["c"] and H._changed_lines("a\nb", "a") == ["b"]
    assert H._changed_lines("a", "a") == []


def test_criteria_4_and_5_stay_true_if_only_a_note_edit_follows_check_and_png():
    # a last tool call that is an `Edit` filling in `"_layout": ""`, after the last
    # check and after the PNG read
    note = ("Edit", {"file_path": "target.json", "old_string": '"_layout": "",',
                        "new_string": '"_layout": "Each element sits on its layer.",'}, "")
    steps = GOOD_STREAM + (note,)
    assert H.last_spec_change(_calls(*steps), "target.json") == 1        # only the `Write` counts
    with tempfile.TemporaryDirectory() as t:
        verdict = _verdict(t, steps=steps)
        assert verdict["4"] is True and verdict["5"] is True, verdict
    # the same edit with a normal line added, a `Write` or a `sed -i` after it: the criteria fail
    ordinary = ("Edit", {"file_path": "target.json", "old_string": '"title": "a",\n"_layout": "",',
                       "new_string": '"title": "b",\n"_layout": "x",'}, "")
    rewrite = ("Write", {"file_path": "target.json", "content": '{"_layout": "x"}'}, "")
    sed = ("Bash", {"command": "sed -i 's/\"_layout\": \"\"/\"_layout\": \"x\"/' target.json"}, "")
    for change in (ordinary, rewrite, sed):
        with tempfile.TemporaryDirectory() as t:
            verdict = _verdict(t, steps=GOOD_STREAM + (change,))
            assert verdict["4"] is False and verdict["5"] is False, (change, verdict)


def test_an_edit_on_nest_counts_as_spec_change_even_if_the_diagram_is_rerendered_afterwards():
    # `_nest` in a relation was not a note to the generator of 0.x: it kept a filled-in value and the relation
    # then got no line, so `"_nest": true` changed the diagram at those refs. Since 1.0 the generator ignores the
    # key (with a WARNING that names --migrate), but the harness measures old refs too, so the edit still counts
    # as a spec change. If the agent then renders again, the diagram is byte-identical to a fresh render
    # (criterion 3 passes) and criteria 4 and 5 are the only gate: without a new check and PNG read they fail.
    with open(EXAMPLE, encoding="utf-8") as f:
        spec = json.load(f)
    without_nest, with_nest = json.loads(json.dumps(spec)), json.loads(json.dumps(spec))
    with_nest["relations"][0]["_nest"] = True
    with tempfile.TemporaryDirectory() as t:
        renders = []
        for label, spec_data in (("without", without_nest), ("with", with_nest)):
            _write(os.path.join(t, label + ".json"), json.dumps(spec_data))
            assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [label + ".json", label + ".svg"], t)[0] == 0
            with open(os.path.join(t, label + ".svg"), "rb") as f:
                renders.append(f.read())
        assert renders[0] == renders[1], "since 1.0 the generator ignores `_nest`: it is a 0.x name"
    nest = ("Edit", {"file_path": "target.json", "old_string": '"_nest": false,', "new_string": '"_nest": true,'}, "")
    render = ("Bash", {"command": "python3 scripts/archimate-svg.py target.json target.svg"}, "")
    assert H.last_spec_change(_calls(*GOOD_STREAM, nest), "target.json") == len(GOOD_STREAM)
    with tempfile.TemporaryDirectory() as t:               # the spec on disk carries the edit, the diagram has been rendered again
        verdict = _verdict(t, spec=with_nest, steps=GOOD_STREAM + (nest, render))
        assert verdict["3"] is True, verdict               # criterion 3 does not catch it
        assert verdict["4"] is False and verdict["5"] is False, verdict
    with tempfile.TemporaryDirectory() as t:               # with a new check and PNG read afterwards: true
        verdict = _verdict(t, spec=with_nest, steps=GOOD_STREAM + (nest, render, STEP_CHECK, STEP_DIAGRAM, STEP_LOOK),
                           check_lines=2)
        assert verdict["3"] is True and verdict["4"] is True and verdict["5"] is True, verdict
    # a made-up `_comment` counts just the same: a `_` prefix is no free pass
    remark = ("Edit", {"file_path": "target.json", "old_string": '"_comment": "",',
                          "new_string": '"_comment": "x",'}, "")
    with tempfile.TemporaryDirectory() as t:
        verdict = _verdict(t, steps=GOOD_STREAM + (remark,))
        assert verdict["4"] is False and verdict["5"] is False, verdict


def test_no_skill_script_reads_the_note_field_layout():
    # Guard for `NOTE_FIELDS`: `_layout` does not count as a spec change because no skill script
    # reads it for the diagram. If `"_layout"` does appear in a script, the generator may read the field:
    # then adjust `NOTE_FIELDS` and `EVALUATION_VERSION` (a different judgment, so a new version). One
    # exception: `embed()` in `archimate_kit/embed.py` puts the field in the layout comment of the
    # target document; the diagram does not change because of it.
    # Since 1.0 the scripts are one entry point and the package `archimate_kit/`: scan them all.
    import re
    dir_ = os.path.join(REPO, "plugins", "archimate-kit", "skills", "view", "scripts")
    scripts = sorted(os.path.relpath(os.path.join(d, n), dir_) for d, _, names in os.walk(dir_)
                     for n in names if n.endswith(".py"))
    assert "archimate-view.py" in scripts and os.path.join("archimate_kit", "embed.py") in scripts \
        and len(scripts) >= 20, scripts
    for script_name in scripts:
        with open(os.path.join(dir_, script_name), encoding="utf-8") as f:
            script_text = f.read()
        if script_name == os.path.join("archimate_kit", "embed.py"):
            script_text = re.sub(r"\ndef embed\(.*?(?=\ndef )", "\n", script_text, flags=re.DOTALL)
        found = re.search(r"""["']_layout["']""", script_text)
        assert not found, (f"{script_name} names {found.group(0)}: does a skill script read the note field? Update "
                              "NOTE_FIELDS and EVALUATION_VERSION in harness.py")


def test_a_line_continuation_in_a_bash_call_does_not_count_as_start_of_a_new_part():
    def counts(shell_cmd, spec="target.json"):
        return H.is_spec_change({"name": "Bash", "input": {"command": shell_cmd}}, spec)
    # two plain checks with a line continuation, with the script names of a 0.x ref
    # (`archimate-svg-controle.py`, `archimate-nesting-toets.py`): no spec change
    check_cmd = ('S=../plugin/skills/archimate-svg/scripts && \\\n'
                'python3 $S/archimate-svg-controle.py target.json; echo "exit check: $?" && \\\n'
                'python3 $S/archimate-nesting-toets.py target.json')
    assert H.split_command(check_cmd) == [
        "S=../plugin/skills/archimate-svg/scripts", "python3 $S/archimate-svg-controle.py target.json",
        'echo "exit check: $?"', "python3 $S/archimate-nesting-toets.py target.json"]
    assert not counts(check_cmd)
    # a writer still counts, even with a line continuation before it, in between or in its target
    assert counts("printf x > target.json \\\n&& true")
    assert counts("python3 $S/archimate-svg-controle.py target.json && \\\nsed -i s/a/b/ target.json")
    assert counts("echo x > \\\ntarget.json") and counts("sed -i s/a/b/ target.\\\njson")      # bash joins the lines together
    assert not counts("cat target.\\\njson") and not counts("cat target.json \\\n| wc -l")
    # the two characters are dropped, even inside double quotes; inside single quotes they stay literal
    assert H.split_command("a && \\\nb") == ["a", "b"] and H.split_command("a\\\nb") == ["ab"]
    assert H.split_command('echo "a\\\nb" && c') == ['echo "ab"', "c"]
    assert H.split_command("echo 'a\\\nb' && c") == ["echo 'a\\\nb'", "c"]
    # an escaped backslash before a newline is not a line continuation: the newline just splits
    assert H.split_command("echo \\\\\nls") == ["echo \\\\", "ls"]
    # a comment line ends at the newline, even with a backslash before it
    assert H.split_command("ls # a \\\nrm target.json") == ["ls", "rm target.json"] and counts("ls # a \\\nrm target.json")
    # and the category of the call is unchanged (it does not split)
    assert H.bash_category(check_cmd) == "skillscript"


def test_own_calls_of_the_harness_without_metrics_hook():
    with tempfile.TemporaryDirectory() as t:
        ctx = make_gate(t)
        previous = {k: os.environ.get(k) for k in ("ARCHIMATE_METRICS_LOG", "ARCHIMATE_METING", "ARCHIMATE_RUN")}
        os.environ["ARCHIMATE_METRICS_LOG"] = os.environ["ARCHIMATE_METING"] = ctx["metrics_log"]
        os.environ["ARCHIMATE_RUN"] = "r1"
        try:
            with open(ctx["metrics_log"], "rb") as f:
                before = f.read()
            verdict = H.evaluate(ctx)
        finally:
            for k, v in previous.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        with open(ctx["metrics_log"], "rb") as f:
            after = f.read()
        assert verdict["2"] is True and verdict["3"] is True
        assert after == before, "the gate checks added lines to the run's metrics log"
        assert len(H.metrics_log_lines(ctx["metrics_log"], "r1", "check-geometry", "target.json")) == 1


def _verdict(t, **kwargs):
    return H.evaluate(make_gate(t, **kwargs))


def test_criterion_1_skill_invoked_and_gate_held():
    with tempfile.TemporaryDirectory() as t:
        assert _verdict(t)["1"] is True
    with tempfile.TemporaryDirectory() as t:                     # without plugin prefix
        steps = (("Skill", {"skill": "archimate-svg"}, ""),) + GOOD_STREAM[1:]
        assert _verdict(t, steps=steps)["1"] is True
    with tempfile.TemporaryDirectory() as t:                     # the skill never invoked
        assert _verdict(t, steps=GOOD_STREAM[1:])["1"] is False
    with tempfile.TemporaryDirectory() as t:                     # gate not held
        assert _verdict(t, gate=False)["1"] is False
    with tempfile.TemporaryDirectory() as t:                     # another skill
        steps = (("Skill", {"skill": "something-else"}, ""),) + GOOD_STREAM[1:]
        assert _verdict(t, steps=steps)["1"] is False


def test_criterion_2_final_spec_and_open_nesting_cases():
    with tempfile.TemporaryDirectory() as t:
        assert _verdict(t)["2"] is True
    with tempfile.TemporaryDirectory() as t:                     # check with findings (exit 1)
        # the bare bench passes with the 2D layout; the 1D layout (`layout: row`) stays red
        with open(os.path.join(REPO, "benchmarks", "bench-crossing-dense.json"),
                  encoding="utf-8") as f:
            crossing = dict(json.load(f), layout="row")
        assert _verdict(t, spec=crossing)["2"] is False
    for layout, expected in (("a and b deliberately stayed a line", True), ("", False),
                             ("bat and bot", False), ("only a", False)):
        with tempfile.TemporaryDirectory() as t:
            spec = dict(OPEN_SPEC, _layout=layout)
            assert _verdict(t, spec=spec)["2"] is expected, repr(layout)
    with tempfile.TemporaryDirectory() as t:                     # missing final spec
        ctx = make_gate(t)
        os.remove(os.path.join(ctx["work_dir"], "target.json"))
        assert H.evaluate(ctx)["2"] is False
    with tempfile.TemporaryDirectory() as t:                     # broken final spec: false, no crash
        ctx = make_gate(t)
        _write(os.path.join(ctx["work_dir"], "target.json"), "{broken")
        assert H.evaluate(ctx)["2"] is False


def test_criterion_3_diagram_byte_identical_and_not_by_hand():
    with tempfile.TemporaryDirectory() as t:
        assert _verdict(t)["3"] is True
    with tempfile.TemporaryDirectory() as t:                     # one byte of difference
        ctx = make_gate(t)
        with open(os.path.join(ctx["work_dir"], "target.svg"), "ab") as f:
            f.write(b" ")
        assert H.evaluate(ctx)["3"] is False
    for tool_name, tool_input in (("Write", {"file_path": "target.svg", "content": "<svg/>"}),
                         ("Edit", {"file_path": "target.svg", "old_string": "a", "new_string": "b"})):
        with tempfile.TemporaryDirectory() as t:                 # bytes equal, but written by hand
            steps = GOOD_STREAM + ((tool_name, tool_input, ""),)
            assert _verdict(t, steps=steps)["3"] is False, tool_name
    with tempfile.TemporaryDirectory() as t:                     # no diagram
        ctx = make_gate(t)
        os.remove(os.path.join(ctx["work_dir"], "target.svg"))
        assert H.evaluate(ctx)["3"] is False


def test_criterion_4_png_after_the_last_change():
    with tempfile.TemporaryDirectory() as t:
        assert _verdict(t)["4"] is True
    with tempfile.TemporaryDirectory() as t:                     # the only PNG before the last change
        steps = (STEP_SKILL, STEP_DIAGRAM, STEP_LOOK, STEP_WRITE, STEP_CHECK)
        assert _verdict(t, steps=steps)["4"] is False
    with tempfile.TemporaryDirectory() as t:                     # an Edit after the PNG
        edit = ("Edit", {"file_path": "target.json", "old_string": "a", "new_string": "b"}, "")
        assert _verdict(t, steps=GOOD_STREAM + (edit,))["4"] is False
    with tempfile.TemporaryDirectory() as t:                     # no Read of a .png
        assert _verdict(t, steps=(STEP_SKILL, STEP_WRITE, STEP_CHECK))["4"] is False


def test_criterion_5_check_after_the_last_change_and_metrics_log():
    with tempfile.TemporaryDirectory() as t:
        assert _verdict(t)["5"] is True
    with tempfile.TemporaryDirectory() as t:                     # after the last check there is still an Edit
        edit = ("Edit", {"file_path": "target.json", "old_string": "a", "new_string": "b"}, "")
        assert _verdict(t, steps=GOOD_STREAM + (edit,))["5"] is False
    with tempfile.TemporaryDirectory() as t:                     # two check calls, one metrics log line
        assert _verdict(t, steps=GOOD_STREAM + (STEP_CHECK,), check_lines=1)["5"] is False
    with tempfile.TemporaryDirectory() as t:                     # as many lines as calls
        assert _verdict(t, steps=GOOD_STREAM + (STEP_CHECK,), check_lines=2)["5"] is True
    with tempfile.TemporaryDirectory() as t:                     # empty metrics log: the variables did not come through
        assert _verdict(t, check_lines=0)["5"] is False
    with tempfile.TemporaryDirectory() as t:                     # recognized by the result, not by the command
        disguised = ("Bash", {"command": "bash run-check.sh"}, CHECK_SUMMARY)
        steps = (STEP_SKILL, STEP_WRITE, disguised, STEP_DIAGRAM, STEP_LOOK)
        assert _verdict(t, steps=steps)["5"] is True
    with tempfile.TemporaryDirectory() as t:                     # no check call in the stream
        assert _verdict(t, steps=(STEP_SKILL, STEP_WRITE, STEP_DIAGRAM, STEP_LOOK))["5"] is False
    with tempfile.TemporaryDirectory() as t:                     # lines from another run do not count
        ctx = make_gate(t)
        _write(ctx["metrics_log"], json.dumps({"soort": "controle", "spec": "target.json", "run": "r2", "totaal": 0}) + "\n")
        assert H.evaluate(ctx)["5"] is False
    # a ref that does not know ARCHIMATE_RUN (the tag 0.8.0) writes lines without `run`: they belong to the run of
    # the metrics log, so the count is right, even with more than one check; and a foreign `run` stays out of the count
    with tempfile.TemporaryDirectory() as t:
        assert _verdict(t, with_run=False)["5"] is True
    with tempfile.TemporaryDirectory() as t:
        assert _verdict(t, steps=GOOD_STREAM + (STEP_CHECK,), check_lines=2, with_run=False)["5"] is True
    with tempfile.TemporaryDirectory() as t:                     # two calls, one line: still a false failure
        assert _verdict(t, steps=GOOD_STREAM + (STEP_CHECK,), check_lines=1, with_run=False)["5"] is False
    with tempfile.TemporaryDirectory() as t:                     # empty metrics log without run fields: also false
        assert _verdict(t, check_lines=0, with_run=False)["5"] is False
    with tempfile.TemporaryDirectory() as t:                     # without `run` plus a foreign `run`: that one does not count
        ctx = make_gate(t, with_run=False)
        with open(ctx["metrics_log"], "a") as f:
            f.write(json.dumps({"soort": "controle", "spec": "target.json", "run": "r2", "totaal": 0}) + "\n")
        assert H.evaluate(ctx)["5"] is True
    with tempfile.TemporaryDirectory() as t:                     # the order still applies: an Edit after the last check
        edit = ("Edit", {"file_path": "target.json", "old_string": "a", "new_string": "b"}, "")
        assert _verdict(t, steps=GOOD_STREAM + (edit,), with_run=False)["5"] is False


# The chain report of `archimate-svg.py --keten` in an older (0.x) ref, the one command for the check
# chain there: a header line `keten <spec> · N elementen · M lijnen · BxH`, then the blocks SPEC, PLAAT,
# GEOMETRIE, … The harness still recognizes this Dutch form next to the English one.
CHAIN_REPORT = ("keten target.json · 18 elementen · 10 lijnen · 935x774\n"
                "SPEC        18 elementen · 10 lijnen · 0 niet 1D\n"
                "PLAAT       target.svg\n"
                "GEOMETRIE   0 bevinding(en)\n"
                "NESTING     0 open · 0 terecht lijn\n"
                "PLAATCHECK  0 buiten canvas · 0 titel over · portret nee\n"
                "PNG         /tmp/archimate-svg-target-ab12cd34.png (935x774, rsvg-convert)\n"
                "Meetregel:  935x774 · 10/10 lijnen in één dimensie · 0 kruisingen · 0 lijn-door-box · "
                "0 overlappende dozen · 0 route-overrides · 0 open EA-3-gevallen\n"
                "UITKOMST    exit 0 — groen\n")
CHAIN_CALL = ("Bash", {"command": 'cd /w\nS=/p/scripts\npython3 "$S/archimate-svg.py" target.json --keten'},
                 CHAIN_REPORT)


def _chain_gate(t, steps, check_lines=1, chain_lines=1):
    """A gate ctx whose metrics log, as with `--keten`, carries one `controle` line and
    one `keten` line per call."""
    ctx = make_gate(t, steps=steps, check_lines=check_lines)
    with open(ctx["metrics_log"], "a", encoding="utf-8") as f:
        for _ in range(chain_lines):
            f.write(json.dumps({"soort": "keten", "spec": "target.json", "run": "r1", "exit": 0}) + "\n")
    return ctx


def test_chain_report_counts_as_check_call():
    steps = (STEP_SKILL, STEP_WRITE, CHAIN_CALL, STEP_LOOK)
    calls = _calls(*steps)
    assert [a["nr"] for a in H.check_calls(calls, "target.json")] == [2]
    # the chain is not a spec change, and `archimate-svg.py` (and the chain module) are skill scripts
    assert [a["nr"] for a in calls if H.is_spec_change(a, "target.json")] == [1]
    assert H.bash_category(CHAIN_CALL[1]["command"]) == "skillscript"
    assert H.bash_category("python3 /p/scripts/archimate-svg-keten.py target.json") == "skillscript"
    assert H.CHAIN_SCRIPT in H.SKILLSCRIPTS
    with tempfile.TemporaryDirectory() as t:       # one call, one check line and one chain line: criterion 5 true
        ctx = _chain_gate(t, steps)
        verdict = H.evaluate(ctx)
        assert verdict["4"] is True and verdict["5"] is True, verdict
        # the chain line counts toward nothing: one round, the curve comes from the check line
        assert H.rounds_and_curve(ctx["metrics_log"], "r1", "target.json") == (1, [0])
        assert len(H.metrics_log_lines(ctx["metrics_log"], "r1", "check-geometry", "target.json")) == 1
        assert len(H.metrics_log_lines(ctx["metrics_log"], "r1", "chain", "target.json")) == 1
    with tempfile.TemporaryDirectory() as t:       # an Edit after the chain: the order still applies
        edit = ("Edit", {"file_path": "target.json", "old_string": "a", "new_string": "b"}, "")
        assert H.evaluate(_chain_gate(t, steps + (edit,)))["5"] is False
    with tempfile.TemporaryDirectory() as t:       # the chain after the last change and before the PNG read
        assert H.evaluate(_chain_gate(t, (STEP_SKILL, STEP_WRITE, CHAIN_CALL)))["4"] is False
    with tempfile.TemporaryDirectory() as t:       # a chain call next to the separate check: two calls, two lines
        ctx = _chain_gate(t, (STEP_SKILL, STEP_WRITE, STEP_CHECK, CHAIN_CALL, STEP_LOOK), check_lines=2)
        assert H.evaluate(ctx)["5"] is True
    with tempfile.TemporaryDirectory() as t:       # one call that runs the chain and the check: one hit, two lines (false failure)
        combined = ("Bash", {"command": 'cd /w && python3 "$S/archimate-svg.py" target.json --keten && '
                                            'python3 "$S/archimate-svg-controle.py" target.json'},
                        CHAIN_REPORT + CHECK_SUMMARY)
        ctx = _chain_gate(t, (STEP_SKILL, STEP_WRITE, combined, STEP_LOOK), check_lines=2)
        assert H.evaluate(ctx)["5"] is False
    # the header line must name the final spec, in the fixed form, and the report must not be missing (exit 2: stdout empty)
    assert H.check_calls(_calls(("Bash", {"command": "x"}, CHAIN_REPORT)), "other.json") == []
    assert H.check_calls(_calls(("Bash", {"command": "x"}, "")), "target.json") == []
    assert H.check_calls(_calls(("Bash", {"command": "x"}, "keten target.json without the counts")), "target.json") == []
    assert H.check_calls(_calls(("Bash", {"command": "x"}, "text\n" + CHAIN_REPORT)), "target.json")
    assert H.check_calls(_calls(("Bash", {"command": "x"}, "x " + CHAIN_REPORT)), "target.json") == []
    assert H.check_calls(_calls(("Read", {"file_path": "r.txt"}, CHAIN_REPORT)), "target.json") == []
    singular = CHAIN_REPORT.replace("18 elementen · 10 lijnen", "1 element · 1 lijn")      # singular, as the spec can report it
    assert H.check_calls(_calls(("Bash", {"command": "x"}, singular)), "target.json")
    assert H.check_calls(_calls(("Bash", {"command": "x"}, CHAIN_REPORT)), None) == []
    # a copy of the chain module outside the plugin counts as another copy of the skill (isolation leak)
    with tempfile.TemporaryDirectory() as t:
        copied_script = os.path.join(t, "elsewhere", H.CHAIN_SCRIPT)
        _write(copied_script, "# copy\n")
        workdir, plugin, home = (os.path.join(t, n) for n in ("work", "plugin", "home"))
        for dir_ in (workdir, plugin, home):
            os.makedirs(dir_)
        leak = _calls(("Read", {"file_path": copied_script}, ""))
        assert H.isolation_leaks(leak, plugin, workdir, home) == [("Read", copied_script)]


def test_criterion_6_closing_block():
    with tempfile.TemporaryDirectory() as t:
        assert _verdict(t)["6"] is True
    with tempfile.TemporaryDirectory() as t:                     # spaces before the labels are allowed
        indented = "".join("  " + r + "\n" for r in CLOSING.splitlines())
        assert _verdict(t, final_text=indented)["6"] is True
    for label in ("Bestanden", "Meetregel", "Stap 5", "Bewust"):
        with tempfile.TemporaryDirectory() as t:                 # every line is required
            without_label = "\n".join(r for r in CLOSING.splitlines() if not r.startswith(label + ":")) + "\n"
            assert _verdict(t, final_text=without_label)["6"] is False, label
    with tempfile.TemporaryDirectory() as t:                     # an empty Bewust line
        empty = CLOSING.replace("Bewust:     geen aanvaarde knik, verantwoord in _layout", "Bewust:")
        assert _verdict(t, final_text=empty)["6"] is False
    with tempfile.TemporaryDirectory() as t:                     # step 5 needs content, not `viewed via`
        other = CLOSING.replace("bekeken via rsvg-convert  →  de plaat klopt", "see above")
        assert _verdict(t, final_text=other)["6"] is True
    with tempfile.TemporaryDirectory() as t:                     # step 5 not performed (0.x `NIET UITGEVOERD`)
        not_viewed = CLOSING.replace("bekeken via rsvg-convert  →  de plaat klopt",
                                 "NIET UITGEVOERD  →  geen rasterizer  (keten onvolledig)")
        assert _verdict(t, final_text=not_viewed)["6"] is False
    with tempfile.TemporaryDirectory() as t:                     # no closing text
        assert _verdict(t, final_text="")["6"] is False


def test_fast_path_short_closing_and_no_look():
    """EVALUATION_VERSION 5: one green `--plaat` is the fast path; then the short
    closing block (criterion 6) suffices and no look at the PNG (criterion 4) is needed. The
    `--plaat` flag, the `UITKOMST` line and the closing labels are the 0.x forms the harness still
    recognizes."""
    diagram = {"nr": 0, "name": "Bash", "input": {"command": "python3 x/archimate-svg.py target.json --plaat"},
             "text": "…\nUITKOMST    exit 0 — groen, maar 1 zachte melding(en): noem ze aan de poort"}
    short = "Bestanden:  target.json · target.svg · target.md\nDoorlooptijd: ingebed na 80 s · verwacht ~100 s\n"
    assert H.fast_path([diagram]) is True
    assert H.criterion_6({"final_text": short, "calls": [diagram]}) is True
    assert H.criterion_4({"calls": [diagram], "final_files": {"spec": "target.json"}}) is True
    red = dict(diagram, text="UITKOMST    exit 1 — 1 bevinding(en)")
    assert H.fast_path([red]) is False
    assert H.criterion_6({"final_text": short, "calls": [red]}) is False
    assert H.fast_path([diagram, dict(diagram, nr=1)]) is False      # two rounds: no fast path
    # in a ref with the English flags the round is `--view`; `archimate-view.py` alone is not a round
    view = dict(diagram, input={"command": "python3 x/archimate-view.py target.json --view"})
    assert H.fast_path([view]) is True
    assert H.fast_path([dict(diagram, input={"command": "python3 x/archimate-view.py target.json"})]) is False



def test_reports_and_metrics_log_of_an_older_ref_with_dutch_labels_and_of_a_newer_one():
    """An older ref writes Dutch report lines, closing labels and log keys (the 0.x forms the
    harness still recognizes); a newer ref English ones. The harness measures both the same way."""
    # the metrics log: old and new lines normalize to the same record
    old = {"tijd": "t", "soort": "controle", "spec": "target.json", "run": "r1", "totaal": 2,
           "segmenten": 5, "door_box": 1, "evenwijdig": 1}
    new = {"time": "t", "kind": "check-geometry", "spec": "target.json", "run": "r1", "total": 2,
           "segments": 5, "lines_through_box": 1, "close_parallels": 1}
    assert H.normalize_metrics_line(old) == new and H.normalize_metrics_line(new) == new
    assert list(H.normalize_metrics_line(old)) == list(new), "the key order stays"
    assert H.normalize_metrics_line({"soort": "keten", "png": "geen_rasterizer", "niet_1d": 1}) == \
        {"kind": "chain", "png": "no_rasterizer", "bent_lines": 1}
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "m.log")
        _write(log, json.dumps(old) + "\n" + json.dumps(dict(new, total=0)) + "\n")
        assert H.rounds_and_curve(log, "r1", "target.json") == (2, [2, 0])
        assert [r["kind"] for r in H.metrics_log_lines(log, "r1")] == ["check-geometry"] * 2
    # the environment: both names are cleared for the harness's own calls and set for a run
    dirty = {"ARCHIMATE_METING": "a", "ARCHIMATE_METRICS_LOG": "b", "ARCHIMATE_RUN": "c", "PATH": "/bin"}
    assert not {k for k in H.clean_environment(dirty) if k.startswith("ARCHIMATE_")}
    run_env = H.build_environment({"PATH": "/bin"}, "/x/m.log", "r1")
    assert run_env["ARCHIMATE_METRICS_LOG"] == run_env["ARCHIMATE_METING"] == "/x/m.log"
    # a check call, the fast path and an open data object, in both languages
    def bash(text):
        return {"nr": 0, "name": "Bash", "input": {"command": "python3 x/archimate-view.py target.json --view"},
                "text": text}
    for text in ("target.json: 4 segmenten · 0 kruisingen", "target.json: 4 segments · 0 crossings",
                 "keten target.json · 3 elementen · 2 lijnen · 400x200",
                 "chain target.json · 3 elements · 2 lines · 400x200",
                 "chain target.json · 1 element · 1 line · 400x200"):
        assert H.check_calls([bash(text)], "target.json"), text
    assert not H.check_calls([bash("chain other.json · 3 elements · 2 lines · 400x200")], "target.json")
    assert H.fast_path([bash("RESULT      exit 0 — green")])
    assert H.fast_path([bash("UITKOMST    exit 0 — groen")])
    assert not H.fast_path([bash("RESULT      exit 1 — 1 finding: fix it")])
    for verb in ("raakt enkel", "touches only"):
        line = f"      OPEN         data object 'd' {verb} c2 — candidate"
        assert H._open_nesting_registered(line, "d hangs off c2") is True
        assert H._open_nesting_registered(line, "nothing") is False
    # the closing block: either whole set of labels, not a mix
    english = ("Files:       target.json · target.svg · target.md\nMetrics:     400x200 · 2/2 straight lines\n"
               "Step 5:      viewed via rsvg-convert  →  the diagram is right\n"
               "Intentional: none\n")
    red = [bash("RESULT      exit 1 — 1 finding: fix it"), dict(bash("RESULT      exit 0 — green"), nr=1)]
    assert H.criterion_6({"final_text": english, "calls": red}) is True
    assert H.criterion_6({"final_text": english.replace("viewed via rsvg-convert", "NOT DONE"),
                          "calls": red}) is False
    assert H.criterion_6({"final_text": english.replace("Files:", "Bestanden:"), "calls": red}) is False
    assert H.criterion_6({"final_text": CLOSING, "calls": red}) is True
    short = "Files:     target.json · target.svg · target.md\nDuration:  embedded after 80 s · expected ~100 s\n"
    assert H.criterion_6({"final_text": short, "calls": [bash("RESULT      exit 0 — green")]}) is True

def test_criterion_7_embedding_legend_and_layout_comment():
    with tempfile.TemporaryDirectory() as t:
        assert _verdict(t)["7"] is True
    with tempfile.TemporaryDirectory() as t:                     # the stub is unchanged
        assert _verdict(t, md=H.TARGET_STUB)["7"] is False
    parts = {"the embedding": "![chain diagram](target.svg)", "the legend line":
             "> Legende van de stereotype-iconen (Driver, Goal, …)", "the layout comment":
             "<!-- layout: a chain from left to right -->"}
    for label, part in parts.items():
        with tempfile.TemporaryDirectory() as t:
            assert _verdict(t, md=TARGET_MD.replace(part, ""))["7"] is False, label
    with tempfile.TemporaryDirectory() as t:                     # an embedding of another diagram
        assert _verdict(t, md=TARGET_MD.replace("target.svg", "other.svg"))["7"] is False
    with tempfile.TemporaryDirectory() as t:                     # the English legend line
        english = TARGET_MD.replace("> Legende van de stereotype-iconen", "> Legend for the stereotype icons")
        assert english != TARGET_MD and _verdict(t, md=english)["7"] is True


def test_final_spec_and_final_diagram_are_searched_not_assumed():
    with tempfile.TemporaryDirectory() as t:                     # the agent chose `webshop-tech-environment`, not `target`
        stem = "webshop-tech-environment"
        ctx = make_gate(t, stem=stem, steps=steps_for(stem), md=target_md(stem))
        assert H.find_final_files(ctx["work_dir"]) == {"spec": stem + ".json", "diagram": stem + ".svg",
                                                         "reason": None, "other": []}
        assert H.evaluate(ctx) == {str(i): True for i in range(1, 8)}
    with tempfile.TemporaryDirectory() as t:                     # criterion 7 checks the embedding of that diagram
        stem = "webshop-tech-environment"
        ctx = make_gate(t, stem=stem, steps=steps_for(stem), md=target_md(stem).replace(stem + ".svg", "other.svg"))
        assert H.evaluate(ctx)["7"] is False
    with tempfile.TemporaryDirectory() as t:                     # two candidates without a metrics log: the criteria that need the spec fail
        ctx = make_gate(t)
        _write(os.path.join(ctx["work_dir"], "sketch.json"), "{}")
        final = H.find_final_files(ctx["work_dir"])
        assert final["spec"] is None and final["diagram"] is None and final["other"] == []
        assert "more than one" in final["reason"] and "target.json" in final["reason"] and "sketch.json" in final["reason"]
        ctx["metrics_log"] = None                                    # as before: no metrics log, so no evidence
        assert H.evaluate(ctx) == {"1": True, "2": False, "3": False, "4": False, "5": False, "6": True, "7": False}
    with tempfile.TemporaryDirectory() as t:                     # zero candidates (only source.json)
        ctx = make_gate(t)
        os.remove(os.path.join(ctx["work_dir"], "target.json"))
        final = H.find_final_files(ctx["work_dir"])
        assert final["spec"] is None and "no JSON spec" in final["reason"]
        assert H.evaluate(ctx) == {"1": True, "2": False, "3": False, "4": False, "5": False, "6": True, "7": False}
    with tempfile.TemporaryDirectory() as t:                     # no diagram with the base name: target.md refers to the one SVG
        stem = "webshop"
        ctx = make_gate(t, stem=stem, steps=steps_for(stem), md=target_md(stem).replace(stem + ".svg", "map.svg"))
        os.rename(os.path.join(ctx["work_dir"], stem + ".svg"), os.path.join(ctx["work_dir"], "map.svg"))
        assert H.find_final_files(ctx["work_dir"]) == {"spec": stem + ".json", "diagram": "map.svg", "reason": None,
                                                         "other": []}
        assert H.evaluate(ctx)["3"] is True and H.evaluate(ctx)["7"] is True
        # two references (or none): no unambiguous diagram, criteria 3 and 7 fail, the rest do not
        _write(os.path.join(ctx["work_dir"], "other.svg"), "<svg/>")
        _write(os.path.join(ctx["work_dir"], "target.md"), target_md(stem).replace(stem + ".svg", "map.svg")
                 + "\n![one more](other.svg)\n")
        final = H.find_final_files(ctx["work_dir"])
        assert final["spec"] == stem + ".json" and final["diagram"] is None and "exactly one" in final["reason"]
        verdict = H.evaluate(ctx)
        assert verdict["3"] is False and verdict["7"] is False and verdict["2"] is True
    # criterion 4: the PNG may be outside the work directory, e.g. under /tmp
    with tempfile.TemporaryDirectory() as t:
        steps = GOOD_STREAM[:-1] + (("Read", {"file_path": "/tmp/webshop-tech-environment.png"}, ""),)
        assert _verdict(t, steps=steps)["4"] is True
    # source.json is the input and never a candidate; a subdirectory named .json does not count, an uppercase .JSON file does
    with tempfile.TemporaryDirectory() as t:
        _write(os.path.join(t, "source.json"), "{}")
        os.makedirs(os.path.join(t, "sub.json"))                  # a directory, not a file
        assert H.find_final_files(t)["spec"] is None
        _write(os.path.join(t, "Model.JSON"), "{}")
        assert H.find_final_files(t)["spec"] == "Model.JSON"


def test_a_run_with_its_own_spec_name_and_an_ambiguous_workdir():
    with tempfile.TemporaryDirectory() as t:
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        turns = _golden_turns()
        turns[1]["copy"] = {"chain.json": EXAMPLE, "chain.svg": svg}
        turns[1]["write"] = {"target.md": target_md("chain")}
        turns[1]["events"] = [turns[1]["events"][0], *stream(*steps_for("chain")[1:4], STEP_LOOK),
                                ev_result(CLOSING, usd=0.5)]
        turns[1]["metrics_spec"] = "chain.json"
        u = run_fake(t, turns)
        assert u.error is None, u.error
        line = u.lines[0]
        assert line["final_files"] == {"spec": "chain.json", "diagram": "chain.svg", "reason": None, "other": []}
        assert line["quality_gate"] == {str(i): True for i in range(1, 8)}, line["quality_gate"]
        assert line["passed"] is True and u.code == 0
        assert line["rounds"] == 1 and line["curve"] == [0]        # the check line carries the name of the final spec
        raw = [r for r in u.stderr.getvalue().splitlines() if r.startswith("raw logs: ")][0][len("raw logs: "):]
        assert {"target.md", "chain.json", "chain.svg"} <= set(os.listdir(raw))      # the agent's final files
        assert "source.json" not in os.listdir(raw)
    with tempfile.TemporaryDirectory() as t:                     # two JSONs, neither named by the last check: the run fails (exit 1) with the reason, and it is in the line
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        turns = _golden_turns()
        turns[1]["copy"].update({"target.svg": svg, "sketch.json": EXAMPLE})
        turns[1]["metrics_spec"] = "generator-chain.json"       # the last check names neither of the two candidates
        u = run_fake(t, turns)
        assert u.error is None and u.code == 1, (u.error, u.code)
        line = u.lines[0]
        assert line["final_files"]["spec"] is None and "more than one JSON spec" in line["final_files"]["reason"]
        assert line["final_files"]["other"] == [] and "generator-chain.json" in line["final_files"]["reason"]
        assert line["passed"] is False and line["quality_gate"]["2"] is False
        assert line["quality_gate"]["1"] is True and line["quality_gate"]["6"] is True
        assert line["rounds"] == 0 and line["curve"] == []         # without a final spec there is nothing to count
        assert "more than one JSON spec" in u.stderr.getvalue() and "2 through 5 and 7" in u.stderr.getvalue()


def _write_metrics_log(ctx, *lines):
    """Replace the metrics log of a gate ctx with `(soort, spec, run)` lines; a `run` of `None`
    leaves the field out (a ref that does not know `ARCHIMATE_RUN`)."""
    out = []
    for entry_kind, spec, run in lines:
        line = {"soort": entry_kind, "spec": spec, "totaal": 0}
        if run is not None:
            line["run"] = run
        out.append(json.dumps(line) + "\n")
    _write(ctx["metrics_log"], "".join(out))


def test_with_more_than_one_json_the_last_check_in_the_metrics_log_decides():
    # `EVALUATION_VERSION` 2: an agent can leave behind a temporary file it cannot clean up (the harness
    # does not allow `mv` and `rm`). The final spec is the spec that the last `controle` line of the run
    # names, if it is a candidate.
    all_true = {str(i): True for i in range(1, 8)}
    undetermined = {"1": True, "2": False, "3": False, "4": False, "5": False, "6": True, "7": False}
    with tempfile.TemporaryDirectory() as t:                     # (a) two candidates, the last check names one
        ctx = make_gate(t)
        _write(os.path.join(ctx["work_dir"], "sketch.json"), "{}")
        final = H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")
        assert final == {"spec": "target.json", "diagram": "target.svg", "reason": None, "other": ["sketch.json"]}
        assert H.evaluate(ctx) == all_true                     # the leftover spec does not fail the run
        assert H.rounds_and_curve(ctx["metrics_log"], "r1", final["spec"]) == (1, [0])
    with tempfile.TemporaryDirectory() as t:                     # the candidate that sorts first is not automatically the final spec
        ctx = make_gate(t)
        _write(os.path.join(ctx["work_dir"], "source.json.spec.json"), "{}")
        assert "source.json.spec.json" < "target.json"
        final = H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")
        assert final["spec"] == "target.json" and final["other"] == ["source.json.spec.json"], final
        assert H.evaluate(ctx) == all_true
        # another kind of line (here `genereer`) that names the leftover spec is not a check
        _write_metrics_log(ctx, ("controle", "target.json", "r1"), ("genereer", "source.json.spec.json", "r1"))
        assert H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")["spec"] == "target.json"
    with tempfile.TemporaryDirectory() as t:                     # without a `run` field (as tag 0.8.0 writes): the line belongs to the run
        ctx = make_gate(t, with_run=False)
        _write(os.path.join(ctx["work_dir"], "sketch.json"), "{}")
        final = H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")
        assert final["spec"] == "target.json" and final["other"] == ["sketch.json"]
        assert H.evaluate(ctx) == all_true
    with tempfile.TemporaryDirectory() as t:                     # (e) an earlier check names A, the last one B: B
        ctx = make_gate(t)
        _write(os.path.join(ctx["work_dir"], "sketch.json"), "{}")
        shutil.copyfile(os.path.join(ctx["work_dir"], "target.svg"), os.path.join(ctx["work_dir"], "sketch.svg"))
        _write_metrics_log(ctx, ("controle", "target.json", "r1"), ("controle", "sketch.json", "r1"))
        final = H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")
        assert final == {"spec": "sketch.json", "diagram": "sketch.svg", "reason": None, "other": ["target.json"]}
        _write_metrics_log(ctx, ("controle", "sketch.json", "r1"), ("controle", "target.json", "r1"))
        assert H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")["spec"] == "target.json"
        # a check on another spec in between (the doctor check) does not change what the last one names
        _write_metrics_log(ctx, ("controle", "generator-chain.json", "r1"), ("controle", "sketch.json", "r1"))
        assert H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")["spec"] == "sketch.json"
    with tempfile.TemporaryDirectory() as t:                     # the diagram next to the chosen spec is missing: the usual fallback via target.md
        ctx = make_gate(t)
        _write(os.path.join(ctx["work_dir"], "sketch.json"), "{}")
        _write_metrics_log(ctx, ("controle", "sketch.json", "r1"))
        final = H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")
        assert final == {"spec": "sketch.json", "diagram": "target.svg", "reason": None, "other": ["target.json"]}
        os.rename(os.path.join(ctx["work_dir"], "target.svg"), os.path.join(ctx["work_dir"], "gone.svg"))
        final = H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")
        assert final["spec"] == "sketch.json" and final["diagram"] is None and "exactly one" in final["reason"]
        assert final["other"] == ["target.json"]                  # the spec is determined, only the diagram is not

    with tempfile.TemporaryDirectory() as t:                     # (b) the last check names no candidate: undetermined
        ctx = make_gate(t)
        _write(os.path.join(ctx["work_dir"], "sketch.json"), "{}")
        _write_metrics_log(ctx, ("controle", "target.json", "r1"), ("controle", "generator-chain.json", "r1"))
        final = H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")
        assert final["spec"] is None and final["diagram"] is None and final["other"] == []
        assert final["reason"].startswith("more than one JSON spec in the work directory besides source.json: sketch.json, target.json")
        assert "the last check in the metrics log names generator-chain.json, none of those files" in final["reason"]
        assert H.evaluate(ctx) == undetermined
        for spec_name in ("Target.json", "target.json.bak", "sub/target.json", ""):   # exactly equal, no looser comparison
            _write_metrics_log(ctx, ("controle", spec_name, "r1"))
            assert H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")["spec"] is None, spec_name
        _write_metrics_log(ctx, ("controle", None, "r1"))          # a check without a spec name
        final = H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")
        assert final["spec"] is None and "names no spec" in final["reason"]
    with tempfile.TemporaryDirectory() as t:                     # (c) a check line from another `run` does not count
        ctx = make_gate(t)
        _write(os.path.join(ctx["work_dir"], "sketch.json"), "{}")
        _write_metrics_log(ctx, ("controle", "target.json", "r2"))   # only a foreign run: no check of this run
        final = H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")
        assert final["spec"] is None and "no check of this run" in final["reason"] and final["other"] == []
        assert H.evaluate(ctx) == undetermined
        # a later line from a foreign run is not "the last": the one from this run decides
        _write_metrics_log(ctx, ("controle", "target.json", "r1"), ("controle", "sketch.json", "r2"))
        assert H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")["spec"] == "target.json"
        assert H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r2")["spec"] == "sketch.json"
    with tempfile.TemporaryDirectory() as t:                     # (d) no metrics log: undetermined as before, the reason unchanged
        ctx = make_gate(t)
        _write(os.path.join(ctx["work_dir"], "sketch.json"), "{}")
        older = "more than one JSON spec in the work directory besides source.json: sketch.json, target.json"
        for lookup_args in ((), (None, None), (None, "r1")):
            final = H.find_final_files(ctx["work_dir"], *lookup_args)
            assert final == {"spec": None, "diagram": None, "reason": older, "other": []}, final
        final = H.find_final_files(ctx["work_dir"], os.path.join(t, "missing.log"), "r1")   # a missing or empty metrics log
        assert final["spec"] is None and final["reason"].startswith(older) and "no check of this run" in final["reason"]
        _write(ctx["metrics_log"], "")
        assert H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")["spec"] is None
        _write(ctx["metrics_log"], "not json\n" + json.dumps({"soort": "controle", "spec": "sketch.json", "run": "r1"}) + "\n")
        assert H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")["spec"] == "sketch.json"   # a broken line is skipped
    with tempfile.TemporaryDirectory() as t:                     # one candidate: the metrics log plays no part, `other` is empty
        ctx = make_gate(t)
        _write_metrics_log(ctx, ("controle", "generator-chain.json", "r1"))
        assert H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1") == {
            "spec": "target.json", "diagram": "target.svg", "reason": None, "other": []}
    with tempfile.TemporaryDirectory() as t:                     # zero candidates: unchanged, even with a metrics log
        ctx = make_gate(t)
        os.remove(os.path.join(ctx["work_dir"], "target.json"))
        final = H.find_final_files(ctx["work_dir"], ctx["metrics_log"], "r1")
        assert final["spec"] is None and "no JSON spec" in final["reason"] and final["other"] == []


def test_a_run_with_a_leftover_second_json_passes_if_the_last_check_names_the_final_spec():
    # a leftover `source.json.spec.json` next to the real spec, which the agent may not be able to clean
    # up. The run log names it in `final_files.other`; the run does not fail on it.
    for without_run in (False, True):                             # a ref that writes `ARCHIMATE_RUN`, and one that does not
        with tempfile.TemporaryDirectory() as t:
            svg = os.path.join(t, "fresh.svg")
            assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
            turns = _golden_turns()
            turns[1]["copy"].update({"target.svg": svg, "source.json.spec.json": EXAMPLE})
            turns[1]["metrics_without_run"] = without_run
            u = run_fake(t, turns)
            assert u.error is None, u.error
            line = u.lines[0]
            assert line["final_files"] == {"spec": "target.json", "diagram": "target.svg", "reason": None,
                                              "other": ["source.json.spec.json"]}, line["final_files"]
            assert line["quality_gate"] == {str(i): True for i in range(1, 8)}, line["quality_gate"]
            assert line["passed"] is True and u.code == 0, (line["passed"], u.code)
            assert line["rounds"] == 1 and line["curve"] == [0]
            assert "more than one JSON spec" not in u.stderr.getvalue()
            raw = [r for r in u.stderr.getvalue().splitlines() if r.startswith("raw logs: ")][0][len("raw logs: "):]
            assert {"target.json", "source.json.spec.json"} <= set(os.listdir(raw))   # the leftover file can still be judged too


def _golden_turns(closing=CLOSING):
    """Two turns that pass the gate: the final spec and the diagram are put in place by the
    fake claude, the metrics log gets one check line."""
    second_turn = {"events": [ev_init(plugins=[{"name": "archimate-kit", "path": "<REALPLUGINDIR>", "source": "x"}]),
                       *stream(STEP_WRITE, STEP_CHECK, STEP_DIAGRAM, STEP_LOOK),
                       ev_result(closing, usd=0.5)],
            "copy": {"target.json": EXAMPLE, "target.svg": "<TARGET_SVG>"},
            "write": {"target.md": TARGET_MD}, "metrics_checks": [0]}
    return [turn_1(), second_turn]


def test_a_run_with_a_ref_without_run_field_in_the_metrics_log_still_counts_rounds_and_curve():
    # tag 0.8.0 does not know `ARCHIMATE_RUN`: the fake claude writes its check lines without `run`.
    # Because of that the harness counted 0 rounds with an empty curve and partly for that reason failed criterion 5.
    with tempfile.TemporaryDirectory() as t:
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        turns = _golden_turns()
        turns[1]["copy"]["target.svg"] = svg
        turns[1]["metrics_checks"] = [14, 0]
        turns[1]["metrics_without_run"] = True
        turns[1]["events"] = [turns[1]["events"][0], *stream(STEP_WRITE, STEP_CHECK, STEP_CHECK,
                                                                  STEP_DIAGRAM, STEP_LOOK),
                                turns[1]["events"][-1]]
        u = run_fake(t, turns)
        assert u.error is None, u.error
        line = u.lines[0]
        assert line["rounds"] == 2 and line["curve"] == [14, 0], (line["rounds"], line["curve"])
        assert line["quality_gate"]["5"] is True and line["passed"] is True and u.code == 0
        with open(u.seen(2)["metrics_log"]) as f:                  # the metrics log indeed carried no `run`
            lines = [json.loads(r) for r in f.read().splitlines() if r]
        assert len(lines) == 2 and all("run" not in r for r in lines), lines


def test_outcome_of_a_run_failed_is_exit_1_all_true_is_exit_0():
    with tempfile.TemporaryDirectory() as t:
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        turns = _golden_turns()
        turns[1]["copy"]["target.svg"] = svg
        u = run_fake(t, turns)
        assert u.error is None, u.error
        line = u.lines[0]
        assert line["quality_gate"] == {str(i): True for i in range(1, 8)}, line["quality_gate"]
        assert line["passed"] is True and u.code == 0
        assert line["rounds"] == 1 and line["curve"] == [0]
    with tempfile.TemporaryDirectory() as t:                     # a result criterion false (7: the target document stayed the stub): failed
        svg = os.path.join(t, "fresh.svg")
        H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)
        turns = _golden_turns()
        turns[1]["copy"]["target.svg"] = svg
        turns[1]["write"] = {}
        u = run_fake(t, turns)
        line = u.lines[0]
        assert line["quality_gate"]["7"] is False and line["passed"] is False and u.code == 1
        assert [k for k, v in line["quality_gate"].items() if not v] == ["7"]


def test_only_the_result_decides_whether_a_run_passes():
    # `EVALUATION_VERSION` 3: passed = criteria 1, 2, 3 and 7 true, not aborted and no `allowlist` denial;
    # criteria 4, 5 and 6 are diagnostics
    assert H.RESULT_CRITERIA == ("1", "2", "3", "7") and H.PROCESS_CRITERIA == ("4", "5", "6")
    assert sorted(H.RESULT_CRITERIA + H.PROCESS_CRITERIA) == [c for c, _ in H.CRITERIA]
    total = {"permission_denials": {"allowlist": {"count": 0, "tools": []}, "unresolvable": {"count": 3, "tools": ["Bash"]}}}
    all_criteria = {str(i): True for i in range(1, 8)}
    assert H.run_passed(all_criteria, None, total) is True         # unresolvable denials do not count
    for false_criteria in ("4", "5", "6", "45", "46", "56", "456"):    # any combination of process criteria: still passed
        assert H.run_passed({**all_criteria, **{c: False for c in false_criteria}}, None, total) is True, false_criteria
    for c in ("1", "2", "3", "7"):                             # every result criterion fails the run
        assert H.run_passed({**all_criteria, c: False}, None, total) is False, c
        assert H.run_passed({**{k: False for k in all_criteria}, **{k: True for k in "1237" if k != c}}, None, total) is False
    assert H.run_passed({k: v for k, v in all_criteria.items() if k != "7"}, None, total) is False   # a missing criterion is not true
    assert H.run_passed({k: v for k, v in all_criteria.items() if k != "5"}, None, total) is True    # ... except for the process
    for aborted in ("budget", "timeout", "gate_not_held", "no_session_id"):
        assert H.run_passed(all_criteria, aborted, total) is False, aborted
    allowlist = {"permission_denials": {"allowlist": {"count": 1, "tools": ["Bash"]}, "unresolvable": {"count": 0, "tools": []}}}
    assert H.run_passed(all_criteria, None, allowlist) is False
    assert H.run_passed(all_criteria, None, {}) is False and H.run_passed(all_criteria, None, None) is False   # a broken shape fails closed
    assert H.config_hash("sonnet", "low") == "b001bb2379ac" and H.HARNESS_VERSION == "7"   # the judgment does not touch the config


def _golden_outcome(t, modify=None, closing=CLOSING, spec=EXAMPLE):
    """Run the golden run (all seven criteria true) with one deviation: `modify(turns)` adjusts
    the two turns. Return the Outcome. `spec` is the final spec, `target.svg` a fresh render of it."""
    svg = os.path.join(t, "fresh.svg")
    assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [spec, svg], t)[0] == 0
    turns = _golden_turns(closing)
    turns[1]["copy"] = {"target.json": spec, "target.svg": svg}
    if modify:
        modify(turns)
    u = run_fake(t, turns)
    assert u.error is None, u.error
    return u


def _turn_2_steps(*steps):
    """A `modify` for `_golden_outcome`: turn 2 shows these tool calls instead of the usual ones."""
    def modify(turns):
        turns[1]["events"] = [turns[1]["events"][0], *stream(*steps), turns[1]["events"][-1]]
    return modify


STEP_EDIT = ("Edit", {"file_path": "target.json", "old_string": "a", "new_string": "b"}, "")


def test_a_run_with_a_process_criterion_false_passes_and_with_a_result_criterion_false_fails():
    without_deliberate = "".join(r + "\n" for r in CLOSING.splitlines() if not r.startswith("Bewust:"))
    without_skill = lambda turns: turns[0]["events"].pop(1)          # the `Skill` call of turn 1
    write_svg = _turn_2_steps(STEP_WRITE, STEP_CHECK, STEP_DIAGRAM, STEP_LOOK,
                                   ("Write", {"file_path": "target.svg", "content": "<svg/>"}, ""))
    without_target_md = lambda turns: turns[1].update(write={})
    # (name, change, closing block, spec, the false criteria, passed)
    cases = [
        ("4: the diagram not viewed", _turn_2_steps(STEP_WRITE, STEP_CHECK, STEP_DIAGRAM), CLOSING, EXAMPLE, "4", True),
        ("5: a change after the check", _turn_2_steps(STEP_WRITE, STEP_CHECK, STEP_DIAGRAM, STEP_EDIT, STEP_LOOK),
         CLOSING, EXAMPLE, "5", True),
        ("6: no `Bewust:`", None, without_deliberate, EXAMPLE, "6", True),
        ("4, 5 and 6 together", _turn_2_steps(STEP_WRITE, STEP_CHECK, STEP_DIAGRAM, STEP_EDIT), without_deliberate, EXAMPLE, "456", True),
        ("1: the skill never invoked", without_skill, CLOSING, EXAMPLE, "1", False),
        ("2: an open nesting case without a record", None, CLOSING, "OPEN", "2", False),
        ("3: a `Write` on the diagram", write_svg, CLOSING, EXAMPLE, "3", False),
        ("7: the target document is still the stub", without_target_md, CLOSING, EXAMPLE, "7", False),
        ("4 false and 7 false", lambda turns: (_turn_2_steps(STEP_WRITE, STEP_CHECK, STEP_DIAGRAM)(turns),
                                                  without_target_md(turns)), CLOSING, EXAMPLE, "47", False),
    ]
    for label, modify, closing, spec, false_criteria, passed in cases:
        with tempfile.TemporaryDirectory() as t:
            if spec == "OPEN":
                spec = os.path.join(t, "open.json")
                _write(spec, json.dumps(dict(OPEN_SPEC, _layout="")))
            u = _golden_outcome(t, modify, closing, spec)
            line = u.lines[0]
            # the gate computes all seven: even for a run that passes, the diagnostics are in the line
            assert line["quality_gate"] == {str(i): str(i) not in false_criteria for i in range(1, 8)}, (label, line["quality_gate"])
            assert line["passed"] is passed, label
            assert u.code == (0 if passed else 1), (label, u.code)
            assert line["aborted"] is None and line["evaluation"] == "6"
            assert f"{line['run']}: {'passed' if passed else 'FAILED'}" in u.out.getvalue(), label


def test_an_allowlist_denial_fails_a_run_even_if_all_criteria_are_true():
    with tempfile.TemporaryDirectory() as t:
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        pilot = run_fake(t, _golden_with_denials(svg, [], []))
        assert pilot.code == 0 and pilot.lines[0]["passed"] is True
        log = open(pilot.runlog).read()
    with tempfile.TemporaryDirectory() as t:                     # a pattern denial (allowlist): failed, the gate itself is fully true
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        u = run_fake(t, _golden_with_denials(svg, [], [("Bash", REASON_PART)]), pilot=False, earlier_runlog=log)
        line = u.lines[-1]
        assert line["quality_gate"] == {str(i): True for i in range(1, 8)}
        assert line["total"]["permission_denials"]["allowlist"]["count"] == 1
        assert line["passed"] is False and u.code == 1
    with tempfile.TemporaryDirectory() as t:                     # an unresolvable denial: passed
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        u = run_fake(t, _golden_with_denials(svg, [], [("Bash", REASON_PARSER)]), pilot=False, earlier_runlog=log)
        assert u.lines[-1]["passed"] is True and u.code == 0


# ── Group 7 — run log, summary, pilot and exit codes ──────────────────────
LINE_KEYS = ["run", "time", "ref", "commit", "spec", "spec_sha", "stripped", "model", "model_id", "effort",
                 "claude", "harness", "evaluation", "config", "prompts", "pilot", "aborted", "builtin",
                 "builtin_changed",
                 "turns", "total",
                 "rounds", "curve", "final_files", "quality_gate", "passed"]


def _strings(x, out=None):
    """All strings in a JSON structure, keys and values."""
    out = [] if out is None else out
    if isinstance(x, str):
        out.append(x)
    elif isinstance(x, list):
        for i in x:
            _strings(i, out)
    elif isinstance(x, dict):
        for k, v in x.items():
            _strings(k, out)
            _strings(v, out)
    return out


def test_runlog_line_keys_and_only_relative_paths():
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), turn_2()])
        assert u.error is None and len(u.lines) == 1
        line = u.lines[0]
        assert list(line) == LINE_KEYS, list(line)
        assert line["spec"] == "bench-floor" and line["ref"] == "v1"
        assert line["model"] == "sonnet" and line["model_id"] == "claude-test-model-1"
        assert line["harness"] == H.HARNESS_VERSION and line["pilot"] is True
        assert len(line["spec_sha"]) == 12 and line["config"] == H.config_hash("sonnet", "low")
        # the stripped fields (names only), and `spec_sha` over the stripped `source.json`
        assert line["stripped"] == ["_provenance", "_bare", "_profile"]
        bench = os.path.join(shared_minirepo(), "benchmarks", "bench-floor.json")
        source, _ = H.read_source(bench)
        stripped = (json.dumps(source, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        assert line["spec_sha"] == hashlib.sha256(stripped).hexdigest()[:12]
        with open(bench, "rb") as f:
            assert line["spec_sha"] != hashlib.sha256(f.read()).hexdigest()[:12]
        # the run runs on the working tree (new layout): the prompt names the skill archimate-kit:view
        assert line["prompts"] == H.prompts_hash(skill=H.NEW_SKILL) and line["time"].endswith("Z")
        forbidden = [u.tmp, os.path.realpath(u.tmp), tempfile.gettempdir(), REPO]
        for s in _strings(line):
            assert not s.startswith(("/", "~")), f"a path in the run log: {s!r}"
            assert not any(v in s for v in forbidden), f"a temp directory in the run log: {s!r}"
        # the raw logs are outside the repo, stderr reports where, and the work and plugin directories are gone
        message = [r for r in u.stderr.getvalue().splitlines() if r.startswith("raw logs: ")]
        assert len(message) == 1
        raw = message[0][len("raw logs: "):]
        assert os.path.isdir(raw) and not os.path.realpath(raw).startswith(REPO + os.sep)
        assert {"turn1.jsonl", "turn2.jsonl", "turn1.stderr", "turn2.stderr", "target.md"} <= set(os.listdir(raw))
        assert os.listdir(u.tmp) == [os.path.basename(raw)]
    # a value with a path is removed from the line, even if a model were to name one
    line, n_cleaned = H.scrub_record({"a": "/abs/path", "b": ["~/x", "relative/path"], "c": {"d": "in /tmp/work/x"}},
                                   ["/tmp/work"])
    assert n_cleaned == 3 and line["b"] == ["<path removed>", "relative/path"]
    # a run that stops on an assert leaves no line behind
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(source="apiKeyHelper"), turn_2()])
        assert u.code == 2 and u.lines == []


def test_config_and_prompts_follow_changes_and_budget_does_not_affect_the_config():
    baseline = H.config_hash("sonnet", "low")
    assert H.config_hash("sonnet", "high") != baseline and H.config_hash("opus", "low") != baseline
    assert H.config_hash("sonnet", "low") == baseline
    # a flag, a tool list or the harness version: a different config, the same prompts
    prompts = H.prompts_hash()
    for attr_name, new_value in (("SETTING_SOURCES", "project"), ("SETTINGS", '{"enabledPlugins":{}}'),
                        ("TOOLS", "Skill,Read"),
                        ("ALLOWLIST", H.ALLOWLIST + ("Bash(rm *)",)),
                        ("DISALLOWED", H.DISALLOWED + ("Task",)), ("HARNESS_VERSION", "999")):
        old_value = getattr(H, attr_name)
        setattr(H, attr_name, new_value)
        try:
            assert H.config_hash("sonnet", "low") != baseline, attr_name
            assert H.prompts_hash() == prompts
        finally:
            setattr(H, attr_name, old_value)
    # two real runs that differ only in budget cap, timeout, ref: the same config and prompts
    with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
        a = run_fake(t1, [turn_1(), turn_2()], ref="v1", extra_args=("--max-usd", "6"))
        b = run_fake(t2, [turn_1(), turn_2()], ref="HEAD", extra_args=("--max-usd", "5", "--timeout", "20"))
        assert a.lines[0]["config"] == b.lines[0]["config"]
        assert a.lines[0]["prompts"] == b.lines[0]["prompts"]
        assert a.lines[0]["ref"] != b.lines[0]["ref"]
    # a different effort or model in a real run: a different config
    with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
        a = run_fake(t1, [turn_1(), turn_2()], extra_args=("--effort", "low"))
        b = run_fake(t2, [turn_1(), turn_2()], extra_args=("--effort", "high"))
        assert a.lines[0]["config"] != b.lines[0]["config"]
        assert a.lines[0]["prompts"] == b.lines[0]["prompts"]
        assert b.seen(1)["argv"][b.seen(1)["argv"].index("--effort") + 1] == "high"


def test_the_runlog_line_carries_the_evaluation_version_and_the_config_does_not_depend_on_it():
    baseline = H.config_hash("sonnet", "low")
    argv = H.claude_argv("", H.PH_PLUGINDIR, "sonnet", "low", 1)
    with tempfile.TemporaryDirectory() as t:
        line = run_fake(t, [turn_1(), turn_2()]).lines[0]
        assert line["evaluation"] == H.EVALUATION_VERSION == "6"
        keys = list(line)
        assert keys.index("evaluation") == keys.index("harness") + 1       # right after the harness version
        assert line["harness"] == H.HARNESS_VERSION and line["config"] == baseline
    # a different evaluation version: the field follows, but the `config`, the argv and the pilot do not
    old = H.EVALUATION_VERSION
    H.EVALUATION_VERSION = "999"
    try:
        assert H.config_hash("sonnet", "low") == baseline
        assert H.claude_argv("", H.PH_PLUGINDIR, "sonnet", "low", 1) == argv
        with tempfile.TemporaryDirectory() as t:
            u = run_fake(t, [turn_1(), turn_2()])
            assert u.lines[0]["evaluation"] == "999" and u.lines[0]["config"] == baseline
            assert H.passed_pilot(u.runlog, baseline), "a pilot under another evaluation version counts for the config"
    finally:
        H.EVALUATION_VERSION = old
    assert H.config_hash("sonnet", "low") == baseline


def test_run_ids_continue_even_within_one_call():
    with tempfile.TemporaryDirectory() as t:
        first_run = run_fake(t, [turn_1(), turn_2()])
        assert first_run.lines[0]["run"].endswith("-bench-floor-1")
        # a second, separate call on the same run log keeps counting
        second_run = run_fake(t, [turn_1(), turn_2()], earlier_runlog=open(first_run.runlog).read())
        assert [r["run"][-1] for r in second_run.lines] == ["1", "2"]
    with tempfile.TemporaryDirectory() as t:                     # the repetitions of one call
        u = run_fake(t, [turn_1(), turn_2()], extra_args=("--repeats", "3"))
        ids = [r["run"] for r in u.lines]
        assert len(ids) == 3 and len(set(ids)) == 3 and [i[-1] for i in ids] == ["1", "2", "3"]
        # each run wrote its own metrics log run id
        assert u.seen(1)["run"] == ids[-1]
    prefix = "20260101-v1-bench-floor-"
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "r.jsonl")
        _write(log, json.dumps({"run": prefix + "1"}) + "\n" + json.dumps({"run": prefix + "7"}) + "\n"
                 + json.dumps({"run": "other-run-1"}) + "\n")
        now = H.datetime.datetime(2026, 1, 1, tzinfo=H.datetime.timezone.utc)
        assert H.determine_run_id(log, "v1", "bench-floor", now) == prefix + "8"
        assert H.determine_run_id(os.path.join(t, "missing"), "origin/main", "x", now) \
            == "20260101-origin-main-x-1"


def run_line(run="r", ref="v1", spec="bench-floor", model="sonnet", config="c1", passed=True,
             pilot=False, denials=0, usd=1.0, output=10, rounds=2, reference_bytes=1000,
             unresolvable=0, duration_ms=60000, num_turns=20, bash=(5, 2, 1), image_reads=2,
             builtin=(), evaluation="1", **extra):
    """A synthetic run log record for the summary; `denials` are the denials of class
    allowlist, `unresolvable` those of class unresolvable; `bash` are the counts for
    skillscript, rasterizer and other; `builtin` the built-in plugins of claude and
    `evaluation` the evaluation version."""
    return {"run": run, "ref": ref, "spec": spec, "model": model, "config": config, "pilot": pilot,
            "evaluation": evaluation, "passed": passed, "rounds": rounds, "builtin": list(builtin),
            "total": {"usd": usd, "output": output, "cache_read": 100, "cache_creation": 50, "input": 5,
                       "approvals": 3, "duration_ms": duration_ms, "num_turns": num_turns,
                       "image_reads": image_reads,
                       "bash": {"skillscript": {"count": bash[0], "bytes": 100},
                                "rasterizer": {"count": bash[1], "bytes": 10},
                                "other": {"count": bash[2], "bytes": 1}},
                       "reads": {"plugin/skills/archimate-svg/references/procedure.md":
                                 {"count": 1, "bytes": reference_bytes},
                                 "workdir/target.md": {"count": 1, "bytes": 99999}},
                       "permission_denials": _classes(allowlist=(denials, ["Bash"] if denials else []),
                                                      unresolvable=(unresolvable, ["Bash"] if unresolvable else []))},
            **extra}


def _summary(t, lines, raw=None):
    runs_file = os.path.join(t, "runs.jsonl")
    _write(runs_file, raw if raw is not None else "".join(json.dumps(r) + "\n" for r in lines))
    return _harness("summary", "--file", runs_file)


def test_summary_without_a_run_log():
    # a fresh clone has no run log yet: the default log gives a note and exit 0, a named one exit 2
    saved, err = H.RUNLOG, io.StringIO()
    try:
        with tempfile.TemporaryDirectory() as t:
            H.RUNLOG = os.path.join(t, "harness-runs.jsonl")
            args = H.build_parser().parse_args(["summary"])
            stderr, sys.stderr = sys.stderr, err
            try:
                assert H.cmd_summary(args) == 0
            finally:
                sys.stderr = stderr
            assert "harness: no runs yet: " in err.getvalue() and "run --execute starts it" in err.getvalue()
    finally:
        H.RUNLOG = saved
    with tempfile.TemporaryDirectory() as t:
        out = _harness("summary", "--file", os.path.join(t, "missing.jsonl"))
        assert out.returncode == 2 and "run log not found" in out.stderr, out.stderr


def test_summary_median_and_spread():
    with tempfile.TemporaryDirectory() as t:
        out = _summary(t, [run_line(usd=1.0), run_line(usd=2.0), run_line(usd=4.0)])
        assert out.returncode == 0, out.stderr
        rows = [r for r in out.stdout.splitlines() if r.startswith("| v1 ")]
        assert len(rows) == 1
        cells = [c.strip() for c in rows[0].strip("|").split("|")]
        assert cells[:8] == ["v1", "bench-floor", "sonnet", "c1", "1", "none", "3", "0"]
        assert cells[8] == "2.00 (1.00–4.00)"
        header = [c.strip() for c in out.stdout.splitlines()[0].strip("|").split("|")]
        assert cells[header.index("reference-bytes")] == "1000 (1000–1000)", "only plugin/…/references/ counts"
        # the header carries all metrics, the existing ones in the same order and the new ones after them
        assert all(m in out.stdout for m in H.METRICS)
        assert header[:17] == ["ref", "spec", "model", "config", "evaluation", "builtin", "n", "failed", "usd",
                            "output", "cache_read", "cache_creation", "input", "rounds", "approvals",
                            "unresolvable", "reference-bytes"]
        assert header[17:] == ["wall-clock-s", "turns", "bash-skillscript", "bash-rasterizer", "bash-other",
                            "image-reads", "passed-%"]


def test_summary_leaves_failed_and_pilot_runs_out_of_n():
    with tempfile.TemporaryDirectory() as t:
        lines = [run_line(usd=1.0), run_line(usd=2.0), run_line(usd=4.0),
                  run_line(passed=False, usd=9.0), run_line(pilot=True, usd=7.0),
                  run_line(denials=1, passed=False), run_line(config="c2", usd=3.0)]
        out = _summary(t, lines)
        rows = {r.split("|")[4].strip(): [c.strip() for c in r.strip("|").split("|")]
                 for r in out.stdout.splitlines() if r.startswith("| v1 ")}
        assert rows["c1"][6:9] == ["3", "1", "2.00 (1.00–4.00)"]       # n 3, failed 1, the pilot does not count
        assert rows["c2"][6:8] == ["1", "0"]                           # another config is a group of its own
        # a group without a passed run shows n 0 and no median
        out = _summary(t, [run_line(passed=False)])
        assert "| 0 | 1 | – |" in out.stdout


def test_summary_shows_the_unresolvable_column_and_leaves_only_allowlist_denials_out_of_n():
    with tempfile.TemporaryDirectory() as t:
        lines = [run_line(usd=1.0), run_line(usd=2.0, unresolvable=1), run_line(usd=4.0, unresolvable=3),
                  run_line(denials=1, unresolvable=2, passed=False, usd=9.0)]
        out = _summary(t, lines)
        assert out.returncode == 0, out.stderr
        header = [c.strip() for c in out.stdout.splitlines()[0].strip("|").split("|")]
        assert "unresolvable" in header and header.index("unresolvable") == header.index("approvals") + 1
        row = [c.strip() for c in [r for r in out.stdout.splitlines() if r.startswith("| v1 ")][0]
               .strip("|").split("|")]
        assert row[:8] == ["v1", "bench-floor", "sonnet", "c1", "1", "none", "3", "0"], row   # the run with an allowlist denial does not count
        assert row[header.index("unresolvable")] == "1 (0–3)", row
        assert row[header.index("usd")] == "2.00 (1.00–4.00)"
        assert "unresolvable" in H.METRICS
        # a line without the shape (or without a total) counts 0 in the column
        assert H.denial_count(None, "unresolvable", 0) == 0
        assert H.denial_count({"permission_denials": {"count": 2}}, "allowlist", 1) == 1


def _cells(out):
    """The header and the rows of the summary as dicts per column."""
    lines = [r for r in out.stdout.splitlines() if r.startswith("|")]
    header = [c.strip() for c in lines[0].strip("|").split("|")]
    return [dict(zip(header, [c.strip() for c in r.strip("|").split("|")])) for r in lines[2:]]


def test_summary_shows_wall_clock_turns_bash_image_reads_and_pass_rate():
    with tempfile.TemporaryDirectory() as t:
        lines = [run_line(duration_ms=60000, num_turns=20, bash=(5, 2, 1), image_reads=2),
                  run_line(duration_ms=189400, num_turns=41, bash=(9, 4, 3), image_reads=4),
                  run_line(duration_ms=90000, num_turns=30, bash=(7, 3, 2), image_reads=3),
                  run_line(passed=False, duration_ms=999000, num_turns=99, bash=(99, 99, 99), image_reads=99),
                  run_line(pilot=True), run_line(denials=1, passed=False)]
        out = _summary(t, lines)
        assert out.returncode == 0, out.stderr
        (row,) = _cells(out)
        assert row["n"] == "3" and row["failed"] == "1"
        # median (min–max) over the passed runs: the failed run does not count
        assert row["wall-clock-s"] == "90.0 (60.0–189.4)"          # duration_ms in seconds, one decimal
        assert row["turns"] == "30 (20–41)"
        assert row["bash-skillscript"] == "7 (5–9)" and row["bash-rasterizer"] == "3 (2–4)"
        assert row["bash-other"] == "2 (1–3)" and row["image-reads"] == "3 (2–4)"
        # pass rate: passed / (passed + failed) after excluding pilots and allowlist runs
        assert row["passed-%"] == "75%"
        # a group without a passed run: zero percent, no median
        (row,) = _cells(_summary(t, [run_line(passed=False), run_line(passed=False)]))
        assert row["passed-%"] == "0%" and row["wall-clock-s"] == "–"
        (row,) = _cells(_summary(t, [run_line()]))
        assert row["passed-%"] == "100%"
        # a line without the new fields (an older line) counts 0 instead of breaking
        old = run_line()
        for field in ("duration_ms", "num_turns", "image_reads", "bash"):
            del old["total"][field]
        (row,) = _cells(_summary(t, [old]))
        assert row["wall-clock-s"] == "0.0 (0.0–0.0)" and row["turns"] == "0 (0–0)"
        assert row["bash-skillscript"] == "0 (0–0)" and row["image-reads"] == "0 (0–0)"
        assert H._metric({}, "bash-other") == 0 and H._metric({"total": None}, "wall-clock-s") == 0


def test_summary_groups_by_the_builtin_plugins_and_warns_on_different_sets():
    with tempfile.TemporaryDirectory() as t:
        # two arms (v1 and v2) with the same spec, model and config but a different set of built-in
        # plugins: separate rows, never one median, and a warning on stderr
        lines = [run_line(ref="v1", usd=1.0), run_line(ref="v1", usd=3.0),
                  run_line(ref="v2", usd=10.0, builtin=["locked-plugin"]),
                  run_line(ref="v2", usd=20.0, builtin=["locked-plugin"]),
                  run_line(ref="v2", usd=30.0, builtin=["locked-plugin"])]
        out = _summary(t, lines)
        assert out.returncode == 0, out.stderr
        rows = {(r["ref"], r["builtin"]): r for r in _cells(out)}
        assert set(rows) == {("v1", "none"), ("v2", "locked-plugin")}
        assert (rows[("v1", "none")]["n"], rows[("v1", "none")]["usd"]) == ("2", "2.00 (1.00–3.00)")
        assert (rows[("v2", "locked-plugin")]["n"], rows[("v2", "locked-plugin")]["usd"]) \
            == ("3", "20.00 (10.00–30.00)")
        warning_lines = [r for r in out.stderr.splitlines() if "warning" in r]
        assert len(warning_lines) == 1, out.stderr
        assert "[none] in v1" in warning_lines[0] and "[locked-plugin] in v2" in warning_lines[0]
        assert "bench-floor" in warning_lines[0] and "c1" in warning_lines[0]
        assert out.stdout.count("warning") == 0, "the warning does not belong in the table"
        # the same arm that switches sets between two runs also splits: one arm, two rows
        out = _summary(t, [run_line(usd=1.0), run_line(usd=2.0, builtin=["locked-plugin"])])
        assert len(_cells(out)) == 2 and "warning" in out.stderr
        # the same set (even in a different order): one row, no warning
        out = _summary(t, [run_line(ref="v1", builtin=["a", "b"]), run_line(ref="v2", builtin=["b", "a"]),
                                run_line(ref="v1", builtin=["a", "b"])])
        assert [(r["ref"], r["builtin"], r["n"]) for r in _cells(out)] == [("v1", "a, b", "2"), ("v2", "a, b", "1")]
        assert out.stderr == ""
        # another config or spec is not a comparison: a different set there gives no warning
        out = _summary(t, [run_line(config="c1"), run_line(config="c2", builtin=["locked-plugin"]),
                                run_line(spec="bench-median", builtin=["x"])])
        assert len(_cells(out)) == 3 and out.stderr == ""
        # a line without the field (from before version 6) shows `?` and counts as a set of its own
        old = run_line()
        del old["builtin"]
        (row,) = _cells(_summary(t, [old]))
        assert row["builtin"] == "?"
        out = _summary(t, [old, run_line()])
        assert [r["builtin"] for r in _cells(out)] == ["?", "none"] and "warning" in out.stderr
        # a run whose turn 1 and turn 2 saw a different set (`builtin_changed`): the union in the row,
        # a warning of its own, and a pilot or allowlist run does not count for it
        out = _summary(t, [run_line(builtin=["locked-plugin"], builtin_changed=True),
                                run_line(builtin=["locked-plugin"]),
                                run_line(builtin=["locked-plugin"], builtin_changed=True, pilot=True)])
        (row,) = _cells(out)
        assert row["builtin"] == "locked-plugin" and row["n"] == "2"
        assert out.stderr.count("warning") == 1 and "builtin_changed" in out.stderr
        # the function itself stays silent without `err`, and a column value never comes from a path
        assert H.summary_lines([run_line(), run_line(builtin=["x"])]) is not None
        assert H._builtin_text({"builtin": ["b", "a"]}) == "a, b" and H._builtin_text({"builtin": []}) == "none"
        assert H._builtin_text({}) == "?" and H._builtin_text({"builtin": "x"}) == "?"


def test_summary_splits_on_the_evaluation_version_and_shows_a_question_mark_for_a_missing_field():
    with tempfile.TemporaryDirectory() as t:
        # the same ref, spec, model and config but a different evaluation version: separate rows, never one median
        lines = [run_line(usd=1.0), run_line(usd=3.0), run_line(usd=10.0, evaluation="2"),
                  run_line(usd=20.0, evaluation="2"), run_line(usd=30.0, evaluation="2")]
        out = _summary(t, lines)
        assert out.returncode == 0 and out.stderr == "", out.stderr
        header = [c.strip() for c in out.stdout.splitlines()[0].strip("|").split("|")]
        assert header[:6] == ["ref", "spec", "model", "config", "evaluation", "builtin"]    # after `config`
        rows = {r["evaluation"]: r for r in _cells(out)}
        assert set(rows) == {"1", "2"}
        assert (rows["1"]["n"], rows["1"]["usd"]) == ("2", "2.00 (1.00–3.00)")
        assert (rows["2"]["n"], rows["2"]["usd"]) == ("3", "20.00 (10.00–30.00)")
        # a line without the field (from before the split), with `null` or an empty text: `?`, as a group of its own
        for fieldless in (None, "", False):
            old = run_line(usd=7.0)
            if fieldless is False:
                del old["evaluation"]
            else:
                old["evaluation"] = fieldless
            out = _summary(t, [run_line(usd=1.0), old])
            assert [(r["evaluation"], r["n"], r["usd"]) for r in _cells(out)] == [
                ("1", "1", "1.00 (1.00–1.00)"), ("?", "1", "7.00 (7.00–7.00)")], fieldless
        # a different set of built-in plugins across two evaluation versions is not a comparison: no warning;
        # within one evaluation version it is, and the warning names that version
        out = _summary(t, [run_line(evaluation="1"), run_line(evaluation="2", builtin=["locked-plugin"])])
        assert len(_cells(out)) == 2 and out.stderr == ""
        out = _summary(t, [run_line(evaluation="2"), run_line(evaluation="2", builtin=["locked-plugin"])])
        assert out.stderr.count("warning") == 1 and "evaluation 2" in out.stderr
        # the config is the same: the evaluation version is not part of it
        assert {r["config"] for r in _cells(_summary(t, lines))} == {"c1"}
        # the function itself
        assert H._evaluation_text({"evaluation": "1"}) == "1" and H._evaluation_text({"evaluation": 2}) == "2"
        assert H._evaluation_text({}) == "?" and H._evaluation_text({"evaluation": None}) == "?"
        assert H._evaluation_text({"evaluation": ""}) == "?"


# ── The run log in English, and the Dutch records before it ──────────────
# A record as the harness wrote it before the run log keys were renamed to English, and the same
# record under the English names. Both
# are written out by hand, so that the test does not lean on the alias table it checks.
DUTCH_RECORD = {
    "run": "20260105-main-bench-text-1", "tijd": "2026-01-05T21:00:00Z", "ref": "main", "commit": "abc",
    "spec": "bench-text", "spec_sha": "123", "gestript": [], "model": "sonnet", "model_id": "m",
    "effort": "low", "claude": "2.1.268", "harnas": "6", "evaluatie": "5", "config": "c1", "prompts": "p",
    "pilot": False, "afgebroken": "poort_niet_gehouden", "ingebouwd": ["locked-plugin"], "ingebouwd_wisselde": True,
    "beurten": [{"input": 1, "cache_creation": 2, "cache_read": 3, "output": 4, "piekcontext": 6, "usd": 0.5,
                 "duur_ms": 1000, "num_turns": 2, "usage_stream": {"input": 1, "cache_creation": 2,
                                                                   "cache_read": 3, "output": 4},
                 "tools": {"Read": 2, "Bash": 1}, "goedkeuringen": 1,
                 "reads": {"plugin/skills/view/SKILL.md": {"aantal": 1, "bytes": 10},
                           "werkmap/source.md": {"aantal": 1, "bytes": 20}, "buiten": {"aantal": 1, "bytes": 5}},
                 "image_reads": 0,
                 "bash": {"skillscript": {"aantal": 1, "bytes": 3}, "rasterizer": {"aantal": 0, "bytes": 0},
                          "overig": {"aantal": 0, "bytes": 0}},
                 "permission_denials": {"allowlist": {"aantal": 0, "tools": []},
                                        "onoplosbaar": {"aantal": 1, "tools": ["Bash"]}}}],
    "totaal": {"usd": 0.5, "duur_ms": 1000, "goedkeuringen": 1, "piekcontext": 6, "kostbasis": "cumulatief",
               "usd_gemeld": 0.5},
    "rondes": 0, "curve": [],
    "eindbestanden": {"spec": None, "plaat": None, "reden": "<pad verwijderd>", "overige": []},
    "kwaliteitspoort": {"1": False, "2": False}, "geslaagd": False,
}
ENGLISH_RECORD = {
    "run": "20260105-main-bench-text-1", "time": "2026-01-05T21:00:00Z", "ref": "main", "commit": "abc",
    "spec": "bench-text", "spec_sha": "123", "stripped": [], "model": "sonnet", "model_id": "m",
    "effort": "low", "claude": "2.1.268", "harness": "6", "evaluation": "5", "config": "c1", "prompts": "p",
    "pilot": False, "aborted": "gate_not_held", "builtin": ["locked-plugin"], "builtin_changed": True,
    "turns": [{"input": 1, "cache_creation": 2, "cache_read": 3, "output": 4, "peak_context": 6, "usd": 0.5,
               "duration_ms": 1000, "num_turns": 2, "usage_stream": {"input": 1, "cache_creation": 2,
                                                                     "cache_read": 3, "output": 4},
               "tools": {"Read": 2, "Bash": 1}, "approvals": 1,
               "reads": {"plugin/skills/view/SKILL.md": {"count": 1, "bytes": 10},
                         "workdir/source.md": {"count": 1, "bytes": 20}, "outside": {"count": 1, "bytes": 5}},
               "image_reads": 0,
               "bash": {"skillscript": {"count": 1, "bytes": 3}, "rasterizer": {"count": 0, "bytes": 0},
                        "other": {"count": 0, "bytes": 0}},
               "permission_denials": {"allowlist": {"count": 0, "tools": []},
                                      "unresolvable": {"count": 1, "tools": ["Bash"]}}}],
    "total": {"usd": 0.5, "duration_ms": 1000, "approvals": 1, "peak_context": 6, "cost_basis": "cumulative",
              "usd_reported": 0.5},
    "rounds": 0, "curve": [],
    "final_files": {"spec": None, "diagram": None, "reason": "<path removed>", "other": []},
    "quality_gate": {"1": False, "2": False}, "passed": False,
}
# The maintainer's notes (`benchmarks/register.md`, which only the private repo has) pin the run log
# records written before its keys were renamed to English: a line `runlog-pin: <lines> <sha256>`.
RUNLOG_PIN = re.compile(r"^runlog-pin: (\d+) ([0-9a-f]{64})$", re.M)


def _dutch(record):
    """A synthetic run log record (`run_line`) as the harness wrote it before the run log keys were
    renamed to English, by hand."""
    total = record["total"]
    dutch_total = {**{k: v for k, v in total.items()
                      if k not in ("duration_ms", "approvals", "bash", "reads", "permission_denials")},
                   "duur_ms": total["duration_ms"], "goedkeuringen": total["approvals"],
                   "bash": {"skillscript": {"aantal": total["bash"]["skillscript"]["count"], "bytes": 100},
                            "rasterizer": {"aantal": total["bash"]["rasterizer"]["count"], "bytes": 10},
                            "overig": {"aantal": total["bash"]["other"]["count"], "bytes": 1}},
                   "reads": {k.replace("workdir/", "werkmap/"): {"aantal": v["count"], "bytes": v["bytes"]}
                             for k, v in total["reads"].items()},
                   "permission_denials": {
                       "allowlist": {"aantal": total["permission_denials"]["allowlist"]["count"],
                                     "tools": total["permission_denials"]["allowlist"]["tools"]},
                       "onoplosbaar": {"aantal": total["permission_denials"]["unresolvable"]["count"],
                                       "tools": total["permission_denials"]["unresolvable"]["tools"]}}}
    names = {"evaluation": "evaluatie", "passed": "geslaagd", "rounds": "rondes", "builtin": "ingebouwd",
             "builtin_changed": "ingebouwd_wisselde", "total": "totaal"}
    return {names.get(k, k): (dutch_total if k == "total" else v) for k, v in record.items()}


def test_an_old_dutch_record_reads_as_the_english_one():
    with tempfile.TemporaryDirectory() as t:
        runs_file = os.path.join(t, "runs.jsonl")
        _write(runs_file, json.dumps(DUTCH_RECORD) + "\n" + json.dumps(ENGLISH_RECORD) + "\n")
        old, new = H.read_runlog(runs_file)
        assert old == ENGLISH_RECORD and list(old) == list(ENGLISH_RECORD), old
        assert new == ENGLISH_RECORD                                 # an English record comes back equal
    # a name is mapped only where the record has it: no `evaluation` appears out of nothing
    fieldless = {k: v for k, v in DUTCH_RECORD.items() if k not in ("evaluatie", "ingebouwd")}
    english = H.normalize_runlog_record(fieldless)
    assert "evaluation" not in english and "builtin" not in english and english["harness"] == "6"
    # tool names and the numbers of the criteria are data: a key there keeps its name
    assert H.normalize_runlog_record({"tools": {"aantal": 1}, "quality_gate": {"overig": True}}) == \
        {"tools": {"aantal": 1}, "quality_gate": {"overig": True}}
    # the Dutch records in the run log are history: their bytes stay, and each reads without a Dutch name.
    # Only the private repo has them; a tree without the notes, such as the public one, has nothing to pin.
    notes = os.path.join(HERE, "register.md")
    if not os.path.isfile(notes):
        return
    with open(notes, encoding="utf-8") as f:
        pin = RUNLOG_PIN.search(f.read())
    assert pin, "benchmarks/register.md has no runlog-pin line"
    lines, digest = int(pin.group(1)), pin.group(2)
    with open(H.RUNLOG, "rb") as f:
        history = f.read().splitlines(keepends=True)[:lines]
    assert len(history) == lines
    assert hashlib.sha256(b"".join(history)).hexdigest() == digest
    for record in H.read_runlog(H.RUNLOG)[:lines]:
        assert not _not_english(record), (record["run"], _not_english(record))


# The English vocabulary of a record, written out by hand and not taken from the alias table, so
# that a Dutch name the table misses still shows: every key outside the data (tool names, read
# classes, criteria), the values of `aborted` and `cost_basis`, and the forms of `reason` that
# `find_final_files` writes. `test_a_new_record_has_only_english_names` checks that a record of
# the harness uses exactly these keys, so the list cannot drift from the writer.
ENGLISH_KEYS = frozenset(LINE_KEYS) | {
    "input", "cache_creation", "cache_read", "output", "peak_context", "usd", "usd_reported",
    "duration_ms", "num_turns", "usage_stream", "tools", "approvals", "reads", "image_reads", "bash",
    "permission_denials", "cost_basis", "count", "bytes", "skillscript", "rasterizer", "other",
    "allowlist", "unresolvable", "spec", "diagram", "reason"}
ABORTED_VALUES = {"gate_not_held", "no_session_id", "budget", "timeout", None}
COST_BASES = {"per_turn", "cumulative", "sum"}
REASON_FORMS = re.compile(r"no JSON spec in the work directory besides |"
                          r"more than one JSON spec in the work directory besides |"
                          r"no \S+ next to the spec, and ")


def _not_english(record):
    """The keys, read classes and values of a record outside the English vocabulary."""
    found = []

    def walk(x, parent=None):
        if isinstance(x, dict):
            for k, v in x.items():
                if parent == "reads":
                    if not (k.startswith(("plugin/", "workdir/")) or k in ("outside", "<path removed>")):
                        found.append(k)
                elif parent not in ("tools", "quality_gate") and k not in ENGLISH_KEYS:
                    found.append(k)
                if parent not in ("tools", "quality_gate"):
                    walk(v, k)
        elif isinstance(x, list):
            for v in x:
                walk(v, parent)

    walk(record)
    if record.get("aborted") not in ABORTED_VALUES:
        found.append(record.get("aborted"))
    total = record.get("total") or {}
    if "cost_basis" in total and total["cost_basis"] not in COST_BASES:
        found.append(total["cost_basis"])
    reason = (record.get("final_files") or {}).get("reason")
    if not (reason is None or reason == "<path removed>" or REASON_FORMS.match(reason)):
        found.append(reason)
    return found


def test_a_new_record_has_only_english_names():
    # a passed run, a run aborted at the gate, and a run with a denial of each class, as written to the file
    records = []
    with tempfile.TemporaryDirectory() as t:
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        records += run_fake(t, _golden_with_denials(svg, [("Bash", REASON_PARSER)], [("Bash", REASON_PART)])).lines
    with tempfile.TemporaryDirectory() as t:
        records += run_fake(t, [turn_1(content="no gate")]).lines
    assert len(records) == 2 and records[1]["aborted"] == "gate_not_held", records
    for record in records:
        assert list(record) == LINE_KEYS and not _not_english(record), _not_english(record)
        assert record["total"]["cost_basis"] in (H.COST_PER_TURN, H.COST_CUMULATIVE, H.COST_SUM)
    assert any(k.startswith("workdir/") for k in records[0]["total"]["reads"]), records[0]["total"]["reads"]
    # the hand-written vocabulary is exactly what the harness writes: no key too many, none missing
    written = set()

    def keys(x, parent=None):
        if isinstance(x, dict):
            for k, v in x.items():
                if parent not in ("tools", "reads", "quality_gate"):
                    written.add(k)
                    keys(v, k)
                elif parent == "reads":
                    keys(v, "read")
        elif isinstance(x, list):
            for v in x:
                keys(v, parent)

    keys(records[0])
    assert written == ENGLISH_KEYS, (written ^ ENGLISH_KEYS)
    # the fixture carries the Dutch names this test guards against
    assert _not_english(DUTCH_RECORD) and not _not_english(ENGLISH_RECORD)


def test_summary_combines_old_and_new_records_under_the_same_config_and_evaluation():
    with tempfile.TemporaryDirectory() as t:
        # two Dutch records and one English one of the same group: one row, one median
        group = {"evaluation": "6", "builtin": ["locked-plugin"]}
        lines = [_dutch(run_line(usd=1.0, unresolvable=1, **group)), _dutch(run_line(usd=2.0, **group)),
                 run_line(usd=4.0, **group), _dutch(run_line(usd=9.0, passed=False, **group))]
        assert "totaal" in lines[0] and "ingebouwd" in lines[0] and "total" in lines[2]
        out = _summary(t, lines)
        assert out.returncode == 0 and out.stderr == "", out.stderr
        (row,) = _cells(out)
        assert (row["evaluation"], row["builtin"], row["n"], row["failed"]) == ("6", "locked-plugin", "3", "1")
        assert row["usd"] == "2.00 (1.00–4.00)" and row["rounds"] == "2 (2–2)" and row["approvals"] == "3 (3–3)"
        assert row["unresolvable"] == "0 (0–1)" and row["bash-other"] == "1 (1–1)"
        assert row["wall-clock-s"] == "60.0 (60.0–60.0)" and row["passed-%"] == "75%"
        # an old pilot counts as a passed pilot for the same config
        pilot = _dutch(run_line(pilot=True))
        pilot.update({"beurten": [{}, {}], "afgebroken": None})
        _write(os.path.join(t, "pilot.jsonl"), json.dumps(pilot) + "\n")
        assert H.passed_pilot(os.path.join(t, "pilot.jsonl"), "c1")
        assert not H.passed_pilot(os.path.join(t, "pilot.jsonl"), "c2")


def test_summary_filters_on_the_date_prefix_of_the_run_id():
    with tempfile.TemporaryDirectory() as t:
        lines = [run_line(run="20261003-v1-bench-median-1", usd=1.0),
                  run_line(run="20261003-v1-bench-median-2", usd=2.0),
                  run_line(run="20261010-v1-bench-median-1", usd=4.0),
                  run_line(run="20261020-v1-bench-median-1", usd=8.0, passed=False),
                  run_line(run="undated", usd=16.0)]
        runs_file = os.path.join(t, "runs.jsonl")
        _write(runs_file, "".join(json.dumps(r) + "\n" for r in lines))

        def row(*args):
            out = _harness("summary", "--file", runs_file, *args)
            assert out.returncode == 0, out.stderr
            return _cells(out)
        assert [(r["n"], r["failed"], r["usd"]) for r in row()] == [("4", "1", "3.00 (1.00–16.00)")]     # without a filter, everything
        assert [(r["n"], r["failed"], r["usd"]) for r in row("--since", "20261010")] == [("1", "1", "4.00 (4.00–4.00)")]
        assert [(r["n"], r["usd"]) for r in row("--since", "20261003")] == [("3", "2.00 (1.00–4.00)")]
        assert [(r["n"], r["usd"]) for r in row("--run-prefix", "20261003")] == [("2", "1.50 (1.00–2.00)")]
        assert [(r["n"], r["usd"]) for r in row("--run-prefix", "202610")] == [("3", "2.00 (1.00–4.00)")]
        assert [(r["n"], r["usd"]) for r in row("--run-prefix", "undated")] == [("1", "16.00 (16.00–16.00)")]
        # both filters together; a filter that leaves nothing gives `no runs`
        assert [r["n"] for r in row("--since", "20261003", "--run-prefix", "20261003")] == ["2"]
        empty = _harness("summary", "--file", runs_file, "--since", "20300101")
        assert empty.returncode == 0 and "no runs" in empty.stdout
        # an invalid date is a usage error (exit 2)
        for bad in ("2026-10-03", "2026100", "20261340", "tomorrow"):
            out = _harness("summary", "--file", runs_file, "--since", bad)
            assert out.returncode == 2 and "YYYYMMDD" in out.stderr and out.stdout == "", bad


def test_summary_broken_or_missing_file_gives_exit_2():
    with tempfile.TemporaryDirectory() as t:
        broken = _summary(t, None, raw=json.dumps(run_line()) + "\n" + "{broken\n")
        assert broken.returncode == 2 and "line 2" in broken.stderr and broken.stdout == ""
        missing = _harness("summary", "--file", os.path.join(t, "missing.jsonl"))
        assert missing.returncode == 2 and missing.stderr.strip() and missing.stdout == ""


def test_summary_without_runs_says_no_runs():
    with tempfile.TemporaryDirectory() as t:
        empty = _summary(t, None, raw="")
        assert empty.returncode == 0 and "no runs" in empty.stdout
        only_pilot = _summary(t, [run_line(pilot=True)])
        assert only_pilot.returncode == 0 and "no runs" in only_pilot.stdout


def _denial_turn(reason=REASON_PART):
    """Turn 2 with one denied `Bash` call; by default a pattern denial (allowlist)."""
    return with_denials(turn_2(), ("Bash", reason))


def test_pilot_with_a_denial_gives_exit_1_and_the_hint():
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), _denial_turn()])
        assert u.error is None and u.code == 1
        line = u.lines[0]
        assert line["pilot"] is True
        assert line["total"]["permission_denials"] == _classes(allowlist=(1, ["Bash"]))
        out_lines = u.out.getvalue().strip().splitlines()
        assert "widen" in out_lines[-1].lower() and "both arms" in out_lines[-1] and "Bash" in out_lines[-1]


def _golden_with_denials(fresh_svg, turn_1_denials, turn_2_denials):
    """The two turns that pass the gate, with denied calls `(tool, reason)` added."""
    turns = _golden_turns()
    turns[1]["copy"]["target.svg"] = fresh_svg
    return [with_denials(turns[0], *turn_1_denials),
            with_denials(turns[1], *turn_2_denials)]


def test_a_pilot_with_a_parser_denial_passes_and_the_denial_counts_separately():
    # the `for` loop of step 0a in turn 1 and two more parser denials in turn 2: the pilot passes
    with tempfile.TemporaryDirectory() as t:
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        turns = _golden_with_denials(
            svg, [("Bash", REASON_PARSER)],
            [("Bash", REASON_PARSER), ("Bash", "Parser aborted (timeout, resource limit, or over-length)")])
        u = run_fake(t, turns)
        assert u.error is None and u.code == 0, (u.error, u.code, u.stderr.getvalue())
        line = u.lines[0]
        assert line["pilot"] is True and line["passed"] is True and line["aborted"] is None
        assert [b["permission_denials"] for b in line["turns"]] == [
            _classes(unresolvable=(1, ["Bash"])), _classes(unresolvable=(2, ["Bash"]))]
        assert line["total"]["permission_denials"] == _classes(unresolvable=(3, ["Bash"]))
        # reported on stderr, and no hint to widen the allowlist
        assert f"harness: {line['run']}: permission_denials unresolvable 3, allowlist 0" in u.stderr.getvalue()
        assert "widen" not in u.out.getvalue().lower() and "class allowlist" not in u.out.getvalue()
        # the pilot counts: a normal run with the same config may start, and its unresolvable
        # denial does not make it fail or drop out of the summary
        log = open(u.runlog).read()
        assert H.passed_pilot(u.runlog, line["config"]) is True
    with tempfile.TemporaryDirectory() as t:
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        ordinary = _golden_with_denials(svg, [], [("Bash", REASON_PARSER)])
        u = run_fake(t, ordinary, pilot=False, earlier_runlog=log)
        assert u.error is None and u.code == 0 and u.seen(1) is not None
        assert u.lines[-1]["pilot"] is False and u.lines[-1]["passed"] is True
        assert u.lines[-1]["total"]["permission_denials"] == _classes(unresolvable=(1, ["Bash"]))
        row = [r for r in H.summary_lines(u.lines) if r.startswith("| v1 ")]
        assert len(row) == 1 and [c.strip() for c in row[0].strip("|").split("|")][6:8] == ["1", "0"]


def test_a_pilot_with_a_pattern_denial_fails_even_alongside_a_parser_denial():
    # a pattern denial (the chain with `&&`) is allowlist: the pilot fails and the hint names the tool
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), with_denials(turn_2(), ("Bash", REASON_CHAIN))])
        assert u.error is None and u.code == 1
        line = u.lines[0]
        assert line["total"]["permission_denials"] == _classes(allowlist=(1, ["Bash"]))
        assert H.passed_pilot(u.runlog, line["config"]) is False
        assert "widen" in u.out.getvalue().lower() and "both arms" in u.out.getvalue()
        assert "permission_denials unresolvable 0, allowlist 1" in u.stderr.getvalue()
        log = open(u.runlog).read()
    with tempfile.TemporaryDirectory() as t:                     # such a pilot does not count: a normal run does not start
        u = run_fake(t, [turn_1(), turn_2()], pilot=False, earlier_runlog=log)
        assert u.code == 2 and u.seen(1) is None and "allowlist" in str(u.error)
    # next to a parser denial the pattern denial still counts, and only its tool goes into the
    # hint; the reason (with paths) never goes into the run log
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), with_denials(turn_2(), ("Bash", REASON_PARSER), ("Read", REASON_READ_BOUNDARY))])
        assert u.code == 1
        line = u.lines[0]
        assert line["total"]["permission_denials"] == _classes(allowlist=(1, ["Read"]), unresolvable=(1, ["Bash"]))
        advice = u.out.getvalue().strip().splitlines()[-1]
        assert "Read" in advice and "Bash" not in advice and "class allowlist" in advice
        assert "permission_denials unresolvable 1, allowlist 1" in u.stderr.getvalue()
        assert "elsewhere" not in json.dumps(line)
    with tempfile.TemporaryDirectory() as t:                     # also the `grep` denial with its paths
        u = run_fake(t, [turn_1(), with_denials(turn_2(), ("Bash", REASON_PART))])
        assert u.code == 1 and u.lines[0]["total"]["permission_denials"] == _classes(allowlist=(1, ["Bash"]))
        assert "elsewhere" not in json.dumps(u.lines[0])


def test_a_pilot_with_a_workdir_denial_passes_and_the_denial_counts_separately():
    # `find /` in turn 1 (a path outside the work directories) next to the `for` loop, and the
    # `ls` outside the work directories. No allowlist rule resolves them, so the pilot passes and the reason stays out of the run log
    with tempfile.TemporaryDirectory() as t:
        svg = os.path.join(t, "fresh.svg")
        assert H.run_script(PLUGIN_WORKTREE, "archimate-view.py", [EXAMPLE, svg], t)[0] == 0
        turns = _golden_with_denials(
            svg, [("Bash", REASON_PARSER), ("Bash", REASON_FIND)], [("Bash", REASON_LS)])
        u = run_fake(t, turns)
        assert u.error is None and u.code == 0, (u.error, u.code, u.stderr.getvalue())
        line = u.lines[0]
        assert line["pilot"] is True and line["passed"] is True
        assert [b["permission_denials"] for b in line["turns"]] == [
            _classes(unresolvable=(2, ["Bash"])), _classes(unresolvable=(1, ["Bash"]))]
        assert line["total"]["permission_denials"] == _classes(unresolvable=(3, ["Bash"]))
        assert f"harness: {line['run']}: permission_denials unresolvable 3, allowlist 0" in u.stderr.getvalue()
        assert "widen" not in u.out.getvalue().lower()
        assert "elsewhere" not in json.dumps(line) and "find in" not in json.dumps(line)
        assert H.passed_pilot(u.runlog, line["config"]) is True


def test_a_denial_without_recognizable_reason_counts_as_allowlist():
    without_event = with_denials(turn_2(), ("Bash", None))          # claude reported nothing, no marker
    unknown = with_denials(turn_2(), ("Bash", "A reason this harness does not know"))
    without_text = with_denials(turn_2(), ("Bash", REASON_PARSER))
    # the event does not name the reason (no marker) and neither does the tool_result
    for ev in without_text["events"]:
        if ev.get("subtype") == "permission_denied":
            ev["message"] = "Permission for this tool use was denied."
        elif ev.get("type") == "user":
            for block in ev["message"]["content"]:
                block["content"] = "Permission for this tool use was denied."
    empty = with_denials(turn_2(), ("Bash", ""))                    # the marker without a reason after it
    for label, turn in (("without an event", without_event), ("unknown reason", unknown),
                        ("without a marker", without_text), ("empty reason", empty)):
        b = _extract(turn["events"])
        assert b["permission_denials"] == _classes(allowlist=(1, ["Bash"])), label
        with tempfile.TemporaryDirectory() as t:
            u = run_fake(t, [turn_1(), turn])
            assert u.error is None and u.code == 1, label
            assert u.lines[0]["total"]["permission_denials"] == _classes(allowlist=(1, ["Bash"])), label
            assert H.passed_pilot(u.runlog, u.lines[0]["config"]) is False, label


def test_regular_run_requires_a_passed_pilot_with_the_same_config():
    with tempfile.TemporaryDirectory() as t:                     # no pilot: exit 2, claude does not start
        u = run_fake(t, [turn_1(), turn_2()], pilot=False)
        assert u.code == 2 and "pilot" in str(u.error) and u.seen(1) is None and u.lines == []
    with tempfile.TemporaryDirectory() as t:
        pilot = run_fake(t, [turn_1(), turn_2()])
        log = open(pilot.runlog).read()
    with tempfile.TemporaryDirectory() as t:                     # after a passed pilot it may
        u = run_fake(t, [turn_1(), turn_2()], pilot=False, earlier_runlog=log)
        assert u.error is None and u.seen(1) is not None
        assert [r["pilot"] for r in u.lines] == [True, False]
    with tempfile.TemporaryDirectory() as t:                     # but not with a different config
        u = run_fake(t, [turn_1(), turn_2()], pilot=False, earlier_runlog=log,
                      extra_args=("--model", "opus"))
        assert u.code == 2 and u.seen(1) is None


def test_pilot_after_turn_1_does_not_count_and_a_denial_in_a_regular_run_fails():
    with tempfile.TemporaryDirectory() as t:
        pilot = run_fake(t, [turn_1(), turn_2()])
        log = open(pilot.runlog).read()
    with tempfile.TemporaryDirectory() as t:                     # a pilot that stops after turn 1 does not count
        stopped = run_fake(t, [turn_1(extra={"write": {"target.md": "# touched\n"}}), turn_2()])
        assert stopped.code == 1 and len(stopped.lines[0]["turns"]) == 1
        stopped_log = open(stopped.runlog).read()
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), turn_2()], pilot=False, earlier_runlog=stopped_log)
        assert u.code == 2 and u.seen(1) is None
    # a normal run with a denial fails (exit 1), the denial is in the line
    # and the run does not count in the summary
    with tempfile.TemporaryDirectory() as t:
        u = run_fake(t, [turn_1(), _denial_turn()], pilot=False, earlier_runlog=log)
        assert u.code == 1 and u.lines[-1]["pilot"] is False
        assert u.lines[-1]["total"]["permission_denials"]["allowlist"]["count"] == 1
        assert u.lines[-1]["passed"] is False
        summary = H.summary_lines(u.lines)
        assert "no runs" in summary[0] or all("| 1 | 0 |" not in r for r in summary)


def test_a_failed_run_of_three_gives_exit_1_and_three_lines():
    with tempfile.TemporaryDirectory() as t:
        failed = turn_1(extra={"write": {"target.md": "# touched\n"}})
        u = run_fake(t, None, extra_args=("--repeats", "3"),
                      per_run=[[turn_1(), turn_2()], [failed], [turn_1(), turn_2()]])
        assert u.error is None and u.code == 1
        assert len(u.lines) == 3 and len({r["run"] for r in u.lines}) == 3
        assert [r["aborted"] for r in u.lines] == [None, "gate_not_held", None]
        # a failed assert in the middle of the call does stop the rest (exit 2): the environment is then wrong
    with tempfile.TemporaryDirectory() as t:
        bad = turn_1(source="apiKeyHelper")
        u = run_fake(t, None, extra_args=("--repeats", "3"),
                      per_run=[[turn_1(), turn_2()], [bad], [turn_1(), turn_2()]])
        assert u.code == 2 and len(u.lines) == 1


def test_without_execute_no_option_combination_starts_a_process():
    with tempfile.TemporaryDirectory() as t:
        bin_ = os.path.join(t, "bin")
        os.makedirs(bin_)
        os.symlink(shutil.which("git"), os.path.join(bin_, "git"))
        marker = os.path.join(t, "marker")
        _marker_claude(bin_, marker)
        runlog = os.path.join(HERE, "harness-runs.jsonl")
        before = open(runlog, "rb").read() if os.path.exists(runlog) else None
        env = _env_without_metrics_hook(PATH=bin_, TMPDIR=t)
        out = _harness("run", "--ref", H.WORKTREE, "--spec", "bench-median", "--pilot",
                      "--repeats", "3", "--max-usd", "6", env=env)
        assert out.returncode == 0, out.stderr
        assert not os.path.exists(marker), "without --execute a claude was started anyway"
        assert "# turn 1" in out.stdout and "--max-budget-usd 6" in out.stdout
        assert (open(runlog, "rb").read() if os.path.exists(runlog) else None) == before
        assert sorted(os.listdir(t)) == ["bin"], "the dry run created something"


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
