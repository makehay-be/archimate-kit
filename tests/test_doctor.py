#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_doctor.py — the outcomes of `archimate-view.py --doctor` as a
whole: exit 2 if the environment is unusable, 1 without a rasterizer, 0 with
one.

Why this exists: the regression suite ran `archimate-view.py --doctor` only on our own
machine, where everything is in order. The paths a user hits without a
suitable Python, with an incomplete standard library or with a detached
script were not tested anywhere — nor was the distinction between
exit 0 and 1, which the agent uses to decide whether to report the visual
check as impossible. `--start` now runs the doctor check in-process, and
doctor.sh is a thin wrapper; both are checked here too.

Each check runs the script in a subprocess. Where the environment has to be
simulated (an old Python, a missing module, no rasterizer), that happens in a
small wrapper before `runpy` executes the script.

    python3 test_doctor.py

Exit 0 = every outcome is correct.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile

from paths import REPO, SKILL, TESTDATA, EMPTY_HOME, SCRIPTS as HERE  # noqa: E402,F401
ENV_TEST = os.path.join(HERE, "archimate-view.py")


def _run(preamble="", script=ENV_TEST, path=None, home=EMPTY_HOME):
    """Run `script --doctor` with `preamble` before it; return (exit, stdout
    and stderr)."""
    argv = [script, "--doctor"]
    code = (f"import runpy, sys\n{preamble}\n"
            f"sys.argv = {argv!r}\n"
            f"runpy.run_path({script!r}, run_name='__main__')\n")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", HOME=home)
    if path is not None:
        env["PATH"] = path
    with tempfile.TemporaryDirectory() as t:
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           cwd=t, env=env, timeout=300)
    return r.returncode, r.stdout + r.stderr


