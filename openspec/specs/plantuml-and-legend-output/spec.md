# plantuml-and-legend-output Specification

## Purpose
The text output of the skill: the same spec as an Archimate-PlantUML block (`--plantuml`), which the skill gives when the user or the house rules ask for text instead of the SVG, and as a legend line for the icons (`--legend`) that goes with the diagram; plus the command-line rules of the entry point `archimate-view.py`: one mode per call, exit 2 on a call error, `--help` and `--version`. This way the skill delivers a text diagram without rewriting the model.

## Requirements

### Requirement: --plantuml translates the model without loss
`archimate-view.py <spec.json> --plantuml` SHALL write the spec's model to stdout as an Archimate-PlantUML block with exactly one macro line for each element and each relationship, so that the number of macro lines (`grep -cE '^[A-Za-z_]+\('`) equals the number of elements plus relationships. Only presentation is lost (position, size, route, label placement, nesting as containment).

#### Scenario: The macro count of the three example specs
- **WHEN** `python3 ../../scripts/archimate-view.py <name>.json --plantuml | grep -cE '^[A-Za-z_]+\('` runs from `plugins/archimate-kit/skills/view/references/examples` for `generator-chain`, `workflow` and `order-process`
- **THEN** the counts are 39, 47 and 30
- **AND** those equal 18 + 21, 23 + 24 and 15 + 15 (elements + relationships according to `--validate`)

#### Scenario: Elements and relationships counted separately
- **WHEN** the lines that start with `Rel_` are counted for `order-process` (`grep -c '^Rel_'`)
- **THEN** there are 15, as many as there are relationships; the other 15 macro lines are elements
- **AND** the counts of `Rel_` lines for `generator-chain` and `workflow` are 21 and 24

### Requirement: Fixed block shape on stdout
The PlantUML block SHALL start with `@startuml` and `!include <archimate/Archimate>`, have a `title` line when the spec has a `title`, put three comment lines starting with `'` before the element macros, put the relationship macros after the element macros, and end with `@enduml`; the output goes to stdout only.

#### Scenario: Head and tail of the order process
- **WHEN** `python3 ../../scripts/archimate-view.py order-process.json --plantuml` runs from `plugins/archimate-kit/skills/view/references/examples`
- **THEN** the first lines are `@startuml`, `!include <archimate/Archimate>`, an empty line and `title Order in a web shop`
- **AND** the last line is `@enduml`
- **AND** lines 6 through 8 start with `'` and so do not count as macro lines

#### Scenario: A spec without a title has no title line
- **WHEN** `--plantuml` runs on a spec without a `title` field
- **THEN** the third line is empty, and the fourth line is a comment line that starts with `' Generated from the diagram spec with --plantuml.`
- **AND** no line in the output starts with `title`

#### Scenario: No file is written
- **WHEN** `python3 archimate-view.py spec.json out.svg --plantuml` runs on a valid spec
- **THEN** the exit code is 0 and the block is on stdout
- **AND** the file `out.svg` does not exist

### Requirement: Element and relationship macros follow the spec
Each element SHALL be output as `<Type>(<alias>, "<label>")`, in document order with the parent before its children, and each relationship as `Rel_<Type>(<from>, <to>, "<label>")`, with the relationship name capitalized; a relationship with no label or an empty label SHALL be output without the third argument. The alias `Other_Grouping` SHALL appear as `Grouping`.

#### Scenario: Elements in document order
- **WHEN** `--plantuml` runs on `order-process.json`
- **THEN** `Application_Component(webshop, "Web shop")` comes right before `Application_Function(manage_baskets, "Manage the baskets")` and `Application_DataObject(order, "Order")`
- **AND** all element macros come before the first relationship macro

#### Scenario: Relationships with and without a label
- **WHEN** `--plantuml` runs on `order-process.json`
- **THEN** the relationship with a label gives `Rel_Triggering(customer, process_order, "places a web order")`
- **AND** the relationship without a label gives `Rel_Realization(req, goal)`, without a third argument

#### Scenario: An empty relationship label is left out
- **WHEN** `--plantuml` runs on a spec with an `association` relationship from `g` to `a-b` with `"label": ""`
- **THEN** the line is `Rel_Association(g, a_b)`

#### Scenario: The alias Other_Grouping
- **WHEN** `--plantuml` runs on a spec with an element `g` of type `Other_Grouping` and label `Group`
- **THEN** the output contains `Grouping(g, "Group")`

### Requirement: Nesting relationships come back as ordinary relationships
A relationship that the SVG draws as nesting SHALL be output in the PlantUML block as an ordinary relationship macro, because PlantUML shows no containment from the spec and every relationship there is a line.

#### Scenario: Nested relationships in the order process
- **WHEN** `--plantuml` runs on `order-process.json`, in which 8 of the 15 relationships are nestings
- **THEN** the output contains `Rel_Composition(cluster, db)` and `Rel_Assignment(webshop, manage_baskets)`
- **AND** there are 15 relationship macros, as many as there are relationships in the spec

### Requirement: Element ids become PlantUML aliases
An element id SHALL be output as a PlantUML alias in which every character that is not a letter, digit or underscore is replaced by an underscore, both in the element macro and in every relationship macro that refers to it. An id that is already a valid alias SHALL keep it; any other id whose alias is already taken SHALL get the first free suffix `_2`, `_3`, ….

#### Scenario: Hyphen, period and space in an id
- **WHEN** `--plantuml` runs on a spec with component `a-b` (label `Service "alpha"`), service `c.d e` inside it (label `["First line", "Second line"]`) and a `realization` relationship from `a-b` to `c.d e`
- **THEN** the output contains `Application_Component(a_b, "Service 'alpha'")` and `Application_Service(c_d_e, "First line\nSecond line")`
- **AND** the relationship line is `Rel_Realization(a_b, c_d_e)`

#### Scenario: Two ids with the same alias
- **WHEN** `--plantuml` runs on a spec with component `a-b` (label `A`) and the services `a_b` (`B`), `a.b` (`C`) and `a_b_2` (`D`), with `serving` relationships from `a-b` to `a_b` and to `a.b`
- **THEN** the output contains `Application_Component(a_b_3, "A")`, `Application_Service(a_b, "B")`, `Application_Service(a_b_4, "C")` and `Application_Service(a_b_2, "D")`
- **AND** the relationship lines are `Rel_Serving(a_b_3, a_b)` and `Rel_Serving(a_b_3, a_b_4)`

### Requirement: Labels and the title become PlantUML strings
A label or title SHALL be output as a PlantUML string in which every double quote is replaced by a single quote, and a label that is a list of lines SHALL be joined into one string with the two characters `\n` between the lines.

#### Scenario: Quotes in a label and the title
- **WHEN** `--plantuml` runs on a spec with title `Title with "quotes"` and a component labeled `Service "alpha"`
- **THEN** the title line is `title Title with 'quotes'`
- **AND** the element line for id `a-b` is `Application_Component(a_b, "Service 'alpha'")`

#### Scenario: A list as a label
- **WHEN** `--plantuml` runs on a spec with a service labeled `["First line", "Second line"]` and a relationship labeled `["line one", "line two"]`
- **THEN** the element label is `"First line\nSecond line"`
- **AND** the relationship label is `"line one\nline two"`

#### Scenario: Quotes in a relationship label
- **WHEN** `--plantuml` runs on a spec with a `flow` relationship from junction `j` to grouping `g` labeled `with "quote"`
- **THEN** the relationship line is `Rel_Flow(j, g, "with 'quote'")`

### Requirement: --plantuml and --legend validate the spec first
`--plantuml` and `--legend` SHALL validate the spec before producing output; for an invalid spec, stdout SHALL stay empty, stderr SHALL show `ERROR` and the exit code SHALL be 2, so that no block or legend line is ever produced from an invalid model.

#### Scenario: PlantUML of a spec with a duplicate id
- **WHEN** `--plantuml` runs on a spec with two elements with id `a`
- **THEN** the exit code is 2 and stdout is empty
- **AND** stderr has an `ERROR` line with `duplicate element id: 'a'`

#### Scenario: PlantUML of a nesting not in the table
- **WHEN** `--plantuml` runs on a spec in which a `Business_Process` is in an `Application_Component` with a `serving` relationship
- **THEN** the exit code is 2 and stdout is empty
- **AND** the message on stderr starts with `ERROR` and contains `nesting/needs-allowed-relation — nesting Application_Component ⊃ Business_Process`

#### Scenario: Legend of a spec with a type suffix in a label
- **WHEN** `--legend` runs on a spec with a label `Payment (Application Component)`
- **THEN** the exit code is 2 and stdout is empty
- **AND** stderr contains `label/no-type-suffix — the label of 'a' ends in a type suffix`

### Requirement: --legend gives one legend line with the types used
`archimate-view.py <spec.json> --legend` SHALL write exactly one line to stdout of the form `> Legend for the stereotype icons (<names>): <references>.` (in Dutch with `"language": "nl"` in the house rules), with the display names of the element types in the spec, in order of first appearance (parent before children) and without duplicates.

#### Scenario: Repeated types appear once
- **WHEN** `--legend` runs on a spec with component `a` containing function `f`, and a second component `b`
- **THEN** stdout starts with `> Legend for the stereotype icons (Application Component, Application Function): `
- **AND** it is one line (`wc -l` gives 1)

#### Scenario: Order of first appearance
- **WHEN** `--legend` runs on a spec with, in document order, component `a` containing function `f`, then `Business_Actor` `r`, then component `b`
- **THEN** stdout starts with `> Legend for the stereotype icons (Application Component, Application Function, Business Actor): `

#### Scenario: Display names and references
- **WHEN** `python3 ../../scripts/archimate-view.py order-process.json --legend` runs from `plugins/archimate-kit/skills/view/references/examples`
- **THEN** stdout starts with `> Legend for the stereotype icons (Goal, Requirement, Business Actor, Business Role, Business Process, Application Component, Application Function, Data Object, Application Service, Technology Node, System Software): `
- **AND** stdout ends with `· [full ArchiMate® 3.2 Specification (The Open Group, account required)](https://pubs.opengroup.org/architecture/archimate32-doc/).`
- **AND** the exit code is 0

### Requirement: One mode per call
`archimate-view.py` SHALL accept exactly one mode per call. Two modes together SHALL give exit 2 with `ERROR       command line:` and the line `<mode> and <mode> cannot be combined: choose one mode per call.` on stderr, with no output on stdout and no file. An option without its mode SHALL also give exit 2: `--png-width=N` and `--no-png` belong to `--chain` and `--view`, `--link` to `--archi`. A value on `--measure` (`--measure=<ids>`) is still the same mode.

#### Scenario: --validate and --measure together
- **WHEN** `python3 archimate-view.py spec.json --validate --measure` runs
- **THEN** the exit code is 2 and stdout is empty
- **AND** stderr has an `ERROR       command line:` line with `--measure and --validate cannot be combined: choose one mode per call.`

#### Scenario: --chain next to another mode writes nothing
- **WHEN** `python3 archimate-view.py generator-chain.json p.svg --plantuml --chain --no-png` runs in an empty directory
- **THEN** the exit code is 2 and the directory stays empty

#### Scenario: --library on its own
- **WHEN** `python3 archimate-view.py --library b.svg` runs
- **THEN** stdout is `b.svg written — 1014x1434, 63 types (1 alias), 11 relationship types`
- **AND** the exit code is 0

#### Scenario: An option outside its mode
- **WHEN** `python3 archimate-view.py spec.json --validate --png-width=900` runs
- **THEN** the exit code is 2 and stderr contains `--png-width belongs to --chain or --view.`

### Requirement: Command-line errors give exit 2
`archimate-view.py` SHALL report every command-line mistake with one line `ERROR       command line: <message>` on stderr and exit 2, with no output on stdout: an unknown `--flag` (with `Did you mean <flag>?` when a similar one exists, or with its 1.0 name when it is a flag of 0.x), an argument with a single `-` other than `-h`, a value without `=`, and a value on a flag that takes none. `--` SHALL end the options: whatever follows is a path, even when it starts with `-`.

#### Scenario: A typo in a flag
- **WHEN** `python3 archimate-view.py spec.json --plat` runs
- **THEN** the exit code is 2, stdout is empty and stderr contains `unknown flag --plat. Did you mean --plantuml?`

#### Scenario: A flag of 0.x
- **WHEN** `python3 archimate-view.py spec.json --plaat` runs
- **THEN** the exit code is 2, stdout is empty, nothing is written, and stderr is `ERROR       command line: unknown flag --plaat (a 0.x flag; the 1.0 flag is --view).`

#### Scenario: An argument with a single hyphen
- **WHEN** `python3 archimate-view.py spec.json -chain` runs
- **THEN** the exit code is 2 and no file `-chain` is written

#### Scenario: A value without an equals sign
- **WHEN** `python3 archimate-view.py spec.json --chain --png-width 900` runs
- **THEN** the exit code is 2 and stderr contains `--png-width takes its value only with `=`: use --png-width=900.`

#### Scenario: A flag that takes no value
- **WHEN** `python3 archimate-view.py spec.json --validate=1` runs
- **THEN** the exit code is 2 and stderr contains `--validate takes no value (--validate=1).`

#### Scenario: A path that starts with a hyphen
- **WHEN** `python3 archimate-view.py spec.json -- -out.svg` runs
- **THEN** the exit code is 0 and the diagram is in `-out.svg`

### Requirement: --help and --version
`-h` and `--help` SHALL print the help on stdout with exit 0: first the line `archimate-view <version>`, then the usage and a one-line explanation per mode, and the options with their mode. `--version` SHALL print only that first line, with exit 0. The version SHALL come from archimate-kit's own `.claude-plugin/plugin.json`; if it is missing next to the skill's copy, the line is `archimate-view (version unknown: no plugin.json next to this copy)`. Both take precedence over any other mode.

#### Scenario: The help names every mode
- **WHEN** `python3 archimate-view.py --help` runs
- **THEN** the first line is `archimate-view <version>`, with the version from `plugin.json`, and the exit code is 0
- **AND** there is a line that starts with `  spec.json [out.svg] --chain`, and the line after it contains `does not open a viewer`
- **AND** the help contains the modes `--check-geometry`, `--check-nesting`, `--drawio`, `--archi` and `--doctor`, and the option `--link`
- **AND** no line is longer than 79 characters

#### Scenario: A copy without plugin.json
- **WHEN** the skill is copied to `.claude/skills/archimate-view/` in a project with its own `.claude-plugin/plugin.json`, and `--version` runs
- **THEN** stdout is `archimate-view (version unknown: no plugin.json next to this copy)`

#### Scenario: --help next to a mode
- **WHEN** `python3 archimate-view.py spec.json --chain --help` runs
- **THEN** stdout is the help and no diagram is written

### Requirement: Output is UTF-8 on every console
Every script SHALL write stdout and stderr as UTF-8, even when the console declares another encoding, so that characters such as `→`, `—` and `ö` never cause a crash.

#### Scenario: An ASCII console
- **WHEN** `python3 archimate-view.py order-process.json --validate` runs with `PYTHONIOENCODING=ascii`
- **THEN** the exit code is 0 and stderr contains `BENT        order → db` as UTF-8 bytes

### Requirement: --house-rules shows the house-rules file in effect
`--house-rules` SHALL print the absolute path of the house-rules file in the working directory or the nearest parent directory (`.archimate-kit/house-rules.md`), or otherwise a line saying there are no house rules, with exit 0.

#### Scenario: --house-rules without an overlay
- **WHEN** `python3 archimate-view.py --house-rules` runs in a directory with no house rules in it or above it
- **THEN** stdout is `no house rules — looked for .archimate-kit/house-rules.md from <directory> upward` and the exit code is 0

#### Scenario: --house-rules with an overlay
- **WHEN** `.archimate-kit/house-rules.md` is in a parent directory and `--house-rules` runs
- **THEN** stdout is the absolute path of that file

#### Scenario: --house-rules with the old path
- **WHEN** only `.archimate-svg/huisregels.md` is in a parent directory
- **THEN** stdout starts with `no house rules — ` and the exit code is 0
- **AND** stderr is one `WARNING` that names `--migrate`

### Requirement: The number of paths per mode is limited
Each mode SHALL accept a fixed number of positional paths; too many or, where the mode needs them, too few SHALL give exit 2 with `ERROR       command line:` and `too many arguments. Usage: …` or `too few arguments. Usage: …`, without writing a file. The limits:

| Mode | Paths |
|---|---|
| `--doctor` | none (`--doctor takes no arguments`) |
| `--types`, `--house-rules`, `--library`, `--estimate`, `--start` | at most 1 |
| render, `--chain`, `--view`, `--embed`, `--nest`, `--pin-layout`, `--validate`, `--measure`, `--legend`, `--plantuml` | at most 2 |
| `--check-geometry`, `--check-nesting` | at least 1 |
| `--drawio`, `--archi` | exactly 2 |

#### Scenario: One path too many
- **WHEN** `python3 archimate-view.py spec.json out.svg extra.svg` runs in an empty directory
- **THEN** the exit code is 2, stderr contains `too many arguments. Usage: archimate-view.py spec.json [out.svg]` and the directory stays empty

#### Scenario: A check without a spec
- **WHEN** `python3 archimate-view.py --check-geometry` runs
- **THEN** the exit code is 2 and stderr contains `too few arguments`

#### Scenario: Two specs in one check
- **WHEN** `python3 archimate-view.py a.json b.json --check-nesting` runs
- **THEN** it checks both specs, as the old nesting check did

### Requirement: A value flag appears at most once in a call
A flag with a value (`--measure=…`, `--png-width=…`) SHALL appear at most once in a call. Twice SHALL give exit 2 with `ERROR       command line:` and `<flag> is given twice: give one value.`, with no output on stdout.

#### Scenario: --measure twice
- **WHEN** `python3 archimate-view.py spec.json --measure=a --measure=b` runs
- **THEN** the exit code is 2 and stderr contains `--measure is given twice: give one value.`

### Requirement: A junction without a label gets an empty PlantUML string
`--plantuml` SHALL write an element without a `label` (in practice, a junction) as a macro with an empty string, so that the macro always has two arguments.

#### Scenario: Junction without a label
- **WHEN** a spec has a Junction_And `j` without a `label` and `python3 archimate-view.py spec.json --plantuml` runs
- **THEN** the exit code is 0 and the block contains `Junction_And(j, "")`

### Requirement: archimate-view.py is the only entry point
`archimate-view.py` SHALL be the skill's only Python entry point, next to `doctor.sh`. The geometry check, the nesting check, the draw.io and Archi exports and the environment check SHALL be modes of it: `--check-geometry`, `--check-nesting`, `--drawio`, `--archi` (with the option `--link`) and `--doctor`. No script SHALL answer to a name of 0.x.

#### Scenario: The scripts folder
- **WHEN** the files directly in `scripts/` of the skill are listed
- **THEN** they are `archimate-view.py` and `doctor.sh`, next to the package folder `archimate_kit/`

#### Scenario: A mode instead of a script
- **WHEN** `python3 archimate-view.py generator-chain.json --check-geometry` runs
- **THEN** the exit code is 0 and stdout starts with `generator-chain.json: 10 segments · 0 crossings`
