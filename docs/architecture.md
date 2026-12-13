# Architecture of this skill

Four views, with a hard cut between them: the first shows **what the skill is made of**, the second **where it runs and how it gets there**, the third **which medium it delivers**, the fourth **who carries out which function**. None of them redraws the inside of another: what one view opens up as a box with contents is a single block on another, or is missing altogether.

That cut is binding, not decorative. On view 1 the route is one line in `SKILL.md — a gatekeeper`; on view 3 it is the whole subject, and view 3 in turn shows no file and no environment. Drop the cut and you get half-diagrams that all try to show everything.

All four were made with the skill itself. What that taught us is in `../MAINTAINING.md`.

---

## 1. Structure: what the skill is made of

> Drawn from the repo itself. The SVG route was chosen here because the layout carries the message: four levels of nesting side by side, and one relationship between two elements deep in different containers that is the most important one on the diagram. After one rearrangement it runs dead straight.

![Structure of the archimate-kit skill](structure.svg)

<!-- layout: see the key _layout in structure.json for the full rationale, including what was tried and rejected, the two accepted route overrides, and the three things that were visible only on the render. Measured: 1239x725, 24 elements, 20 nestings, 7 lines, 6/7 in one dimension (one deliberate bend), zero findings on the geometry checks, zero missed nestings, 1 route override. -->

