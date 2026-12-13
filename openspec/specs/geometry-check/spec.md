# geometry-check Specification

## Purpose
The geometry check (`archimate-view.py --check-geometry`) tests the geometry of a laid-out diagram with nine checks and returns them as data and as a report with an exit code. `benchmarks/bench.py` uses the same checks to count the baseline of the bare auto-layout. The chain mode (`--chain`) runs these checks, the nesting check and the diagram checks in one call and writes one report. An optional metrics hook records every script call as a JSON line.

## Requirements

### Requirement: The nine checks are available as data
The module `archimate-view.py --check-geometry` SHALL return the nine checks as data through `findings(spec)`: a tuple `(segment count, dict)` whose keys are, in fixed order, `crossings`, `lines_through_box`, `overlaps`, `in_header_band`, `outside_parent`, `labels_on_arrow`, `labels_on_box`, `detached_ends` and `close_parallels`, each with a list of finding lines.

#### Scenario: A finished spec
- **WHEN** `findings(spec)` runs on the loaded `generator-chain.json`
- **THEN** the segment count is 10 and the dict holds exactly those nine keys in that order, each with an empty list

#### Scenario: A bare spec
- **WHEN** `findings(spec)` runs on the loaded `order-process.json`
- **THEN** the segment count is 9 and each of the nine keys has an empty list

### Requirement: The report gives counts per spec and names each finding
For each given spec, the check SHALL print one summary line `<filename>: N segments · …` with the nine counts in the order of the data keys, each in the singular or plural that fits the count (`1 crossing`, `0 crossings`), followed by one detail line per finding: two spaces and a fixed prefix in a 15-character field, `CROSSING`, `THROUGH BOX`, `OVERLAP`, `IN HEADER BAND`, `OUTSIDE PARENT`, `LABEL ON ARROW`, `LABEL ON BOX`, `DETACHED END` or `CLOSE PARALLEL`.

#### Scenario: A clean spec
- **WHEN** `python3 archimate-view.py generator-chain.json --check-geometry` runs
- **THEN** the output is exactly `generator-chain.json: 10 segments · 0 crossings · 0 lines through boxes · 0 overlapping box pairs · 0 children in a header band · 0 children outside their parent · 0 labels covering their arrows · 0 labels over other elements · 0 detached route ends · 0 parallel lines too close` and the exit code is 0

#### Scenario: Detail lines in fixed order
- **WHEN** the check runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** the ten `THROUGH BOX` lines come before the two `LABEL ON ARROW` lines, which come before the two `LABEL ON BOX` lines, which come before the six `CLOSE PARALLEL` lines; the full order of prefixes is CROSSING, THROUGH BOX, OVERLAP, IN HEADER BAND, OUTSIDE PARENT, LABEL ON ARROW, LABEL ON BOX, DETACHED END, CLOSE PARALLEL

### Requirement: The exit code follows the findings
The check SHALL exit 0 when none of the given specs has a finding, exit 1 when at least one spec has a finding, and exit 2 on an error in a spec or when no spec is given.

#### Scenario: One finding in any spec
- **WHEN** `python3 archimate-view.py generator-chain.json order-process.json --check-geometry` runs on `generator-chain.json` and a copy of `order-process.json` with `"layout": "row"`
- **THEN** there are two summary lines (first `generator-chain.json:`, then `order-process.json:`) and the exit code is 1

#### Scenario: No arguments
- **WHEN** `python3 archimate-view.py --check-geometry` runs without arguments
- **THEN** stderr shows `ERROR       command line: too few arguments. Usage: archimate-view.py spec.json [spec.json …] --check-geometry` and the exit code is 2

#### Scenario: An error in the spec
- **WHEN** the second of two given specs contains an unknown element type
- **THEN** stdout shows the summary line of the first spec, stderr shows `ERROR`, and the exit code is 2

### Requirement: More than one finding adds advice to fix them together
After the detail lines of a spec with more than one finding, the check SHALL print the line `→ N findings. Fix them together in one edit, then run again; not one round per finding.`, but not when there is exactly one finding.

#### Scenario: The bare example spec
- **WHEN** `python3 archimate-view.py order-process.json --check-geometry` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** the output ends with `→ 20 findings. Fix them together in one edit, then run again; not one round per finding.`

#### Scenario: One finding
- **WHEN** the check runs on a spec with exactly one finding, such as the parallel lines 14px apart below
- **THEN** the output has one detail line and no `→ … findings` line

### Requirement: A finding states the fix in pixels
For each finding, the check SHALL state the deviation or the fix in pixels, so the reader does not have to measure boxes.

#### Scenario: A line through a box, with the clearance
- **WHEN** a horizontal line `a → b` (y=62) runs straight through an uninvolved element `x` (y 42–82)
- **THEN** the output shows `THROUGH BOX    a → b  through  x — horizontal lane at y=62; x spans 42–82 → 21px down` followed by `→ the clearance is the smallest move of the box; you can also shift the lane itself by moving its ends.`

#### Scenario: An example from the order process
- **WHEN** `python3 archimate-view.py order-process.json --check-geometry` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** the output includes `THROUGH BOX    webshop → goal  through  sales — horizontal lane at y=93; sales spans 42–130 → 38px up`

### Requirement: A crossing counts only when the lines truly intersect
The check SHALL report a crossing only for two segments of different relationships that strictly intersect; a touch point, where one line ends on another, does not count.

#### Scenario: Two crossing lines
- **WHEN** `a` (pos [26,150]), `b` (pos [426,150]), `c` (pos [226,42]) and `d` (pos [226,300]), all size [100,40], have the relationships `a → b` and `c → d` (both `flow`)
- **THEN** the check reports `1 crossing` with `CROSSING       a → b  ×  c → d at (276,170) — a → b is horizontal at 170, c → d is vertical at 276.` and the exit code is 1

#### Scenario: A touch point
- **WHEN** in the same spec `d` is at pos [226,170], so that `c → d` ends on the line `a → b`
- **THEN** the check reports `0 crossings` and the exit code is 0

### Requirement: A line must not run through an uninvolved element
The check SHALL report every drawn line segment that runs more than `BOX_INSET` through the interior of an element, except for the source, the target, their ancestors and their descendants.

#### Scenario: A line through an element in between
- **WHEN** `a` (pos [26,42]), `x` (pos [226,42]) and `b` (pos [426,42]), all size [100,40], have a relationship `a → b`
- **THEN** the check reports `1 line through a box` and the exit code is 1

#### Scenario: The element is outside the lane
- **WHEN** `x` is at pos [226,100]
- **THEN** the check reports `0 lines through boxes` and the exit code is 0

#### Scenario: A line through its own container
- **WHEN** a child `a` in container `c` (pos [26,42], size [300,100]) has a `flow` to an element outside `c`, so that the line runs through the interior of `c`
- **THEN** the check reports `0 lines through boxes`, because `c` is an ancestor of the source

### Requirement: Two elements must not overlap
The check SHALL report two elements whose boxes overlap by more than `PX_TOLERANCE` on both axes and that are not nested in each other, with the cheapest axis and the shift in pixels.

