# archi-native-export Specification

## Purpose
The Archi export (`archimate-view.py --archi`) translates the same spec as the SVG route into Archi's own `.archimate` format, editable in Archi or Archi Online. On request it also builds a shareable viewer link that carries the whole model. It runs fully offline and reuses the generator's layout and routing.

## Requirements

### Requirement: A spec becomes an .archimate file
With `python3 archimate-view.py spec.json out.archimate --archi`, the script SHALL write an `.archimate` model, print `OK out.archimate` and exit 0. The model has `version="5.0.0"`, the spec title as its name (`Model` without a title) and exactly one view, with id `view-root` and `connectionRouterType="0"`.

#### Scenario: Example generator chain
- **WHEN** `python3 archimate-view.py generator-chain.json out.archimate --archi` runs
- **THEN** the output is `OK out.archimate`, the exit code is 0, `out.archimate` parses as XML, and it contains `id="model-root" version="5.0.0"` and `<element xsi:type="archimate:ArchimateDiagramModel" name="Modeling chain — how an ArchiMate view becomes an SVG" id="view-root" connectionRouterType="0">`

#### Scenario: Without a title
- **WHEN** the spec has no `title`
- **THEN** the model name and the view name are `Model`

#### Scenario: Same spec, same file
- **WHEN** the same command runs twice
- **THEN** the two `.archimate` files are byte-identical

### Requirement: Elements and relationships go into fixed folders
The script SHALL put the elements into folders by layer (`Business`, `Application`, `Technology & Physical`, which also holds the physical types and reads `Technology &amp; Physical` in XML, and `Other` for everything else), all relationships into the folder `Relations` and the view into the folder `Views`; an empty folder stays as an empty tag.

#### Scenario: Elements by layer
- **WHEN** a spec has Application_Component `c` and `e`, Technology_Node `n`, Technology_SystemSoftware `s`, Junction_Or `j` and Grouping `g`
- **THEN** `c` and `e` are in `Application`, `n` and `s` in `Technology & Physical`, `j` and `g` in `Other`, and `Business` stays an empty tag `<folder name="Business" id="id-folder-business" type="business"/>`

### Requirement: Each of the 63 element types gets its own Archi class
The script SHALL map each of the generator's 63 element types to its own Archi class, without any type falling back to the `Grouping` default, even when the class name differs from the type name or drops the layer prefix.

#### Scenario: All types in one spec
- **WHEN** a spec has each of the 63 types as a root element
- **THEN** the folders hold 63 elements (14 in `Business`, 9 in `Application`, 17 in `Technology & Physical`, 23 in `Other`), with 61 distinct Archi classes and exactly one `archimate:Grouping`

#### Scenario: Class names that differ
- **WHEN** a spec has Technology_SystemSoftware, Business_Contract and Application_DataObject
- **THEN** these become `archimate:SystemSoftware`, `archimate:Contract` and `archimate:DataObject`

#### Scenario: Alias
- **WHEN** a spec has the alias type Other_Grouping
- **THEN** the element becomes an `archimate:Grouping`

### Requirement: An Or junction gets a type attribute
The script SHALL write both Junction_And and Junction_Or as the single Archi class `Junction`, and only the Or variant SHALL have `type="or"`.

#### Scenario: And and Or
- **WHEN** a spec has a Junction_And and a Junction_Or
- **THEN** the And is a `<element xsi:type="archimate:Junction" name="…" id="…"/>` without `type` and the Or is a `<element xsi:type="archimate:Junction" type="or" name="…" id="…"/>`

### Requirement: Each relationship type gets an Archi relationship class
The script SHALL write each relationship as an `<element>` in the folder `Relations`, with id `rel-<n>` (a sequence number from 0), the class of its type (`association` falls back to `AssociationRelationship`) and the label as `name`; the lines of a label that is a list are joined with `&#10;`.

#### Scenario: Classes by type
- **WHEN** a spec has eleven relationships, one of each type in the generator, in the order composition, aggregation, assignment, realization, specialization, serving, triggering, flow, access, influence, association
- **THEN** the classes are `CompositionRelationship`, `AggregationRelationship`, `AssignmentRelationship`, `RealizationRelationship`, `SpecializationRelationship`, `ServingRelationship`, `TriggeringRelationship`, `FlowRelationship`, `AccessRelationship`, `InfluenceRelationship` and `AssociationRelationship`

#### Scenario: Label as a list
- **WHEN** the second relationship of the spec, a `flow` from `c` to `j`, has the label `["lbl", "two"]`
- **THEN** the file has `<element xsi:type="archimate:FlowRelationship" name="lbl&#10;two" id="rel-1" source="c" target="j"/>`

### Requirement: Nesting becomes XML structure
The script SHALL write a nested element as a `<child>` inside the `<child>` of its parent, with `<bounds>` relative to the parent and `textPosition="0"` on every element that has children; the relationship behind a nesting stays in the model, but gets no `sourceConnection` in the view.

#### Scenario: Component in a node
- **WHEN** Technology_Node `n` (at x=26, y=42) has a child `c` (Application_Component) through `serving`
- **THEN** `<child … id="view-c" archimateElement="c">` sits inside `<child … id="view-n" archimateElement="n" textPosition="0">`, with `<bounds x="13" y="30" width="134" height="46"/>` for `c`

#### Scenario: The nesting relationship stays in the model
- **WHEN** the same model is written
- **THEN** `rel-0` exists as a `ServingRelationship` from `n` to `c`, but `conn-rel-0` does not exist

