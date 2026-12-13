# notation-rules-and-nesting-check Specification

## Purpose
The notation rules decide which relationships may be drawn as nesting (containment): `nesting/needs-allowed-relation` allows nesting only for the type pairs in an exhaustive table with three conformance levels (standard, tolerated, deviation), which a project can extend with project rows from its house rules. This capability defines the table, the direction per row, the documentation tables generated from the table data, and the nesting check that finds missed nestings.

## Requirements

### Requirement: Each table row prescribes the direction of the relationship
Each row of the nesting table SHALL prescribe whether the container is the source (`source`) or the target (`target`) of the underlying relationship; a nesting whose relationship runs the other way SHALL make the spec fail with exit code 2, even when the type pair is in the table.

#### Scenario: Requirement in goal has the container as target
- **WHEN** `--validate` runs on a spec in which `Motivation_Requirement` `c` is in `Motivation_Goal` `p`, with a `realization` relationship from `c` to `p`
- **THEN** the exit code is 0
- **AND** stdout reports `(1 nested, 0 drawn as lines)`

#### Scenario: The same nesting with the relationship reversed fails
- **WHEN** the same spec runs with the `realization` relationship from `p` to `c`
- **THEN** the exit code is 2
- **AND** stderr contains `realization (container = target, standard)`

#### Scenario: Capability in component and component in capability mirror each other
- **WHEN** `--validate` runs on a spec in which an `Application_Component` `c` is in a `Strategy_Capability` `p`, with a `realization` relationship from `c` to `p`
- **THEN** the exit code is 0
- **AND** the same nesting with the relationship from `p` to `c` is rejected with exit code 2 and `realization (container = target, tolerated)` in the message

#### Scenario: A component wrapped around a capability has the container as source
- **WHEN** `--validate` runs on a spec in which a `Strategy_Capability` `c` is in an `Application_Component` `p`, with a `realization` relationship from `p` to `c`
- **THEN** the exit code is 0
- **AND** the same nesting with the relationship from `c` to `p` is rejected with exit code 2 and `realization (container = source, deviation)` in the message

### Requirement: Nesting without a relationship is rejected
A nesting SHALL always have a relationship between container and child in `relations`, because `nesting/no-line-when-nested` drops the line, not the relationship; an element in `children` with no relationship to its parent SHALL make the spec fail with exit code 2. The message SHALL name the relationships that the nesting table allows for that pair, as JSON that can go straight into `relations`, with the specific rows before `composition` and `aggregation`, and at most three.

#### Scenario: A child with no relationship to its parent
- **WHEN** `--validate` runs on a spec in which service `b` is in the `children` of component `a` and `relations` is empty
- **THEN** the exit code is 2
- **AND** stderr contains `nesting/needs-allowed-relation — 'b' is nested in 'a', but the spec has no relationship between them.`

#### Scenario: The message names the relationship to add
- **WHEN** `--validate` runs on a spec in which function `f` is in the `children` of component `k`, with no relationship between the two
- **THEN** stderr contains `Add one that the nesting table allows: {"from": "k", "to": "f", "type": "assignment"}, or {"from": "k", "to": "f", "type": "composition"}`
- **AND** the exit code is 2

### Requirement: A project row has a strict schema without wildcards
Each project row SHALL be an object with non-empty lists `container` and `nested` of concrete element types (no `*`), a `relation` from the 11 relationship types, a `direction` of `source` or `target`, and optionally a `conformance` (`standard`, `tolerated` or `deviation`; default `deviation`); `when` and `rationale` are informational, not validated. Any other key SHALL be an error; an old key (`genest`, `relatie`, `richting`, `voorwaarde`, `waarom`) SHALL get the new name in its message. A violation SHALL fail with exit code 2.

#### Scenario: A wildcard is not allowed
- **WHEN** a project row has `"container": ["*"]` and `--validate` runs on a spec with a nesting
- **THEN** the exit code is 2
- **AND** the message on stderr, which starts with the path of `house-rules.md` and `notation-rules.nesting[0]`, ends with `unknown type ['*']. A project row allows no wildcards: every type must be a known element type.`

