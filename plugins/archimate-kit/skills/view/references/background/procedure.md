# Procedure: background

> **What this is.** The rationale and measurements behind [`../procedure.md`](../procedure.md): why the SVG route is the default and the review gate comes *after* the diagram, what a diagram honestly costs, why step 5 is not optional. The rules themselves are in the core; this file holds no behavior. The headings start with the number of the core section they belong to; read only the section a reference points to.

## 0. Goal and approach

> **Goal:** from a source *(a text section, a conversation, an existing diagram block)* to a **validated, embedded ArchiMate view as SVG**, with the model confirmed before a single pixel is placed.
>
> **Approach:** this playbook **reports and proposes**, and writes **only after confirmation**. By default the review gate comes **after the diagram, before the target document**: since the generator lays out a bare spec green right away, a model error there costs one chain round, and a diagram is quicker to review than two tables.

## 1. Target document: why an existing document

- **Determine the target document** and whether it already holds a diagram (`../procedure.md` §0, rule 4). **Creating** a target document is in principle not part of this procedure: a view lands in an existing document, because where a document belongs is a separate decision you do not make in passing while working on a diagram.
  **Exception:** if the place of that document is a *deliberate choice made in advance* (a documentation folder the project has already named, for example), you may create it. The rule guards that someone thought about the place, not that the file is older than the diagram.

## 2. Route: SVG by default, and the cost

> **Cost, honestly:** from plain text, a diagram through this route costs about half a minute of agent work on `claude-sonnet-5-5` at low effort, more than a textual diagram block (English text bench, n = 3: median 26 s to the embedded diagram). An older version of the kit took about two minutes on `claude-sonnet-5` (Dutch benches: median 112 s, or 83 s from a ready-made spec). A slower model or a higher effort takes longer. `--estimate` gives the expected time up front, and `--view` and `--embed` show the elapsed time.

