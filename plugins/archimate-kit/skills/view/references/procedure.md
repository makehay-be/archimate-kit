# The procedure: from source to embedded diagram

## 0. Non-negotiable rules

1. **The model is human work:** propose type, direction, nesting and kind of view; do not decide them. A valid spec is not a correct model.
2. **`spec.json` as the first positional argument**, otherwise the generator validates its demo spec and reports "spec is valid". Check the count.
3. **Never edit the SVG by hand**; correct through the JSON.
4. **No retroactive migration:** an existing diagram block in another notation stays on the first touch; it goes only on a second touch that changes the content.

## 1. Source, target document and artifact paths

- **Source:** read it in full (translate an existing Archimate-PlantUML block one to one).
- **Target document:** an existing document (rule 4 if it already holds a diagram); create one only at a deliberately preset location.
- **Artifacts:** your own `<basename>.json` and `<basename>.svg` *next to* the target document, named after it (`target.md` → `target.json`, `target.svg`; never after the source), no intermediate files; never edit the source in place, even if it is a spec. `_provenance` gets the render command with the word `SKILLDIR` as is, without resolving a path: `python3 SKILLDIR/scripts/archimate-view.py <basename>.json <basename>.svg`.

## 2. Route

The SVG route is the default; when to leave it is in `SKILL.md` Step 2.

## 3. Drafting the model

- **Elements** with a macro name (the `TYPES` block of `--start`) and a deliberately chosen **kind of view** (`view-types.md`).
- **Relationships:** composition, aggregation, assignment, realization, specialization, serving, triggering, flow, access, influence, association, in the direction ArchiMate defines. The script does *not* check them against the metamodel.
- **Flat:** write no `children`. `--view` nests on its own by the nesting table and reports each nesting in the `NEST` line; the relationship stays in the spec and is not drawn as a line. Labels carry no `(Type)` suffix. So choose the relationship the table expects; the common pairs:

  | From → to | Relationship |
  |---|---|
  | `Application_Component` → `Application_Function` | `assignment` |
  | `Application_Component` → `Application_DataObject` that exists only there | `composition` |
  | `Application_Component` or `Application_Function` → `Application_Service` | `realization` |
  | `Application_Function` → `Strategy_Capability` that it alone realizes | `realization` |
  | `Business_Role` or `Business_Actor` → `Business_Process` or `Business_Function` | `assignment` |
  | `Technology_Node` → `Application_Component` that runs on it | `serving` |

  Another pair, an `OPEN` case or a validation error about nesting: read `notation-rules.md`.
- **Name what is uncertain** (a relationship type, a nesting from the `NEST` line that depends on the meaning): the open questions at the review gate. Do not smooth them over.

## 4. The review gate: after the diagram

**Default: the diagram first.** Draft the model (§3), write the spec (§5) and run the chain (§6–§7) without stopping. Then stop, before you touch the target document, and **briefly** show: the diagram as a link to the SVG, how many seconds it took (the progress line of the last `--view`), what you saw on the PNG if you viewed it after a red round, and the **open modeling questions**, one line per question (no questions: say so). Explain the model only on request. No tables of elements and relationships. Ask for confirmation; until then, nothing goes into the target document. **The fast path skips only the PNG look, never the review gate:** even a diagram green on the first run waits for confirmation, and a request such as "make and embed" is not a confirmation of this diagram. A model error costs one chain round here: a diagram is quicker to review than a table.

**Model before diagram** only on explicit request: then show the model without JSON (**elements** table: id · type · label; **relationships** table: from → to · type · line or nesting, with conformance and direction; the open questions) and wait for confirmation before you write the spec.

## 5. Writing the spec

Write four keys at the top (`_provenance`, `_layout`, `title`, `desc`), `elements` with *only* `id`/`type`/`label` (flat, §3), and `relations`: **no `pos`, `size`, `route` or `anchor`**. **Write compactly:** one element or relationship per line, no indentation per key (every space and line costs writing time):

