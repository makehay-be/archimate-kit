# spec-format-and-validation Specification

## Purpose
The spec is the JSON description of one ArchiMate view, with the model and the layout kept apart. This capability defines which fields the generator accepts, how hard validation (ids, types, references, the notation rules) rejects a bad spec loudly with exit code 2, and which soft warnings `--validate` gives without failing.

## Requirements

### Requirement: Spec structure and summary with --validate
`archimate-view.py <spec.json> --validate` SHALL validate a spec that consists of a tree `elements` (each element with `id`, `type`, `label` and an optional `children`) and an optional list `relations` (each relationship with `from`, `to`, `type` and an optional `label`), without writing an output file. For a valid spec, stdout SHALL show one summary line with the counts, and the exit code is 0.

#### Scenario: Summary of the generator-chain meta-schema
- **WHEN** the command `python3 ../../scripts/archimate-view.py generator-chain.json --validate` runs from `plugins/archimate-kit/skills/view/references/examples`
- **THEN** stdout is exactly `spec is valid: 18 elements, 21 relationships (11 nested, 10 drawn as lines), 10/10 straight lines, 0 label warnings`
- **AND** the exit code is 0

#### Scenario: Summary of the workflow spec
- **WHEN** `python3 ../../scripts/archimate-view.py workflow.json --validate` runs in the same folder
- **THEN** stdout is exactly `spec is valid: 23 elements, 24 relationships (13 nested, 11 drawn as lines), 11/11 straight lines, 0 label warnings`
- **AND** the exit code is 0

#### Scenario: A spec without relations is valid
- **WHEN** `--validate` runs on a spec with one element and no `relations` key
- **THEN** stdout is `spec is valid: 1 element, 0 relationships (0 nested, 0 drawn as lines), 0/0 straight lines, 0 label warnings`
- **AND** the exit code is 0

#### Scenario: --validate writes no output file
- **WHEN** `python3 archimate-view.py spec.json out.svg --validate` runs on a valid spec
- **THEN** the exit code is 0
- **AND** the file `out.svg` does not exist

### Requirement: Unknown fields in a spec are ignored
The generator SHALL ignore a field it does not know, for validation and for output, at every level (spec, element, relationship). A field that starts with `_` is a free-form note and stays silent, unless it is close to a known `_` key (`_intros`). For every other unknown field, `load_spec` SHALL print one `WARNING` line on stderr per key and kind of object, with a suggestion when a known key is close; the exit code does not change. The known keys are in the JSON Schema `archimate_kit/data/spec.schema.json`.

#### Scenario: The bare exercise spec carries annotation fields
- **WHEN** `python3 ../../scripts/archimate-view.py order-process.json --validate` runs from `plugins/archimate-kit/skills/view/references/examples` on a spec with the top-level fields `_provenance`, `_exercise` and `_bare`
- **THEN** the exit code is 0
- **AND** stdout starts with `spec is valid: 15 elements, 15 relationships (8 nested, 7 drawn as lines)`
- **AND** stderr has no `WARNING` line

#### Scenario: Arbitrary extra fields at every level
- **WHEN** `--validate` runs on a spec with extra fields `foo` at spec level, `bar` and `_note` on an element, and `baz` on a relationship
- **THEN** the exit code is 0
- **AND** stdout reports `spec is valid: 2 elements, 1 relationship (0 nested, 1 drawn as a line)`
- **AND** stderr has one `WARNING` line for `foo`, one for `bar` and one for `baz`, and none for `_note`

#### Scenario: A typo gets a suggestion
- **WHEN** `--validate` runs on `s.json` with a top-level field `fotter`
- **THEN** the exit code is 0
- **AND** stderr is `WARNING     s.json: unknown key "fotter" in the spec. Did you mean "footer"?`

### Requirement: Element ids are required and unique
Every element in the `elements` tree SHALL have a non-empty `id` that is unique across the whole tree; a missing, empty or duplicate `id` SHALL reject the spec with exit code 2.

#### Scenario: Duplicate id
- **WHEN** `python3 archimate-view.py spec.json --validate` runs on a spec with two elements with `id` `a`
- **THEN** the exit code is 2
- **AND** stderr has an `ERROR` line with `duplicate element id: 'a'`

#### Scenario: Element without an id
- **WHEN** `--validate` runs on a spec with an element that has no `id` key
- **THEN** the exit code is 2
- **AND** the message on stderr starts with `ERROR` and contains `element without id:`

### Requirement: The element type comes from the fixed vocabulary
The `type` of every element SHALL be one of the 63 ArchiMate types from the Archimate-PlantUML vocabulary (such as `Application_Component`), or the alias `Other_Grouping`, which counts as `Grouping`; any other type SHALL reject the spec with exit code 2 and a message that lists the valid types.

#### Scenario: Unknown element type
- **WHEN** `--validate` runs on a spec with an element `a` of type `Application_Widget`
- **THEN** the exit code is 2
- **AND** stderr contains `ERROR` and `unknown element type 'Application_Widget' on 'a'`
- **AND** the message lists the valid types, including `Application_Component` and `Other_Grouping`