#### Scenario: An unknown relationship
- **WHEN** a project row has `"relation": "hosts"`
- **THEN** the exit code is 2
- **AND** stderr contains `unknown relationship type 'hosts'. Valid: access, aggregation, assignment, association, composition, flow, influence, realization, serving, specialization, triggering.`

#### Scenario: An invalid direction
- **WHEN** a project row has `"direction": "bron"`
- **THEN** the exit code is 2
- **AND** stderr contains `'direction' must be 'source' or 'target', not 'bron'.`

#### Scenario: An old key in the new block
- **WHEN** a project row in the `notation-rules` block has `"genest"`
- **THEN** the exit code is 2
- **AND** stderr contains `unknown key 'genest'; in the notation-rules block it is 'nested'.`

### Requirement: Nesting check A does not count legitimate lines as open
The check SHALL NOT count a line that cannot nest as an open case, but SHALL report it as a legitimate line: `multiple` when the child realizes more than one capability, and `blocked` when the child already has another parent that is not a capability figure; a composition or aggregation line between any two types SHALL never be reported. The exit code then stays 0.

#### Scenario: Multiple
- **WHEN** the check runs on `multiple.json`, in which component `k` realizes two capabilities `c1` and `c2`, all three as free-standing elements
- **THEN** stdout contains `  ok  multiple.json: 0 open, 2 drawn as lines`
- **AND** each detail line starts with `multiple` and ends with `'k' realizes 2 capabilities, so 'exactly one' fails`
- **AND** the exit code is 0

#### Scenario: Blocked
- **WHEN** the check runs on `blocked.json`, in which service `s` is already in component `k2` and a second component `k` realizes `s` through a line
- **THEN** stdout contains `  ok  blocked.json: 0 open, 1 drawn as a line` and below it `blocked      k -realization-> s  (standard, container=k) — 's' is already in 'k2', and that is not a capability figure`
- **AND** the exit code is 0

#### Scenario: A composition line between two components
- **WHEN** the check runs on `composition-line.json`, with two free-standing components and a `composition` line from `a` to `b`
- **THEN** stdout contains `  ok  composition-line.json: 0 open, 0 drawn as lines`
- **AND** the exit code is 0

### Requirement: Nesting check B reports free-standing data objects of one component
The check SHALL report each free-standing `Application_DataObject` (no parent) that touches exactly one component through non-nested relationships as `OPEN` (a candidate for composition nesting), and an object that touches more than one component as `shared`, with no open case. A relationship through a nested element counts for the enclosing `Application_Component`; another element does not count, but the `OPEN` line SHALL name it; an object that touches no component SHALL NOT be reported.

#### Scenario: One component touches the object
- **WHEN** the check runs on `data-one.json`, with component `k`, a free-standing data object `d` and an `access` relationship from `k` to `d`
- **THEN** stdout contains `OPEN         data object 'd' touches only k — candidate for composition nesting (verify that the object appears nowhere else)`
- **AND** the exit code is 1

#### Scenario: Two components touch the object
- **WHEN** the check runs on `data-shared.json`, in which two components `k1` and `k2` touch the free-standing data object `d`
- **THEN** stdout contains `  ok  data-shared.json: 0 open, 1 drawn as a line` and below it `shared       data object 'd' touches 2: k1, k2`
- **AND** the exit code is 0

#### Scenario: A nested function counts for its component
- **WHEN** the check runs on `data-via-function.json`, in which only function `f`, nested in component `k`, touches the free-standing data object `d`
- **THEN** stdout contains `OPEN         data object 'd' touches only k — candidate for composition nesting (verify that the object appears nowhere else)`
- **AND** the exit code is 1

#### Scenario: A process does not count
- **WHEN** the check runs on `data-mixed.json`, in which component `k` and `Business_Process` `p` touch the free-standing data object `d`
- **THEN** stdout contains `OPEN         data object 'd' touches only k of the components; p also touches it — candidate for composition nesting (verify that the object appears nowhere else)`
- **AND** the exit code is 1

#### Scenario: No component
- **WHEN** the check runs on `data-process.json`, in which only `Business_Process` `p` touches the free-standing data object `d`
- **THEN** stdout contains `  ok  data-process.json: 0 open, 0 drawn as lines`
- **AND** the exit code is 0

