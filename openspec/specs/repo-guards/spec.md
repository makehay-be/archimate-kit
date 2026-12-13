# repo-guards Specification

## Purpose
Guards keep the published repo clean and its pull requests honest. The leak check `tools/leak_check.py` rejects confidential or third-party content: internal names, private paths and notes. The bare check, `benchmarks/bench.py --bare-check` (formerly `metingen/meting.py --kaaltoets`), makes sure that specs which must stay bare (exercise and benchmark material) do not carry their answer in the spec or in the git history. Two tests guard the docs: `tests/test_backticks.py` makes sure the skill docs quote only output that the scripts actually print, and `tests/test_spec_citations.py` that every path, script and flag a spec cites exists. CI, `.github/workflows/ci.yml`, runs the regression suite, the manifest and OpenSpec validations, and a smoke test of each main mode (`tools/smoke.py`) on Linux, macOS and Windows; `tests/test_install.py` checks a fresh Copilot install. The performance gate, `tools/perf_compare.py`, blocks a change that makes the kit slower than its base, pushes a core doc over its reading limit, or leaves more layout findings; `.github/workflows/perf.yml` runs it on every pull request. While the repo is private, both workflows run only when started by hand.

## Requirements

### Requirement: The leak scan reads every text file under the root
`leak_check.py` SHALL scan every file under the given root whose extension (case ignored) is in `TEXT_EXT`, or that has no extension, including files in hidden folders and in `openspec/`, and SHALL take the root from the first argument, or else from the current folder. `TEXT_EXT` holds the text formats of the repo, `.svg` (visible text that ships in the plugin), `.puml`, and `.html` (visible text).

#### Scenario: Extensions and hidden folders
- **WHEN** `python3 tools/leak_check.py <root>` runs on a folder with `a.md`, `b.py`, `c.sh`, `d.json`, `e.txt`, `f.yml`, `g.yaml`, `h.toml`, a file without an extension, `L.PY`, `M.MD`, `.claude/o.md`, `p.svg`, `q.html` and `r.puml`, each with a reference to the source environment
- **THEN** the output reports `leak_check — 15 text files scanned` and a hit for each of those fifteen files

#### Scenario: Without an argument, the current folder is used
- **WHEN** `python3 <path>/leak_check.py` runs without an argument from a folder that holds a contaminated file
- **THEN** that folder is scanned and the hits show paths relative to it

### Requirement: The leak scan skips certain folders and files
`leak_check.py` SHALL skip the folders `.git`, `__pycache__`, `.venv` and `node_modules`; the file names in `IGNORE_FILES` in any folder (`settings.local.json`, and the `.git` file that a git worktree has in place of the folder); files whose extension is not in `TEXT_EXT` (such as `.png`); files that cannot be read as UTF-8; and, when the root holds `benchmarks/register.md` (only the private repo does) and the private pattern file ran with at least one pattern, the paths in the `EXCLUDE` list of `tools/export_public.py`, which there never reach the public tree (the list is imported, not copied). In another tree, or without private patterns, those paths are scanned: anyone can commit the marker file. Skipped files do not count toward the number of scanned files. When the scan left out such a path, a line `left out: <paths> (private: the public export excludes them)` comes before the `patterns:` line. The script itself is not skipped.

#### Scenario: Skipped locations that hold a reference
- **WHEN** a reference to the source environment appears in `.git/x.md`, `__pycache__/x.md`, `.venv/x.md`, `node_modules/x.md`, `sub/settings.local.json`, `j.png`, `k.css`, `runs.jsonl` and in a `.md` file with invalid UTF-8
- **THEN** `leak_check.py` reports no hit for any of those files and does not count them under `text files scanned`

#### Scenario: The .git file of a git worktree
- **WHEN** the root is a git worktree, whose `.git` is a file with one `gitdir:` line holding an absolute path in a home folder
- **THEN** `leak_check.py` does not report that line and does not count the file, so a clean worktree gives exit 0

#### Scenario: Another file name in the same folder is scanned
- **WHEN** a `settings.json` with a reference to the source environment sits next to `settings.local.json`
- **THEN** `leak_check.py` reports a hit for `settings.json`