#### Scenario: The alias Other_Grouping is valid
- **WHEN** `--validate` runs on a spec with one element of type `Other_Grouping`
- **THEN** the exit code is 0
- **AND** stdout reports `spec is valid: 1 element`

### Requirement: A junction has no children
An element of type `Junction_And` or `Junction_Or` SHALL have no `children`, because a junction is a point on a relationship and not a container; a junction with children SHALL reject the spec with exit code 2.

#### Scenario: Junction with a child
- **WHEN** `--validate` runs on a spec in which element `j` of type `Junction_And` has a child `b`
- **THEN** the exit code is 2
- **AND** stderr has `'j' is a junction and cannot have children: a junction is a point on a relationship, not a container.`

### Requirement: Relationships refer to existing element ids
The `from` and `to` of every relationship SHALL each refer to an element id in the spec; an unknown id SHALL reject the spec with exit code 2, and the same run SHALL report all unknown references.

#### Scenario: One unknown id
- **WHEN** `--validate` runs on a spec with a `serving` relationship from `a` to a nonexistent `zz`
- **THEN** the exit code is 2
- **AND** stderr contains `ERROR` and `relationship refers to unknown id 'zz'`

#### Scenario: Two unknown ids in one run
- **WHEN** `--validate` runs on a spec with a relationship from `a` to `x` and a relationship from `y` to `a`, where `x` and `y` do not exist
- **THEN** the exit code is 2
- **AND** stderr has two lines, `relationship refers to unknown id 'x'` and `relationship refers to unknown id 'y'`

### Requirement: The relationship type comes from the fixed vocabulary
The `type` of every relationship SHALL be one of the 11 ArchiMate relationship types (composition, aggregation, assignment, realization, specialization, serving, triggering, flow, access, influence, association); any other type SHALL reject the spec with exit code 2 and a message that lists the valid types.

#### Scenario: Unknown relationship type
- **WHEN** `--validate` runs on a spec with a relationship of type `connects` between `a` and `b`
- **THEN** the exit code is 2
- **AND** stderr has `unknown relationship type 'connects' between 'a' and 'b'. Valid: access, aggregation, assignment, association, composition, flow, influence, realization, serving, specialization, triggering`

### Requirement: A label that overflows its box gives a warning
`--validate` SHALL report a label line that probably overflows its box as a warning on stderr, without failing: the exit code stays 0 and the summary line on stdout shows the number of warnings. A line overflows when its estimated width (`WIDTH_PER_CHAR` per character) exceeds the box width minus `PADDING` on both sides and `ICON_SPACE` by more than `WIDE_LABEL_SLACK`.

#### Scenario: Label too long for a narrow box
- **WHEN** `--validate` runs on a spec with one component labeled `WarehouseInventoryReconciliationEngine` and `size` `[100, 46]`
- **THEN** the exit code is 0
- **AND** stderr has `WARNING     'a': line 'WarehouseInventoryReconciliationEngine' is ~241px wide, but the box has room for ~53px. Set `size` or shorten the label.`
- **AND** stdout ends with `1 label warning`

### Requirement: A line with a bend is reported as not one-dimensional
`--validate` SHALL report every relationship drawn as a line whose route bends as `BENT        <from> → <to> (<n> legs). …` on stderr, without failing; relationships drawn as nesting do not count, and the summary line shows the number of one-dimensional lines.

#### Scenario: The bare exercise example has one bend
- **WHEN** `python3 archimate-view.py order-process.json --validate` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** the exit code is 0
- **AND** stderr has `BENT        order → db (2 legs). Align the two elements (notation.md §5.1) or keep the bend on purpose.`
- **AND** stdout is `spec is valid: 15 elements, 15 relationships (8 nested, 7 drawn as lines), 6/7 straight lines, 0 label warnings`

#### Scenario: An aligned spec prints nothing on stderr
- **WHEN** `generator-chain.json --validate` runs from the same folder
- **THEN** stderr is empty

### Requirement: Spec errors go through one error channel
Every error in the spec SHALL be reported on stderr with one line `ERROR       <source>: <message>` per message (`ERROR` padded to column 12; the source is the spec path as given in the call, `demo spec` for the built-in demo, or the house-rules file when the error is in it; a message of several lines indents the following lines by 12 columns), with exit code 2, no output on stdout and no output file; this holds for rendering, `--validate`, `--measure`, `--legend` and `--plantuml`. A spec that is not JSON, not UTF-8 (a byte order mark is allowed), or not a JSON object with a non-empty list `elements`, or an element that is not an object, or `children` or `relations` that are not a list, SHALL be such an error in every script that reads a spec; a spec that cannot be read (it is missing, or it is a folder) SHALL give `ERROR       command line:`, also with exit code 2. Neither SHALL produce a traceback.

#### Scenario: Rendering an invalid spec writes nothing
- **WHEN** `python3 archimate-view.py spec.json out.svg` runs on a spec with a duplicate id `a`
- **THEN** the exit code is 2
- **AND** stderr has an `ERROR` line with `duplicate element id: 'a'`
- **AND** the file `out.svg` does not exist