### Requirement: The nesting check handles several specs with one total
`archimate-view.py --check-nesting` SHALL accept one or more specs, show one block per spec, end with `<N> open cases across <M> specs` (in the singular for 1, as in `1 open case across 1 spec`), and exit with code 1 as soon as at least one spec has an open case, otherwise with code 0.

#### Scenario: One open spec and one clean spec
- **WHEN** `python3 archimate-view.py missed.json data-shared.json --check-nesting` runs
- **THEN** stdout contains the block `OPEN  missed.json: 1 open, 0 drawn as lines` and the block `  ok  data-shared.json: 0 open, 1 drawn as a line`
- **AND** stdout ends with `1 open case across 2 specs`
- **AND** the exit code is 1

#### Scenario: Two clean specs
- **WHEN** `python3 ../../scripts/archimate-view.py generator-chain.json workflow.json --check-nesting` runs from `plugins/archimate-kit/skills/view/references/examples`
- **THEN** stdout ends with `0 open cases across 2 specs`
- **AND** the exit code is 0

### Requirement: The nesting check rejects bad input with exit code 2
`archimate-view.py --check-nesting` SHALL show the usage on stderr when run without arguments, and SHALL report a spec that fails validation as `ERROR`, both with exit code 2, so that exit code 1 stays reserved for open cases.

#### Scenario: No arguments
- **WHEN** `python3 archimate-view.py --check-nesting` runs without arguments
- **THEN** the exit code is 2
- **AND** stderr contains `ERROR       command line: too few arguments. Usage: archimate-view.py spec.json [spec.json …] --check-nesting` and stdout is empty

#### Scenario: An invalid spec
- **WHEN** `python3 archimate-view.py double.json --check-nesting` runs on a spec with a duplicate id `a`
- **THEN** the exit code is 2
- **AND** stderr has an `ERROR` line with `duplicate element id: 'a'`

### Requirement: A relationship with a more distant ancestor is implicit
A relationship between an element and an element nested more than one level inside it (a more distant ancestor, not the direct parent) SHALL count as expressed by the nesting: it SHALL NOT be drawn as a line, SHALL count among the nestings in the totals, and SHALL NOT count in the nesting check. Otherwise such a line would run from a container through its own header and the sibling boxes to its grandchild. A second relationship between a parent and its direct child SHALL count the same way.

#### Scenario: Component, capability and function
- **WHEN** `--validate` runs on a spec with component `k` containing capability `cap` containing function `f`, with the relationships `realization` from `k` to `cap`, `realization` from `f` to `cap` and `assignment` from `k` to `f`
- **THEN** stdout is `spec is valid: 3 elements, 3 relationships (3 nested, 0 drawn as lines), 0/0 straight lines, 0 label warnings`
- **AND** the generated SVG has no `class="ln"`

#### Scenario: Specs as agents write them
- **WHEN** `python3 benchmarks/bench.py benchmarks/agentspecs/*.json` runs
- **THEN** the `bare` column adds up to 5, with 22 of the 26 specs at 0

#### Scenario: A second relationship with the parent
- **WHEN** `--validate` runs on a spec with component `k` containing function `f`, with the relationships `assignment` from `k` to `f` and `flow` from `f` to `k`
- **THEN** stdout is `spec is valid: 2 elements, 2 relationships (2 nested, 0 drawn as lines), 0/0 straight lines, 0 label warnings`

### Requirement: The table in the docs is generated from the data
The nesting table SHALL have one source: `plugins/archimate-kit/skills/view/scripts/archimate_kit/data/notation-rules.json`, which the code reads as `NESTING_RULES`, with a conformance of `standard`, `tolerated` or `deviation` per row. The tables in `references/notation-rules.md` SHALL be generated by `tools/gen_rules_md.py`, between two markers, and `tests/test_rules_md.py` SHALL fail as soon as they no longer match the data.

#### Scenario: The current tables are up to date
- **WHEN** `python3 tools/gen_rules_md.py --verify` runs
- **THEN** the exit code is 0
- **AND** the tables show 17 standard rows, 7 tolerated and 2 deviation

