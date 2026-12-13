# skill-procedure Specification

## Purpose
Describes the agent behavior that `SKILL.md` and `references/procedure.md` prescribe: finding the skill folder and the house rules, resolving the arguments, deciding whether to leave the default SVG route, stopping at a review gate before anything goes into the target document, running the check chain as a loop, and wrapping up honestly. The scenarios are meant for review; they cannot run as CLI tests.

## Requirements

### Requirement: The skill folder is found in a fixed order
Before the agent calls a script, it SHALL set `SKILLDIR` to the path the host passes when it loads the skill (in Claude Code, the line `Base directory for this skill: <path>`). If the host passes no path, the agent SHALL take the first folder with a `SKILL.md`, in the fixed order of the scenario "Search loop without a base directory".

#### Scenario: Host passes the base directory
- **WHEN** the skill text starts with `Base directory for this skill: <path>` and `<path>/SKILL.md` exists
- **THEN** `SKILLDIR` is that path
- **AND** the agent does not run the search loop, not even when `$CLAUDE_PLUGIN_ROOT` points to another copy of the skill

#### Scenario: Search loop without a base directory
- **WHEN** the host passes no path
- **THEN** `SKILLDIR` is the first folder with a `SKILL.md`, in this order: `$CLAUDE_PLUGIN_ROOT/skills/view`, `~/.copilot/skills/archimate-view`, `~/.agents/skills/archimate-view`, `~/.claude/skills/archimate-view`, `.github/skills/archimate-view`, `.claude/skills/archimate-view` and `.agents/skills/archimate-view`

#### Scenario: Plugin installation
- **WHEN** the host passes no path, `$CLAUDE_PLUGIN_ROOT` is set and `$CLAUDE_PLUGIN_ROOT/skills/view/SKILL.md` exists
- **THEN** `SKILLDIR` is that folder, even if another copy of the skill exists elsewhere

#### Scenario: Several personal installations
- **WHEN** the host passes no path, `SKILL.md` exists both under `~/.copilot/skills/archimate-view` and under `~/.claude/skills/archimate-view`, and `$CLAUDE_PLUGIN_ROOT` is not set
- **THEN** `SKILLDIR` is the copy under `~/.copilot/skills/archimate-view`

#### Scenario: Repo installation in the project
- **WHEN** the host passes no path and only `.github/skills/archimate-view/SKILL.md` exists, as `install.sh <path>` places it
- **THEN** `SKILLDIR` is `.github/skills/archimate-view`, and the agent calls the scripts with the absolute path of that folder

### Requirement: When in doubt, the environment check comes first
The agent SHALL read the result of the environment check in the `ENVIRONMENT` block of `--start` and SHALL NOT run `archimate-view.py --doctor` separately. The check reports one of three outcomes: fully usable (exit 0), usable with the visual check left to the user (exit 1), or the generator does not run here (exit 2). The agent SHALL run each script of the skill as a single plain command, with no `;`, `&&`, `|` or `echo $?` after it.

#### Scenario: Exit 1
- **WHEN** the `ENVIRONMENT` line of `--start` names exit 1
- **THEN** the agent continues with the procedure, and the visual check (step 5) is left to the user unless another route on the ladder for step 5 works

#### Scenario: Exit 2
- **WHEN** the `ENVIRONMENT` line of `--start` names exit 2
- **THEN** the agent delivers no generated diagram here and reports that the generator does not run in this environment

#### Scenario: A single plain command
- **WHEN** the agent starts the procedure
- **THEN** its first script call is exactly `python3 SKILLDIR/scripts/archimate-view.py --start <source>`, with `SKILLDIR` written out in full and with no `; echo exit=$?` or pipe
- **AND** it does not run `archimate-view.py --doctor` separately

### Requirement: House rules take precedence over the defaults
If `.archimate-kit/house-rules.md` exists in the working directory or a parent directory, the agent SHALL read the whole file and let it override the defaults in `references/`, including the route check's selection rule and the embed format. It SHALL take the file from the `HOUSE RULES` block of `--start`, which walks up from the working directory and shows the path with the full content, and SHALL NOT search with `find`, `ls` or `Glob` itself.

#### Scenario: House rules in a parent directory
- **WHEN** the agent works in `docs/architecture/` and `.archimate-kit/house-rules.md` is in the project root
- **THEN** the agent takes the full content from the `HOUSE RULES` block of `--start` before it runs the procedure, without a separate `Read`

#### Scenario: Custom embed format
- **WHEN** the house rules file prescribes its own embed format
- **THEN** the agent follows that format instead of the table in `procedure.md` §8

#### Scenario: Block with nesting rules
- **WHEN** the house rules file contains a `json notation-rules` code block
- **THEN** the agent treats it as project rows that `archimate-view.py` checks along with the rest, and takes no separate action for them