#### Scenario: All modes use the same channel
- **WHEN** `--validate`, `--measure`, `--legend` and `--plantuml` each run separately on the same spec with a duplicate id
- **THEN** each mode gives exit code 2 and an empty stdout
- **AND** each mode prints `ERROR` on stderr

#### Scenario: A spec without elements
- **WHEN** `python3 archimate-view.py no-elements.json --validate` runs on a file with `{"elements": []}`
- **THEN** the exit code is 2, stdout is empty and stderr has `ERROR       no-elements.json: a spec must be a JSON object with a non-empty `elements` list.`

#### Scenario: A missing spec
- **WHEN** `python3 archimate-view.py missing.json --check-geometry` runs
- **THEN** the exit code is 2 and stderr has `ERROR       command line: cannot read the spec 'missing.json': No such file or directory`

### Requirement: --types prints the vocabulary compactly
`python3 archimate-view.py --types` SHALL write the spec vocabulary to stdout without a spec and without a file, derived from the same type tables as validation: one line `<layer> (<count>): <macros>` per layer in the order of the library diagram, then a line `Relationships (<count>): <types>` and a line `Aliases: <alias> = <type>`, together under 2 KB.

#### Scenario: The full vocabulary in ten lines
- **WHEN** `python3 archimate-view.py --types` runs
- **THEN** there are ten lines, starting with `Motivation (10): Motivation_Stakeholder, Motivation_Driver, Motivation_Assessment, Motivation_Goal,` and ending with `Aliases: Other_Grouping = Grouping`
- **AND** the exit code is 0 and stdout is under 2048 bytes, compared with 32 KB for `references/notation-library.svg`

#### Scenario: Every type appears once
- **WHEN** the layer lines of `--types` are read
- **THEN** the counts are `Motivation (10)`, `Strategy (4)`, `Business (14)`, `Application (9)`, `Technology (13)`, `Physical (4)`, `Implementation & Migration (5)` and `Other (4)`, 63 in total
- **AND** each of the 63 macro names appears exactly once, and `Other_Grouping` only in the alias line

#### Scenario: The relationship types
- **WHEN** `--types` runs
- **THEN** the next-to-last line is `Relationships (11): composition, aggregation, assignment, realization, specialization, serving, triggering, flow, access, influence, association`

#### Scenario: No spec needed
- **WHEN** `python3 archimate-view.py missing.json --types` runs
- **THEN** the output is the same and the exit code is 0, because the spec is not read
- **AND** no file is written

#### Scenario: Same source as the library diagram
- **WHEN** `python3 archimate-view.py --library b.svg` reports `63 types (1 alias), 11 relationship types`
- **THEN** `--types` counts the same 63 types, 1 alias and 11 relationships

### Requirement: --migrate rewrites old specs and leaves the rest alone

`archimate-view.py --migrate path… [--write]` SHALL rewrite every spec under the paths (recursively) to the new keys and leave the rest of the text alone, order and indentation included. Without `--write` it SHALL show a diff and write nothing: exit 1 if anything needs rewriting, else 0. With `--write` it SHALL write atomically, exit 0. A file passed as an argument that cannot be read or is not a spec SHALL give exit 2; inside a folder it SHALL skip such a file. A second run changes nothing.

#### Scenario: Dry run

- **WHEN** `archimate-view.py --migrate .` runs in a folder with one old spec
- **THEN** the exit code is 1, stdout shows `MIGRATE     ./<path>: would rewrite …` and a diff, and ends with `MIGRATE     read 1 spec; 1 to rewrite, 0 errors. Write them with --write.`
- **AND** the file is unchanged

#### Scenario: Write, then run again

- **WHEN** `archimate-view.py --migrate . --write` runs, followed by `archimate-view.py --migrate .`
- **THEN** the first exits 0 with a line `MIGRATE     ./<path>: rewrote …`, and the second exits 0 with `0 to rewrite`

#### Scenario: Not a spec

- **WHEN** `archimate-view.py --migrate not-a-spec.json` runs on a JSON file without an `elements` list
- **THEN** the exit code is 2

#### Scenario: A folder with a file that is not a spec

- **WHEN** folder `mp` holds `pkg.json` with `{"a": 1}`, `broken.json` with `{bad` and an old spec `Old.JSON`, and `archimate-view.py --migrate mp` runs
- **THEN** the exit code is 1 and stdout ends with `MIGRATE     read 1 spec; 1 to rewrite, 0 errors. Write them with --write.`
- **AND** stderr is empty

### Requirement: An element has a string label
Every element SHALL have a `label` that is a string; an empty string is allowed, and a junction may leave it out. If it is missing or not a string, every mode SHALL refuse with exit code 2 and one message per element, never with a traceback.

#### Scenario: An element without a label
- **WHEN** `python3 archimate-view.py s.json out.svg` runs on a spec in which element `b` has no `label`
- **THEN** the exit code is 2
- **AND** stderr contains `element 'b' has no \`label\` as a string; an empty string ("") is fine`