#### Scenario: A changed row without regeneration
- **WHEN** a change edits a row in `data/notation-rules.json` without running `tools/gen_rules_md.py`
- **THEN** `python3 tools/gen_rules_md.py --verify` gives exit code 1
- **AND** `tests/test_rules_md.py` fails, and with it the regression suite

### Requirement: Project rows come from the house rules, searched from the spec
`archimate-view.py` SHALL read project-specific nesting rows (project rows) from the code block tagged `json notation-rules` in `.archimate-kit/house-rules.md`, and allow a nesting that such a row covers. It SHALL search for the file upward from the spec's directory and, failing that, upward from the working directory; a mode without a spec searches from the working directory. It SHALL cache the rows per file found, so a run over specs in different projects uses each project's own house rules.

#### Scenario: A project row allows an extra nesting
- **WHEN** the working directory has a `.archimate-kit/house-rules.md` with a block `{"nesting": [{"container": ["Technology_SystemSoftware"], "nested": ["Application_Component"], "relation": "assignment", "direction": "source", "when": "only when a", "rationale": "b"}]}` and `--validate` runs on a spec in which component `app` is in system software `sw`, with an `assignment` relationship from `sw` to `app`
- **THEN** the exit code is 0
- **AND** stdout reports `(1 nested, 0 drawn as lines)`

#### Scenario: Without house rules the same nesting is rejected
- **WHEN** the same spec runs from a working directory where neither that directory, nor an ancestor, nor the spec's directory or one of its ancestors has house rules
- **THEN** the exit code is 2
- **AND** stderr contains `nesting/needs-allowed-relation — nesting Technology_SystemSoftware ⊃ Application_Component ('sw' ⊃ 'app') is not allowed`

#### Scenario: Searching upward from a subdirectory
- **WHEN** the same spec is in a subdirectory two levels below the directory with `.archimate-kit/house-rules.md`
- **THEN** the exit code is 0

#### Scenario: The spec's directory comes before the working directory
- **WHEN** the spec is in the project directory with `.archimate-kit/house-rules.md`, but the command runs from another directory with no ancestor that has house rules
- **THEN** the exit code is 0

### Requirement: The notation-rules block is one valid JSON object
A house-rules file SHALL contain at most one code block tagged `json notation-rules`, holding a valid JSON object with the keys `nesting` (a list), `policy` and `language`, each optional, and no other keys. More than one block, invalid JSON, a value that is not an object, a `nesting` that is not a list, or an unknown key SHALL fail with exit code 2. A house-rules file without such a block yields no project rows, gets the default policy and gives no error.

#### Scenario: Two blocks
- **WHEN** a house-rules file contains two `json notation-rules` blocks and `--validate` runs on a spec with a nesting
- **THEN** the exit code is 2
- **AND** stderr gives the number of blocks found (`2`), and the message ends with `Merge all project rows into one block.`

#### Scenario: Invalid JSON
- **WHEN** the block contains truncated JSON
- **THEN** the exit code is 2
- **AND** stderr contains `the notation-rules block is not valid JSON`

#### Scenario: A list instead of an object
- **WHEN** the block contains a JSON list of rows
- **THEN** the exit code is 2
- **AND** stderr contains `the notation-rules block must be an object with "nesting"`

#### Scenario: A house-rules file without a block
- **WHEN** a house-rules file contains only text, with no `json notation-rules` block
- **THEN** there is no error message about the file
- **AND** a nesting outside the built-in table is still rejected with `nesting/needs-allowed-relation — nesting …`

### Requirement: The policy in the house rules allows, warns about or refuses a conformance level
The `notation-rules` block SHALL accept an optional `policy` with lists `allow` and `warn` of conformance levels (`standard`, `tolerated`, `deviation`). Without `policy` everything SHALL be allowed; with only `warn`, the rest stays allowed. A row in `allow` SHALL apply silently, one in `warn` with a `WARNING` line on stderr for `--validate` and `--chain`; a row in neither SHALL NOT apply, not even a built-in one. Another value, a level in both lists or another key SHALL give exit 2.

#### Scenario: Warning
- **WHEN** the house rules have a project row and `"policy": {"warn": ["deviation"]}`, and `--validate` runs on a spec with that nesting (`s` ⊃ `c` via `assignment`)
- **THEN** the exit code is 0
- **AND** stderr is `WARNING     nesting s → c (assignment) is a deviation (policy: warn)`

