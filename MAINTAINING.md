# Maintaining

What you need to know to change this skill without quietly breaking it.

## How we work

The working agreements (where you work, commits, releases) are in `.claude/CLAUDE.md`; this file is the maintenance guide. The **current behavior** of each part is in `openspec/specs/`, and where a document and the code disagree, the code wins. A change in behavior goes through a change: `/opsx:propose` → `/opsx:apply` → `/opsx:archive`. Before archive, the regression suite in "Before you change anything" below must be green; how heavy a change may be is under "Size and pace" in `.claude/CLAUDE.md`.

## How the generator is built

The generator lives in the package `scripts/archimate_kit/`, one module per responsibility. `MODULES` in `__init__.py` fixes the load order: each module imports only from modules that come before it. The one exception is `layout`, which reads two checks from `geometry`; that import sits at the bottom of `layout.py`.

| Module | Contents |
|---|---|
| `notation`, `constants`, `icons` | types, relationships, colors and icons (read from `data/archimate-3.2.json`); layout and drawing constants |
| `specfile`, `messages` | `load_spec()`, the only place where the plugin scripts read a spec (`benchmarks/` still reads its own); `pluralize()`, the column widths and `migrate_hint()` (one `WARNING` per file per process that names `--migrate` for a 0.x name) |
| `model`, `rules`, `validate` | the element tree; `NESTING_RULES` (read from `data/notation-rules.json`) and the project rows; `validate()` with the three notation rules |
| `routing`, `layout`, `geometry` | anchors and routes; the 1D and 2D layout with route repair; the geometry checks |
| `render_svg`, `library`, `legend`, `plantuml`, `embed` | the output: SVG, notation library, legend, PlantUML, embedding and the metrics hook |
| `text`, `errors`, `cli` | text width, `SpecError`/`UsageError`, the command line |

On top of the generator sit the modes, which load only when needed (`ON_DEMAND` in `__init__.py`):

| Module | Contents | Entry point in `scripts/` |
|---|---|---|
| `chain` | the chain behind `--chain` and `--view` | `archimate-view.py --chain` |
| `checks.geometry`, `checks.nesting` | the geometry check and the nesting check | `archimate-view.py --check-geometry`, `archimate-view.py --check-nesting` |
| `environment`, `rasterizer` | the environment check; rasterizer detection and the ladder | `archimate-view.py --doctor` |
| `exporters.drawio`, `exporters.archi` | the draw.io and Archi exports | `archimate-view.py --drawio`, `archimate-view.py --archi` |
| `facade` | the generator's names as `A.<name>`, for the modes | — |

Besides `archimate-view.py`, `scripts/` holds only `doctor.sh`. The 0.x names (scripts, flags, spec keys, house rules, embed markers, the metrics log) are only in `archimate_kit/data/migrate-0x.json`, the table that `--migrate` converts files with; no other mode reads it, and `test_messages.py` checks its structure. Internal code, the tests and `benchmarks/` import the package, never a script. A module in `MODULES` imports a mode only inside a function (`test_package.py` guards this). `archimate-view.py --doctor` loads `environment.py` by path, without the package: on a Python that is too old, the check must still be able to say so.

`archimate-view.py` is the facade: the command-line entry point. Every name you look up on it comes live from the module that defines it (`lookup()` and `ORIGIN` in `__init__.py`). That keeps even a value that a module rebinds at run time correct, such as the spec's folder, where the search for the house rules starts (`_spec_dir`). If you add, rename or move a name, update `ORIGIN` with it; `test_package.py` fails as long as that table and the modules disagree, and also when a module imports from a later module. Every entry point sets `sys.dont_write_bytecode`, so no `__pycache__` ends up in the skill folder.

## The nesting table: data and generated table

The type-pair table that decides which nestings are allowed has **one source**: `plugins/archimate-kit/skills/view/scripts/archimate_kit/data/notation-rules.json`, loaded as `NESTING_RULES`. `python3 tools/gen_rules_md.py` generates the tables in `references/notation-rules.md` from it, between two markers; the prose around them stays handwritten. `test_rules_md.py` fails as soon as the tables no longer match the data.

On the diagram in `docs/architecture.md`, the link between the table and the data is the **only association**.

## Adding a type pair

If you hit a nesting that is meaningful but makes the script fail, that is **not a problem with your diagram but a change to the notation rules**. If the pair holds for only one project or vault (not a matter of language, but a local agreement), the row does not belong here: it goes in that project's `.archimate-kit/house-rules.md` as a **project row** (`_load_project_nesting_rules` in `archimate_kit/rules.py` reads and checks that block automatically; see `plugins/archimate-kit/skills/view/references/background/notation-rules.md` §Project rows). The three steps below apply only when the pair should hold across projects:

1. **Propose it.** This is a rule for every future diagram, not an exception for the one you are working on.
2. **Add the row to `archimate_kit/data/notation-rules.json`**, with a `rationale` that says *why* the row exists. Form: `{"container": [...], "nested": [...], "relation": "...", "direction": "source"|"target", "conformance": "standard"|"tolerated"|"deviation", "when": "...", "note": "...", "rationale": "..."}`; `when` is the condition the table shows, `note` a short comment on it.
3. **Run `python3 tools/gen_rules_md.py`**: it puts the row in the table in `notation-rules.md`.

**Fill in the direction column deliberately.** Ask which way the relationship runs, not which pattern most rows follow. Two of the documented corrections in `background/notation-rules.md` are direction errors that arose exactly that way ("usually the source, so this one too"), and they stayed latent until a diagram used the pair for the first time.