#### Scenario: Searching without walking the file system
- **WHEN** the agent starts in a working directory without house rules
- **THEN** it runs `python3 SKILLDIR/scripts/archimate-view.py --start <source>` as a single plain command and reads `HOUSE RULES none`
- **AND** it runs no `find`, no `ls` and no `Glob` to look for the file

### Requirement: Without house rules, the agent says there is no overlay
If there is no house rules file, the agent SHALL follow the defaults in `references/procedure.md` §8 and briefly say that it works without an overlay, so the user knows the embed format is a choice, not a law.

#### Scenario: No house rules file
- **WHEN** no `.archimate-kit/house-rules.md` exists in the working directory or any parent directory
- **THEN** the first progress message has a short sentence saying that the skill works without an overlay
- **AND** the agent uses the embed format from the default table

### Requirement: The target document is asked for, not guessed
If the target document is not named, the agent SHALL ask for it and SHALL NOT pick a default, because writing to the wrong file is destructive. Creating a new target document is not a fallback either, because a view lands in something that already exists.

#### Scenario: No target document named
- **WHEN** the user asks "make an ArchiMate diagram of this" without naming a file, path or link
- **THEN** the agent asks where the view should land
- **AND** it writes or creates nothing yet

#### Scenario: Location deliberately set in advance
- **WHEN** the project has named the location of the document in advance, for example as a documentation folder
- **THEN** the agent may create a target document there

### Requirement: The source is inferred and the default reported
The agent SHALL infer the source from what the user points to (`File#Heading` is that section, an existing diagram block is that block, another file is that file). If nothing is named, the source is the target document itself and the agent SHALL report that default; if the target document is missing too, the source is the conversation.

#### Scenario: Section as the source
- **WHEN** the user names `architecture.md#Integrations` as the source
- **THEN** the source is only that section

#### Scenario: No source named
- **WHEN** the user names only a target document
- **THEN** the source is the target document itself
- **AND** the agent reports that it uses this default

### Requirement: One echo line, then carry on
After resolving the three arguments, the agent SHALL give one factual echo line, as text in its reply and not as an `echo` command, in the form `target = … · source = … · review gate = after the diagram`, and SHALL carry on at once without asking for confirmation, because by default the review gate comes after the diagram and before the target document, and is reported, not asked.

#### Scenario: All arguments resolved
- **WHEN** the user asks for a diagram of `architecture.md` and does not say where the review gate goes
- **THEN** the reply contains `target = architecture.md · source = architecture.md · review gate = after the diagram`
- **AND** the agent carries on without asking whether those three arguments are right
- **AND** it runs no `echo` for this

### Requirement: Model before the diagram only on explicit request
If the user explicitly asks to see the model before the diagram ("model first"), the agent SHALL show the model as two tables plus the open questions, and wait for confirmation before it writes the spec. Without that request, it SHALL NOT show tables of elements and relationships and SHALL NOT stop before the diagram, not even with the model as text.

#### Scenario: Translating an existing block
- **WHEN** the user does not say where the review gate goes and an existing diagram block is translated one to one
- **THEN** the agent carries on without stopping, up to and including the diagram
- **AND** it asks for confirmation once the diagram is ready, before it touches the target document

#### Scenario: The model turns out to be new
- **WHEN** the user asks for "model first"
- **THEN** the agent shows a table of elements (id · type · label), a table of relationships (from → to · type · line or nesting) and the open questions, without JSON
- **AND** it writes the spec only after confirmation

#### Scenario: No stop before the diagram
- **WHEN** the request reads "make a view of source.md and embed it in target.md", without "model first"
- **THEN** the agent's first turn ends with a diagram (a `--view` call), not with a model as text

### Requirement: A route switch yields a PlantUML block instead of a refusal
If the agent leaves the SVG route, it SHALL still deliver a usable diagram and say why and what difference it makes: with no spec yet, an Archimate-PlantUML block with the same macro names and modeling rules; with an existing spec, `archimate-view.py spec.json --plantuml`. The SVG route reads measurably better but costs more agent work: well over a minute per diagram.

#### Scenario: No spec yet
- **WHEN** the agent leaves the SVG route and no spec exists yet
- **THEN** it writes out the Archimate-PlantUML block directly, without a `(Type)` suffix in labels (`label/no-type-suffix`)
- **AND** it names the reason and the difference in cost

#### Scenario: A spec already exists
- **WHEN** the agent leaves the SVG route and a spec already exists
- **THEN** it runs `python3 <S>/archimate-view.py spec.json --plantuml` and delivers that output
- **AND** that is a valid end state, not a failure

### Requirement: The kind of view is chosen before the model
Before it drafts the model, the agent SHALL choose which kind of view it makes (solution diagram, information model per layer, deployment overview, meta diagram or topic diagram), and SHALL NOT force an overview that shows what something is like, such as a decision tree, a quadrant or a status overview, into ArchiMate vocabulary.

#### Scenario: Deployment question
- **WHEN** the user asks "where does this run"
- **THEN** the agent picks the deployment overview, with hosting decisions from node to artifact