### Requirement: The layout matches the SVG's
The script SHALL take the size and position of every element from the same layout and routing as `archimate-view.py`, so the view draws the same as the SVG of the same spec.

#### Scenario: Generator chain
- **WHEN** `generator-chain.json` is written to `.archimate`
- **THEN** there are 18 `view-` objects whose absolute position (the relative `bounds` summed along the parents) is within 1px of the x, y, w and h that `python3 archimate-view.py generator-chain.json --measure` shows, and 10 `sourceConnection`s against 10 `<polyline class="ln"` in the SVG

#### Scenario: All relationships stay in the model
- **WHEN** the same file is written
- **THEN** `Relations` holds 21 relationships, 11 of them nesting relationships without a connection

### Requirement: A route becomes a series of bendpoints
The script SHALL write each relationship that is not nested as one `sourceConnection` in the diagram object of its source, with one `<bendpoint>` per route point, relative to the centers of source and target; the first and last points are pushed `NUDGE` px outward along the ray from the box center.

#### Scenario: Straight line of 200px
- **WHEN** `a` (pos [26,42], size [100,40]) and `b` (pos [326,42], size [100,40]) share a `flow`
- **THEN** the diagram object of `a` has a `sourceConnection` with `<bendpoint startX="54" startY="0" endX="-246" endY="0"/>` and `<bendpoint startX="246" startY="0" endX="-54" endY="0"/>`

#### Scenario: L route
- **WHEN** an automatically routed relationship has two legs
- **THEN** its `sourceConnection` has three bendpoints

### Requirement: --link gives a shareable viewer link
With `--link` after the spec and the output path, the script SHALL print a second stdout line after the `OK` line, `https://archi-online.com/?mode=viewer#m=<payload>&view=view-root`, where `<payload>` is the full `.archimate` document, raw-deflated (without a zlib or gzip header) and base64url-encoded without `=` padding.

#### Scenario: Link for the example
- **WHEN** `python3 archimate-view.py generator-chain.json out.archimate --archi --link` runs
- **THEN** the output has two lines, `OK out.archimate` and a URL that matches `^https://archi-online\.com/\?mode=viewer#m=[A-Za-z0-9_-]+&view=view-root$`

#### Scenario: The payload is the document
- **WHEN** the payload is decoded with base64url and raw DEFLATE
- **THEN** the result is exactly the content of `out.archimate`

#### Scenario: Same spec, same link
- **WHEN** the command runs twice
- **THEN** the URL is identical both times

#### Scenario: Without --link
- **WHEN** the command runs without `--link`
- **THEN** stdout has only `OK out.archimate`

### Requirement: The export works fully offline
The script SHALL run without network access and upload nothing: it uses only the Python standard library, and the link carries the whole model itself in the URL fragment.

#### Scenario: Network connections blocked
- **WHEN** the script runs with `--link` while every network connection fails
- **THEN** it succeeds with exit 0 and the same output as with a network

### Requirement: An invalid spec produces no file
For a spec that fails validation, the script SHALL stop with the error message on stderr, without creating the target file.

#### Scenario: Unknown element type
- **WHEN** the spec contains an element of type `No_Such_Type`
- **THEN** stderr has `unknown element type 'No_Such_Type'`, the exit code is not 0 and `out.archimate` does not exist

### Requirement: A wrong call gives exit 2
`--archi` SHALL accept exactly two paths and, optionally, `--link`; `--link` without `--archi` is an error. Any other call SHALL give exit 2 with an `ERROR       command line:` line and the usage on stderr, without a traceback and without a file.

#### Scenario: One argument
- **WHEN** `python3 archimate-view.py spec.json --archi` runs
- **THEN** the exit code is 2 and stderr has an `ERROR       command line:` line with `too few arguments. Usage: archimate-view.py spec.json out.archimate --archi`

#### Scenario: --link without --archi
- **WHEN** `python3 archimate-view.py spec.json --link` runs
- **THEN** the exit code is 2 and stderr has `--link belongs to --archi.`

### Requirement: Project rows come from the house rules next to the spec
The script SHALL find project-specific nesting rows in `.archimate-kit/house-rules.md` by searching upward from the folder of the spec and, if that finds nothing, from the working directory.

#### Scenario: From the project root or a subfolder
- **WHEN** a spec nests Application_Component `c` in Technology_SystemSoftware `s` through `assignment`, `.archimate-kit/house-rules.md` has that nesting as a project row, and the script runs from the project root or from a subfolder
- **THEN** the output is `OK <path>` and the exit code is 0

#### Scenario: From another folder
- **WHEN** the same command runs from a folder outside the project, with a path to the spec
- **THEN** the output is `OK <path>` and the exit code is 0

### Requirement: --archi writes valid XML, even with characters that XML reserves
The script SHALL escape every title, name, id, source and target in the `.archimate` file as an XML attribute, so `"`, `&`, `<` and `>` in the spec give a valid file.

#### Scenario: Quotation marks and an ampersand
- **WHEN** `python3 archimate-view.py s.json s.archimate --archi` runs on a spec with the title `Say "hi" & <go>`, a component with id `a&b` and label `The "A"`, and a relationship with label `x"y`
- **THEN** the exit code is 0 and `s.archimate` parses as XML
- **AND** the model has the name `Say "hi" & <go>`, the element `a&b` the name `The "A"` and the relationship the name `x"y`