#### Scenario: The paths the public export excludes
- **WHEN** the root is a private repo, the private pattern file ran, and a reference to the source environment appears in `benchmarks/register.md`, `benchmarks/harness-runs.jsonl` and `openspec/changes/archive/x/proposal.md`, and also in `openspec/changes/live/proposal.md`, next to the archive
- **THEN** `leak_check.py` reports a hit only for that last file, and the output has the line `left out: benchmarks/harness-runs.jsonl, benchmarks/register.md, openspec/changes/archive/ (private: the public export excludes them)`

#### Scenario: The same paths in another tree
- **WHEN** a tree without `benchmarks/register.md`, such as the public repo, holds `openspec/changes/archive/x/proposal.md` with a reference to the source environment
- **THEN** `leak_check.py` reports that line as a hit, with exit 1, and prints no `left out:` line

#### Scenario: The marker without private patterns
- **WHEN** a tree holds `benchmarks/register.md` and `openspec/changes/archive/x/proposal.md` with a reference to the source environment, and there is no private pattern file, or one that holds only comments
- **THEN** `leak_check.py` reports that line as a hit, with exit 1, and prints no `left out:` line

### Requirement: Hits are reported per line, with exit 1
`leak_check.py` SHALL show each hit as `  <path>:<line>  [<reason>]` with the line below it, stripped of leading and trailing whitespace and truncated to `FRAGMENT_WIDTH` characters; SHALL report a line at most once; and SHALL end with `N finding(s).` and exit 1.

#### Scenario: A contaminated repo
- **WHEN** `leak_check.py` scans the file `sub/n.md`, whose line 1 contains a reference to the source environment
- **THEN** the output contains `  sub/n.md:1  [<reason>]` followed by an indented line with the text of line 1
- **AND** the output ends with the two lines `1 finding(s). Remove them, or — if a hit does belong` and `here — add it to EXEMPTIONS with its reason.`
- **AND** the exit code is 1

#### Scenario: A line that matches two patterns
- **WHEN** one line contains both an absolute development path and language about the source environment
- **THEN** that line appears once in the output, under the reason of the first pattern in the list

#### Scenario: A long line
- **WHEN** a contaminated line, indented by four spaces, is longer than 110 characters
- **THEN** the output shows the first 110 characters of that line without its indentation

### Requirement: A clean repo gives exit 0
When there is no hit at all, `leak_check.py` SHALL show `leak_check — N text files scanned`, then a line `patterns: 4 structural, …` that says how many private patterns ran and from which file (the home folder shown as `~`), or that there was no private file, followed by a blank line and `clean: …`, and end with exit 0.

#### Scenario: Clean repo
- **WHEN** `python3 tools/leak_check.py .` runs on the repo, which holds no references to the source environment
- **THEN** the output starts with `leak_check — `, followed by the number of scanned files and `text files scanned`
- **AND** the next line starts with `patterns: 4 structural, `
- **AND** then comes `clean: no confidential or third-party content found.`
- **AND** the exit code is 0

### Requirement: An exemption exists only with a reason
`leak_check.py` SHALL NOT report a line that matches a recorded exemption as a hit, and every exemption in `EXEMPTIONS` SHALL carry a reason why the hit belongs, so that an exemption does not quietly become a loophole.

#### Scenario: The documentation of the embed syntax
- **WHEN** a text file contains the Obsidian embed syntax for an embedded SVG file with the placeholder `name.svg` (or `naam.svg`, as older documents spell it)
- **THEN** `leak_check.py` does not report that line, because it is a documented target environment and not a reference to the source environment

#### Scenario: The same syntax with another file name
- **WHEN** a text file contains the same embed syntax with a file name other than `name.svg` or `naam.svg`
- **THEN** `leak_check.py` does report that line, because the exemption covers only the placeholder

#### Scenario: Waypoint notation with placeholders
- **WHEN** a text file shows the field description of `route` with `x,y` as placeholders for the coordinate pairs in nested brackets
- **THEN** `leak_check.py` does not report that line, because it is JSON notation and not a wikilink

#### Scenario: Every exemption has a reason
- **WHEN** the list `EXEMPTIONS` in `tools/leak_check.py` is checked
- **THEN** each pattern has a reason, and a change that adds an exemption adds that reason on the same line (reviewable)

### Requirement: The bare check guards the corpus of bare specs
Without paths, `python3 benchmarks/bench.py --bare-check` SHALL check every spec in `benchmarks/*.json`, flag or not, plus each spec in the list `CORPUS` (the bundled examples and docs specs) whose bare flag `_bare` (in 0.x `_kaal`) has a truthy value, and show one line per spec: `  ok  <name>: 0 finding(s)` or `FAIL  <name>: N finding(s)`. A spec outside `benchmarks/` and `CORPUS` is checked only when named.