**Base the conformance on evidence, not on a hunch.** `standard` is standard nested notation that the language itself allows. `tolerated` is encapsulation: the nested element exists only inside its carrier, and the row carries a strict condition. `deviation` departs from the metamodel on purpose and must be read that way. A row with the wrong conformance looks better founded than it is.

After the change, run `--validate` on **all** existing specs, not just the one for your new diagram. A new row can turn an existing line into a missed nesting, and `archimate-view.py --check-nesting` will report it.

## Core and background

The skill docs are split to keep the reading load at the start small. **The core** (`SKILL.md`, `references/procedure.md`, `notation.md`, `notation-rules.md` and `view-types.md`) is what an agent reads phase by phase, following the reading plan in `SKILL.md`. **The background** (`references/background/`) it reads only when an error message, a symptom row, the reading plan or a question points to it.

- **What a core section may hold:** a rule, the decision point at which it applies, and the command or table the agent then needs. No "why", no measured case, no history, and no second wording of a rule whose source is elsewhere. Rationale, history, measured cases and renderer reference belong in the background file for that core section; an anecdote creeping back into the core is how the reading load grows again.
- **One source per rule.** The route (SVG by default, text on request) is only in `SKILL.md` Step 2; the review gate, the switch point and moving the gate only in `procedure.md` §4; the outcomes of step 5 only in the wrap-up of `SKILL.md`, and the ladder in `procedure.md` §7. A count of the checks or chain steps does not go in prose: the chain table and the output are the source.
- **Anchors.** References are a file name plus a § number (`notation.md §5.1 principle 4`), because scripts, error messages, specs and measurements cite them. These stay: `## 2.` and `## 10.` (stubs) in `procedure.md`; §2, §5, §5.1 (with the principles as `**N. …**`), §6, §8 and §9 in `notation.md`; and the headings with the rule IDs and `## Project rows` in `notation-rules.md`. Background headings start with the number of the core section they belong to (`### 5.1 principle 4: …`, `### 8.7 …`, `## Project rows: …`), so a reference stays mechanically checkable.
- **Reading budget** (bytes, with `wc -c`): `SKILL.md` ≤ 6,000; `procedure.md`, `notation.md` and `notation-rules.md` each ≤ 8,500; `view-types.md` unchanged. The reading load at the start (`SKILL.md`, `procedure.md`, `notation-rules.md`, `view-types.md`) stays ≤ 25,500, and ≤ 34,000 with `notation.md`. If you add something to the core, remove something elsewhere in that file or move it to the background. `test_reading_budget.py` enforces these limits; where the core was already above them at 0.17.0, the test holds a ceiling that may only go down. The tables in `notation-rules.md` change only together with `NESTING_RULES` (generated, see above).

## The leak check

The repo must hold no confidential or third-party content: no internal names, private paths or notes. `tools/leak_check.py` makes sure it stays that way:

```bash
python3 tools/leak_check.py .
```

**Run it before every push, not after.** That is not overkill: a search by hand misses what a fixed list of patterns catches every time, because the next leak never looks like the last one.

It reads every text file, itself included. That includes `.svg`, which carries visible text and ships in the plugin, and `.puml`, which carries the same labels. It also reads `.html`, which carries visible text, although no `.html` is tracked or generated today. It skips `.git`: the folder, and the file of the same name that a git worktree has instead. In the private repo, recognized by `benchmarks/register.md`, and only when the private pattern file ran, it also skips the paths that the public export leaves out (the `EXCLUDE` list of `tools/export_public.py`, imported rather than copied): they are private working files that never ship. The report lists them on a `left out:` line. In any other tree, the public repo included, and in a run without private patterns, those paths are scanned: its own archived changes are public, and anyone can commit the marker file. `tests/test_leak_check.py` checks every pattern and every exemption on a small tree, with a pattern file of dummy names.

**Two kinds of patterns.** The structural ones are in the script, because they name nothing: wikilinks, home folders on macOS and Linux, and the dated provenance claim and the stated cause in Dutch and in English. The named ones would leak the very names they guard against, so they live in a private file outside the repo: `$LEAK_CHECK_PATTERNS`, or by default `~/.config/archimate-kit/leak-patterns.txt`. One pattern per line, the reason in square brackets and then a Python regular expression, such as `[internal name] \bExampleCorp\b`; blank lines and `#` lines are skipped. The second line of the report says how many patterns of each kind ran. Without the file only the structural patterns run, and that line says so: in CI, and in a contributor's clone, that is all there is. A file that `$LEAK_CHECK_PATTERNS` names but that is missing, a line that is not a pattern, or a pattern file that lies inside the scanned tree (a copy there would be committed and published; compared by device and inode, so another spelling of the path or a symlink does not hide it) stops the check with exit 2. In the private repo, recognized by `benchmarks/register.md`, step 4 of the regression suite requires the private file with at least one pattern: without it that step is red. In the public tree it passes on the structural patterns.

If the script flags something that does belong there, add it to `EXEMPTIONS` with its **reason**. An exemption without a reason sooner or later becomes a hole.

Put the names you guard against in your private pattern file. A generic pattern for capitalized words was tried and rejected: it matches `SVG-route` and `JSON-spec` just as readily. The stated-cause pattern still has a smaller form of that problem: ordinary prose after `Cause:` or `Reason:` that opens with a term such as `SVG-route` is a hit too. That is accepted, because a missed leak costs more than one exemption; give such a line an exemption with its reason.

## The public tree