#### Scenario: Two separate boxes
- **WHEN** `a` (pos [26,42]) and `b` (pos [86,62]), both size [100,40], have no relationships
- **THEN** the output shows `OVERLAP        a × b  (40x20px) — cheapest along the y axis: move one of them ≥20px.` and the exit code is 1

### Requirement: A child must not sit in its parent's header band
The check SHALL report a child that sits more than `PX_TOLERANCE` higher than the bottom of its parent's header band (`header_band`), with the number of pixels it is too high. The report rounds the band to whole pixels.

#### Scenario: A child with pos in the header band
- **WHEN** container `c` (pos [26,42], size [300,200]) holds a child `a` with pos [40,50], joined by `assignment`
- **THEN** the output shows `IN HEADER BAND a sits 22px too high in c (header band 30px, so y ≥ 72)`

### Requirement: A child must not stick out of its parent
The check SHALL report a child that sticks out more than `PX_TOLERANCE` past the inner area of its parent (`PADDING` inside its edges, below its header band), with the number of pixels, the side and the cause: the parent's own `size`, the child's own `pos`, or the fact that a container grows only to the right and down. A child that sticks out above its parent SHALL be reported as `IN HEADER BAND`, not as `OUTSIDE PARENT`.

#### Scenario: A child too wide for a container with size
- **WHEN** container `c` (pos [26,42], size [200,100]) holds a child `a` (pos [40,80], size [300,40])
- **THEN** the output shows `OUTSIDE PARENT a sticks out 127px past c (right) — 'c' has its own `size` and so does not grow with its children`

#### Scenario: A child with pos
- **WHEN** container `p` (pos [26,42]) holds a child `c` (Application_Function, pos [300,80]), with `assignment p → c`, and `--check-geometry` runs
- **THEN** the output shows `` OUTSIDE PARENT c sticks out 261px past p (right, bottom) — 'c' has its own `pos`, and a container does not grow around a child with `pos` ``

#### Scenario: A child above its parent
- **WHEN** container `c` (pos [26,42], size [200,100]) holds a child `a` (pos [40,30], size [100,40]) and `--check-geometry` runs
- **THEN** the output shows `IN HEADER BAND a sits 42px too high in c (header band 30px, so y ≥ 72)` and the summary counts `0 children outside their parent`

### Requirement: A label must not cover its own arrow
The check SHALL report a relationship label whose label area is at least as wide (horizontal arrow) or as tall (vertical arrow) as the longest segment of the arrow, except for a relationship with its own `anchor`.

#### Scenario: A label wider than the arrow
- **WHEN** a horizontal `flow` `a1 → b1` of 60px carries the label `xxxxxxxxxx` (label area 66px)
- **THEN** the output shows `LABEL ON ARROW a1 → b1: label area 66px on a horizontal arrow of 60px — 6px too much. Lengthen the arrow or give `label` as a list of lines (notation.md §5.1, principle 4).`

#### Scenario: An arrow with room to spare is left alone
- **WHEN** the same label sits on arrows of 76 and 100px
- **THEN** the check reports nothing for those arrows

#### Scenario: A relationship with its own anchor
- **WHEN** the 60px relationship gets `"anchor": [156, 20]`
- **THEN** the check reports `0 labels covering their arrows`

#### Scenario: A label as a list
- **WHEN** the label is `["xxxxx", "xxxxx"]` (label area 37x29)
- **THEN** the check reports `0 labels covering their arrows`

### Requirement: A label must not cover an uninvolved element
The check SHALL report a relationship label whose area reaches more than `BOX_INSET` into the box of an uninvolved element, with the overlap in pixels and a recommended distance for the `anchor`.

#### Scenario: An anchor over another element
- **WHEN** `a` (pos [26,42]), `x` (pos [226,100]) and `b` (pos [426,42]), all size [100,40], have a relationship `a → b` with the label `lbl` and `"anchor": [276,130]`
- **THEN** the output shows `LABEL ON BOX   a → b  over  x — label area covers 26x16px of x — cheapest along the y axis: give the label its own `anchor` ≥16px further from x, or reroute the relationship (notation.md §5.1, principle 4)`

### Requirement: A route end point must lie on the edge of its element
The check SHALL report every start or end point of a manual `route` that lies more than `PX_TOLERANCE` from the edge of the source or target, with the distance and the point the renderer snaps it to, even though the renderer itself never draws a floating arrow.

#### Scenario: End points 14px off the edge
- **WHEN** `a` (pos [26,42], size [100,40]) and `b` (pos [26,300], size [100,40]) share a `flow` with `"route": [[140,62],[300,62],[300,320],[140,320]]`
- **THEN** the output shows two lines, including `DETACHED END   a → b: start point (140,62) is 14px off the edge of a — the renderer snaps it to (126,62); check that this is where you wanted the arrow to arrive`, and the exit code is 1

#### Scenario: End points on the edge
- **WHEN** the same route is given with first point (126,62) and last point (126,320)
- **THEN** the check reports `0 detached route ends` and the exit code is 0

#### Scenario: An end point inside the element
- **WHEN** the route is given with first point (120,50) and last point (120,310), inside `a` and `b`
- **THEN** the check reports `2 detached route ends`

#### Scenario: Regression test
- **WHEN** `python3 test_route_snap.py` runs
- **THEN** the output is `3 test(s) passed` and the exit code is 0

### Requirement: Parallel lines must not run too close together
The check SHALL report two orthogonal, parallel segments of different relationships that lie less than `_PARALLEL_THRESHOLD` apart and run side by side for more than the router's `ALIGN_MIN`, once per pair of relationships, with the shift in pixels needed to reach `_PARALLEL_THRESHOLD`.

#### Scenario: 14px apart
- **WHEN** `a → b` runs vertically at x=50 and `c → d` vertically at x=64, side by side for 60px (`a` and `b` size [100,40] at pos [0,0] and [0,300], `c` and `d` size [22,40] at pos [53,100] and [53,200], both relationships `flow` with a label)
- **THEN** the output shows `CLOSE PARALLEL a → b  ‖  c → d  (14px apart at x=50 and 64, 60px overlap over y=140–200) — one of the two lanes must move ≥6px along the x axis to reach 20px.` and the exit code is 1

#### Scenario: Exactly 20px does not count
- **WHEN** `c` and `d` are at pos [59,100] and [59,200] (lines 20px apart)
- **THEN** the check reports `0 parallel lines too close` and the exit code is 0

#### Scenario: 19px does count
- **WHEN** `c` and `d` are at pos [58,100] and [58,200]
- **THEN** the check reports `1 parallel line too close` with the fix `≥1px`

#### Scenario: An overlap of 16px does not count
- **WHEN** the relationships carry no label and `d` is at pos [53,156], so that the lines run side by side for exactly 16px
- **THEN** the check reports `0 parallel lines too close`, and at pos [53,157] (17px) `1`

#### Scenario: One relationship against itself
- **WHEN** a single relationship with its own `route` makes a loop beside its own line
- **THEN** the check reports `0 parallel lines too close`

#### Scenario: Regression test
- **WHEN** `python3 test_parallel_lines.py` runs
- **THEN** the output is `5 test(s) passed` and the exit code is 0

