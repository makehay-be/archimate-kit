# Changelog

Notable changes to archimate-kit. Each release has a git tag `archimate-kit--vX.Y.Z` that matches the version in `plugins/archimate-kit/.claude-plugin/plugin.json`. The 0.x releases came from an earlier repository, `archimate-svg`; their tags are not in this one.

## Unreleased

### Added

- A DCO check on every pull request (`.github/workflows/dco.yml`, job `dco`): each commit must carry a `Signed-off-by` trailer with its author's email, as `CONTRIBUTING.md` already asked. Merge commits are skipped, and commits whose author email ends in `[bot]@users.noreply.github.com` (bots such as Dependabot) are exempt. Run it locally with `python3 tools/dco_check.py origin/main HEAD`.

## 1.0.0 — 2026-12-13

The first public release. The plugin now speaks English: every name you type, every line it prints and all the text it writes into your document. The names of 0.x no longer work. [Upgrading from 0.x](#upgrading-from-0x) lists the new ones, and `--migrate` converts your files.

### Added

- `--drawio` exports an editable draw.io file. Like `--archi`, it lays out a bare spec itself.
- `--migrate <path>` shows how the specs, house rules and embedded diagrams under a path change to the new names. Add `--write` to rewrite them.
- A JSON Schema for specs, in `scripts/archimate_kit/data/spec.schema.json`. A key the generator does not know prints a `WARNING`, with a suggestion for a likely typo. A key that starts with `_` is a free note.
- A `notation-rules` block in the house rules, with three optional keys: `nesting` (project rows for the nesting table), `policy` (which conformance levels to allow, and which to warn about) and `language`.
- `--version`, and `--` to end the options so that a path may start with `-`.
- A license: GPL-3.0-or-later. The diagrams, specs and exports you make are yours.
- A nesting row for deployment on system software or a device: an artifact assigned to either now sits inside it, as it already did in a node. In a spec that still draws that assignment as a line, `--check-nesting` and `--chain` now report it as `OPEN` (exit 1), and `--view` nests it.

### Changed

- **One script.** `archimate-view.py` is the only entry point. The checks, the exports and the environment check are modes of it: `--check-geometry`, `--check-nesting`, `--drawio`, `--archi` and `--doctor`.
- **One mode per call.** Two modes together, an unknown flag (with a suggestion), a value without `=` (`--png-width 900`) or too many paths exit with code 2. Before 1.0, the script silently fell back to rendering.
- **Exit codes mean the same in every mode:** 0 green, 1 findings, 2 a bad spec or call. An error is one `ERROR` line on stderr, never a traceback. A field of the wrong type, an element other than a junction without a `label`, and a `route` of one point now exit with code 2.
- **English output.** Errors, warnings, the chain report, `--doctor`, `--measure` and the other reports are in English. The layout comment ends in `Metrics:`, and the legend, provenance and PlantUML comment lines are in English too. Put `"language": "nl"` in the `notation-rules` block to keep those three lines in Dutch.
- **Rule ids.** The notation rules have names: `nesting/no-line-when-nested` (was EA-1), `label/no-type-suffix` (EA-2) and `nesting/needs-allowed-relation` (EA-3). The codes are gone: messages, docs and specs use the ids. Tiers A, B and C are now `standard`, `tolerated` and `deviation`; a project row (was tier D) is a `deviation` unless it says otherwise.
- **SVG.** The CSS classes are `.hdr` and `.ftr`, marker ids start with `amk-`, and a diagram without a title is called `ArchiMate view`.
- **Python 3.11 or newer** (was 3.8). `--doctor` exits 2 on an older Python.
- `--doctor` exits 1 when `qlmanage` is the only rasterizer, because the chain cannot make a PNG with it.
- `gap` on the spec sets the space between the root elements (default 30).
- **Line endings.** Generated files (SVG, draw.io, `.archimate`, PlantUML output) are LF on every platform, Windows included. `--embed` writes the target document in CRLF if it holds any CRLF, and otherwise in LF; before, it turned CRLF into LF (and LF into CRLF on Windows). `--nest` and `--pin-layout` print a CRLF spec in CRLF to the last line. On Windows, `--embed` with the diagram and the document on different drives exits 2 with an `ERROR` instead of a traceback, and `--doctor` no longer garbles `—` and `·` in the output of its own steps.

## Upgrading from 0.x

No name of 0.x works in 1.0. An old flag is an unknown flag, an old script is gone, and an old key, house-rules file or embed marker is not read. When a script finds an old name in a spec, a house-rules file or a Markdown document, it prints one `WARNING` for that file that names the fix; an unknown flag that was a 0.x flag gets its 1.0 name in the error. `archimate-view.py --migrate <folder>` shows what changes in the specs, house rules and Markdown files under a folder; `--migrate <folder> --write` makes the changes and leaves the rest of each file as it was.

### 1. Reinstall under the new name

The marketplace is now `makehay-be`, the plugin `archimate-kit` and the skill `view`. In Claude Code, remove the old plugin and install the new one:

```bash
claude plugin uninstall archimate-svg@archimate-svg
claude plugin marketplace remove archimate-svg
claude plugin marketplace add makehay-be/archimate-kit
claude plugin install archimate-kit@makehay-be
```

In Cowork, remove the old plugin and marketplace on the **Customize → Plugins** page, then add `makehay-be/archimate-kit`.

For Copilot, the skill folder is now `archimate-view`. From a fresh clone, `./install.sh --uninstall` removes both the new folder and the old `archimate-svg` one from your personal skill folders; then run `./install.sh`. Delete a copy under `.github/skills/archimate-svg` in a project by hand. The 0.x flag `install.sh --verwijder` is gone.

`archimate-view.py --doctor` warns about an old install it finds, and says how to remove it.

### 2. Update your permission rule

If you pre-approved the script, the rule names `archimate-svg.py` and the old folder `skills/archimate-svg`. The skill now calls `skills/view/scripts/archimate-view.py` inside the `archimate-kit` plugin folder, so the old rule no longer matches and your assistant asks again. [docs/permissions.md](docs/permissions.md) shows the new rule.

### 3. Scripts

| 0.x | 1.0 |
|---|---|
| `archimate-svg.py` | `archimate-view.py` |
| `archimate-svg-controle.py` | `archimate-view.py --check-geometry` |
| `archimate-nesting-toets.py` | `archimate-view.py --check-nesting` |
| `archimate-svg-archi-native.py` | `archimate-view.py --archi` |
| `archimate-spec-naar-drawio.py` (unreleased between 0.17.0 and 1.0) | `archimate-view.py --drawio` |
| `omgevingstest.py` | `archimate-view.py --doctor` |
| `omgevingstest.sh` | `doctor.sh` |
| `archimate-svg-keten.py` | `archimate-view.py --chain` |

The old scripts are gone.

### 4. Flags

| 0.x | 1.0 | | 0.x | 1.0 |
|---|---|---|---|---|
| `--plaat` | `--view` | | `--vastleggen` | `--pin-layout` |
| `--keten` | `--chain` | | `--huisregels` | `--house-rules` |
| `--check` | `--validate` | | `--typen` | `--types` |
| `--meet` | `--measure` | | `--bibliotheek` | `--library` |
| `--breedte` | `--png-width` | | `--schatting` | `--estimate` |
| `--geen-png` | `--no-png` | | `--inbedden` | `--embed` |
| `--legende` | `--legend` | | `--nesten` | `--nest` |

An old flag exits with code 2, like any unknown flag, and the error names the 1.0 flag. `--migrate` rewrites old flags in the provenance note of a spec.

### 5. Spec keys

| 0.x | 1.0 |
|---|---|
| `van`, `naar` | `from`, `to` |
| `voet` | `footer` |
| `_inleiding` | `_intro` |
| `_leespunten` | `_key_points` |
| `layout: "rij"`, `"kolom"` | `"row"`, `"column"` |
| `_herkomst`, `_kaal`, `_profiel`, `_oefening` | `_provenance`, `_bare`, `_profile`, `_exercise` |
| `_nest` | gone: the generator derives the nesting; `"nest": true` asserts one |

Reading a spec with old names prints one `WARNING` that names `--migrate`. The old keys are then unknown keys, so a spec with `van`/`naar` exits with code 2, and an old `layout` value too. Any other `layout` value used to draw a column silently; it now exits with code 2. `--migrate` drops every `_nest`; where 0.x drew the relationship otherwise than 1.0 does, a `REVIEW` line says how to get the 0.x drawing back.

An artifact assigned to system software or a device and drawn as a line is now an `OPEN` nesting case; `--view` nests it.

### 6. House rules

- The file moved from `.archimate-svg/huisregels.md` to `.archimate-kit/house-rules.md`. The old file is not read: where a script finds only the old one, it prints a `WARNING` that names `--migrate`. Until you migrate, its project rows do not apply, so a nesting that needs one exits with code 2.
- The example to copy is now `references/house-rules.example.md` (was `huisregels.voorbeeld.md`).
- The block ```` ```json nesting-regels ```` is now ```` ```json notation-rules ````: an object with `nesting`, `policy` and `language`. In the rows, `genest`, `relatie`, `richting`, `voorwaarde` and `waarom` are now `nested`, `relation`, `direction`, `when` and `rationale`, and the directions `bron` and `doel` are `source` and `target`. The old block is not read; a script that finds one prints a `WARNING`.
- `--migrate <folder> --write` writes the new file next to the old one and leaves the old one for users still on 0.x. It flags the old rule codes (`EA-1`, `EA-2`, `EA-3`) and tier names in the prose with a `REVIEW` line.

### 7. Embedded diagrams and the metrics log

- `--embed` writes between `archimate-kit` markers. It does not see a block between the old `archimate-svg` markers: it adds a second block, so the document shows the diagram twice, and prints a `WARNING` that names `--migrate`. Run `--migrate` on your documents before the next `--embed`; it rewrites the old markers in `.md` files.
- The metrics log variable is `ARCHIMATE_METRICS_LOG`, with English keys. The old `ARCHIMATE_METING` is not read.

### 8. For contributors

`metingen/` is now `benchmarks/`, with `bench.py` (`--bare-check`, was `--kaaltoets`) and `harness.py`. `tools/regressie.py` is `tools/regression.py`, with `--fast`, `--serial` and `REGRESSION_JOBS`. `ONDERHOUD.md` is `MAINTAINING.md`, and `docs/architectuur.md` is `docs/architecture.md`. The leak check `tools/lekcontrole.py` is `tools/leak_check.py`, the tests with Dutch names have English ones (`test_vlaggen.py` is `test_flags.py`, for example), and `tests/paden.py` is `tests/paths.py`.