#### Scenario: All bare specs are bare
- **WHEN** `python3 benchmarks/bench.py --bare-check` runs on the repo
- **THEN** there are five lines `  ok  <spec>: 0 finding(s)`, for the four bench specs and the exercise spec `order-process.json`
- **AND** the exit code is 0

#### Scenario: The flag outside the corpus
- **WHEN** a spec elsewhere in the repo carries `"_bare": true` but is not in `CORPUS`
- **THEN** `python3 benchmarks/bench.py --bare-check` without paths does not check it

#### Scenario: Explicit paths
- **WHEN** `python3 benchmarks/bench.py --bare-check path/to/spec.json` runs
- **THEN** only that spec is checked

### Requirement: A bare spec carries no layout fields
The bare check SHALL report each layout field in a spec as ``LAYOUT      `<field>` on <where> — a bare spec carries no coordinates``: `pos`, `size`, `layout` and `gap` on an element, `route` and `anchor` on a relationship, and `layout`, `width` and `gap` on the spec itself. It SHALL NOT count the prose key `_layout` as a layout field.

#### Scenario: All fields present
- **WHEN** a spec has an element `a` with `pos`, `size`, `layout` and `gap`, a child `c` of `a` with `pos`, a relationship `a → b` with `route` and `anchor`, and `layout`, `width` and `gap` at spec level
- **THEN** the bare check reports 10 findings, among them ``LAYOUT      `pos` on a/c``, ``LAYOUT      `route` on a → b`` and ``LAYOUT      `width` on the spec itself``
- **AND** the output ends with `10 finding(s).` and the exit code is 1

#### Scenario: The prose key _layout
- **WHEN** a spec also has a `_layout` key with text, next to the fields above
- **THEN** that key does not count toward the findings

### Requirement: The check sees a diagram that was ever in git
For each spec, the bare check SHALL report when an `.svg` with the same base name was ever in the git history (`DIAGRAM … has been in the history`) or is in the index now (`DIAGRAM … is staged for commit`). It SHALL NOT count a purely local, untracked `.svg` next to the spec as an error.

#### Scenario: Diagram in the history
- **WHEN** `benchmarks/old.svg` was in an earlier commit and was deleted afterward
- **THEN** the bare check reports `DIAGRAM     benchmarks/old.svg has been in the history` for `old.json`, and the exit code is 1

#### Scenario: Diagram in the index
- **WHEN** `benchmarks/staged.svg` is in the index through `git add -f` but was never committed
- **THEN** the bare check reports `DIAGRAM     benchmarks/staged.svg is staged for commit — remove it from the index before you commit` for `staged.json`

#### Scenario: Local diagram next to the spec
- **WHEN** `benchmarks/clean.svg` exists but has never been in the index or the history
- **THEN** the bare check reports `0 finding(s)` for `clean.json`, and the exit code is 0

### Requirement: The check sees layout fields in an earlier commit
For each spec, the bare check SHALL go through the git history of the spec file and report that an earlier commit carried layout fields (`HISTORY     commit <sha8> carries N layout field(s) in this spec`), with at most one commit per spec.

#### Scenario: A layout field was once committed
- **WHEN** `benchmarks/hist.json` carried one `pos` field in an earlier commit and was made bare afterward
- **THEN** the bare check reports `HISTORY     commit <sha8> carries 1 layout field(s) in this spec — the answer is in the history and can no longer be removed`, with the first eight characters of the commit hash
- **AND** the exit code is 1, even though the spec on disk is bare

### Requirement: The bare check says so when git is unusable
When `git` cannot be used for the repo (no `git` on the PATH, or no git folder), the bare check SHALL print `NOTE: git is not usable here, so only the spec on disk was checked.` and `The history — the only contamination that cannot be undone — was NOT checked.` after the result lines, so that *could not be determined* never reads as *all clear*.

#### Scenario: No git on the PATH
- **WHEN** `python3 benchmarks/bench.py --bare-check` runs with a PATH that has no `git`
- **THEN** the result lines for the specs on disk come first
- **AND** both `NOTE` lines follow
- **AND** the exit code reflects the check on disk alone: 0 when no spec carries a layout field, 1 when at least one does (the `NOTE` lines then come before the closing `N finding(s).`)