#### Scenario: A junction without a label
- **WHEN** `--validate` runs on a spec with a `Junction_And` without a `label`
- **THEN** the exit code is 0

### Requirement: The generator's own annotations are dropped from the input
`load_spec` SHALL remove the keys that the generator itself sets on a relationship (`_nest`, `_implicit`, `_conformance`, `_autoroute`) from a loaded spec before it validates or draws, so that a copy of an earlier run, or a `_nest` written for 0.x, does not change the drawing.

#### Scenario: _nest from a file
- **WHEN** `--view` runs on a spec with `"_nest": true` on a `serving` relationship between two elements that are not nested
- **THEN** the relationship is drawn as a line

#### Scenario: A route with _autoroute from a file
- **WHEN** a spec has a relationship with `"route"` and `"_autoroute": true`
- **THEN** the generator treats that route as a manual route

### Requirement: --migrate converts the house rules and cleans up _nest
`--migrate` SHALL write `.archimate-kit/house-rules.md` next to each `.archimate-svg/huisregels.md`, which stays: the `nesting-regels` block becomes a `notation-rules` block with English keys and a policy that allows all three levels; the other text stays. An existing new file is not overwritten (`REVIEW`), and a 0.x term in the text gets `REVIEW`. It SHALL drop every `_nest`, with `REVIEW` where the generator, with the house rules as this run converts them, derives another value.

#### Scenario: House rules and _nest in one folder
- **WHEN** `--migrate . --write` runs in a folder with `.archimate-svg/huisregels.md` (with a `nesting-regels` block) and a spec with `"_nest": true` twice, one of which the generator derives
- **THEN** the exit code is 0 and stdout ends with `MIGRATE     read 1 spec and 1 house-rules file; 2 rewritten, 0 errors`
- **AND** `.archimate-kit/house-rules.md` exists with a `notation-rules` block, the old file is still there unchanged, and the spec has no `_nest` left
- **AND** stdout has `REVIEW      ./s.json: 0.x drew x → c as nesting; 1.0 draws a line. Put 'c' in the `children` of 'x'` for the one the generator does not derive

#### Scenario: A dry run already reports what --write would do
- **WHEN** `--migrate .` runs without `--write` in that folder
- **THEN** the exit code is 1, nothing is written, and stdout reports `would write .archimate-svg/huisregels.md → .archimate-kit/house-rules.md` and the same `REVIEW` line for the spec, checked against the house rules as `--write` would convert them

#### Scenario: A named spec below the 0.x house rules
- **WHEN** the spec is in `sub/` and `--migrate s.json` runs in `sub/`, the command the `WARNING` for the spec names
- **THEN** the exit code is 1, and the spec is checked against the 0.x house rules in the parent folder as `--migrate` would convert them, with the same `REVIEW` line
- **AND** a `REVIEW` line names that file and `archimate-view.py --migrate <project directory> --write`, and nothing else is written

#### Scenario: Run again
- **WHEN** `--migrate .` runs afterward
- **THEN** the exit code is 0 and stdout reports `0 to rewrite`

#### Scenario: A row key the new block does not know
- **WHEN** a row in the old block also has `"remark"` and `--migrate . --write` runs
- **THEN** the exit code is 0, and the new block leaves out `remark`, with a `REVIEW` line that contains `row 1: dropped the key 'remark'`
- **AND** `--validate` still exits 0 afterward

#### Scenario: A block that cannot become the new block
- **WHEN** a row in the old block has `"relatie": "hosts"` and `--migrate . --write` runs
- **THEN** the exit code is 2, stderr contains `the converted block is not valid`, and `.archimate-kit/house-rules.md` is not written

#### Scenario: A spec with _nest that does not validate
- **WHEN** the folder also holds a spec with `_nest` in which a relationship has `"from": ["a"]`
- **THEN** `--migrate .` goes on through the other files without a traceback, with a `REVIEW` line for that spec that contains `dropped _nest unchecked: the spec does not validate`

### Requirement: --migrate converts the old embed markers in Markdown
In every `.md` file under the paths, `--migrate` SHALL rewrite the markers `<!-- archimate-svg: x -->` and `<!-- /archimate-svg: x -->` to `archimate-kit` and leave the rest of the file alone, with a `REVIEW` line per block (an opening and a closing marker with the same name) saying that the content is still the old output; a marker that is only quoted in prose gets none. It SHALL skip a folder with a `SKILL.md`, hidden folders, the usual skipped folders, and a file that is not UTF-8. The dry run and the exit codes are the same as for specs.

#### Scenario: Dry run on a document with an old block
- **WHEN** `archimate-view.py --migrate .` runs in a folder with one spec without old keys, `target.md` with a `generator-chain` block between the old markers, and `notes.md` without a block
- **THEN** the exit code is 1, and stdout has `REVIEW      ./target.md: block generator-chain: the content is still the old output; run --view and --embed again to refresh it` and `MIGRATE     ./target.md: would rewrite archimate-svg → archimate-kit`, followed by a diff of only the two marker lines
- **AND** stdout ends with `MIGRATE     read 1 spec and 2 Markdown files; 1 to rewrite, 0 errors. Write them with --write.`

