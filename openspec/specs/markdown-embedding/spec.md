# markdown-embedding Specification

## Purpose
The last step of the workflow: putting the approved diagram, with its intro, layout comment, legend, provenance and key points, into the target document with `--embed`. A script does this work instead of the agent, and it refuses when the diagram does not match the spec.

## Requirements

### Requirement: --embed writes the six parts into the target document
`archimate-view.py spec.json target.md --embed` SHALL write the six parts of procedure §8 into `target.md`, between the markers `<!-- archimate-kit: <basename> -->` and `<!-- /archimate-kit: <basename> -->`:
1. `_intro` from the spec, or else `desc`;
2. the diagram `<basename>.svg` as an embedded file;
3. `<!-- layout: … -->` with `_layout` and the `Metrics:` line;
4. the legend line from `--legend`, prefixed with `> `;
5. the provenance line, which starts with `*Generated from`;
6. `_key_points` from the spec, as a list, only if the spec has them.

Without `_intro` or `desc` it SHALL refuse with exit 2.

An existing block SHALL be replaced; otherwise the block SHALL go at the end. The rest of the document SHALL stay unchanged.

#### Scenario: First embed in Markdown
- **WHEN** `spec.json` has `_intro` and two `_key_points`, `spec.svg` is next to it, and `target.md` has no block
- **THEN** `target.md` ends with the block holding the six parts in that order, with the diagram as `![<title>](spec.svg)`
- **AND** the text of `target.md` before the block is unchanged

#### Scenario: Short form, without intro or key points
- **WHEN** `spec.json` has only `title` and `desc`, without `_intro` and `_key_points`, and `spec.svg` is next to it
- **THEN** the block starts with `desc`, followed by the diagram, the layout comment, the legend line and the provenance line, with no list
- **AND** the second line of stdout reports `0 key points`

#### Scenario: Embedding again replaces the block
- **WHEN** `--embed` runs a second time after a change to `_key_points`
- **THEN** `target.md` has exactly one block for `spec`, with the new key points

#### Scenario: Obsidian
- **WHEN** there is a `.obsidian` folder in the folder of `target.md` or above it
- **THEN** the diagram uses the Obsidian embed syntax (a `!` and double square brackets around `spec.svg`), as procedure §8 shows it

### Requirement: --embed comes after the diagram
`--embed` SHALL refuse with exit code 2 and a message that names `--view` when `<basename>.svg` is not next to the spec or is not byte-identical to a fresh render of the spec. A change to a `_` field (such as `_key_points`) after the diagram does not change the render and SHALL therefore not cause a refusal.

#### Scenario: No diagram
- **WHEN** `--embed` runs for a spec with no `.svg` next to it
- **THEN** the exit code is 2, stderr contains `run --view first`, and `target.md` is unchanged

#### Scenario: A diagram that does not match the spec
- **WHEN** the `.svg` next to the spec is not byte-identical to a fresh render of the spec
- **THEN** the exit code is 2, stderr contains `run --view first`, and `target.md` is unchanged

### Requirement: --estimate gives the expected time
`archimate-view.py --estimate source` SHALL give the expected time to the diagram, `ESTIMATE_FIXED` plus the share of `ESTIMATE_DIAGRAM` − `ESTIMATE_FIXED` the source has per `BENCH_WORDS` words, and to embedding, `ESTIMATE_EMBED` more, each rounded to `ESTIMATE_STEP` s, in the form `expected: ~<n> s to the diagram, ~<m> s to embedding`. `ESTIMATE_DIAGRAM` and `ESTIMATE_EMBED` are the turn medians of the English baseline on the text bench, measured with `benchmarks/harness.py`; `ESTIMATE_FIXED` is not measured.

#### Scenario: The text bench
- **WHEN** `--estimate benchmarks/bench-text.md` runs
- **THEN** stdout is `expected: ~20 s to the diagram, ~25 s to embedding`, the medians of the English baseline rounded to `ESTIMATE_STEP`