#### Scenario: Not an ArchiMate view
- **WHEN** the requested diagram is a decision tree or a matrix of open issues
- **THEN** the agent says it is not an ArchiMate view and proposes a plain drawing or a table

### Requirement: Diagrams are split by kind, not by size
If a subject is too large for one diagram, the agent SHALL split it by kind instead of by size, and the diagrams SHALL NOT redraw each other's internals: if diagram 1 shows a component from the inside, that component is one box on diagram 2.

#### Scenario: Large solution
- **WHEN** a solution must show both its components and its hosting
- **THEN** the agent makes a solution diagram and a deployment overview instead of two half diagrams of the same kind
- **AND** a component that the first diagram shows from the inside is one box on the second

### Requirement: The spec starts without layout fields and goes straight into the chain
The agent SHALL write the spec with four fixed keys at the top (`_provenance`, `_layout`, `title`, `desc`), then `elements` **flat**, with only `id`, `type` and `label` and no `children`, and `relations`, with no `pos`, `size`, `route` or `anchor`, one element or relationship per line, and SHALL then run `archimate-view.py spec.json --view` at once. That call nests by the nesting table (line `NEST`) and validates first, so a wrong type or nesting direction shows before the layout.

#### Scenario: First version of the spec
- **WHEN** the agent writes the model into a spec
- **THEN** the spec has no layout field at all and no `children`
- **AND** each element and each relationship is on one line
- **AND** the agent runs `python3 <S>/archimate-view.py spec.json --view` at once, before it sets any `pos`, without first running `--validate` or `--nest`

#### Scenario: A flat model gets nested
- **WHEN** the spec has an `Application_Component` `k`, an `Application_Function` `f` and an `assignment` relationship from `k` to `f`, without `children`
- **THEN** `--view` reports `f in k` in the `NEST` line, and the diagram draws `f` inside `k` with no line between them

### Requirement: Spec and diagram sit next to the target document
The agent SHALL put the spec and the diagram, with the same base name, next to the target document (`<basename>.json` and `<basename>.svg`), and SHALL record the render command in `_provenance` with the word `SKILLDIR` literally (`python3 SKILLDIR/scripts/archimate-view.py <basename>.json <basename>.svg`), without working out a path. The agent SHALL NOT edit the source in place, not even when the source is itself a spec: it always writes its own `<basename>.json`.

#### Scenario: Target document in a subfolder
- **WHEN** the target document is `docs/architecture.md`
- **THEN** the artifacts are `docs/architecture.json` and `docs/architecture.svg`
- **AND** `_provenance` is `python3 SKILLDIR/scripts/archimate-view.py architecture.json architecture.svg`, and that command works from `docs/` once `SKILLDIR` is replaced by the skill folder

#### Scenario: The source is already a spec
- **WHEN** the source `source.json` is a valid spec and the target document is `target.md`
- **THEN** the agent writes `target.json` (starting from the content of `source.json`) and `target.svg`
- **AND** `source.json` is unchanged after the run

### Requirement: Always spec.json as the first positional argument
The agent SHALL call every script with the spec as the first positional argument and SHALL check the reported element count against its own spec, because when the first non-flag argument does not end in `.json`, `archimate-view.py` validates the built-in demo spec and reports `spec is valid:` about it.

#### Scenario: Forgotten spec argument
- **WHEN** `python3 <S>/archimate-view.py --validate` runs without a spec
- **THEN** the script reports `spec is valid:` about a spec the agent never wrote (the demo counts 5 elements)
- **AND** the agent sees that the count does not match its own model and runs the command again with its `spec.json`

### Requirement: The review gate shows the diagram and the open questions
At the review gate, the agent SHALL briefly show the diagram (a link to the SVG, plus what it saw on the PNG if it looked at it after a red round) with the list of open modeling questions, one line per question, or a note that there are none, and then ask for confirmation, with no further explanation of the model. It SHALL put doubts, such as a relationship type or a nesting that depends on the type pair, in that list and SHALL NOT smooth them over.

#### Scenario: Model ready
- **WHEN** the chain is green on the first run on the bare spec
- **THEN** the message to the user has a link to the SVG and a list of open questions, and no tables of elements and relationships and no JSON
- **AND** doubts, such as a relationship type or a nesting that depends on the type pair, are explicitly in that list and not smoothed over

### Requirement: No write to the target document without confirmation
The agent SHALL stop at the review gate and, as long as the user has not confirmed the model and the diagram, SHALL write nothing to the target document. This SHALL also hold after the fast path (a diagram that is green on the first run) and when the request itself already asked to embed: a request is not a confirmation of a diagram that did not exist yet.

#### Scenario: Waiting for confirmation
- **WHEN** the agent has shown the diagram and the open questions
- **THEN** it waits for the user's answer, and it has made no changes to the target document yet

#### Scenario: Confirmation received
- **WHEN** the user confirms the model and the diagram, with any corrections
- **THEN** the agent applies the corrections to the spec, runs the chain again, and only then embeds the diagram