#### Scenario: Write
- **WHEN** `archimate-view.py --migrate . --write` runs afterward
- **THEN** the exit code is 0, stdout reports `MIGRATE     ./target.md: rewrote archimate-svg → archimate-kit`, and `target.md` has `<!-- archimate-kit: generator-chain -->` and `<!-- /archimate-kit: generator-chain -->`, with the old content between them

#### Scenario: What is not converted
- **WHEN** the paths also hold `skill/SKILL.md` next to a document `skill/doc.md`, and a non-UTF-8 file `bin.md`, each with an old marker
- **THEN** those files stay unchanged and do not count in `read … Markdown files`

### Requirement: A junction label gives no label warning
The label warning of `--validate` SHALL skip junctions: their label sits below the dot and need not fit in the box.

#### Scenario: Long label on a junction
- **WHEN** a spec has only a Junction_And labeled `WarehouseInventoryReconciliationEngine` and `python3 archimate-view.py spec.json --validate` runs
- **THEN** the exit code is 0 and stdout ends with `0 label warnings`

### Requirement: _intro is a string and _key_points a list of strings
A spec with an `_intro` that is not a string, or `_key_points` that is not a list of strings, SHALL give exit 2 with `--validate`, with one `ERROR` line per error that names the procedure step.

#### Scenario: Wrong types
- **WHEN** a spec has `"_intro": 5` and `"_key_points": "x"` and `python3 archimate-view.py spec.json --validate` runs
- **THEN** the exit code is 2 and stderr has `` ERROR       spec.json: `_intro` must be a string (procedure §8, part 1) `` and `` ERROR       spec.json: `_key_points` must be a list of strings (procedure §8, part 6) ``

### Requirement: --migrate renames the old note keys
`--migrate` SHALL rename the note keys `_herkomst`, `_kaal`, `_profiel` and `_oefening` to `_provenance`, `_bare`, `_profile` and `_exercise`, and in the text of `_herkomst` and of `_provenance` replace the old script and flag names with the new ones. The generator itself SHALL NOT read those old keys; the `WARNING` for 0.x names names them.

#### Scenario: Old notes
- **WHEN** a spec has `"_herkomst": "python3 archimate-svg.py x.json x.svg --plaat --keten"`, `"_kaal": true`, `"_profiel": "p"` and `"_oefening": "o"` and `python3 archimate-view.py --migrate spec.json` runs
- **THEN** the exit code is 1 and stdout reports `would rewrite _herkomst → _provenance, _kaal → _bare, _profiel → _profile, _oefening → _exercise, archimate-svg.py → archimate-view.py, --plaat → --view, --keten → --chain`
- **AND** the diff shows `"_provenance": "python3 archimate-view.py x.json x.svg --view --chain"`

#### Scenario: Old names in a new note
- **WHEN** a spec has `"_provenance": "python3 archimate-svg.py x.json x.svg --plaat"` and `python3 archimate-view.py --migrate spec.json` runs
- **THEN** the exit code is 1 and stdout reports `MIGRATE     spec.json: would rewrite archimate-svg.py → archimate-view.py, --plaat → --view`

### Requirement: --migrate skips hidden folders and node_modules
With a folder as the path, `--migrate` SHALL search the specs below it recursively and skip hidden folders (a name that starts with a dot), `node_modules` and `__pycache__`.

#### Scenario: Copies in skipped folders
- **WHEN** the same old spec with `voet` is in `p/sub/`, `p/.hidden/`, `p/node_modules/` and `p/__pycache__/`, and `python3 archimate-view.py --migrate p` runs
- **THEN** the exit code is 1, stdout reports only `MIGRATE     p/sub/old.json: would rewrite voet → footer`, and stdout ends with `MIGRATE     read 1 spec; 1 to rewrite, 0 errors. Write them with --write.`

### Requirement: An error in one file does not stop --migrate
`--migrate` SHALL report a spec that has a key in both the old and the new form as an error and leave it untouched; it SHALL process the other files as usual. Exit 2 SHALL take precedence over exit 1.

#### Scenario: A conflict next to an old spec
- **WHEN** folder `p` holds `a.json` with `voet` and `c.json` with a relationship that has both `van` and `from`, and `python3 archimate-view.py --migrate p` runs
- **THEN** the exit code is 2 and stdout reports `MIGRATE     p/a.json: would rewrite voet → footer` and `MIGRATE     read 2 specs; 1 to rewrite, 1 error. Write them with --write.`
- **AND** stderr is `` ERROR       p/c.json: relationship 1 has both `van` and `from`: keep one ``

### Requirement: --migrate turns an unknown layout value into a column
Before 1.0, the generator drew a `layout` value other than `row`, `column`, `rij` or `kolom` as a column. `--migrate` SHALL replace it with `"column"` and report that with a `REVIEW` line.

