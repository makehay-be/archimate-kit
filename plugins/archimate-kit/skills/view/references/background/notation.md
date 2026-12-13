# Notation: background

> **What this is.** Shape, color and icon, the relationship ends, the theme, the rationale behind the layout principles, and the full limitations: everything that belongs with [`../notation.md`](../notation.md) but is not decision information for the moment of writing. The core keeps its section numbers §2, §5, §5.1, §6, §8 and §9; the headings here start with the number of the core section they belong to. The rules themselves are in the core. Read only the section a reference points to.

> Two things set this route apart from a diagram-from-text tool. First, **the spec separates model from layout**, so you can adjust the diagram without touching the model. Second, **the three notation rules are enforced by the script** (`../notation-rules.md`): where elsewhere they are reading rules you can forget, here the script fails loudly.

## 2. Vocabulary: explanation

In the spec, an element type is named **exactly like the Archimate-PlantUML macro** (`Application_Component`, `Business_Role`, `Technology_Node`, `Strategy_Capability`, …). That is not a cosmetic choice: it makes a spec a one-to-one translation of a PlantUML block, and both media share one vocabulary. A diagram can switch notation this way without redoing the model.

**The full element list of ArchiMate 3.2** is supported: 63 macro names. An unknown type fails loudly with the full list of valid types, so you notice it at once, not only when you see the diagram.