#### Scenario: Fast path with a request that already asks to embed
- **WHEN** the request reads "make a view of source.md and embed it in target.md" and the first `--view` is green on the first run
- **THEN** the agent does not run `--embed` in the same turn, but stops at the review gate with the diagram and the open questions

### Requirement: The SVG is never edited by hand
The agent SHALL never edit the SVG by hand: the spec is the source, the SVG is derived, and every correction goes through the JSON and a new run.

#### Scenario: A label is slightly off
- **WHEN** an element or a label in the generated SVG is in the wrong place
- **THEN** the agent changes the spec and renders the SVG again
- **AND** it does not change the `.svg` file itself

### Requirement: The check chain is complete, in order, and a loop
After the last change to the spec, the agent SHALL run the check chain as one call, `python3 <S>/archimate-view.py spec.json --chain`, which runs six steps in a fixed order (validate, render, geometry check, nesting check, rasterize the diagram, legend line when green). Validation also collects the soft warnings, and after the nesting check the chain also runs the diagram checks `OFF CANVAS`, `ON TITLE` and `PORTRAIT`. The agent SHALL read the whole report and start over after every correction.

#### Scenario: One call per round
- **WHEN** the agent has changed a `pos`
- **THEN** it runs `python3 <S>/archimate-view.py spec.json --chain` once, not the six steps separately
- **AND** it reads the whole report, soft warnings included

#### Scenario: A green --validate proves nothing
- **WHEN** `--validate` ends with exit 0 and stderr has `BENT        a → b (2 legs). Align the two elements (notation.md §5.1) or keep the bend on purpose.`, or `--chain` ends with exit 0 on `RESULT      exit 0 — green, but 1 soft warning: mention it at the review gate` with a line `BENT           a → b (2 legs): …` under `SPEC`
- **THEN** the agent reads that message and does not treat exit 0 as proof that the spec is fine
- **AND** it removes the bend or names it in `_layout`

#### Scenario: Correction and a new round
- **WHEN** the agent changes a `pos` after a finding
- **THEN** it starts the chain again with `--chain`
- **AND** the chain is done only when a `--chain` call after the last change ends with exit 0

#### Scenario: An early look after step 2
- **WHEN** the first `--chain` call ends with findings
- **THEN** the PNG already exists, because the chain rasterizes on exit 1 too, and the agent looks at it before it corrects, so that an error visible only on the diagram goes into the same edit
- **AND** that look does not replace the formal step 5, which rests on the look in the last green round

#### Scenario: An error in the spec leaves no diagram
- **WHEN** `--chain` ends with exit 2 and stderr has an `ERROR` line
- **THEN** the agent corrects the spec or the command and runs `--chain` again
- **AND** it does not take the PNG at the old path as the result of this round, because that PNG comes from an earlier round

#### Scenario: How the scripts fail
- **WHEN** a spec error, a geometry finding and an open nesting each occur in their own step
- **THEN** `archimate-view.py spec.json --validate` gives exit 2, `archimate-view.py spec.json --check-geometry` gives exit 1 and `archimate-view.py spec.json --check-nesting` gives exit 1
- **AND** `archimate-view.py spec.json --chain` gives exit 2, exit 1 and exit 1 in those three cases respectively

### Requirement: Stop and report what is stuck when rounds stop helping
The agent SHALL keep doing layout rounds while the number of findings drops, and SHALL stop and report what is stuck after two rounds in a row without a drop, or after eight rounds. The only ways out are folding and a deliberately accepted bend (expect one per diagram), both named in `_layout`. Other findings, `CLOSE PARALLEL` included, SHALL NOT count as accepted. Only `BENT`, `WIDE LABEL`, `PORTRAIT` and the policy warnings of the house rules are soft warnings.

#### Scenario: Third round not yet green
- **WHEN** findings remain after the third round and that round had fewer than the round before
- **THEN** the agent goes on with another round

#### Scenario: No more drop
- **WHEN** two rounds in a row show no drop in the number of findings, or the eighth round still has findings
- **THEN** the agent stops and reports what is stuck
- **AND** the first line of the wrap-up says that the chain is incomplete, with the number of open findings
- **AND** those findings are not recorded as deliberately accepted in `_layout` or in the `Intentional:` line

#### Scenario: Close parallel lines are not a soft warning
- **WHEN** the report shows `CLOSE PARALLEL` findings
- **THEN** the agent resolves them like any other `GEOMETRY` finding, and does not call them soft or deliberately accepted

#### Scenario: Deliberately accepted bend
- **WHEN** an arrow has to leave a vertical stack sideways
- **THEN** the agent accepts that bend, names it in `_layout`, and does not let it pass in silence

#### Scenario: A policy warning is soft
- **WHEN** the house rules put `deviation` under `warn` and the spec nests `c` in `s` through a project row, a deviation
- **THEN** stderr of `--chain` has `WARNING     nesting s → c (assignment) is a deviation (policy: warn)` and the last line is `RESULT      exit 0 — green, but 1 soft warning: mention it at the review gate`
- **AND** the agent names that warning at the review gate instead of editing the spec