### Requirement: A missing spec gives exit 2
When a given spec path does not exist, `python3 benchmarks/bench.py` SHALL print `not found: <path>` on stderr for each missing path and stop with exit 2 before any check or measurement runs.

#### Scenario: The path does not exist
- **WHEN** `python3 benchmarks/bench.py --bare-check benchmarks/missing.json` runs
- **THEN** stderr shows `not found: benchmarks/missing.json`
- **AND** the exit code is 2 and no check has run

### Requirement: The skill docs quote only output the scripts print
Whatever `SKILL.md` and `references/` quote between backticks as output (a label such as `GEOMETRY`, `RESULT` or `Metrics:`) SHALL appear as a whole word in the scripts' code or in any golden or example file, diagram or spec, and a 0.x label that 1.0 renamed (such as `UITKOMST`) SHALL no longer be quoted. `tests/test_backticks.py` checks this; what is not output (type names, file names, colors, the template labels of the closing block) is in the exemption list with a reason.

#### Scenario: The unchanged repo
- **WHEN** `python3 tests/test_backticks.py` runs
- **THEN** the exit code is 0

#### Scenario: A renamed label
- **WHEN** `SKILL.md` quotes `Meetregel:` between backticks
- **THEN** `tests/test_backticks.py` fails: `Meetregel:` is in the list of renamed labels, and the layout comment of `--embed` carries `Metrics:` too

#### Scenario: A label that no script prints
- **WHEN** a document quotes an uppercase label that appears in no script, golden or example and is not in the exemption list
- **THEN** `tests/test_backticks.py` fails and names that quote

### Requirement: The bare check follows a renamed spec through the history
When it goes through the history, the bare check SHALL also follow a spec's earlier names (`git log --follow`), so that a diagram or a layout field under the old name stays a finding after the spec is renamed, as with the bundled examples (`bestelproces.json` → `order-process.json`).

#### Scenario: A diagram under the old name
- **WHEN** `v/old.svg` was committed next to `v/old.json`, was deleted afterward, and `v/old.json` became `v/new.json` through `git mv`
- **THEN** the bare check reports `DIAGRAM     v/old.svg has been in the history` and `1 finding(s)` for `new.json`

#### Scenario: A layout field under the old name
- **WHEN** `v/old.json` carried a `pos` field in an earlier commit, was then made bare, and then became `v/new.json`
- **THEN** the bare check reports `HISTORY     commit <sha8> carries 1 layout field(s) in this spec` for `new.json`

#### Scenario: A renamed spec with a clean history
- **WHEN** a bare `v/old.json` with no diagram or layout field in its history became `v/new.json`
- **THEN** the bare check reports `  ok  new.json: 0 finding(s)`

### Requirement: Every path, script and flag a spec cites exists
`tests/test_spec_citations.py` SHALL check every backtick span in `openspec/specs/` and in the delta specs of the open changes, where an open change replaces the requirements it modifies, removes or renames. A cited path or script SHALL be tracked, a cited `--flag` SHALL be known to the code, and an old name SHALL stand only on a line that marks it as old or in a scenario. A name the repo once tracked SHALL count as stale, also in a scenario. The test SHALL exit 1 on a stale citation.

#### Scenario: A renamed file is still cited
- **WHEN** a file that a spec cites is renamed with `git mv` and the spec keeps the old name, also in a scenario or before a placeholder
- **THEN** `python3 tests/test_spec_citations.py` prints `<spec>:<line>: <span> — <kind> not found[ (<item>)]` for every such citation, and the exit code is 1

#### Scenario: An old flag in a requirement
- **WHEN** the text of a requirement cites `--archi --keten` on a line that does not say the flag is old
- **THEN** the test prints `<spec>:<line>: --archi --keten — flag is an old name (--keten)`, and the exit code is 1

### Requirement: CI runs the whole gate
`.github/workflows/ci.yml` SHALL run: `tools/regression.py` in `python:3.11-slim` and `python:3.15-slim` with the full git history, plus `benchmarks/harness.py static` on 3.15; the three manifest validations; the OpenSpec validation; and the smoke test on Linux, macOS and Windows. In a public repo every job SHALL run on each pull request and push to `main`; in a private repo, only when started by hand.

#### Scenario: A manual run in the private repo
- **WHEN** a maintainer starts `ci` by hand (`workflow_dispatch`) while the repo is private
- **THEN** all seven jobs run: `regression suite (Python 3.11)`, `regression suite (Python 3.15)`, the manifests, OpenSpec, and `smoke (ubuntu-24.04)`, `smoke (macos-latest)` and `smoke (windows-latest)`

