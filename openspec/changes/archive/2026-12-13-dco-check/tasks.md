## 1. The check

- [x] 1.1 `tools/dco_check.py BASE HEAD`: signed-off, merge and bot commits pass, the rest are named with the fix; `tests/test_dco_check.py` on a temporary repo
- [x] 1.2 `.github/workflows/dco.yml`: job `dco` on `pull_request`, `contents: read`, full history, the base's copy of the script, skipped while the repo is private
- [x] 1.3 Review of #6: parse `git log -z` with NUL separators, check each hash and the count against `git rev-list --count` (exit 2, never a traceback); tests with `\x1f`/`\x1e` in a subject and with several sign-offs

## 2. Docs

- [x] 2.1 `CONTRIBUTING.md` (DCO section), `MAINTAINING.md` (CI and the test table) and `CHANGELOG.md` (Unreleased)

## 3. Gate

- [x] 3.1 `tools/regression.py` green

## Workflow follow-up

- Archive this change as the last commit of the PR, after the review is approved.
- No version bump: nothing under `plugins/archimate-kit/` changes.
