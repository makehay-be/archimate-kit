# layout-and-svg-rendering Specification

## Purpose
The generator `archimate-view.py` lays out a JSON spec as a standalone SVG: it computes the size and position of each element, routes the relationships orthogonally or snaps a manual route to the element edge, and draws the result. `--measure` reports the computed geometry, and `--library` draws the notation diagram.

## Requirements

### Requirement: Root elements follow the layout direction
If a spec has a layout field or no line at all, the generator SHALL place the root elements side by side (`layout` is `"row"`, the default) or one below the other (`"column"`), `ROOT_GAP` apart or the spec's `gap`, starting `MARGIN` from the left and `TITLE_H` from the top of the canvas.

#### Scenario: Row is the default
- **WHEN** a spec has two root elements `a` and `b` (Application_Component, labels `a` and `b`), with no `pos`, `size` or `layout`, and `python3 archimate-view.py spec.json --measure` runs
- **THEN** the report shows `a` at x=26, y=42 and `b` at x=190, y=42, both 134 wide and 46 high

#### Scenario: Column stacks the roots
- **WHEN** the same spec gets `"layout": "column"` and `--measure` runs
- **THEN** `b` is at x=26, y=118

#### Scenario: Gap on the spec
- **WHEN** the same spec gets `"gap": 60` and `--measure` runs
- **THEN** `b` is at x=220, y=42