The public repo started as a filtered export, not a mirror of the history: `tools/export_public.py` writes the tree of a ref, minus the paths in its `EXCLUDE` list, as one commit in a fresh repo without a remote. That commit is the first one of this repo; since then the work happens here, and the script is kept in case a fresh export is needed.

```bash
python3 tools/export_public.py main ../archimate-kit-public \
    --author "Bart Du Bois <252159132+bartMakeHay@users.noreply.github.com>"
```

`--author` is required and sets both author and committer; the date is the commit date of the ref, in UTC. Nothing comes from the git config or the `GIT_*` variables of the machine that runs it, so a public commit never carries a private address. After the commit the script compares the exported files with `git ls-tree -r <ref>` minus the exclusions; a tracked file that a `.gitignore` matches is kept. If git fails or the lists differ, it removes what it wrote and exits 1. Each excluded path has its reason in that list; all three are maintainer-only working files: the measurement notes (`benchmarks/register.md`), the run log of the paid agent runs (`benchmarks/harness-runs.jsonl`) and the archived changes (`openspec/changes/archive/`). Nothing in the tree may depend on them. `.gitignore` names the run log too, so a run on a public clone cannot commit it; the private repo tracks its copy on purpose, and `.gitignore` does not affect a tracked file. Before you publish, run the whole gate in the export, and the leak check with your private pattern file. A tree without history passes the gate: the bare check then sees one commit, `harness.py summary` says there are no runs yet, and the tests that read the run log or the notes skip that part with a `note` line.

## The examples, and why one must stay bare

`references/examples/` holds three, with different roles:

| Spec | Layout? | Diagram next to it? | Purpose |
|---|---|---|---|
| `generator-chain.json` | yes | yes | show what a finished diagram looks like |
| `workflow.json` | yes | yes | the same, larger and with more nesting |
| `order-process.json` | **no** | **no** | work through the route yourself |

The third exists because the first two fail as an exercise, in two ways at once:

- **The diagram was already there.** An agent reads it and confirms it instead of doing the work. In one measurement, the same task cost more than four times as much without the bundled `generator-chain.svg` as with it. Every time and cost measurement on such an example comes out too favorable.
- **The spec already carried a layout.** The agent noticed that correctly and skipped the gate between model and layout: exactly the step that sets this skill apart from "run this script". As a result, no run had tested that step.

So `order-process.json` has **no** `pos`, `size`, `route` or `anchor`, and no `.svg` sits next to it. A `.gitignore` in that folder keeps `order-process.svg` out of the repo, so a successful exercise does not use up the example for the next reader. **Do not remove that rule** because showing the result seems handy: within one commit, the third spec would be a second copy of the first two.

### The bare check

That `.gitignore` covers only one of the three ways the exercise gets used up. It stops `order-process.svg`; it does not stop `pos` fields from landing in the **spec itself** and being committed. That is why the rule is enforced by machine:

```bash
python3 benchmarks/bench.py --bare-check
```

The spec marks itself with `"_bare": true` at the top. Everything in `benchmarks/` counts regardless, by location rather than by flag, so a new bench spec cannot dodge the check by forgetting the flag. Elsewhere the check reads the flag only on the specs in `CORPUS` in `bench.py`: a new bare example goes into that list too. The check asks three questions:

1. does the spec on disk carry a layout field: `pos`, `size`, `route`, `anchor`, but also the auto-layout hints `layout`, `gap` and `width`?
2. has an `.svg` of the same name ever been in the history, or is one in the index? It carries every coordinate, so it is a complete answer key.
3. did the spec carry layout fields in an earlier commit?

The check follows renames (`git log --follow`): questions 2 and 3 apply to every name the spec ever had, so a renamed spec also brings along the history of its old name. `test_bare_check.py` checks this in a temporary repo.

An `.svg` that sits next to the spec locally is **not** an error: it is the result of a successful exercise, and that is what the `.gitignore` is for.

> **Why a check and not an agreement.** The damage cannot be undone. Git does not forget: a `git rm` or a revert leaves the blob reachable, and this repo is published as a marketplace, so rewriting history with a force push costs more than it is worth. You do not repair a contaminated spec; you retire it and make a new one. That is exactly the kind of risk the generated-table rule above also carries: otherwise it lives only in someone's head.

If git does not run, the check says **out loud** that it checked only the spec on disk and not the history. That is the same conservative choice as in rasterizer detection: *cannot be determined* must never read as *fine*.

What the example shows: the generator's 2D layout turns it straight into a diagram that **passes the geometry check**. So the exercise lies in the gate and in the review, no longer in moving boxes. (With `"layout": "row"` you get the old 1D diagram with twenty findings; the tests use such a copy where they need a red diagram.)

## The environment check

`archimate-view.py --doctor` determines whether an environment can run the route (`doctor.sh` is a thin wrapper that only reports a missing python3 and otherwise runs `archimate-view.py --doctor`; `--start` calls `check()` in-process): python3 with a complete standard library, the four chain steps on an example spec, and a **suitable** rasterizer. That last nuance is the point: ImageMagick without the librsvg delegate is rejected, because a mangled render is worse than none.

Rasterizer detection lives in `rasterizer.py` (`archimate_kit/rasterizer.py`; the chain, `archimate-view.py --chain`, renders with the same ladder, and the environment check in `archimate_kit/environment.py` uses it). It must answer three questions in turn, and it is tempting to skip two of them:

