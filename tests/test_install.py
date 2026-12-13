#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_install.py — the help text, the flags and the prompt of install.sh.

Why this exists: `install.sh --help` showed a fixed range of lines from the
script's header. When an SPDX header was added on top, that range shifted:
the help text started with the license lines and the line for the removal
flag dropped out, without any test noticing. The script is now English
and the removal flag is `--uninstall` (since 1.0 the 0.x name is not an
option), and the prompt says `[y/N]` but still accepts `j`. The spec
(`environment-check-and-installation`) requires all of that.

Every run gets its own HOME in a temporary folder: `--uninstall` deletes
folders under HOME, and a test must never touch a real installation.

A repo install is what a Copilot user gets, so one test installs into a
fresh git repo and checks the copy itself: the skill name, no `__pycache__`,
and no relative Markdown link that points nowhere once the folder has moved.
CI runs this test on Linux and macOS.

    python3 tests/test_install.py

Exit 0 = help, both installs, removal, no 0.x flag, the prompt and the
refusal outside the repo behave as the spec says.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

from paths import REPO, SCRIPTS, SKILL  # noqa: E402

INSTALL = os.path.join(REPO, "install.sh")


def _run(args, home, answer=None, script=INSTALL):
    env = dict(os.environ, HOME=home)
    return subprocess.run(["bash", script] + args, capture_output=True, text=True,
                          env=env, input=answer,
                          stdin=None if answer is not None else subprocess.DEVNULL)


def test_help_names_the_three_forms():
    with tempfile.TemporaryDirectory() as home:
        for flag in ("--help", "-h"):
            r = _run([flag], home)
            assert r.returncode == 0, r.stderr
            for form in ("./install.sh ", "./install.sh <path>", "./install.sh --uninstall"):
                assert form in r.stdout, f"{flag}: '{form}' missing from\n{r.stdout}"
            assert "SPDX" not in r.stdout, f"{flag}: the SPDX header is in the help text"
            assert "set -uo" not in r.stdout, f"{flag}: the help text runs past the header"
            assert r.stdout.startswith("install.sh — "), r.stdout[:80]
            assert "plugin manifest" in r.stdout, r.stdout


def _skills(home, *names):
    for d, n in names:
        os.makedirs(os.path.join(home, d, "skills", n))


def test_uninstall_and_r_remove_new_and_old_name():
    for flag in ("--uninstall", "-r"):
        with tempfile.TemporaryDirectory() as home:
            _skills(home, (".copilot", "archimate-view"), (".claude", "archimate-svg"), (".claude", "other"))
            r = _run([flag], home)
            assert r.returncode == 0, r.stderr
            assert r.stderr == "", f"{flag}: unexpected stderr {r.stderr!r}"
            assert f"ok      removed archimate-view from {home}/.copilot/skills" in r.stdout, r.stdout
            assert f"ok      removed archimate-svg from {home}/.claude/skills" in r.stdout, r.stdout
            assert not os.path.exists(os.path.join(home, ".copilot", "skills", "archimate-view"))
            assert not os.path.exists(os.path.join(home, ".claude", "skills", "archimate-svg"))
            assert os.path.isdir(os.path.join(home, ".claude", "skills", "other")), f"{flag}: a sibling skill is gone"


def test_uninstall_with_nothing_to_remove():
    with tempfile.TemporaryDirectory() as home:
        r = _run(["--uninstall"], home)
        assert r.returncode == 0, r.stderr
        assert r.stdout == "        Nothing found to remove.\n", repr(r.stdout)


def test_the_0x_removal_flag_is_not_an_option():
    # `--verwijder` is no flag since 1.0: install.sh calls it an unknown
    # option, exits 2 and removes nothing
    with tempfile.TemporaryDirectory() as home:
        _skills(home, (".agents", "archimate-view"))
        r = _run(["--verwijder"], home)
        assert r.returncode == 2, (r.stdout, r.stderr)
        assert r.stdout == "ERROR   unknown option: --verwijder (see --help)\n", repr(r.stdout)
        assert "DEPRECATED" not in r.stdout + r.stderr
        assert os.path.isdir(os.path.join(home, ".agents", "skills", "archimate-view"))