**The names themselves are left out of this file on purpose.** They are on the library diagram in §3 below, which is generated from `TYPES` itself. A table of 63 names in this file would bring back exactly the sync problem that diagram removes: the code changes, the text does not, and nobody notices. To find the key for one element, run `python3 ../../scripts/archimate-view.py --types`: it prints the vocabulary compactly (the macro names per layer, then the relationship types and the alias; about 1.6 KB instead of the diagram's roughly 32 KB), from the same tables as the validation, with no spec and no file. The diagram stays the source for shape and icon: there the macro name is in gray under each box.

- **Junctions are points, not boxes.** `Junction_And` and `Junction_Or` get their own shape (`point`): a fixed 18px dot, filled for *and*, hollow for *or*, with the (usually empty) label below it instead of inside. So they are included, not skipped; a junction with children fails loudly, because a junction is a point on a relationship, not a container. *The 18px is not aesthetics: the router's alignment test asks for more than 16px of overlap, so with a smaller dot a line to a junction could never be recognized as 1D.*

## 3. Shape, color and icon

> **The whole library in one picture.** Every element type with its shape, layer color, stereotype icon and macro name, plus the eleven relationship line ends. **Generated from `TYPES` and `RELATIONS` themselves** with `--library`, so this diagram cannot drift out of sync with what the generator draws: every box goes through the same drawing function as in a real diagram, and every line through the same markers. Add a type and it appears on the next run.

![notation library](../notation-library.svg)

*Regenerate with `python3 ../../scripts/archimate-view.py --library ../notation-library.svg` after every change to the types or relationships in `scripts/archimate_kit/data/archimate-3.2.json`, or to an icon. Do not edit the SVG by hand.*

The tables below give the *rule* behind that diagram: why a shape is the shape it is. For "which type looks like what", the diagram is faster.

**Color per layer**: the Archi default colors, so an SVG render and a PlantUML render read as siblings. No aspect coloring per Wierda §13.4.

| Layer | Fill | Border |
|---|---|---|
| Strategy | `#F5DEAA` | `#A98F49` |
| Business | `#FFFFB5` | `#A3A339` |
| Application | `#B5FFFF` | `#3D9797` |
| Technology **and Physical** | `#C9E7B7` | `#5F8F4B` |
| Motivation | `#CCCCFF` | `#6767BE` |
| Implementation & Migration | `#FFE0E0` | `#BE7878` |
| Other *(Grouping, Location, junctions)* | `#F2F2EF` | `#8C8A82` |

> **Physical shares the Technology color on purpose.** That is not laziness but the standard: physical elements belong to the technology layer and so get the same green. The consequence is that the two layers cannot be told apart by color, only by icon. That is why the library diagram puts them under separate headings.

**Shape per element kind.** Shape follows the *kind*, not the layer, so one glance tells behavior from structure, whatever layer you are in. Behavior elements get rounded corners (service = stadium `rx=11`, process/function/interaction/event `rx=6`), structure elements square corners (`rx=2`), motivation elements an **octagon** (cut corners, as the standard prescribes), passive objects with a bar notation (Business Object, Contract, Data Object) a full-width **header bar**, `Grouping` a **dashed border**, and a junction a **point** (`../notation.md` §2).

> **The header bar and the icon must not touch.** In the `header` shape the shape itself carries notation (the bar), and a stereotype icon sits at the top right as well. If the bar sits too high, it runs straight through the icon and neither reads well. The bar therefore sits at 23px, well below the icon (which sits at 8–19px). Whoever changes the icons or the header bar must keep checking the two against each other.

**Icon.** Every element carries its stereotype icon at the top right, drawn as SVG paths after the official ArchiMate symbol. That icon is what makes `label/no-type-suffix` possible: the type is in the picture, so it no longer goes in the label.

**Icons are reused where ArchiMate reuses them**: 63 types on 42 glyphs. One process arrow for Business/Application/Technology Process, one function chevron, one interaction disc, one event pennant, one service stadium, one collaboration pair, one interface lollipop, one wavy edge for both Representation and Deliverable, one cylinder for both Business Role and Stakeholder. That is not an economy but the language itself: those symbols mean the same kind, and the layer color says which layer you are in.

> **An icon that does not read is a bug in the icon.** Two pairs are close and were pulled apart on purpose: **Goal** is the bullseye without an arrow and **Outcome** the same bullseye with one; **Requirement** is the parallelogram without a dividing stroke and **Constraint** the one with it. The same trap caught the Driver earlier, where a circle with a continuous cross read as a *crosshair* instead of a steering wheel; it now has a hub with four separate spokes. Whoever adds or changes an icon re-renders the library diagram and looks at it; the shape is right only when it is recognizable without a caption.

## 4. Relationships: the line ends carry the meaning

This is where a naive SVG render falls short fastest: it is tempting to serve four relationship types with two markers. In ArchiMate the ends *are* the semantics, so all eleven are fixed. The table below names them; they are **drawn** at the bottom of the library diagram in §3 below, where you can compare them side by side. That is usually what you need, because the difference between serving and triggering is a filled versus an open arrowhead.

| Relationship | Line | Source end | Target end |
|---|---|---|---|
| Composition | solid | filled diamond | — |
| Aggregation | solid | hollow diamond | — |
| Assignment | solid | filled dot | filled arrowhead |
| Realization | dotted | — | hollow closed triangle |
| Specialization | solid | — | hollow closed triangle |
| Serving | solid | — | open arrowhead |
| Triggering | solid | — | filled arrowhead |
| Flow | dashed | — | filled arrowhead |
| Access | finely dotted | — | small open arrowhead |
| Influence | dashed | — | open arrowhead *(the label carries the modality)* |
| Association | solid | — | — |

## 5. The spec: explanation

`title_suffix` (optional, top level next to `title`/`desc`): short, non-bold text right after the title on the same header line, for a short side note (for example "draft, not yet reviewed") that does not deserve its own sentence in `desc` but must sit right by the title. If the field is missing, nothing appears next to the title.

The x position is an estimate based on the length of `title` (like the rest of this generator, which works without real text measurement) and ignores the canvas width `W`, which is itself set by the elements, not by the title. With a long `title` and `title_suffix` together, the suffix can therefore fall off the canvas instead of only crowding the title. Keep the combination short, or put the side note in `desc` if it does not fit on the header line.

That separation is the core of the route: the model stays the source of truth, the layout can be adjusted without touching the model, and conversely a model change updates the diagram without your having to redraw it.

**Layout model: nesting-aware auto-sizing with overrides.** Containers are computed from their children (inner margin, a header band that grows with a multi-line label), and **siblings get the same size** so their edges form one column (`../notation.md` §5.1 principle 5). Fitting a parent around its children by hand becomes unmanageable once the nesting table makes nesting dominant. Everything can still be overridden with `pos`/`size`/`route`/`anchor`.

### 5.1 principle 1: why one dimension

**1. Keep every arrow in one dimension.** Purely horizontal or purely vertical: no diagonals, and no staircase unless there really is no other way. A line with a bend asks the reader to follow it; a straight line is read at a glance. If one leg does not work, two or three *straight* legs are better than one slanted one.

### 5.1 principle 2: why centers on one axis

**2. Elements with a vertical arrow between them: centers on one axis.** Align their horizontal centers; the arrow then falls on that axis automatically and is centered under the upper element. Because the generator centers children in their container, this carries through into the nesting: three containers centered on each other give one vertical axis on which all the arrows between them lie. Containers of equal width at the same `x` are the simplest way to achieve this.

### 5.1 principle 3: stretching children, and the round-trip arrows

- If two children of the same container must each fall on the band of a target, with the two targets far apart, **stretch the children, not the `gap`**. Both put them on the right band, but `gap` leaves the container half empty and `size` fills it: the same alignment, a different diagram.

> **Two arrows between the same two elements.** If a relationship runs there and back (for example a flow to a topic and a serving back), an automatic route lays them exactly on top of each other. Give each its own axis: two parallel verticals with tens of pixels between them, with their labels left and right of the pair instead of in the middle.

### 5.1 principle 4: why, checked by script, and the baseline

**4. An arrow must be longer than its own label.** This is the most common readability problem and it is purely geometric: the label sits on an opaque label area in the middle of the arrow, so if that area is larger than the arrow, the relationship disappears and the reader is left with only text between two boxes. So measure not only whether two elements are aligned, but also whether there is **enough room** between them. Three remedies, and which one works depends on the direction of the arrow:

Two rules of thumb follow from this. For a **vertical** arrow, *length* is the bottleneck: lengthen it, or put the label beside it. For a **horizontal** arrow, *width* is the bottleneck: lengthen or wrap. And watch arrows between two nested siblings: by default they are only 15px apart, which is too short for any label.

> **This principle is checked by script.** It was the only one checked nowhere, while above it is called "the most common readability problem"; the eye was the only check. Now there are two routes: `archimate-view.py --check-geometry` fails on a label that fully covers its arrow (check 6, `LABEL ON ARROW`), and `--measure` shows the **gradient**: how much margin every arrow has left, so you see a tight one coming before it tips over.
>
> It is measured against the **longest segment**, because that is where the router puts the label; a relationship with its own `anchor` is skipped, because then the label's position is your choice, not the router's.
>
> The baseline over 26 existing specs: **zero violations**, but nine relationships with less than 20px of margin, and the tightest at **+1px**. So the eye was right, but with little slack.

### 5.1 principle 5: the corpus and the exceptions

**5. Also align what shares no arrow.** The first four principles are about elements connected by an arrow; this fifth one is about the rest. If two elements sit one above the other and can just as well share the same `x`, do that. If they sit side by side and their y-band can match, do that. No arrow enforces it, but the eye reads a shared edge as a column and a stray edge as sloppiness.

> **Inside a container the generator does this itself.** **Siblings get the size of the widest sibling** (in a `column`) **or the tallest** (in a `row`). Before that, each child got its own natural size and was centered separately, so the edges of a column frayed. Over a corpus of 57 auto-laid-out column containers, that held for **43**; two Application Services in the same Application Interface, for example, differed by 19px in width, so neither edge lined up.

> It is **free in canvas size**: the container was already as wide as its widest child, so this only fills the slack that otherwise showed as an uneven edge. All thirty specs kept exactly their size after the change.

> **Three exceptions.** A child with its own `size` is left alone: that is the author's deliberate choice and the escape from this rule. A junction is a point on a relationship and is never stretched. And as soon as **one child carries its own `pos`**, the generator leaves the whole container alone: then there is a hand-placed 2D grid (`../notation.md` §8), and the inner width is not that of a column but that of the widest box in a grid; giving the siblings the same size would break the diagram there. *Without this guard, every sibling in a grid would take the width of the widest box, and the diagram would grow wider for nothing.*

> **Flush edges or centers on one axis?** With an **arrow** between them: centers (principle 2), so the arrow falls on the axis by itself. Without an arrow: **flush**, on the edge that faces the rest of the diagram. Align a column on the left to the left; align a column on the right to the left too if the arrows come from the left. Boxes of unequal width on one shared center axis look messier, because then every edge jumps.

### 5.1 principle 6: why not from above, and what it changes in the layout

**6. Do not let an arrow enter a nested box from above.** A container carries its label in the **header band** at the top, left-aligned. A line that enters the box from above runs straight through that text, and because the generator *centers* a child by default, the arrow nearly always lands right on the first half of the label. The other three sides carry no text, so entering there is free. That makes this a rule about **order**, not about alignment: where you put an element determines along which edge its arrows arrive.

Note that the header band **grows with a multi-line label** (29.5px for one line, 43 for two, 56.5 for three): precisely the containers with a long name (capabilities, components with a system name added) have the widest and tallest strip of text to get through. This rule can drive several layout choices at once: put a role *above* its component so the flow runs upward, place two capabilities *side by side* instead of stacked so the triggering between them becomes horizontal, or widen a container so the realization enters along an empty stretch of header band.

### 5.1 principle 7: why the consumer on the left, and the call direction

**7. Put the consumer on the left when the diagram is about exposure.** The first six principles are about the *shape* of an arrow; this seventh is about the side where a diagram **starts**. If a view is in essence about how functionality is exposed (a portal on an API landscape, a report on a source system, a channel on a backend), put the party that **consumes on the left** and the systems that expose it on the right. Consumption then reads left to right: first who looks, then what they look at, and the nesting depth increases as you go right. That is not the same as the landscape tip below: that tip says a chain must lie as a band, this principle says which end of that band is the start.

- **If that flow carries a call instead of data** (a label such as «request/reply» is the signal), **then the mirroring is the moment to turn it around to the call direction.** With the requesters on the left, a data flow drawn from the API makes every arrow point backward; the fix is to model the call, `requester → gateway → API`, in **both** notations. So a mirroring is also a model check: it shows whether you modeled the data flow or the call.

### 5.1 principle 8: an example

*An example: a message corridor that leaves along the right edge of a service runs right-down-left-up; via the bottom edge it runs down-left-up. Four legs become three, and the line reads as "the message leaves the chain downward" instead of as a detour around a box. The script checks see no difference (both variants can have zero crossings and zero line-through-box), so this is a principle for the eye, not for a script.*

### 5.1 No portrait: folding and the vertical stack

> In practice: lay a chain as a **band from left to right**, put parallel branches as **lanes one below the other**, and let the end point finish on the right. Width is not free: a 2300px diagram renders on a ~1400px page with text at ~60%, so zooming in becomes necessary. **Folding** is then the remedy, and it is a trade: each step gains width but costs height, and leaves an empty quadrant where the band just ran. That trade is worth it once **text size** becomes the bottleneck: fold when the larger text on the page outweighs the extra height and the empty quadrant. So fold for readability, not for aspect ratio.

What these principles do *not* remove is an arrow that must **leave a vertical stack sideways**. If an element sits at the bottom of a column of three and must go to something at the top of the diagram, every straight vertical is blocked by its own column mates; then an L through a free gutter beside the column is the best there is. Expect one such line per diagram and choose the gutter deliberately: a gutter cut by three horizontal arrows costs three crossings, a gutter next to it only one.

## 6. What the script enforces: explanation

> **`--measure`: the geometry in numbers, for when you are placing.** Where `--validate` gives a *verdict*, `--measure` gives the **measurements**: per element the computed box (`x`, `y`, `w`, `h`, header band height, parent, and whether `pos`/`size` is pinned), per drawn relationship the **arrow length against its own label area** with the margin, and per bend **exactly how much overlap is missing** to get the route into one dimension after all, distinguishing a deliberate `route` override from a real misalignment.
>
> That last part is the difference between *"these two are not aligned"* and *"you are 3px short"*. The 16px threshold the router uses is thus in the report instead of hidden in the code. The placement work of `../notation.md` §5.1 no longer needs hand calculation.
>
> It never fails: it is a report, not a check. The hard test of principle 4 is in `archimate-view.py --check-geometry`.

> **What it does not check.** The script checks the **type pair of every nesting**. Whether a relationship between two types may exist at all in the ArchiMate metamodel, it does not check; *Mastering ArchiMate 3.2* remains the language source for that. **So a spec that validates is not automatically a correct model.**

> **The reverse question: which nesting are you missing?** `--validate` guards the nestings you *have*. What it by definition cannot see is the nesting you did *not* make: a relationship that the nesting table says should be containment but stays a line. And the table is binding: nesting is the **preferred notation** as soon as the type pair is in the table, not a trade-off per diagram.
>
> ```bash
> python3 ../../scripts/archimate-view.py spec.json [spec2.json …] --check-nesting
> ```
>
> Two checks. **A** goes through every drawn relationship whose type pair has its own row in the nesting table, and gives one of three verdicts: `OPEN` (can nest and does not, either directly or via the capability wrapper when the child is already in its system), `multiple` (the child realizes two capabilities, so "exactly one" fails and the line should stay) and `blocked` (the child already has another parent and there is no capability layer in between that would still allow it). **B** turns the question around for data objects: which free-standing object is touched by only one component? That is needed because `Application_Component ⊃ Application_DataObject` is a **composition**, while a model taken over from PlantUML only has an `access` relationship, so check A can find nothing: the relationship still has to be added.
>
> Both give candidates, not rulings: whether an object really exists only inside that component remains your judgment. Exit code 1 as soon as anything is open. *Why it exists: a model translated from a textual diagram block keeps every relationship as a line, and a line where the table asks for nesting reopens a trade-off the table already settles. This makes the question a script check instead of a matter of remembering.*

## 7. Theme

**Fixed light background** (`#FCFCFA` with border `#E7E5DD`), no dark mode. Every diagram draws its own light background, so it looks identical in every theme and on every device. **Do not "improve" it with `prefers-color-scheme`**: that loses the consistency across a whole set of diagrams.

Where and how you embed the diagram depends on your target environment; see `../procedure.md` §8.

## 8. Limitations, in full

The core (`../notation.md` §8) carries the five points an agent needs while placing. Here they are with their history; the references from error messages and from the symptom table of `../procedure-red.md` §B point to these numbers.

### 8.1 No text measurement

**No text measurement.** Without a renderer, label width is an estimate per character, generous on purpose. `--validate` warns when a label overflows its box; `size` is the override.

### 8.2 Auto-layout is one-dimensional per container

**Except on a bare spec.** If a spec carries no layout field anywhere and at least one line, the generator lays it out in 2D itself: per group of siblings, layers following the arrows, empty bands squeezed out, then a search (layer, order, direction; greedy, simulated annealing with a fixed seed, greedy again) until the geometry check counts as few findings as possible, then as few bends and lines over a container header as possible, then at most 1400px wide. Siblings in the same layer get the same size. If several lines arrive on the same side of a box, each gets its own port along that side, in order from the corner to the far side; an L route may be mirrored (vertical first) if that way it touches fewer boxes or headers, and a port under a container header moves beside the label text. `--pin-layout` writes the result into the spec as `pos`/`size`, and the rerouted lines as `route`; from that moment on, or as soon as the spec carries one layout field, what follows applies. A line over the label text or the icon of a container it enters or leaves is a soft warning (`--measure`, section "line over container header"), not a finding: a finished diagram may do it on purpose.

**Auto-layout is one-dimensional per container.** A container lays out its children in one `row` or one `column`, and gives them the same size so the edges align (`../notation.md` §5.1 principle 5). As soon as a container needs a **2D grid** (and every component with more than three children that each need their own arrow band does), give each child a `pos` and the container a `size`. **Note:** from that moment on, the generator stops giving the children of that container the same size, because in a grid "the widest sibling" is not a column width. So you are responsible for the alignment there yourself. That is not a bug, but it is the **real cost per diagram**: the work goes into hand-placing the children of a grid, not into `route` overrides. To make the SVG route faster, work on the *placement*, not on the routing.

### 8.3 Routing is simple

**Routing is simple.** Orthogonal L/Z routes between the nearest box edges, without crossing minimization. If a route falls on a box, give it a `route`. Expect a few overrides per diagram at first; with the layout discipline of `../notation.md` §5.1 that soon drops toward zero.

### 8.4 Count crossings; do not estimate them

**Count crossings; do not estimate them.** That also goes for other geometry errors that `--validate` does not see. `archimate-view.py <spec.json> --check-geometry` counts them all at once: **crossing lines**, **lines that run straight through an uninvolved box**, **overlapping boxes**, **children that sit in the header band of their own parent**, **children that protrude from their parent**, **labels that cover their own arrow**, **relationship labels that fall over the box of another, uninvolved element**, **a manual `route` whose raw start or end point did not lie on the edge of the source or target element, respectively** (see §8.8), and **parallel lines of two different relationships that run less than 20px apart** (check 9, `CLOSE PARALLEL`: two parallel lines never intersect and so escape the crossing check, but on the diagram they merge, with colliding labels). By eye you easily miss them: crossings are easy to undercount, two containers can overlap by a few pixels without a single arrow bending or crossing, and a label can fall over the text of an entirely different element without a line running through it anywhere. Run the script before you call a layout "clean". If you want to see not the violation but the **margin** (which arrow is tight?), run `--measure`, which also shows line-through-box and label-over-element as a preview.

### 8.5 A manual pos skips the parent's header band

**A manual `pos` skips the parent's header band.** Auto-layout puts children neatly below the header band; `pos` by definition ignores it, and then the child slides over the second line of the container label: visually exactly as wrong as a line through a box, but the overlap check does not see it, because a child *belongs* inside its parent. That is the fourth check above. Get the lower bound right: the header band is **29.5px** for a one-line label, 43 for two lines and 56.5 for three (`header_band` in the generator).

### 8.6 A container with its own size no longer grows around its children

**A container with its own `size` no longer grows around its children.** "Containers are computed from their children" holds only as long as you do not size the container yourself; once it gets a `size`, that size is hard, and a child placed too wide or too low simply sticks out. That is the fifth check. You only run into it with **2D placement**. *A container that computes its own size cannot have this problem; only a hand-set `size` can.*

### 8.7 route waypoints are tied to the current box sizes

**`route` waypoints are tied to the current box sizes.** If a label changes so that a box changes size, the waypoints must be checked again; no check flags this. They may lie outside every element (a corridor under the diagram is exactly what they are for), and they count toward the canvas size.

### 8.8 A route is the whole path, with snapped ends

**A `route` is the whole path, with snapped ends.** The waypoints in between, the real reason to use `route`, are drawn unchanged. But the first and last points are always snapped to the nearest edge point of the source or target element, respectively (the same edge logic as the automatic router), so an arrow can never again start or end **detached beside** its box, not even with a typo in the coordinates. That does change where exactly the arrow arrives: if you put an end point far from the intended side, it snaps to the nearest edge instead of to the side you had in mind. `archimate-view.py --check-geometry` (check 8, `DETACHED END`) therefore reports how far the raw number in the spec was from that edge, in pixels, so you see a misjudged margin before it makes the arrow arrive somewhere other than intended. *Why it exists: a margin estimated by hand instead of taken from `--measure` can put an end point well away from its box, and no other check catches that; without this check, only the eye on the rendered diagram would.*

### 8.9 Two parallel lines never cross, and so slip through the crossing check

**Two parallel lines never cross, and that is exactly why they slip through the crossing check.** If two separate relationships lay their auto-routed lanes less than 20px apart, over more than 16px of length (the same 16px the router uses), then on the diagram one line falls over the other, and their two labels land on the same point: one label disappears behind the other. That is check 9 (`CLOSE PARALLEL`). The typical case is a round-trip pair between the same two elements, where both land in the middle of the overlap; then the distance is 0px. The message names both relationships, the distance, the stretch over which they run side by side, and how many px one of the two lanes must move; **which** box or lane moves (or whether one of the two gets its own `route`, as a round-trip pair is often solved with two fixed heights) remains your judgment. Only orthogonal segments in the same direction count; a slanted segment of a manual `route` does not.
