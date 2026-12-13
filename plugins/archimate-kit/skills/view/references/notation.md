# The notation: vocabulary, spec and layout

> **Numbering.** The route is in `SKILL.md` Step 2; shape, color and icon, relationship ends and theme are in `background/notation.md` (§3, §4, §7). This file holds §2, §5, §5.1, §6, §8 and §9, with their old numbers because scripts and error messages cite them.

## 2. Vocabulary

In the spec, an element type is named **exactly like the Archimate-PlantUML macro** (`Application_Component`, `Strategy_Capability`, ...), so a spec is a one-to-one translation of a PlantUML block. `python3 ../scripts/archimate-view.py --types` gives the full list (types per layer, relationships, alias); an unknown type fails loudly with that list.

- **Junctions are points:** `Junction_And` and `Junction_Or` are a fixed 18px dot (filled = and, hollow = or), with the label below it; a junction with children fails loudly.
- **`Other_Grouping`** is an alias of `Grouping`.
- **`Group` and `Boundary` do not exist:** a frame is layout and belongs in `pos`/`size`, not in the model.

## 5. The spec: model and layout apart

```json
{
  "title": "…", "desc": "…",
  "elements": [
    { "id": "node", "type": "Technology_Node", "label": "Hosting environment",
      "pos": [26, 560], "layout": "column",
      "children": [ { "id": "api", "type": "Application_Component", "label": "Catalog API" } ] }
  ],
  "relations": [ { "from": "node", "to": "api", "type": "serving", "label": "hosting" } ]
}
```

**Model fields:** `id`, `type`, `label`, `children` (= the nesting) and, per relationship, `from`/`to`/`type`/`label`; at the top level `title`, `desc` and the optional `title_suffix` (a short side note next to the title). `_intro` (text) and `_key_points` (list): for `--embed` (procedure §8). **Layout fields:** `pos` and `size` per element, `layout` (`"row"`/`"column"`) and `gap` per container, `route` (waypoints) and `anchor` (label position) per relationship. A relationship `label` may be a list of lines.

`children` creates the nesting; the relationship stays in `relations` and is not drawn as a line. `"nest": true` on that relationship is an optional assertion: the script fails loudly if the target is not a child of the source. Containers size themselves and give siblings the same size (principle 5); `pos`/`size`/`route`/`anchor` override.

### 5.1 Layout discipline

Apply the principles in this order and you will rarely need a `route` override. 1 to 3: direction; 4: legibility; 5: what shares *no* arrow; 6: entry side; 7: reading direction; 8: exit side for a manual `route`.

**1. Keep every arrow in one dimension.** Purely horizontal or purely vertical, no diagonals; better two or three straight legs than one slanted one.

**2. Elements with a vertical arrow between them: centers on one axis.** The generator centers children in their container, so this holds inside nesting too; containers of equal width at the same `x` are the simplest.

**3. Elements with a horizontal arrow between them: let the y-bands overlap.** If one element is too small, stretch it with `size`. If the target is nested, adjust the `pos` of the container, not of the child. If two children of one container must each meet the band of one of two distant targets, stretch the children (`size`), not the `gap`: `gap` leaves the container half empty.

**4. An arrow must be longer than its own label.** The label sits mid-arrow on an opaque label area; if that is bigger than the arrow, the relationship disappears. Remedy: **lengthen** it (inside a container, with `gap`), **wrap** the label as a list of lines `["reads", "pos/route"]` (horizontal arrow; on a vertical one it backfires), or put it **beside** the arrow with `anchor` (vertical arrow). Nested siblings are 15px apart by default: too short for *any* label. `LABEL ON ARROW` checks this; `--measure` shows the margin per arrow.

**5. Also align what shares *no* arrow:** stacked at the same `x`, side by side on the same y-band, flush with the edge that faces the rest of the diagram. **Inside a container, the generator does this itself:** siblings get the size of the widest (`column`) or tallest (`row`). Exceptions: a child with its own `size`, a junction, and a container in which **one child has its own `pos`** (a hand-placed 2D grid, §8: then you align).