#### Scenario: The layout value rijen
- **WHEN** a spec has `"layout": "rijen"` and `python3 archimate-view.py --migrate spec.json` runs
- **THEN** the exit code is 1 and stdout reports `REVIEW      spec.json: layout "rijen" was drawn as a column so far; it is now "column"`

### Requirement: --migrate --write keeps the BOM, symlinks and file permissions
`--migrate --write` SHALL keep a byte order mark at the start of a file, rewrite the target file of a symlink and leave the link in place, and keep the file permissions of the rewritten file. It SHALL first write a temporary file `.migrate-<…>` next to the target and then move it over the target, so that none is left behind.

#### Scenario: BOM and symlink
- **WHEN** `bom.json` with a BOM has `voet`, `link.json` is a symlink to `real/t.json` (permissions `-rw-r-----`), which also has `voet`, and `python3 archimate-view.py --migrate bom.json link.json --write` runs
- **THEN** the exit code is 0 and stdout ends with `MIGRATE     read 2 specs; 2 rewritten, 0 errors`
- **AND** `bom.json` still starts with the BOM, `link.json` is still a symlink, and `real/t.json` has `footer` with permissions `-rw-r-----`

#### Scenario: No temporary file left behind
- **WHEN** `python3 archimate-view.py --migrate spec.json --write` rewrites a spec with `voet`
- **THEN** the exit code is 0, stdout reports `MIGRATE     spec.json: rewrote voet → footer`, and there is no `.migrate-` file in the folder

### Requirement: --migrate converts an old block at the new house-rules path
If `.archimate-kit/house-rules.md` still holds a `nesting-regels` block, `--migrate` SHALL convert that block, in the same file, to a `notation-rules` block with English row keys and the default policy. If the file uses CRLF line endings, the new block SHALL use them too.

#### Scenario: Old block at the new path
- **WHEN** `p1/.archimate-kit/house-rules.md` has a `nesting-regels` block with one row and `python3 archimate-view.py --migrate p1` runs
- **THEN** the exit code is 1 and stdout reports `MIGRATE     p1/.archimate-kit/house-rules.md: would rewrite nesting-regels → notation-rules, genest → nested, relatie → relation, richting → direction, bron → source`
- **AND** the diff shows `"policy": {"allow": ["standard", "tolerated", "deviation"], "warn": []},`

#### Scenario: CRLF stays CRLF
- **WHEN** `p5/.archimate-kit/house-rules.md` with CRLF line endings has a `nesting-regels` block with one row and `python3 archimate-view.py --migrate p5 --write` runs
- **THEN** the exit code is 0, and stdout reports `MIGRATE     p5/.archimate-kit/house-rules.md: rewrote nesting-regels → notation-rules, genest → nested, relatie → relation, richting → direction, bron → source`
- **AND** every line of the file, including those of the new block, ends in CRLF

#### Scenario: The direction doel becomes target
- **WHEN** `p1/.archimate-kit/house-rules.md` has a `nesting-regels` block with one row whose `richting` is `doel` and `python3 archimate-view.py --migrate p1` runs
- **THEN** the exit code is 1 and stdout reports `MIGRATE     p1/.archimate-kit/house-rules.md: would rewrite nesting-regels → notation-rules, genest → nested, relatie → relation, richting → direction, doel → target`
- **AND** the diff shows `"direction": "target"`

### Requirement: --migrate refuses an old block it cannot convert
If a house-rules file has more than one `nesting-regels` block, a `nesting-regels` block next to a `notation-rules` block, or a `nesting-regels` block that is not valid JSON or not a list of objects, `--migrate` SHALL NOT convert the file and SHALL print an `ERROR` line on stderr that gives the reason, with exit 2.

#### Scenario: Two blocks
- **WHEN** `p2/.archimate-svg/huisregels.md` has two `nesting-regels` blocks and `python3 archimate-view.py --migrate p2` runs
- **THEN** the exit code is 2 and stderr reports `ERROR       p2/.archimate-svg/huisregels.md: 2 nesting-regels blocks; merge them into one first`

#### Scenario: An old and a new block in one file
- **WHEN** `p6/.archimate-kit/house-rules.md` has a `nesting-regels` block and a `notation-rules` block and `python3 archimate-view.py --migrate p6 --write` runs
- **THEN** the exit code is 2, stderr reports `ERROR       p6/.archimate-kit/house-rules.md: both a nesting-regels and a notation-rules block; merge them first`, and the file is unchanged

#### Scenario: Invalid JSON
- **WHEN** the block in `p3/.archimate-kit/house-rules.md` is `[{bad` and `python3 archimate-view.py --migrate p3` runs
- **THEN** the exit code is 2 and stderr starts with `ERROR       p3/.archimate-kit/house-rules.md: the nesting-regels block is not valid JSON (`

#### Scenario: Not a list of objects
- **WHEN** the block in `p4/.archimate-kit/house-rules.md` is `{"a": 1}` and `python3 archimate-view.py --migrate p4` runs
- **THEN** the exit code is 2 and stderr reports `ERROR       p4/.archimate-kit/house-rules.md: the nesting-regels block is not a list of objects`