### Requirement: bench.py counts the baseline of the bare auto-layout
`benchmarks/bench.py` SHALL show, for each spec in the corpus (the three example specs and three of the diagrams in `docs/`: `structure`, `rollout` and `route-check`), the shape and the baseline: the number of findings on the bare variant, without `pos`, `size`, `layout`, `gap`, `width`, `route` and `anchor`, next to the number on the spec as it is (`now`), with exit 0.

#### Scenario: The whole corpus
- **WHEN** `python3 benchmarks/bench.py` runs
- **THEN** the `Baseline` table shows the six rows `order-process`, `generator-chain`, `workflow`, `structure`, `rollout` and `route-check`, each with `bare` 0 and `now` 0

#### Scenario: Chosen specs
- **WHEN** `python3 benchmarks/bench.py generator-chain.json` runs
- **THEN** the tables hold only the row `generator-chain`, with `bare` 0 and `now` 0

#### Scenario: A missing file
- **WHEN** `python3 benchmarks/bench.py missing.json` runs
- **THEN** stderr shows `not found: missing.json` and the exit code is 2

### Requirement: bench.py gives the same figures in machine-readable form
With `--json`, `benchmarks/bench.py` SHALL print a list of objects with, for each spec, the keys `spec`, `path`, `shape`, `bare` and `now`, where `bare` and `now` hold `segments`, `total` and the nine category counts.

#### Scenario: JSON for the exercise example
- **WHEN** `python3 benchmarks/bench.py --json order-process.json` runs
- **THEN** the result is a list with one object whose `bare.total` is 0, `bare.segments` 9 and every category count of `bare` 0, and `now` holds the same numbers

### Requirement: The metrics hook is inert without an environment variable
The scripts SHALL write nothing as long as `ARCHIMATE_METRICS_LOG` is not set, so that an ordinary run has no side effects.

#### Scenario: Variable not set
- **WHEN** `python3 archimate-view.py generator-chain.json --check-geometry` runs without `ARCHIMATE_METRICS_LOG`
- **THEN** the output is unchanged and no log file is created

### Requirement: With the metrics hook, each call leaves one JSON line
With `ARCHIMATE_METRICS_LOG=<path>`, the generator and the check SHALL append one JSON line to that file per generator call and per checked spec (with `--check-geometry` and `--check-nesting`), with `time` (ISO, to the second), `kind` (the mode without `--`), `spec` (the file name only, `null` with `--migrate`) and the counts for that kind; if `ARCHIMATE_RUN` is also set and not empty, each line SHALL carry the field `run` with that value right after `spec`.

#### Scenario: The check
- **WHEN** `ARCHIMATE_METRICS_LOG=metrics.log python3 archimate-view.py order-process.json --check-geometry` runs
- **THEN** the line `{"time": "…", "kind": "check-geometry", "spec": "order-process.json", "total": 0, "segments": 9, "crossings": 0, "lines_through_box": 0, "overlaps": 0, "in_header_band": 0, "outside_parent": 0, "labels_on_arrow": 0, "labels_on_box": 0, "detached_ends": 0, "close_parallels": 0}` is added

#### Scenario: The generator
- **WHEN** `ARCHIMATE_METRICS_LOG=metrics.log python3 archimate-view.py generator-chain.json out.svg` runs
- **THEN** a line is added with `"kind": "render"`, `"width": 935`, `"height": 774`, `"elements": 18`, `"nestings": 11`, `"lines": 10` and `"to_file": true`

#### Scenario: Other kinds
- **WHEN** the generator runs with `--validate`, `--measure`, `--legend` or `--plantuml`
- **THEN** a line is added with `"kind": "validate"`, `"measure"`, `"legend"` or `"plantuml"` respectively; `validate` carries `elements`, `relations`, `nestings`, `lines`, `bent_lines` and `label_warnings`, the others only `time`, `kind` and `spec`

#### Scenario: The nesting check, the exports, embedding and migration
- **WHEN** the generator runs with `--check-nesting`, `--drawio`, `--archi`, `--embed` or `--migrate`
- **THEN** a line is added with, respectively, `"kind": "check-nesting"` (one per spec, with `nesting_open` and `nesting_as_line`), `"drawio"` or `"archi"` (with `exit`), `"embed"`, or `"migrate"` (with `"spec": null`, `write` and `exit`)

#### Scenario: Several specs
- **WHEN** the check runs on two specs
- **THEN** two lines are added, one per spec, and existing lines are not overwritten

#### Scenario: With a run id
- **WHEN** `ARCHIMATE_METRICS_LOG=metrics.log ARCHIMATE_RUN=r1 python3 archimate-view.py order-process.json --check-geometry` runs
- **THEN** the new line starts with `{"time": "…", "kind": "check-geometry", "spec": "order-process.json", "run": "r1", "total": 0, "segments": 9,` and the other counts are 0
- **AND** a line from the generator (`--validate`, rendering, `--measure`, `--legend`, `--plantuml`) under the same variables carries the same field `"run": "r1"` right after `spec`

#### Scenario: Without a run id the line stays the same
- **WHEN** `ARCHIMATE_METRICS_LOG=metrics.log` is set and `ARCHIMATE_RUN` is missing or empty (`ARCHIMATE_RUN=`)
- **THEN** the line has no key `run` and is byte-identical to a line from before this field existed (except for `time`)

#### Scenario: A run id alone does nothing
- **WHEN** `ARCHIMATE_RUN=r1` is set without `ARCHIMATE_METRICS_LOG`
- **THEN** no file is created or appended to, and the output of the script is unchanged

#### Scenario: The chain
- **WHEN** `--chain` runs with the metrics hook
- **THEN** two lines are added, `"kind": "check-geometry"` and `"kind": "chain"`, and no line of the kind `validate`, `render` or `legend`
- **AND** both lines carry the field `run` right after `spec` when `ARCHIMATE_RUN` is set and not empty

#### Scenario: The environment check and the estimate
- **WHEN** `--doctor` or `--start` runs with the metrics hook
- **THEN** four lines are added, with `"kind"` `validate`, `render`, `check-geometry` and `check-nesting` and `"spec": "generator-chain.json"`
- **AND** `--estimate` adds no line

### Requirement: The metrics hook never breaks a run
The scripts SHALL ignore a write error in the metrics hook, so that measuring never makes the measured run fail.

#### Scenario: An unwritable path
- **WHEN** `ARCHIMATE_METRICS_LOG=/missing/x/m.log python3 archimate-view.py generator-chain.json --check-geometry` runs
- **THEN** the output is the ordinary summary line and the exit code is 0

### Requirement: --chain writes the SVG next to the spec unless a target path is given
Without a second positional argument, `--chain` SHALL write the SVG as `<basename>.svg` in the spec's directory (stdout holds the report and cannot carry the diagram); a second argument that ends in `.svg` is the target path. A first argument without `.json` or a target path without `.svg` SHALL give exit 2 without writing anything; this mode never uses the built-in demo spec.

#### Scenario: The default path next to the spec
- **WHEN** `python3 archimate-view.py schema/diagram.json --chain` runs on a valid spec
- **THEN** `schema/diagram.svg` exists and the `DIAGRAM` line names that path