**6. Do not let an arrow enter a nested box from above.** The container label sits on the left of the **header band** and the child is centered, so an arrow from above runs through the text; the other sides are free. Flip the stack (source *below* the target), make the arrow horizontal, or widen the container with `size` and give the child a `pos` in the right half (the label runs to `x + 13 + label width`). Header band: 29.5px for a one-line label, 43 for two, 56.5 for three.

**7. Put the consumer on the left when the diagram is about exposure.** Consumption then reads from left to right, with increasing nesting depth. Arrows that then point against the reading direction are not wrong (a `Serving` toward the consumer is always correct). If a flow carries a **call** (label «request/reply»), turn it to the direction of the call: mirroring is a model check.

**8. Choose the exit side of a manual `route` by the number of legs.** If the target is to the lower left, leaving along the right edge costs four legs and along the bottom edge three: count them before you choose the first waypoint, and let the first leg point toward the target. `--validate` gives the number of legs.

**No portrait.** Height ≤ width: a portrait diagram runs off vertically in a document. Lay out a chain as a band from left to right (landscape tip) and parallel branches as stacked lanes; fold for legibility (text size), not for aspect ratio. An arrow that must leave a **vertical stack sideways** stays an L through a free gutter: expect one per diagram and choose the gutter on purpose.

## 6. What the script enforces

Calls: `python3 ../scripts/archimate-view.py` with `spec.json out.svg`, `--validate`, `--measure[=id1,id2]`, `--chain`, `--legend` or `--types`.

**Hard:** a nesting outside the nesting table, without a relationship in the spec, or in the wrong direction; `nest: true` without a child; a `(Type)` suffix in a label; an unknown element or relationship type. **Soft:** labels that probably overflow their box and arrows that are **not in one dimension** (`14/15 straight lines`): a signal, not an error.

`--measure` never fails and gives the **dimensions**: per element the computed box (`x`, `y`, `w`, `h`, header band height, parent), per relationship the arrow length against its label area, and per bend how much overlap is missing for a straight line (the router's 16px threshold).

The script does not check whether a relationship between two types may exist in the metamodel (language source: *Mastering ArchiMate 3.2*).

## 8. Limitations

- **No text measurement.** Label width is an estimate per character, deliberately generous; `size` is the override.
- **A bare spec gets a 2D layout.** If the spec carries no layout field anywhere (`pos`, `size`, `layout`, `gap`, `width`, `route`, `anchor`) and at least one line, the generator lays out roots and children in 2D itself: minimizing findings first, then bends and lines over a container header, and keeping it at most 1400px wide. Lines on the same side of a box each get their own port. `--pin-layout` writes that layout into the spec as `pos`/`size`, and the rerouted lines as `route`. With a single layout field, the next point applies.
- **Auto-layout is one `row` or one `column` per container.** If a container needs a **2D grid**, as every component with more than three children that each need their own arrow band does, give each child a `pos` and the container a `size`, and align them by hand: that is the real cost per diagram. To make the SVG route faster, work on the *placement*, not on the routing.
- **Routing is simple:** orthogonal L/Z routes without crossing minimization. If a route falls on a box, pass `route`: the **whole path**, whose first and last points snap to the nearest edge of source and target (`DETACHED END`: take the dimensions from `--measure`). Waypoints count toward the canvas size and belong to the current box dimensions: if a box changes, review them.
- **Count crossings, do not estimate them,** nor the other geometry errors outside `--validate`: `--check-geometry` counts them all at once (crossings, line through box, overlap, header band, protrusion, labels over arrow or element, `route` detached from element, close parallel lines). Run it before you call a layout "clean".
- **Header band, `size` and close parallel lines.** A manual `pos` skips the header band (29.5px for a one-line label), and a container with its own `size` does not grow along (`IN HEADER BAND`, `OUTSIDE PARENT`). Two lanes less than 20px apart over more than 16px of length never cross but coincide (`CLOSE PARALLEL`); which lane moves aside is your call.

## 9. Examples

`examples/` holds two complete specs with their diagrams.