### Requirement: A field of the wrong type is an error
A field with a value of the wrong type (such as `width`, `title`, `size`, `pos`, `gap`, `id`, `label`, `route` or `anchor`; `true` is not a number) SHALL be reported through the error channel in every mode that reads the spec, with one `ERROR` line per field that names the field, its location and the expected type, exit 2 and no traceback.

#### Scenario: A string where a number belongs
- **WHEN** `python3 archimate-view.py s.json x.svg` runs on a spec with `"width": "800"`
- **THEN** the exit code is 2 and stderr starts with `` ERROR       s.json: `width` in the spec must be a number, not "800". ``

#### Scenario: A size with one number
- **WHEN** element `a` has `"size": [100]` and `--validate` runs
- **THEN** the exit code is 2 and stderr starts with `` ERROR       s.json: `size` of element 'a' must be a list of two numbers, not [100]. ``

### Requirement: A one-point route is an error
A `route` with exactly one point SHALL be an error (exit 2, one `ERROR` line), because the first point snaps to the source and the last to the target. An empty `route` SHALL still mean the automatic route.

#### Scenario: One point
- **WHEN** the `serving` relationship from `a` to `b` has `"route": [[200, 60]]` and `python3 archimate-view.py s.json x.svg` runs
- **THEN** the exit code is 2 and stderr is `` ERROR       s.json: `route` of relationship 'a' → 'b' has one point; a route needs at least two: the first snaps to the edge of 'a', the last to the edge of 'b'. ``

#### Scenario: An empty route
- **WHEN** the same relationship has `"route": []`
- **THEN** the exit code is 0

### Requirement: A target path in a missing folder is an error
If the script cannot write a target file (rendering, `--library`, `--drawio`, `--archi`, `--pin-layout`, `--nest`), it SHALL print `ERROR       <target>: cannot write it (<reason>)` on stderr, with exit 2 and no traceback.

#### Scenario: A folder that does not exist
- **WHEN** `python3 archimate-view.py order-process.json missing/x.svg` runs and the folder `missing` does not exist
- **THEN** the exit code is 2 and stderr is `ERROR       missing/x.svg: cannot write it (No such file or directory)`

### Requirement: A rewritten spec keeps its style
`--view`, `--nest` and `--pin-layout` SHALL write a spec back in its own style: a spec on one line stays on one line; a compact spec (most elements and relationships each on one line) stays compact, with every object that holds no nested objects on one line; any other spec gets the indentation of its first indented line at the shallowest level. CRLF line endings SHALL stay.

#### Scenario: A compact spec
- **WHEN** `--view` nests a function `f` in component `k` of a compact spec indented by one space
- **THEN** `{"id": "f", "type": "Application_Function", "label": "F"}` and `{"from": "k", "to": "f", "type": "assignment"}` are each on one line, and the keys of `k`, which now has `children`, are each on a line of their own

#### Scenario: Four spaces
- **WHEN** the same spec was written with `json.dumps(…, indent=4)`
- **THEN** the rewritten spec is indented by four spaces

#### Scenario: One relationship on one line, with CRLF
- **WHEN** a spec indented by two spaces, with CRLF, has one relationship on one line and `--nest` writes it to `nested.json`
- **THEN** `nested.json` is indented by two spaces, with each element over several lines, and every line ends in CRLF

### Requirement: --migrate writes its ERROR lines to stderr
`--migrate` SHALL write every `ERROR` line to stderr, as the other modes do, and the `MIGRATE`, `REVIEW` and diff lines to stdout.

#### Scenario: A file that is not a spec
- **WHEN** `archimate-view.py --migrate mp/pkg.json` runs on a JSON file without an `elements` list
- **THEN** the exit code is 2, stderr is `` ERROR       mp/pkg.json: not a spec (a JSON object with an `elements` list) `` and stdout is `MIGRATE     read 0 specs; 0 to rewrite, 1 error`

### Requirement: label/no-type-suffix — a label has no type suffix
A label SHALL NOT end in a type suffix in parentheses, whether with the type's display name (`(Application Component)`) or with the short type name (`(Component)`), ignoring case; such a label SHALL reject the spec with exit code 2 and a message that starts with `label/no-type-suffix`. The label of a junction is exempt.

#### Scenario: Suffix with the type's display name
- **WHEN** `--validate` runs on a spec with element `a` of type `Application_Component` and label `Payment (Application Component)`
- **THEN** the exit code is 2
- **AND** stderr contains `label/no-type-suffix — the label of 'a' ends in a type suffix '(application component)'`

#### Scenario: Short type name, and all violations in one run
- **WHEN** `--validate` runs on a spec with two components, `a` with label `Payment (Application Component)` and `b` with label `Shop (Component)`
- **THEN** the exit code is 2
- **AND** stderr reports both labels in the same run, the second with `'(component)'`

#### Scenario: Case and trailing spaces do not matter
- **WHEN** `--validate` runs on a spec with a component labeled `Shop (COMPONENT)` followed by spaces
- **THEN** the exit code is 2
- **AND** stderr contains `label/no-type-suffix — the label of 'a' ends in a type suffix '(component)'`