#### Scenario: A given target path
- **WHEN** `python3 archimate-view.py diagram.json out.svg --chain` runs
- **THEN** `out.svg` is written and `diagram.svg` does not exist

#### Scenario: A target path that is not .svg is refused
- **WHEN** `python3 archimate-view.py diagram.json notes.md --chain` runs
- **THEN** the exit code is 2 and stderr starts with `ERROR       command line:`
- **AND** `notes.md` is not created or changed

#### Scenario: Without a spec the chain does not fall back on the demo
- **WHEN** `python3 archimate-view.py --chain` or `python3 archimate-view.py schema.txt --chain` runs
- **THEN** the exit code is 2 and stderr starts with `ERROR       command line:`, saying that a `spec.json` is needed as the first argument
- **AND** nothing is written

### Requirement: --chain always makes a PNG of the diagram
After writing the SVG, `--chain` SHALL make a PNG, even when there are findings, in the system's temporary directory and never next to the spec or the target document, with a width of the diagram width or `MAX_WIDTH`, whichever is smaller, or `N` with `--png-width=N`. The `PNG` line names the path and the dimensions; `--no-png` skips the step and says so.

#### Scenario: A wide diagram is scaled down to 1400px
- **WHEN** `--chain` runs on a copy of `order-process.json` with `"layout": "row"` (diagram 1579x226) and a suitable rasterizer is available
- **THEN** the `PNG` line names a path in the system's temporary directory and the dimensions `1400x201`
- **AND** that file exists and there is no PNG next to the spec

#### Scenario: A narrow diagram is not stretched
- **WHEN** `--chain` runs on `generator-chain.json` (diagram 935x774) and a suitable rasterizer is available
- **THEN** the `PNG` line names the dimensions `935x774`

#### Scenario: A custom width
- **WHEN** `--chain --png-width=700` runs on `generator-chain.json`
- **THEN** the PNG is 700px wide

#### Scenario: Skipping the PNG
- **WHEN** `--chain --no-png` runs
- **THEN** the `PNG` line starts with `PNG         skipped (--no-png)` and no PNG is created
- **AND** the exit code is the same as without `--no-png`

#### Scenario: An invalid width is a command-line error
- **WHEN** `--chain --png-width=abc` or `--chain --png-width=0` runs
- **THEN** the exit code is 2 and stderr starts with `ERROR       command line:`
- **AND** nothing is written

#### Scenario: Each round overwrites the same PNG
- **WHEN** `--chain` runs twice on the same spec
- **THEN** the `PNG` line names the same path both times

### Requirement: The PNG route tries rasterizers until one produces a usable PNG
`--chain` SHALL try the rasterizers in the order of the environment check (`rsvg-convert`, Inkscape, ImageMagick with librsvg, headless Chromium or Chrome, `cairosvg`) and take the first PNG whose aspect ratio is within `ASPECT_TOLERANCE` of the diagram's; a rasterizer that fails, takes longer than `TIME_OUT` seconds or gives another ratio counts as failed. `qlmanage` SHALL NOT be used: it crops the diagram instead of scaling it.

#### Scenario: A failing rasterizer hands over to the next
- **WHEN** `rsvg-convert` on `PATH` exits with 1 and then `inkscape` writes a valid PNG
- **THEN** the `PNG` line names Inkscape as the rasterizer used

#### Scenario: A PNG with a different aspect ratio is rejected
- **WHEN** a rasterizer writes a square PNG for the 1579x226 diagram (a copy of `order-process.json` with `"layout": "row"`)
- **THEN** that rasterizer counts as failed and the next one is tried

#### Scenario: Only qlmanage is available
- **WHEN** only `qlmanage` is on `PATH` and `cairosvg` cannot be imported
- **THEN** the `PNG` line starts with `PNG         NONE` and the exit code is the same as with a PNG

#### Scenario: No rasterizer
- **WHEN** no rasterizer is available
- **THEN** the `PNG` line starts with `PNG         NONE — no suitable rasterizer found`, followed by the hint to open the SVG in a viewer or to report step 5 as `NOT DONE`
- **AND** the exit code is the same as with a PNG: 0 for `generator-chain.json`

### Requirement: The report shows only what needs action, block by block
The report SHALL have one summary line per block (`SPEC`, `DIAGRAM`, `GEOMETRY`, `NESTING`, `CANVAS`, `PNG`) and indented detail lines only for findings and soft warnings, each with its fix in pixels; the standard advice of a category appears once, under that category. Stderr stays empty, except on exit 2.

#### Scenario: A green spec has no detail lines
- **WHEN** `--chain` runs on `generator-chain.json`
- **THEN** the `GEOMETRY` line starts with `GEOMETRY    0 findings` and no indented line follows under the blocks
- **AND** the first line of stdout starts with `chain generator-chain.json · 18 elements · 10 lines · 935x774`

#### Scenario: Findings carry their fix
- **WHEN** `--chain` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** the `GEOMETRY` line starts with `GEOMETRY    20 findings: 10 lines through boxes · 2 labels covering their arrows · 2 labels over other elements · 6 parallel lines too close`
- **AND** there is a line that starts with `  THROUGH BOX` and contains `webshop → goal  through  sales — horizontal lane at y=93; sales spans 42–130 → 38px up`
- **AND** the `CLOSE PARALLEL` line for `customer → process_order` ends with `one of the two lanes must move ≥7px along the y axis to reach 20px`

#### Scenario: The advice appears once per category
- **WHEN** `--chain` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** the advice line that starts with `  (parallel lines too close: move a box on one side of one of the two relationships` appears once, under the six `CLOSE PARALLEL` lines
- **AND** that sentence does not appear in the six lines themselves

### Requirement: The report stays small, even with many findings
The report SHALL show a green spec in at most 1.5 KB and a copy of `order-process.json` with `"layout": "row"` in at most 5.5 KB, with at most `MAX_DETAIL` detail lines per category (the nine checks, `BENT`, `WIDE LABEL`); the rest becomes `(+K more <category> — full list: archimate-view.py --check-geometry)` (`--validate` for `WIDE LABEL`, `--measure` for `BENT`), while the summary line gives the full count.

#### Scenario: Green specs stay under 1.5 KB
- **WHEN** `--chain` runs on `generator-chain.json`, `workflow.json`, `docs/structure.json`, `docs/rollout.json`, `docs/route-check.json` and `tests/testdata/responsibilities-routes.json`
- **THEN** stdout is at most 1536 bytes for each

#### Scenario: The bare example spec shows all twenty findings
- **WHEN** `--chain` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** stdout is at most 5632 bytes and holds all 20 findings (10 `THROUGH BOX`, 2 `LABEL ON ARROW`, 2 `LABEL ON BOX`, 6 `CLOSE PARALLEL`), because no category goes over 12

#### Scenario: A spec with nearly a hundred findings is capped
- **WHEN** `--chain` runs on a copy of `benchmarks/bench-crossing-dense.json` with `"layout": "row"` (98 findings: 4 crossings, 48 through a box, 8 labels over a box, 38 parallel)
- **THEN** `GEOMETRY` gives `98 findings` and there are 12 `THROUGH BOX` lines and 12 `CLOSE PARALLEL` lines
- **AND** there are the lines `(+36 more lines through boxes` and `(+26 more parallel lines too close`
- **AND** stdout is at most 10240 bytes

