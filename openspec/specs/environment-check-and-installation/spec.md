# environment-check-and-installation Specification

## Purpose
The environment check lets a user or agent find out, in a new environment, whether the skill can run in full (exit 0, 1 or 2). It comes in a Python variant and a shell variant, which must give the same result. `install.sh` puts the skill folder where an assistant without a plugin manifest reads it.

## Requirements

### Requirement: Exit 0 for a fully usable environment
The environment check SHALL end with exit 0 and the line `RESULT: fully usable.` when python3 is available, the chain steps on the example spec succeed, and a suitable rasterizer is found.

#### Scenario: Everything present
- **WHEN** `python3 plugins/archimate-kit/skills/view/scripts/archimate-view.py --doctor` or `bash plugins/archimate-kit/skills/view/scripts/doctor.sh` runs on a machine with `rsvg-convert` on the PATH
- **THEN** the output contains `ok    rasterizer → rsvg-convert` and `RESULT: fully usable.`
- **AND** the exit code is 0

### Requirement: Exit 1 without a suitable rasterizer
The environment check SHALL end with exit 1 and the line `RESULT: usable, but without the visual check.` when the environment can run the chain but has no suitable rasterizer, and SHALL then report that step 5 (looking at the diagram) cannot run and must be reported explicitly instead of skipped silently.

#### Scenario: No rasterizer at all
- **WHEN** the environment check runs in an environment with python3 but without a rasterizer
- **THEN** the output contains `WARN  no rasterizer found.` and the sentence `The chain runs here on 5 of its 6 steps.`
- **AND** the output ends with `RESULT: usable, but without the visual check.`
- **AND** the exit code is 1

### Requirement: Chain steps 1 through 4 on the example spec
The environment check SHALL run four steps in a fixed order on the bundled example spec `generator-chain.json` — `--validate`, rendering, the geometry check, and the nesting check — and SHALL stop at the first failing step with exit 2 and a `FAIL` line that names the step.

#### Scenario: All four steps succeed
- **WHEN** the environment check runs on the unchanged repo
- **THEN** the heading `-- chain on the example spec --` is followed first by a line that starts with `spec is valid:`, then by a message that the diagram was written, then by the geometry check without findings, and finally by `0 open cases across 1 spec` from the nesting check
- **AND** the check goes on to rasterizer detection

#### Scenario: A step fails on the example spec
- **WHEN** a chain step fails, for example because the geometry check reports findings on the example spec
- **THEN** the exit code is 2, and the later steps and the rasterizer detection no longer run
- **AND** the last line is `FAIL  step 'geometry' failed — see the message above.`, with the step names `validate`, `render`, `geometry` and `nesting`, in both variants

#### Scenario: Spec error in the example spec
- **WHEN** the example spec contains an unknown element type, so `--validate` gives exit 2
- **THEN** the output first shows an `ERROR` line with the cause of the spec error
- **AND** the output ends with `FAIL  step 'validate' failed — see the message above.` and exit 2, in both variants

### Requirement: Smoke-test diagram in the temporary folder
The environment check SHALL write the generated smoke-test diagram to the system's temporary folder, never to the repo, and SHALL report its location on exit 0.

#### Scenario: A custom temporary folder through TMPDIR
- **WHEN** the environment check runs with `TMPDIR=<directory>` in an environment with a rasterizer
- **THEN** the diagram is under `<directory>` as `archimate-kit-doctor.svg`, reported as `Diagram: <path>`, in both variants
- **AND** the repo is unchanged

### Requirement: Recognized rasterizers
The environment check SHALL consider an environment to have a rasterizer as soon as one of the following is on the PATH or importable: `rsvg-convert`, `inkscape`, `magick` or `convert` with a librsvg delegate, `chromium`, `google-chrome`, or the Python module `cairosvg`. `qlmanage` SHALL NOT count, because the chain does not use it: it crops the diagram. If it is present, the check SHALL report that with a `WARN` line.

#### Scenario: Any one of the recognized rasterizers is enough
- **WHEN** exactly one of the named commands or modules is present in an otherwise empty environment with python3
- **THEN** the output reports `ok    rasterizer → <name>` and `RESULT: fully usable.`
- **AND** the exit code is 0

#### Scenario: Only qlmanage
- **WHEN** in an environment with python3, only `qlmanage` is on the PATH and `cairosvg` cannot be imported
- **THEN** the output reports `WARN  qlmanage (macOS) is present, but it crops the diagram instead of scaling it, so the chain does not use it.` and `WARN  no rasterizer found.`
- **AND** it ends with `RESULT: usable, but without the visual check.` and the exit code is 1