#### Scenario: A pull request in the private repo
- **WHEN** a pull request is opened while the repo is private
- **THEN** every job of `ci` is skipped

### Requirement: The smoke test runs each main mode once
`tools/smoke.py` SHALL run `archimate-view.py` on a temporary copy of `order-process.json` with `--version`, `--doctor`, `--validate`, a render to a file, `--view --no-png`, `--embed` into an LF document, `--plantuml`, `--drawio` and `--archi`. It SHALL exit 0 only if `--doctor` gives 0 or 1, every other mode gives 0, no output holds a traceback, and every file written is non-empty and LF; otherwise exit 1.

#### Scenario: All modes work
- **WHEN** `python3 tools/smoke.py` runs on a machine without a rasterizer
- **THEN** it prints `ok    --doctor  exit 1` and `9 check(s) passed`, and the exit code is 0

#### Scenario: A mode fails
- **WHEN** one mode exits with an unexpected code, or writes no file or one with a CR
- **THEN** it prints `FAIL  <mode>` with the reason and the last lines of that mode's output, ends with `1 of 9 check(s) failed`, and the exit code is 1

### Requirement: The install test checks a fresh Copilot install
`tests/test_install.py` SHALL install the skill with `install.sh <path>` into a fresh git repo and fail unless `.github/skills/` there holds only `archimate-view`, whose `SKILL.md` says `name: archimate-view`, with the same files as the skill and no `__pycache__`, and unless every relative link in its `.md` files resolves inside the copy. Links in code are examples and SHALL not count. CI SHALL run the test on Linux and macOS.

#### Scenario: A link that leaves the skill
- **WHEN** a `.md` file in the skill links to a file outside the skill folder, or to a file that does not exist
- **THEN** the test fails and names the file and the link, as `references/notation.md: ../missing.md`

#### Scenario: A link inside a code span
- **WHEN** `procedure.md` shows the example `![title](name.svg)` between backticks
- **THEN** the test does not count it as a link

### Requirement: The performance gate compares base and head
`python3 tools/perf_compare.py BASE HEAD` SHALL take each side as a folder or a git ref and run both on the same specs: the union of both sides' examples and `benchmarks/bench-*.json`, where a spec that head removed is listed but not gated. It SHALL print a Markdown table with base, head and delta, then a verdict, and SHALL write nothing into either checkout. Exit 0 means pass.

#### Scenario: Identical checkouts
- **WHEN** `python3 tools/perf_compare.py <base> <head> --reps 2 --spec <head>/…/workflow.json` runs on two copies of the same plugin
- **THEN** the table holds the row `| findings: workflow.json | 0 | 0 | 0 |`, the verdict is `**Verdict: pass (exit 0)**`, and the exit code is 0

#### Scenario: A new spec and a removed one
- **WHEN** head adds a bench spec `bench-new.json`, which base cannot run and head runs slowly, and removes `generator-chain.json`
- **THEN** the table holds `| findings: bench-new.json | exit 2 | 0 |` and `| corpus: generator-chain.json | present | removed | not gated |`, and the exit code is 0

### Requirement: The gate blocks a slower head
Over the specs that run on both sides, the gate SHALL exit 1 when head's total of median `--view --no-png` times is more than 25% (`MAX_SLOWDOWN`) and at least 0.5 s (`MIN_SLOWDOWN_SECONDS`) slower, or when one spec whose base median is at least 1 s (`SPEC_FLOOR_SECONDS`) is more than 25% slower. Base and head SHALL run in turns. A call over 60 s (`CALL_TIMEOUT`) SHALL count as `timed out`, not as slow.

#### Scenario: A deliberate slowdown
- **WHEN** the head's `archimate-view.py` sleeps one second on every `--view` call
- **THEN** the verdict is `**Verdict: blocking (exit 1)**` with a line `- head is N% slower in total median script time (…)`, and the exit code is 1

#### Scenario: One spec is slower
- **WHEN** the same head runs with `--min-slowdown 100 --spec-floor 0`
- **THEN** the verdict holds `- workflow.json: head is N% slower (…)`, and the exit code is 1