#### Scenario: In the chain, the warning counts as a soft warning
- **WHEN** the same spec goes through `--chain --no-png`
- **THEN** the same `WARNING` line is on stderr
- **AND** stdout ends with `RESULT      exit 0 — green, but 1 soft warning: mention it at the review gate`

#### Scenario: Refusing
- **WHEN** the house rules have the same row and `"policy": {"allow": ["standard", "tolerated"]}`
- **THEN** the exit code is 2
- **AND** stderr contains `(the policy in the house rules does not allow deviation for this pair)`

#### Scenario: A row with its own conformance
- **WHEN** the project row has `"conformance": "tolerated"` and the policy has `"warn": ["deviation"]`
- **THEN** the exit code is 0 and stderr is empty

#### Scenario: A wrong policy
- **WHEN** the policy has `"allow": ["standard"], "warn": ["standard"]`
- **THEN** the exit code is 2 and stderr contains `notation-rules.policy: 'standard' is in both allow and warn.`

### Requirement: The house rules choose the language of the text in the document
The `language` key in the `notation-rules` block SHALL set the language of the text that ends up in the user's document: the legend line (`--legend`, `--chain`, `--embed`), the provenance line of `--embed` and the comment lines of `--plantuml`. Without the key, that text SHALL be English; `"nl"` SHALL give the Dutch text of 0.x. The fixed text of the diagram, the report lines and `Metrics:` SHALL stay English either way. Any other value SHALL give exit 2.

#### Scenario: English without the key
- **WHEN** `--legend` runs on `generator-chain.json` in a working directory without house rules
- **THEN** stdout starts with `> Legend for the stereotype icons (Driver, Goal, Requirement`
- **AND** the fourth line of `--plantuml` on a spec without a `title` is `' Generated from the diagram spec with --plantuml.`
- **AND** the `--embed` block contains the line `` *Generated from `generator-chain.json` with archimate-kit. Do not edit the SVG by hand; edit the spec.* ``

#### Scenario: Dutch
- **WHEN** `.archimate-kit/house-rules.md` in the spec's directory has a block `{"language": "nl"}`
- **THEN** the stdout of `--legend` starts with `> Legende van de stereotype-iconen (`, and the comment line of `--plantuml` is `' Gegenereerd uit de diagramspecificatie met --plantuml.`
- **AND** the `--embed` block contains the line `` *Herkomst: gegenereerd uit `generator-chain.json` met archimate-kit; de SVG wordt niet met de hand bewerkt, wijzig de spec.* ``, and the line in the layout comment stays `Metrics:`

#### Scenario: A block with only the language
- **WHEN** the `notation-rules` block has only `{"language": "nl"}`, without `nesting`
- **THEN** `--validate` on `generator-chain.json` gives exit 0 with no message about the house rules, and the block yields no project rows

#### Scenario: An unknown language
- **WHEN** the block has `{"language": "fr"}` and `--legend` runs
- **THEN** the exit code is 2 and stdout is empty
- **AND** stderr is `ERROR       <path>: notation-rules.language: must be 'en' or 'nl', not 'fr'.`

### Requirement: All bad project rows are reported in one run
The generator SHALL report every bad row of the `notation-rules` block in the same run, with one `ERROR` line per row that names its index, instead of stopping at the first.

#### Scenario: Three bad rows
- **WHEN** `nesting` has three rows: one with `"container": ["*"]`, the number `5`, and one with `"relation": "hosts"`, and `--validate` runs
- **THEN** the exit code is 2, and stderr has three `ERROR` lines with `notation-rules.nesting[0]: unknown type ['*'].`, `notation-rules.nesting[1]: every row must be an object, not a number.` and `notation-rules.nesting[2]: unknown relationship type 'hosts'.`

### Requirement: A project row may use an alias name
A project row SHALL also accept, in `container` and `nested`, an alias name from the vocabulary (`Other_Grouping`); it counts as the type the alias stands for.