### Requirement: --view and --embed show progress
The output of `--view` and `--embed` SHALL start with a progress bar of `BAR_WIDTH` characters (`▓` done, `░` to go) and the time remaining, `ESTIMATE_AFTER_DIAGRAM` after a green diagram (not measured). After a green diagram, the `--view` line SHALL end with ` · stop now: show the diagram, --embed only after confirmation`. With a valid start clock, `--view` SHALL add the elapsed time before that hint, and `--embed` SHALL write `embedded after <n> s · expected ~<m> s`.

#### Scenario: After a green diagram
- **WHEN** `--view` ends with exit 0
- **THEN** stdout starts with a line of ten characters from `▓` and `░`, followed by `diagram ready · ~`, as in `▓▓▓▓▓▓░░░░ diagram ready · ~5 s to the review gate`
- **AND** that line ends with ` · stop now: show the diagram, --embed only after confirmation`

#### Scenario: With a start clock
- **WHEN** `--estimate` ran in the same working directory less than `CLOCK_MAX_AGE` (30 minutes) ago
- **THEN** the first line of `--view` has `· <n> s elapsed (expected ~<m> s to the diagram)`, before the hint about the review gate
- **AND** stdout of `--embed` starts with `▓▓▓▓▓▓▓▓▓▓ embedded after <n> s · expected ~<m> s`

#### Scenario: Without a valid start clock
- **WHEN** the working directory has no start clock, or one older than 30 minutes
- **THEN** stdout of `--embed` starts with `▓▓▓▓▓▓▓▓▓▓ embedded · done`

### Requirement: --estimate sets a start clock
Besides the estimate, `archimate-view.py --estimate source` SHALL save a start clock for the current working directory in the system temp directory, with the time and the two estimated times, so that `--view` and `--embed` in the same working directory can show the elapsed time. If the clock cannot be written, the estimate SHALL still appear.

#### Scenario: Clock set
- **WHEN** `--estimate benchmarks/bench-text.md` runs in a working directory
- **THEN** the temp directory has a file `archimate-kit-clock-<key>.json` for that working directory
- **AND** stdout is `expected: ~<n> s to the diagram, ~<m> s to embedding`

### Requirement: --start gives everything needed before modeling in one call
`archimate-view.py --start source` SHALL give in one output: a `START` line with the estimate from `--estimate` (setting the start clock as it does), an `ENVIRONMENT` line with the `RESULT` line of `--doctor`, a `WARNING` line for each old `archimate-svg` install, as with `--doctor`, a `HOUSE RULES` block with the path and the full content of `.archimate-kit/house-rules.md` or `none`, and a `TYPES` block with the output of `--types`. It SHALL exit 0, even when the environment check cannot run.

#### Scenario: Without house rules
- **WHEN** `--start source.md` runs in a working directory with no house rules above it
- **THEN** stdout starts with `START       expected: ~`, followed by a line that starts with `ENVIRONMENT ` and a line `HOUSE RULES none — the defaults of references/procedure.md §8`
- **AND** then comes the `TYPES` block, with `Strategy_Capability` among others

#### Scenario: With house rules
- **WHEN** `.archimate-kit/house-rules.md` is in a parent folder
- **THEN** the `HOUSE RULES` line names the path, followed by the full content of the file

#### Scenario: An old install
- **WHEN** `--start source.md` runs with a `HOME` in which `~/.copilot/skills/archimate-svg` exists
- **THEN** after the `ENVIRONMENT` line there is a line `WARNING     old archimate-svg install at <home>/.copilot/skills/archimate-svg: delete this folder`
- **AND** the exit code is 0

### Requirement: --embed needs a spec and a target document
`--embed` SHALL give exit 2 with a usage message if it does not get two paths or if the first path does not end in `.json`.

#### Scenario: No target document
- **WHEN** `python3 archimate-view.py spec.json --embed` runs
- **THEN** the exit code is 2 and stderr has `ERROR       command line: --embed needs a spec and a target document. Usage: archimate-view.py spec.json target.md --embed`