### Requirement: The gate blocks a head over its reading budget
The gate SHALL load base's `tests/test_reading_budget.py` and measure both trees with it, a missing doc counting as 0 bytes. Head SHALL exceed no limit (the larger of `BUDGET` and `CEILING`): base's, or head's own where that is stricter. A limit head changed SHALL get a table row. Only when base has no such test SHALL head's apply. The bytes that `--start` and `--view` print SHALL be reported without a threshold.

#### Scenario: An inflated core doc
- **WHEN** a line of 2,000 characters is added to the head's `SKILL.md`
- **THEN** the verdict holds `- reading budget exceeded: SKILL.md <size> B > <limit> B` followed by the sums it pushes over, and the exit code is 1

#### Scenario: Head bends its own budget
- **WHEN** the same line is added and head's `test_reading_budget.py` raises every limit by 5,000 bytes, renames its keys, or is deleted
- **THEN** the verdict still holds `- reading budget exceeded: SKILL.md <size> B > <limit> B`, the exit code is 1, and a raised limit shows as `| reading limit: SKILL.md (B) | <limit> | <limit + 5,000> | +5,000 |`

### Requirement: The gate blocks more layout findings
Per spec, the findings SHALL be the counts on the `GEOMETRY`, `NESTING` (open) and `CANVAS` lines of `--view`. The gate SHALL exit 1 when head has more findings than base, when `--view` exits 1 on head and 0 on base, when head no longer prints a summary line that base prints, or when `--view`, `--start` or `--estimate` fails on head and not on base. A changed `Metrics:` line, or a failure on both sides, SHALL be a note.

#### Scenario: One extra finding
- **WHEN** the head's geometry check reports one extra finding on every spec
- **THEN** the verdict holds `- workflow.json: 1 finding(s) on head, 0 on base`, and the exit code is 1

#### Scenario: A finding hidden behind a changed summary line
- **WHEN** the head adds an off-canvas finding and prints its `CANVAS` line in other words
- **THEN** the verdict holds `- workflow.json: --view exits 1 on head, 0 on base` and `- workflow.json: head prints no CANVAS line, base does`, and the exit code is 1

#### Scenario: --start fails on head only
- **WHEN** the head's `archimate-view.py` exits 2 on `--start`
- **THEN** the verdict holds `- --start exit 2 on head, not on base`, and the exit code is 1

### Requirement: The gate reports its own errors apart from a verdict
The gate SHALL exit 2, without a table, on a usage error: a missing argument, `--reps` below 1, `--step-summary` without `$GITHUB_STEP_SUMMARY`, a side that is neither a folder nor a git ref or has no `archimate-view.py`, or a `--spec` that does not exist. It SHALL exit 3 when the gate itself breaks, and 143 on SIGTERM, after removing its worktrees and temporary folders.

#### Scenario: An unknown ref
- **WHEN** `python3 tools/perf_compare.py no-such-ref .` runs in the repo
- **THEN** stderr shows `perf_compare.py: base no-such-ref: neither a folder nor a git ref in <repo>`, and the exit code is 2

#### Scenario: The gate breaks
- **WHEN** `--output` names a folder
- **THEN** stderr starts with `perf_compare.py: the gate itself broke: `, and the exit code is 3