```json
{"_provenance": "python3 SKILLDIR/scripts/archimate-view.py target.json target.svg", "_layout": "",
 "title": "…", "desc": "…",
 "elements": [
  {"id": "web", "type": "Application_Component", "label": "Web shop"},
  {"id": "cart", "type": "Application_Function", "label": "Manage cart"},
  {"id": "customer", "type": "Business_Actor", "label": "Customer"}],
 "relations": [
  {"from": "web", "to": "cart", "type": "assignment"},
  {"from": "web", "to": "customer", "type": "serving", "label": "order"}]}
```
`desc` is one sentence: what the diagram shows and what it was worked out from; `--embed` uses it as the introduction. Write no `_intro` or `_key_points` unless the user or the house rules ask for them: explain on request. Then run `--view` (§6).

## 6. Laying out, with `--measure` as the measuring tool

**The generator first.** It lays out a bare spec with at least one line in 2D. Each round is one `python3 <S>/archimate-view.py spec.json --view`: it first applies the nesting table to the spec (`NEST` line: an element in its container, a missing nesting relationship, the capability wrapper; add it to the open questions) and then runs the chain (§7). The `RESULT` decides:

| `RESULT` | What you do |
|---|---|
| `exit 0 — green` | Done with the layout. View no PNG and read no SVG (fast path), and **stop at the review gate (§4)**: show the diagram and the open questions, touch the target document only after confirmation (§8). Bends with `laid out by the generator, accepted` are deliberate trade-offs; move nothing and do not mention them in `_layout`. |
| `exit 0 — green, but N soft warnings` (`WIDE LABEL`, `PORTRAIT`) | As green (fast path): edit nothing, do not run again, no PNG; name the warning in one line at the review gate. If the user wants it fixed, pin the layout first (next row), then move things. |
| `exit 1` with `OPEN` under `NESTING` | A model error `--view` could not fix on its own: read `notation-rules.md`, fix it by hand as the `OPEN` line says, without `--pin-layout`, and run `--view` again. |
| `exit 1`, only `GEOMETRY` | `python3 <S>/archimate-view.py spec.json spec.json --pin-layout` (`pos` and `size` on every element, `route` on the spread and repaired lines, diagram byte-identical), **now read `procedure-red.md` and `notation.md`** (layout principles §5.1, before the first `pos`), then correct per `procedure-red.md` §6b. |

After a red round, read `procedure-red.md`: doing the layout yourself, the budget, the check chain in detail, step 5 and the symptom table.

## 7. The check chain

`--view` nests and then runs the chain: validation, the SVG, the geometry checks, the nesting check, the diagram checks, the PNG and the metrics line with the legend. Exit 0 is green, 1 findings, 2 an error in the spec or call; the last line, `RESULT`, sums up. Details: `procedure-red.md`.

## 8. Embedding in the target document

After confirmation, in Markdown or Obsidian: `python3 <S>/archimate-view.py spec.json target.md --embed`. It writes the parts between markers (replacing an existing block): (1) `_intro`, else `desc`; (2) the diagram (Markdown `![title](name.svg)`, Obsidian its embed syntax); (3) `<!-- layout: … -->` from `_layout` with the metrics line; (4) the legend line; (5) the provenance line; (6) `_key_points`, only if the spec has them. Exit 2 with `run --view first`: the diagram is missing or does not match the spec. Do not reread the target document: `--embed` reports what it wrote; write the wrap-up at once.

Elsewhere by hand, the same six: Azure DevOps wiki `![title](/.attachments/name.svg)`; Confluence an image macro, the comment a hidden macro; a plain folder: `_layout` is enough. House rules take precedence.

## 9. Verifying

`--view` exit 0 after the last change, report read · step 5 closed (fast path or viewed) · every accepted bend (except `laid out by the generator`) and every open nesting is in `_layout`, which does not contradict the comment · nothing in the target document without confirmation at the review gate.

Archi-native export, the symptom table and the ladder of step 5: `procedure-red.md`.