### Requirement: The layout rationale is kept up to date every round
The agent SHALL update `_layout` during every round rather than afterward, including what it tried and rejected, because the hidden layout comment is fed from that key.

#### Scenario: A rejected approach
- **WHEN** in a round the agent tries a rearrangement and then reverts it
- **THEN** after that round `_layout` says that the rearrangement was tried and why it was rejected

### Requirement: Step 5 ends in exactly one of three outcomes
The agent SHALL close step 5 with exactly one outcome: `fast path` if the first `--view` was green on the first run (the user sees the diagram at the review gate, and the short wrap-up has no `Step 5:` line), `viewed via <route>` with what it saw after a red round, or `NOT DONE` with the reason. With `NOT DONE` the chain is incomplete, the first line of the reply says so, and the agent asks the user to look at the diagram. A todo list that contains the step does not count as proof that it was done.

#### Scenario: Green on the first run
- **WHEN** the first `--view` ends on `RESULT      exit 0 — green`
- **THEN** the agent has read no PNG and the wrap-up has no `Step 5:` line

#### Scenario: Diagram viewed
- **WHEN** after a red round the agent has viewed the diagram through a rasterizer or a viewer
- **THEN** the wrap-up has `Step 5: viewed via <route>` with what it saw, such as the portrait limit, the text size and whether labels stay inside their box

#### Scenario: Nothing works
- **WHEN** after a red round no route for step 5 works
- **THEN** the reply starts with the message `NOT DONE` and the reason, not tucked away in a footnote
- **AND** the agent asks the user to look at the diagram themselves

### Requirement: Step 5 goes down a ladder until something works
For step 5, the agent SHALL go down this ladder until a route works: the PNG that `--chain` itself makes (the chain tries `rsvg-convert`, Inkscape, ImageMagick with librsvg, headless Chromium or Chrome, and `cairosvg`), and last, opening the SVG in a viewer and looking at it, because a missing rasterizer on `PATH` rarely means that the diagram cannot be viewed.

#### Scenario: The chain made a PNG
- **WHEN** the `PNG` line of the report names a path
- **THEN** the agent views that file by reading it with its file reader (in Claude Code, `Read`), not with `open` or another shell command
- **AND** it reports `viewed via chain PNG (<rasterizer from the PNG line>)` with what it saw

#### Scenario: No rasterizer, but a browser
- **WHEN** the `PNG` line starts with `PNG         NONE` but the agent can open a browser tab or an IDE preview
- **THEN** it opens the SVG there and looks at it
- **AND** it reports `viewed via` that viewer, because that route is just as valid

#### Scenario: Only qlmanage on macOS
- **WHEN** `qlmanage` is the only rasterizer and the chain therefore reports `PNG         NONE`
- **THEN** the agent does not use `qlmanage` itself, because it crops the diagram, but opens the SVG in a viewer

### Requirement: Never "the rest is green" as a reason for a missing step 5
The agent SHALL NOT argue that step 5 may be skipped because the other checks are clean: the scripts measure geometry, while step 5 sees whether the diagram is right, readable and says what it should.

#### Scenario: All scripts green, step 5 not done
- **WHEN** the scripts of steps 1 through 4 are clean and step 5 was not done
- **THEN** the agent does not excuse the missing step 5 by saying that all other checks are clean
- **AND** it reports `NOT DONE` and an incomplete chain

### Requirement: The wrap-up is a fixed block of five lines
After the fast path, the wrap-up SHALL be two lines, `Files:` and `Duration:`. After a red round, the agent SHALL write the wrap-up as a block with the lines `Files:`, `Metrics:`, `Step 5:`, `Intentional:` and `Duration:`, each with real values, because an empty or skipped line means an unfinished run.

#### Scenario: Finished run
- **WHEN** the agent wraps up a view after a red round
- **THEN** there is `Files:       <spec> · <svg> · <target document>`
- **AND** there is `Metrics:     <w>x<h> · N/M straight lines · K crossings · L lines through boxes · O overlapping box pairs · R route overrides · nesting: …`
- **AND** there is `Step 5:      viewed via <route>  →  <what you saw>` or `NOT DONE  →  <why>  (chain incomplete)`
- **AND** there is `Intentional: <accepted bend / open nesting>, accounted for in _layout`
- **AND** there is `Duration:    embedded after <n> s · expected ~<m> s`, taken from the first line of `--embed`, or `not measured` without a start clock

#### Scenario: Wrap-up after the fast path
- **WHEN** the first `--view` was green and the agent embedded the diagram
- **THEN** the wrap-up consists of `Files:     <spec> · <svg> · <target document>` and `Duration:  embedded after <n> s · expected ~<m> s`, without `Metrics:`, `Step 5:` or `Intentional:`

