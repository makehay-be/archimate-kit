# archimate-kit — working agreements

Claude Code plugin: ArchiMate views as generated SVG from a JSON spec. Python 3 standard library only, no network. Everything is in English: code, docs, specs, OpenSpec proposals, designs and tasks, commit messages and pull requests. `MAINTAINING.md` is the maintenance guide; this file only records the working agreements.

## Where you work
- Always in a **fresh clone** of `github.com/makehay-be/archimate-kit`, on a branch of your own, with a pull request to `main`. A ruleset on `main` enforces this: no direct push, no force push, no deletion, merge commits only, and every required check green (the CI jobs, `perf_compare.py` and `dco`).
- Never patch the installed plugin (the marketplace copy or the plugin cache under `~/.claude/plugins/`), and never reuse an older local clone without fetching first. The installed copy picks up changes through the normal plugin update.

## How we work (OpenSpec)
- `openspec/specs/` describes the **current** behavior, per capability. The code wins over README, MAINTAINING.md and `docs/`: read the script and run the command before you copy a number or exit code. If a document disagrees, make that a task.
- Every change in behavior goes through a change: `/opsx:propose` → `/opsx:apply` → `/opsx:archive` (CLI: `openspec list`, `openspec show <id>`, `openspec validate --all --strict`). Docs only, or corrected numbers: `skip_specs: true`.
- `openspec/config.yaml` holds the context and the rules per artifact; read it before you draft a change.
- Archive as the last commit in the same PR, after the review is approved.

## Size and pace
- A change is as light as the work allows. As a guide: a proposal of one page at most, delta specs only for behavior a user or agent notices, at most ten tasks, and a design document only for a real trade-off.
- Exploratory work (layout, heuristics, algorithms) may start as an experiment on a branch. It is measured with a deterministic metric, such as the baseline (column `bare`) of `benchmarks/bench.py`, with the regression suite as a safety net. The change then records what works.
- Agent measurements with the harness (`benchmarks/harness.py`) count against the usage limit. Run them only for a release, or when no deterministic metric can show the effect. Reuse existing runs as a starting point. We show cost and time as a median with a range; we judge quality per run on the result, not as a pass rate over a small n.

## Regression suite (required)
- Before archive, `python3 tools/regression.py` runs green (the full suite, not `--fast`). In `tasks.md` that is one task; the script is the source of the expected values, and MAINTAINING.md ("Before you change anything") says what it covers. CI runs the same suite on every PR, on 3.11 and 3.15, as a required check. Run it locally too before you push (`uv run --python 3.11 python tools/regression.py`, and the same for 3.15), and put the result in the PR description.
- Tests are standalone scripts: `python3 tests/test_*.py` from the repo root (no pytest). The plugin itself is in `plugins/archimate-kit/` (skill `view`); the marketplace in `.claude-plugin/marketplace.json` points to it.
- The nesting table has one source: `archimate_kit/data/notation-rules.json` (loaded as `NESTING_RULES`). The tables in `references/notation-rules.md` are generated: change the data and run `python3 tools/gen_rules_md.py`; `test_rules_md.py` checks that they are up to date. (The former twins are gone: the diagram width is one constant, `MAX_WIDTH` in `archimate_kit/constants.py`, and `doctor.sh` is a thin wrapper around `archimate-view.py --doctor`.)
- Bare specs (`order-process.json`, `benchmarks/bench-*.json`) stay bare: run `python3 benchmarks/bench.py --bare-check` before every commit.

## Before every push
- `python3 tools/leak_check.py .` must exit 0, with your private pattern file present (`$LEAK_CHECK_PATTERNS`, or `~/.config/archimate-kit/leak-patterns.txt`): without it, only the structural patterns run, and the report says so. No content from the source environment in code, docs, specs or changes (not under `openspec/` and `.claude/` either): no internal names, paths, or client or project data. Examples are generic or use the bundled specs.
- A name you guard against goes in the private pattern file, never in the repo. A new exemption in the leak check always gets a reason.
- This repo is public, and the work happens here. Its first commit was an export of an earlier private repo (`tools/export_public.py`, see MAINTAINING.md, "The public tree"); nothing private is brought back in. Commit as the GitHub noreply address, never a private email.
- `source: "./plugins/archimate-kit"` in `marketplace.json`: only that folder ends up in users' plugin cache. The marketplace clone (`/plugin marketplace add`) does hold the whole repo, including `openspec/`, `.claude/` and this file. Write nothing that must not ship.

## Release
- The version in `plugins/archimate-kit/.claude-plugin/plugin.json` == the git tag `archimate-kit--vX.Y.Z`. The 1.0.0 bump came with the publication PR. From 1.0.0 on, bump the version in a release PR, and tag only after its merge, on a clean `main`.
- Validate: `claude plugin validate . --strict` (covers marketplace.json only), `claude plugin validate plugins/archimate-kit/.claude-plugin/plugin.json --strict`, `claude plugin validate plugins/archimate-kit/skills --strict`.
- Tag: `claude plugin tag plugins/archimate-kit --dry-run`, then `claude plugin tag plugins/archimate-kit`. No `-f`.

## Commits
- In English; a short subject line, the why in the body. Stage by path, no `git add -A`. No force push on `main` (the repo is a marketplace).
- Every commit carries a `Signed-off-by` line with the author's email: `git commit -s`. The required `dco` check fails a PR with a commit without one (CONTRIBUTING.md, "Sign off your commits (DCO)"). Check before you push with `python3 tools/dco_check.py origin/main HEAD`; to fix a branch, run `git rebase --signoff origin/main` and force-push that branch (never `main`).