### Requirement: Conservative ImageMagick detection
The environment check SHALL count ImageMagick as a rasterizer only when the SVG line of `-list format` names a librsvg delegate (`RSVG`); an XML delegate, a missing SVG line, or a delegate that cannot be determined SHALL count as unusable, because the internal parser silently mangles complex diagrams.

#### Scenario: ImageMagick with only the internal XML delegate
- **WHEN** only `convert` is present and `convert -list format` shows an SVG line that ends in `(XML 2.9.13)`
- **THEN** it does not count, and the check ends with `RESULT: usable, but without the visual check.` and exit 1
- **AND** the output also reports `WARN  ImageMagick found, but without a librsvg delegate`

#### Scenario: ImageMagick with a librsvg delegate
- **WHEN** `magick` or `convert` is present and the SVG line of `-list format` names `(RSVG 2.40.21)`
- **THEN** the output reports `ok    rasterizer → ImageMagick + librsvg` and the exit code is 0

#### Scenario: No SVG line in the format list
- **WHEN** `convert -list format` shows no SVG line at all
- **THEN** the delegate counts as undeterminable and therefore unusable, with exit 1
- **AND** the warning starts with `WARN  ImageMagick found, but its SVG delegate`

### Requirement: A namesake of convert is not a rasterizer
The environment check SHALL NOT count a `convert` command that is not ImageMagick, such as the Windows system tool that converts FAT to NTFS, as a rasterizer.

#### Scenario: Windows convert without ImageMagick
- **WHEN** the only `convert` on the PATH answers `-version` with `Invalid parameter - -version`
- **THEN** it does not count, and the result is `RESULT: usable, but without the visual check.` with exit 1

### Requirement: Rasterizer detection is tested against real output
The detection functions of `rasterizer.py` SHALL be covered by `test_rasterizer_detection.py`, which feeds them fixed command output from two environments instead of a live installation; the test SHALL end with exit 0 only if all cases pass.

#### Scenario: All cases pass
- **WHEN** `python3 tests/test_rasterizer_detection.py` runs on the unchanged repo
- **THEN** the output ends with `11/11 passed` and the exit code is 0
- **AND** the cases cover the order of the rasterizers, an ImageMagick namesake that is skipped, `cairosvg` as the last option, nothing found, an XML delegate, a librsvg delegate, a format list without an SVG line, a real ImageMagick, the Windows namesake, a command that does not start, and only `qlmanage`, which finds no rasterizer and gives a warning

#### Scenario: A detection that differs
- **WHEN** the detection gives a different answer than expected for one of the cases
- **THEN** there is a `FAIL` line for that case, the output ends with, for example, `10/11 passed`, and the exit code is 1

### Requirement: Two variants, one result
The Python variant (`archimate-view.py --doctor`) and the shell variant (`doctor.sh`) SHALL give the same exit code 0, 1 or 2 for the same environment. So the shell variant SHALL be a thin wrapper with no detection of its own: if `python3` is missing, it reports that with exit 2, with the same heading and `FAIL` form as `--doctor`; otherwise it runs `archimate-view.py --doctor`, with the same output and exit code. All checks live only in `archimate_kit/environment.py` and `archimate_kit/rasterizer.py`. `--doctor` SHALL load `environment.py` by path, without the package, so it can print its `FAIL` line even on a Python that is too old. The output of `--doctor` SHALL be in English.

#### Scenario: Same exit code in the same environment
- **WHEN** both variants run in the same environment: with `rsvg-convert`, without a rasterizer, with only an XML-delegate ImageMagick, with only a Windows `convert`, or with a failing chain step
- **THEN** they give exit 0, 1, 1, 1 and 2 respectively
- **AND** their `RESULT` lines are the same

#### Scenario: A change to the detection
- **WHEN** a change alters the rasterizer detection or an exit code
- **THEN** a change to `archimate_kit/environment.py` or `archimate_kit/rasterizer.py` is enough; the shell variant follows on its own

#### Scenario: The heading and the FAIL line are twins
- **WHEN** `python3 tests/test_twins.py` runs
- **THEN** it checks that `doctor.sh` shows the same heading as `--doctor` and uses the same `FAIL` form

