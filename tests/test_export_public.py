#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_export_public.py — the public export is one commit, without the excluded paths.

Why this exists: the public repo starts from `tools/export_public.py`, not
from this repo's history. A path that slips past its exclusion list, a
remote left behind, or a second commit would publish what must stay here.
These cases export HEAD into a temp folder and look at the result.

    python3 tests/test_export_public.py
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

from paths import REPO  # noqa: E402

SCRIPT = os.path.join(REPO, "tools", "export_public.py")


def _load():
    spec = importlib.util.spec_from_file_location("export_public", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


AUTHOR = "Test Person <test@example.invalid>"
# An identity in the environment that the export must ignore: --author wins.
STRAY = {"GIT_AUTHOR_NAME": "stray", "GIT_AUTHOR_EMAIL": "stray@example.invalid",
         "GIT_COMMITTER_NAME": "stray", "GIT_COMMITTER_EMAIL": "stray@example.invalid"}


def _run(*args, script=SCRIPT, cwd=REPO):
    return subprocess.run([sys.executable, script, *args], capture_output=True, text=True, cwd=cwd,
                          env=dict(os.environ, **STRAY))


def _git(cwd, *args, env=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True,
                          env=env).stdout


def test_every_exclusion_has_a_reason_and_is_a_path():
    for path, reason in _load().EXCLUDE:
        assert reason.strip(), path
        assert not path.startswith(("/", "~")) and ".." not in path.split("/"), path


def test_one_commit_without_the_excluded_paths_and_without_a_remote():
    excluded = [p for p, _ in _load().EXCLUDE]
    tracked = _git(REPO, "ls-tree", "-r", "--name-only", "HEAD").splitlines()
    kept = sorted(p for p in tracked
                  if not any(p == e or (e.endswith("/") and p.startswith(e)) for e in excluded))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        dest = os.path.join(t, "public")
        r = _run("HEAD", dest, "--author", AUTHOR)
        assert r.returncode == 0, r.stderr
        assert _git(dest, "rev-list", "--count", "HEAD").strip() == "1"
        assert _git(dest, "remote").strip() == ""
        assert _git(dest, "tag").strip() == ""
        assert _git(dest, "branch", "--show-current").strip() == "main"
        assert _git(dest, "status", "--porcelain").strip() == ""
        files = sorted(_git(dest, "ls-files").splitlines())
        assert files == kept, sorted(set(files) ^ set(kept))[:10]
        for path in excluded:
            assert not os.path.exists(os.path.join(dest, *path.rstrip("/").split("/"))), path
        # no empty folder is left behind: the export looks like a clone of itself
        for dirpath, dirnames, filenames in os.walk(dest):
            dirnames[:] = [d for d in dirnames if d != ".git"]
            assert dirnames or filenames, os.path.relpath(dirpath, dest)
        assert f"{len(kept)} files in one commit, no remote" in r.stdout, r.stdout
        # author, committer and date come from --author and the ref, in UTC; never from the runner
        stamp = _git(REPO, "log", "-1", "--format=%ct", "HEAD").strip()
        who = _git(dest, "log", "-1", "--format=%an <%ae>|%cn <%ce>|%ad|%cd", "--date=raw")
        assert who.strip() == f"{AUTHOR}|{AUTHOR}|{stamp} +0000|{stamp} +0000", who
        # an excluded path is reported only when HEAD holds it
        for path in excluded:
            held = any(p == path or (path.endswith("/") and p.startswith(path)) for p in tracked)
            assert (f"  excluded {path}:" in r.stdout) == held, (path, r.stdout)


def test_a_folder_that_is_not_empty_or_an_unknown_ref_gives_exit_2():
    with tempfile.TemporaryDirectory() as t:
        with open(os.path.join(t, "x"), "w", encoding="utf-8") as f:
            f.write("x")
        r = _run("HEAD", t, "--author", AUTHOR)
        assert r.returncode == 2 and "is not an empty folder" in r.stderr, r.stderr
        r = _run("no-such-ref", os.path.join(t, "new"), "--author", AUTHOR)
        assert r.returncode == 2 and "unknown ref: no-such-ref" in r.stderr, r.stderr
        assert not os.path.exists(os.path.join(t, "new"))


def test_a_missing_or_malformed_author_gives_exit_2():
    with tempfile.TemporaryDirectory() as t:
        new = os.path.join(t, "new")
        r = _run("HEAD", new)
        assert r.returncode == 2 and "--author" in r.stderr, r.stderr
        for bad in ("Test Person", "<test@example.invalid>", "Test Person <no-at-sign>",
                    "Test <a@b> <c@d>", ""):
            r = _run("HEAD", new, "--author", bad)
            assert r.returncode == 2 and "--author must look like" in r.stderr, (bad, r.stderr)
        assert not os.path.exists(new)


def test_a_tracked_file_that_a_gitignore_matches_is_exported():
    """`git add -A` alone would drop it; the export keeps every tracked file it does not exclude."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        src = os.path.join(t, "src")
        os.makedirs(os.path.join(src, "tools"))
        script = shutil.copy(SCRIPT, os.path.join(src, "tools", "export_public.py"))
        for name, text in ((".gitignore", "kept.log\nbenchmarks/register.md\n"), ("kept.log", "x\n"),
                           ("README.md", "x\n")):
            with open(os.path.join(src, name), "w", encoding="utf-8") as f:
                f.write(text)
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", **STRAY)
        _git(src, "init", "-q", "-b", "main", env=env)
        _git(src, "add", "-A", "-f", env=env)
        _git(src, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "x", env=env)
        dest = os.path.join(t, "public")
        r = _run("HEAD", dest, "--author", AUTHOR, script=script, cwd=src)
        assert r.returncode == 0, r.stderr
        files = sorted(_git(dest, "ls-files").splitlines())
        assert files == [".gitignore", "README.md", "kept.log", "tools/export_public.py"], files
        # paths that the ref does not hold are not reported as excluded
        assert "  excluded" not in r.stdout and "NOTE  benchmarks/register.md" in r.stdout, r.stdout


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