1. **Does the command exist?** `shutil.which()`.
2. **Is it really ImageMagick?** `is_imagemagick()`. Skip this, and on Windows `which("convert")` finds the system tool `C:\WINDOWS\system32\convert.exe`, which converts FAT to NTFS. Without this question, the environment check gives **exit 0 on a machine without ImageMagick**.
3. **Does it render through librsvg?** `imagemagick_uses_rsvg()`. `None` here means *cannot be determined*, and that counts as **not usable**. That is the conservative side: exit 1 only says that a human looks at the diagram, while a wrong exit 0 silently drops step 5.

`test_rasterizer_detection.py` imports `rasterizer.py` and tests both functions against real command output: three kinds of `-list format` (librsvg, XML delegate, no SVG line) and three kinds of `-version` (real ImageMagick, the Windows namesake, and a command that does not start), plus the ladder itself: the order, an ImageMagick namesake that is skipped, `cairosvg` last, and nothing found (10 cases). This exists because the detection cannot be tested on a machine without ImageMagick: the output of such a machine is the test data. If an environment turns up that reports a different rasterizer, add its output as a case. `test_rasterizer.py` tests the rendering side (which rung succeeds, what falls through) with PATH stubs.

> **`qlmanage` does not count, in the environment check or in the chain.** `qlmanage -t -s N` does not scale the diagram but crops it to the top-left corner (measured: a square `N×N` file), so its PNG is not a picture of the diagram. Counting it would give exit 0 for `--doctor` on a macOS machine with only `qlmanage`, while `--chain` reports `PNG         NONE`. So the environment check names it in a `WARN` line and exits with 1, just as without a rasterizer; `--start` shows the same outcome.

> **One implementation.** All checks are in `archimate_kit/environment.py` and `archimate_kit/rasterizer.py`; `archimate-view.py --doctor` is the entry point. `doctor.sh` no longer detects anything itself: without python3 it says so with exit 2, and otherwise it runs `archimate-view.py --doctor`, with the same output and exit code. `test_doctor.py` tests both paths.

## Releases

The version is in two places that must match: `version` in `plugins/archimate-kit/.claude-plugin/plugin.json`, and the git tag.

> **`validate` and `tag` do not check the same thing.** `claude plugin validate` checks the **manifests**; it does not touch `SKILL.md`. Only `claude plugin tag` checks the skill's frontmatter. That difference was costly here once: an unquoted `: ` in the description broke the YAML, the skill loaded with **empty metadata**, and `validate` cheerfully reported *passed*. So run both.

```bash
claude plugin validate . --strict                                                # marketplace.json
claude plugin validate plugins/archimate-kit/.claude-plugin/plugin.json --strict  # plugin.json
claude plugin validate plugins/archimate-kit/skills --strict                     # the skill
claude plugin tag plugins/archimate-kit --dry-run                                # checks frontmatter and versions
claude plugin tag plugins/archimate-kit                                          # creates the tag
```

Copilot users have no versioning: they copy the folder. So announce a breaking change in the commit message and in CHANGELOG.md, which the README links to, not just in a tag. A renamed flag, script, spec key or path also gets a row in its upgrade section there.

## Measurements

`benchmarks/bench.py` characterizes every spec in fixed numbers: its shape (size, nesting, containers that need a 2D grid) and its **baseline**, the number of geometry findings the bare auto-layout leaves behind. It runs for free and deterministically:

```bash
python3 benchmarks/bench.py
```

There are two reasons to run it when you change something.

**The `bare` column is the optimization measure.** If you work on the auto-layout, this is the number that must go down, and you see it without a single agent run. The corpus stands at **0** findings today (before the 2D layout: 110, of which 54 lines through a box and 23 close parallel lines; after the first 2D layout, 9). The four bench specs are also at 0. What is left to gain lies in the soft signals: bends and lines across a container header (`--measure`).

**Specs as an agent writes them.** `benchmarks/agentspecs/` holds twenty-six specs that agents wrote from the text bench (`benchmarks/bench-text.md`), each after `--nest`, and that were translated into English since (labels and ids; the structure is unchanged). They are less tidy than the handmade corpus: an agent may, for instance, leave a relationship from a component to a grandchild in place. `agent-14` through `agent-18` are the tail: the specs of agent runs that needed four to thirteen rounds, as they stood at the first `--view`. `agent-19` through `agent-22` come from a holdout of 57 earlier agent specs, and `agent-23` through `agent-25` from the measurement of the fast path in the procedure: in each case the specs that were red before the layout learned to route long lines through lanes. `agent-26` comes from the measurement of a shorter reading load (a model written flat) and is still red even with the dummy nodes. `python3 benchmarks/bench.py benchmarks/agentspecs/*.json` stands at **5** in total today (22 of the 26 green); before the dummy nodes it was 13, and in Dutch, before the translation, 1. English labels wrap at other places than Dutch compounds, so boxes change size: `agent-16`, `agent-23` and `agent-25` (2) turned red with the same structure. Those four specs are the next layout problems to solve. That is the measure closest to real use.

**The `now` column is a regression check over the whole corpus.** Every spec should be at 0, including the bare `order-process`. That covers step 5 of the regression suite below in one command, and more broadly: the example specs as well, not just the skill's own diagrams.

The hook that counts the layout loop mechanically is `log_metrics()` in `archimate_kit/embed.py`, and it is inert by default: without `$ARCHIMATE_METRICS_LOG` nothing happens. A `--chain` call leaves **two** lines (none on exit 2): a `check-geometry` line with the same keys as the standalone check, written by the same helper (`log_check_metrics` in `archimate-view.py --check-geometry`), so that the round count `grep -c '"kind": "check-geometry"'` adds up, and a `chain` line with the outcome of the round. The chain writes no `validate`, `render` or `legend` line. The 0.x keys and kinds (`soort`, `controle`, `totaal`, …) are listed with their new names in `data/migrate-0x.json` (`metrics_log`); the harness reads both.