### Requirement: The diagram is embedded in six parts
The agent SHALL embed the diagram in a Markdown or Obsidian document with `python3 <S>/archimate-view.py spec.json target.md --embed`, and by hand in any other target environment, always with the parts in a fixed order: an opening sentence (`_intro`, else `desc`), the diagram itself as an embedded file, the hidden layout comment from `_layout` closed by the metrics line, the legend line from `--legend`, the provenance line (which spec made the diagram, and that the SVG is not edited by hand) and, only if the user or the house rules ask for them, the key points. The agent SHALL explain the model on request, not unasked in the document.

#### Scenario: Markdown as the target environment
- **WHEN** the target document is a generic Markdown file
- **THEN** the diagram appears as `![title](name.svg)` and the layout comment as `<!-- layout: … -->`
- **AND** the parts follow in the order given

#### Scenario: Azure DevOps wiki
- **WHEN** the target document is an Azure DevOps wiki page
- **THEN** the diagram appears as `![title](/.attachments/name.svg)` and the layout comment as `<!-- layout: … -->`

#### Scenario: Obsidian
- **WHEN** the target document is an Obsidian note
- **THEN** the diagram uses the Obsidian embed syntax as an embedded file, not an inline image, so that it stays zoomable and pannable

#### Scenario: Embedding after confirmation
- **WHEN** the user confirms the model and the diagram and the target document is a Markdown file
- **THEN** the agent runs `python3 <S>/archimate-view.py spec.json target.md --embed` and does not write the block by hand

### Requirement: Layout remarks stay out of the visible notes
The agent SHALL keep the visible key points strictly about modeling meaning and put every remark about layout in the hidden layout comment, because "why is this element here" is maintenance information, while "what does this element mean" is content for the reader.

#### Scenario: Notes below the diagram
- **WHEN** the agent writes the key points
- **THEN** the key points have no sentence about placement, color or line routing
- **AND** such a sentence does go into the hidden layout comment

### Requirement: An existing diagram block stays on the first touch
The agent SHALL leave an existing diagram block in another notation in place on the first touch, so that both forms are present, and SHALL drop the old block only on a second touch that changes the content; it never removes an existing block on the first touch.

#### Scenario: Document with a PlantUML block
- **WHEN** the target document already has a PlantUML block and the agent adds an SVG diagram to it for the first time
- **THEN** the old block and the new diagram are both in the document

### Requirement: A type pair outside the table is put to the user
If the agent runs into a type pair that is not in the nesting table, it SHALL put it to the user as a change to the house rules, not as a diagram issue. If the pair holds across projects, the row goes into `archimate_kit/data/notation-rules.json` and the table in `references/notation-rules.md` is regenerated (`tools/gen_rules_md.py`); if it holds only here, it becomes a project row in the `notation-rules` block of `.archimate-kit/house-rules.md`.

#### Scenario: Pair holds across projects
- **WHEN** the type pair is part of the language, not a local convention
- **THEN** the agent proposes adding the row to `data/notation-rules.json` (and the generated table in `notation-rules.md`), and never deviates on its own

#### Scenario: Pair holds only in this project
- **WHEN** the type pair is a local convention
- **THEN** the agent proposes adding a project row to `.archimate-kit/house-rules.md`, without changing the skill itself

### Requirement: The Archi export is offered only on request
The agent SHALL NOT offer the Archi-native export (`archimate-view.py --archi`) unasked, and SHALL run it only when the user wants the model editable, verifiable or shareable, because the export is not part of the check chain. It SHALL show a generated viewer link as a hyperlink with meaningful text, never as a bare URL.

#### Scenario: Ordinary run
- **WHEN** the user asks only for an SVG view
- **THEN** the agent does not mention the Archi export

#### Scenario: User asks for a shareable link
- **WHEN** the user asks "make this shareable" or "generate an archi-online link"
- **THEN** the agent runs `python3 <S>/archimate-view.py spec.json out.archimate --archi --link`
- **AND** it shows the link as a hyperlink with the file name as its text

### Requirement: The diagram is viewed after a red round, not when the first round is green
If the first `--view` is green on the first run, the agent SHALL NOT read the PNG and SHALL stop at the review gate right away (fast path). If a round ends with findings, it SHALL view the PNG of that first red round before it corrects, and the PNG of the last green round before it wraps up. In the rounds in between, it looks only when a finding is unclear from the text, such as a `LABEL ON BOX` or `ON TITLE`.

#### Scenario: The first round is green
- **WHEN** the first `--view` ends with exit 0
- **THEN** the agent reads no PNG and no SVG, and stops at the review gate

#### Scenario: The first round has findings
- **WHEN** the first `--view` ends with exit 1
- **THEN** the agent views the PNG at the path from the `PNG` line before it corrects
- **AND** it handles what it sees on the diagram in the same edit as the findings from the report

#### Scenario: An in-between round with clear findings
- **WHEN** a later round ends with exit 1 and every finding carries a remedy in pixels that the agent can apply without the diagram
- **THEN** the agent corrects without viewing the PNG