### Requirement: The box table names only elements from the findings
As long as there are detail lines, the report SHALL show a `BOXES` table with `id x y w h` for each element named in a detail line, in document order and with at most `MAX_DETAIL` rows; if elements are left over, a line names `--measure=` with exactly those ids. A report without detail lines has no table.

#### Scenario: Thirteen named elements
- **WHEN** `--chain` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** the `BOXES` line starts with `BOXES       12 of 13`, followed by 12 rows, the first of which starts with `  goal` and ends with `26 42 238 102`
- **AND** there is a line `(+1 not shown: --measure=db)`

#### Scenario: A green spec has no table
- **WHEN** `--chain` runs on `generator-chain.json`
- **THEN** `BOXES` does not appear in stdout

### Requirement: The report ends with the metrics line and, when green, the legend line
The report SHALL always have the `Metrics:` line in the form from the closing block of `SKILL.md` (`<w>x<h> · N/M straight lines · K crossings · L lines through boxes · O overlapping box pairs · R route overrides · nesting: S standard, T tolerated, D deviation, E open`), each count in singular or plural to match, and the nestings counted by the conformance of their row in the nesting table (an implicit nesting, to a more deeply nested element, has no row and does not count). It SHALL show the legend line of `--legend` only on exit 0.

#### Scenario: The metrics line of a green spec
- **WHEN** `--chain` runs on `generator-chain.json`
- **THEN** there is a line `Metrics:    935x774 · 10/10 straight lines · 0 crossings · 0 lines through boxes · 0 overlapping box pairs · 0 route overrides · nesting: 10 standard, 1 tolerated, 0 deviation, 0 open`
- **AND** after it comes a line that starts with `> Legend for the stereotype icons (Driver, Goal, Requirement`, equal to the output of `archimate-view.py generator-chain.json --legend`

#### Scenario: The metrics line of the bare spec
- **WHEN** `--chain` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** there is a line `Metrics:    1579x226 · 6/7 straight lines · 0 crossings · 10 lines through boxes · 0 overlapping box pairs · 0 route overrides · nesting: 8 standard, 0 tolerated, 0 deviation, 0 open`
- **AND** `> Legend for the stereotype icons` does not appear in stdout

#### Scenario: Route overrides are counted
- **WHEN** `--chain` runs on `tests/testdata/responsibilities-routes.json`, where five drawn relationships carry their own `route`
- **THEN** there is a line that starts with `Metrics:    671x518 · 10/11 straight lines` and contains `5 route overrides`

#### Scenario: Nestings by conformance
- **WHEN** `--chain` runs on a spec with a `Technology_Node` `n` that holds component `c`, which holds function `f`, a `Business_Role` `r` that holds component `c2`, and a separate data object `d`, with the relationships `serving` `n` → `c`, `assignment` `c` → `f`, `association` `r` → `c2`, `serving` `n` → `f` and `access` `c2` → `d`
- **THEN** the `Metrics:` line ends with ` · nesting: 1 standard, 1 tolerated, 1 deviation, 1 open`: the relationship `serving` `n` → `f` to a more deeply nested element has no row and does not count
- **AND** the `NESTING` line is `NESTING     1 open · 0 drawn as lines`

### Requirement: Soft warnings appear in the report with their fix
`--chain` SHALL put the label warnings and the not-1D messages of `--validate` in the report instead of on stderr, as `WIDE LABEL` and `BENT` detail lines. A not-1D message carries the bend diagnosis of `--measure`: a fix in pixels when one axis is at most `NEAR_SHORTFALL` short of an overlap of more than `ALIGN_MIN`, otherwise that neither axis comes close; for a manual `route`, the note that the bend is intentional.

#### Scenario: An automatic line with a bend
- **WHEN** `--chain` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** under `SPEC` there is a line that starts with `  BENT           order → db (2 legs): ` and ends with `Closest is the y axis: ~32px short. Move one of the two 32px along y, or stretch one with `size` (notation.md §5.1, principles 2/3).`
- **AND** the `SPEC` line gives `1 bent line` and stderr is empty

#### Scenario: A label that overflows its box
- **WHEN** `--chain` runs on a spec with one component with the label `WarehouseInventoryReconciliationEngine` and `size` `[100, 46]`
- **THEN** there is a line `  WIDE LABEL` that contains `line 'WarehouseInventoryReconciliationEngine' is ~241px wide, but the box has room for ~53px`
- **AND** the exit code is 0

#### Scenario: A deliberate route does not count as a soft warning
- **WHEN** `--chain` runs on `tests/testdata/responsibilities-routes.json`, where the relationship `check → layout` carries a manual `route` with three legs
- **THEN** there is a line `  BENT           check → layout (3 legs): manual `route`, intentional`
- **AND** the last line is `RESULT      exit 0 — green`

#### Scenario: Two boxes far from alignment
- **WHEN** `--measure` runs on a spec in which `a` (pos [26,42]) and `b` (pos [326,300]), both size [100,40], are joined by a `flow`
- **THEN** the bend diagnosis ends with `Neither axis comes close — these two are not aligned (notation.md §5.1, principles 2/3), or the bend is an intentional exception.`, without a number of pixels to move

### Requirement: The chain checks the nesting and reports only open cases
`--chain` SHALL run the nesting check and give, in the `NESTING` line, the number of `OPEN` cases and the number of legitimate lines, with a detail line only for each `OPEN` case; legitimate lines (`multiple`, `blocked`, `shared`) are not listed.

#### Scenario: Nothing open
- **WHEN** `--chain` runs on `order-process.json`
- **THEN** the line is `NESTING     0 open · 0 drawn as lines`

#### Scenario: An open case gets a detail line
- **WHEN** `--chain` runs on a spec with a component `c` and a separate data object `d` that is attached to `c` only through `access`
- **THEN** the output shows `NESTING     1 open · 0 drawn as lines` with, below it, a line that starts with `  OPEN` and contains `data object 'd' touches only c`

#### Scenario: A legitimate line is counted but not listed
- **WHEN** `--chain` runs on a spec with the components `c1` and `c2` and a data object `d` between them that is attached to both through `access`
- **THEN** the line is `NESTING     0 open · 1 drawn as a line` and no detail line follows

### Requirement: OFF CANVAS reports boxes that fall outside the diagram
`--chain` SHALL report every element and every label area (a relationship label as the generator draws it, or the label under a junction) that sticks out more than `PX_TOLERANCE` past the canvas `[0,W]×[0,H]` on the left or at the top (the canvas grows to the right and down) as `OFF CANVAS`, with the pixels per side and the shift that fixes it; such a finding counts as a hard diagram finding.

#### Scenario: An element with a negative position
- **WHEN** `--chain` runs on a spec with `a` at `pos` `[-20, 42]` and `b` at `[300, 42]` (both `Application_Component`, a `flow` `a` → `b` with the label `serves`)
- **THEN** under `CANVAS` there is a line that starts with `  OFF CANVAS     a (box) sticks out of the canvas 460x114 by 20px on the left` and ends with the fix `move it ≥20px right`
- **AND** the exit code is 1
- **AND** `archimate-view.py --check-geometry` on the same spec gives exit 0 and no finding at all

