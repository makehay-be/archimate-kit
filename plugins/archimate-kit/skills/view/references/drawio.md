# draw.io export

`scripts/archimate-view.py --drawio` converts an archimate-kit spec into a `.drawio` file (XML) with ArchiMate 3.2 shapes, so a view can be edited further in draw.io or a draw.io viewer. It is an export on request, not a step in the check chain: the SVG diagram remains the source for shape and layout.

```bash
S=<SKILLDIR>/scripts
python3 $S/archimate-view.py spec.json out.drawio --drawio
```

A spec without a complete layout (`pos` and `size` not on every element) gets the same layout as the SVG, on a copy: the spec itself stays unchanged. A spec with `pos` and `size` on every element is used as is. The script first validates the spec with the generator (`validate()`): an unknown type or a breach of a notation rule (`nesting/no-line-when-nested`, `label/no-type-suffix` or `nesting/needs-allowed-relation`) gives the same message as the generator gives. No network and no extra package are needed; the output is readable, uncompressed XML.

## What it does

- **Coordinates.** In the spec they are absolute. A child in `children` gets `parent=<container>` in draw.io, with x/y relative to the top-left corner of that container; the container becomes `container=1`.
- **Nesting replaces the line.** A relationship that the generator treats as nesting (`_nest`: composition, aggregation, assignment, realization or another pair from the nesting table, also implicitly to a grandchild) gets no edge. All other relationships become an edge with `source`/`target`.
- **Straight lines.** A `route` of two points on one x (or one y) becomes a straight edge with `exitX/exitY/entryX/entryY` from the geometry of both boxes. Any other `route` becomes the path of the edge (waypoints, `orthogonalEdgeStyle`). Without a `route`, the script picks anchors if the boxes overlap by more than 16px on an axis, the same rule as the SVG router, and otherwise lets draw.io route orthogonally.
- **Labels.** A list as label becomes several lines (`<br>`); characters such as `<` and `&` are escaped.

## Style table

Every element uses `html=1;outlineConnect=0;whiteSpace=wrap;fillColor=<layer>;shape=mxgraph.archimate3.application;appType=<type>;archiType=<outline>;`.

| Layer | fillColor | Types (`appType`, `archiType`) |
|---|---|---|
| Business | `#ffff99` | Actor `actor`/square, Role `role`/square, Collaboration `collab`/square, Interface `interface`/square, Process `proc`/rounded, Function `func`/rounded, Interaction `interaction`/rounded, Event `event`/rounded, Service `serv`/rounded, Object `passive`/square, Contract `contract`/square, Representation `representation`/square, Product `product`/square |
| Application | `#99ffff` | Component `comp`/square, Collaboration `collab`/square, Interface `interface`/square, Function `func`/rounded, Interaction `interaction`/rounded, Process `proc`/rounded, Event `event`/rounded, Service `serv`/rounded, DataObject `passive`/square |
| Technology and Physical | `#AFFFAF` | Node `node`/square, Device `device`/(none), SystemSoftware `sysSw`/square, Collaboration `collab`/square, Interface `interface`/square, Path `path`/square, CommunicationNetwork `netw`/square, Function `func`/rounded, Process `proc`/rounded, Interaction `interaction`/rounded, Event `event`/rounded, Service `serv`/rounded, Artifact `artifact`/square, Equipment `equipment`/square, Facility `facility`/square, DistributionNetwork `distribution`/square, Material `material`/square |
| Motivation | `#CCCCFF` | Stakeholder `role`, Driver `driver`, Assessment `assess`, Goal `goal`, Outcome `outcome`, Principle `principle`, Requirement `requirement`, Constraint `constraint`, Meaning `meaning`, Value `amValue`, all `oct` |
| Strategy | `#F5DEAA` | Resource `resource`/square, Capability `capability`/rounded, CourseOfAction `course`/rounded, ValueStream `valueStream`/rounded |
| Implementation | `#FFE0E0` | WorkPackage `workPackage`/rounded, Event `event`/rounded, Deliverable `deliverable`, Plateau `plateau`, Gap `gap` (the last three without `archiType`) |
| Other | | Location (`Other_Location`, `Business_Location`) `location`/square with `fillColor=#efd1e4`; Grouping `grouping`/square with `dashed=1;fillColor=none;`; Junction_And / Junction_Or an ellipse (`fillColor=strokeColor` and white, respectively) |

Containers get `container=1;collapsible=0;verticalAlign=top;align=left;spacingLeft=8;spacingTop=4;recursiveResize=0;`; a frame without children gets `spacingRight=20;` so the text does not touch the icon (top right, 15x15).

| Relationship | Edge style (besides `html=1;`) |
|---|---|
| composition | `startArrow=diamondThin;startFill=1;startSize=10;endArrow=none;endFill=0;` |
| aggregation | same, with `startFill=0;` |
| assignment | `endArrow=block;endFill=1;startArrow=oval;startFill=1;` |
| realization | `endArrow=block;endFill=0;dashed=1;` |
| serving | `endArrow=open;endFill=1;` |
| access | `endArrow=open;endFill=0;dashed=1;dashPattern=1 4;` |
| influence | `endArrow=open;endFill=0;dashed=1;dashPattern=6 4;` |
| triggering | `endArrow=block;endFill=1;` |
| flow | `endArrow=block;endFill=1;dashed=1;dashPattern=6 4;` |
| specialization | `endArrow=block;endFill=0;` |
| association | `endArrow=none;` |

## Limitations

- **No compression.** The diagram is stored as plain XML in `<diagram>`; draw.io reads that, but a tool that expects only compressed diagrams does not.
- **No semantic nesting.** draw.io keeps only that a child sits in a container, not which relationship that represents. After an edit in draw.io, that link can no longer be read back; the spec remains the source of the model.
- **Access is derived.** The spec has no read or write direction; every `access` gets the arrowhead at the target (write notation).
- **One page, one diagram.** There is no legend and no note shape; the generator library (`--library`) and `--legend` remain the place for those.
- **Only the type table above.** The styles come from the same notation data as the generator (`scripts/archimate_kit/data/archimate-3.2.json`, field `drawio`). A type the generator does not know stops in validation; `test_notation_data.py` checks that every type and every relationship has a style.
- **Icons smaller than about 100x50** overlap the text; lay out with frames of that size or larger.