#### Scenario: Other_Grouping as container
- **WHEN** a project row `{"container": ["Other_Grouping"], "nested": ["Application_Component"], "relation": "serving", "direction": "source"}` exists, a Grouping `g` nests a component `app` through `serving g → app`, and `--validate` runs
- **THEN** the exit code is 0 and stdout starts with `spec is valid: 2 elements, 1 relationship (1 nested, 0 drawn as lines)`
- **AND** the same spec without house rules gives exit 2 with `nesting Grouping ⊃ Application_Component ('g' ⊃ 'app') is not allowed`

### Requirement: Nesting check A reports a capability wrapper that the policy does not allow
When the element that a row would nest in a Strategy_Capability is already in an Application_Component, the relationship can only nest through the capability wrapper, and that wrapper counts as `deviation`, whatever the conformance of the row. When the policy in the house rules does not allow `deviation`, the nesting check SHALL count the relationship as a legitimate line, with a `blocked` line that names the conformance of the row and the policy.

#### Scenario: Policy without deviation
- **WHEN** the house rules have `{"policy": {"allow": ["standard", "tolerated"]}}`, function `f` is in component `k`, `realization f → cap` runs to a Strategy_Capability `cap`, and `--check-nesting` runs
- **THEN** the exit code is 0 and stdout reports `  ok  spec.json: 0 open, 1 drawn as a line` with `blocked      f -realization-> cap  (tolerated, container=cap) — 'f' is already in 'k', and the policy in the house rules does not allow the capability wrapper (deviation)`

### Requirement: nesting/needs-allowed-relation — nesting only for type pairs from the exhaustive table
An element in the `children` of another element SHALL be valid only when the spec has a relationship between the two whose type pair is in the exhaustive nesting table `NESTING_RULES`; otherwise validation SHALL fail with exit code 2 and a message that lists the allowed relationships for that pair. The table has 26 rows with three conformance levels: 17 `standard`, 7 `tolerated` and 2 `deviation`. A project can extend it with project rows from its house rules.

#### Scenario: A type pair outside the table is rejected
- **WHEN** `python3 archimate-view.py spec.json --validate` runs on a spec in which `b` (`Business_Process`) is in the `children` of `a` (`Application_Component`), with a `serving` relationship from `a` to `b`
- **THEN** the exit code is 2
- **AND** stderr contains `nesting/needs-allowed-relation — nesting Application_Component ⊃ Business_Process ('a' ⊃ 'b') is not allowed with the relationships in the spec: serving from a to b.`
- **AND** the message lists the allowed relationships: `composition (container = source, standard), aggregation (container = source, standard)`

#### Scenario: Composition and aggregation may nest any type pair
- **WHEN** `--validate` runs on a spec in which component `p` contains component `c`, with a `composition` relationship from `p` to `c`
- **THEN** the exit code is 0
- **AND** stdout reports `(1 nested, 0 drawn as lines)`

#### Scenario: A specific standard row
- **WHEN** `--validate` runs on a spec in which a `Business_Process` is in a `Business_Role`, with an `assignment` relationship from the role to the process
- **THEN** the exit code is 0

#### Scenario: An artifact deployed on system software or a device
- **WHEN** `--validate` runs on a spec in which a `Technology_Artifact` is in a `Technology_SystemSoftware`, and another in a `Technology_Device`, each with an `assignment` relationship from the container to the artifact
- **THEN** the exit code is 0
- **AND** stdout reports `(2 nested, 0 drawn as lines)`

#### Scenario: A tolerated row
- **WHEN** `--validate` runs on a spec in which an `Application_Component` is in a `Technology_Node`, with a `serving` relationship from the node to the component
- **THEN** the exit code is 0

#### Scenario: A deviation row
- **WHEN** `--validate` runs on a spec in which an `Application_Component` is in a `Business_Role`, with an `association` relationship from the role to the component
- **THEN** the exit code is 0

#### Scenario: A relationship type with no row for this pair
- **WHEN** `--validate` runs on a spec in which component `c` is in component `p`, with an `association` relationship from `p` to `c`
- **THEN** the exit code is 2
- **AND** stderr contains `association from p to c`

### Requirement: A message names the rule by its id
A validation message about a notation rule SHALL start with the rule id, followed by ` — `: `nesting/no-line-when-nested`, `label/no-type-suffix` or `nesting/needs-allowed-relation`. The id is the only name of a rule.