#### Scenario: A label that sticks out of the canvas
- **WHEN** the same `flow` gets an `anchor` `[-30, 60]`, with `a` at `[26, 42]`
- **THEN** there is a line that starts with `  OFF CANVAS     a → b (label) sticks out of the canvas 460x114 by 52px on the left` and the exit code is 1

#### Scenario: A label to the right of the canvas
- **WHEN** the `flow` carries the label `sends the order data to beta` and `"anchor": [470, 60]`
- **THEN** the canvas grows to 582x114, the line is `CANVAS      0 off canvas · 0 on the title · portrait: no` and the exit code is 0

#### Scenario: A diagram with nothing sticking out
- **WHEN** `--chain` runs on `generator-chain.json`
- **THEN** the line is `CANVAS      0 off canvas · 0 on the title · portrait: no`

### Requirement: ON TITLE reports an element in the title zone
`--chain` SHALL report an element that touches the title zone as `ON TITLE`, with a fix that moves it below `TITLE_H`. The zone runs from `TITLE_Y0` to `TITLE_Y1` (the title line at `TITLE_BASELINE` in `TITLE_FONT`, with its descent), and from `MARGIN` to the estimated right edge of `title` plus `title_suffix` that also places `title_suffix`. It is a hard diagram finding; a child of an element that is hit is not reported separately.

#### Scenario: Elements at y=10 under a long title
- **WHEN** `--chain` runs on a spec with the title `A reasonably long title for this synthetic test diagram` and the elements `a` at `[26, 10]` and `b` at `[300, 10]`, joined by a `flow` with the label `serves`
- **THEN** there are two `  ON TITLE` lines, for `a` and for `b`, each with `move it ≥32px down (y ≥ 42)`
- **AND** the exit code is 1 and `archimate-view.py --check-geometry` gives exit 0

#### Scenario: An element that starts just below the title line
- **WHEN** `--chain` runs on `docs/rollout.json`, where `repo` sits at `[26, 34]` under a title of 52 characters
- **THEN** the `CANVAS` line is `0 off canvas · 0 on the title · portrait: no` and the exit code is 0

### Requirement: PORTRAIT gives a soft warning for a diagram taller than it is wide
`--chain` SHALL report a diagram whose height is greater than its width as `PORTRAIT`, with the dimensions and a pointer to the landscape tip in `notation.md` §5.1; this is a soft warning that does not change the exit code.

#### Scenario: A portrait diagram
- **WHEN** `--chain` runs on a copy of `benchmarks/bench-floor.json` with `"layout": "row"` (443x791)
- **THEN** the `CANVAS` line starts with `CANVAS      0 off canvas · 0 on the title · portrait: yes`
- **AND** there is a line that starts with `  PORTRAIT       443x791`
- **AND** the exit code is 0

#### Scenario: A square diagram is not portrait
- **WHEN** the diagram is as tall as it is wide
- **THEN** the answer after `portrait:` is `no`

### Requirement: The diagram checks stay outside the nine checks
The diagram checks SHALL run only in the chain and SHALL NOT be part of `findings(spec)` in `archimate-view.py --check-geometry`: the nine keys in their fixed order, the report lines of `archimate-view.py --check-geometry` and the baseline of `benchmarks/bench.py` stay unchanged.

#### Scenario: findings() still returns nine keys
- **WHEN** `findings(spec)` runs on the loaded `order-process.json`
- **THEN** the result is `(9, …)` with exactly the keys `crossings`, `lines_through_box`, `overlaps`, `in_header_band`, `outside_parent`, `labels_on_arrow`, `labels_on_box`, `detached_ends` and `close_parallels`, each with 0 lines

#### Scenario: The baseline does not change
- **WHEN** `python3 benchmarks/bench.py` runs
- **THEN** the sum of the `bare` column is 0 and `now` is 0 for every spec, including `order-process`, for which the chain reports two bends as laid out by the generator

### Requirement: The chain leaves one check line and one chain line per call
With `ARCHIMATE_METRICS_LOG=<path>`, `--chain` SHALL add exactly two lines for each call that does not end with exit 2: one with `"kind": "check-geometry"` and the same keys as the standalone check (so that the round count `grep -c '"kind": "check-geometry"'` stays correct), and one with `"kind": "chain"` and the outcome of the round, with the nestings by conformance. The chain writes no lines of the kinds `validate`, `render` or `legend`.

#### Scenario: One round on the bare spec
- **WHEN** `ARCHIMATE_METRICS_LOG=metrics.log python3 archimate-view.py order-process.json --chain` runs
- **THEN** `metrics.log` holds exactly two lines
- **AND** the first is `{"time": "…", "kind": "check-geometry", "spec": "order-process.json", "total": 0, "segments": 9, "crossings": 0, "lines_through_box": 0, "overlaps": 0, "in_header_band": 0, "outside_parent": 0, "labels_on_arrow": 0, "labels_on_box": 0, "detached_ends": 0, "close_parallels": 0}`
- **AND** the second carries `"kind": "chain"`, `"exit": 0`, `"findings": 0`, `"bent_lines": 2`, `"nesting_standard": 8`, `"width": 1174` and `"height": 371`

#### Scenario: The keys of the chain line
- **WHEN** the chain runs with the metrics hook
- **THEN** the `"kind": "chain"` line carries, besides `time`, `kind` and `spec`, the keys `exit`, `findings`, `bent_lines`, `label_warnings`, `nesting_open`, `nesting_as_line`, `nesting_standard`, `nesting_tolerated`, `nesting_deviation`, `off_canvas`, `on_title`, `portrait`, `width`, `height`, `png` and `rasterizer`, in that order, with `png` set to `ok`, `skipped`, `failed` or `no_rasterizer`

#### Scenario: The nestings by conformance in the chain line
- **WHEN** the chain runs with the metrics hook on the spec from the scenario "Nestings by conformance" of the requirement on the metrics line
- **THEN** the chain line carries `"nesting_open": 1`, `"nesting_as_line": 0`, `"nesting_standard": 1`, `"nesting_tolerated": 1` and `"nesting_deviation": 1`, the same counts as the `Metrics:` line

#### Scenario: The round count stays correct
- **WHEN** the chain runs three times
- **THEN** `grep -c '"kind": "check-geometry"' metrics.log` gives 3

#### Scenario: An error in the spec leaves nothing behind
- **WHEN** `--chain` ends with exit 2
- **THEN** no line has been added to `metrics.log`

#### Scenario: Without an environment variable
- **WHEN** `--chain` runs without `ARCHIMATE_METRICS_LOG`
- **THEN** no log file is created

### Requirement: The standalone check scripts keep their behavior
`archimate-view.py --check-geometry`, `archimate-view.py --check-nesting` and `archimate-view.py --validate` SHALL remain alongside the chain, with the same output and exit codes as before the chain, so that each stays usable on its own for diagnosis.