#### Scenario: A finding that is unclear from the text
- **WHEN** a finding in an in-between round is unclear, such as a `LABEL ON BOX` whose position the agent cannot picture
- **THEN** it views the PNG before it corrects

#### Scenario: The last green round
- **WHEN** a `--view` after a red round ends with exit 0 and the soft warnings are resolved or named in `_layout`
- **THEN** the agent views the PNG of that round before it wraps up
- **AND** that is the look on which `Step 5: viewed via <route>` rests

### Requirement: The reading plan starts with the procedure and the kinds of view
On the SVG route, the agent SHALL read `references/procedure.md` and `references/view-types.md` in full at the start of the procedure, in the same turn as `--start`, and SHALL NOT yet read `references/notation-rules.md`, `references/procedure-red.md`, `references/notation.md` or the folder `references/background/`. It SHALL read `notation-rules.md` only when `--view` reports an `OPEN` case or a validation error about nesting, and `procedure-red.md` only after a red round.

#### Scenario: Start of the procedure
- **WHEN** the agent takes the SVG route and begins step 1 of the procedure
- **THEN** it has read `procedure.md` and `view-types.md` before it drafts the model
- **AND** at that point it has not read `notation-rules.md`, `procedure-red.md`, `notation.md`, any file under `background/` or `notation-library.svg`

#### Scenario: Leaving the route for a PlantUML block
- **WHEN** the user or the house rules ask for text and there is no spec yet
- **THEN** the agent reads `notation-rules.md` for the block without a `(Type)` suffix
- **AND** it does not need to read `procedure.md` and `notation.md`

#### Scenario: An open nesting case
- **WHEN** `--view` ends with exit 1 and there is an `OPEN` line under `NESTING`
- **THEN** the agent reads `notation-rules.md` before it fixes the model

### Requirement: notation.md is read once the agent lays out the diagram itself
The agent SHALL read `references/notation.md` once it starts laying out the diagram itself after `--pin-layout` (§6 of the procedure), before the first `pos`, and SHALL NOT read it earlier. A diagram that the generator lays out green on the first run does not need it: the spec format is in `procedure.md` §5.

#### Scenario: Default review gate
- **WHEN** the first `--view` ends with exit 0
- **THEN** the agent has not read `notation.md`

#### Scenario: Review gate after the diagram
- **WHEN** the user asked for "model first" and confirmed the model
- **THEN** the agent writes the spec without reading `notation.md`, and reads it only when it lays out the diagram itself after `--pin-layout`

#### Scenario: Laying out the diagram itself
- **WHEN** the first `--view` ends with exit 1 with only `GEOMETRY` findings
- **THEN** the agent runs `--pin-layout` and reads `notation.md` before it sets the first `pos`

### Requirement: Background files are read only when something points to them
The agent SHALL read a file under `references/background/` only when an error message, a row of the symptom→remedy table, the reading plan or a user question points to it, and then only the section it points to. A reference to a core file, such as `notation.md §5.1, principle 4`, SHALL be looked up there and not in the background.

#### Scenario: An error message points to the core
- **WHEN** a script reports `(notation.md §5.1, principle 4)`
- **THEN** the agent reads that principle in `notation.md`
- **AND** it opens no file under `background/`

#### Scenario: A symptom points to the background
- **WHEN** the diagram shows a symptom whose row in the symptom→remedy table points to a section of `background/notation.md`
- **THEN** the agent reads only that section

#### Scenario: User asks for a shareable link
- **WHEN** the user asks "generate an archi-online link"
- **THEN** the agent reads `background/archi-export.md` before it runs `archimate-view.py --archi`

#### Scenario: Nothing points to the background
- **WHEN** a run goes by without an error message, symptom or question that points to the background
- **THEN** the agent reads no file under `background/`

### Requirement: A macro name comes from --types, not from the library diagram
When the agent needs the macro name of an element type, it SHALL take it from the `TYPES` block of `--start` (the same output as `--types`) and SHALL NOT read `references/notation-library.svg` as a list of types.

#### Scenario: Looking up a macro name
- **WHEN** the agent looks for the macro name of a capability element
- **THEN** it takes the name from the `TYPES` block of `--start`, without a separate call
- **AND** it does not read `notation-library.svg`

### Requirement: One --view per round and an expected duration up front
After writing the spec (with `title` and a one-sentence `desc`), the agent SHALL run one `python3 <S>/archimate-view.py spec.json --view` per round instead of separate `--nest`, `--chain` and `--legend` calls, SHALL include the expected duration from the `START` line of `--start` in its echo line, and SHALL mention at the review gate the elapsed time from the progress line of the last `--view`.

#### Scenario: The echo line
- **WHEN** the agent has resolved the three arguments
- **THEN** it has run `python3 <S>/archimate-view.py --start <source>` and its echo line ends with `· expected: ~<n> s to the diagram`

