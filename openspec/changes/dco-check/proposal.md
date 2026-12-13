## Why

`CONTRIBUTING.md` asks every commit to carry a `Signed-off-by` trailer (the DCO), but nothing checks it: a maintainer has to spot a missing sign-off by hand. A check on every pull request makes the rule hold without that.

## What Changes

- New script `tools/dco_check.py BASE HEAD`: every commit in `BASE..HEAD` must carry a `Signed-off-by` trailer with the author's email (case ignored). Merge commits are skipped; commits by a bot (author email ending in `[bot]@users.noreply.github.com`) are exempt. Exit 0 passes, 1 names each offending commit with the fix, 2 is a usage error or unknown ref.
- New workflow `.github/workflows/dco.yml` (job `dco`) on `pull_request`, with `contents: read`, runs the script on `base.sha..head.sha`. As in `perf.yml`, the base's copy of the script judges, so a pull request cannot loosen it; skipped while the repo is private, as in `ci.yml`.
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