#### Scenario: The bare spec through the standalone scripts
- **WHEN** `archimate-view.py order-process.json --check-geometry`, `archimate-view.py order-process.json --check-nesting` and `archimate-view.py order-process.json --validate` run
- **THEN** the exit codes are 0, 0 and 0
- **AND** the check reports `order-process.json: 9 segments` with 0 findings, the nesting check reports `0 open, 0 drawn as lines`, and `--validate` writes two `BENT` lines to stderr, including `BENT        order → db (2 legs).`

### Requirement: The bare example spec is green
The check SHALL report 0 findings on the bundled bare spec `order-process.json`, so that the exercise example shows what the 2D layout of the generator delivers right away. What is left to practice is the review gate and the review of the soft warnings.

#### Scenario: The exercise example
- **WHEN** `python3 archimate-view.py order-process.json --check-geometry` runs
- **THEN** the output is exactly `order-process.json: 9 segments · 0 crossings · 0 lines through boxes · 0 overlapping box pairs · 0 children in a header band · 0 children outside their parent · 0 labels covering their arrows · 0 labels over other elements · 0 detached route ends · 0 parallel lines too close` and the exit code is 0

### Requirement: The chain accepts the bends of the 2D layout
On a bare spec with at least one line, `--chain` SHALL report each bend of an automatic line as `BENT           <from> → <to> (<n> legs): laid out by the generator, accepted`, without a fix, and the `SPEC` line SHALL mark those bends as `(laid out by the generator)`. They do not count as soft warnings, so a bare spec with no other warnings ends with `RESULT      exit 0 — green`. On a spec with a layout field, the diagnosis with a fix in pixels remains.

#### Scenario: The bare example spec
- **WHEN** `--chain` runs on `order-process.json`
- **THEN** the output shows `SPEC        valid · 2 bent lines (laid out by the generator) · 0 label warnings`, followed by `  BENT           reserve → req (2 legs): laid out by the generator, accepted` and `  BENT           order → db (2 legs): laid out by the generator, accepted`
- **AND** the chain line of the metrics hook still carries `"bent_lines": 2`

#### Scenario: A spec with a layout field keeps the diagnosis
- **WHEN** `--chain` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** the `BENT` line for `order → db` contains the fix `Move one of the two 32px along y`

### Requirement: CROSSING and OVERLAP end with fixed advice
A `CROSSING` line SHALL end with the advice to move one of the two lines out of the other's lane; an `OVERLAP` line with the advice to check a box's own `size` first. In the report of `--chain`, that advice SHALL appear once per category below the detail lines, in parentheses, and not on every line.

#### Scenario: Two crossing lines
- **WHEN** `a → b` horizontally and `c → d` vertically cross and `--check-geometry` runs
- **THEN** the exit code is 1 and the `CROSSING` line ends with `One of the two must get out of the other's lane: align the elements involved on one axis (notation.md §5.1, principles 2/3), or keep a bend here on purpose`
- **AND** `--chain` shows below it `  (crossings: align the elements involved on one axis (notation.md §5.1, principles 2/3), or keep a bend here on purpose)`

#### Scenario: Two overlapping boxes
- **WHEN** `a` (100x40 at `[26, 42]`) and `b` (100x40 at `[86, 62]`) overlap and `--check-geometry` runs
- **THEN** the `OVERLAP` line ends with ``move one of them ≥20px. If one of them has its own `size`, check first whether that size is still right``

### Requirement: LABEL ON ARROW on a vertical arrow points to anchor
If a label covers its own vertical arrow, the `LABEL ON ARROW` line SHALL advise lengthening the arrow or setting the label beside it with `anchor`, and SHALL say that wrapping it over more lines makes things worse.

#### Scenario: A three-line label on a short vertical arrow
- **WHEN** `a` at `[26, 60]` and `b` at `[26, 140]` (100x40) have a flow with the label `["one", "two", "three"]` and `--check-geometry` runs
- **THEN** the exit code is 1 and stdout reports ``LABEL ON ARROW a → b: label area 42px on a vertical arrow of 40px — 2px too much. Lengthen the arrow or put the label beside it with `anchor` — wrapping only makes it worse on a vertical arrow``

### Requirement: --chain gives exit 2 when it cannot write the SVG
If `--chain` cannot write the SVG to the target path, it SHALL stop with exit 2, an `ERROR` line that names the path and the reason, and an empty stdout, without creating the directory.

#### Scenario: A target in a missing directory
- **WHEN** `python3 archimate-view.py generator-chain.json nodir/x.svg --chain --no-png` runs and `nodir/` does not exist
- **THEN** the exit code is 2 and stderr shows `ERROR       nodir/x.svg: cannot write it (No such file or directory)`, the same form as for any other target that cannot be written

### Requirement: The SPEC line counts intended bends separately
If a bent line carries a manual `route`, the `SPEC` line of `--chain` SHALL count it as intended with `(N intentional)`, and its `BENT` line SHALL say `` manual `route`, intentional ``.

#### Scenario: One manual route with a bend
- **WHEN** `--chain --no-png` runs on `tests/testdata/responsibilities-routes.json`
- **THEN** the exit code is 0 and stdout reports `SPEC        valid · 1 bent line (1 intentional) · 0 label warnings`

### Requirement: The PNG of --chain has a fixed name per spec
`--chain` SHALL write the PNG to the temporary directory as `archimate-kit-<basename>-<8 hex>.png`, where the hex comes from the full path of the spec: each round on the same spec overwrites the same file, and a spec with the same name in another directory gets a different file.

#### Scenario: Two directories
- **WHEN** `--chain` runs on `a/gc.json` and then on `b/gc.json`, two copies of `generator-chain.json`
- **THEN** the two `PNG` lines each name a path `archimate-kit-gc-<8 hex>.png` in the temporary directory, with a different hex

### Requirement: The PNG line names the rasterizer that failed
If a rasterizer fails and a later rung succeeds, the `PNG` line SHALL carry `(first failed: <rasterizer>)`. If none succeeds, the line SHALL say `NONE — <rasterizer> produced no usable PNG`, with a hint to open the SVG and look at it. If `qlmanage` is on `PATH`, the line SHALL add that it is not used.

#### Scenario: rsvg-convert fails, Inkscape succeeds
- **WHEN** `rsvg-convert` on `PATH` stops with exit 1 and `inkscape` works, and `--chain` runs on `generator-chain.json`
- **THEN** the `PNG` line ends with ` · 935x774 · Inkscape (first failed: rsvg-convert (librsvg))`

#### Scenario: Only a failing rsvg-convert
- **WHEN** only a failing `rsvg-convert` and `qlmanage` are on `PATH` and `python3 archimate-view.py gc.json gc.svg --chain` runs
- **THEN** the exit code is 0 and the line is `PNG         NONE — rsvg-convert (librsvg) produced no usable PNG (qlmanage is on PATH, but it crops the diagram, so it is not used). Open gc.svg in a viewer and look at it, or report step 5 as NOT DONE.`

### Requirement: A failed PNG leaves no old PNG behind
If the PNG of a round fails, no file from an earlier round SHALL remain at the PNG path of that spec, so that no one looks at an outdated diagram.