### Requirement: Personal installation without an argument
`install.sh` without an argument SHALL copy the skill folder to `<target>/archimate-view` and, in that copy, set the skill name in the frontmatter to `archimate-view` (Copilot has no plugin namespace; the name equals the folder name). Here `<target>` is the first existing folder among `~/.copilot/skills`, `~/.agents/skills` and `~/.claude/skills`, or `~/.copilot/skills` (created) when none of them exists.

#### Scenario: None of the three folders exists
- **WHEN** `./install.sh` runs without an argument and none of the three folders exists
- **THEN** the output starts with `Personal install — it will work in all your projects.`
- **AND** `~/.copilot/skills` is created and the skill folder is at `~/.copilot/skills/archimate-view`, with `name: archimate-view` in its `SKILL.md`
- **AND** the exit code is 0

#### Scenario: The first existing folder wins
- **WHEN** both `~/.agents/skills` and `~/.claude/skills` exist and `~/.copilot/skills` does not
- **THEN** the skill is placed in `~/.agents/skills/archimate-view`

### Requirement: Repo installation with a path
`install.sh <path>` SHALL copy the skill folder to `<path>/.github/skills/archimate-view`, without `__pycache__` and ignoring a trailing `/` on `<path>`, and SHALL recommend the environment check after a successful install.

#### Scenario: Target folder exists
- **WHEN** `bash install.sh <path>` runs with an existing folder `<path>`
- **THEN** the output reports `Repo install in <path>` and `ok      placed in <path>/.github/skills/archimate-view`
- **AND** that folder contains `SKILL.md`, `scripts/` and `references/`
- **AND** the output ends with the command `python3 "<repo>/plugins/archimate-kit/skills/view/scripts/archimate-view.py" --doctor` under `Check the environment:` and the sentence `Restart your assistant so it loads the new skill.`
- **AND** the exit code is 0

#### Scenario: Target folder does not exist or is a file
- **WHEN** `bash install.sh <path>` runs with a `<path>` that is not an existing folder
- **THEN** the output reports `ERROR   folder does not exist: <path>`, the exit code is 2, and nothing is installed

### Requirement: An existing installation is overwritten only after confirmation
`install.sh` SHALL never silently overwrite an existing `archimate-view` folder in the target folder: it asks `Overwrite it? Your own changes will be lost. [y/N]`, replaces the folder only on the answer `y`, `Y`, `j` or `J` (so that typing `j` out of habit does not silently skip the install), and exits with 1 on any other answer.

#### Scenario: Overwrite confirmed
- **WHEN** `<path>/.github/skills/archimate-view` already exists and the user answers `y`
- **THEN** the existing folder is removed and copied again, and the output reports `ok      placed in <path>/.github/skills/archimate-view`
- **AND** the exit code is 0

#### Scenario: The Dutch answer also confirms
- **WHEN** the folder already exists and the user answers `j`
- **THEN** the folder is replaced as with `y`, and the exit code is 0

#### Scenario: Overwrite declined or no answer
- **WHEN** the folder already exists and the answer is `n`, is empty, or is missing because stdin is closed
- **THEN** the output reports `Skipped.`, the existing folder stays untouched, and the exit code is 1
- **AND** the closing lines about the environment check do not appear

### Requirement: Removing a personal installation
`install.sh --uninstall` (or `-r`) SHALL remove the folder `archimate-view` and an old folder `archimate-svg` (the name up to 0.17.0) from each of `~/.copilot/skills`, `~/.agents/skills` and `~/.claude/skills` that holds them, report for each folder that it is gone, and always end with exit 0.

#### Scenario: Installation present in two folders
- **WHEN** `./install.sh --uninstall` runs, with `archimate-view` in `~/.copilot/skills` and an old `archimate-svg` in `~/.claude/skills`
- **THEN** the output reports `ok      removed archimate-view from <home>/.copilot/skills` and `ok      removed archimate-svg from <home>/.claude/skills`
- **AND** the exit code is 0

#### Scenario: Nothing to remove
- **WHEN** `./install.sh --uninstall` runs and none of the three folders holds an `archimate-view` or `archimate-svg`
- **THEN** the output reports `Nothing found to remove.` and the exit code is 0

### Requirement: Installation refuses to run outside the repo
`install.sh` SHALL stop with exit 2, before it installs or removes anything, when `plugins/archimate-kit/skills/view/SKILL.md` is not next to the script.

#### Scenario: Script without a skill folder next to it
- **WHEN** `install.sh` runs from a folder in which `plugins/archimate-kit/skills/view/SKILL.md` is missing
- **THEN** the output reports `ERROR   <repo>/plugins/archimate-kit/skills/view/SKILL.md not found — run this script from the repo.`
- **AND** the exit code is 2

