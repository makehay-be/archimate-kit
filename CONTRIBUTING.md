# Contributing to archimate-kit

Thanks for taking the time to contribute. Bug reports, fixes, new examples and
improvements to the documentation are all welcome.

Please read the [Code of Conduct](CODE_OF_CONDUCT.md) first. To report a
security issue, follow [SECURITY.md](SECURITY.md) instead of opening a public
issue.

## Before you start

- **Small fixes** (a typo, a clear bug with an obvious fix): open a pull request
  directly.
- **Anything larger** (new behavior, a change to the spec format, a change to
  the layout): open an issue first, so we can agree on the approach before you
  put in the work.

## Ground rules

- **Python standard library only.** The plugin must run on a bare Python
  installation, with no pip, no third-party packages and no network access.
  We can't accept contributions that add a dependency.
- **Supported Python versions.** The README lists the minimum version. CI tests
  against that version and against the latest release.
- **Output stays deterministic.** The same spec must produce the same output,
  byte for byte. Most tests rely on that.
- **License headers.** Every source file starts with an SPDX header:

  ```python
  # SPDX-License-Identifier: GPL-3.0-or-later
  # SPDX-FileCopyrightText: 2026 Your Name
  ```

- **English, American spelling** in code, comments and documentation (color,
  center, behavior).

## Running the tests

The tests are plain Python scripts, not a pytest suite. Run them from the
repository root. Each one exits with 0 when it passes:

```bash
python3 tests/test_<name>.py
```

To run them all:

```bash
for t in tests/test_*.py; do python3 "$t" || echo "FAILED: $t"; done
```

In addition to the individual tests, there is a regression set: one script
that runs every test plus the full pipeline on the bundled examples, and
compares the results with the expected values it contains. CI runs the full regression set
on every pull request, so you don't need to run it locally. It takes about
four minutes (`python3 tools/regression.py`); `--fast` skips the slowest parts
and takes about fifteen seconds.

If your change alters the generated output on purpose, say so in the pull
request and explain why. The tests compare diagrams against stored reference
files, so an intended change shows up as a failing test until those files are
updated.

## Making a pull request

- Keep each pull request focused on one change.
- Add or update a test for any change in behavior.
- Describe what changed and why in plain language. The maintainers keep a
  specification of the plugin's behavior up to date with OpenSpec. You don't
  need to know OpenSpec to contribute: a maintainer updates the specification
  in your pull request, before it is merged.
- A maintainer reviews every pull request and may ask for changes.

## Sign off your commits (DCO)

Every commit must carry a `Signed-off-by` line with your real name and email
address. Git adds it for you with `git commit -s`:

```text
Signed-off-by: Jane Doe <jane@example.com>
```

By signing off, you certify the
[Developer Certificate of Origin 1.1](https://developercertificate.org/): you
wrote the contribution, or otherwise have the right to submit it under the
project's license.

A check named `dco` runs on every pull request and fails if a commit lacks a
sign-off whose email matches the commit's author email (case doesn't matter).
Merge commits are skipped, and so are commits whose author email ends in
`[bot]@users.noreply.github.com` (bots such as Dependabot); that is a rule on
the email, not a verified identity. When it fails,
it lists each commit without a sign-off. Add the sign-off with
`git commit --amend -s` for the last commit, or `git rebase --signoff <base>`
for several, then push again. You can run the same check locally before you
push:

```bash
python3 tools/dco_check.py origin/main HEAD
```

## Copyright and license

The project's copyright is held by Make Hay BV. You keep the copyright on your
own contributions: you don't assign it to anyone. By contributing, you license
your contribution under the
[GNU General Public License v3.0 or later](LICENSE), the same license as the
rest of the project, and your sign-off certifies that you have the right to do
so.