#### Scenario: A junction may end in (and)
- **WHEN** `--validate` runs on a spec with an element of type `Junction_And` and label `x (and)`
- **THEN** the exit code is 0

### Requirement: nesting/no-line-when-nested — nest is an optional assertion
The `nest` field on a relationship SHALL be optional and act only as an assertion: `nest: true` SHALL reject the spec with exit code 2 when the two elements of the relationship are not parent and child in the `elements` tree; a child in `children` with an allowed type pair counts as nesting even without `nest`.

#### Scenario: nest true without a child
- **WHEN** `--validate` runs on a spec with two separate elements `a` (component) and `b` (service) and a `realization` relationship from `a` to `b` with `nest: true`
- **THEN** the exit code is 2
- **AND** stderr has `nesting/no-line-when-nested — relationship 'a' → 'b' has nest: true, but 'b' is not a child of 'a' in the elements tree.`

#### Scenario: A child without nest still counts as nesting
- **WHEN** `--validate` runs on a spec in which service `b` is in the `children` of component `a` and a `realization` relationship from `a` to `b` has no `nest` field
- **THEN** the exit code is 0
- **AND** stdout is `spec is valid: 2 elements, 1 relationship (1 nested, 0 drawn as lines), 0/0 straight lines, 0 label warnings`

#### Scenario: With nest true and a child, the result is the same
- **WHEN** the same spec runs with `nest: true` on the relationship
- **THEN** the exit code is 0
- **AND** stdout is identical to the run without `nest`

#### Scenario: nest true also works when the container is the target of the relationship
- **WHEN** `--validate` runs on a spec in which requirement `c` is in the `children` of goal `p` and a `realization` relationship from `c` to `p` has `nest: true`
- **THEN** the exit code is 0
- **AND** stdout reports `(1 nested, 0 drawn as lines)`

### Requirement: A spec with 0.x names gets one WARNING that names --migrate
When a spec holds a key or value of 0.x (`van`/`naar`, `voet`, `_inleiding`, `_leespunten`, `"rij"`/`"kolom"`, the old note keys or `_nest`), every mode that reads it SHALL first print one `WARNING` per file on stderr that names them and the `--migrate` command, and SHALL then treat each as an unknown key or value: a spec without `from`/`to` or with an old layout value fails with exit 2. A layout value other than `"row"` or `"column"` SHALL give exit 2 with a message that names `--migrate`.

#### Scenario: A spec in the 0.x dialect
- **WHEN** `python3 archimate-view.py old.json --validate` runs on a spec with `van` and `naar` in its relationships, `voet`, `_inleiding`, `_leespunten`, `"kolom"`, `"rij"` and the old note keys
- **THEN** the exit code is 2, stdout is empty and nothing is written
- **AND** stderr starts with `WARNING     old.json: _herkomst, _oefening, _kaal, _inleiding, _leespunten, voet, kolom, rij, van, naar are 0.x names, which 1.0 does not read. Run: archimate-view.py --migrate old.json --write`

#### Scenario: An old key that is only unknown
- **WHEN** `--validate` runs on a valid spec that also has `"voet": "x"`
- **THEN** the exit code is 0
- **AND** stderr is `WARNING     v.json: voet is a 0.x name, which 1.0 does not read. Run: archimate-view.py --migrate v.json --write`, followed by `WARNING     v.json: unknown key "voet" in the spec.`

#### Scenario: An unknown layout value
- **WHEN** an element has `"layout": "rijen"`
- **THEN** the exit code is 2 and the error says `the layout of element 'a' must be "row" or "column", not "rijen". `archimate-view.py --migrate` converts it`

### Requirement: File extensions match in any letter case
The script SHALL recognize an argument as a spec by the extension `.json` in any case (`.JSON`, `.Json`), and a target file by `.svg` in any case; `--migrate` SHALL also read `.JSON` as a spec and `.MD` as Markdown, and `--embed` SHALL refer to the spec by its own name.

#### Scenario: Spec.JSON
- **WHEN** `python3 archimate-view.py Spec.JSON out.svg` runs
- **THEN** the exit code is 0, `out.svg` shows that spec and not the demo spec, and `Spec.JSON` is unchanged

#### Scenario: Old.JSON in a folder
- **WHEN** folder `mp` holds an old spec `Old.JSON` with `voet` and `archimate-view.py --migrate mp` runs
- **THEN** stdout reports `MIGRATE     mp/Old.JSON: would rewrite voet → footer`

#### Scenario: Note.MD
- **WHEN** `Note.MD` has the old embed markers and `archimate-view.py --migrate Note.MD` runs
- **THEN** the exit code is 1, stderr is empty and stdout reports `MIGRATE     Note.MD: would rewrite archimate-svg → archimate-kit`

#### Scenario: My.JSON embedded
- **WHEN** `My.JSON` goes into `target.md` with `--embed` after `--view`
- **THEN** `target.md` contains `` *Generated from `My.JSON` with archimate-kit. ``