#### Scenario: First a success, then a failure
- **WHEN** `--chain` on `gc.json` first makes a PNG and then runs with only a failing `rsvg-convert` on `PATH`
- **THEN** after the second round there is no `archimate-kit-gc-*.png` left in the temporary directory

### Requirement: RESULT with findings says how to fix them
On exit 1, the `RESULT` line of `--chain` SHALL give the number of hard findings and say `fix it` for one finding and `fix them together in one edit` for more.

#### Scenario: One finding
- **WHEN** `--chain` runs on a spec with exactly one crossing
- **THEN** the exit code is 1 and the last line is `RESULT      exit 1 — 1 finding: fix it`

#### Scenario: More findings
- **WHEN** `--chain` runs on a copy of `order-process.json` with `"layout": "row"`
- **THEN** the exit code is 1 and the last line is `RESULT      exit 1 — 20 findings: fix them together in one edit`

### Requirement: --view nests the spec in place before the chain
`--view` SHALL first write the fixes from `--nest` into the spec file itself and then run the chain. Stdout SHALL start with the progress line, then a `NEST` line with the fixes applied or `nothing to nest — …`, and then the report of `--chain`; the exit code SHALL be that of the chain.

#### Scenario: One nestable relationship
- **WHEN** a spec holds a component `k` and a function `f` side by side with `assignment k → f`, and `python3 archimate-view.py spec.json spec.svg --view --no-png` runs
- **THEN** the exit code is 0, the second line of stdout reports `NEST        1 fix: f in k`, and `k` in `spec.json` now has `f` in `children`

### Requirement: The exit code of --chain follows the findings and open nestings
`--chain` SHALL exit 0 when there is no geometry finding, no open nesting and no hard diagram finding (`OFF CANVAS`, `ON TITLE`), exit 1 when there is at least one of those, and exit 2 on an error in the spec or the call. Soft warnings (an automatic route that is not 1D, label warnings, `PORTRAIT`, policy warnings of the house rules) and a missing PNG do not change the exit code. A bend of the 2D layout of a bare spec is not a soft warning: it is a deliberate trade-off.

#### Scenario: A green spec
- **WHEN** `--chain` runs on `generator-chain.json`
- **THEN** the exit code is 0 and the last line is `RESULT      exit 0 — green`

#### Scenario: Soft warnings only
- **WHEN** `--chain` runs on a copy of `benchmarks/bench-floor.json` with `"layout": "row"` (443x791, one automatic line with a bend)
- **THEN** the exit code is 0
- **AND** the last line is `RESULT      exit 0 — green, but 2 soft warnings: mention them at the review gate`

#### Scenario: The bare example spec
- **WHEN** `--chain` runs on `order-process.json`
- **THEN** the exit code is 0 and the last line is `RESULT      exit 0 — green`

#### Scenario: An open nesting
- **WHEN** `--chain` runs on a spec with a component `c` and a separate data object `d` that is attached to `c` only through `access`
- **THEN** the exit code is 1 and the `NESTING` line reports `1 open · 0 drawn as lines`
- **AND** `archimate-view.py --check-geometry` on the same spec gives exit 0

### Requirement: On a bare spec with findings, the chain points to --pin-layout first
If `--chain` ends on a bare spec (no layout field anywhere) with findings, a bend of the 2D layout not counted, the `RESULT` line SHALL end with `` — the spec is bare: `--pin-layout` first, only then move things``: one `pos` sends a bare spec back to the 1D layout. With an open nesting, the tail SHALL be `` — the spec is bare: fix the open nesting cases in the model first (`--nest`, without `--pin-layout`) and run again``. A spec with a layout field, or a green bare spec, SHALL get no tail.

#### Scenario: A bare portrait diagram
- **WHEN** `--chain` runs on a bare spec of four elements, one per layer and stacked by their lines: a goal, a business service that realizes it, an application service that serves that, and a technology service that serves the application service (186x342)
- **THEN** the last line is exactly `RESULT      exit 0 — green, but 1 soft warning: mention it at the review gate`, without a tail

#### Scenario: The bare example spec
- **WHEN** `--chain` runs on `order-process.json`
- **THEN** the last line is exactly `RESULT      exit 0 — green`

#### Scenario: A spec with a layout field
- **WHEN** `--chain` runs on a copy of `benchmarks/bench-floor.json` with `"layout": "row"`
- **THEN** the last line is `RESULT      exit 0 — green, but 2 soft warnings: mention them at the review gate`, without a tail

#### Scenario: An open nesting on a bare spec
- **WHEN** `--chain` runs on a bare spec with a component `k` that holds function `f`, a capability `cap` outside it and a `realization` line from `f` to `cap`
- **THEN** the last line ends with `— the spec is bare: fix the open nesting case in the model first (`--nest`, without `--pin-layout`) and run again`

### Requirement: --chain runs all checks in one call
`python3 archimate-view.py spec.json --chain` SHALL, in one process and in a fixed order, validate the spec, collect the soft warnings, write the SVG, run the nine geometry checks, the nesting check and the diagram checks, make the PNG and write one report to stdout. Only an error in the spec or in the call stops the chain early; findings never stop it.

#### Scenario: A bare spec goes through every step
- **WHEN** `python3 ../../scripts/archimate-view.py order-process.json --chain` runs from `plugins/archimate-kit/skills/view/references/examples`
- **THEN** the exit code is 0 and stdout holds the lines `SPEC`, `DIAGRAM`, `GEOMETRY`, `NESTING`, `CANVAS` and `PNG` in that order, each at the start of a line
- **AND** `order-process.svg` exists next to the spec, with `viewBox="0 0 1174 371"`
- **AND** stderr is empty

#### Scenario: An error in the spec is the only short circuit
- **WHEN** `--chain` runs on a spec with an element of the type `Application_Widget`
- **THEN** the exit code is 2 and stderr shows an `ERROR` line that contains `unknown element type 'Application_Widget'`
- **AND** stdout is empty and no SVG or PNG is written

#### Scenario: A broken notation-rules block is also an error in the spec
- **WHEN** `.archimate-kit/house-rules.md` in the working directory holds a `json notation-rules` block with invalid JSON and `--chain` runs on a spec without nesting
- **THEN** the exit code is 2 and stderr shows an `ERROR` line that contains `the notation-rules block is not valid JSON`
- **AND** no SVG is written, because the house rules are loaded before rendering

### Requirement: A route the 2D layout sets is not a manual route
A route that the 2D layout sets itself (a line moved by port spreading) SHALL NOT count as a route override in the `Metrics:` line of the chain, and SHALL NOT carry `(manual)` after its direction in the relationship table of `--measure`. After `--pin-layout` it sits in the spec as an ordinary `route` and does count.

#### Scenario: The bare benchmark spec bench-median
- **WHEN** `--chain` runs on `benchmarks/bench-median.json`
- **THEN** the `Metrics:` line contains `0 route overrides`
- **AND** after `--pin-layout` to `pinned.json` and `--chain` on `pinned.json`, the `Metrics:` line contains `6 route overrides`
- **AND** in the relationship table of `--measure`, the line `e14 → e18` has the direction `vertical` on the bare spec and `vertical (manual)` on `pinned.json`
