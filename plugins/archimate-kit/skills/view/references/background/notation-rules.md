# Notation rules: background

> **What this is.** The rationale, history and full explanation behind [`../notation-rules.md`](../notation-rules.md). This file holds no behavior: what the agent does and what the script enforces are in the core, and the table (standard, tolerated, deviation) is only there. Read only the section a reference points to.

## Introduction: sources and deviation from the standard

> **Why they are kept apart from the ArchiMate standard.** They are *choices that were made*, not rules that follow from the language, even though they mostly match the standard. Keeping them apart shows what is convention and what is language, and lets a team set them differently on purpose (see `../house-rules.example.md`).

> Source for general practice: Gerben Wierda, *Mastering ArchiMate — Edition 3.2*. Section references (§7.8, §14.24, …) and SG11 (Style Guide 11, at the end of §13.3) refer to that book; it is not included here.

| Rule | Matches |
|---|---|
| **`nesting/no-line-when-nested`** | ArchiMate containment semantics; Wierda §13.1 (calm), §11.3 (pitfall 4) |
| **`label/no-type-suffix`** | Deliberately departs from Wierda §13.1/§13.6 (redundant label) |
| **`nesting/needs-allowed-relation`** | Wierda §7.8 (nesting notation), §7.9/§14.24 (encapsulation, by analogy), SG11 (calm); one row deliberately departs from the metamodel |

## nesting/no-line-when-nested: why, and the two halves of one rule

> **`nesting/no-line-when-nested` and `nesting/needs-allowed-relation` are two halves of the same rule.** `nesting/needs-allowed-relation` says *when you may nest* (which relationship may appear as containment). `nesting/no-line-when-nested` says what then *no longer gets added* (no line). The first picks the representation, the second removes the duplicate.

**Why.**

- **Nesting = the relationship.** In ArchiMate, nesting is a valid way to show composition/aggregation. The containment already carries the relationship; an extra arrow adds no information, only noise. This follows directly from Wierda's aesthetic principle, loosely after SG11: make the view as calm as possible without losing essential information.
- **It also looks odd.** A line between a box and the box it sits in suggests an external relationship that is not there. It also flirts with the pitfall of copying the metamodel literally (Wierda §11.3, pitfall 4): an element that points through a relationship to its own enclosure.
- **Consistency.** One fixed choice makes models readable by machine and by eye: the reader knows that containment = relationship, and does not look for a missing or duplicate line.

## label/no-type-suffix: why, and the legend example

**Why.**

- **A deliberate departure from Wierda, not a misapplication.** §13.6 actually prescribes redundant type labels; loosely after the book, that redundancy speeds up understanding enormously. But the generator already shows the official stereotype icon in the top-right corner of every element. Once the reader knows those icons (or can look them up in the legend), the text suffix adds nothing in practice.
- **A more compact diagram.** Every label gets shorter, so elements, and nested containers in particular, take less space. This matters once a diagram is already wide or deeply nested.
- **One central place instead of n repetitions.** The legend explains what the icons mean once per diagram instead of at each of the n elements, which makes it easier to maintain than n separate suffixes.

**In practice.** `archimate-view.py <spec.json> --legend` generates the line for you, with exactly the types that occur in this diagram:

```markdown
> Legend for the stereotype icons (<Type 1>, <Type 2>, …): [ArchiMate® 3.2 Specification — Reference Cards, free PDF, no account needed (The Open Group)](https://www.opengroup.org/sites/default/files/docs/downloads/n221p.pdf) · [full ArchiMate® 3.2 Specification (The Open Group, account required)](https://pubs.opengroup.org/architecture/archimate32-doc/).
```

## nesting/needs-allowed-relation: the direction per row, and why the rule exists

What a nesting *always* means is this: **the nested element belongs to its container.** Which way the underlying relationship runs is a second question, and the answer is not the same everywhere. In the great majority of cases the container is the **source**: a component realizes its service, a role is assigned to its process, a node hosts its component. But for refinement within the **motivation layer** it flips: a *requirement realizes the goal it is nested in*, so there the container is the **target**.

> **The direction is a property of the table row, not of the rule.** When this rule was set up, "the container is always the source" looked like a nice universal invariant. It did not hold: as soon as requirements are nested in their goal, the realization runs from the inside out. That is why **every row carries an explicit direction**. Whoever extends the table must fill in that column deliberately, and the generator checks it, so a reversed relationship fails loudly instead of silently producing a wrong reading.

**Why the rule exists.**

- **A calm view.** Every relationship that becomes a nesting is one less line to route. This applies SG11 directly: the information stays complete, the noise goes away. In a diagram with many carrier relationships (a node that hosts components, roles that perform processes), that is the difference between a tangle of lines and a readable diagram.
- **Nesting carries meaning that a line does not.** A component *inside* a node says "this runs there and nowhere else". The same message as a line leaves open whether the component also lives elsewhere. So containment is not just more compact here, but also more precise.
- **The table makes the rule checkable.** Because the type pair determines both the relationship *and* its direction unambiguously, the generator can validate every nesting. An error must fail hard instead of silently drawing a wrong form.
- **Readability was the real objection, and the table solves it.** Once several relationship types can appear as containment, a reader can no longer see *which* relationship a nesting stands for. The answer is the **type pair**: an `Application_Service` inside an `Application_Component` can only be realization, a `Business_Process` inside a `Business_Role` only assignment. That is why the table is exhaustive: as soon as you allow one ambiguous pair, *every* nesting in the diagram loses its unambiguity.