def test_overwrite_prompt_accepts_y_and_j():
    with tempfile.TemporaryDirectory() as tmp:
        home = os.path.join(tmp, "home")
        repo = os.path.join(tmp, "repo")
        os.makedirs(home)
        os.makedirs(repo)
        r = _run([repo + "/"], home)
        assert r.returncode == 0, r.stdout + r.stderr
        assert r.stdout.startswith(f"Repo install in {repo}\n"), r.stdout
        placed = os.path.join(repo, ".github", "skills", "archimate-view")
        assert f"ok      placed in {placed}" in r.stdout, r.stdout
        assert "Check the environment:" in r.stdout, r.stdout
        for answer in ("y", "Y", "j", "J"):
            marker = os.path.join(placed, "own-change.txt")
            open(marker, "w").close()
            r = _run([repo], home, answer=answer + "\n")
            assert r.returncode == 0, f"{answer}: {r.stdout}"
            assert "Overwrite it? Your own changes will be lost. [y/N] " in r.stdout, r.stdout
            assert not os.path.exists(marker), f"{answer}: the folder was not replaced"
        for answer in ("n\n", "\n", None):
            open(marker, "w").close()
            r = _run([repo], home, answer=answer)
            assert r.returncode == 1, f"{answer!r}: exit {r.returncode}"
            assert "        Skipped." in r.stdout, r.stdout
            assert "Check the environment:" not in r.stdout, r.stdout
            assert os.path.exists(marker), f"{answer!r}: the folder was touched"


def _fake_repo(root):
    """A copy of install.sh with the skill next to it, plus a __pycache__
    in the skill, so the test can see that the copy leaves it out."""
    shutil.copy(INSTALL, os.path.join(root, "install.sh"))
    skill = os.path.join(root, "plugins", "archimate-kit", "skills", "view")
    shutil.copytree(SKILL, skill, ignore=shutil.ignore_patterns("__pycache__"))
    cache = os.path.join(skill, "scripts", "__pycache__")
    os.makedirs(cache)
    open(os.path.join(cache, "stale.pyc"), "w").close()
    return os.path.join(root, "install.sh")


def _pycache_dirs(folder):
    return [d for d, subs, _ in os.walk(folder) if os.path.basename(d) == "__pycache__"]


# A Markdown link [text](target): the target up to a space (a title) or ")".
MD_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
FENCE = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.M | re.S)
CODE_SPAN = re.compile(r"(`+)(?:(?!\1).)+?\1", re.S)


def _dead_links(folder):
    """Relative links in the .md files under `folder` that resolve to no file
    or folder, as `file: target`. Code blocks and code spans are examples,
    not links; web, mail and in-page links are not checked. A link that leaves
    `folder` counts as dead: the installed copy has nothing around it."""
    dead = []
    root = os.path.realpath(folder)
    for d, subs, files in os.walk(root):
        for name in files:
            if not name.endswith(".md"):
                continue
            path = os.path.join(d, name)
            with open(path, encoding="utf-8") as f:
                text = CODE_SPAN.sub("", FENCE.sub("", f.read()))
            for target in MD_LINK.findall(text):
                if re.match(r"[a-zA-Z][\w+.-]*:", target) or target.startswith("#"):
                    continue
                rel = target.split("#")[0]
                resolved = os.path.realpath(os.path.join(d, rel))
                inside = resolved == root or resolved.startswith(root + os.sep)
                if target.startswith("/") or not inside or not os.path.exists(resolved):
                    dead.append(f"{os.path.relpath(path, root)}: {target}")
    return dead


def test_dead_link_check_finds_a_dead_link():
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "references"))
        open(os.path.join(tmp, "other.md"), "w").close()
        with open(os.path.join(tmp, "references", "a.md"), "w", encoding="utf-8") as f:
            f.write("[ok](../other.md#part) [web](https://example.org) [here](#top)\n"
                    "`[code](missing-in-span.md)`\n```\n[block](missing-in-block.md)\n```\n"
                    "[gone](missing.md) [out](../../outside.md) [root](/abs.md)\n")
        assert _dead_links(tmp) == [os.path.join("references", "a.md") + ": " + t
                                    for t in ("missing.md", "../../outside.md", "/abs.md")], _dead_links(tmp)