> Legend for the stereotype icons (Goal, Requirement, Grouping, Artifact, Application Component, Application Function, Data Object, Business Role, Business Process): [ArchiMate® 3.2 Specification — Reference Cards, free PDF, no account needed (The Open Group)](https://www.opengroup.org/sites/default/files/docs/downloads/n221p.pdf) · [full ArchiMate® 3.2 Specification (The Open Group, account required)](https://pubs.opengroup.org/architecture/archimate32-doc/).

*Generated with `archimate-view.py` from `structure.json` next to this document. After a change in content, edit the spec and run the script again; do not edit the SVG by hand.*

**Key points.**

- **The skill is one folder with three kinds of content, and that separation is the core.** `SKILL.md` is the gatekeeper: it resolves the arguments, takes the SVG route (text only on request), then reads per phase what the procedure needs (the core at the start, `notation.md` once the spec is being written, the background only when something points to it), and delegates. `references/` carries the rules. `scripts/` enforces them. So whoever wants to change a rule knows at once where to go, and whoever wants to understand the skill reads only one file.
- **The association between `notation-rules.md` and `NESTING_RULES` is the most important relationship on the diagram.** Both carry the same type-pair table (which nesting is allowed, and which way the relationship runs). The data is in `data/notation-rules.json`; the table in the reference is generated from it (`tools/gen_rules_md.py`), and `test_rules_md.py` fails when it is out of date. A type pair in the code but not in the reference would be a silent rule, and a rule the script does not know a dead letter.
- **The visual check belongs to the architect, not to the scripts.** The chain is one call (`--view`) that nests the spec, runs the checks and makes the PNG; the last look at that PNG stays with the architect or the model. That is not a lack of automation but a recognition that text size, and whether the picture is *right*, are not for a script to judge. These diagrams prove it themselves: every mechanical check of the time passed while the title ran over an element.
- **The house-rules overlay sits outside the skill and still takes precedence.** That is what makes the skill shareable without forking it: a team's editorial choices (where the diagram lands, which embedding form, whether the skill itself weighs a diagram against a text block) belong to that team, not to the skill. Changing them does not touch the skill.
- **Since the project rows, the overlay is also a second, machine-checked source next to `NESTING_RULES`.** `house-rules.md` is still editorial first, but a `notation-rules` block in it adds project-specific type pairs that the validation itself reads and checks; on that point it is no longer reading advice. Hence the second line from `house-rules.md`, straight to `Validate` and not to `NESTING_RULES`: that is also where the code does it, because the table itself stays unchanged and never carries project rows.
- **`archimate-view.py --doctor` belongs to the skill; `leak_check.py` no longer does.** The first determines whether the environment *can* run the route, which the skill must know about itself in an environment its author does not know. The leak check is repo tooling: since the move to `plugins/archimate-kit/` it lives in `tools/` and no longer ships to users. The diagram still shows the leak check, now `leak_check.py`, in `scripts/`, where it used to live.
- **The chain and `rasterizer.py` are in the skill, but not on these diagrams.** The chain (`archimate_kit/chain.py`) is the mode behind `--chain` (one call that runs this diagram's chain and makes the PNG); `rasterizer.py` is the rasterizer ladder that `archimate-view.py --doctor` and the chain share. The diagrams show the structure as it was before those scripts; they were not recomputed to add them, for the same reason as the Archi-native script below.
- **`archimate-view.py --archi` is in `scripts/`, but not on this diagram.** It is an optional, separate output route (`plugins/archimate-kit/skills/view/references/background/archi-export.md`) that translates the same spec into Archi's native `.archimate` format, outside the check chain. This view shows the skill's structure as it was before that script existed; the diagram specs were not recomputed to add it, because it is not part of the core structure this diagram records (route, gate, check chain).

---

## 2. Rollout: where it runs and how it gets there

> Drawn from the installation paths of the three environments and from the runtime that `archimate-view.py --doctor` checks. The SVG route was chosen here because three environments as bands side by side make visible the comparison the text would otherwise have to explain.

![Rollout across the three environments](rollout.svg)

<!-- layout: see the key _layout in rollout.json. In short: three environments as bands, the mechanisms stretched with size because they serve several bands, and the result split into spec and diagram to fill the box that this remedy made necessary. Measured: 916x624, 20 elements, 14 nestings, 7 lines, 7/7 in one dimension, zero findings on the geometry checks, zero missed nestings, zero route overrides. -->

> Legend for the stereotype icons (Artifact, Technology Service, Technology Node, System Software, Business Role, Business Process): [ArchiMate® 3.2 Specification — Reference Cards, free PDF, no account needed (The Open Group)](https://www.opengroup.org/sites/default/files/docs/downloads/n221p.pdf) · [full ArchiMate® 3.2 Specification (The Open Group, account required)](https://pubs.opengroup.org/architecture/archimate32-doc/).

*Generated with `archimate-view.py` from `rollout.json` next to this document. Do not edit the SVG by hand.*

**Key points.**

- **The two mechanisms sit *inside* the artifact that realizes them.** `Install via marketplace` is in `.claude-plugin/`, `Copy to the skill directory` in `install.sh`. That is not cosmetic: it says that these mechanisms *come from the repo* and do not exist somewhere off to the side, and it takes two lines off the diagram.
- **Two mechanisms, not three.** Cowork and Claude Code share one manifest and both install through a marketplace; Copilot reads the skill folder straight from disk and gets it by copying the folder. That is no accident but the reason this skill can live in three environments without being ported: `.claude/skills/` is *also* on Copilot's search path, so the same folder serves both families.
- **The runtime is checked, not assumed.** The generator needs python3 3.11 or newer (`MIN_PYTHON`), and `archimate-view.py --doctor` checks it in each environment; the workstation band shows 3.14. It is on the diagram because it is the only hard requirement the skill makes.
- **One band differs, and that difference is the point of this view.** The sandbox carries ImageMagick with an XML delegate instead of librsvg. That does not mean the diagram cannot be made there (the generator works in full), but it does mean a raster is unreliable. Without this element on the diagram, the reader would assume the three bands are equivalent.
- **The architect looks at the diagram, not at the spec.** So that access runs to `view.svg`, not to the artifact as a whole. In environments where the model itself cannot render reliably, this is the step a human takes over: a shift in who does the check, not in whether it happens.
- **`plugins/archimate-kit/skills/view/` deliberately has no outgoing line.** The nesting in the repo already says that the folder is part of what gets distributed, and both mechanisms by definition deliver the same folder. A line per mechanism would add four nearly parallel lines for zero extra information.

---

## 3. Route: SVG by default, text on request

> Drawn from Step 2 of `SKILL.md`, the one place where the route is defined. The SVG route is the default; a PlantUML block comes only when the user or the house rules ask for it. Until 0.14.0 this was a check that weighed whether the layout carried the message; that weighing is gone, but the two exits remain. The message is in the containment: the two exits lie *inside* the route, and that is exactly what a list in text cannot say.

![The route: SVG by default, text on request](route-check.svg)

<!-- layout: see the key _layout in route-check.json. In short: three bands side by side instead of stacked, because in a stacked band the architect ended up right across the `enforcing` vertical; r_deliver and p_ask are stretched with size to allow one perpendicular realization and two horizontal servings, respectively. Measured: 812x432, 8 elements, 5 nestings, 3 lines, 3/3 in one dimension, zero findings on the geometry checks, zero missed nestings, zero route overrides. -->

> Legend for the stereotype icons (Goal, Requirement, Business Role, Business Process, Application Component, Application Function, Application Service): [ArchiMate® 3.2 Specification — Reference Cards, free PDF, no account needed (The Open Group)](https://www.opengroup.org/sites/default/files/docs/downloads/n221p.pdf) · [full ArchiMate® 3.2 Specification (The Open Group, account required)](https://pubs.opengroup.org/architecture/archimate32-doc/).

*Generated with `archimate-view.py` from `route-check.json` next to this document. Do not edit the SVG by hand.*

**Key points.**

- **The exits are services, not end states.** Both serve the same request from the architect, and that is the difference from a gate that slams shut. Until `v0.3.0` only the left-hand service existed: the check could send you away with the advice to make a text block, but did not deliver that block. A user who had just installed *this* skill got a refusal plus homework.
- **The two services sit *inside* the route.** That is a statement, not a layout convenience: it says that the choice and the delivery are one function. Put them beside it with two realization lines, and you read two products with something choosing between them, and the route is a gate again. The PlantUML service is there *on request*: the skill does not choose it on its own.
- **The requirement sits above the skill, not in it.** *No refusals without a diagram* is a requirement on the solution, not part of it. So the `enforcing` line runs out of the route and upward; it is the only line on this diagram that says something the nesting does not already say.
- **The architect stands *beside* it, not in between, and that is a layout discovery.** In the first draft the three layers lay as stacked bands (motivation, business, application), and `enforcing` then cut straight through the architect's box: two lines through a box. Moving the business layer to the right freed the corridor. So the band convention was dropped here on purpose, and the diagram passed two more checks for it.
- **What is not on it.** No files, no environments, no check chain: those are on views 1 and 2. And no cost figures: they belong in prose, where they can be qualified, not in a box where they read as a fixed value.

---

## 4. Responsibilities: who carries out which function

> Drawn from `SKILL.md` and the procedure (`references/procedure.md` and `references/procedure-red.md`), from the request to the embedded diagram, and from the question of which step calls for judgment and which is enforced computation. The SVG route was chosen here because two roles as bands side by side show at a glance what a list cannot: which function belongs to whom (the nesting) *and* how control passes between them (the lines), including the loop that still takes agent work.

![Responsibilities of the agent and the generator](responsibilities.svg)

<!-- layout: see the key _layout in responsibilities.json. In short: placed by hand with `pos` and `size`; Check the geometry, Repair the model and Do the visual check are taller, so 'findings' and 'PNG' run horizontally into the right side of Repair and the visual check, and Hold the review gate sits lower, so 'confirmed' runs straight to Embed. The agent's work is grouped into six processes in reading order. No line bends, and the 'spec' line from Draft the model no longer crosses a header band. Measured: 1390x479 · 12/12 straight lines · 0 crossings · 0 lines through boxes · 0 overlapping box pairs · 0 route overrides · nesting: 11 standard, 0 tolerated, 0 deviation, 0 open. -->

> Legend for the stereotype icons (Business Role, Business Process, Application Component, Application Function): [ArchiMate® 3.2 Specification — Reference Cards, free PDF, no account needed (The Open Group)](https://www.opengroup.org/sites/default/files/docs/downloads/n221p.pdf) · [full ArchiMate® 3.2 Specification (The Open Group, account required)](https://pubs.opengroup.org/architecture/archimate32-doc/).

*Generated with `archimate-view.py` from `responsibilities.json` next to this document. Do not edit the SVG by hand.*

**What the agent does.** The diagram groups the agent's work into six processes. Each holds more than its label says.

- **Start and resolve the arguments.** The agent takes the skill folder from its host (`SKILLDIR`) and calls every script by that absolute path. One call, `--start <source>`, starts the clock and returns the environment check, the house rules and the vocabulary; the agent does not search with `find`, `ls` or `Glob`, and does not run `--house-rules`, `--types` or `--doctor` separately. It applies the house rules over the defaults in `references/`, and without house rules it says that it works without them. If `--start` reports an old install, the agent passes the warning on and removes nothing. Then it resolves three arguments: the target document, which it asks for when it is missing, because writing to the wrong file is destructive; the source; and the review gate, which comes after the diagram unless the user asks for "model first". It states all three in one echo line and carries on without waiting. It also picks the route: SVG by default, a PlantUML block only when the user or the house rules ask for text, and an Archi export only on request.
- **Draft the model.** The agent follows the reading plan: `procedure.md` and `view-types.md` at the start, every other reference only when a message or a question points to it. It proposes the elements, the relationships and the nesting, but does not decide them: the model is human work. It writes a bare spec, without coordinates, and adds `_intro` or `_key_points` only when the user or the house rules ask for them. It writes the spec and the SVG next to the target document, named after it, and never edits the source in place. What it is unsure of, such as a relationship type or a nesting that depends on meaning, becomes an open modeling question for the gate.
- **Repair the model.** This is the check loop. Each round is one `--view`, and exit 0 is not enough: the agent reads the whole report. On a model error it repairs the model. After a red geometry round it pins the layout with `--pin-layout`, reads `procedure-red.md` and `notation.md`, and lays out the diagram by hand. It goes on while the findings drop, and stops after two rounds without a drop or after eight rounds. It records in `_layout` every bend it accepts and every open nesting, plus what it tried and rejected; bends the generator laid out stay unmentioned. It never edits the SVG by hand; every correction goes through the spec.
- **Do the visual check.** After a red round the agent looks at the diagram, because that look catches what no script sees. It reads the PNG with its file reader; without a PNG it opens the SVG in a viewer, and it never uses `qlmanage`, which crops the diagram. If it cannot look, it says so in the first line of its reply (`NOT DONE`) and asks the user to look. A diagram that is green on the first run skips this step: that is the fast path, and the user sees the diagram at the gate.
- **Hold the review gate.** The agent shows the diagram, how long it took, what it saw on the PNG, any soft warning in one line, and the open questions, and waits. Nothing goes into the target document until the user confirms this diagram; a request that already said "embed" is not a confirmation. After the confirmation it runs `--embed`. An existing diagram block in another notation stays on the first touch and goes only on a later visit that changes the content: no retroactive migration.
- **Report the result.** The wrap-up names the files and the duration, and after a red round also the metrics, what the visual check saw and what was left open. What remains after the round budget is reported as unfinished, never as a choice.

Throughout, the agent runs each script as a single plain command, because a compound command asks for an extra approval. Between calls it writes nothing but the echo line, the gate and the wrap-up.

**Key points.**

- **Two roles, not two files.** Agent is a `Business_Role` (the work is judgment) and Generator an `Application_Component` that stands for `scripts/`. Every function visibly belongs to exactly one of the two.
- **`flow` versus `triggering` is a modeling choice, not decoration.** A `flow` line literally hands something over: the spec, the image, the findings, the PNG, what the eye saw, what `--embed` wrote. A `triggering` line is a pure sequencing signal with no payload of its own: the route, `passed`, `cleared`, the confirmation at the gate.
- **The judgment stays with the agent; the computation does not.** Every Generator function is a mode of `archimate-view.py` that the agent calls; every Agent process is a decision a script cannot make: what the model means, whether the picture is right, when to stop, and whether the user said yes.
- **Embedding moved to the Generator (0.15.0).** Until 0.14.0 the agent wrote the six parts of the embedding by hand; now `--embed` does it, and the agent supplies only `_intro` and `_key_points` in the spec when they are asked for.
- **The loop runs over the model first.** Since the generator lays out a bare spec itself (`Lay out and render`), the agent usually moves no boxes. What comes back (the findings, what the eye sees on the PNG) it repairs in the model, and `--view` lays it out again. Only after a red geometry round does it take over the layout. Usually the first round is green at once and the loop does not run.
- **Translating to PlantUML stands apart from that loop.** It is reachable straight from `Start and resolve the arguments`, and only when the user or the house rules ask for text.
- **The fast path has no line of its own.** When the first `--view` is green, the agent skips the visual check and goes straight to the gate. The diagram shows the full path; the fast path is a shortcut through it.
- **What is not on it.** No files, no environments (views 1 and 2), no medium (view 3): only who carries out which function, and what changes hands along the way.

**Opportunities: more Generator, less Agent.** This diagram is also a checklist: every function in the Agent band is a candidate to move (partly) to the Generator band. Once one is picked up, it appears as an OpenSpec change in `openspec/changes/`; the current behavior is in `openspec/specs/`.

What is deliberately **not** an opportunity: step 5 (is the picture right, does it say what it should) and the model itself (which elements, which relationships). Both call for a reader's judgment about meaning, not about geometry, and that is exactly the line this skill has drawn from the start.