### Aggregation that does not nest: an example

> **An aggregation that *cannot* be nested usually points at the wrong level.** The two standard wildcard rows make **composition and aggregation always nestable**: there is no type pair they do not cover. If an aggregation in your diagram still runs as a line, there is exactly one possible technical cause: the target already has another parent, and an element has only one. Do not treat that as an exception to the rule but as a **signal about the model**: usually the aggregation then points one layer too deep. Move it to the carrier the target sits in, and it becomes containment by itself.
>
> An example: a plateau aggregates five `Technology_Service` elements that are each already nested in their node or system software, and the obvious conclusion is "so they stay five lines". Move the aggregation to the five **carriers** instead, and it coincides with the scope boundary the plateau already is: those lines become containment, and the diagram keeps only the lines that carry something the nesting does not show.
>
> Note what this does *not* say. An aggregation may stay a line when you deliberately want to show the target under a *different* parent: the containment can show only one. The signal is a question to the model, not an automatic correction.

## Standard: the mirror row

> **The environment contains its system software, and watch out for the mirror row.** `Technology_Node ⊃ Technology_SystemSoftware` is standard and not tolerated, because system software in ArchiMate is a **specialization of Node**: composition between nodes is ordinary language, not an encapsulation exception. Without this row a **deployment overview** cannot nest its runtimes, and every environment falls apart into separate serving lines to its python, its rasterizer and its shell.
>
> Do not confuse it with the tolerated row `Application_Component ⊃ Technology_SystemSoftware`. That is the **reverse** pattern and a different question: there the carrier sits inside the system (*which platform facility makes this system what it is*), here the software sits inside the environment (*what is on this machine*). The first is strictly conditional, the second is not.

## Tolerated: notes on the table rows

> **Platform software inside the system that runs on it.** `Application_Component ⊃ Technology_SystemSoftware` is the **mirror** of the hosting row (`Technology_Node ⊃ Application_Component`), and the reverse one: there the component sits in its carrier, here the carrier sits in the component. That looks contradictory but covers a different pattern: not *where does this run*, but *which platform facility makes this system what it is*. Typical case: an application with an embedded job scheduler that works through the application's own background task queue. If a diagram has to prove precisely *that* this processing loop runs *inside* the system, the service must be inside it; put it outside, and the diagram reads as "something outside the system works the queue", the opposite of what it proves.
>
> Direction = **target**, because the nested element is the *supplier*: the software serves the component. The same logic as in the capability rows, where the concrete realizes the abstract.

> **The condition is strict and must stay strict.** This row allows platform software inside an application box, and that hollows out the separation of layers if it is read loosely. Test question: is this the platform the system **is**, or a system it **uses**? Only the first may nest. A database that serves two applications, a service bus that carries the whole landscape, an API management layer in front of several systems: all three are the second case, and they stay a line.

> **The capability row also holds one layer down.** `Strategy_Capability ⊃ Technology_Node` exists because a capability cut does not always run between application components. It can just as well run between two environments of the same platform, one carrying management, the other execution. That is the same pattern as the other capability rows (the concrete realizes the abstract, so the container is again the **target**), only with a technology element as the realizer. The condition stays just as strict: if the environment carries *more* than one capability, it stays a line.

> **Direction correction on the capability row, instructive enough to keep.** The row `Strategy_Capability ⊃ Application_Component` was set to **source** when it was registered, and that was wrong: it reads as *"the capability realizes the system"*, while the condition in the same row says precisely that the **system realizes the capability**. In ArchiMate, realization runs from the concrete to the abstract, so the container here is the **target**, as with `Motivation_Goal ⊃ Motivation_Requirement`. The error stayed latent as long as no spec contained a capability, and surfaced as soon as specs with this pair came along. The lesson: the direction is a property of the row and must be filled in deliberately per row, not by the rule of thumb "usually source".

## Deviation: ownership and capability wrapper

The three limits that keep the rule sharp, in full. The core carries limit 1 in one line and refers here for the second and third.

1. **Serving is *not* a free pass.** The tolerated rows allow serving nesting for exactly one pair, `Technology_Node → Application_Component`, and only when the serving means *hosting*. A serving that supplies something else stays a line, even between the same layers. The contrast in one diagram: a hosting environment that carries an API component ("hosting") becomes nesting; an event broker that supplies that same component with a pub-sub channel stays a line. Within Wierda's building-block pattern (§14.6), that Serving from Node to application is moreover *not formally derivable*, although it does exist in reality; so nesting here hides no relationship the model would otherwise show.