#### Scenario: A label with a type suffix
- **WHEN** `--validate` runs on a spec with an element `a` labeled `Portal (Application Component)`
- **THEN** the exit code is 2
- **AND** stderr contains `label/no-type-suffix — the label of 'a' ends in a type suffix`

### Requirement: House rules from 0.x are not read
In each directory, the script SHALL look only for `.archimate-kit/house-rules.md`, and in it only for the `notation-rules` block. Where it finds the 0.x file `.archimate-svg/huisregels.md` without the new file next to it, or a 0.x block in the new file, it SHALL print one `WARNING` per file on stderr that names `--migrate` for the project directory, and go on as if that file or block were not there.

#### Scenario: Only the 0.x file
- **WHEN** only `.archimate-svg/huisregels.md` exists, with a row that allows the nesting `sw` ⊃ `app`, and `--validate` runs on a spec with that nesting
- **THEN** the exit code is 2
- **AND** stderr starts with `WARNING     <path>/.archimate-svg/huisregels.md: .archimate-svg/huisregels.md is a 0.x file, which 1.0 does not read. Run: archimate-view.py --migrate <project directory> --write`
- **AND** then has `nesting/needs-allowed-relation — nesting Technology_SystemSoftware ⊃ Application_Component ('sw' ⊃ 'app') is not allowed`

#### Scenario: Both files in one directory
- **WHEN** a directory has both `.archimate-kit/house-rules.md`, with a row that allows the nesting, and `.archimate-svg/huisregels.md`
- **THEN** the rows of the new file apply, the exit code is 0 and stderr is empty

#### Scenario: A 0.x block in the new file
- **WHEN** `.archimate-kit/house-rules.md` has a `notation-rules` block that allows the nesting and also a `nesting-regels` block
- **THEN** the exit code is 0
- **AND** stderr is one `WARNING` that names `nesting-regels` and `--migrate`

### Requirement: A project row extends the table and does not override it
A project row SHALL only cover a combination of container type, nested type and relationship that is not yet in the built-in table, in either direction, and that does not appear earlier in the same block; a conflict SHALL fail with exit code 2.

#### Scenario: A row already in the built-in table, in the opposite direction
- **WHEN** a project row gives `Application_Component` ⊃ `Application_Service` via `realization` with `"direction": "target"`
- **THEN** the exit code is 2
- **AND** stderr contains `Application_Component ⊃ Application_Service via 'realization' is already in the built-in nesting table (standard).`

#### Scenario: A row already covered by a wildcard row
- **WHEN** a project row gives `Technology_SystemSoftware` ⊃ `Application_Component` via `composition`
- **THEN** the exit code is 2
- **AND** stderr contains `via 'composition' is already in the built-in nesting table (standard).`

#### Scenario: The same row twice in one block
- **WHEN** a block contains two rows for `Technology_SystemSoftware` ⊃ `Application_Component` via `assignment`
- **THEN** the exit code is 2
- **AND** stderr contains `notation-rules.nesting[1]` and `already appears earlier in this notation-rules block.`

#### Scenario: A new relationship for a pair with wildcard rows is not a conflict
- **WHEN** a project row gives `Technology_SystemSoftware` ⊃ `Application_Component` via `assignment`, a relationship the table does not yet list for this pair
- **THEN** the row is accepted, and `--validate` allows the matching nesting with exit code 0

### Requirement: Nesting check A reports nestable relationships drawn as lines
`archimate-view.py <spec.json> --check-nesting` SHALL assess every relationship drawn as a line whose type pair has a specific row in the nesting table (standard, tolerated, deviation or a project row) that the policy in the house rules allows, and SHALL report a missed nesting as `OPEN`; as soon as there is an open case anywhere, the exit code SHALL be 1, otherwise 0. Wildcard rows do not count.

#### Scenario: A spec with no missed nesting
- **WHEN** `python3 ../../scripts/archimate-view.py generator-chain.json --check-nesting` runs from `plugins/archimate-kit/skills/view/references/examples`
- **THEN** stdout is `  ok  generator-chain.json: 0 open, 0 drawn as lines`, followed by an empty line and `0 open cases across 1 spec`
- **AND** the exit code is 0