def _copy_skill(t, spec=None):
    """Copy the skill (scripts and example spec) under `t`; return the path
    of the copied doctor check."""
    target = os.path.join(t, "skill")
    shutil.copytree(os.path.join(SKILL, "scripts"), os.path.join(target, "scripts"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    examples_dir = os.path.join(target, "references", "examples")
    os.makedirs(examples_dir)
    if spec is None:
        shutil.copy(os.path.join(SKILL, "references", "examples", "generator-chain.json"), examples_dir)
    else:
        with open(os.path.join(examples_dir, "generator-chain.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f)
    return os.path.join(target, "scripts", "archimate-view.py")


def test_python_too_old():
    code, out = _run("sys.version_info = (3, 10, 14, 'final', 0)")
    assert code == 2, (code, out)
    assert "FAIL  python 3.11 or newer is required." in out, out
    assert "standard library" not in out, out


def test_standard_library_incomplete():
    code, out = _run("sys.modules['xml.sax.saxutils'] = None")
    assert code == 2, (code, out)
    assert "FAIL  the standard library is incomplete:" in out, out
    assert "example spec" not in out, out


def test_script_without_example_spec():
    with tempfile.TemporaryDirectory() as t:
        # the scripts directory on its own, without references/ next to it
        shutil.copytree(HERE, os.path.join(t, "scripts"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        code, out = _run(script=os.path.join(t, "scripts", "archimate-view.py"))
    assert code == 2, (code, out)
    assert "FAIL  example spec not found at" in out, out
    assert "Run the check from the skill folder" in out, out


def test_failing_chain_stops_with_exit_2():
    bad_spec = {"title": "t", "elements": [
        {"id": "p", "type": "Application_Component", "label": "Portal (Application Component)"}],
        "relations": []}
    with tempfile.TemporaryDirectory() as t:
        code, out = _run(script=_copy_skill(t, bad_spec))
    assert code == 2, (code, out)
    assert "ERROR       " in out, out
    assert "generator-chain.json: label/no-type-suffix — the label of 'p'" in out, out
    assert "FAIL  step 'validate' failed" in out, out
    assert "rasterizer" not in out, out


def test_without_rasterizer_exit_1():
    with tempfile.TemporaryDirectory() as empty:
        code, out = _run("sys.modules['cairosvg'] = None", path=empty)
    assert code == 1, (code, out)
    assert "WARN  no rasterizer found." in out, out
    assert "RESULT: usable, but without the visual check.  (exit 1)" in out, out


def test_only_qlmanage_exit_1():
    # qlmanage crops instead of scaling, so the chain makes no PNG with it:
    # the doctor check may not call that fully usable
    with tempfile.TemporaryDirectory() as bin_:
        fake = os.path.join(bin_, "qlmanage")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IXUSR)
        code, out = _run("sys.modules['cairosvg'] = None", path=bin_)
    assert code == 1, (code, out)
    assert ("WARN  qlmanage (macOS) is present, but it crops the diagram instead of "
            "scaling it, so the chain does not use it.") in out, out
    assert "WARN  no rasterizer found." in out, out
    assert "RESULT: usable, but without the visual check.  (exit 1)" in out, out


def test_with_rasterizer_exit_0():
    with tempfile.TemporaryDirectory() as bin_:
        fake = os.path.join(bin_, "rsvg-convert")
        with open(fake, "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IXUSR)
        code, out = _run("sys.modules['cairosvg'] = None", path=bin_)
    assert code == 0, (code, out)
    assert "ok    rasterizer → rsvg-convert (librsvg)" in out, out
    assert "RESULT: fully usable.  (exit 0)" in out, out


def test_shell_wrapper_without_python3_exit_2():
    # doctor.sh is only a wrapper: without python3 it says so itself
    bash = shutil.which("bash")
    if not bash:
        return
    r = subprocess.run([bash, os.path.join(HERE, "doctor.sh")], capture_output=True,
                       text=True, env={"PATH": "/nonexistent"}, timeout=60)
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert "FAIL  python3 is missing" in r.stdout, r.stdout


def test_shell_wrapper_with_a_broken_python3_exit_2():
    # e.g. the Windows Store alias under Git Bash: python3 exists but does not start
    bash = shutil.which("bash")
    if not bash:
        return
    with tempfile.TemporaryDirectory() as t:
        fake = os.path.join(t, "python3")
        with open(fake, "w") as fh:
            fh.write("#!/bin/sh\necho 'Python was not found' >&2\nexit 9\n")
        os.chmod(fake, 0o755)
        r = subprocess.run([bash, os.path.join(HERE, "doctor.sh")], capture_output=True,
                           text=True, env={"PATH": t + os.pathsep + "/bin" + os.pathsep + "/usr/bin"},
                           timeout=60)
    assert r.returncode == 2, (r.returncode, r.stdout, r.stderr)
    assert "FAIL  python3 is missing" in r.stdout, r.stdout


def test_start_survives_a_crashing_environment_test():
    # --start runs the doctor check in-process; a crash in it must not
    # take --start down (the spec: exit 0, also when the test does not run)
    code = (f"import sys, types\nsys.path.insert(0, {HERE!r})\n"
            "fake = types.ModuleType('archimate_kit.environment')\n"
            "def check(out=print, timeout=None):\n"
            "    raise RuntimeError('detection\\nfalls over')\n"
            "fake.check = check\nsys.modules['archimate_kit.environment'] = fake\n"
            "import runpy\n"
            f"sys.argv = [{os.path.join(HERE, 'archimate-view.py')!r}, '--start', 'source']\n"
            f"runpy.run_path({os.path.join(HERE, 'archimate-view.py')!r}, run_name='__main__')\n")
    with tempfile.TemporaryDirectory() as t:
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=t,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", HOME=EMPTY_HOME),
                           timeout=120)
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
    lines = [x for x in r.stdout.splitlines() if x.startswith("ENVIRONMENT")]
    assert lines == ["ENVIRONMENT unknown (exit 1)"], r.stdout
    assert "TYPES" in r.stdout, r.stdout


def test_shell_wrapper_gives_the_same_outcome_as_the_python_variant():
    bash = shutil.which("bash")
    if not bash:
        return
    env = dict(os.environ, HOME=EMPTY_HOME)
    sh = subprocess.run([bash, os.path.join(HERE, "doctor.sh")], capture_output=True,
                        text=True, timeout=300, env=env)
    # the wrapper runs the python3 on PATH, so compare with that same interpreter
    python3 = shutil.which("python3")
    if not python3:
        return
    py = subprocess.run([python3, ENV_TEST, "--doctor"], capture_output=True, text=True,
                        timeout=300, env=env)
    assert sh.returncode == py.returncode, (sh.returncode, py.returncode)
    assert sh.stdout == py.stdout, f"{sh.stdout}\n---\n{py.stdout}"
    # the 0.x names are gone: no shim stands in for the doctor any more
    for old in ("omgevingstest.sh", "omgevingstest.py"):
        assert not os.path.exists(os.path.join(HERE, old)), old


def test_an_old_install_is_reported_without_changing_the_exit_code():
    with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as repo:
        os.makedirs(os.path.join(home, ".claude", "plugins"))
        with open(os.path.join(home, ".claude", "plugins", "installed_plugins.json"), "w") as f:
            json.dump({"version": 2, "plugins": {"archimate-svg@archimate-svg": [{}],
                                                 "archimate-kit@makehay-be": [{}]}}, f)
        os.makedirs(os.path.join(home, ".copilot", "skills", "archimate-svg"))
        os.makedirs(os.path.join(repo, ".git"))
        os.makedirs(os.path.join(repo, ".github", "skills", "archimate-svg"))
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", HOME=home)
        clean = subprocess.run([sys.executable, ENV_TEST, "--doctor"], capture_output=True,
                               text=True, cwd=repo, timeout=300,
                               env=dict(env, HOME=EMPTY_HOME))
        r = subprocess.run([sys.executable, ENV_TEST, "--doctor"], capture_output=True,
                           text=True, cwd=repo, env=env, timeout=300)
        start = subprocess.run([sys.executable, ENV_TEST, "--start"], capture_output=True,
                               text=True, cwd=repo, env=env, timeout=300)
    warns = [x for x in r.stdout.splitlines() if x.startswith("WARN  old")]
    assert r.returncode == clean.returncode, (r.returncode, clean.returncode)
    assert len(warns) == 3, r.stdout
    assert warns[0].startswith("WARN  old archimate-svg install at ") and warns[0].endswith(
        "(archimate-svg@archimate-svg): remove it with /plugin uninstall archimate-svg@archimate-svg"), warns[0]
    assert warns[1].endswith(os.path.join(".copilot", "skills", "archimate-svg")
                             + ": delete this folder"), warns[1]
    assert warns[2].endswith(os.path.join(".github", "skills", "archimate-svg")
                             + ": delete this folder"), warns[2]
    assert "archimate-kit" not in "\n".join(warns), warns
    assert start.returncode == 0, start.stderr
    assert len([x for x in start.stdout.splitlines()
                if x.startswith("WARNING     old archimate-svg install at ")]) == 3, start.stdout


def test_a_worktree_stops_the_search_for_an_old_install():
    # a `.git` file (worktree, submodule) marks a repo root as a `.git` folder does
    with tempfile.TemporaryDirectory() as outer:
        os.makedirs(os.path.join(outer, ".github", "skills", "archimate-svg"))
        sub = os.path.join(outer, "wt", "sub")
        os.makedirs(sub)
        with open(os.path.join(outer, "wt", ".git"), "w") as f:
            f.write("gitdir: elsewhere\n")
        r = subprocess.run([sys.executable, ENV_TEST, "--doctor"], capture_output=True, text=True,
                           cwd=sub, timeout=300,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", HOME=EMPTY_HOME))
    assert "WARN  old" not in r.stdout, r.stdout


def test_the_doctor_takes_no_arguments():
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", HOME=EMPTY_HOME)
    new = subprocess.run([sys.executable, ENV_TEST, "--doctor", "extra"],
                         capture_output=True, text=True, timeout=60, env=env)
    assert (new.returncode, new.stdout) == (2, ""), new.stderr
    assert "ERROR       command line: --doctor takes no arguments" in new.stderr, new.stderr


def test_doctor_through_a_symlink():
    with tempfile.TemporaryDirectory() as t:
        link = os.path.join(t, "view.py")
        try:
            os.symlink(ENV_TEST, link)
        except OSError:
            return                      # no symlinks here (some Windows setups)
        r = subprocess.run([sys.executable, link, "--doctor"], capture_output=True, text=True,
                           timeout=300, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                                                 HOME=EMPTY_HOME))
    assert r.returncode in (0, 1) and "RESULT: " in r.stdout, (r.returncode, r.stderr[-300:])


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