### Requirement: --embed writes only into an existing target document
If the target document does not exist, `--embed` SHALL create nothing and stop with exit 2 and an `ERROR` line that names the document.

#### Scenario: Missing document
- **WHEN** `spec.svg` is next to the spec and `python3 archimate-view.py spec.json missing.md --embed` runs
- **THEN** the exit code is 2 and stderr has `ERROR       missing.md: the target document does not exist`

### Requirement: --estimate without a readable source uses the median of the text bench
If `--estimate` gets no source, or a source that cannot be read as a file, it SHALL use the median of the text bench and say so in the line, with exit 0.

#### Scenario: No source, or a missing one
- **WHEN** `python3 archimate-view.py --estimate` or `python3 archimate-view.py --estimate nope.md` runs
- **THEN** the exit code is 0 and stdout is `expected: ~20 s to the diagram, ~25 s to embedding (source not read: median of the text bench)`

### Requirement: --estimate counts the whole file, even with a #heading
`--estimate` SHALL read a source of the form `file#heading` as the whole file: the heading does not limit the count.

#### Scenario: Source with a heading
- **WHEN** `big.md` has 526 words and `python3 archimate-view.py --estimate 'big.md#Some heading'` runs
- **THEN** stdout is `expected: ~30 s to the diagram, ~35 s to embedding`, the same as for `--estimate big.md`

### Requirement: An unreadable start clock gives no elapsed time
If the clock file of `--estimate` is not valid JSON, the progress line of `--view` and `--embed` SHALL show no elapsed time, not even from an old clock, and the call SHALL simply succeed.

#### Scenario: Broken clock
- **WHEN** after `--estimate` the clock file holds `{bad` and `--view --no-png` runs on a green spec
- **THEN** the first line of stdout is `▓▓▓▓▓▓░░░░ diagram ready · ~5 s to the review gate · stop now: show the diagram, --embed only after confirmation`, without `elapsed`

### Requirement: --view with findings shows a shorter progress bar
If the `--view` chain ends with exit 1, the first line of stdout SHALL be a bar that leaves an extra round to go, `ESTIMATE_ROUND` plus `ESTIMATE_AFTER_DIAGRAM` (neither is measured), with that expected time to the review gate and the instruction to fix the findings.

#### Scenario: Red run
- **WHEN** `--view --no-png` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** the exit code is 1 and the first line is `▓▓▓▓░░░░░░ diagram with findings · ~10 s to the review gate: fix them and run --view again`

### Requirement: The Markdown link is relative to the target document
In a Markdown document, `--embed` SHALL link the diagram with a path relative to the folder of the target document, with `title` as the alt text, or the base name of the spec when there is no `title`.

#### Scenario: Target in a subfolder, spec without a title
- **WHEN** `spec.json` without `title` sits next to `spec.svg` and `python3 archimate-view.py spec.json sub/t.md --embed` runs
- **THEN** `sub/t.md` contains `![spec](../spec.svg)`

### Requirement: The Obsidian link is relative to the folder with .obsidian
If the target document is in a folder that contains `.obsidian/`, `--embed` SHALL link the diagram in the Obsidian embed syntax (a `!` and double square brackets around the path), with the path relative to that folder, and stdout SHALL name `Obsidian`.

#### Scenario: Spec and document in different folders
- **WHEN** `vault/` has a `.obsidian/` folder, the spec and its SVG are in `vault/specs/`, and the document is `vault/notes/n.md`
- **THEN** `n.md` links the diagram in the Obsidian embed syntax around `specs/v.svg`, and stdout reports `vault/notes/n.md: block v appended (no existing block found) · Obsidian · 0 key points`

### Requirement: The layout comment joins _layout
`--embed` SHALL join a `_layout` that is a list into one line in `<!-- layout: … -->`, separated by spaces, and write `-->` in that text as `→`, so that the comment does not close early.

#### Scenario: A list with an arrow
- **WHEN** the spec has `"_layout": ["row one", "has --> arrow"]` and `--embed` runs
- **THEN** the layout comment starts with `<!-- layout: row one has → arrow` and `Metrics:` follows on the next line

