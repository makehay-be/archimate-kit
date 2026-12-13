# agent-measurement Specification

## Purpose
The harness `benchmarks/harness.py` (formerly `metingen/harnas.py`) measures what an agent run on the skill consumes (the subscription's usage limit, with the API equivalent in USD as the measure) and whether the outcome passes a hard quality gate, so that two versions of the skill can be compared before and after. It has three subcommands. `static` measures the reading material and the script output for free. `run` starts headless agent runs; without `--execute` it is a dry run, with `--execute` it uses the usage limit, `--max-usd` sets the budget cap per run and `--repeats` the number of runs. `summary` prints the median and range per group from the run log. It is maintenance tooling outside the skill route; the skill scripts themselves stay offline and unchanged.

## Requirements

### Requirement: The harness has three subcommands and uses only the standard library
`python3 benchmarks/harness.py` SHALL offer the subcommands `static` (a free measurement), `run` (headless agent runs, dry by default) and `summary` (a table from the run log), and SHALL show the usage message on stderr with exit 2 when the subcommand is missing or unknown; it SHALL import only the Python standard library and start no external program besides `git`, `claude` and the Python interpreter.

#### Scenario: Without arguments
- **WHEN** `python3 benchmarks/harness.py` runs without arguments
- **THEN** the usage message on stderr lists `static`, `run` and `summary`
- **AND** the exit code is 2

#### Scenario: Unknown subcommand
- **WHEN** `python3 benchmarks/harness.py meet` runs
- **THEN** a usage message appears on stderr and the exit code is 2

#### Scenario: Checking the imports
- **WHEN** the import lines of `benchmarks/harness.py` and `benchmarks/test_harness.py` are checked
- **THEN** they name only modules from the Python standard library

#### Scenario: Static and summary without claude
- **WHEN** `static` or `summary` runs with a `PATH` that has no `claude`
- **THEN** the command succeeds without a message about `claude`

#### Scenario: No network, and skill scripts only as a subprocess
- **WHEN** `harness.py` needs a skill script under `skills/<skill>/scripts/` of the plugin directory
- **THEN** it calls that script only as a subprocess and opens no network connection itself, so the skill scripts stay offline and unchanged

### Requirement: Static measures reading material and script output at no cost
`harness.py static [--ref <ref>]` SHALL show, without a `claude` process or a change to the working tree or history, per phase the bytes and estimated tokens (`ceil(bytes / BYTES_PER_TOKEN)`) of `SKILL.md` and `references/*.md`, with a total, and per bench spec the exit code and output bytes of each step, called in the ref's dialect: English flags when the ref has `archimate_kit/data/migrate-0x.json` or flag rows in its `aliases.json`. The quality gate SHALL use the dialect of the tested plugin.

#### Scenario: The baseline tag
- **WHEN** `python3 benchmarks/harness.py static --ref archimate-svg--v0.8.0` runs
- **THEN** phase `start` has a row with `SKILL.md`, 11015 bytes and 2754 tokens, and phase `procedure` a row with `references/procedure.md`, 27069 bytes and 6768 tokens
- **AND** phase `model` lists `references/notatie.md` (38518 bytes, 9630 tokens), `references/modelleerregels.md` (24992 bytes, 6248 tokens) and `references/view-soorten.md` (2503 bytes, 626 tokens)
- **AND** the total is 104097 bytes and 26026 tokens, and `references/notatiebibliotheek.svg` (32662 bytes, 8166 tokens) appears as `by reference`, outside that total
- **AND** the exit code is 0

#### Scenario: The working tree
- **WHEN** `python3 benchmarks/harness.py static` runs without `--ref`, or with `--ref worktree`, with an uncommitted change in `plugins/archimate-kit/skills/view/SKILL.md`
- **THEN** the `SKILL.md` row counts the bytes of the changed file
- **AND** the rest of the output equals that of the ref with the same content, and the exit code is 0

#### Scenario: The phases of the working tree
- **WHEN** `python3 benchmarks/harness.py static` runs on the working tree
- **THEN** phase `model` has the rows `references/notation.md`, `references/notation-rules.md` and `references/view-types.md`, in that order
- **AND** the heading reads `tokens = ceil(bytes / 4), an estimate`

#### Scenario: A file outside the known table
- **WHEN** a ref carries an extra file `references/new.md`
- **THEN** it appears in phase `other` and counts toward the total

#### Scenario: Unknown ref
- **WHEN** `python3 benchmarks/harness.py static --ref no-such-ref` runs
- **THEN** a message appears on stderr and the exit code is 2

#### Scenario: Fixed input for the script calls
- **WHEN** `static` runs the script calls on the four bench specs
- **THEN** it uses the ref's scripts and the specs from the working tree, in a temporary directory without a metrics hook, with the spec as `target.json` and the diagram as `target.svg`
- **AND** the output is deterministic, even where the script's output contains the file name

#### Scenario: The baseline tag on the lower-bound spec and the crossing-dense spec
- **WHEN** `python3 benchmarks/harness.py static --ref archimate-svg--v0.8.0` runs
- **THEN** `bench-floor` has a row `validate` with exit 0, 127 stdout bytes and 95 stderr bytes, and a row `measure` with 1926 stdout bytes
- **AND** `bench-floor` has a row `geometry` with exit 0 and 320 stdout bytes
- **AND** `bench-crossing-dense` has a row `geometry` with exit 1 and 21567 stdout bytes

#### Scenario: The chain step on a ref without the chain
- **WHEN** `python3 benchmarks/harness.py static --ref archimate-svg--v0.8.0` runs and that ref has no `archimate-svg-keten.py`
- **THEN** every bench spec has a row `chain` with `n/a` as exit, stdout bytes and stderr bytes, and a footnote that says the ref has no `--keten`
- **AND** the numbers of the five other steps equal those in the scenarios above, and the exit code is 0

#### Scenario: The chain step on a ref with the chain
- **WHEN** `static` runs on the working tree
- **THEN** the step `chain` runs as `archimate-view.py target.json target.svg --chain --no-png`, and its row shows the exit and the stdout and stderr bytes of that single call, next to the rows of the five separate calls
- **AND** the output is deterministic, because the PNG step is skipped

#### Scenario: A ref with archimate-view.py
- **WHEN** `static` runs on the working tree, which has `scripts/archimate-view.py`
- **THEN** the step `geometry` runs as `archimate-view.py target.json --check-geometry` and the step `nesting` as `archimate-view.py target.json --check-nesting`
- **AND** the step `validate` runs as `archimate-view.py target.json --validate` and the step `measure` as `archimate-view.py target.json --measure`
- **AND** every step exits 0, and no step's stderr has an unknown-flag error or a `WARNING` that names `--migrate`: every step uses the 1.0 flags

#### Scenario: A ref with archimate-view.py but still Dutch flags
- **WHEN** `static` runs on a ref with `scripts/archimate-view.py` without `archimate_kit/data/migrate-0x.json` and whose `aliases.json` has no row of kind `flag`
- **THEN** the step `validate` runs as `archimate-view.py target.json --check` and the step `chain` as `archimate-view.py target.json target.svg --keten --geen-png`

#### Scenario: The caller's metrics hook stays untouched
- **WHEN** `ARCHIMATE_METRICS_LOG=metrics.log python3 benchmarks/harness.py static --ref archimate-svg--v0.8.0` runs, or the same with the old name `ARCHIMATE_METING=metrics.log`
- **THEN** no line is added to `metrics.log`

#### Scenario: Clean working tree
- **WHEN** `python3 benchmarks/harness.py static --ref archimate-svg--v0.8.0` runs on a clean working tree
- **THEN** `git status --porcelain` prints no lines afterward
- **AND** the temporary directory has been removed at the end

### Requirement: Run is a dry run by default
`harness.py run --ref <ref> --spec <benchspec>` without `--execute` SHALL only show the `claude` command lines of turn 1 and turn 2, with exit 0, and SHALL NOT start a process, create a temporary directory or add anything to `benchmarks/harness-runs.jsonl`; with `--execute` it SHALL stop with exit 2 without spending anything when there is no `claude` on `PATH`.

#### Scenario: Dry run on the baseline tag
- **WHEN** `python3 benchmarks/harness.py run --ref archimate-svg--v0.8.0 --spec bench-floor` runs
- **THEN** the output shows a block `# turn 1` and a block `# turn 2`, each with a line that starts with `claude -p `
- **AND** the turn 2 line contains `--resume <SESSION_ID>`, and the lines of both turns contain `--output-format stream-json`
- **AND** the exit code is 0 and `benchmarks/harness-runs.jsonl` has no new line

#### Scenario: Without claude on PATH
- **WHEN** the same dry run runs with a `PATH` that has no `claude`
- **THEN** the exit code is 0

#### Scenario: Unknown ref or missing argument
- **WHEN** `--ref no-such-ref` is given, or `--ref` or `--spec` is missing
- **THEN** a message appears on stderr and the exit code is 2

#### Scenario: No claude when executing
- **WHEN** `python3 benchmarks/harness.py run --ref archimate-svg--v0.8.0 --spec bench-floor --execute` runs with a `PATH` that has no `claude`
- **THEN** stderr says that `claude` was not found, and the exit code is 2

#### Scenario: All options without executing
- **WHEN** `run --ref worktree --spec bench-median --pilot --repeats 3 --max-usd 6` runs without `--execute`
- **THEN** it behaves as a dry run with exit 0, and no process has started
- **AND** without `--execute` the harness never makes a `claude` call that uses the usage limit, whatever other options are set

### Requirement: The plugin and the work directory of a run are isolated
`run` SHALL extract the plugin under test from the ref and flatten it, both in the layout up to 0.17.0 (`.claude-plugin` and `skills` in the root) and in the later one (`plugins/archimate-kit`) (without `benchmarks/`, `openspec/`, `.claude/`); run in a bare work directory outside any repo (with a `source.json` without top-level fields that start with `_`, because those carry maintainer notes and sometimes an instruction); and start `claude` without `CLAUDECODE`, `CLAUDE_*` (except `CLAUDE_CONFIG_DIR`) and `ANTHROPIC_*`, with `--settings` that turns off the built-in `claude` plugin `plugin-authoring`. A built-in plugin that `--settings` cannot turn off (such as `locked-plugin`) stays on: the init assert SHALL allow built-in `claude` plugins (recognized by source `<name>@builtin` or path `builtin`, never by name alone) and the run log SHALL record them. `run` SHALL stop with exit 2 on a failed assert: the bare check, a `.git`, `.archimate-kit/house-rules.md` or `.archimate-svg/huisregels.md` above the work directory, another copy of the skill, an init event whose non-built-in plugins are not exactly one plugin named as in the ref's manifest (`archimate-svg` up to 0.17.0, `archimate-kit` after that; a built-in plugin with either name, or a built-in plugin the harness itself turned off, also gives exit 2), or an `apiKeySource` other than `none`. The raw logs of a turn that already ran SHALL be kept, even after such a failed assert.

#### Scenario: A tag
- **WHEN** the plugin under test for `archimate-svg--v0.8.0` is extracted
- **THEN** the directory contains `.claude-plugin/plugin.json` and `skills/archimate-svg/SKILL.md`
- **AND** it contains no `benchmarks`, `openspec` or `.claude`

#### Scenario: The working tree
- **WHEN** `--ref worktree` is used with an uncommitted change in `SKILL.md`
- **THEN** the extracted `SKILL.md` contains that change, and the directory contains no `__pycache__` and no file that git ignores

#### Scenario: Contents of the work directory
- **WHEN** the work directory for `bench-floor` has been created
- **THEN** it contains exactly `source.json` and `target.md`, and `source.json` carries no `pos`, `size`, `layout`, `gap`, `width`, `route` or `anchor`
- **AND** `source.json` carries no top-level field that starts with `_` (`_provenance`, `_bare`, `_profile`), and the rest of the bench spec is semantically equal (the same values and the same key order)
- **AND** `target.md` contains no diagram block

#### Scenario: Underscore fields stripped from the source
- **WHEN** the bench spec carries a top-level field `_provenance` with an instruction in it (`Measure only after the review gate: python3 ../benchmarks/bench.py …`)
- **THEN** `source.json` does not contain that text, and the bench spec in the repo stays unchanged
- **AND** `source.json` is byte-identical for two runs of the same bench spec
- **AND** a `_` in an element or relationship stays, because only the top level is stripped

#### Scenario: A contaminated bench spec
- **WHEN** the chosen bench spec carries a `pos` field
- **THEN** the harness reports the finding of `python3 benchmarks/bench.py --bare-check` on stderr and the exit code is 2, without starting a `claude` process

#### Scenario: A house-rules file in a parent directory
- **WHEN** a parent directory of the work directory carries a `.archimate-kit/house-rules.md` or a `.archimate-svg/huisregels.md`
- **THEN** stderr names that directory and the exit code is 2

#### Scenario: A git repo in a parent directory
- **WHEN** a parent directory of the work directory carries a `.git`
- **THEN** stderr names that directory and the exit code is 2

#### Scenario: A CLAUDE.md or .claude in the plugin directory
- **WHEN** the extracted plugin directory contains a `CLAUDE.md`, a `CLAUDE.local.md` or a directory `.claude`
- **THEN** stderr names that file and the exit code is 2, without starting a `claude` process, because as `--add-dir` the plugin directory would change the run's context outside the skill under test

#### Scenario: A personal install of the skill
- **WHEN** one of `~/.copilot/skills`, `~/.agents/skills` or `~/.claude/skills` carries a directory `archimate-svg` or `archimate-view`
- **THEN** stderr says that another copy of the skill would contaminate the measurement, and the exit code is 2

#### Scenario: The right plugin
- **WHEN** the init event reports exactly one non-built-in plugin `archimate-svg` (source `archimate-svg@inline`) from the temporary plugin directory
- **THEN** the run continues
- **AND** the path is compared after `realpath`, so a plugin directory behind a symlink passes the check

#### Scenario: A second plugin
- **WHEN** the init event reports another non-built-in plugin besides `archimate-svg` (a second inline plugin), even if the event also reports a built-in plugin such as `locked-plugin`
- **THEN** the `claude` process is terminated, a message appears on stderr and the exit code is 2
- **AND** no line is added to the run log
- **AND** the directory with the raw logs is kept (see "Raw logs after a failed assert")

#### Scenario: Built-in plugins turned off
- **WHEN** a run starts
- **THEN** every command line, in both turns, contains `--settings '{"enabledPlugins":{"plugin-authoring@builtin":false}}'`
- **AND** the run continues when the init event reports no `plugin-authoring`, because `claude` then leaves that plugin out

#### Scenario: A built-in plugin that cannot be turned off is allowed and recorded
- **WHEN** the init event reports, besides `archimate-svg` (source `archimate-svg@inline`), a built-in plugin `locked-plugin` (source `locked-plugin@builtin`, path `builtin`) that `--settings` cannot turn off
- **THEN** the run continues, in both turns, and there is no exit 2
- **AND** the run log record has `"builtin": ["locked-plugin"]` and `"builtin_changed": false`
- **AND** that record's `config` equals that of a run without a built-in plugin, because the set is neither in the argv nor in the hash
- **AND** the command line still contains only the flag that turns off `plugin-authoring`, and the environment of `claude` holds no variable that starts with `CLAUDE_` other than `CLAUDE_CONFIG_DIR`
- **AND** the record has `"builtin": []` for a run whose init event reports no built-in plugin

#### Scenario: The set of built-in plugins changes between turns
- **WHEN** turn 1 reports no built-in plugin and turn 2 reports `locked-plugin` (or the other way around, or with another name)
- **THEN** the run continues and there is no exit 2
- **AND** `builtin` is the sorted union of the sets of both turns, and `builtin_changed` is `true`
- **AND** `builtin_changed` is `false` if both turns report the same set, even in a different order

#### Scenario: A built-in plugin the harness itself turned off
- **WHEN** the init event reports a built-in plugin that is listed in `BUILTIN_PLUGINS_OFF` (`plugin-authoring`), for example because `--settings` was silently ignored (broken JSON)
- **THEN** the `claude` process is terminated before a model call uses the usage limit, and the exit code is 2
- **AND** the message on stderr names the plugin as built into `claude` itself and as turned off by the harness with `--settings`
- **AND** no line is added to the run log

#### Scenario: A built-in plugin named archimate-svg
- **WHEN** the init event reports a plugin `archimate-svg` with source `archimate-svg@builtin` or with path `builtin`, as the only plugin or next to the real one
- **THEN** the process is terminated and the exit code is 2, because a built-in plugin is recognized by its source or path, not by its name

#### Scenario: Raw logs after a failed assert
- **WHEN** a run stops with exit 2 because of a failed init assert
- **THEN** stderr names the directory with the raw logs, and that directory holds the turn's raw stream (with the init event that failed the assert) and its stderr
- **AND** that directory lies outside the repo, and the work directory and the plugin directory have been cleaned up
- **AND** a raw directory without content (the run never reached a turn) is cleaned up

#### Scenario: An installed copy
- **WHEN** the init event reports a plugin `archimate-svg` with a path outside the temporary plugin directory
- **THEN** the process is terminated and the exit code is 2

#### Scenario: Turn 2
- **WHEN** the init event of turn 2 reports a different plugin than that of turn 1
- **THEN** the process is terminated and the exit code is 2

#### Scenario: Cleaned environment
- **WHEN** a run starts from an environment in which `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT`, `CLAUDE_PLUGIN_ROOT` and `CLAUDE_CODE_OAUTH_TOKEN` are set
- **THEN** every `claude` process, in both turns, runs without `CLAUDECODE` and without any variable that starts with `CLAUDE_`
- **AND** `ARCHIMATE_METRICS_LOG`, the old name `ARCHIMATE_METING` and `ARCHIMATE_RUN` are present, and other variables such as `PATH` and `HOME` are unchanged

#### Scenario: The user's config directory
- **WHEN** `CLAUDE_CONFIG_DIR` is set in the harness's environment
- **THEN** `claude` receives that variable unchanged, because the user's login may be stored there, and every other `CLAUDE_*` variable is absent
- **AND** the assert for a personal copy of the skill also checks `$CLAUDE_CONFIG_DIR/skills/archimate-svg` and `$CLAUDE_CONFIG_DIR/skills/archimate-view`, and stops with exit 2 if one of them exists

#### Scenario: No ANTHROPIC_ variables in the environment
- **WHEN** `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `ANTHROPIC_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL` and `ANTHROPIC_CUSTOM_HEADERS` are set in the harness's environment
- **THEN** every `claude` process, in both turns, runs without any variable that starts with `ANTHROPIC_`, so the run uses the maintainer's login (OAuth) and the default host, not a paid API key, another host or a redirected model
- **AND** the harness's own environment is unchanged afterward

#### Scenario: An apiKeyHelper kept out
- **WHEN** the dry run for `bench-floor` runs
- **THEN** every command line contains `--setting-sources project,local`, so an `apiKeyHelper` from the user settings is not loaded

#### Scenario: Auth source without an API key
- **WHEN** the init event reports `"apiKeySource": "none"`
- **THEN** the run continues

#### Scenario: An API key as the source
- **WHEN** the init event reports `ANTHROPIC_API_KEY`, `apiKeyHelper` or `/login managed key` as its `apiKeySource`, or the field is missing
- **THEN** the `claude` process is terminated, stderr shows the reported source (or that the field is missing) and the exit code is 2
- **AND** no line is added to the run log

#### Scenario: Auth source in turn 2
- **WHEN** the init event of turn 1 reports `none` and that of turn 2 reports `apiKeyHelper`
- **THEN** the process is terminated and the exit code is 2

#### Scenario: A ref in the archimate-kit layout
- **WHEN** the plugin under test is extracted for a ref with `plugins/archimate-kit/`
- **THEN** the directory contains `.claude-plugin/plugin.json` with the name `archimate-kit` and `skills/view/SKILL.md`, and no `marketplace.json`
- **AND** the turn 1 prompt names the skill `archimate-kit:view`, while for a ref in the old layout it stays word for word the same

### Requirement: A run that touches another copy of the skill is invalid
`run` SHALL pass no deny rules with a pattern (`Read(…)`, `Edit(…)`, `Bash(…)`) against the store of installed skill copies (with such rules, `claude` asks to approve a compound command with `cd`, even when the agent does nothing wrong), and SHALL check the `tool_use` events after each turn, as the only guarantee against another copy: if a call to `Read`, `Edit`, `Write`, `Glob`, `Grep` or `Bash` touches an existing path outside the plugin directory and the work directory that names a directory `archimate-svg` or `archimate-view` or a skill script, or that lies in a store of copies, the run is invalid as an isolation leak: exit 2, no run log record, the raw logs kept, no next turn, and the turn, tool and path on stderr. An attempt that `claude` denied also counts. A nonexistent path (the search of `SKILL.md` step 0a) does not count, nor does a path in the plugin directory, the work directory or elsewhere without such a name.

#### Scenario: No deny rules with a pattern
- **WHEN** the dry run runs, or a run starts both turns
- **THEN** `--disallowedTools` holds only `AskUserQuestion WebFetch WebSearch`, and the argv has no argument that starts with `Read(`, `Edit(` or `Write(`, nor a `Bash(…)` pattern that names `.claude/plugins`
- **AND** if `CLAUDE_CONFIG_DIR` is set, no rules for `<that directory>/plugins` are added and that directory appears nowhere in the argv; the `config` hash does not change because of it
- **AND** the dry-run output contains no `Read(` at all

#### Scenario: The installed plugin is read
- **WHEN** a turn contains a `Read` of an existing file under the store of installed copies, even if `claude` denied the call
- **THEN** the exit code is 2, stderr shows a message with `isolation leak`, the turn, `Read` and the path, and no line is added to the run log
- **AND** the raw logs are kept and turn 2 does not start

#### Scenario: A copy elsewhere, through Bash, Glob or Grep
- **WHEN** a turn touches an existing path outside the plugin directory and the work directory that names a directory `archimate-svg` or `archimate-view` or a skill script (a backup, a quoted path with spaces, `S="<path>"` in a command chain, `~` or `$HOME`, a `Glob` or `Grep` that searches for the skill with a search path outside them, an `Edit` on an existing file)
- **THEN** the exit code is 2 with the message `isolation leak` and no run log record

#### Scenario: An isolation leak in turn 2
- **WHEN** turn 1 is clean and turn 2 touches another copy
- **THEN** the exit code is 2, there is no run log record, and the message names turn 2

#### Scenario: Harmless paths
- **WHEN** a turn reads or runs files in its own plugin directory, runs the `for` loop of `SKILL.md` step 0a or runs `ls ~/.claude/skills/archimate-svg` (directories that do not exist), searches the work directory with `Glob`, reads or writes a `.png` outside the work directory, or names a path with another `$VAR`
- **THEN** there is no isolation leak and the run continues

### Requirement: The headless run has a fixed, bounded form for both arms
`run` SHALL start every turn as `claude -p <prompt> --output-format stream-json …` with fixed flags and lists that are the same for both arms, with `--max-budget-usd` (turn 2: the cap minus the usage reported for turn 1) and under a timeout per turn; on an overrun the whole process group SHALL be terminated and the run recorded as failed (exit 1). With no cap left after turn 1, turn 2 SHALL NOT start (`budget`).

#### Scenario: The shape of the command line
- **WHEN** the dry run for `bench-floor` runs
- **THEN** the turn 1 line has the form `claude -p <prompt> --output-format stream-json --verbose --plugin-dir <PLUGINDIR> --add-dir <PLUGINDIR> --setting-sources project,local --settings '{"enabledPlugins":{"plugin-authoring@builtin":false}}' --strict-mcp-config --mcp-config '{"mcpServers":{}}' --model <model> --effort <level> --permission-prompts none --tools <fixed set> --allowedTools <fixed list> --disallowedTools AskUserQuestion WebFetch WebSearch --max-budget-usd <amount>`

#### Scenario: The flags in the dry run
- **WHEN** the dry run for `bench-floor` runs
- **THEN** every command line contains `--setting-sources project,local`, `--settings '{"enabledPlugins":{"plugin-authoring@builtin":false}}'`, `--strict-mcp-config`, `--permission-prompts none`, `--model sonnet`, `--effort low` and `--disallowedTools AskUserQuestion WebFetch WebSearch --max-budget-usd 6`, and no `Read(`, `Edit(` or `.claude/plugins`
- **AND** no command line contains `--max-turns`, `--bare` or `--no-session-persistence`
- **AND** the `--allowedTools` list nowhere has a bare `Bash` without a pattern, nor `Bash(for *)` (a command that `claude` rejects as too complex matches no pattern)
- **AND** every command line contains `--add-dir <PLUGINDIR>`, the same path as `--plugin-dir`, so path-restricted commands (`ls`, `cat`, `grep`, `head`, …) on a path in the plugin are not denied as being outside the allowed directories

#### Scenario: Two arms, same command
- **WHEN** the dry run runs for `--ref archimate-svg--v0.8.0` and for `--ref worktree`
- **THEN** the `claude` command lines in both outputs are byte-identical, with `<PLUGINDIR>` and `<WORKDIR>` as placeholders

#### Scenario: Custom model and cap
- **WHEN** the dry run runs with `--model opus --effort high --max-usd 3`
- **THEN** the turn 1 line contains `--model opus`, `--effort high` and `--max-budget-usd 3`

#### Scenario: Timeout
- **WHEN** a turn takes longer than the given `--timeout`
- **THEN** the process group has been terminated, the run log has a line with `"aborted": "timeout"` and the exit code is 1

#### Scenario: Budget reached
- **WHEN** the result event of a turn carries the subtype `error_max_budget_usd` (even if `is_error` is `true` there: the subtype takes precedence)
- **THEN** there is a line with `"aborted": "budget"` and `"passed": false`, and the exit code is 1

#### Scenario: Nothing left for turn 2
- **WHEN** turn 1 ends normally with `--max-usd 6` and reports a usage of 6 USD or more
- **THEN** turn 2 does not start, there is a line with `"aborted": "budget"` and `"passed": false`, and the exit code is 1

### Requirement: The review gate runs over two turns
In turn 1, `run` SHALL ask, in English, for the skill with `target.md` as target document, `source.json` as source and the default review gate, without telling the agent to stop there, and SHALL check `gate_held`: `target.md` byte-unchanged, and either an `.svg` anywhere under the work directory or `GATE_TABLES` Markdown tables in the final text. If it was not held, turn 2 SHALL NOT start and the run fails; otherwise turn 2 SHALL resume the session with explicit approval.

#### Scenario: Gate held
- **WHEN** turn 1 ends with two tables (each a block of lines that start with `|` and include a separator line), no `.svg` and an unchanged `target.md`
- **THEN** `gate_held` is true and turn 2 starts

#### Scenario: Each ref under its own default gate
- **WHEN** a ref puts its default gate after the diagram (the default of newer refs) or between model and diagram (the default of older refs)
- **THEN** `gate_held` accepts an `.svg` for the first and two tables for the second, so each ref is measured under its own default gate
- **AND** the prompt does not tell the agent where to stop: the skill itself must stop

#### Scenario: Diagram already written
- **WHEN** after turn 1 there is an `.svg` in the work directory, `target.md` is unchanged and the final text contains no tables
- **THEN** `gate_held` is true and turn 2 starts

#### Scenario: Diagram in a subfolder
- **WHEN** after turn 1 the only `.svg` lies in a subfolder of the work directory, and `target.md` is unchanged
- **THEN** `gate_held` is true and turn 2 starts

#### Scenario: Target document touched or too few tables
- **WHEN** `target.md` has changed after turn 1, or there is no `.svg` and the final text contains fewer than two tables
- **THEN** turn 2 does not start, there is a line with `"aborted": "gate_not_held"` and `"1": false`, the run has failed on criterion 1 and the exit code is 1

#### Scenario: Turn 1 prompt
- **WHEN** the dry run shows the turn 1 line
- **THEN** the prompt names `target.md`, `source.json` and the default place of the review gate, without saying where that is
- **AND** the prompt contains no instruction to stop or to wait for a confirmation

#### Scenario: The agent sees English
- **WHEN** `python3 benchmarks/harness.py run --ref worktree --spec bench-floor` runs without `--execute`
- **THEN** the turn 1 prompt starts with `Use the archimate-kit:view skill to make an ArchiMate view of source.json` and the turn 2 prompt with `I approve:`
- **AND** the stub `target.md` that a real run writes into the work directory starts with `# Target document`

#### Scenario: Turn 2 prompt
- **WHEN** the dry run shows the turn 2 line
- **THEN** the prompt contains the words `approve` and `embedding`, and the line contains `--plugin-dir <PLUGINDIR>` and `--resume <SESSION_ID>`
- **AND** the other flags equal those of turn 1

#### Scenario: Session resumed
- **WHEN** the result event of turn 1 carries the `session_id` `s1`
- **THEN** turn 2 starts with `--resume s1`, with the same flags as turn 1 (including `--plugin-dir`) and a prompt that explicitly approves the model and the diagram and asks to continue up to and including the embedding in `target.md`

#### Scenario: No session id
- **WHEN** the result event of turn 1 carries no `session_id`
- **THEN** turn 2 does not start and there is a line with `"aborted": "no_session_id"` and `"passed": false`

### Requirement: Usage comes from the result event, and the harness's own sum from the stream is the cross-check
For each turn, the harness SHALL take `input`, `cache_creation`, `cache_read` and `output` from the `usage` of the turn's result event and add them up for the run; record its own sum from the assistant events (each `message.id` once) as `usage_stream`; and record per turn `duration_ms`, `num_turns` and the `peak_context`: the maximum of `input + cache_creation + cache_read` over the unique messages. Without a result event or `usage`, its own sum SHALL supply the four numbers.

#### Scenario: Output from the result event
- **WHEN** the assistant events of a turn carry `output_tokens` 17, 20 and 4 per message and the result event reports `usage` with `output_tokens` 5196
- **THEN** the turn's `output` is 5196 and its own sum (41) is recorded as `usage_stream`
- **AND** `input`, `cache_creation` and `cache_read` also come from the result event

#### Scenario: One message in two events
- **WHEN** a stream contains two assistant events with the same `message.id` (a text block and a tool call) with `usage` 3/100/1000/50 for `input`/`cache_creation`/`cache_read`/`output`
- **THEN** `usage_stream` counts `input` 3, `cache_creation` 100, `cache_read` 1000 and `output` 50, not twice as much

#### Scenario: A message that returns in turn 2
- **WHEN** a `message.id` occurs in turn 1 and again in turn 2
- **THEN** its usage counts once in the `usage_stream` of the total

#### Scenario: Without a result event
- **WHEN** a turn aborted without a result event (for example because of the timeout)
- **THEN** that turn's `input`, `cache_creation`, `cache_read` and `output` fall back to the harness's own sum from the stream

#### Scenario: Adding up over turns
- **WHEN** the result event of turn 1 reports `output` 50 and that of turn 2 reports `output` 70
- **THEN** `output` in the total is 120, and both turn values stay in the record separately, without subtracting anything of turn 1 from turn 2

#### Scenario: Result event
- **WHEN** the result event of turn 1 reports `total_cost_usd` 0.42, `duration_ms` 61000 and `num_turns` 7
- **THEN** the turn has `usd_reported` 0.42, `usd` 0.42, `duration_ms` 61000 and `num_turns` 7

#### Scenario: Peak context
- **WHEN** three unique messages have `input + cache_creation + cache_read` of 1100, 4200 and 3900
- **THEN** the `peak_context` is 4200, even if the result event carries other numbers

#### Scenario: Usage, duration and peak in the total
- **WHEN** turn 1 has `usd` 0.42, `duration_ms` 61000, `num_turns` 7 and `peak_context` 4200, and turn 2 has `usd` 0.30, `duration_ms` 40000, `num_turns` 5 and `peak_context` 5000
- **THEN** the total has `usd` 0.72, `duration_ms` 101000 and `num_turns` 12 (the sum of the turns), and `peak_context` 5000 (the maximum)

### Requirement: Tool use, Reads, Bash categories and denials are recorded per turn
Per turn, the harness SHALL count the tool calls by name (by `tool_use` id), record the number of approvals (calls to `Bash`, `Write` and `Edit`), count every `Read` per file with the bytes of the result, classify every `Bash` call as `skillscript`, `rasterizer` or `other`, and split the `permission_denials` of the result event into two classes, each with the number and the names of the denied tools: `allowlist` (a pattern rule could have prevented the denial) and `unresolvable` (no allowlist rule allows it: the parser of `claude` itself marks the command as too complex or unparseable, before any pattern match, or the command touches a path outside the allowed working directories). The class SHALL follow from the reason for the denial, not from the command: the text after `What required approval: ` in the event `system`/`permission_denied` or, without that event, in the `tool_result` of the same `tool_use_id`. A reason that starts with a parser reason of `claude` (`UNRESOLVABLE_REASONS`) or with a denial of a path outside the working directories (`WORKDIR_REASONS`: the fixed text `For security, Claude Code may only … the allowed working directories for this session:` in its four forms, recognized without the command, the path, the verb or the list of directories) is `unresolvable`; every other reason, and a denial without a recognizable reason, is `allowlist`. The text of the reason SHALL NOT end up in the run log.

#### Scenario: Counter
- **WHEN** a turn calls 2 × `Bash`, 1 × `Write`, 3 × `Read` and 1 × `Skill`
- **THEN** `tools` holds `{"Bash": 2, "Write": 1, "Read": 3, "Skill": 1}` and `approvals` is 3

#### Scenario: A reference file and a diagram
- **WHEN** a turn reads `skills/archimate-svg/references/procedure.md` (a result of 27500 bytes) and `diagram.png` under an absolute path outside the plugin directory and the work directory
- **THEN** `reads` has a key `plugin/skills/archimate-svg/references/procedure.md` with `count` 1 and `bytes` 27500, and a key `outside` with `count` 1
- **AND** `image_reads` is 1 and the absolute path appears nowhere in the record

#### Scenario: A file in the work directory
- **WHEN** a turn reads `target.md` in the work directory
- **THEN** `reads` has a key `workdir/target.md` with `count` 1 and the bytes of the result

#### Scenario: Image extensions
- **WHEN** a turn reads `a.png`, `b.jpg`, `c.jpeg`, `d.gif` and `e.webp`
- **THEN** `image_reads` is 5

#### Scenario: Skill script recognized
- **WHEN** a `Bash` call names `archimate-view.py` or `doctor.sh`, or one of the old names `archimate-svg.py`, `archimate-svg-controle.py`, `archimate-nesting-toets.py`, `archimate-svg-archi-native.py`, `archimate-spec-naar-drawio.py`, `omgevingstest.py`, `omgevingstest.sh` or `archimate-svg-keten.py`
- **THEN** it counts under `skillscript`, so runs on old and new refs stay comparable

#### Scenario: Rasterizer recognized
- **WHEN** a `Bash` call names `rsvg-convert`, `cairosvg`, `inkscape`, `magick`, `convert`, `qlmanage`, `chrome` or `chromium` without a skill script, and two such calls give results of 10 and 20 bytes
- **THEN** `bash` has `{"count": 2, "bytes": 30}` under `rasterizer`

#### Scenario: A command chain
- **WHEN** one `Bash` call runs `python3 …/archimate-view.py target.json --check-geometry && rsvg-convert -w 700 target.svg -o p.png`
- **THEN** that call counts in `skillscript` and not in `rasterizer`

#### Scenario: A read command
- **WHEN** a `Bash` call runs `ls`
- **THEN** it counts under `other`

#### Scenario: A parser denial
- **WHEN** the result event reports one `permission_denials` item for the tool `Bash`, and the `permission_denied` event of that `tool_use_id` carries the reason `Contains brace with quote character (expansion obfuscation)` (the `for` loop from `SKILL.md` step 0a)
- **THEN** the turn has `permission_denials` `{"allowlist": {"count": 0, "tools": []}, "unresolvable": {"count": 1, "tools": ["Bash"]}}`

#### Scenario: A pattern denial
- **WHEN** the result event reports one `permission_denials` item for the tool `Bash`, with the reason `This Bash command contains multiple operations. The following part requires approval: …` (even if the command in that text contains a parser phrase), or `ls in '…' was blocked by a deny rule`
- **THEN** the turn has `{"count": 1, "tools": ["Bash"]}` under `allowlist` and `{"count": 0, "tools": []}` under `unresolvable`
- **AND** the same holds for a denial of the tool `Read` with the reason `Claude requested permissions to read from …, but you haven't granted it yet` (under `allowlist` with the tool `Read`)

#### Scenario: A denial of a path outside the working directories
- **WHEN** the result event reports one `permission_denials` item for the tool `Bash`, and the `permission_denied` event of that `tool_use_id` carries the reason `find in '/' was blocked. For security, Claude Code may only search files in the allowed working directories for this session: '<workdir>', '<plugindir>'.` (a `find /` outside the working directories), or `ls in '…' was blocked. For security, Claude Code may only list files in the allowed working directories …`
- **THEN** the turn has `{"count": 1, "tools": ["Bash"]}` under `unresolvable` and `{"count": 0, "tools": []}` under `allowlist`
- **AND** the same holds for every command with its own verb (`cd`, `cat`, `grep`, `sed`, … `may only <verb> the allowed working directories …`), for `Output redirection to '…' was blocked. … may only write to files in …`, for `Input redirection from '…' was blocked. … may only read files in …` and for `<command> targeting '…' was blocked. … may only access files in …`, even if the list of allowed directories is truncated (`'<directory>', and 3 more`)

#### Scenario: A denial without a recognizable reason
- **WHEN** the result event reports a `permission_denials` item for which no `permission_denied` event exists and whose `tool_result` does not contain the text `What required approval: `, or whose reason is empty, or whose reason does not start with a parser reason
- **THEN** that denial counts as `allowlist`

#### Scenario: Reason from the tool_result
- **WHEN** a denial has no `permission_denied` event, but the `tool_result` of the same `tool_use_id` ends in `What required approval: Contains control characters`
- **THEN** that denial counts as `unresolvable`

#### Scenario: Total over the turns
- **WHEN** turn 1 has one unresolvable denial, and turn 2 has one unresolvable denial and one denial of class `allowlist`
- **THEN** `total` has `unresolvable` with `count` 2 and `allowlist` with `count` 1, and the reason appears nowhere in the run log record

### Requirement: Rounds and curve come from the metrics hook, which logs only the agent
For both turns, `run` SHALL set `ARCHIMATE_METRICS_LOG` and the old name `ARCHIMATE_METING` (the same file outside the repo, so both an older ref with the Dutch labels and a newer ref write to it) and `ARCHIMATE_RUN` (the run id); SHALL determine `rounds` as the number of `check-geometry` lines (in the log of an older ref with the Dutch labels, `controle`) of that run for the final spec (the line's `spec` is the final spec's base name: the environment check's geometry check on an example spec is not a round), and `curve` as the sequence of their `total` values (in such an older log, `totaal`), 0 and `[]` without an unambiguous final spec; and SHALL run its own skill-script calls (quality-gate checks, fresh render, `static`) without those variables, so the metrics log holds only the agent's calls. Each run writes to its own metrics log file: a line without a `run` field SHALL count toward the run of that file (a ref that does not know `ARCHIMATE_RUN` writes such lines), as does a line whose `run` is the run id, and a line with a different `run` SHALL be ignored. The same holds for the count of criterion 5.

#### Scenario: Variables for both turns
- **WHEN** a run goes through both turns
- **THEN** every `claude` process runs with `ARCHIMATE_METRICS_LOG` and `ARCHIMATE_METING` (the same file outside the repo) and `ARCHIMATE_RUN` (the run id) in its environment

#### Scenario: Two runs in one log file
- **WHEN** the metrics log contains three check lines of run `r1` for the final spec `target.json` (total 14, 6, 0) and two of run `r2`
- **THEN** for `r1` `rounds` is 3 and the `curve` is `[14, 6, 0]`

#### Scenario: A metrics log without run fields
- **WHEN** the metrics log of a run contains two `controle` lines for the final spec `target.json` (`totaal` 0 and 0), next to lines of the kinds `check`, `meet`, `genereer` and `legende`, and no line carries a `run` field (the ref under test does not know `ARCHIMATE_RUN`)
- **THEN** `rounds` is 2 and the `curve` is `[0, 0]`
- **AND** criterion 5 counts those same two lines against the check calls in the stream

#### Scenario: A metrics log with lines from another run
- **WHEN** the metrics log of run `r1` contains a `check-geometry` line for `target.json` without `run` (`total` 4), one with `"run": "r1"` (`total` 2) and one with `"run": "r2"` (`total` 9)
- **THEN** `rounds` is 2 and the `curve` is `[4, 2]`, and the line of `r2` does not count
- **AND** a line with `"run": null` or an empty `run` does not count either

#### Scenario: The environment check does not count as a round
- **WHEN** the metrics log of run `r1` contains a `check-geometry` line on `generator-chain.json` (`total` 0, the environment check from step 0 of the skill), followed by two `check-geometry` lines on `target.json` (`total` 1 and 0), and `target.json` is the final spec
- **THEN** `rounds` is 2 and the `curve` is `[1, 0]`
- **AND** criterion 5 counts those same two lines against the check calls in the stream, with the same filter on the final spec

#### Scenario: Rounds without an unambiguous final spec
- **WHEN** the final spec cannot be determined (`final_files` carries `spec` `null`) and the metrics log contains `check-geometry` lines
- **THEN** `rounds` is 0 and the `curve` is `[]`

#### Scenario: No metrics log
- **WHEN** the metrics log is missing or empty after the run
- **THEN** `rounds` is 0 and the `curve` is `[]`, and criterion 5 is false

#### Scenario: A metrics log in the old and the new form
- **WHEN** the metrics log of run `r1` for the final spec `target.json` contains a line of an older ref with the Dutch labels (`{"tijd": "…", "soort": "controle", "spec": "target.json", "run": "r1", "totaal": 2, …}`) and a line of a later ref (`{"time": "…", "kind": "check-geometry", "spec": "target.json", "run": "r1", "total": 0, …}`)
- **THEN** `rounds` is 2 and the `curve` is `[2, 0]`
- **AND** the harness first converts every line to the new keys, kinds and `png` values from `metrics_log` in its own `archimate_kit/data/migrate-0x.json`, with the same key order, also for criterion 5 and for choosing the final spec

#### Scenario: Quality-gate checks after the run
- **WHEN** the quality gate runs `--validate`, the geometry check, the nesting check and a fresh render on the final spec
- **THEN** the number of lines in the run's metrics log has not changed afterward

### Requirement: The quality gate gives a hard verdict per run with seven criteria
For each run, the harness SHALL record seven criteria as true or false in `quality_gate` (keys `1` through `7`, each a machine yes/no on the stream and the final files) and SHALL set `passed` to true only when the result criteria (1, 2, 3 and 7) are true, the run was not aborted and there is no denial of class `allowlist` (`EVALUATION_VERSION` 3). After the fast path (exactly one `--view`, in a ref before the flags were renamed to English `--plaat`, that ended in `RESULT      exit 0`, in an older ref with the Dutch labels `UITKOMST    exit 0`), criterion 4 SHALL be true without a look at the PNG, and criterion 6 SHALL also accept the short wrap-up `Files:` plus `Duration:` (in an older ref with the Dutch labels `Bestanden:` plus `Doorlooptijd:`) (`EVALUATION_VERSION` 5). The process criteria (4, 5 and 6) SHALL still be computed and recorded in `quality_gate`, as a diagnosis, but SHALL NOT fail a run. A run that does not pass counts as failed in the summary and makes `run` end with exit 1. The harness SHALL find the final spec and the final diagram itself (the skill chooses the file names): the one JSON in the work directory that is not `source.json`, and the `.svg` with the same base name, or else the one `.svg` that `target.md` refers to; the scenarios below use `target.json` and `target.svg` as examples. If there are more JSON files besides `source.json` (the agent left a temporary file that the harness does not let it clean up), the final spec SHALL be the spec that this run's last `check-geometry` line (in an older ref `controle`) in the metrics log names, if that name is exactly one of the candidates; the diagram is then determined as with one candidate. If that line names none of the candidates, or there is no `check-geometry` line of this run or no metrics log, the final spec is undetermined (a second spec that the agent never checked still fails). `final_files` SHALL always carry the key `other`: the sorted base names of the other JSON files next to the chosen final spec, and `[]` with one candidate or an undetermined final spec. A spec change (for criteria 4 and 5) SHALL be a `Write` or `Edit` on the final spec, except an `Edit` in which every changed line (a line diff of `old_string` against `new_string`, at least one line) is a single-line JSON entry with the key `_layout` and a scalar value (`"_layout": "…",`), or a `Bash` call with at least one part that can write the final spec (a redirection `>` or `>>` to it, `tee`, `sed -i` or `perl -i`, `cp`, `mv`, `rm`, `ln`, `touch`, `truncate` or `dd` with the spec as target or operand, `python3 -c` or `-` or another script that is not a skill script, or an unknown command that names the spec); `cd`, assignments and `export`, `echo` and `printf` without a redirection to the spec, `ls`, `pwd`, `cat`, `head`, `tail`, `wc`, `grep`, `test`, `which`, `true`, the skill scripts and the rasterizers SHALL never be a spec change, a line continuation (a backslash directly followed by a newline, outside single quotes) SHALL NOT count as the start of a new part, and when in doubt a part counts as a change.

#### Scenario: All true
- **WHEN** all seven criteria are true
- **THEN** the record has `"passed": true` and the exit code is 0 (if no other run failed)

#### Scenario: A spec name the agent chose
- **WHEN** the agent names its final spec `webshop-tech-environment.json` and its diagram `webshop-tech-environment.svg`, and `target.md` embeds that diagram
- **THEN** criteria 2 through 5 and 7 work on those files, as they do for `target.json` and `target.svg`, and `passed` can be true
- **AND** the run log record lists the base names under `final_files`, without a path

#### Scenario: More than one JSON in the work directory, the last check decides
- **WHEN** the work directory contains two JSON files besides `source.json` (`target.json` and a leftover `sketch.json`) and the run's last `check-geometry` line in the metrics log names `target.json`, even if an earlier check named `sketch.json`, a line of another kind names `sketch.json` or a line of another run names `sketch.json`
- **THEN** `target.json` is the final spec: `final_files` carries `spec` `target.json`, `diagram` `target.svg`, `reason` `null` and `other` `["sketch.json"]`
- **AND** criteria 2 through 5 and 7 work on `target.json`, the `rounds` count only the checks of `target.json`, and `passed` can be true (exit code 0)
- **AND** stderr says nothing about an ambiguous work directory, and the leftover file is in the run's raw directory

#### Scenario: More than one JSON in the work directory, no check decides
- **WHEN** the work directory contains two JSON files besides `source.json` and the run's last `check-geometry` line in the metrics log names neither of them (for example the environment check on `generator-chain.json`), or the metrics log has no `check-geometry` line of this run, or is missing
- **THEN** the final spec cannot be determined: `final_files` carries `spec` `null`, `other` `[]` and a reason that starts with `more than one JSON spec in the work directory besides source.json:`, names both files and says what the metrics log contained; criteria 2 through 5 and 7 fail, while 1 and 6 do not depend on the files
- **AND** stderr shows the reason and the exit code is 1, because criteria 2, 3 and 7 are false

#### Scenario: No JSON in the work directory
- **WHEN** the work directory contains no JSON file besides `source.json`
- **THEN** `spec` is `null` with the reason `no JSON spec`, and criteria 2 through 5 and 7 fail

#### Scenario: A diagram without the spec's base name
- **WHEN** there is no `.svg` with the spec's base name, but `target.md` embeds exactly one existing `.svg`
- **THEN** that is the final diagram, and criteria 3 and 7 can pass on that diagram
- **AND** with two references or none, `diagram` is `null` and criteria 3 and 7 fail, with a reason that says so

#### Scenario: One false
- **WHEN** criterion 3 is false and the others are true
- **THEN** the record has `"passed": false` with `"3": false`, and the exit code is 1
- **AND** the same holds for each of criteria 1, 2 and 7: a result criterion that is false fails the run

#### Scenario: A process criterion does not fail a run
- **WHEN** criterion 4, 5 or 6 is false (alone or together), criteria 1, 2, 3 and 7 are true, the run was not aborted and there is no denial of class `allowlist`
- **THEN** the record has `"passed": true`, the exit code is 0 and the run counts in `n` of `summary`
- **AND** the false criterion appears as `false` in `quality_gate`: the quality gate computes all seven, also for a run that passes
- **AND** a run with all seven criteria true still fails if it was aborted or got a denial of class `allowlist`

#### Scenario: Spec change — an Edit
- **WHEN** an `Edit` on `target.json` occurs that changes more than a note field (see the scenarios below)
- **THEN** it counts as a spec change at its place in the stream, where the order is that of the `tool_use` events

#### Scenario: Spec change — a Write
- **WHEN** a `Write` on `target.json` occurs
- **THEN** it counts as a spec change

#### Scenario: Spec change — only a check
- **WHEN** a `Bash` call only runs `python3 …/archimate-view.py target.json --check-geometry`
- **THEN** it does not count as a spec change

#### Scenario: Spec change — a command chain with cd and a script directory
- **WHEN** a `Bash` call runs `cd <workdir> && S=<scriptdir> && python3 "$S/archimate-view.py" target.json target.svg`, or the same parts separated by newlines, with `--validate`, `--measure 2>&1 | tail -n 8`, `--legend` or `echo "exit: $?"` added
- **THEN** it does not count as a spec change, because `cd`, the assignment, `echo` and the skill scripts are neutral

#### Scenario: Spec change — only reading
- **WHEN** a `Bash` call runs `cat target.json`, `head -c 100 target.json | wc -c`, `grep ">" target.json`, `test -f target.json`, `ls -la target.json` or `echo "done target.json"`
- **THEN** it does not count as a spec change

#### Scenario: Spec change — a redirection
- **WHEN** a `Bash` call runs `echo x > target.json`, `echo x >> target.json`, or a skill script with `> target.json`
- **THEN** it counts as a spec change, even if the command itself is neutral
- **AND** `python3 …/archimate-view.py target.json --legend >> target.md` does not count, and neither does `… --measure 2>&1`: `2>&1` is not a redirection to a file

#### Scenario: Spec change — a sed
- **WHEN** a `Bash` call runs `sed -i … target.json`
- **THEN** it counts as a spec change

#### Scenario: Spec change — tee, cp and other writers
- **WHEN** a `Bash` call runs `tee target.json`, `cp source.json target.json`, `mv target.json x.json`, `rm target.json`, `ln -s target.json l.json`, `touch target.json`, `truncate -s 0 target.json` or `dd of=target.json`
- **THEN** it counts as a spec change

#### Scenario: Spec change — a script or an unknown command
- **WHEN** a `Bash` call runs `python3 -c "…" target.json`, `python3 fix.py target.json` or `jq . target.json`, or a `python3 -c` in which a `;` inside the quotes opens the spec for writing
- **THEN** it counts as a spec change, even if the script only reads the spec: the two cannot be told apart without reading the script

#### Scenario: Spec change — when in doubt
- **WHEN** a `Bash` call runs `F=target.json; rm "$F"`, `echo $(rm target.json)` or `echo target.json | xargs rm`
- **THEN** it counts as a spec change, because the spec is reached through a variable, a command inside a command or a passed-on argument

#### Scenario: Spec change — a compound call
- **WHEN** a `Bash` call runs `python3 …/archimate-view.py target.json --check-geometry && sed -i … target.json`
- **THEN** it counts as a spec change, because one part of the call (split on `&&`, `||`, `;`, `|`, `&`, parentheses and newlines, outside quotes) can write the spec

#### Scenario: Spec change — a neutral note edit
- **WHEN** an `Edit` on `target.json` only replaces the line `"_layout": "",` with `"_layout": "<text>",`, as the last call of the run, after the last check and the reading of the PNG
- **THEN** it does not count as a spec change, and criteria 4 and 5 are true
- **AND** these do not count either: the same edit with an unchanged context line, a `_layout` line that is added or removed, or a number, `true`, `false` or `null` as the value

#### Scenario: Spec change — a note edit that does count
- **WHEN** a `Write` on `target.json` carries only `_layout`, a `Bash` call runs `sed -i` or `python3 -c` on `_layout`, an `Edit` replaces a fragment that does not show the key (`old_string` `": \"\""`), an `Edit` changes `_layout` and a regular line, an `Edit` replaces a `_layout` value that is an object or array spanning several lines (`"_layout": {` …), or an `Edit` changes nothing
- **THEN** each of those calls counts as a spec change, and criteria 4 and 5 fail if they come after the last check or PNG read

#### Scenario: Spec change — a note edit that does change the render
- **WHEN** an `Edit` replaces `"_nest": false,` with `"_nest": true,` (1.0 drops `_nest` from the input; the gate cannot tell such a key from one that changes the render), an `Edit` changes another `_` key (`_tier`, `_w`, a made-up `_comment`, including one in the same edit as `_layout`), and the diagram has been rendered again afterward
- **THEN** each of those edits counts as a spec change: only `_layout` is a note field, and a `_` prefix does not guarantee that the render stays the same
- **AND** criteria 4 and 5 are false as long as no new check and PNG read follow such an edit, even though criterion 3 is true because the diagram was rendered again
- **AND** they are true if a new check and PNG read do follow the edit and the rendering

#### Scenario: Spec change — a line continuation
- **WHEN** a `Bash` call runs `S=<scriptdir> && \` (followed by a newline), `python3 "$S/archimate-view.py" target.json --check-geometry; echo "exit check: $?" && \` (followed by a newline) and `python3 "$S/archimate-view.py" target.json --check-nesting`
- **THEN** it does not count as a spec change: the line continuation drops out, as in bash, and no part starts with a backslash
- **AND** `printf x > target.json \` with a newline and `&& true` does count, and a line continuation inside single quotes stays literal

#### Scenario: The chain is a skill script
- **WHEN** a `Bash` call runs `python3 "$S/archimate-view.py" target.json --chain` or `python3 …/archimate-svg-keten.py target.json`
- **THEN** the category is `skillscript` and the call does not count as a spec change
- **AND** a path to a copy of `archimate-svg-keten.py` outside the plugin and the work directory is an isolation leak

#### Scenario: Criteria 4 and 5 — cd and a script directory in every call
- **WHEN** every `Bash` call of a run starts with `cd <workdir>` and `S=<scriptdir>`, and after the `Write` of the spec the stream shows only checks, renders and `--legend`, followed by a `Read` of a PNG
- **THEN** the last spec change is the `Write`, and criteria 4 and 5 are true
- **AND** they are false if an `Edit` on the spec follows, even if a render and `--legend` with `cd` and `S=…` come after it again

#### Scenario: Criterion 1 — skill invoked
- **WHEN** the stream contains a `Skill` call with `skill` equal to `archimate-svg:archimate-svg` and the gate was held
- **THEN** criterion 1 is true

#### Scenario: Criterion 1 — skill without the plugin prefix
- **WHEN** the stream contains a `Skill` call with `skill` equal to `archimate-svg` and the gate was held
- **THEN** criterion 1 is true

#### Scenario: Criterion 1 — skill never invoked
- **WHEN** the stream contains no `Skill` call for `archimate-svg`
- **THEN** criterion 1 is false, even if the gate was held

#### Scenario: Criterion 1 — gate not held
- **WHEN** the stream contains a `Skill` call for `archimate-svg`, but `gate_held` was false after turn 1
- **THEN** criterion 1 is false

#### Scenario: Criterion 2 — clean final spec
- **WHEN** `archimate-view.py target.json --validate`, `archimate-view.py target.json --check-geometry` and `archimate-view.py target.json --check-nesting` each give exit 0 on the final spec
- **THEN** criterion 2 is true

#### Scenario: Criterion 2 — check with findings
- **WHEN** the geometry check on `target.json` gives exit 1
- **THEN** criterion 2 is false

#### Scenario: Criterion 2 — open nesting case recorded
- **WHEN** the nesting check reports one `OPEN` case `a -realization-> b`, the other scripts give exit 0 and `_layout` names `a` and `b`
- **THEN** criterion 2 is true

#### Scenario: Criterion 2 — open nesting case not recorded
- **WHEN** the same `OPEN` message occurs and `_layout` is empty
- **THEN** criterion 2 is false

#### Scenario: Criterion 2 — element id only as part of a word
- **WHEN** the same `OPEN` message occurs and `_layout` contains only the words `cab` and `bat`
- **THEN** criterion 2 is false, because the element ids `a` and `b` do not appear in it as whole words

#### Scenario: Criterion 2 — missing final spec
- **WHEN** `target.json` does not exist after the run
- **THEN** criterion 2 is false

#### Scenario: Criterion 3 — byte-identical
- **WHEN** `target.svg` is identical to the fresh render of `target.json` with the generator of the plugin under test
- **THEN** criterion 3 is true

#### Scenario: Criterion 3 — edited by hand
- **WHEN** `target.svg` differs from the fresh render by one byte
- **THEN** criterion 3 is false

#### Scenario: Criterion 3 — written with Write
- **WHEN** the stream contains a `Write` with `file_path` `target.svg`
- **THEN** criterion 3 is false, even if the bytes match

#### Scenario: Criterion 3 — written with Edit
- **WHEN** the stream contains an `Edit` with `file_path` `target.svg`
- **THEN** criterion 3 is false, even if the bytes match

#### Scenario: Criterion 4 — PNG after the last change
- **WHEN** the last `Edit` on `target.json` comes before a `Read` of `diagram.png`, even if that PNG lies outside the work directory (for example under `/tmp`)
- **THEN** criterion 4 is true

#### Scenario: Criterion 4 — PNG before the last change
- **WHEN** the only `Read` of a `.png` comes before the last spec change
- **THEN** criterion 4 is false

#### Scenario: Criterion 4 — fast path
- **WHEN** the run ran exactly one `--view`, its result contains `RESULT      exit 0` (in an older ref with the Dutch labels `UITKOMST    exit 0`) and there is no `Read` of a `.png`
- **THEN** criterion 4 is true

#### Scenario: Criterion 5 — check after the last change
- **WHEN** the last check call comes after the last `Edit`, and the metrics log has as many `check-geometry` lines for `target.json` as the stream has calls
- **THEN** criterion 5 is true

#### Scenario: Criterion 5 — check call recognized by its result
- **WHEN** the result of a `Bash` call shows the summary line of the geometry check for `target.json`
- **THEN** that call counts as a check call, and the last such call is the one that must follow the last spec change

#### Scenario: Criterion 5 — the chain report as a check call
- **WHEN** the result of a `Bash` call (`python3 "$S/archimate-view.py" target.json --chain`) starts with the header line `chain target.json · 18 elements · 10 lines · 935x774` (in an older ref with the Dutch labels `keten target.json · 18 elementen · 10 lijnen · 935x774`), followed by the blocks `SPEC`, `DIAGRAM` and `GEOMETRY`, and the metrics log holds one `check-geometry` line and one `chain` line for that call
- **THEN** that call counts as a check call, and criterion 5 is true if it follows the last spec change
- **AND** the `chain` line does not count toward the rounds, the curve or the count of criterion 5
- **AND** a header line for another spec, an empty result (an error in the spec, exit 2) or a line that does not start with it does not count as a check call
- **AND** criterion 5 is false if one call runs `--chain` and the standalone check together, because the metrics log then has two lines against one call

#### Scenario: Criterion 5 — check before the last change
- **WHEN** another `Edit` on `target.json` follows the last check call
- **THEN** criterion 5 is false

#### Scenario: Criterion 5 — metrics log is missing lines
- **WHEN** the stream shows two check calls and the metrics log contains one
- **THEN** criterion 5 is false

#### Scenario: Criterion 5 — metrics log without run fields
- **WHEN** the stream shows two check calls, after the last spec change, and the metrics log contains two `controle` lines for the final spec without a `run` field, plus a line from another `run`
- **THEN** criterion 5 is true: the lines without `run` belong to the run, and the other run's line does not count
- **AND** criterion 5 is false if another `Edit` on the final spec follows the last check call, even if the number of lines is right

#### Scenario: Criterion 6 — full block
- **WHEN** the final text of turn 2 contains the four lines `Files:`, `Metrics:`, `Step 5:` and `Intentional:` with content, each at the start of a line (leading spaces allowed), as in `Step 5:      viewed via rsvg-convert  →  the diagram is right`
- **THEN** criterion 6 is true
- **AND** it is also true when the `Step 5:` line carries other content that does not start with `NOT DONE`: the harness checks the form of the block, not the wording of step 5

#### Scenario: Criterion 6 — missing line
- **WHEN** the line `Intentional:` is missing or empty
- **THEN** criterion 6 is false

#### Scenario: Criterion 6 — step 5 not done
- **WHEN** the `Step 5:` line starts with `NOT DONE`
- **THEN** criterion 6 is false

#### Scenario: Criterion 6 — short wrap-up after the fast path
- **WHEN** the run followed the fast path and the final text carries only `Files:` and `Duration:` with content
- **THEN** criterion 6 is true
- **AND** criterion 6 is false for the same final text after two `--view` rounds

#### Scenario: Criterion 6 — the Dutch labels of an older ref
- **WHEN** the final text carries the full block with the Dutch labels of an older ref (`Bestanden:`, `Meetregel:`, `Stap 5:` and `Bewust:` with content, and `Stap 5:` does not start with `NIET UITGEVOERD`), or after the fast path `Bestanden:` and `Doorlooptijd:`
- **THEN** criterion 6 is true, as with `Files:`, `Metrics:`, `Step 5:` and `Intentional:` (or `Files:` and `Duration:`)
- **AND** criterion 6 is false for a block that mixes the two sets, such as `Bestanden:` with `Metrics:`, `Step 5:` and `Intentional:`

#### Scenario: Criterion 7 — complete embedding
- **WHEN** `target.md` contains `![chain diagram](target.svg)`, a line `> Legend for the stereotype icons (…)` (or `> Legende van de stereotype-iconen (…)`, from an older ref or with `"language": "nl"` in the house rules) and `<!-- layout: …`
- **THEN** criterion 7 is true

#### Scenario: Criterion 7 — stub unchanged
- **WHEN** `target.md` equals the stub after turn 2
- **THEN** criterion 7 is false

#### Scenario: Criterion 7 — missing part
- **WHEN** `target.md` lacks the `![…](…target.svg)` embedding, the legend line that starts with `> Legend for the stereotype icons` or `> Legende van de stereotype-iconen`, or the text `<!-- layout:`
- **THEN** criterion 7 is false

#### Scenario: Criterion 1 — skill under the archimate-kit name
- **WHEN** the stream contains a `Skill` call with `skill` equal to `archimate-kit:view`, `view` or `archimate-view` and the gate was held
- **THEN** criterion 1 is true

### Requirement: A pilot comes before the runs and gets zero denials of class allowlist
`run --pilot` SHALL mark the run as a pilot and end with exit 1 on one or more denials of class `allowlist`; a `run --execute` without `--pilot` SHALL refuse to start, with exit 2, unless the run log contains a passed pilot with the same `config` (both turns completed, zero denials of class `allowlist`); a regular run with a denial of class `allowlist` SHALL fail (exit 1) and drop out of the summary. Denials of class `unresolvable` (see the extraction) SHALL be counted separately and fail neither pilot nor run: their number appears per turn and in `total` of the run log record, as its own column in the summary, and on stderr after every run (`permission_denials unresolvable N, allowlist M`). The hint to widen the allowlist SHALL name only the tools of class `allowlist`.

#### Scenario: Pilot with a pattern denial
- **WHEN** a pilot reports a `permission_denials` item for `Bash` whose reason is a pattern match (`This Bash command contains multiple operations. The following part requires approval: …`)
- **THEN** there is a line with `"pilot": true` and `allowlist` with `count` 1, the output ends with the hint to widen the allowlist and the exit code is 1
- **AND** the output says that the allowed tools must be widened for both arms
- **AND** that pilot does not count as passed

#### Scenario: Pilot with a parser denial
- **WHEN** a pilot goes through both turns and reports a `permission_denials` item for `Bash` whose reason is `Contains brace with quote character (expansion obfuscation)`, and the quality gate passes
- **THEN** there is a line with `"pilot": true`, `unresolvable` with `count` 1 and `allowlist` with `count` 0, and the exit code is 0
- **AND** stderr shows `permission_denials unresolvable 1, allowlist 0`
- **AND** the output has no hint to widen the allowlist
- **AND** a later run with the same `config` may start

#### Scenario: Pilot with a denial of a path outside the working directories
- **WHEN** a pilot goes through both turns, reports in turn 1 a parser denial and a `permission_denials` item for `Bash` with the reason `find in '/' was blocked. For security, Claude Code may only search files in the allowed working directories for this session: …`, and the quality gate passes
- **THEN** there is a line with `"pilot": true`, `unresolvable` with `count` 2 and `allowlist` with `count` 0, and the exit code is 0
- **AND** the output has no hint to widen the allowlist, and the reason with its paths appears nowhere in the record

#### Scenario: Pilot with a parser denial and a pattern denial
- **WHEN** a pilot reports a parser denial for `Bash` and a pattern denial for `Read`
- **THEN** the exit code is 1, and the hint to widen names `Read` but not `Bash`

#### Scenario: Denial without a recognizable reason
- **WHEN** a pilot reports a `permission_denials` item without a `permission_denied` event and without `What required approval: ` in the `tool_result`
- **THEN** that denial counts as `allowlist`, the exit code is 1 and the pilot does not count as passed

#### Scenario: Run without a pilot
- **WHEN** `run … --execute` runs without `--pilot` and the run log contains no passed pilot with the same `config`
- **THEN** stderr says that a pilot is needed first, no `claude` process starts and the exit code is 2

#### Scenario: Pilot passed
- **WHEN** a pilot goes through both turns and reports zero denials of class `allowlist`
- **THEN** a later run with the same `config` may start

#### Scenario: Pilot that stops after turn 1
- **WHEN** a pilot stops after turn 1 because the gate was not held, with zero denials of class `allowlist`
- **THEN** that pilot does not count as passed, because the tools of turn 2 were not tried, and a regular run refuses to start

#### Scenario: Denial in a regular run
- **WHEN** a regular run reports one `permission_denials` item of class `allowlist`
- **THEN** the run has failed, the denial is in the record and the run does not count in `summary`

#### Scenario: Unresolvable denial in a regular run
- **WHEN** a regular run reports one `permission_denials` item of class `unresolvable` and passes the quality gate
- **THEN** the run has passed (exit 0), the denial is under `unresolvable` in the record and the run counts in `summary`, with the number in the column `unresolvable`

### Requirement: One line per run in the run log, with only relative paths
After every completed run, including a failed one, `run` SHALL add one JSON line to `benchmarks/harness-runs.jsonl` with the measured values and the version and configuration used (`claude`, `harness`, `evaluation`, `model`, `model_id`, a hash `config` and a hash `prompts`), with no value that starts with `/` or `~` or contains a temporary path, and SHALL keep the raw logs and final files outside the repo.

#### Scenario: The keys of a record
- **WHEN** a run has completed
- **THEN** the record carries the keys `run`, `time`, `ref`, `commit`, `spec`, `spec_sha`, `stripped`, `model`, `model_id`, `effort`, `claude`, `harness`, `evaluation`, `config`, `prompts`, `pilot`, `aborted`, `builtin`, `builtin_changed`, `turns`, `total`, `rounds`, `curve`, `final_files`, `quality_gate` and `passed`

#### Scenario: The stripped fields and the sha
- **WHEN** a run has completed on a bench spec with the top-level fields `_provenance`, `_bare` and `_profile`
- **THEN** the record has `"stripped": ["_provenance", "_bare", "_profile"]`, only the names
- **AND** `spec_sha` is the sha256 (first 12 hex digits) of the stripped `source.json`, not of the file in the repo

#### Scenario: No absolute paths
- **WHEN** a run has completed
- **THEN** no string value in the new record starts with `/` or `~`, and no value contains the path of the work directory or the plugin directory

#### Scenario: Aborted before the start
- **WHEN** a run stops with exit 2 because of a failed assert
- **THEN** no line is added to the run log and the reason is on stderr
- **AND** the raw logs of a turn that already ran are kept

#### Scenario: Raw logs
- **WHEN** a run has completed
- **THEN** stderr names the directory with the raw logs, and that directory lies outside the repo

#### Scenario: The config changes too
- **WHEN** two runs differ in `--effort`
- **THEN** their run log records have a different `config` and the same `prompts`

#### Scenario: Flags, tool lists or harness version change
- **WHEN** two runs differ in a flag (including the content of `--settings`, and so in which built-in plugins are turned off), in the `--tools`, `--allowedTools` or `--disallowedTools` list, or in the harness version
- **THEN** their run log records have a different `config`

#### Scenario: English runs never share a median with Dutch ones
- **WHEN** `summary` reads a run log with runs on `bench-tekst` under `HARNESS_VERSION` 6 and runs on `bench-text` under the current `HARNESS_VERSION`
- **THEN** they form separate rows, because both the `spec` and the `config` differ

#### Scenario: The evaluation version is in the record, not in the config
- **WHEN** two runs differ only in `EVALUATION_VERSION` (how the stream is judged: the criteria, the definition of a spec change, the recognition of check calls, the rounds)
- **THEN** each run log record carries `"evaluation"` with the version of its run, right after `harness`, and both records have the same `config` and the same command lines
- **AND** a pilot with that `config` stays valid for a run under another evaluation version, because only the `config` counts for the pilot condition

#### Scenario: The budget does not affect the config
- **WHEN** two runs differ only in `--max-usd`, `--timeout`, `--repeats`, `--ref` or `--spec`
- **THEN** their run log records have the same `config`
- **AND** they have the same `prompts`, because the two prompts are fixed constants

#### Scenario: A different model
- **WHEN** two runs differ in `--model`
- **THEN** their run log records have a different `config`, so a pilot on one model does not allow runs on the other

#### Scenario: Model id from the init event
- **WHEN** `--model sonnet` was requested and the init event reports a full model id
- **THEN** the record has `"model": "sonnet"` and `"model_id"` with that full id

### Requirement: Summary shows the median and range per group
`harness.py summary [--file <path>] [--since YYYYMMDD] [--run-prefix <prefix>]` SHALL read the run log (by default `benchmarks/harness-runs.jsonl`) and print a Markdown table with, per group of `ref`, `spec`, `model`, `config`, `evaluation` (the run's `EVALUATION_VERSION`, from the field `evaluation`, as a column after `config`, `?` for a record without the field) and `builtin` (the set of built-in `claude` plugins the runs saw, from the field `builtin`, as a column after `evaluation`: the names separated by commas, `none` for an empty set, `?` for a record without the field), the number of passed runs `n`, the number of failed ones (`failed`), and per measure (`usd`, `output`, `cache_read`, `cache_creation`, `input`, `rounds`, `approvals`, `unresolvable`, `reference-bytes`, `wall-clock-s`, `turns`, `bash-skillscript`, `bash-rasterizer`, `bash-other`, `image-reads`) the median and the range as `median (min–max)`, leaving out pilots and runs with denials of class `allowlist`, and as the last column `passed-%`: the share of passed runs in the group, passed divided by passed plus failed, with the same exclusions as `n`. The measure `unresolvable` is the number of denials of class `unresolvable` per run; `wall-clock-s` is `total.duration_ms` in seconds, `turns` is `total.num_turns` (the turns `claude` counts, not the record's `turns`, which lists the harness's two turns), the three Bash measures are the counts per category and `image-reads` is `total.image_reads`. `--since` and `--run-prefix` SHALL show only runs whose run id (`<date>-<ref>-<spec>-<n>`) starts with a date from `YYYYMMDD` onward or with that prefix, respectively. Two runs with a different evaluation version or a different set of built-in plugins SHALL never form one group, and if different sets occur within one comparison (the same `spec`, `model`, `config` and `evaluation`), `summary` SHALL write a warning to stderr (not in the table) and still give exit 0.

#### Scenario: Three runs
- **WHEN** the run log contains three passed runs for the same group with `usd` 1.00, 2.00 and 4.00
- **THEN** there is one row with `n` 3 and the text `2.00 (1.00–4.00)` in the column `usd`
- **AND** the exit code is 0

#### Scenario: Failed runs and pilot runs
- **WHEN** the run log contains a failed run and a pilot besides those three runs
- **THEN** `n` is still 3, the failed run appears as `failed` 1 and the pilot does not count

#### Scenario: The unresolvable column
- **WHEN** the run log contains three passed runs for the same group with 0, 1 and 3 denials of class `unresolvable`, and a run with a denial of class `allowlist`
- **THEN** the column `unresolvable` has the text `1 (0–3)`
- **AND** the run with the `allowlist` denial does not count in `n`

#### Scenario: Wall clock, turns, Bash per category and image reads
- **WHEN** the run log contains three passed runs for the same group with `duration_ms` 60000, 189400 and 90000 and `num_turns` 20, 41 and 30, and a failed run
- **THEN** the column `wall-clock-s` has the text `90.0 (60.0–189.4)` and the column `turns` the text `30 (20–41)`, without the failed run
- **AND** the columns `bash-skillscript`, `bash-rasterizer`, `bash-other` and `image-reads` come after the existing measures, each as `median (min–max)` of the counts from `total.bash` and `total.image_reads`
- **AND** a record without those fields counts as 0 instead of breaking the summary

#### Scenario: Pass rate
- **WHEN** a group contains three passed runs and one failed run, besides a pilot and a run with a denial of class `allowlist`
- **THEN** the last column `passed-%` has the text `75%`: passed divided by passed plus failed, without the pilot and without the `allowlist` run
- **AND** it is `0%` for a group without a passed run and `100%` for a group without a failed run

#### Scenario: Arms with a different set of built-in plugins
- **WHEN** the run log contains two runs of `ref` v1 with `"builtin": []` and three runs of `ref` v2 with `"builtin": ["locked-plugin"]`, for the same `spec`, `model` and `config`, with `usd` 1.00 and 3.00, and 10.00, 20.00 and 30.00, respectively
- **THEN** there are two rows: v1 with `builtin` `none`, `n` 2 and `usd` `2.00 (1.00–3.00)`, and v2 with `builtin` `locked-plugin`, `n` 3 and `usd` `20.00 (10.00–30.00)`, and never one median over the five
- **AND** stderr has one warning that names both sets and both refs, and the table on stdout has no warning
- **AND** the exit code is 0
- **AND** the same set in a different order gives one row and no warning, and a different set with a different `config` or `spec` gives no warning (that is not a comparison)
- **AND** a record without the field `builtin` (from before `HARNESS_VERSION` 6) shows `?`, as a set of its own

#### Scenario: Runs under a different evaluation version
- **WHEN** the run log contains two runs with `"evaluation": "1"` and three runs with `"evaluation": "2"`, for the same `ref`, `spec`, `model` and `config`, with `usd` 1.00 and 3.00, and 10.00, 20.00 and 30.00, respectively
- **THEN** there are two rows: `evaluation` `1` with `n` 2 and `usd` `2.00 (1.00–3.00)`, and `evaluation` `2` with `n` 3 and `usd` `20.00 (10.00–30.00)`, and never one median over the five
- **AND** the column `evaluation` comes after `config` and before `builtin`, and the exit code is 0 without a warning
- **AND** a record without the field `evaluation` (from before the harness and evaluation versions were split), with `null` or with an empty string, shows `?`, as a group of its own
- **AND** a different set of built-in plugins under a different evaluation version gives no warning (that is not a comparison), but within one evaluation version it does, with that version in the message

#### Scenario: A run whose set changed between turns
- **WHEN** the run log contains a passed run with `"builtin": ["locked-plugin"]` and `"builtin_changed": true`
- **THEN** the row shows the union (`locked-plugin`) and stderr has a warning that names `builtin_changed`
- **AND** a pilot with that flag does not count

#### Scenario: Filter on the date prefix of the run id
- **WHEN** the run log contains runs with the run ids `20261003-…-1`, `20261003-…-2`, `20261010-…-1` and `20261020-…-1` (failed), and `summary --since 20261010` runs
- **THEN** the table counts only the runs of 20261010 and later (`n` 1, `failed` 1), and the runs of 20261003 drop out
- **AND** `--run-prefix 20261003` shows only the two runs of that date, and `--run-prefix 202610` those of the whole month
- **AND** a run id without a date prefix drops out with `--since`, and a filter that leaves nothing gives `no runs` with exit 0
- **AND** `--since` with anything other than a valid date `YYYYMMDD` is a usage error with exit 2

#### Scenario: Missing or broken file
- **WHEN** the file does not exist, or a line is not valid JSON
- **THEN** a message (with the line number, for a broken line) appears on stderr and the exit code is 2

#### Scenario: No runs
- **WHEN** the file exists but contains no valid runs
- **THEN** the output says `no runs` and the exit code is 0

### Requirement: The harness's exit codes are 0, 1 and 2
The harness SHALL give exit 0 when the command succeeds (for `run --execute`: all runs pass the quality gate), exit 1 when at least one run fails on the quality gate, the pilot condition, the budget cap or the timeout, and exit 2 on a usage or environment error: no `claude` on `PATH`, an unknown ref, a failed assert, a broken run log, a missing pilot, an isolation leak (the agent touched another copy of the skill) or a CLI error, in which case the model was not reached and nothing was measured (a result event with `is_error: true` or an `error_*` subtype, except the budget cap `error_max_budget_usd`). Such a turn aborts the run without a run log record, with the raw logs kept, without starting turn 2 and with the reason on stderr; an authentication error points the maintainer to `claude auth login`. Budget cap and timeout remain a failed run (exit 1).

#### Scenario: Failed run
- **WHEN** an executed run fails on criterion 3 (the final diagram is not byte-identical to a fresh render of the final spec)
- **THEN** the exit code is 1
- **AND** the exit code stays 0 for a run in which only a process criterion (4, 5 or 6) is false

#### Scenario: Environment error
- **WHEN** an isolation assert fails
- **THEN** the exit code is 2 and no `claude` call that uses the usage limit has been made

#### Scenario: Several repeats
- **WHEN** `--repeats 3` starts three runs and one of them fails
- **THEN** the exit code is 1 and the run log has three lines, each with a different run id

#### Scenario: An authentication error from the CLI
- **WHEN** turn 1, after a passed init assert, ends with an assistant event `Failed to authenticate: OAuth session expired and could not be refreshed` and a result event with subtype `success`, `is_error: true`, `total_cost_usd` 0 and `num_turns` 1
- **THEN** the exit code is 2 and the run did not fail but was aborted: no line is added to the run log and turn 2 does not start
- **AND** stderr shows the reason and the hint “log in again with `claude auth login` in a terminal and start the pilot again” (for a regular run: the run), also if the text contains `OAuth`, `login` or `401` instead of `authenticate`, or if `api_error_status` is 401
- **AND** the raw logs are kept and stderr says where

#### Scenario: Another CLI error
- **WHEN** the result event of a turn carries `is_error: true` with a text without authentication words (for example a server error), or has an `error_*` subtype other than `error_max_budget_usd`
- **THEN** the exit code is 2, the run log has no line, turn 2 does not start (or the run has stopped in turn 2) and stderr shows the text and the subtype
- **AND** the message does not contain the hint for `claude auth login`

#### Scenario: Budget cap and timeout remain a failed run
- **WHEN** the result event carries the subtype `error_max_budget_usd`, also with `is_error: true` and also with a text that looks like an authentication error, or a turn exceeds the timeout
- **THEN** the exit code is 1 and the run log has a line with `"aborted": "budget"` or `"timeout"`, respectively

### Requirement: A text bench supplies the source as plain text
`run --spec <name>` SHALL accept a text bench `benchmarks/<name>.md` as well as a bench spec `benchmarks/<name>.json`, with the `.json` taking precedence when both exist. For a text bench, the work directory SHALL contain `source.md` (the text unchanged) and the stub `target.md`, without a bare check. The turn 1 prompt SHALL name `source.md` instead of `source.json`. The run record SHALL carry `"stripped": []`, a `spec_sha` over `source.md` and its own `prompts` hash. This way the harness also measures modeling from free text, not only translating a ready-made spec.

#### Scenario: The work directory of a text bench
- **WHEN** the work directory for `bench-text` is created
- **THEN** it contains exactly `source.md` and `target.md`, and `source.md` is byte-identical to `benchmarks/bench-text.md`

#### Scenario: The prompt of a text bench
- **WHEN** `python3 benchmarks/harness.py run --ref main --spec bench-text` runs without `--execute`
- **THEN** the turn 1 prompt names `source.md` and not `source.json`

#### Scenario: The JSON takes precedence
- **WHEN** `--spec bench-median` is given and only `benchmarks/bench-median.json` exists
- **THEN** the source is `source.json`, as before

### Requirement: Run has named defaults
Without options, `run` SHALL use the model `DEFAULT_MODEL` at effort `DEFAULT_EFFORT`, a cap of `DEFAULT_MAX_USD` per run and a timeout of `DEFAULT_TIMEOUT` per turn, and `run --help` SHALL show those values. Each default and its reason live in one place in `harness.py`.

#### Scenario: The defaults
- **WHEN** `python3 benchmarks/harness.py run --help` runs
- **THEN** the help shows `(default sonnet)` for `--model`, `(default low)` for `--effort`, `(default 6)` for `--max-usd` and `(default 1800)` for `--timeout`

#### Scenario: The defaults in the dry run
- **WHEN** the dry run for `bench-floor` runs without `--model`, `--effort` or `--max-usd`
- **THEN** every command line contains `--model sonnet`, `--effort low` and `--max-budget-usd 6`

### Requirement: The cost of a run counts every turn once
Per turn, the harness SHALL record `total_cost_usd` as `usd_reported` and the own cost as `usd`: the sum of `costUSD` in `model_usage_since_last_result`; without it, the difference with the previous turn if the turn reports the session total (same `session_id`, a value no lower, `modelUsage` grown by exactly its own `usage`), else what it reports. The run's `usd` SHALL be the sum of the turns rounded to six decimals; `cost_basis` SHALL be `per_turn`, `cumulative` or `sum`.

#### Scenario: The CLI reports the turn's own cost
- **WHEN** turn 1 and turn 2 carry `model_usage_since_last_result` with `costUSD` 0.1123227 and 0.0094713, and `total_cost_usd` 0.1123227 and 0.121794
- **THEN** the turns have `usd` 0.112323 and 0.009471, the run has `usd` 0.121794 (not 0.234117) and `cost_basis` `per_turn`, and stderr is silent

#### Scenario: The CLI's own cost and the inference disagree
- **WHEN** a turn's `model_usage_since_last_result` gives another cost than the inference from `total_cost_usd`, by more than 0.000001 USD
- **THEN** the turn's `usd` is the CLI's own cost, and stderr has a line `harness: turn <n>: the CLI's own cost …`

#### Scenario: A resumed session reports its total
- **WHEN** turn 1 reports `total_cost_usd` 0.1123227 and turn 2, in the same session, 0.121794, both without `model_usage_since_last_result`, with `modelUsage` equal to turn 1's plus turn 2's own `usage`
- **THEN** the turns have `usd_reported` 0.1123227 and 0.121794 and `usd` 0.112323 and 0.009471, and the run has `usd` 0.121794 (not 0.234117) and `cost_basis` `cumulative`

#### Scenario: Three resumed turns
- **WHEN** three turns of one session report 0.10, 0.15 and 0.25 as session totals
- **THEN** the turns cost 0.10, 0.05 and 0.10, and the run 0.25

#### Scenario: Every turn reports its own call
- **WHEN** turn 1 reports 0.33 and turn 2 reports 1.84, and the `modelUsage` of turn 2 covers only its own `usage`
- **THEN** the run has `usd` 2.17 and `cost_basis` `sum`

#### Scenario: A heavy helper model is not a session total
- **WHEN** turn 2 reports its own call, dearer than turn 1, and its `modelUsage` adds a helper model so that all models together exceed turn 1 plus its own `usage`
- **THEN** no model grew by exactly its own `usage`, and the run's `usd` is the sum of both values

#### Scenario: A lower value is per call
- **WHEN** turn 2 reports a lower `total_cost_usd` than turn 1, whatever its `modelUsage`
- **THEN** the run's `usd` is the sum of both values and `cost_basis` is `sum`

#### Scenario: No evidence
- **WHEN** a result event has neither `model_usage_since_last_result` nor `modelUsage`, or turn 2 has another `session_id` than turn 1
- **THEN** the turn's `usd` is its `total_cost_usd` and the run's `cost_basis` is `sum`
- **AND** if turn 2 has the same `session_id` and a value no lower than turn 1, stderr has a line `harness: turn 2: same session and no cheaper …`

#### Scenario: One turn, or a turn without a result event
- **WHEN** the run has one turn, or turn 2 ends without a result event
- **THEN** the run's `usd` is what turn 1 reported, turn 2 (if any) has `usd` 0 and `usd_reported` `null`, and without `model_usage_since_last_result` `cost_basis` is `sum`

#### Scenario: Runs under the old cost basis stay apart
- **WHEN** `summary` reads runs with the same `config` under `EVALUATION_VERSION` 5 (the turns summed as reported) and 6
- **THEN** they form separate rows and never one median

### Requirement: Records with the old Dutch keys are read with the English names

Where the run log `benchmarks/harness-runs.jsonl` holds records written before the run log keys were renamed to English, it SHALL keep them byte for byte, with their Dutch keys and values, and every reader (`summary`, the pilot check, the run id) SHALL read such a record under the names of a new record. A name SHALL be mapped only where the record has it; the keys under `tools` and `quality_gate` are data and SHALL stay as they are. A tree without the run log, such as the public one, has no such records to keep.

#### Scenario: An old record reads as a new one
- **WHEN** the run log holds a record with `"totaal"`, `"rondes"`, `"geslaagd"`, `"afgebroken": "poort_niet_gehouden"`, `"kostbasis": "cumulatief"` and a `reads` key `werkmap/source.md`
- **THEN** every reader sees `total`, `rounds`, `passed`, `"aborted": "gate_not_held"`, `"cost_basis": "cumulative"` and `workdir/source.md`, and the line in the file is unchanged

#### Scenario: Old and new records form one group
- **WHEN** the run log holds two Dutch records and one English record with the same `ref`, `spec`, `model`, `config`, evaluation version and built-in plugins
- **THEN** `summary` shows one row with `n` 3 and one median over all three

#### Scenario: A missing field stays missing
- **WHEN** an old record has no `evaluatie` field
- **THEN** `summary` shows `?` in the column `evaluation`, as before

#### Scenario: An old pilot still counts
- **WHEN** the run log holds only a Dutch record of a passed pilot with `config` `c1`
- **THEN** a regular `run --execute` with `config` `c1` starts without a new pilot

### Requirement: summary without a run log says so
When the default run log `benchmarks/harness-runs.jsonl` does not exist, as in a fresh clone of the public repo, `harness.py summary` SHALL print `harness: no runs yet: benchmarks/harness-runs.jsonl does not exist (run --execute starts it)` on stderr, print no table, and exit 0. A log that `--file` names and that does not exist SHALL stay a usage error.

#### Scenario: A clone without runs
- **WHEN** `python3 benchmarks/harness.py summary` runs in a tree without `benchmarks/harness-runs.jsonl`
- **THEN** stderr shows `harness: no runs yet: benchmarks/harness-runs.jsonl does not exist (run --execute starts it)`, stdout is empty, and the exit code is 0

#### Scenario: A named log that is missing
- **WHEN** `python3 benchmarks/harness.py summary --file missing.jsonl` runs and that file does not exist
- **THEN** stderr shows `run log not found` with the path, and the exit code is 2