### Requirement: The workflow runs the base's gate on every pull request
`.github/workflows/perf.yml` SHALL run the gate on `pull_request` and `workflow_dispatch`, skipped while the repo is private unless started by hand, with the merge commit's first parent as the base and the base's copy of `perf_compare.py` as the gate (head's only when base has none). It SHALL write the report to the job summary and, for a pull request from the same repository, update one comment found by a hidden marker; only that job SHALL have `pull-requests: write`.

#### Scenario: A pull request from a fork
- **WHEN** the head of a pull request lives in a fork
- **THEN** the gate runs and writes the job summary, and the comment job is skipped

### Requirement: Named patterns come from a private file outside the repo
`leak_check.py` SHALL hold only structural patterns, which name nothing, and SHALL read the patterns that name the source environment from a private file: the file that `$LEAK_CHECK_PATTERNS` names, or else `~/.config/archimate-kit/leak-patterns.txt`. Each line is a reason in square brackets followed by a regular expression; blank lines and lines that start with `#` are skipped. The structural patterns come first. When the private file lies inside the scanned root, the script SHALL stop with exit 2: a copy in the tree would be committed, and published, with the names it guards. Inside means that one of the file's parent folders is the root, compared by device and inode, so a root spelled in another case or reached through a symlink counts too.

#### Scenario: A name from the private file
- **WHEN** the private file holds the line `[internal name] \bAcmeCorp\b` and a text file under the root contains `AcmeCorp`
- **THEN** `leak_check.py` reports that line with the reason `internal name`, and the exit code is 1

#### Scenario: Without the private file
- **WHEN** `$LEAK_CHECK_PATTERNS` is not set and `~/.config/archimate-kit/leak-patterns.txt` does not exist
- **THEN** only the structural patterns run, and the second line of the output is `patterns: 4 structural, no private pattern file at ~/.config/archimate-kit/leak-patterns.txt: only the structural patterns ran (set LEAK_CHECK_PATTERNS to use another file)`

#### Scenario: A named file that is missing or wrong
- **WHEN** `$LEAK_CHECK_PATTERNS` names a file that does not exist, or the file holds a line without a reason in square brackets or with a pattern that does not compile
- **THEN** stderr shows a line that starts with `leak_check: `, stdout is empty, and the exit code is 2

#### Scenario: The private file inside the root
- **WHEN** the private pattern file lies under the scanned root, named by `$LEAK_CHECK_PATTERNS` or at the default place because the root is the home folder
- **THEN** stderr shows a line that starts with `leak_check: ` and names the file, stdout is empty, and the exit code is 2
- **AND** the same holds when the root is given in another case on a case-insensitive file system, or through a symlink to the folder that holds the file

#### Scenario: The script names nothing
- **WHEN** `tools/leak_check.py` itself is scanned with a private file of dummy names
- **THEN** it holds only the four structural patterns, and it gives no hit

### Requirement: The export writes the public tree as one commit
`python3 tools/export_public.py <ref> <dest> --author "Name <email>"` SHALL write the tracked tree of `<ref>`, minus each path in its `EXCLUDE` list (each with a reason), into `<dest>` as a new git repo with one commit on `main`, without a remote or tags. Author and committer SHALL both be the `--author`, and both dates the commit date of `<ref>` with the offset `+0000`; the machine's git config and `GIT_*` variables SHALL NOT change the commit. It SHALL exit 2, writing nothing, when `--author` is missing or malformed, `<dest>` is not new or empty, or `<ref>` is unknown.

#### Scenario: Export of the branch tip
- **WHEN** `python3 tools/export_public.py HEAD <dest> --author "Test Person <test@example.invalid>"` runs with a new `<dest>`, while `GIT_AUTHOR_NAME` and `GIT_COMMITTER_NAME` hold another name
- **THEN** `<dest>` holds the files of `git ls-tree -r HEAD` without `benchmarks/register.md`, `benchmarks/harness-runs.jsonl` and `openspec/changes/archive/`, in one commit, and `git remote` there prints nothing
- **AND** author and committer of that commit are `Test Person <test@example.invalid>`, both dated with the commit time of `HEAD` and `+0000`
- **AND** the output lists one line `excluded <path>: <reason>` per excluded path that `HEAD` holds, and none for a path it does not hold, and the exit code is 0

#### Scenario: A missing or malformed author
- **WHEN** `--author` is missing, or is `Test Person`, `<test@example.invalid>`, `Test Person <no-at-sign>` or an empty string
- **THEN** the exit code is 2 and `<dest>` is not created

#### Scenario: A folder that is not empty
- **WHEN** `<dest>` already holds a file
- **THEN** stderr shows `export_public.py: <dest> exists and is not an empty folder`, and the exit code is 2

### Requirement: The export checks its commit and cleans up after a failure
After the commit, `export_public.py` SHALL compare the committed files with `git ls-tree -r <ref>` minus the excluded paths, so a tracked file that a `.gitignore` matches stays in the export. When git fails or the lists differ, it SHALL exit 1 after removing what it wrote to `<dest>`, or else name the folder to delete.

#### Scenario: A tracked file that a .gitignore matches
- **WHEN** the ref tracks `kept.log` and its `.gitignore` names `kept.log`
- **THEN** the export holds `kept.log`

### Requirement: In the private repo the regression run needs the private patterns
Step 4 of `tools/regression.py` runs `leak_check.py` on the repo. When `benchmarks/register.md` exists, which holds only in the private repo, that step SHALL fail unless the private pattern file ran with at least one pattern. In the public tree, without that file, the step SHALL pass on the structural patterns alone.

#### Scenario: A private run without the private file
- **WHEN** `tools/regression.py` runs in a clone that holds `benchmarks/register.md`, with no private pattern file
- **THEN** step 4 is red and its message names the private pattern file

#### Scenario: A private run with an empty pattern file
- **WHEN** `tools/regression.py` runs in a clone that holds `benchmarks/register.md`, and the private pattern file holds only comments, so the leak check reports `0 private pattern(s) from …`
- **THEN** step 4 is red

#### Scenario: The public tree without the private file
- **WHEN** `tools/regression.py` runs in the export, which has no `benchmarks/register.md`, with no private pattern file
- **THEN** step 4 is green and shows the `patterns: 4 structural, no private pattern file …` line

### Requirement: The leak scan recognizes confidential names and private references
`leak_check.py` SHALL report a line as a hit when it refers to the source environment, even without a path or brackets. Its structural patterns catch wikilinks, absolute paths in a home folder on macOS or Linux, and dated provenance claims and stated causes that open with a proper noun (in Dutch or English). The private pattern file adds the names to guard against: internal systems and documents, folders, notes and conventions, and any other confidential or third-party name.

#### Scenario: A wikilink or a bare note name
- **WHEN** a text file contains a wikilink (double square brackets around a note name), or a bare note, runbook or document name that a pattern in the private pattern file matches
- **THEN** `leak_check.py` reports that line as a hit, with exit 1

#### Scenario: An absolute path on a development machine
- **WHEN** a text file contains an absolute path that starts in a home folder on macOS (`/Users/<name>`) or Linux (`/home/<name>`), also with capitals in the user name, at the end of a line or followed by a slash or a space
- **THEN** `leak_check.py` reports that line as a hit, with exit 1

#### Scenario: A name from the private pattern file
- **WHEN** a text file contains a name that a pattern in the private pattern file matches
- **THEN** `leak_check.py` reports that line as a hit, with the reason from that file and exit 1

#### Scenario: A dated provenance claim or a stated cause with a proper noun
- **WHEN** a text file contains a sentence that gives a date and says for which external schema something was added (`Toegevoegd [op] <date> voor`, `Added [on] <date> for`), or a stated cause that opens with a hyphenated proper noun (after `Aanleiding:`, `Cause:` or `Reason:`)
- **THEN** `leak_check.py` reports that line as a hit, with exit 1

#### Scenario: A known false positive of the stated cause
- **WHEN** a line of ordinary prose opens with `Reason:` followed by a hyphenated term with a capital, such as a term that starts with `SVG-`
- **THEN** `leak_check.py` reports it as a stated cause, and the remedy is an exemption with its reason, not a narrower pattern

### Requirement: Every commit of a pull request is signed off by its author
`python3 tools/dco_check.py BASE HEAD` SHALL pass a commit in `BASE..HEAD` only when a `Signed-off-by` trailer carries the author's email, case ignored. It SHALL skip merges and exempt author emails ending in `[bot]@users.noreply.github.com`. It SHALL exit 0 if all pass, 1 naming each other commit and the fix, and 2 on a usage error, unknown ref or unreadable git output. `.github/workflows/dco.yml` SHALL run the base's copy (head's if none) as job `dco` on each pull request.

#### Scenario: Signed, bot and merge commits
- **WHEN** the range holds two commits signed off by their author, one by `dependabot[bot]` and one unsigned merge commit
- **THEN** the script prints `2 signed off, 1 merge(s) skipped, 1 by a bot; all pass`, and the exit code is 0

#### Scenario: A commit without a sign-off
- **WHEN** one commit in the range has no `Signed-off-by` trailer, or only one with another email
- **THEN** the script prints `1 without a sign-off by the author:`, that commit's short hash, subject and author, and how to fix it with `git commit --amend -s` or `git rebase --signoff`, and the exit code is 1

#### Scenario: A subject that imitates another commit
- **WHEN** the only commit in the range has no sign-off and a subject that holds the control characters `\x1f` and `\x1e` followed by fields of a bot commit
- **THEN** the script counts `1 commit(s)` and `0 by a bot`, names that commit with the escapes printed as text, and the exit code is 1

#### Scenario: An unknown ref
- **WHEN** `python3 tools/dco_check.py <base> no-such-ref` runs
- **THEN** stderr shows `dco_check.py: unknown commit: no-such-ref`, and the exit code is 2

#### Scenario: A pull request in the private repo
- **WHEN** a pull request is opened while the repo is private
- **THEN** the `dco` job is skipped
