#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""export_public.py — the public tree as one commit without history.

Why this exists: the public repo starts from a filtered copy of this one, not
from its history. The history holds files that stay private, and a filter
that runs by hand is easy to get wrong. This script writes the tree of one
ref, minus the paths in `EXCLUDE`, into a fresh git repo with a single
commit and no remote. Push that repo yourself once it passes the gate.

    python3 tools/export_public.py <ref> <dest> --author "Name <email>" [--message <text>]

The commit takes its author and committer from `--author` and its date from
`<ref>`, in UTC. Nothing comes from the git config or environment of the
machine that runs it, so the same ref and author give the same commit.
`<dest>` must not exist yet, or be an empty folder. Exit 0 = exported,
1 = git failed or the commit does not hold exactly the kept files, 2 = a
usage error. Stdlib only, no network.
"""
import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone

# The paths that stay out of the public tree, each with its reason. A path
# that ends in `/` is a folder. Only paths go here, never names or content:
# this script ships.
EXCLUDE = [
    ("benchmarks/register.md",
     "maintainer-only working file: notes on the measurements; the public docs do not rely on them"),
    ("benchmarks/harness-runs.jsonl",
     "maintainer-only working file: the run log of the paid agent runs; `harness.py run` starts a new one"),
    ("openspec/changes/archive/",
     "maintainer-only working files: the archived changes; openspec/specs/ holds the current behavior"),
]

DEFAULT_MESSAGE = "archimate-kit: the public tree"
AUTHOR = re.compile(r"^([^<>]*\S)\s*<([^<>\s@]+@[^<>\s@]+)>$")


def _git(args, cwd, env=None, **kwargs):
    return subprocess.run(["git"] + args, cwd=cwd, capture_output=True, env=env, **kwargs)


def _kept(path):
    return not any(path == e or (e.endswith("/") and path.startswith(e)) for e, _ in EXCLUDE)


def _clean_env(name, email, date):
    """The environment for the commit: no git config and no GIT_* variable of the runner."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=email, GIT_AUTHOR_DATE=date,
               GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=email, GIT_COMMITTER_DATE=date)
    return env


def _extract(repo, ref, dest):
    archive = _git(["archive", "--format=tar", ref], repo)
    if archive.returncode != 0:
        raise RuntimeError(f"git archive {ref} failed: {archive.stderr.decode(errors='replace').strip()}")
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(dest, filter="data")
        else:                       # Python before 3.11.4: git archive writes no links out of the tree
            tar.extractall(dest)


def _remove(dest):
    """Remove each excluded path; return (removed, missing) as lists of (path, reason)."""
    removed, missing = [], []
    for path, reason in EXCLUDE:
        target = os.path.join(dest, *path.rstrip("/").split("/"))
        if path.endswith("/") and os.path.isdir(target):
            shutil.rmtree(target)
        elif not path.endswith("/") and os.path.isfile(target):
            os.remove(target)
        else:
            missing.append((path, reason))
            continue
        removed.append((path, reason))
        # git keeps no empty folder: drop the ones left behind, so the export looks like a clone
        parent = os.path.dirname(target)
        while parent != dest and not os.listdir(parent):
            os.rmdir(parent)
            parent = os.path.dirname(parent)
    return removed, missing


def _empty(dest, created):
    """Undo a half-written export: dest was new or empty before this run."""
    if created:
        shutil.rmtree(dest, ignore_errors=True)
    else:
        for name in os.listdir(dest):
            target = os.path.join(dest, name)
            if os.path.isdir(target) and not os.path.islink(target):
                shutil.rmtree(target, ignore_errors=True)
            else:
                os.remove(target)
    return not os.path.exists(dest) or not os.listdir(dest)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="export_public.py",
        description="Write the tree of <ref>, minus the excluded paths, as one commit in <dest>.")
    parser.add_argument("ref", help="the commit to export, such as main or HEAD")
    parser.add_argument("dest", help="a new or empty folder for the exported repo")
    parser.add_argument("--author", required=True,
                        help='author and committer of the commit, as "Name <email>"')
    parser.add_argument("--message", default=DEFAULT_MESSAGE, help="the commit message")
    args = parser.parse_args(argv)

    author = AUTHOR.match(args.author.strip())
    if not author:
        print(f'export_public.py: --author must look like "Name <email>", not {args.author!r}',
              file=sys.stderr)
        return 2
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dest = os.path.abspath(args.dest)
    if os.path.exists(dest) and (not os.path.isdir(dest) or os.listdir(dest)):
        print(f"export_public.py: {args.dest} exists and is not an empty folder", file=sys.stderr)
        return 2
    commit = _git(["rev-parse", "--verify", "--quiet", args.ref + "^{commit}"], repo, text=True)
    if commit.returncode != 0:
        print(f"export_public.py: unknown ref: {args.ref}", file=sys.stderr)
        return 2
    sha = commit.stdout.strip()
    stamp = _git(["log", "-1", "--format=%ct", sha], repo, text=True).stdout.strip()
    env = _clean_env(author.group(1), author.group(2), f"{stamp} +0000")
    tree = _git(["ls-tree", "-r", "-z", "--name-only", sha], repo, text=True).stdout
    expected = sorted(p for p in tree.split("\0") if p and _kept(p))

    created = not os.path.exists(dest)
    os.makedirs(dest, exist_ok=True)
    try:
        _extract(repo, sha, dest)
        removed, missing = _remove(dest)
        # no background maintenance and no signing: the repo is done when this script returns
        quiet = ["-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "commit.gpgsign=false",
                 "-c", f"user.name={author.group(1)}", "-c", f"user.email={author.group(2)}"]
        # -f: a tracked file that a .gitignore matches is still part of the tree
        for name, rest in (("init", ["-q", "-b", "main"]), ("add", ["-A", "-f"]),
                           ("commit", ["-q", "--no-verify", "-m", args.message])):
            result = _git(quiet + [name] + rest, dest, env=env, text=True)
            if result.returncode != 0:
                raise RuntimeError(f"git {name} failed: {result.stderr.strip()}")
        files = _git(["ls-files", "-z"], dest, env=env, text=True).stdout
        files = sorted(p for p in files.split("\0") if p)
        if files != expected:
            extra, lost = sorted(set(files) - set(expected)), sorted(set(expected) - set(files))
            raise RuntimeError(f"the commit does not hold exactly the kept files of {args.ref}: "
                               f"{len(lost)} missing {lost[:5]}, {len(extra)} extra {extra[:5]}")
    except (RuntimeError, OSError, tarfile.TarError) as e:
        print(f"export_public.py: {e}", file=sys.stderr)
        if _empty(dest, created):
            print(f"export_public.py: removed the half-written export in {args.dest}", file=sys.stderr)
        else:
            print(f"export_public.py: could not clean up; delete {dest} before you retry",
                  file=sys.stderr)
        return 1
    print(f"exported {args.ref} to {dest}: {len(files)} files in one commit, no remote")
    when = datetime.fromtimestamp(int(stamp), timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    print(f"  author and committer: {author.group(1)} <{author.group(2)}>, dated {when} UTC")
    for path, reason in removed:
        print(f"  excluded {path}: {reason}")
    for path, _reason in missing:
        print(f"  NOTE  {path} is not in {args.ref}; nothing to exclude")
    return 0


if __name__ == "__main__":
    sys.exit(main())
