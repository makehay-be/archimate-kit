---
name: view
description: 'Turns an architecture description into an ArchiMate view: a JSON spec, then an SVG with machine-enforced notation rules. Use when asked to "turn this into an ArchiMate view", "make a deployment overview", "draw this as an ArchiMate diagram", "create an architecture view". The SVG route is the default; PlantUML only if the user or the house rules ask for text. Also for an editable .archimate file or an archi-online link ("make this shareable", "make this editable in Archi Online"). Requires python3.'
license: GPL-3.0-or-later
---

# ArchiMate view as SVG

You are the **gatekeeper and argument resolver**: take the skill folder your host passes (Step 0a), resolve the arguments and follow the procedure of the SVG route.

## Step 0a: `SKILLDIR`

`SKILLDIR` is this file's folder; all paths are relative to it, and you call the scripts by its absolute path. Use the path your host passes on loading (in Claude Code `Base directory for this skill: <path>`); do not check it. If it passes none, use your file tools to take the first folder with a `SKILL.md` from: `$CLAUDE_PLUGIN_ROOT/skills/view`, `~/.copilot/skills/archimate-view`, `~/.agents/skills/archimate-view`, `~/.claude/skills/archimate-view`, `.github/skills/archimate-view`, `.claude/skills/archimate-view`, `.agents/skills/archimate-view`.

**Run each script as a single plain command**, without `;`, `&&`, `|` or `echo $?`: a compound command asks for an extra approval.

**Write no text** between the calls: only the echo line, the review gate and the wrap-up, each as short as possible. Explain the model or the diagram only on request.

## Step 0b: one start command

Run `python3 SKILLDIR/scripts/archimate-view.py --start <source>` (source: Step 1), in the same turn as the two Reads of Step 3. It gives all you need before modeling:
- `START`: the expected time for your echo line; the start clock is running.
- `ENVIRONMENT`: the environment check. Exit 1: usable, the visual check is left to the user; exit 2: the generator does not run here. Report a `WARNING` (old installation); remove nothing yourself.
- `HOUSE RULES`: path and full content of `.archimate-kit/house-rules.md`, or `none`. They override the defaults in `references/`, including Step 2 and the embed format. The generator itself checks a `json notation-rules` block in them. Without house rules, say briefly that you work without an overlay (`references/procedure.md` §8).
- `TYPES`: the macro names per layer and the relationships.

Do not search with `find`, `ls` or `Glob`, and do not run `--house-rules`, `--estimate`, `--types` or `--doctor` separately.

## Step 1: the three arguments

- **target document** (file, path or link): if missing, ask for it; no default, because writing to the wrong file is destructive. Do not create one (exception: `references/procedure.md` §1).
- **source:** `File#Heading` is that section, a diagram block is that block, another file is that file; nothing named: the target document itself (report that default); no target document: the conversation.
- **review gate:** by default after the diagram, before the target document (report it, do not ask); "model first" only on request, `references/procedure.md` §4. The gate always holds, even after the fast path or when the request already says "embed": the target document only after this diagram is confirmed. Never stop before the diagram: no model as text up front, unless the user asks for "model first".

Give one echo line as text in your reply (not an `echo` command), without asking for confirmation, and carry on: `target = … · source = … · review gate = after the diagram · expected: ~<n> s to the diagram`

## Step 2: the route

**The SVG route is the default:** do not weigh whether it fits here. Leave it only if the user or the house rules explicitly ask for text or a PlantUML block, **and then still deliver**: no spec yet: write out the Archimate-PlantUML block directly (same macro names, no `(Type)` suffix); a spec exists: `python3 SKILLDIR/scripts/archimate-view.py spec.json --plantuml`, lossless for the model.

## Step 3: the reading plan

| When | Read |
|---|---|
| Start of the procedure | `references/procedure.md` and `view-types.md`, in full, in one turn with `--start`; not yet `notation-rules.md`, `procedure-red.md`, `notation.md` or `background/` |
| `--view` reports an `OPEN` case or a validation error about nesting | `references/notation-rules.md` |
| A red round (exit 1, only `GEOMETRY`) | `references/procedure-red.md`, and `notation.md` before the first `pos` |
| Text requested, no spec yet | `references/notation-rules.md` (block without a `(Type)` suffix) |
| Doing the layout yourself (procedure §6, after `--pin-layout`) | `references/notation.md`, before the first `pos`, not earlier; a diagram that is green on the first run does not need it |
| Macro name needed | the `TYPES` block of `--start`, not `notation-library.svg` |
| Error message, symptom row or question points to `references/background/` | only that section; look up a reference such as `notation.md §5.1, principle 4` in the core |
| User wants the model editable or shareable (Archi Online) | `references/background/archi-export.md`; do not offer it unasked |

## Wrap-up

If the first `--view` was green on the first run (fast path), it is two lines:

```text
Files:     <spec> · <svg> · <target document>
Duration:  <first line of --embed: embedded after N s · expected ~M s>
```

After a red round, write the full block with real values (an empty line is an unfinished run). `Metrics:` comes from the last `--view` (exit 0, after the last change).

```text
Files:       <spec> · <svg> · <target document>
Metrics:     <w>x<h> · N/M straight lines · K crossings · L lines through boxes ·
             O overlapping box pairs · R route overrides · nesting: …
Step 5:      viewed via <route>  →  <what you saw>
             OR: NOT DONE  →  <why>  (chain incomplete)
Intentional: <accepted bend / open nesting>, accounted for in _layout
Duration:    <first line of --embed: embedded after N s · expected ~M s>
             OR: not measured  (no start clock)
```

**Step 5 has exactly three outcomes** (ladder: `references/procedure-red.md` §7): `fast path` if the first `--view` was green on the first run (you do not view the PNG, the user sees the diagram at the review gate, and the short wrap-up has no `Step 5:` line); `viewed via <route>` (`chain PNG (<rasterizer from the PNG line>)` or a viewer) with what you saw, after a red round; or `NOT DONE`: the chain is incomplete, and the **first line** of your reply says so and asks the user to look themselves. A todo list does not count as proof; never write "step 5 could not be done, but the rest is green": after a red round, only looking shows whether the correction is right.

**What remains after the budget (`procedure-red.md` §6b) is not a deliberate choice:** the chain is incomplete, in the first line, with the number of open findings. Only folding and one accepted bend belong in `_layout` and `Intentional:` as deliberate.