### Requirement: A container grows around its children
The generator SHALL grow a container around its children: `PADDING` around them, and above them a `header_band` (`HEADER_TOP`, `LINE_H` per label line, `HEADER_BOTTOM`). An element with its own `size` SHALL get exactly that size; a container with `size` SHALL then not grow around its children, nor SHALL a container grow around a child with its own `pos` (it still reserves the child's size in its flow, but not its position), and `--measure` SHALL show `size` in the `pinned` column.

#### Scenario: One label line
- **WHEN** container `c` (Application_Component, label `Tiny`) has one child `a` (Application_Function) and `--measure` runs
- **THEN** the report shows a header band of 29.5 for `c` and y=72 for `a` (container at y=42)

#### Scenario: Two label lines
- **WHEN** the label of `c` is `Aaaaa bbbbb ccccc ddddd eeeee fffff ggggg`, so it wraps onto two lines
- **THEN** the report shows a header band of 43.0 for `c` and y=85 for `a`

#### Scenario: Container with size
- **WHEN** container `c` has `"size": [200, 60]` and a child `a` (with `assignment c → a`) that is 46 high at y=72, and `--measure` runs
- **THEN** the report shows `c   Application_Component  26  42  200  60    29.5  —       size`

#### Scenario: Child with pos
- **WHEN** container `c` (label `Tiny`) has a child `a` with `"pos": [300, 200]`, with `assignment c → a`, and `--measure` runs
- **THEN** the report shows `c   Application_Component   26   42  160  88    29.5  —       —` and `a   Application_Function   300  200  134  46       —  c       pos`

### Requirement: Siblings in a container get the same size
The generator SHALL bring siblings in a container to the size of the widest sibling (column) or the tallest sibling (row), so their edges line up, unless a sibling has its own `size`, a sibling has its own `pos`, or the element is a junction.

#### Scenario: A column evens out the widths
- **WHEN** container `c` in a column (the default) has three children `a` (label `a`), `b` (label `Far more verbose name than b`) and `d` (label `d`), with no `pos` or `size`
- **THEN** `--measure` shows all three with width 212 at x=39

#### Scenario: A row evens out the heights
- **WHEN** `c` has `"layout": "row"` and `b` has a label of thirteen five-letter words (`Aaaaa bbbbb … mmmmm`)
- **THEN** `a`, `b` and `d` are all 72 high, with their own widths of 134, 193 and 134

#### Scenario: A size of its own is left alone
- **WHEN** in the column spec above only `a` gets `"size": [150, 46]`
- **THEN** `a` stays 150 wide, and `b` and `d` become 212 wide

#### Scenario: One child with pos stops the size matching
- **WHEN** in the column spec above `d` gets `"pos": [60, 200]`
- **THEN** `a` and `d` stay 134 wide and `b` 212 wide

#### Scenario: A junction is never stretched
- **WHEN** `c` has a child `j` of type Junction_And next to two ordinary children
- **THEN** `j` stays 18x18 and the ordinary children get the same size

### Requirement: An automatic line is straight when the overlap is large enough
The generator SHALL draw an automatically routed relationship as one straight line through the middle of the overlap as soon as the two elements overlap by more than the router's alignment threshold `ALIGN_MIN` on the x axis (vertical line) or the y axis (horizontal line), and otherwise as an L route with two legs: horizontal out of the source, vertical into the target.

#### Scenario: A 17px y overlap gives one leg
- **WHEN** `a` (pos [26,42], size [100,40]) and `b` (pos [326,65], size [100,40]) share a `flow` and the SVG is generated
- **THEN** the SVG contains `<polyline class="ln" points="126,74 326,74" …/>` and `--measure` shows `legs` 1 for `a → b`

#### Scenario: A 16px y overlap gives an L route
- **WHEN** `b` is at pos [326,66]
- **THEN** the SVG contains `points="126,62 376,62 376,66"`, `--measure` shows 2 legs, and `--validate` reports `BENT        a → b (2 legs)` on stderr with exit 0

#### Scenario: Vertical overlap
- **WHEN** `a` (pos [26,42], size [100,40]) has a `serving` to `b` (pos [60,200], size [100,40])
- **THEN** the SVG contains `points="93,82 93,200"`

### Requirement: A manual route snaps to the element edge
The generator SHALL draw a relationship with a `route` through the given waypoints, snapping the first point to the nearest edge of the source and the last point to the nearest edge of the target; the waypoints in between stay unchanged.

#### Scenario: Endpoints next to the edge
- **WHEN** `a` (pos [26,42], size [100,40]) and `b` (pos [26,300], size [100,40]) share a `flow` with `"route": [[140,62],[300,62],[300,320],[140,320]]`
- **THEN** the SVG contains `points="126,62 300,62 300,320 126,320"`

#### Scenario: Endpoints inside the element
- **WHEN** the same relationship gets `"route": [[120,50],[300,50],[300,310],[120,310]]`, with the first and last points inside `a` and `b`
- **THEN** the SVG contains `points="126,50 300,50 300,310 126,310"`

#### Scenario: A two-point route
- **WHEN** a `flow` from an element at pos [1300,123] (size [180,60]) to an element at pos [40,400] (size [180,60]) has `"route": [[1400,34],[60,34]]`
- **THEN** the SVG contains `points="1400,123 60,400"` and does not contain `1400,34 60,34`

#### Scenario: Regression test
- **WHEN** `python3 test_route_snap.py` runs
- **THEN** the output is `3 test(s) passed` and the exit code is 0

### Requirement: Nesting is drawn as a frame, not as a line
The generator SHALL NOT draw a relationship shown as nesting as a line (`nesting/no-line-when-nested`): the child sits inside the frame of its container, and only the other relationships become a `<polyline class="ln"`.

#### Scenario: The generator-chain example
- **WHEN** `python3 archimate-view.py generator-chain.json out.svg` runs on the bundled example spec with 21 relationships
- **THEN** `out.svg` contains 10 `<polyline class="ln"`, and the 11 nesting relationships draw nothing

### Requirement: Line style follows the relationship type
The generator SHALL give each drawn line the dash pattern and end markers of its relationship type (eleven relationship types), because in ArchiMate the line ends carry the meaning.

#### Scenario: Flow, composition, realization and association
- **WHEN** four lines of type `flow`, `composition`, `realization` and `association` are drawn
- **THEN** `flow` has `stroke-dasharray="7 5"` with `marker-end="url(#amk-arrow-filled)"`, `composition` has `marker-start="url(#amk-diamond-filled)"` with no dash pattern, `realization` has `stroke-dasharray="2 4"` with `marker-end="url(#amk-triangle-open)"`, and `association` has no dash pattern and no markers

### Requirement: A relationship label sits on the line or at its anchor
The generator SHALL draw a relationship label as text on an opaque area (`fill="#FCFCFA"`, `opacity="0.92"`) of the size `rel_label_size` gives: the estimated text width times `REL_CHAR_SCALE` plus `REL_PAD_W`, by `REL_LINE_H` per line plus `REL_PAD_H`. The area SHALL be centered on the middle of the longest segment, or on `anchor` if the spec gives one; a label given as a list of strings becomes several lines.

#### Scenario: One line on the longest segment
- **WHEN** the horizontal `flow` from x=126 to x=326 at y=74 has the label `serves`
- **THEN** the SVG contains `<rect x="204" y="65.2" width="43" height="16.5" …/>` and `<text class="rel" x="226" y="77.8" text-anchor="middle">serves</text>`

#### Scenario: Label as a list
- **WHEN** the label is `["serves", "all"]`
- **THEN** there are two `<text class="rel"` lines (y=71.5 and y=84.0), and the area is 29.0 high

#### Scenario: A custom anchor
- **WHEN** the relationship with label `["serves", "all"]` gets `"anchor": [226, 40]`
- **THEN** the label area sits at y=25.5 (29.0 high), so it is centered on (226,40)

### Requirement: Element shape and color follow the type
The generator SHALL draw each element with the shape and layer color of its type: square corners for active structure, a stadium for a service, an octagon for motivation, and a junction as a dot with its label below. The types with shape `process` in the notation data (behavior, Strategy_Capability and related types, Implementation_WorkPackage) SHALL get corners `rx="6"`; Business_Object, Business_Contract and Application_DataObject a header bar above the label; and Grouping a dashed line.

#### Scenario: Shape and color per type
- **WHEN** elements of type Application_Component, Business_Service, Motivation_Goal, Junction_And and Junction_Or are drawn
- **THEN** the component is a `<rect … rx="2" fill="#B5FFFF" stroke="#3D9797"/>`, the service a `<rect … rx="11" fill="#FFFFB5" stroke="#A3A339"/>`, the goal a `<path>` with `fill="#CCCCFF"`, the And junction a filled circle with r=9, and the Or junction a circle with r=9 and `fill="#FCFCFA"`

#### Scenario: The label of a junction sits below the dot
- **WHEN** a Junction_And as the only root element (so at x=26, y=42) has the label `and`
- **THEN** `<text class="lbl" x="35.0" y="72.0" text-anchor="middle">and</text>` sits below the dot, which extends to y=60

#### Scenario: Process, data object and grouping
- **WHEN** a row with Application_DataObject `d` (label `Data`), Business_Process `p` and Grouping `g` is rendered
- **THEN** the SVG contains `<rect x="190" y="42" width="134" height="46" rx="6" fill="#FFFFB5"`, the header bar `<path d="M26,65 L160,65" stroke="#3D9797" stroke-width="1"/>` with `<text class="lbl" x="39" y="84.5">Data</text>`, and for `g` `rx="3" fill="#F2F2EF" stroke="#8C8A82" stroke-width="1.3" stroke-dasharray="6 4"`

### Requirement: The canvas grows to fit everything drawn
The generator SHALL make the canvas large enough to fit all elements, all manual `route` waypoints, all `anchor` points, each relationship label as drawn, each label below a junction, and the estimated width of the title line, plus `MARGIN`; `width` acts as a minimum width, and a non-empty `footer` adds a footer line and `FOOTER_H` of height.

#### Scenario: Canvas around the elements
- **WHEN** two elements at pos [26,42] and [26,100] (both size [100,40]) and one line are drawn, in a spec with `"title": "t"`
- **THEN** the SVG has `viewBox="0 0 152 166"`

#### Scenario: Waypoint outside the elements
- **WHEN** the line has `"route": [[900, 62], [900, 700]]`
- **THEN** the SVG has `viewBox="0 0 926 726"`

#### Scenario: Anchor outside the elements
- **WHEN** the line has the label `x` and `"anchor": [500, 400]`
- **THEN** the SVG has `viewBox="0 0 533 434"`: the label area around the anchor point counts

#### Scenario: Minimum width and footer line
- **WHEN** the first spec gets `"width": 800` and `"footer": "footer line"`
- **THEN** the SVG has `viewBox="0 0 800 196"` and contains `<text class="ftr" x="26" y="183">footer line</text>`

#### Scenario: A wide title
- **WHEN** the first spec gets the title `A title that is very much wider than both elements`
- **THEN** the SVG has `viewBox="0 0 528 166"`

#### Scenario: A relationship label wider than the elements
- **WHEN** the line of the first spec has the label `a label wider than the box it spans`, without `anchor`
- **THEN** the SVG has `viewBox="0 0 208 166"`

#### Scenario: A junction label
- **WHEN** the second element is a `Junction_And` at pos [60,100] with the label `one long junction-text`
- **THEN** the SVG has `viewBox="0 0 165 160"`, compared with `viewBox="0 0 152 144"` without the label

### Requirement: Every diagram draws its own light, self-contained background
The generator SHALL draw its own light background (`#FCFCFA` with border `#E7E5DD`) in every SVG and include no dark variant, script, or external reference, so the diagram looks the same in every theme and on every device.

#### Scenario: No dark mode and no external reference
- **WHEN** an SVG is generated from `generator-chain.json`
- **THEN** it contains `<rect x="1" y="1" … fill="#FCFCFA" stroke="#E7E5DD"/>`, no `@media`, `<script`, `<image` or `href`, and `http://www.w3.org/2000/svg` is the only URL

### Requirement: Title and description appear in the image and in the accessibility text
The generator SHALL draw `title` as `<title>` and as the visible title (default `ArchiMate view`), `desc` as `<desc>`, and an optional `title_suffix` in regular weight to the right of the title, on the same line. The `<svg>` element SHALL carry `role="img"` and `aria-labelledby="t d"`, and the SVG SHALL always contain a `<desc id="d">`, empty if the spec has no `desc`.

#### Scenario: Title with suffix
- **WHEN** a spec has `"title": "Title"` and `"title_suffix": "by design, no x"`
- **THEN** the SVG contains `<title id="t">Title</title>`, `<text class="ttl" x="26" y="27">Title</text>` and `<text class="ttl-suffix" x="74" y="27">by design, no x</text>`

#### Scenario: Without a title
- **WHEN** a spec has no `title`
- **THEN** the SVG contains `<title id="t">ArchiMate view</title>` and no `ttl-suffix` text

#### Scenario: Spec without desc
- **WHEN** a spec without `desc` is rendered
- **THEN** the `<svg>` element carries `role="img" aria-labelledby="t d"` and the SVG contains `<desc id="d"></desc>`

### Requirement: The generator writes the SVG and reports what it drew
When run as `python3 archimate-view.py spec.json out.svg`, the generator SHALL write the SVG to `out.svg` and print one summary line; without a target file it SHALL write the SVG to stdout. Without arguments it draws a built-in demo spec.

#### Scenario: To a file
- **WHEN** `python3 archimate-view.py generator-chain.json out.svg` runs
- **THEN** the output is `out.svg written — 935x774, 18 elements, 11 nestings, 10 lines` and the exit code is 0

#### Scenario: To stdout
- **WHEN** `python3 archimate-view.py generator-chain.json` runs without a target file
- **THEN** stdout holds the full SVG, with no summary line

#### Scenario: Demo spec
- **WHEN** `python3 archimate-view.py out.svg` runs (no `.json` argument)
- **THEN** the output is `out.svg written — 449x199, 5 elements, 3 nestings, 1 line`

#### Scenario: Invalid spec
- **WHEN** the spec contains an unknown element type
- **THEN** stderr shows `ERROR`, the exit code is 2, and no file is written

### Requirement: --measure shows the computed box of each element
With `--measure` the generator SHALL show a table `elements (N)` that lists, for each element, its id, type, x, y, width, height, header band, parent, and which dimensions the spec pins itself (`pos`, `size`), sorted by x and then y.

#### Scenario: A pos in the pinned column
- **WHEN** `--measure` runs on a spec in which one child has `"pos": [60, 200]`
- **THEN** the output starts with `elements (4) — computed box, sorted by x then y`, with the column headers `id type x y w h header parent pinned`, and that child shows `pos` in the `pinned` column

### Requirement: --measure weighs the arrow length against the label area
With `--measure` the generator SHALL show, for each drawn relationship, the arrow length, the label area, and the margin, with the verdict `LABEL ON ARROW` for a margin of 0 or less, `tight` for a margin below `TIGHT_MARGIN`, and `ok` otherwise.

#### Scenario: Three arrows of 60, 76 and 100px
- **WHEN** three horizontal `flow` relationships with the label `xxxxxxxxxx` (label area 66x16) have arrows of 60, 76 and 100px
- **THEN** `--measure` shows the margins `-6`, `+10` and `+34` with the verdicts `LABEL ON ARROW`, `tight` and `ok`

### Requirement: --measure explains why a route bends
With `--measure` the generator SHALL show, under `bend diagnosis`, for each route with more than one leg, the x and y overlap in pixels and how far it falls short of enough overlap on one axis; for a manual `route` it calls the bend an intentional choice.

#### Scenario: Just too little overlap
- **WHEN** `a` (pos [26,42], size [100,40]) and `b` (pos [326,66], size [100,40]) share a `flow` and `--measure` runs
- **THEN** the output shows `a → b: x overlap none (200px apart) · y overlap 16px. Closest is the y axis: ~1px short.`

#### Scenario: Manual route
- **WHEN** a relationship has a `route` with three legs
- **THEN** `--measure` shows `a → b: manual `route` — an intentional choice, not an alignment problem.` and `(manual)` appears in the `direction` column

### Requirement: --measure previews lines through boxes and labels over elements
With `--measure` the generator SHALL show the line-through-box and label-over-element findings that would make the separate check fail hard, each under its own heading with the count.

#### Scenario: The order-process example
- **WHEN** `python3 archimate-view.py order-process.json --measure` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** the output contains `lines through boxes (10)` and `labels over elements (2)`, and the first heading lists, among others, `webshop → goal  through  sales — horizontal lane at y=93; sales spans 42–130 → 38px up`

### Requirement: --measure is a report, not a check
With `--measure` the generator SHALL only report: the exit code is 0, even when there are findings, and no file is written; exit code 2 occurs only for an error in the spec or for an unknown or empty id in `--measure=<ids>`.

#### Scenario: Findings do not block
- **WHEN** `python3 archimate-view.py order-process.json --measure` runs
- **THEN** the exit code is 0

#### Scenario: A target file is ignored
- **WHEN** `python3 archimate-view.py spec.json nope.svg --measure` runs
- **THEN** the report is shown and `nope.svg` does not exist

#### Scenario: Error in the spec
- **WHEN** the spec contains an unknown element type
- **THEN** stderr shows `ERROR` and the exit code is 2

#### Scenario: An unknown id
- **WHEN** `python3 archimate-view.py order-process.json --measure=nosuchid` runs
- **THEN** the exit code is 2 and stderr starts with `ERROR       command line:`, followed by a message that contains `unknown element id` and `'nosuchid'`
- **AND** stdout is empty

#### Scenario: An empty id
- **WHEN** `python3 archimate-view.py order-process.json --measure=` runs
- **THEN** the exit code is 2 and stderr starts with `ERROR       command line:`

### Requirement: --library draws all types and relationships
With `--library` the generator SHALL draw one overview diagram, straight from the type table and the relationship table: all 63 element types grouped by layer, each with its macro name, and all 11 relationship lines.

#### Scenario: To a file
- **WHEN** `python3 archimate-view.py --library out.svg` runs
- **THEN** the output is `out.svg written — 1014x1434, 63 types (1 alias), 11 relationship types` and the exit code is 0

#### Scenario: Contents of the diagram
- **WHEN** the diagram has been written
- **THEN** it contains 63 `<text class="macro"` lines, 11 `<polyline class="ln"`, and layer headings such as `Application — 9 types` and `Relationships — 11 line types; the ends carry the meaning`, and the alias `Other_Grouping` does not appear on its own

#### Scenario: Without a path
- **WHEN** `python3 archimate-view.py --library` runs without a file name
- **THEN** the SVG is on stdout

### Requirement: --measure=<ids> limits the report to the named elements
With `--measure=id1,id2` the generator SHALL show only the lines of the measure report that involve at least one of those elements: as a box, as the start or end of a drawn relationship, or as a box that a line runs through or a label runs over. The headings then read `K of N`, a section with no lines left is dropped, and without `=ids` the report stays unchanged.

#### Scenario: Two elements of the order process
- **WHEN** `python3 archimate-view.py order-process.json --measure=order,db` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** stdout starts with `elements (2 of 15) — computed box, sorted by x then y`, followed by two rows, `order` before `db`
- **AND** the headings `drawn relationships (1 of 7)`, `bend diagnosis (1 of 1)` and `lines through boxes (2 of 10)` are present
- **AND** the heading `labels over elements` does not appear
- **AND** stdout is under 1.6 KB, against more than 4 KB for the full report

#### Scenario: Without ids the report stays complete
- **WHEN** `python3 archimate-view.py order-process.json --measure` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** stdout starts with `elements (15) — computed box, sorted by x then y` and contains `lines through boxes (10)` and `labels over elements (2)`

#### Scenario: An element that a line crosses in a line-through-box line
- **WHEN** `--measure=stock_app` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** `lines through boxes (2 of 10)` lists the lines in which a line crosses `stock_app`, such as `payment → webshop  through  stock_app` and `order → db  through  stock_app`
- **AND** the exit code is 0

### Requirement: A bare spec with lines gets a 2D layout
If a spec has no layout field anywhere (`pos`, `size`, `layout`, `gap`, `width`, `route`, `anchor`) and at least one line, the generator SHALL lay out the roots and the children of each container in 2D, ranking layouts by `_cost`: findings of the geometry check first, then bent lines and lines over a container header, then width beyond `MAX_WIDTH`, and last the canvas size. The search SHALL be deterministic (a fixed seed and a fixed budget in layouts, no clock): the same spec gives the same SVG.

#### Scenario: The median bench spec
- **WHEN** `python3 archimate-view.py benchmarks/bench-median.json --check-geometry` runs
- **THEN** the output starts with `bench-median.json: 18 segments · 0 crossings · 0 lines through boxes`, the summary line ends with `0 parallel lines too close`, and the exit code is 0
- **AND** `--chain` on the same spec starts with `chain bench-median.json · 20 elements · 14 lines · 1621x761`

#### Scenario: One layout field keeps the 1D layout
- **WHEN** `order-process.json` gets `"layout": "row"` and `archimate-view.py --check-geometry` runs on it
- **THEN** the output starts with `order-process.json: 8 segments · 0 crossings · 10 lines through boxes`, as before the 2D layout

#### Scenario: Deterministic
- **WHEN** `archimate-view.py benchmarks/bench-median.json` writes an SVG twice
- **THEN** both files are byte-identical, also under a different `PYTHONHASHSEED`

#### Scenario: Specs an agent wrote from text
- **WHEN** `python3 benchmarks/bench.py benchmarks/agentspecs/*.json` runs
- **THEN** the `Baseline` table shows, for `bare`, 2 for `agent-25`, 1 each for `agent-16`, `agent-23` and `agent-26`, and 0 for the other 22

#### Scenario: A line around a box
- **WHEN** `python3 archimate-view.py --check-geometry` runs on the bare `benchmarks/agentspecs/agent-16.json`
- **THEN** the summary line counts `0 crossings` and `1 line through a box`, and the exit code is 1
- **AND** with `AUTO_REROUTE_ROUNDS` at 0 it counts `2 crossings` and `0 lines through boxes`

#### Scenario: A line that skips a layer
- **WHEN** `python3 archimate-view.py --check-geometry` runs on the bare `benchmarks/agentspecs/agent-04.json`, where the line `plan → trk` skips a layer
- **THEN** the summary line counts `0 lines through boxes` and `0 crossings`, and the exit code is 0

### Requirement: --pin-layout writes the 2D layout into the spec
`archimate-view.py spec.json [target.json] --pin-layout` SHALL write the 2D layout of a bare spec as `pos` and `size` on each element, and as `route` on each line that port spreading or rerouting moved, to `target.json` or stdout, leaving the other keys unchanged. The pinned spec SHALL render byte-identical to the bare one. A spec without a 2D layout SHALL print a line `nothing to pin — …` that names its layout fields, write nothing, and exit 0.

#### Scenario: Pinning to a target path
- **WHEN** `python3 archimate-view.py benchmarks/bench-median.json pinned.json --pin-layout` runs
- **THEN** stdout is `pinned.json written — 20 elements pinned with pos and size, 6 relationships with route`, and every element in `pinned.json` has a `pos` and a `size`
- **AND** exactly 6 relationships in `pinned.json` have a `route`, and no relationship has a key that starts with `_`
- **AND** the SVG of `pinned.json` is byte-identical to that of `bench-median.json`

#### Scenario: Nothing to pin
- **WHEN** `python3 archimate-view.py generator-chain.json --pin-layout` runs
- **THEN** stdout is `nothing to pin — the spec already has layout fields (pos, size, gap, anchor)` and the exit code is 0

### Requirement: Lines on the same side of an element each get their own port
After the 2D layout, the generator SHALL give each line end on the same side of an element its own port, ordered by the angle to the element at the other end and spread evenly, at least `AUTO_PORT_SPACING` apart while the side has room and never closer than `PORT_CORNER` to a corner. A straight line SHALL stay straight, in a lane `LANE_INSET` from the ends of the range both elements share. An L route SHALL run mirrored (vertical first) when that touches fewer boxes or container headers.

#### Scenario: The median bench spec
- **WHEN** the bare `benchmarks/bench-median.json` is laid out
- **THEN** no two line ends on the same side of one element are closer than 22px
- **AND** the geometry check has 0 `CLOSE PARALLEL` lines

#### Scenario: Finished specs stay the same
- **WHEN** `archimate-view.py` writes an SVG for `generator-chain.json`, `workflow.json` or a diagram in `docs/`
- **THEN** it is byte-identical to the bundled SVG next to the spec, and it draws every element and every line in the same place as before port spreading

### Requirement: --measure shows lines over a container header as a soft warning
`--measure` SHALL show a section `line over container header (N)` when a line runs over the label text or the icon of a container that is an ancestor of its source or target, with one line per hit: `  <from> → <to>  over the header of  <container>`. It is a soft warning: it does not count in `findings(spec)` of `archimate-view.py --check-geometry` and changes no exit code. The 2D layout SHALL weigh it as heavily as a bent line. Without hits, the section SHALL be absent.

#### Scenario: Three hits in the generator chain
- **WHEN** `python3 ../../scripts/archimate-view.py generator-chain.json --measure` runs from `plugins/archimate-kit/skills/view/references/examples`
- **THEN** there is a line `line over container header (3) — soft: the line runs over the label text or the icon of a container it enters or leaves`, followed by `  validate → req  over the header of  gen`, `  validate → req  over the header of  node` and `  modeling → spec  over the header of  architect`
- **AND** `archimate-view.py generator-chain.json --check-geometry` still gives 0 findings and exit 0

#### Scenario: No hits
- **WHEN** `--measure` runs on `workflow.json`
- **THEN** the text `line over container header` does not appear in the output

### Requirement: A leaf has a minimum size and grows with its label
An element without children and without its own `size` SHALL be at least `MIN_W` wide and `MIN_H` high. Its label SHALL wrap at `MAX_TEXT_W` of estimated text width (`WIDTH_PER_CHAR` per character); the box SHALL be as high as its label lines, `LINE_H` each, plus `LEAF_PAD_Y` above and below, once that exceeds `MIN_H`. A word wider than the wrap width on its own SHALL stay on one line and make the box wider.

#### Scenario: Empty, long and unbreakable labels
- **WHEN** a spec with `"layout": "row"` has three components: `a` with the label `WarehouseInventoryReconciliationEngine`, `b` with the eleven words `one two three four five six seven eight nine ten eleven`, and `c` with an empty label, and `python3 archimate-view.py spec.json --measure` runs
- **THEN** the report shows `a   Application_Component   26  42  288  46`, `b   Application_Component  344  42  199  58` and `c   Application_Component  574  42  134  46`

#### Scenario: A second line still fits the minimum height
- **WHEN** a spec with `"layout": "row"` has four components with one, two, three and four label lines (`one`; `one two three four five six seven`; eleven words; sixteen words) and `--measure` runs
- **THEN** the report shows them 46, 46, 58 and 72 high: `a   Application_Component   26  42  134  46`, `b   Application_Component  190  42  193  46`, `c   Application_Component  413  42  199  58` and `d   Application_Component  642  42  199  72`

### Requirement: A container is at least as wide as its label
A container without its own `size` SHALL be at least as wide as its label, which wraps at `MAX_TEXT_W` or at the inner width minus `ICON_SPACE`, whichever is wider. If the label makes the container wider than its children, the generator SHALL center the children horizontally.

#### Scenario: A long container label above one child
- **WHEN** container `c` (Application_Component) with the label `A very long container name that is wider than its child` has one child `a` (Application_Function, label `a`), with `assignment c → a`, and `--measure` runs
- **THEN** the report shows `c   Application_Component  26  42  212  116    56.5` and `a   Application_Function   65  98  134   46`

### Requirement: gap on an element sets the space between its children
`gap` on an element SHALL set the space between its children in pixels; without `gap`, that space SHALL be `GAP`.

#### Scenario: Default and custom gap
- **WHEN** container `c` in a column has the children `a` and `b` (Application_Function), with `assignment c → a` and `c → b`, and `--measure` runs
- **THEN** `b` is at y=132 (`b   Application_Function   39  132  134   46`)
- **AND** `b` is at y=168 when `c` has `"gap": 50`

### Requirement: pos is an absolute canvas coordinate, also for a child
`pos` SHALL be the top-left corner of an element on the canvas, not relative to its container, also for a nested child. `--measure` SHALL show `pos` in the `pinned` column.

#### Scenario: Child with pos
- **WHEN** container `c` has the children `a` with `"pos": [600, 400]` and `b` without `pos`, with `assignment c → a` and `c → b` and `"layout": "row"` on the spec, and `--measure` runs
- **THEN** the report shows `a   Application_Function   600  400  134   46       —  c       pos`

### Requirement: The 2D layout gives the leaves of one layer the same size
In the 2D layout the generator SHALL give the elements without children in the same layer the same size along the layer axis, so their edges line up; containers and junctions SHALL keep their own size.

#### Scenario: Three leaves in one column
- **WHEN** a bare spec has the components `a`, `b` (label `Far more verbose name than the element here`) and `c`, with the flows `a → b` and `a → c`, and `--measure` runs
- **THEN** `b`, `a` and `c` are all 213 wide at x=26 (`a   Application_Component  26  118  213  46`)

### Requirement: --pin-layout without lines leaves the generated layout as is
`--pin-layout` on a bare spec without a single line SHALL pin nothing, leave the spec unchanged, and print one line on stdout, with exit 0.

#### Scenario: Nesting only
- **WHEN** a bare spec has only a container with one nested child and `python3 archimate-view.py spec.json --pin-layout` runs
- **THEN** the exit code is 0 and stdout is `nothing to pin — the spec has no lines; the generated layout stays`

### Requirement: Text in the SVG is XML-escaped
The generator SHALL write `&`, `<` and `>` in the title, description and labels as XML entities, so the SVG stays well-formed.

#### Scenario: Title and label with special characters
- **WHEN** a spec has `"title": "A & B <x>"` and a component with the label `R&D <team>`, and `python3 archimate-view.py spec.json s.svg` runs
- **THEN** `s.svg` contains `<title id="t">A &amp; B &lt;x&gt;</title>` and `<text class="lbl" x="39" y="68.8">R&amp;D &lt;team&gt;</text>`

### Requirement: Every element except a junction carries a stereotype icon
The generator SHALL draw the stereotype icon of each element's type in the element's top-right corner, as `<g fill="none" stroke="#1A1A1A" stroke-width="1.15">`; a junction SHALL get no icon.

#### Scenario: Component next to a junction
- **WHEN** a row with an Application_Component and a Junction_And is rendered
- **THEN** the SVG contains exactly one `<g fill="none" stroke="#1A1A1A" stroke-width="1.15">`

### Requirement: A container label sits in bold at the top, a leaf label in the middle
The label of a container SHALL sit in its header band with class `hdr` (`HEADER_FONT`, bold); the label of a leaf SHALL sit vertically centered with class `lbl` (`LABEL_FONT`), `PADDING` from the left edge. All text SHALL use the system font `ui-sans-serif, system-ui, …`, and a line SHALL use the class `ln` (`#5A5A5A`, 1.4px).

#### Scenario: Container with a tall leaf
- **WHEN** container `c` (Application_Component, label `Tiny`, at y=42) has one child `a` (Application_Function) with the label `One item` and `"size": [134, 100]`, with `assignment c → a`, and is rendered
- **THEN** the SVG contains `<text class="hdr" x="39" y="63.5">Tiny</text>` and `<text class="lbl" x="52" y="125.3">One item</text>`
- **AND** the style contains `.ln{stroke:#5A5A5A;stroke-width:1.4;fill:none;}`

### Requirement: --measure reports a bend without near alignment
If the two elements of a bent line are not near each other on either axis, the bend diagnosis of `--measure` SHALL name both distances and say that no axis comes close, without a remedy in pixels.

#### Scenario: Far apart
- **WHEN** `a` is at `[26, 42]` and `b` at `[400, 300]`, both 100x40, with a flow `a → b`, and `--measure` runs
- **THEN** the bend diagnosis contains `a → b: x overlap none (274px apart) · y overlap none (218px apart). Neither axis comes close`

### Requirement: The library diagram has a fixed title and footer
`--library` SHALL give the diagram the title `Notation library — <n> ArchiMate 3.2 element types and <m> relationship types`, a description in `<desc>`, and a footer that says the diagram comes from the notation data.

#### Scenario: Library diagram
- **WHEN** `python3 archimate-view.py --library lib.svg` runs
- **THEN** `lib.svg` contains `<title id="t">Notation library — 63 ArchiMate 3.2 element types and 11 relationship types</title>`
- **AND** the footer starts with `Generated with archimate-view.py --library, straight from the notation data`

### Requirement: --measure suggests no pixels for a layout the generator chose
On a bare spec, `--measure` SHALL show `—` in the `pinned` column and, for a bend in the 2D layout, give no remedy in pixels but suggest `--pin-layout` first. If the two boxes of a bent line overlap, the bend diagnosis SHALL say so instead of pointing to an axis.

#### Scenario: A bare spec
- **WHEN** `python3 archimate-view.py benchmarks/bench-median.json --measure` runs
- **THEN** the `pinned` column shows `—` for every element
- **AND** the bend diagnosis contains `` e7 → e10: laid out by the generator, which already weighed this bend against the other findings. The spec is bare: run `--pin-layout` first, then move things. ``

#### Scenario: Overlapping boxes
- **WHEN** `a` (Application_Component, pos [26,42]) and `b` (Application_Service, pos [60,60]) share a `serving` and `--measure` runs
- **THEN** the bend diagnosis contains `a → b: x overlap 100px (enough) · y overlap 28px (enough). The two boxes overlap each other, so no straight line fits between them: move them apart (OVERLAP).`

### Requirement: A shifted port keeps its distance and its box count
A port at the top of a nested element that shifts beside an ancestor's label text or icon SHALL stay at least `AUTO_PORT_SPACING` from the other ports on that side and SHALL NOT route the line through more boxes than before the shift. Junctions are not spread. Port spreading applies only to a bare spec; a spec with a layout field renders byte-identical to before.

#### Scenario: A port beside a container header
- **WHEN** a port at the top of a nested element of a bare spec lands on an ancestor's label text or icon
- **THEN** it moves beside them, at least `AUTO_PORT_SPACING` from the other ports on that side, and only if its line then runs through no more boxes

#### Scenario: A junction keeps its port
- **WHEN** several lines of a bare spec meet at a junction
- **THEN** port spreading does not move their ends apart: the lines meet at the junction

### Requirement: While a finding remains, the 2D layout tries harder
If a finding remains after annealing, the 2D layout SHALL run at most `AUTO_SEEDS` annealing rounds in all, each with its own fixed seed, from the best layout so far. Then each line named in a finding SHALL get the alternative route (another lane, an L, a Z, or a U) that lowers the cost most, in at most `AUTO_REROUTE_ROUNDS` rounds. Last, the layout SHALL be redone with a lane of `AUTO_DUMMY` px in each layer a line skips, keeping the cheaper layout. A layout without findings does not change.

#### Scenario: Two agent specs that need the extra steps
- **WHEN** `python3 benchmarks/bench.py benchmarks/agentspecs/agent-04.json benchmarks/agentspecs/agent-16.json` runs
- **THEN** the `Baseline` table shows 0 under `bare` for agent-04 and 1 for agent-16
- **AND** agent-04 needs the lane for a line that skips a layer: with `AUTO_DUMMY` at 0 it has 1 line through a box
- **AND** agent-16 needs the rerouting to stay at 1: with `AUTO_REROUTE_ROUNDS` at 0 it has 2 findings
- **AND** the synthetic `tests/testdata/hard-bare.json` needs both steps: 0 findings with them, and 3 with either one switched off

### Requirement: Gaps in the 2D layout fit the labels of the lines crossing them
In the 2D layout, a gap between two layers SHALL be at least `AUTO_ROW_GAP` (rows) or `AUTO_LAYER_GAP` (columns), and at least the size of the label of each line crossing it plus `AUTO_LABEL_CLEARANCE`. An empty band across a group SHALL shrink to `AUTO_SIBLING_GAP`, or to what the label of a line crossing it needs. Siblings in one layer SHALL be at least `AUTO_SIBLING_GAP` apart.

#### Scenario: Spacing follows the labels
- **WHEN** a gap between two layers of the 2D layout is crossed by a line with a label
- **THEN** the gap is at least that label's size plus `AUTO_LABEL_CLEARANCE`, and never less than `AUTO_ROW_GAP` (rows) or `AUTO_LAYER_GAP` (columns)
- **AND** an empty band across a group shrinks to `AUTO_SIBLING_GAP`, or to what a label crossing it needs

### Requirement: Generated files end their lines in LF on every platform
The SVG, the `--drawio` and `--archi` files, and what `--plantuml` and the SVG mode print to stdout SHALL end every line in LF, on Windows too, so that the same spec gives the same bytes on every platform. A spec that `--view`, `--nest` or `--pin-layout` writes back keeps its own line endings instead.

#### Scenario: The SVG on Windows
- **WHEN** `python3 archimate-view.py order-process.json out.svg` runs on Windows
- **THEN** `out.svg` holds no CR, just as on Linux

#### Scenario: PlantUML redirected to a file on Windows
- **WHEN** `python3 archimate-view.py order-process.json --plantuml > out.puml` runs on Windows
- **THEN** every line of `out.puml` ends in LF
