## Why

`CONTRIBUTING.md` asks every commit to carry a `Signed-off-by` trailer (the DCO), but nothing checks it: a maintainer has to spot a missing sign-off by hand. A check on every pull request makes the rule hold without that.

## What Changes

- New script `tools/dco_check.py BASE HEAD`: every commit in `BASE..HEAD` must carry a `Signed-off-by` trailer with the author's email (case ignored). Merge commits are skipped; a commit whose author email ends in `[bot]@users.noreply.github.com` is exempt (a rule on the email suffix, not a verified identity). It reads `git log -z` with NUL separators, which no commit message can hold, and checks each hash and the count against `git rev-list --count`. Exit 0 passes, 1 names each offending commit with the fix, 2 is a usage error, an unknown ref or git output of an unexpected shape, never a traceback.
- New workflow `.github/workflows/dco.yml` (job `dco`) on `pull_request`, with `contents: read`, runs the script on `base.sha..head.sha`. As in `perf.yml`, the script comes from the base, so a pull request that only edits the script does not change the verdict. The workflow file itself runs from the pull request, so a change to `.github/workflows/` can change what runs (`perf.yml` has the same property): such changes need review, and `dco` is meant to be a required check, set by the maintainer in a ruleset on `main`. Skipped while the repo is private, as in `ci.yml`.
- New test `tests/test_dco_check.py`; `tools/regression.py` picks it up by itself. `tests/test_spec_citations.py` lists the two git flags the spec quotes (`--amend`, `--signoff`) in `EXTERNAL`.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `repo-guards` (`openspec/specs/repo-guards/spec.md`): one ADDED requirement for the DCO check.

## Impact

- Scripts: `tools/dco_check.py` (new), `.github/workflows/dco.yml` (new), `tests/test_dco_check.py` (new), `tests/test_spec_citations.py` (`EXTERNAL`). No change to the plugin, its CLI, exit codes or spec fields.
- Docs: `CONTRIBUTING.md` (DCO section), `MAINTAINING.md` (CI and the test table), `CHANGELOG.md` (Unreleased).
- No version bump: nothing under `plugins/archimate-kit/` changes.
