#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""dco_check.py — is every commit of a pull request signed off by its author?

CONTRIBUTING.md asks every commit to carry a `Signed-off-by` trailer (the
Developer Certificate of Origin). This script checks the commits in a range,
the way `.github/workflows/dco.yml` calls it on a pull request:

    python3 tools/dco_check.py BASE HEAD

It runs `git` in the current folder and checks every commit in `BASE..HEAD`.
A commit passes when one of its `Signed-off-by` trailers carries the author's
email (compared without regard to case). Merge commits are skipped, and so are
commits by a bot, whose author email ends in `[bot]@users.noreply.github.com`
(such as Dependabot).

Exit 0 = every commit passes (an empty range too). Exit 1 = at least one does
not: the report names each one and says how to fix it. Exit 2 = a usage error,
an unknown ref, or no usable git. Stdlib only, no network.
"""
import re
import subprocess
import sys

NAME = "dco_check.py"
BOT_SUFFIX = "[bot]@users.noreply.github.com"
# One record per commit: hash, parents, author name, author email, subject, and the
# values of the Signed-off-by trailers. git parses the trailers itself: only the
# last paragraph of the message counts, and the key is matched without regard to case.
FIELD, RECORD = "\x1f", "\x1e"
FORMAT = FIELD.join(("%H", "%P", "%an", "%ae", "%s",
                     "%(trailers:key=Signed-off-by,valueonly,unfold,separator=%x1d)")) + RECORD
EMAIL = re.compile(r"<([^<>]*)>\s*$")

FIX = """\
How to fix: sign off every commit with the author's name and email
(git config user.name and user.email must match the commit author), then push again:
  only the last commit:        git commit --amend -s --no-edit
  every commit of the branch:  git rebase --signoff {base}
A rebase rewrites the branch, so the push needs --force-with-lease.
See CONTRIBUTING.md, "Sign off your commits (DCO)"."""


class UsageError(Exception):
    pass


def _git(*args):
    try:
        r = subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
    except OSError as e:
        raise UsageError(f"cannot run git: {e}") from e
    if r.returncode != 0:
        raise UsageError((r.stderr.strip() or r.stdout.strip() or f"git {args[0]} failed")
                         .splitlines()[-1])
    return r.stdout


def commits(base, head):
    """The commits in `base..head`, oldest first, as dicts."""
    for ref in (base, head):
        if ref.startswith("-"):
            raise UsageError(f"not a ref: {ref}")
        try:
            _git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        except UsageError:
            raise UsageError(f"unknown commit: {ref}") from None
    out = _git("log", "--reverse", f"--format={FORMAT}", f"{base}..{head}", "--")
    result = []
    for record in out.split(RECORD):
        record = record.strip("\n")
        if not record:
            continue
        sha, parents, name, email, subject, trailers = record.split(FIELD)
        result.append({"sha": sha, "parents": parents.split(), "name": name, "email": email,
                       "subject": subject,
                       "signoffs": [t.strip() for t in trailers.split("\x1d") if t.strip()]})
    return result


def verdict(commit):
    """'merge', 'bot', 'ok' or 'missing'."""
    if len(commit["parents"]) > 1:
        return "merge"
    email = commit["email"].strip().lower()
    if email.endswith(BOT_SUFFIX):
        return "bot"
    for value in commit["signoffs"]:
        m = EMAIL.search(value)
        if m and m.group(1).strip().lower() == email:
            return "ok"
    return "missing"


def main(argv):
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__.strip())
        return 0
    if len(argv) != 2:
        print(f"{NAME}: usage: python3 tools/dco_check.py BASE HEAD", file=sys.stderr)
        return 2
    base, head = argv
    try:
        found = commits(base, head)
    except UsageError as e:
        print(f"{NAME}: {e}", file=sys.stderr)
        return 2
    counts = {"ok": 0, "merge": 0, "bot": 0, "missing": 0}
    bad = []
    for c in found:
        v = verdict(c)
        counts[v] += 1
        if v == "missing":
            bad.append(c)
    summary = (f"{len(found)} commit(s) in {base[:12]}..{head[:12]}: {counts['ok']} signed off, "
               f"{counts['merge']} merge(s) skipped, {counts['bot']} by a bot")
    if not bad:
        print(f"{NAME}: {summary}; all pass")
        return 0
    print(f"{NAME}: {summary}; {len(bad)} without a sign-off by the author:")
    for c in bad:
        have = "; ".join(c["signoffs"]) or "none"
        print(f"  {c['sha'][:12]} {c['subject']}")
        print(f"      author: {c['name']} <{c['email']}>")
        print(f"      Signed-off-by: {have}")
    print()
    print(FIX.format(base=base[:12]))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