**This route is the default** (the maintainer's choice, 0.15.0). Up to 0.14.0 it was the deliberate exception: the agent weighed whether the layout carried the message and, when in doubt, chose the textual notation. That weighing took thought, and it could leave the route while the user asked for a diagram. If you want it back, add it as a selection rule in the house rules (`../house-rules.example.md` §1). What supports the SVG route is control over the layout: the spec decides the placement that a textual layout engine would decide for you, `--measure` shows per bend how far a route is from one dimension, and the geometry check counts every crossing. Against that stands the honest cost: a diagram takes more agent work than a text block. Up to 0.9.0 that was on the order of half an hour, mostly for **placing**; since the generator lays out a bare spec green by itself, it takes about a minute or less, depending on the model, and that goes mostly to writing out the model and the spec.

This is a choice of route with two working exits, not a gate that slams shut. Both media share the same vocabulary (the element types in the spec *are* the macro names of Archimate-PlantUML, `../notation.md` §2), so the model you already have in your head is not lost when you switch routes. So deliver the textual block itself (see `../../SKILL.md` Step 2):

The PlantUML exit is lossless for the model: every element and every relationship comes along, including the relationships the SVG route would show as nesting. What drops out is only presentation: `pos`, `size`, `route`, `anchor`, and the choice to show a relationship as containment. In PlantUML every relationship becomes a line.

## 4. The review gate: why after the diagram

> **The review gate used to sit between model and diagram.** A model error then threw away all layout rounds, five to thirteen per diagram, so reviewing the model up front was cheapest. Since 0.10.0 the generator lays out a bare spec green by itself in one round, and since 0.11.0 the agent no longer shifts things afterward. A model error now costs one chain call of a few seconds.

> **The diagram is the better thing to review.** Reading two tables with twenty elements and thirty relationships costs the user more than one look at the diagram, and the agent then writes the model out twice (tables *and* spec). Lead time follows the tokens the agent writes, about 12 s per 1000.

> **One stop remains:** before the target document. Writing there is the only step you cannot redo with one call.

> **Model before diagram** stays available on explicit request, for example for a sensitive or disputed model, where the user wants to see the modeling choices before anything is drawn.

## 6. Laying out: the reasoning

Order, and it is not optional. **Calculating container sizes and header heights by hand in advance is a detour, not a required step**: `--measure` does that arithmetic, and more precisely. Put down a rough first `pos` and measure; do not first work out yourself what the measurement gives back anyway.

2. **Give only top-level elements a rough `pos`**, and only if you start without a pinned 2D layout (see `../procedure.md` §6: the generator first). Let containers size themselves. Two things you get for free that way and lose by hand: the container grows around its children, *and* **siblings are given the same size so their edges line up** (`../notation.md` §5.1 principle 5). Give one child its own `pos`, and siblings no longer get the same size anywhere in that container: you then have a hand-placed 2D grid and are responsible for the alignment yourself. So both `pos` on a child and `size` on a container are deliberate choices, not a starting point (`../notation.md` §8).

6. **Only then `route`/`anchor`.** A growing number of `route` overrides is a signal that the *placement* is wrong, not that you should keep routing.

7. **Update `_layout` during every round**, not afterward. In `../procedure.md` §8 that key feeds the hidden layout comment; reconstructing it afterward gives a smoothed-over story instead of the real reasoning. Above all, write down what you **tried and rejected**: that is what the next reader needs.

## 7. The check chain and step 5

### 7. Report, exit codes, when to look, and the remedy in pixels

**Exit codes of the chain.** 0 = green; 1 = a geometry finding, an open nesting or a hard diagram finding (`OFF CANVAS`, `ON TITLE`); 2 = an error in the spec or the call. In that case nothing is on stdout and nothing has been written, so a PNG at the old path comes from an earlier round. Soft warnings (`BENT`, `WIDE LABEL`, `PORTRAIT`) and a missing PNG do not change the exit code; that is why the last line states how many there were: `RESULT      exit 0 — green, but N soft warnings`. Read the whole report, also at exit 0.

The report shows one summary line per block, and indented detail lines only for findings and soft warnings, each with its remedy in pixels. Each category shows at most 12 lines, with `(+K more … — full list: archimate-view.py --check-geometry)` for the rest; a category's advice tail appears once below it. The `BOXES` table gives `id x y w h` for the elements named in the findings; if one is missing, ask for it with `archimate-view.py spec.json --measure=<id>` instead of the full `--measure` report.

> **Look at the PNG in the first and in the last green round.** In the **first round** you look at the PNG (also at exit 1, before you correct), so that an error visible only on the rendered diagram *(such as an arrow that runs straight through a label because an element had to land one level deeper in the nesting, principle 6)* goes into the same edit as the findings from the report. In the **last green round** (exit 0, the soft warnings resolved or named in `_layout`) you look at it again: that is the look step 5 rests on, and a look from an earlier round does not count for it. In the rounds in between, look only when a finding in the text is unclear, such as a `LABEL ON BOX` or `ON TITLE` whose place you cannot picture. If the first round is green right away, one look is enough.

> **The findings say not only *what* is wrong, but by how many px.** Each finding carries its own remedy: `THROUGH BOX` gives the lane, the span of the box and the smallest move with its direction; `OVERLAP` gives the cheapest axis and the minimal shift; `CROSSING` gives the intersection and the orientation of both segments; `CLOSE PARALLEL` gives the distance, the stretch over which the lines run side by side, and how many px one of the two lanes has to move aside to reach 20px. Do not recalculate those numbers yourself: they come from the same layout that drew the diagram.

> And with more than one finding, the last line says what keeps the loop cheap: **resolve them together in one edit and only then run again.** One `pos` change often removes several at once, and sometimes it creates a new one that you would see only after the next render anyway. Running a round per finding pays for the whole chain as many times as there are findings. If a category ends in `(+K more …)`, resolve the lines shown and run again; ask for the full list with `archimate-view.py spec.json --check-geometry`.

### 7. Step 5: the ladder and the forbidden reasoning

An SVG is text; without a render nobody, human or model, can *look* at the diagram. The chain makes that render itself and names the path, the dimensions and the rasterizer used in the `PNG` line. But "no rasterizer" almost never means "cannot be viewed". Work down the ladder until something works (the core, `../procedure-red.md` §7, carries it in short form):

| a | **the PNG from `--chain`** (the `PNG` line). The chain tries `rsvg-convert` (librsvg), Inkscape, ImageMagick *with* librsvg, headless Chromium or Chrome, and `cairosvg`, in that order, and takes the first one that delivers a usable PNG; a rasterizer that fails, is too slow, or gives a cropped or square PNG counts as failed | always first; the PNG is never wider than the diagram itself (at most 1400px, or the `--png-width=N` you passed) |

The chain does **not** use `qlmanage` (macOS): it does not scale but crops the diagram to the top-left corner, and then gives a square file that is not an image of the diagram. If it is the only rasterizer, the chain's `PNG` line reports `NONE` and route b is the way.

> **Forbidden reasoning, verbatim:** *"for step 5 a rasterizer is missing, but I explicitly accept that — all other checks are clean."* Agents do reason this way, and it turns the logic upside down. The machine checks and step 5 look for **different kinds of error**: the scripts measure geometry, step 5 sees whether the diagram is right, readable, and says what it has to say. So green on the machine checks says nothing about step 5. The cleaner those checks, the less you may cut from step 5, not more.

> This skill used to ask only that it "not be skipped silently". That was followed, *and* the wrap-up still showed green. Hence the two fixed outcomes above: reporting is not enough, the outcome must end up in the final verdict.

### 7. Why `--measure` is not in the chain

The standalone modes (`--validate`, `--check-geometry`, `--check-nesting`) remain as **diagnosis**: the full list behind a `(+K more …)`, or one step on its own after the chain reported something unexpected. `--measure` is deliberately **not** in the chain: it is the measuring instrument of `../procedure.md` §6, not a check. Limit it to the elements that matter with `--measure=<id1>,<id2>`.

## 8. Embedding: the separation between part 3 and part 6

That separation between part 3 and part 6 is the most important of the six: *why is this element here* is maintenance information for whoever later changes the spec, *what does this element mean* is content for the reader. Mix them, and the explanation reads as a justification and the meaning disappears.

## 9. Verifying: the todo list and the two records of the layout

- **Step 5 carries one of the two outcomes from `../procedure-red.md` §7**: *viewed via `<route>`* or *NOT DONE*. A wrap-up without one of those two is not finished. Do not tick this line because a todo list exists in which step 5 appears: a todo that was created is not a step that was carried out, and agents routinely leave those lists unfinished. What counts is the written-out outcome in the wrap-up itself.

- `_layout` and the hidden layout comment **do not contradict each other**. They need not be word for word the same: the spec key is your working note while iterating, the comment is the written-out rationale for whoever later changes the source. What *does* belong in both: every deliberately accepted bend, every open nesting, and the metrics line.

## B. Symptom → remedy: the full table

The core (`../procedure-red.md` §B) points per symptom to the remedy or to a section here or in this folder's `notation.md`. This is the original table, with the "Cause" column added.

> **Look at the `--chain` report first.** `CROSSING`, `THROUGH BOX`, `OVERLAP`, `CLOSE PARALLEL`, `OFF CANVAS` and `ON TITLE` carry their own remedy in pixels; you no longer need to open the table below for those. It is still needed for the symptoms no script can measure (sibling edges that fray, an arrow that disappears off the canvas) and for the *why* behind the numbers.

| Symptom | Cause | Read |
|---|---|---|
| Two lines coincide or run right next to each other *(`CLOSE PARALLEL`)* | two separate relationships with parallel lanes less than 20px apart, over more than 16px: no crossing, so invisible to `CROSSING`, but on the diagram a double line with colliding labels | the number in the message is the minimal shift; which box or lane moves aside is your call, or give one of the two its own `route` |
| Label covers the arrow *(`LABEL ON ARROW`)* | arrow shorter than the label area | `../notation.md` §5.1 principle 4: lengthen · wrap when horizontal · `anchor` beside it when vertical |
| Arrow bends *(`BENT`)* | the two elements do not overlap enough on one axis | `../notation.md` §5.1 principle 2/3; `--measure` says how many px you are short |
| Arrow runs through a container's header band | the element enters from above | `../notation.md` §5.1 principle 6: rearrange, do not route |
| Child sits too high in its parent *(`IN HEADER BAND`)* | a manual `pos` skips the header band | `../notation.md` §8: the header band is 29.5 / 43 / 56.5px for 1/2/3 lines |
| Child sticks out of its parent *(`OUTSIDE PARENT`)* | the container has its own `size` and does not grow along | `../notation.md` §8 |
| Edges of nested siblings fray | one of them carries its own `pos` or `size`, so siblings no longer get the same size | `../notation.md` §5.1 principle 5: remove that override, or align by hand |
| Diagram is portrait *(`PORTRAIT`, soft)* | chain laid out vertically | `../notation.md` §5.1, landscape tip (no portrait): lay it out as a band, or fold |
| Element or label falls (partly) off the diagram *(`OFF CANVAS`)* | a negative `pos`, or an `anchor` that puts the label off the canvas; to the right and bottom the canvas grows along, to the left and top it does not | move it by the number of px the message names; the number is the smallest shift |
| Element sits in the title *(`ON TITLE`)* | an element with `y` below 32 within the width of the title and `title_suffix` | `y` ≥ 42, or to the right of the title: the message names both limits |
| Arrow disappears off the canvas | `route` waypoints outside the image | `notation.md` §8.7 in this folder: waypoints count toward the canvas size |
| Manual `route` makes a detour of four or more legs | the arrow leaves its source on the wrong side | `../notation.md` §5.1 principle 8: point the first leg toward the target; `--validate` counts the legs, so you can measure the gain |
| Arrow with a manual `route` arrives somewhere other than intended *(`DETACHED END`)* | the first or last `route` point is not on the edge of the element involved: a `route` is the **whole** path and the render snaps only those two ends to the nearest edge, so the arrow no longer floats loose, but it can arrive at a different side than you estimated by hand | `notation.md` §8.8 in this folder: put the first waypoint on the edge of the source and the last on that of the target, with the size from `--measure` instead of an estimate. Check 8 (step 3) reports how many px the raw number was off that edge; on a zoomed-out render the difference is hardly noticeable |
