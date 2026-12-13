# After a red round: doing the layout yourself, the check chain, step 5

Read this only if a `--view` ends with exit 1, or if the user wants a soft warning fixed. A diagram that is green on the first run does not need it.

## 6b. Doing the layout yourself

A `pos` on a spec that is still bare sends the whole diagram back to the 1D layout: so pin the layout first.

Without a pinned layout: set a rough first `pos` and measure (principles: `notation.md` §5.1).

1. **Only top-level elements get a `pos`**: containers size themselves and give siblings the same size; a `pos` on a child or a `size` on a container turns that off.
2. **Measure** with `python3 <S>/archimate-view.py spec.json --measure` and correct by the numbers.
3. **Lay out the diagram** by principle 7 (reading direction), 2, 3, 5 (alignment) and 6 (entry side: rearrange, do not route); only *then* `route`/`anchor`. Update `_layout` during every round, including what you rejected.

**Budget.** Go on as long as the findings drop; stop after two rounds without a drop or after eight rounds, and report what is stuck. Only folding (width for height, for readability) and one accepted bend (an arrow that leaves a vertical stack sideways) count as deliberate, named in `_layout`; what remains after that does not: the chain is incomplete, in the first line of the wrap-up.

## 7. The check chain in detail

`--view` nests and then runs the chain (`--chain` alone: without nesting). Without `out.svg`, the diagram lands as `<basename>.svg` next to the spec.

| # | Step (block or line) | Separate script (diagnosis) |
|---|---|---|
| 1 | validate (`SPEC`) | `archimate-view.py spec.json --validate` |
| 2 | render (`DIAGRAM`) | `archimate-view.py spec.json out.svg` |
| 3 | geometry checks (`GEOMETRY`: crossing, line through box, overlap, header band, protrusion, label covers arrow, label over element, detached route, close parallel; `CANVAS`: `OFF CANVAS`, `ON TITLE`, `PORTRAIT`) | `archimate-view.py spec.json --check-geometry` |
| 4 | nesting check (`NESTING`) | `archimate-view.py spec.json --check-nesting` |
| 5 | PNG (`PNG`), then **view the PNG** after a red round (fast path: not when green on the first run) | |
| 6 | `Metrics:`, when green the legend line | `archimate-view.py spec.json --legend` |

Exit 0 is not enough: **read the whole report.** Only `BENT`, `WIDE LABEL` and `PORTRAIT` are soft (resolve every `GEOMETRY` finding, `CLOSE PARALLEL` included); they and a missing PNG leave the exit code as it is; the last line, `RESULT`, counts them. On exit 2, nothing was written. On `(+K more … — full list: archimate-view.py --check-geometry)`, resolve the lines shown and run again; ask for an element missing from `BOXES` with `--measure=<id>`.

**Every finding carries its remedy in px: apply it,** and resolve several findings together in one edit before you run again. `OPEN` cases are candidates, not verdicts; account in `_layout` for what you leave in place.

**If the first round is green right away (soft warnings included), do not view the PNG and do not read the SVG** (fast path): the user sees the diagram at the review gate. **After a red first round, do look:** in that round, before you correct, and in the last green round; that look carries step 5. In between, only for an unclear finding (e.g. `LABEL ON BOX`). **Ladder:** (a) the PNG (path in the `PNG` line): read it with your file reader (in Claude Code `Read`), not with `open` or another shell command; (b) if that line starts with `NONE`, open the SVG in a viewer (browser tab, IDE preview): no rasterizer almost never means you cannot look. Do not use `qlmanage`; it crops the diagram. Outcomes: the wrap-up in `SKILL.md`.

## B. Symptom → remedy

Chain messages carry their remedy in px (the why: `notation.md` §5.1 principles 2/3/4). Beyond those:

| Symptom | Remedy | Read |
|---|---|---|
| arrow through a header band | rearrange, do not route | `notation.md` §5.1 principle 6 |
| `IN HEADER BAND`, `OUTSIDE PARENT` | adjust the element's own `pos`/`size` (header band 29.5 / 43 / 56.5 px) | `notation.md` §8 |
| sibling edges are ragged | remove their own `pos`/`size` | `notation.md` §5.1 principle 5 |
| arrow off the canvas | waypoints count toward the canvas size | `background/notation.md` §8.7 |
| `route` with 4+ legs | first leg toward the target | `notation.md` §5.1 principle 8 |
| `DETACHED END` | first and last waypoint on the edge, measurements from `--measure` | `background/notation.md` §8.8 |

## 10. Archi-native export

Optional; do not offer it unasked: see `background/archi-export.md`.
