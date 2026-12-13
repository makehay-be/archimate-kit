# drawio-export Specification

## Purpose
The draw.io export turns a spec with a layout into a `.drawio` file with ArchiMate 3.2 shapes, so a view becomes editable in draw.io. Nesting becomes a `parent` without a line, just as in the SVG, and the spec stays the source.

## Requirements

### Requirement: A spec becomes a .drawio file
With `python3 archimate-view.py spec.json out.drawio --drawio`, the script SHALL write a `.drawio` file that parses, with one cell per element and one edge per relationship that is not nesting, and print a line with the counts it wrote. Every element type of the generator except a junction SHALL get an ArchiMate shape (`shape=mxgraph.archimate3.application` with `appType`, `archiType` and the layer color); a junction SHALL be an ellipse (`ellipse`).

#### Scenario: Spec with a layout
- **WHEN** the script runs on a spec with `pos` and `size` on every element
- **THEN** the exit code is 0 and `out.drawio` parses as XML with unique cell ids

#### Scenario: An element with the id of an edge
- **WHEN** the script runs on a spec with the elements `a`, `e1` and `c` and the relationships `serving` `a` → `e1` and `serving` `a` → `c`
- **THEN** stdout is `out.drawio: 3 elements, 2 edges (0 relationships as nesting, without a line)` and the edges have the ids `e2` and `e3`

#### Scenario: A junction
- **WHEN** the script runs on a spec with a `Junction_And` `j` between two components
- **THEN** the cell `j` has a style with `ellipse;`

### Requirement: Nesting becomes a parent, without a line
A child in `children` SHALL get `parent=<container>` in draw.io, with x/y relative to the container, and a relationship that the generator treats as nesting SHALL NOT get an edge (`nesting/no-line-when-nested`).

#### Scenario: Nested element
- **WHEN** a component has a service as a child, connected by a composition
- **THEN** the service has `parent=<component>` and there is no edge between the two

### Requirement: Routes become anchors or waypoints
A `route` of two points on one x or one y SHALL give a straight edge with `exitX`/`entryX` anchors; any other `route` SHALL become the waypoints of the edge, with `orthogonalEdgeStyle`.

#### Scenario: Straight route
- **WHEN** a relationship has a route of two points with the same x
- **THEN** the edge has `exitX=`, `exitY=`, `entryX=` and `entryY=` and no waypoints

### Requirement: A spec without a layout gets the layout of the SVG; an unknown type fails loudly
If an element lacks `pos` or `size`, `--drawio` SHALL use the generator's layout, the same as the SVG's, computed on a copy: the spec itself stays unchanged. A spec with `pos` and `size` on every element SHALL pass through unchanged and give the same `.drawio` file as before. An unknown type SHALL stop with the generator's message on stderr after `ERROR`, with exit code 2 and no output file. A call with a number of paths other than two SHALL give exit 2 with `ERROR       command line:` and the usage.

#### Scenario: Bare spec
- **WHEN** an element has no `size`
- **THEN** the exit code is 0 and every shape in `out.drawio` gets a geometry
- **AND** the spec on disk is byte-identical to the one before the call

#### Scenario: Unknown type
- **WHEN** an element has the type `Business_Nonsense`
- **THEN** the exit code is 2, stderr starts with `ERROR` and the message names `unknown element type`
- **AND** there is no output file

#### Scenario: One argument
- **WHEN** `python3 archimate-view.py spec.json --drawio` runs
- **THEN** the exit code is 2 and stderr has an `ERROR       command line:` line with `too few arguments. Usage: archimate-view.py spec.json out.drawio --drawio`

### Requirement: A container in draw.io holds on to its children
An element with children SHALL become a container in draw.io that does not collapse and has its label at the top left (`container=1;collapsible=0;verticalAlign=top;align=left;…`); an element without children SHALL keep room for the icon on the right (`spacingRight=20`).

#### Scenario: Container and leaf
- **WHEN** `python3 archimate-view.py d.json d.drawio --drawio` runs on a spec with component `c` that nests function `f`, next to standalone components
- **THEN** the exit code is 0, the cell of `c` has `container=1;collapsible=0;verticalAlign=top;align=left;spacingLeft=8;spacingTop=4;recursiveResize=0;` and the cell of a standalone component has `appType=comp;archiType=square;spacingRight=20;`

### Requirement: Labels become HTML in draw.io
Draw.io reads a label as HTML (`html=1`). The export SHALL therefore HTML-escape `&`, `<` and `>` in a label, join a label that is a list with `<br>`, and give an edge label a white background (`labelBackgroundColor=#ffffff`).

#### Scenario: Special characters and a list
- **WHEN** an element has the label `Zero & <one>` and a relationship has the label `["a", "b"]`, and `--drawio` runs
- **THEN** `d.drawio` contains `value="Zero &amp;amp; &amp;lt;one&amp;gt;"` and `value="a&lt;br&gt;b"`

### Requirement: A relationship without a route becomes an anchored edge or an orthogonal edge
For a relationship without a `route`, the export SHALL follow the SVG router: fixed `exitX`/`entryX` anchors through the middle of the overlap when the two boxes overlap by more than `ALIGN_MIN` on one axis and are apart on the other, and otherwise `edgeStyle=orthogonalEdgeStyle` without waypoints, where the SVG draws an L route.

#### Scenario: Overlap on y and no overlap
- **WHEN** `x` and `z` overlap on the y axis and `c` and `y` overlap on neither axis, both without a `route`, and `--drawio` runs
- **THEN** the edge `x → z` has `exitX=1;exitY=0.717;exitPerimeter=0;entryX=0;entryY=0.283;entryPerimeter=0;` and the edge `c → y` has `edgeStyle=orthogonalEdgeStyle;rounded=0;`

#### Scenario: A small overlap gives an orthogonal edge, as in the SVG
- **WHEN** `a` (pos [26,42]) and `b` (pos [326,72]), both size [100,40], overlap by 10px on the y axis, a `flow` joins them without a `route`, and `--drawio` runs
- **THEN** the edge `a → b` has `edgeStyle=orthogonalEdgeStyle;rounded=0;` and no `exitX=`
- **AND** the SVG of the same spec draws an L route, `points="126,62 376,62 376,72"`

### Requirement: The draw.io page covers the drawing plus a margin
The export SHALL write an `<mxfile host="app.diagrams.net" agent="archimate-kit">` with a page that reaches `PAGE_MARGIN` past the outermost right and bottom edges of the elements.

#### Scenario: Page size
- **WHEN** the outermost right edge of the elements is at x=734 and the bottom edge at y=346, and `--drawio` runs
- **THEN** `d.drawio` starts with `<mxfile host="app.diagrams.net" agent="archimate-kit">` and has `pageWidth="774" pageHeight="386"`