**The harness measures the agent run itself.** `benchmarks/harness.py` measures what a headless run on the skill consumes. `static` (free) counts the bytes and estimated tokens of the reading per phase, and the output per script call, for a ref. `run` starts two-turn runs in isolation with a quality gate of seven criteria (dry by default; `--execute` counts against the usage limit and first asks for a pilot). `summary` shows the median and spread from the run log, `benchmarks/harness-runs.jsonl`, which `run --execute` starts and appends to; in a clone without it, `summary` says there are no runs yet. The log is append-only. The oldest runs keep their Dutch keys and values, byte for byte (where the log holds them, a test pins them). `read_runlog` reads them under the English names through one alias table (`OLD_RUNLOG_KEYS` and its neighbors in `harness.py`), so `summary` and the pilot check see one form. Never rewrite those lines. A new name for a run log key changes no number and so no version, but the key `harnas` in the blob of `config_hash` stays: a new name there changes every hash and voids the pilot. Since `EVALUATION_VERSION` 3, only the result decides whether a run passes: criteria 1, 2, 3 and 7 true, not aborted, and no denial of class `allowlist`. The process criteria 4, 5 and 6 are still computed and appear in `quality_gate`, but they are diagnostics and do not fail a run. If you change the prompts, flags, tool lists, effort, the isolation, or the definition of a valid run (which denials count: `allowlist` fails a run, `unresolvable` counts separately), raise `HARNESS_VERSION` and measure both arms again. If you change only how the stream is judged (the gate's criteria and which of them decide whether a run passes, the definition of a spec change or a check call, which check lines count as a round, which JSON is the final spec, how the cost of a run is read from the result events), raise `EVALUATION_VERSION`. That needs no new pilot and no new runs: it is stored as `evaluation` in every run log line, and `summary` keeps runs under another version in separate rows. A run's `usd` counts every turn once. Under `claude` 2.1.337 a resumed turn reports the session total in `total_cost_usd`, so the harness takes each turn's own cost from `model_usage_since_last_result`; without that field it takes the difference with the turn before, but only when `modelUsage` shows it. `total.cost_basis` says `per_turn`, `cumulative` or `sum`. Everything about setup, isolation, criteria and budget is in the `agent-measurement` spec; `benchmarks/test_harness.py` tests it without a single call that counts against the usage limit.

With `--bare-check`, the same script carries the guard that keeps a measuring instrument a measuring instrument; see "The bare check" above.

> **The findings exist as data.** The geometry check (now `archimate_kit/checks/geometry.py`) is split into `findings(spec)`, which returns the nine checks as a dict, and `check_file(spec_path)`, which prints them. If you add a tenth check, put it in its place in **that dict**: the key order is the reading order of the report, and `bench.py` reads the same keys.

## The performance gate

`tools/perf_compare.py` compares two checkouts, each a folder or a git ref (a ref goes into a temporary worktree). It blocks a change that makes the kit slower, pushes a core doc over its reading limit, or leaves more layout findings:

```bash
python3 tools/perf_compare.py origin/main .     # about 2 min; --reps, --spec and the thresholds are options
```

It runs `--view --no-png` five times on every spec of the corpus, alternating which side goes first, each call on a fresh copy in its own temporary folder. The corpus is the union of both sides' examples and `benchmarks/bench-*.json`; a spec that the head removed is listed, not gated. It measures the core docs, runs `--start` and `--estimate` on `benchmarks/bench-text.md`, and prints one Markdown table and a verdict. The bytes that `--start` and `--view` print are in the table without a threshold. Exit 1 blocks:

- **The reading budget.** A core doc or sum of the head exceeds its limit in `test_reading_budget.py` (the larger of `BUDGET` and `CEILING`). The gate loads the base's test and measures both trees with it, so a head that renames, raises or deletes its own budget changes nothing; a missing doc counts as 0 bytes. Ceilings only go down, so the head's own limit applies only where it is stricter, and the table shows every limit the head changed. Only when the base has no such test does the head's apply.
- **Findings.** A spec has more findings on the head than on the base (the counts on `GEOMETRY`, `NESTING` and `CANVAS`); `--view` exits 1 on the head and 0 on the base; the head no longer prints a summary line that the base prints; or `--view`, `--start` or `--estimate` fails or times out on the head and not on the base. A changed `Metrics:` line is a note, and so is a spec that fails on both sides.
- **Time.** Over the specs that run on both sides, the head's total of median times is more than 25% slower (`MAX_SLOWDOWN`) *and* at least 0.5 s slower (`MIN_SLOWDOWN_SECONDS`); or one spec whose base median is at least 1 s (`SPEC_FLOOR_SECONDS`) is more than 25% slower. The floors keep Python's start-up jitter from tripping the gate. A call that runs longer than 60 s (`CALL_TIMEOUT`) times out; that side skips the spec's remaining repetitions, and the spec counts as failed, not as slow.

Exit 2 is a usage error, and exit 3 means the gate itself broke (a bug, not a verdict on the change). On SIGTERM it removes its worktrees and temporary folders and exits 143.

The times mean something only when one machine runs base and head back to back; a loaded machine can make a 5-second test take 40. On a laptop, two runs of the same code differ by about 1%, well inside the 25%. The 25% does not catch everything: a step that doubles in cost but takes a small share of the run time can stay below it. `tests/test_perf_compare.py` breaks a fresh copy of the head in each way above, checks that the gate turns red, and green again once the break is gone.

`.github/workflows/perf.yml` runs the gate on every pull request (in a private copy of the repo it skips its jobs, as `ci.yml` does). The base is the first parent of the merge commit, and the gate that runs is the base's copy of `perf_compare.py`, so a pull request cannot loosen the gate that judges it; only when the base has none yet does the head's copy run. The workflow writes the table to the job summary and, for a pull request from this repository only, to one comment that it updates on every push. Only that job can write to the pull request, and it runs no code from it. The paid agent measurement (`benchmarks/harness.py run --execute`) is deliberately not in the workflow: it counts against the usage limit, so the owner starts it by hand.

## Before you change anything: the regression suite

The regression suite is one script, with the expected values in it:

```bash
python3 tools/regression.py          # the full suite, ~4 min on 12 cores (test_harness.py alone takes 3.5 min)
python3 tools/regression.py --serial # one step at a time, in the script's order, ~5 min
python3 tools/regression.py --fast   # ~15 s: without test_harness, test_chain, test_metrics_hook,
                                     # the chain on the corpus, and bench.py
```

The steps run in parallel, one per CPU (`REGRESSION_JOBS=<n>` sets the number), each with its own `TMPDIR`; their lines appear in the order in which they finish. Exit 0 = all green. The script is the **source of the expected values**; this section says what it covers and why.

**CI** runs in three workflows on every pull request. `.github/workflows/perf.yml` runs the performance gate (see "The performance gate" above). `.github/workflows/dco.yml` runs the DCO check (job `dco`): `tools/dco_check.py BASE HEAD` on the pull request's `base.sha..head.sha`, with the full history. Every commit must carry a `Signed-off-by` trailer with its author's email (case ignored); merge commits are skipped. A commit whose author email ends in `[bot]@users.noreply.github.com` (Dependabot) is exempt: a rule on the email suffix, not a verified identity, since anyone can set such an email. On a failure it lists each such commit with the fix (`git commit --amend -s`, `git rebase --signoff`) and exits 1; git output it cannot read with certainty (a count that differs from `git rev-list --count`, a hash that is not 40 hex characters) is exit 2. As in `perf.yml`, the script comes from the base (`base.sha`, the commit the range starts at), so a pull request that only edits `tools/dco_check.py` does not change the verdict. The workflow file, however, runs from the pull request: one that changes `.github/workflows/` can change what runs, or drop the check, and the same holds for `perf.yml`. So review every change to `.github/workflows/`. `dco` is a required check in the ruleset on `main`, alongside the `ci.yml` and `perf.yml` jobs. It runs on the runner's own Python, with no container, so it is not one of the lower-bound twins below. `.github/workflows/ci.yml` runs the whole gate, in four jobs:

- the same suite, in the official containers `python:3.11-slim` (the lower bound) and `python:3.15-slim` (the newest), with the full git history, which the bare check and `test_spec_citations.py` need. The container has no `claude` CLI, so step 4b is skipped there. On 3.15 the job then runs `benchmarks/harness.py static` against the repo (about a minute, free and offline), which `test_harness.py` only tests on a small repo; it catches a crash, not a change in the numbers;
- the three `claude plugin validate … --strict` calls (`manifests`);
- `openspec validate --all --strict` (`openspec`);
- the smoke test on `ubuntu-24.04`, `macos-latest` and `windows-latest`, on Python 3.11. `tools/smoke.py` runs each main mode once on a temporary copy of `order-process.json`: `--version`, `--doctor` (0 or 1), `--validate`, a render to a file, `--view --no-png`, `--embed` into an LF document, `--plantuml`, `--drawio` and `--archi` (nine checks). It checks the exit codes and the files they write, which must be LF on every platform. On Linux and macOS the job also runs `test_install.py`, which installs the skill into a fresh git repo as a Copilot user would and checks the copy. Not on Windows: `install.sh` is bash, and there `bash` may be WSL rather than Git Bash.

The smoke runs the same on your machine: `python3 tools/smoke.py`. The performance gate and the DCO check also run locally: `python3 tools/perf_compare.py origin/main .` and `python3 tools/dco_check.py origin/main HEAD`. In a private copy of the repo, such as a fork made private, all three workflows skip their jobs to save Actions minutes (`dco.yml` has no manual start: without a pull request there is no range); then run the suite yourself in a fresh clone on both versions (`uv run --python 3.11 python tools/regression.py`, and the same for 3.15). Starting a workflow by hand runs every job of it; do that once before a release.

**The lower bound** is the oldest CPython version that upstream still supports (devguide.python.org/versions). After each end of life in October, raise it in the next minor release: `MIN_PYTHON` in `archimate_kit/environment.py`, the requirement in README.md, the lower-bound container in `ci.yml`, the `python-version` of the smoke job, and the container in `perf.yml`. `test_twins.py` fails if these five disagree. To raise the newest version in CI, change only the second container.

There is no test framework: every `test_*.py` in `tests/` (and `benchmarks/test_harness.py`) is a standalone script that you can also run on its own with `python3` from the repo root.

| Step | What | Why |
|---|---|---|
| 1, 1b | `--validate`, `archimate-view.py --check-geometry` and `archimate-view.py --check-nesting` on the three examples; no geometry check on the bare `order-process` | the model is valid, the geometry clean, the nesting complete. The bare exercise spec should fail the geometry check, because no layout was applied on purpose |
| 1d | `--chain` on eleven specs (examples, `docs/`, benches), each with a target path in a temporary folder | exit 0 for all eleven, the bare ones too: the 2D layout lays them out without findings |
| 2 | all test scripts, each with its `N test(s) passed` | see the table below |
| 3 | `archimate-view.py --doctor` | 0 or 1, never 2. Whether it is 0 or 1 depends on the rasterizer on the machine |
| 4, 4b | `leak_check.py .` and `claude plugin validate` on the marketplace, `plugin.json` and the skills (only if the `claude` CLI is present) | no references to the source environment; valid manifests and frontmatter |
| 5 | `--validate` and the geometry check on `docs/structure` and `docs/rollout` | the diagrams that describe the skill meet its own standard |
| 6, 6b | `bench.py --json` (columns `bare` and `now` at 0 everywhere) and `bench.py --bare-check` | the findings across the whole corpus, and the bare specs are still bare, in the git history too |

Besides the regression suite, `openspec validate --all --strict` must be green (CI pins the CLI to `@fission-ai/openspec@1.14.0`; from 1.14.1 on, `--strict` fails on requirement texts longer than 500 characters, which the English rewrite of the specs splits).

**The test scripts and what they guard:**

| Script | Guards |
|---|---|
| `test_golden.py` | the committed diagrams (`docs/*.svg`, `generator-chain.svg`, `workflow.svg`, `notation-library.svg`) are byte-identical to what the generator makes now; the PlantUML output of the three examples equals `testdata/golden/*.puml` and counts 39, 47 and 30 macro lines. For an intended change: `python3 test_golden.py --update`, and review the diff |
| `test_plantuml_and_archi.py` | every type and every relationship exists as a macro in Archimate-PlantUML 3.2.1 (a fixed list in the test, no Java needed); the Archi export is valid XML with as many elements and relationships as the spec, deterministic, and `--link` decodes back to the same document |
| `test_rules_md.py` | the tables in `notation-rules.md` are up to date with `data/notation-rules.json` (`tools/gen_rules_md.py --verify`) |
| `test_twins.py` | `rasterizer.py` reads the same `MAX_WIDTH` as the layout; every SPDX header names Make Hay BV as the copyright holder, and the marketplace names it as owner too |
| `test_notation_data.py` | the notation and rule data match the code: every layer, shape, icon and marker exists, the `drawio` and `archi` columns cover all types and relationships, and every nesting row names known types, relationships, directions and conformance |
| `test_messages.py` | `pluralize()`, the `--migrate` hint, the structure of `migrate-0x.json`, that no script under a 0.x name is left, and that no script reads a spec on its own |
| `test_backticks.py` | what `SKILL.md` and `references/` quote as output between backticks (`GEOMETRY`, `RESULT`, `Metrics:`), a script also prints; no renamed label (`GEOMETRIE`, `UITKOMST`, `Meetregel:`) is still quoted. What is not output (type names, file names, colors) is in the test's exemption list, with a reason |
| `test_reading_budget.py` | the core docs stay within their reading budget (§Core and background); where they are already above it, they may not grow beyond the ceiling in the test |
| `test_chain.py`, `test_flags.py`, `test_embed.py` | the chain; the flags (one mode per call, loud errors with exit 2, `--help`, `--version`, `--`, UTF-8 on every console); embedding, with a 0.x block only named in a `WARNING`, with duplicate blocks merged and the language taken from the house rules |
| `test_route_snap.py`, `test_parallel_lines.py`, `test_shared_instance.py` | check 9, loose manual routes, the shared generator instance |
| `test_drawio.py` | the draw.io export (`archimate-view.py --drawio`): shapes, nesting as `parent`, no edge for a nesting relationship, anchors; renders only if `drawio` is on the PATH |
| `test_rasterizer_detection.py`, `test_rasterizer.py` | rasterizer detection and the ladder, with recorded output and fake commands |
| `test_modeling_rules.py` | the error paths of `validate()`: a line next to a nesting, a `(Type)` suffix (including no false alarm on `(and)` or `(v2)`), a nesting without a relationship (with the suggested relationships, specific row first) and in the wrong direction, the structural errors in the element tree, unknown ids and relationship types, `_intro`/`_key_points`, several errors in one message, implicit relationships to a child or grandchild, and `--validate` with exit 2 |
| `test_project_rows.py` | the project rows from `.archimate-kit/house-rules.md`: a valid row allows the nesting, and every error in the block (two blocks, invalid JSON, not an object, a row that is not an object, empty fields, an old key, a wildcard or unknown type, an unknown relationship, a wrong direction, a pair already in `NESTING_RULES`, a duplicate row, a wrong policy, a wrong `language`) gives exit 2 with its own message; `language` defaults to `en`; the policy (warn, refuse), a 0.x path or block that is not read but named in one `WARNING`, the new file winning, and the search starting from the spec's folder |
| `test_autolayout_repair.py` | the 2D layout's fallback paths on `testdata/hard-bare.json`: the second layout with dummy nodes and the route repair run, the result has no findings, and the diagram is byte-identical to `testdata/golden/hard-bare.svg` (`--update` as with `test_golden.py`). That spec is deliberately *not* a bare exercise spec: the answer sits next to it |
| `test_doctor.py` | the outcomes of `archimate-view.py --doctor` as a whole: exit 2 on a Python that is too old, an incomplete standard library, a script without an example spec, or a failing chain; exit 1 without a rasterizer, 0 with one; the wrapper `doctor.sh`: exit 2 without python3, and otherwise the same outcome as the Python variant |
| `test_install.py` | `install.sh`: the help text, removal (also of the 0.x name), the overwrite prompt, the refusal outside the repo, and a repo install into a fresh git repo as a Copilot user makes it: only `archimate-view` under `.github/skills/`, `name: archimate-view`, the same files as the skill without `__pycache__`, and no dead relative link in the copied `.md` files. Every run gets its own temporary HOME; CI also runs it on macOS |
| `test_bare_check.py` | the bare check follows a renamed spec: a diagram or layout fields under the old name remain a finding; the specs list the same layout fields as `bench.py` |
| `test_leak_check.py` | every pattern of the leak check fires on a small tree, with a pattern file of dummy names; without the file only the structural patterns run and the report says so; a named file that is missing or wrong gives exit 2; the skipped places (the `.git` file of a worktree too) stay skipped, and the report has its fixed form |
| `test_export_public.py` | `tools/export_public.py` writes HEAD as one commit on `main`, without a remote or tags, with exactly the tracked files minus the excluded paths; every excluded path has a reason; a folder that is not empty or an unknown ref gives exit 2 |
| `test_perf_compare.py` | the performance gate on small copies of the plugin: identical copies pass; a slower head (in total and on one spec), an inflated `SKILL.md` (also with the head's own budget raised, renamed or deleted), an extra finding, a finding hidden behind a changed `CANVAS` line, and a failing `--start` each give exit 1; a new spec that only the head runs, and a removed one, do not block; with the breaks removed it passes again; usage errors give exit 2, a broken gate exit 3, and SIGTERM exit 143 with nothing left behind |
| `test_dco_check.py` | the DCO check on a temporary git repo: commits signed off by their author (email case ignored), a Dependabot commit, an unsigned merge commit, and a commit with several sign-offs of which one is the author's pass; a commit without a sign-off, with only someone else's, or with one outside the trailer block gives exit 1 and is named with the fix; a lookalike bot email is not exempt; a subject with the control characters `\x1f` and `\x1e`, together or alone, cannot invent a commit or crash the check, and is printed with escapes; git output of an unexpected shape (count, hash, number of fields) and a bug give exit 2 without a traceback; an empty range passes; usage errors and an unknown ref give exit 2 |
| `test_spec_coverage.py` | every name of the public interface appears in a spec: the modes and options from `cli.py`, the 0.x names that `--migrate` converts in a file (`migrate-0x.json`), the exit codes per mode (returns and `sys.exit` down into the functions called, `doctor.sh` included), the labels and openings of printed lines, the `RESULT` pieces, the kinds and keys of the metrics hook, the environment variables, the spec keys from the schema, the keys of the `notation-rules` block, and the temporary files. Whatever the test cannot trace fails. The specs are `openspec/specs/` with the deltas of the open changes applied, without `agent-measurement` and `repo-guards`; an exit code counts only in a requirement about that mode. What needs no spec is in `ALLOWED`, with a reason |
| `test_spec_citations.py` | the reverse of `test_spec_coverage.py`: every path, script and `--flag` that a spec quotes between backticks (`openspec/specs/` and the deltas of the open changes) still exists. An open change takes precedence: what an open delta modifies, removes or renames no longer counts in the main spec. A path, even a bare name, is a tracked file or a tracked folder under one of the roots in `ROOTS` (the repo, the plugin, the skill, `references/`, `scripts/`, the package, `benchmarks/`, `tests/`, `tools/`); of a command, only the first word counts, plus its flags. A flag is known to the code (`MODES` and `OPTIONS` of `cli.py`, `migrate-0x.json`, and one shared pool from the harness, `bench.py`, `tools/` and `install.sh`) or is listed in `EXTERNAL`. A 0.x flag or script name from `migrate-0x.json` may appear only on a line that marks it as old (`formerly`, `→`, `deprecated`, `alias`) or in a scenario step. A name in a scenario that the repo never tracked, in a folder the repo does not have, is a fixture; a name the repo once tracked is outdated, in a scenario too. The test does not catch a typo in a bare name in a scenario. It needs the full git history: on a shallow clone it fails. An old name, a deliberate typo or a file on an old ref is in `ALLOWED`, with a reason |
| `test_metrics_hook.py`, `benchmarks/test_harness.py` | the metrics hook and the measurement harness, with a fake `claude`: nothing counts against the usage limit; the defaults of `run` (`DEFAULT_*` in `harness.py`) match its help and the spec |

> **`--chain` without a target path overwrites the diagram next to the spec.** Without a second argument, the chain writes `<basename>.svg` in the spec's folder: for `generator-chain.json` and `workflow.json` that is a committed diagram, for `order-process.json` a diagram that uses up the bare exercise. So give every regression and test call a target path in a temporary folder, as step 1d does. The chain's PNG always goes to the system's temporary folder, never next to the spec.

Step 5 is more than tidiness: if the diagrams that describe the skill no longer pass its own checks, that is the first sign that a change broke something. Step 6 covers this more broadly and also records what a change did to the *baseline*; see "Measurements" above.

## What the skill does not know about itself

- **Whether a relationship may exist in the ArchiMate metamodel.** The script checks the type pair of every *nesting*, not whether a `serving` between two arbitrary types is valid. A spec that validates is not a correct model.
- **Whether the picture is right.** Nine checks and the chain's three diagram checks (`OFF CANVAS`, `ON TITLE`, `PORTRAIT`) are mechanical; text size and whether the diagram *says what it should* are not. The diagram title can run over an element, which none of the nine checks sees, because it is not a relationship label; `ON TITLE` catches it, but only in the chain.
- **How wide a label really renders.** Without a renderer, label width is an estimate per character, deliberately generous. `--validate` warns at a likely overflow; `size` is the override.