#### Scenario: Directly nestable
- **WHEN** the check runs on `missed.json`, with a component `a` and a service `b` as free-standing elements and a `realization` relationship from `a` to `b`
- **THEN** stdout contains `OPEN  missed.json: 1 open, 0 drawn as lines` and below it `OPEN         a -realization-> b  (standard, container=a) — directly nestable: put 'b' in the `children` of 'a'`
- **AND** the exit code is 1

#### Scenario: Nestable through the capability wrapper
- **WHEN** the check runs on a spec with capability `cap`, component `k` containing function `f`, and a `realization` line from `f` to `cap`
- **THEN** stdout contains `OPEN         f -realization-> cap  (tolerated, container=cap) — via a capability wrapper in 'k' (deviation), the capability as an intermediate layer in that component: put 'cap' in the `children` of 'k' (with a `realization` relationship from 'k' to 'cap') and 'f' in those of 'cap'`
- **AND** the exit code is 1

#### Scenario: A project row counts
- **WHEN** the working directory has a `.archimate-kit/house-rules.md` with a project row `Technology_SystemSoftware` ⊃ `Application_Component` via `assignment` (`source`), and the check runs on a spec with `sw` and `app` as free-standing elements and an `assignment` line from `sw` to `app`
- **THEN** stdout contains `OPEN         sw -assignment-> app  (deviation, container=sw) — directly nestable: put 'app' in the `children` of 'sw'`
- **AND** the exit code is 1

#### Scenario: The capability wrapper remedy validates
- **WHEN** the agent follows that remedy to the letter (`cap` in `k`, the `realization` relationship from `k` to `cap` added, `f` in `cap`)
- **THEN** `--chain` on the bare spec gives `NESTING     0 open · 0 drawn as lines` and `RESULT      exit 0 — green`: the `assignment` relationship from `k` to `f` has become implicit

#### Scenario: A row the policy refuses does not count
- **WHEN** the same house rules have `"policy": {"allow": ["standard", "tolerated"]}` and the check runs on the same spec
- **THEN** stdout reports `0 open` and the exit code is 0

### Requirement: --nest applies the remedies of the nesting table
`archimate-view.py spec.json [target.json] --nest` SHALL mechanically align the spec with the nesting table, writing to `target.json` or, without a target path, JSON to stdout, and SHALL report each fix:
- a nesting without a relationship gets the first relationship the table allows for that pair (in the order of the validation message);
- each open case of check A gets the remedy from its `OPEN` line: the element in the `children` of its container or, for the capability wrapper, the capability in the component (plus the `realization` relationship) and the element in the capability;
- a `"nest": true` to the old parent is dropped, because that relationship becomes a line.

It SHALL NOT nest a free-standing data object (check B): that is left to the modeler. When there is nothing to fix, it SHALL report `nothing to nest — …` without writing, with exit 0. The spec stays bare.

#### Scenario: The capability wrapper
- **WHEN** `--nest` runs on a bare spec with component `k` containing function `f`, capability `cap` outside it, an `assignment` relationship from `k` to `f` and a `realization` line from `f` to `cap`, with `s.json` as target
- **THEN** stdout is `s.json written — 1 fix: cap in k (+ realization k → cap), f in cap`
- **AND** `--chain` on `s.json` gives `NESTING     0 open · 0 drawn as lines` and exit 0

#### Scenario: A nesting without a relationship
- **WHEN** `--nest` runs on a spec in which function `f` is in the `children` of component `k`, with no relationship between the two
- **THEN** the written spec has a relationship `{"from": "k", "to": "f", "type": "assignment"}` and stdout reports `assignment k → f for the nesting`

#### Scenario: Nothing to nest
- **WHEN** `python3 archimate-view.py generator-chain.json --nest` runs
- **THEN** stdout is `nothing to nest — no open nesting case the nesting check can fix by itself` and the exit code is 0

#### Scenario: Specs as agents write them
- **WHEN** `--nest` runs on each of `agent-01` through `agent-13` in `benchmarks/agentspecs/`, specs that agents wrote from the text bench
- **THEN** every result validates
