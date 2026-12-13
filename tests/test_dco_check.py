#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_dco_check.py — the DCO check passes signed-off commits and names the rest.

Why this exists: `.github/workflows/dco.yml` blocks a pull request with a commit
that its author did not sign off, so `tools/dco_check.py` must be right both
ways: a red check on a good commit stops a contributor for nothing, and a green
one on a bad commit lets it in. These cases build a small git repo with signed,
unsigned, bot and merge commits and run the script on ranges of it.

    python3 tests/test_dco_check.py
"""
import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile

from paths import REPO  # noqa: E402

SCRIPT = os.path.join(REPO, "tools", "dco_check.py")
JANE = ("Jane Doe", "jane@example.invalid")
BOT = ("dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com")
# git reads no user or system config here: no hooks, templates or signing from the machine.
ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
           GIT_COMMITTER_NAME="Committer", GIT_COMMITTER_EMAIL="committer@example.invalid")


def _git(repo, *args, author=JANE):
    env = dict(ENV, GIT_AUTHOR_NAME=author[0], GIT_AUTHOR_EMAIL=author[1])
    return subprocess.run(["git", "-c", "commit.gpgsign=false", *args], cwd=repo, env=env,
                          capture_output=True, text=True, check=True).stdout.strip()


def _commit(repo, message, author=JANE):
    """An empty commit with this message; returns its hash."""
    _git(repo, "commit", "-q", "--allow-empty", "-m", message, author=author)
    return _git(repo, "rev-parse", "HEAD")


def _repo(t):
    repo = os.path.join(t, "repo")
    os.mkdir(repo)
    _git(repo, "init", "-q", "-b", "main")
    base = _commit(repo, "base, never checked")
    return repo, base


def _run(repo, *args):
    return subprocess.run([sys.executable, SCRIPT, *args], cwd=repo, env=ENV,
                          capture_output=True, text=True)


def _signed(subject, who=JANE, extra=""):
    return f"{subject}\n\nWhy.\n\n{extra}Signed-off-by: {who[0]} <{who[1]}>"


def test_signed_bot_and_merge_commits_pass():
    with tempfile.TemporaryDirectory() as t:
        repo, base = _repo(t)
        _commit(repo, _signed("signed", extra="Co-Authored-By: Helper <helper@example.invalid>\n"))
        _commit(repo, "Bump a dependency", author=BOT)
        _git(repo, "checkout", "-q", "-b", "side", base)
        _commit(repo, _signed("on the side"))
        _git(repo, "checkout", "-q", "main")
        _git(repo, "merge", "-q", "--no-ff", "--no-edit", "side")   # unsigned merge commit
        r = _run(repo, base, "HEAD")
        assert r.returncode == 0, r.stdout + r.stderr
        assert "4 commit(s)" in r.stdout and "2 signed off, 1 merge(s) skipped, 1 by a bot; all pass" \
            in r.stdout, r.stdout


def test_email_matches_without_regard_to_case():
    with tempfile.TemporaryDirectory() as t:
        repo, base = _repo(t)
        _commit(repo, _signed("upper case", who=("Jane Doe", "Jane@Example.INVALID")))
        r = _run(repo, base, "HEAD")
        assert r.returncode == 0, r.stdout + r.stderr


def test_unsigned_commit_is_named_with_the_fix():
    with tempfile.TemporaryDirectory() as t:
        repo, base = _repo(t)
        _commit(repo, _signed("fine"))
        bad = _commit(repo, "Forgot the sign-off\n\nSome body.")
        _commit(repo, _signed("also fine"))
        r = _run(repo, base, "HEAD")
        assert r.returncode == 1, r.stdout + r.stderr
        assert "1 without a sign-off by the author:" in r.stdout, r.stdout
        assert f"  {bad[:12]} Forgot the sign-off" in r.stdout, r.stdout
        assert "author: Jane Doe <jane@example.invalid>" in r.stdout, r.stdout
        assert "Signed-off-by: none" in r.stdout, r.stdout
        assert "git commit --amend -s" in r.stdout and f"git rebase --signoff {base[:12]}" \
            in r.stdout, r.stdout
        assert r.stdout.count("Forgot") == 1, r.stdout


def test_a_sign_off_by_someone_else_does_not_count():
    with tempfile.TemporaryDirectory() as t:
        repo, base = _repo(t)
        bad = _commit(repo, _signed("signed by another", who=("Max Other", "max@example.invalid")))
        r = _run(repo, base, "HEAD")
        assert r.returncode == 1, r.stdout + r.stderr
        assert bad[:12] in r.stdout and "Signed-off-by: Max Other <max@example.invalid>" \
            in r.stdout, r.stdout


def test_a_sign_off_outside_the_trailer_block_does_not_count():
    with tempfile.TemporaryDirectory() as t:
        repo, base = _repo(t)
        message = f"quoted\n\nSigned-off-by: {JANE[0]} <{JANE[1]}>\nis what we ask for.\n\nThe end."
        _commit(repo, message)
        r = _run(repo, base, "HEAD")
        assert r.returncode == 1, r.stdout + r.stderr


def test_a_lookalike_bot_is_not_exempt():
    with tempfile.TemporaryDirectory() as t:
        repo, base = _repo(t)
        _commit(repo, "not a bot", author=("robot", "robot[bot]@example.invalid"))
        r = _run(repo, base, "HEAD")
        assert r.returncode == 1, r.stdout + r.stderr


def test_a_subject_cannot_invent_a_commit():
    """The separators of the old parser in a subject: one bare commit stays one commit."""
    fake = f"innocent\x1fEve <eve@example.invalid>\x1ea\x1fp\x1fn\x1f{BOT[1]}\x1fs"
    with tempfile.TemporaryDirectory() as t:
        repo, base = _repo(t)
        bad = _commit(repo, fake)
        r = _run(repo, base, "HEAD")
        assert r.returncode == 1, r.stdout + r.stderr
        assert "1 commit(s)" in r.stdout and "0 by a bot" in r.stdout, r.stdout
        assert "Traceback" not in r.stdout + r.stderr, r.stderr
        # printed with escapes: a message cannot start a line of its own
        assert f"  {bad[:12]} innocent\\x1fEve" in r.stdout and "\x1f" not in r.stdout, r.stdout


def test_one_separator_character_alone():
    with tempfile.TemporaryDirectory() as t:
        repo, base = _repo(t)
        for char in ("\x1f", "\x1e"):
            _commit(repo, _signed(f"signed{char}subject"))
            r = _run(repo, base, "HEAD")
            assert r.returncode == 0 and "Traceback" not in r.stderr, (char, r.stdout + r.stderr)
            _commit(repo, f"unsigned{char}subject")
            r = _run(repo, base, "HEAD")
            assert r.returncode == 1 and "Traceback" not in r.stderr, (char, r.stdout + r.stderr)
            base = _git(repo, "rev-parse", "HEAD")


def test_several_sign_offs_one_by_the_author():
    others = "Signed-off-by: Max Other <max@example.invalid>\nSigned-off-by: Ann Third <ann@example.invalid>\n"
    with tempfile.TemporaryDirectory() as t:
        repo, base = _repo(t)
        _commit(repo, _signed("three sign-offs", extra=others))
        r = _run(repo, base, "HEAD")
        assert r.returncode == 0, r.stdout + r.stderr
        bad = _commit(repo, f"two sign-offs, neither by the author\n\n{others}".rstrip())
        r = _run(repo, base, "HEAD")
        assert r.returncode == 1 and bad[:12] in r.stdout, r.stdout + r.stderr
        assert ("Signed-off-by: Max Other <max@example.invalid>; Ann Third <ann@example.invalid>"
                in r.stdout), r.stdout


def test_git_output_of_an_unexpected_shape_is_exit_2():
    spec = importlib.util.spec_from_file_location("dco_check", SCRIPT)
    dco = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dco)
    sha = "a" * 40
    good = f"{sha}\0\0Jane\0jane@example.invalid\0s\0Jane <jane@example.invalid>\0"
    assert len(dco.parse(good, "1")) == 1
    for out, count, message in ((good, "2", "git rev-list --count '2'"),
                                (good[:-1] + "\0extra\0", "1", "not a multiple of 6"),
                                (good.replace(sha, "not-a-hash"), "1", "not 40 hex characters"),
                                (good.replace("\0\0", f"\0{'b' * 39}\0", 1), "1", "not 40 hex")):
        try:
            dco.parse(out, count)
        except dco.UsageError as e:
            assert message in str(e), (message, str(e))
        else:
            raise AssertionError(f"no error for {out!r}")
    # anything else that goes wrong is exit 2 with one line, not a traceback
    dco.main = lambda argv: 1 / 0
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        assert dco.run([]) == 2
    assert err.getvalue() == "dco_check.py: the check itself broke: ZeroDivisionError: division by zero\n", \
        err.getvalue()


def test_empty_range_passes():
    with tempfile.TemporaryDirectory() as t:
        repo, base = _repo(t)
        r = _run(repo, base, base)
        assert r.returncode == 0 and "0 commit(s)" in r.stdout, r.stdout + r.stderr


def test_usage_errors_exit_2():
    with tempfile.TemporaryDirectory() as t:
        repo, base = _repo(t)
        for args in ((), (base,), (base, "HEAD", "extra")):
            r = _run(repo, *args)
            assert r.returncode == 2 and "usage:" in r.stderr, (args, r.stderr)
        r = _run(repo, base, "no-such-ref")
        assert r.returncode == 2 and "unknown commit: no-such-ref" in r.stderr, r.stderr
        r = _run(repo, "--all", "HEAD")
        assert r.returncode == 2 and "not a ref: --all" in r.stderr, r.stderr
        r = _run(t, base, "HEAD")   # not a git repo
        assert r.returncode == 2, r.stdout + r.stderr


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