### Requirement: --embed reports an _intro that is not a string
`--embed` SHALL report an `_intro` that is not a string as such, with exit 2 and without writing, and an `_intro` of only whitespace SHALL fall back to `desc`.

#### Scenario: A number as intro
- **WHEN** the spec has `"_intro": 5` and a `desc` and `python3 archimate-view.py spec.json target.md --embed` runs
- **THEN** the exit code is 2, stderr is `` ERROR       spec.json: `_intro` must be a string (procedure §8, part 1) `` and `target.md` is unchanged

#### Scenario: An intro of only spaces
- **WHEN** the spec has `"_intro": "   "` and a `desc`, and `--embed` runs after `--view`
- **THEN** the exit code is 0 and `target.md` contains the `desc`

### Requirement: --embed does not read a block between the 0.x markers
`--embed` SHALL treat only a block between `<!-- archimate-kit: <base name> -->` and `<!-- /archimate-kit: <base name> -->` as an existing block. A block between the 0.x markers `<!-- archimate-svg: … -->` SHALL stay as it is, and `--embed` SHALL print one `WARNING` on stderr that names `--migrate` for the target document. If there are several blocks for the same base name, the first SHALL be replaced and the others SHALL disappear.

#### Scenario: A block from 0.x
- **WHEN** `target.md` has a block between `<!-- archimate-svg: spec -->` and `<!-- /archimate-svg: spec -->`, followed by text, and `--embed` runs
- **THEN** stdout reports `block spec appended (no existing block found) ·` and the exit code is 0
- **AND** stderr is `WARNING     target.md: archimate-svg is a 0.x name, which 1.0 does not read. Run: archimate-view.py --migrate target.md --write`
- **AND** the old block and the text after it are unchanged, and the new block follows them

#### Scenario: Two blocks for one name
- **WHEN** `target.md` has two blocks for `spec` between the `archimate-kit` markers, with text between them
- **THEN** stdout reports `block spec replaced (2 blocks found, merged) ·`
- **AND** there is exactly one block left for `spec`, in the place of the first, and the text between the two blocks stays in place

### Requirement: --embed keeps the line endings of the target document
`--embed` SHALL write the whole target document, the block included, with CRLF if the document holds any CRLF, and otherwise with LF, on every platform. A mixed document SHALL become CRLF; a lone CR SHALL count as a line break, so a CR-only document becomes LF.

#### Scenario: A CRLF document
- **WHEN** `target.md` has CRLF line endings and `python3 archimate-view.py spec.json target.md --embed` runs
- **THEN** every line of `target.md`, those of the block included, ends in CRLF, also when the block is replaced in a second run

#### Scenario: A mixed document
- **WHEN** `target.md` has one line ending in CRLF and the others in LF, and `--embed` runs
- **THEN** every line of `target.md` ends in CRLF

#### Scenario: A CR-only document
- **WHEN** `target.md` has only CR line endings and `--embed` runs twice
- **THEN** every line of `target.md` ends in LF, and the second run leaves it byte for byte the same

#### Scenario: An LF document on Windows
- **WHEN** `target.md` has LF line endings and `--embed` runs on Windows
- **THEN** every line of `target.md` still ends in LF

### Requirement: --embed refuses a diagram on another drive
When no relative path leads from the target document (or the folder with `.obsidian/`) to the diagram, because they are on different Windows drives, `--embed` SHALL stop with exit 2 and an `ERROR` line that names the diagram, and SHALL leave the target document unchanged.

#### Scenario: Diagram on D:, document on C:
- **WHEN** `spec.json` and `spec.svg` are in `D:\specs` and `python3 archimate-view.py D:\specs\spec.json C:\notes\target.md --embed` runs
- **THEN** stderr shows `ERROR       D:\specs\spec.svg: is on another drive than the target document; put the spec on that drive`, the exit code is 2, and `target.md` is unchanged