#### Scenario: One call per round
- **WHEN** the agent has written the spec
- **THEN** it runs `python3 <S>/archimate-view.py spec.json --view`, without a separate `--nest`, `--chain` or `--legend`

#### Scenario: The elapsed time at the review gate
- **WHEN** the last `--view` is green and its progress line has `· <n> s elapsed`
- **THEN** the agent says, with the diagram at the review gate, that it was ready after <n> s

### Requirement: The SVG route is the default
The agent SHALL take the SVG route without weighing alternatives. Only if the user or the house rules file explicitly asks for text or a PlantUML block SHALL the agent leave the SVG route.

#### Scenario: An ordinary request for a view
- **WHEN** the user asks for an ArchiMate diagram or view without saying anything about the medium
- **THEN** the agent follows the procedure of the SVG route, even if the diagram has little nesting

#### Scenario: The user asks for text
- **WHEN** the user explicitly asks for a PlantUML block or a text diagram
- **THEN** the agent leaves the SVG route

#### Scenario: The house rules choose text
- **WHEN** the house rules file has its own selection rule that chooses text for this diagram
- **THEN** the agent follows that rule and leaves the SVG route

### Requirement: No text between the calls
The agent SHALL write no text between its calls: only the echo line, the message at the review gate and the wrap-up, each as short as possible. It SHALL explain the model or the diagram only on request.

#### Scenario: From start to review gate
- **WHEN** the agent works from `--start` to the review gate and the first `--view` is green
- **THEN** its text consists only of the echo line and the message at the review gate

### Requirement: The findings of one round are resolved together
When a round has more than one finding, the agent SHALL resolve all findings shown in the `--chain` report together in one edit and only then run `--chain` again, and SHALL take the remedies in pixels from that report instead of computing them itself.

#### Scenario: Three findings in one round
- **WHEN** the report shows a line through a box, an overlap and a close parallel line
- **THEN** the agent makes one edit that handles all three, with the shifts from the messages
- **AND** only then does it run `--chain` again

#### Scenario: Open nestings
- **WHEN** the report shows an `OPEN` case under `NESTING` that the agent leaves in place
- **THEN** the agent accounts for that case in `_layout`, because an `OPEN` case is a candidate, not a verdict

#### Scenario: A capped list
- **WHEN** a category in the report ends with `(+K more lines through boxes — full list: archimate-view.py --check-geometry)`
- **THEN** the agent resolves the findings shown in one edit and runs `--chain` again, knowing that another round will follow
- **AND** it may ask for the full list with `archimate-view.py spec.json --check-geometry`

#### Scenario: An element missing from the box table
- **WHEN** the box table ends with `(+1 not shown: --measure=db)` and the agent needs the position of `db`
- **THEN** it runs `archimate-view.py spec.json --measure=db` instead of the full `--measure` report

### Requirement: A bare spec goes through the chain before any layout field
The agent SHALL run the chain on the bare spec at once, without a layout field. On `RESULT      exit 0 — green` it SHALL move nothing and SHALL NOT account in `_layout` for the bends the generator laid out. On an open nesting it SHALL first fix the model in the bare spec, without `--pin-layout`. On soft warnings only, it SHALL edit nothing and mention them at the review gate. On other findings, or a soft warning the user wants fixed, it SHALL run `--pin-layout` before the first manual `pos`.

#### Scenario: First round on the bare spec
- **WHEN** the agent has written the bare spec
- **THEN** it runs `python3 <S>/archimate-view.py spec.json --chain` without changing the spec first and without running `--validate` first

#### Scenario: Findings after the first round
- **WHEN** that first `--chain` ends with exit 1
- **THEN** the agent runs `python3 <S>/archimate-view.py spec.json spec.json --pin-layout` and only then corrects with `pos`

#### Scenario: Green is done
- **WHEN** that first `--chain` ends on `RESULT      exit 0 — green` with lines `BENT           … laid out by the generator, accepted`
- **THEN** the agent stops at the review gate (the diagram and the open questions) without reading the PNG, without `--pin-layout`, without `pos` and without editing `_layout` for those bends
- **AND** it touches the target document only after confirmation

#### Scenario: Only soft warnings after the first round
- **WHEN** that first `--view` ends on `RESULT      exit 0 — green, but 1 soft warning: …`
- **THEN** the agent does not edit the spec, does not run `--view` again and reads no PNG or SVG
- **AND** it mentions the warning in one line at the review gate; only if the user wants something done about it does it run `--pin-layout` and move things with `pos`

#### Scenario: An open nesting after the first round
- **WHEN** that first `--chain` ends with exit 1 and under `NESTING` there is an `OPEN` line with `put 'cap' in the `children` of 'k' (with a `realization` relationship from 'k' to 'cap') and 'f' in those of 'cap'`
- **THEN** the agent moves `cap` and `f` accordingly in the bare spec and adds that relationship, without `--pin-layout` and without `pos`, and runs the chain again