### Requirement: Usage help through -h and --help
`install.sh -h` and `install.sh --help` SHALL show the usage lines from the script's header and end with exit 0: a personal install, an install into a repo under `.github/skills/`, and removal.

#### Scenario: Asking for help
- **WHEN** `./install.sh --help` runs
- **THEN** the output names the three forms `./install.sh`, `./install.sh <path>` and `./install.sh --uninstall`
- **AND** it states that Claude Code and Claude Cowork install through the plugin manifest and do not need this script
- **AND** the exit code is 0

### Requirement: An old installation is reported
`--doctor` SHALL report each installation under the old name `archimate-svg` with a line `WARN  old archimate-svg install at <where>: <advice>`, right below the heading, without changing the exit code. It looks in three places, each with its own advice; the scenario lists them. It searches for a repo folder from the working directory up to the repo root (a `.git` folder or file, so a worktree or submodule also stops the search).

#### Scenario: Three old installations
- **WHEN** `--doctor` runs with a `HOME` in which `installed_plugins.json` lists `archimate-svg@archimate-svg` and `archimate-kit@makehay-be` and `~/.copilot/skills/archimate-svg` exists, in a repo with `.github/skills/archimate-svg`
- **THEN** there are three lines that start with `WARN  old archimate-svg install at `, and none of them names `archimate-kit`
- **AND** the plugin key `archimate-svg@<marketplace>` in `~/.claude/plugins/installed_plugins.json` gets the advice `remove it with /plugin uninstall archimate-svg@<marketplace>`
- **AND** a folder `archimate-svg` in `~/.copilot/skills`, `~/.agents/skills` or `~/.claude/skills`, and a folder `.github/skills/archimate-svg` in the working directory or a parent, get the advice `delete this folder`, because `install.sh --uninstall` would also remove the new `archimate-view` installation
- **AND** the exit code is the same as with an empty `HOME`

#### Scenario: A worktree is a repo root
- **WHEN** `--doctor` runs in a subfolder of a worktree (with a `.git` file) and `.github/skills/archimate-svg` exists only above that worktree
- **THEN** there is no `WARN  old` line

#### Scenario: No old installation
- **WHEN** `--doctor` runs with an empty `HOME`
- **THEN** there is no `WARN  old` line

### Requirement: The environment check names the Python version and the standard library
Before the chain steps, `--doctor` SHALL print an `ok` line with the version and path of the running Python, and an `ok` line saying that the standard library is complete and no `pip install` is needed.

#### Scenario: Usable environment
- **WHEN** `python3 archimate-view.py --doctor` runs under Python 3.11
- **THEN** stdout contains a line that starts with `ok    python3 → 3.11` and the line `ok    standard library is complete — no pip install needed`

### Requirement: Exit 2 when the generator cannot run in this environment
The environment check SHALL end with exit 2 when the generator cannot run in this environment: python3 is missing or does not start (shell variant), or is older than `MIN_PYTHON`, the oldest CPython version that upstream still supports (Python variant); the standard library is incomplete; the bundled example spec is missing; or a chain step fails.

#### Scenario: python3 is missing (shell variant)
- **WHEN** `doctor.sh` runs without `python3` on the PATH, or with a `python3` that does not start
- **THEN** the output starts with `== archimate-kit — environment check ==`, the heading of `--doctor`, and reports `FAIL  python3 is missing — the generator cannot run here.`
- **AND** the exit code is 2

#### Scenario: Python older than the minimum (Python variant)
- **WHEN** `archimate-view.py --doctor` runs under Python 3.10 or older, which is end-of-life
- **THEN** the output reports `FAIL  python 3.11 or newer is required.`
- **AND** the exit code is 2, before any chain step runs

#### Scenario: Incomplete standard library
- **WHEN** one of the modules `json`, `math`, `importlib.util` or `xml.sax.saxutils` cannot be imported
- **THEN** the error message starts with `FAIL  the standard library is incomplete`, also in the shell variant, which runs the Python variant
- **AND** the exit code is 2

#### Scenario: Example spec missing
- **WHEN** the script runs from a folder in which `references/examples/generator-chain.json` is not next to `scripts/`
- **THEN** the exit code is 2
- **AND** the output reports `FAIL  example spec not found at <path>` followed by `Run the check from the skill folder, not from a loose copy of the script.`, in both variants