def test_repo_install_in_a_fresh_git_repo():
    # The install a Copilot user makes, from the real skill, into a new repo;
    # a planted __pycache__ shows that the copy leaves it out.
    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        src = os.path.join(tmp, "src")
        os.makedirs(src)
        script = _fake_repo(src)
        repo = os.path.join(tmp, "project")
        home = os.path.join(tmp, "home")
        os.makedirs(repo)
        os.makedirs(home)
        if shutil.which("git"):
            subprocess.run(["git", "init", "-q", repo], check=True, capture_output=True)
        r = _run([repo], home, script=script)
        assert r.returncode == 0, r.stdout + r.stderr
        placed = os.path.join(repo, ".github", "skills", "archimate-view")
        assert sorted(os.listdir(os.path.join(repo, ".github", "skills"))) == ["archimate-view"]
        with open(os.path.join(placed, "SKILL.md"), encoding="utf-8") as f:
            frontmatter = f.read().split("\n---", 1)[0]
        assert "\nname: archimate-view\n" in frontmatter, frontmatter
        assert "name: view\n" not in frontmatter, "the copy keeps name: view"
        assert not _pycache_dirs(placed), _pycache_dirs(placed)
        source = os.path.join(src, "plugins", "archimate-kit", "skills", "view")

        def files(top):
            return sorted(os.path.relpath(os.path.join(d, n), top) for d, subs, names in os.walk(top)
                          if "__pycache__" not in d.split(os.sep) for n in names)
        assert files(placed) == files(source), "the copy misses or adds files"
        assert not _dead_links(placed), "dead links in the installed copy:\n  " + "\n  ".join(_dead_links(placed))


def test_personal_install_creates_copilot_skills():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        script = _fake_repo(tmp)
        home = os.path.join(tmp, "home")
        os.makedirs(home)
        r = _run([], home, script=script)
        assert r.returncode == 0, r.stdout + r.stderr
        assert r.stdout.splitlines()[0] == "Personal install — it will work in all your projects.", r.stdout
        placed = os.path.join(home, ".copilot", "skills", "archimate-view")
        assert f"ok      placed in {placed}" in r.stdout, r.stdout
        with open(os.path.join(placed, "SKILL.md"), encoding="utf-8") as f:
            assert "name: archimate-view\n" in f.read(), "the copy keeps name: view"
        assert not _pycache_dirs(placed), _pycache_dirs(placed)


def test_personal_install_first_existing_folder_wins():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        script = _fake_repo(tmp)
        home = os.path.join(tmp, "home")
        for d in (".agents", ".claude"):
            os.makedirs(os.path.join(home, d, "skills"))
        r = _run([], home, script=script)
        assert r.returncode == 0, r.stdout + r.stderr
        assert os.path.isfile(os.path.join(home, ".agents", "skills", "archimate-view", "SKILL.md")), r.stdout
        assert not os.path.exists(os.path.join(home, ".claude", "skills", "archimate-view")), r.stdout
        assert not os.path.exists(os.path.join(home, ".copilot")), r.stdout


def test_refuses_outside_the_repo():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        script = os.path.join(tmp, "install.sh")
        shutil.copy(INSTALL, script)
        home = os.path.join(tmp, "home")
        _skills(home, (".claude", "archimate-view"))
        expected = (f"ERROR   {tmp}/plugins/archimate-kit/skills/view/SKILL.md not found"
                    " — run this script from the repo.\n")
        for args in ([], ["--uninstall"]):
            r = _run(args, home, script=script)
            assert r.returncode == 2, f"{args}: exit {r.returncode}"
            assert r.stdout == expected, repr(r.stdout)
        assert os.path.isdir(os.path.join(home, ".claude", "skills", "archimate-view")), "--uninstall removed a folder"
        assert not os.path.exists(os.path.join(home, ".copilot")), "something was installed"


def test_missing_target_folder_stops_with_exit_2():
    with tempfile.TemporaryDirectory() as tmp:
        missing = os.path.join(tmp, "missing")
        r = _run([missing], tmp)
        assert r.returncode == 2, r.stdout
        assert r.stdout == f"ERROR   folder does not exist: {missing}\n", repr(r.stdout)


def main():
    if not shutil.which("bash"):
        print("bash not found: test skipped\n0 test(s) passed")
        return 0
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