2. **A deviation row is the weakest and must be read that way.** Ownership has no relationship of its own in ArchiMate: `Assignment` from a `Business_Role` to an `Application_Component` is invalid in the metamodel, so the only options are an `Association` line or nesting. This convention chooses nesting, scoped to ownership or stewardship, with the open admission that containment here **looks stronger than the relationship is**: it suggests that the role *contains* the system, while it only *owns* it. The justification is SG11 plus Wierda's §14.11 ("you own what you can (may) change") and §18.7, where the owner is a role with behavior of its own: in these views, ownership is a fact of governance, not of structure. If you find that suggestion too strong in a specific diagram, just put the `Association` back as a line; deviation is a permission, not an obligation.

3. **The capability wrapper is a wrapper, not a claim about ownership.** The second deviation row covers exactly one pattern: a system that realizes several capabilities, so the capability boxes sit *inside* the system, each around the function or service that realizes it. The containment there carries a **derived** realization (the component is assigned to the function, and that function realizes the capability), so the real, underived relationship sits one layer deeper, in the tolerated row `Strategy_Capability ⊃ Application_Function`. Without that inner nesting the wrapper is meaningless and does not belong there: use the ordinary tolerated row with the capability as container instead, or leave the realization a line. Note the direction: here the **container is the source** (the component realizes the capability inside it), while in the tolerated row `Strategy_Capability ⊃ Application_Component` that same realization makes the container the **target**. Two mirror images of one relationship, and only the type pair says which way it runs; that is why the direction is fixed per row and not per rule. Drawing the strategy layer *inside* the application layer here deliberately reverses the band convention, in exchange for seeing at a glance *which* system delivers *which* capability.

## Project rows: schema and limits

**What it is.** The built-in rows are fixed in the skill and apply wherever it is used. If you run into a type pair that is meaningful but not listed here, the first question is: *is this language, or a local convention of this project?* If it is language (a pattern that should hold in *every* project that uses this skill), the row belongs in the built-in table (`../../scripts/archimate_kit/data/notation-rules.json`) (see "Adding a type pair" in the repository's `MAINTAINING.md`). If it is a choice that holds only for *this* project, a project row is the place: a row you add yourself, without changing the skill.

**Where it lives.** In a ```` ```json notation-rules``` ```` block in `.archimate-kit/house-rules.md` (see `../house-rules.example.md` §4). Unlike the rest of that file, this is not reading advice for whoever builds the diagram: `archimate-view.py` reads the block itself at every nesting check (`_load_project_nesting_rules`). It looks for the file from the spec's folder upward, and if it finds nothing there, from the working directory; per folder, the new path wins over the old `.archimate-svg/huisregels.md`. A project row is therefore **enforced by machine just as hard** as the built-in table.

**Schema.** The block is a JSON object with three optional keys: a list `nesting`, a `policy` and a `language`:

```json notation-rules
{
  "policy": {"allow": ["standard", "tolerated", "deviation"], "warn": []},
  "nesting": [
    { "container": ["Technology_SystemSoftware"],
      "nested": ["Application_Component"],
      "relation": "assignment",
      "direction": "source",
      "when": "only when …",
      "rationale": "…" }
  ]
}
```

| Field | Required | Meaning |
|---|---|---|
| `container` | yes | non-empty list of type names (TYPES or ALIASES keys) |
| `nested` | yes | the same, for the nested element |
| `relation` | yes | a key from `RELATIONS` |
| `direction` | yes | `"source"` or `"target"`: which side of `relation` the container is |
| `conformance` | no | `standard`, `tolerated` or `deviation` (default) |
| `when` | no | documentary, not validated, like the Condition column for tolerated |
| `rationale` | no | documentary, not validated |

**Policy.** `allow` and `warn` are lists of conformance values. A nesting with a conformance from `allow` is allowed silently; from `warn` it is allowed with a `WARNING` line (with `--validate` and in the chain); if it is in neither, the row does not apply and the nesting fails like a pair outside the table. The policy applies to the whole table, including the built-in rows. Without `policy` everything is allowed (the behavior before 1.0); with only `warn` the rest stays allowed.

**Language.** `"en"` (default) or `"nl"`: the language of the legend line, the provenance line of `--embed` and the comment of `--plantuml`, for every spec of the project. `"nl"` keeps the Dutch texts of 0.x. Any other value is an error.

**House rules from 0.x.** The block of 0.x, with its Dutch keys, is not read: the scripts print one `WARNING` that names `--migrate`. `archimate-view.py --migrate <path> --write` writes the new file next to the old one.

**Limits: deliberately narrower than the built-in table.**

- **No wildcards.** `container`/`nested` may not contain `"*"`; every type must be a concrete TYPES key. That keeps a house rule demonstrably narrow: a project file that accidentally opens a whole kind of relationship globally is a bigger risk than the convenience of a wildcard is worth.
- **Only new pairs.** If a `(container, nested, relation)` combination already appears anywhere in the built-in table, in either direction, reading the file fails loudly. A project row **extends** the table, it does not **override** it. If you really want an existing row to be different, that is a change to the skill itself (see the repository's `MAINTAINING.md`), not a house rule.
- **One block per file.** Several ```` ```json notation-rules``` ```` blocks in the same file is an error: merge all rows into one list.
