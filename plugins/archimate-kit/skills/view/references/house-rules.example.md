# House rules for archimate-kit: template

**What this is.** The skill `archimate-kit:view` brings the ArchiMate notation, the notation rules and the check chain, but *not* your team's editorial choices: where a diagram lands, how it is embedded, when this route wins over a textual diagram block, and what the explanation looks like. Those belong to you, not to the skill.

**How to use it.** Copy this file to `.archimate-kit/house-rules.md` in the root of your project, vault or documentation folder, and fill it in. The script looks for it upward from the folder of the spec (and otherwise from the working directory). The skill reads it at the start of every run and **gives it precedence** over its own defaults. Whatever you leave out falls back to those defaults (`references/procedure.md` §8).

Delete everything that does not apply to you. A half-filled overlay is better than a complete one that nobody follows.

---

## 1. When to take this route, and when not

> By default, the skill takes the SVG route and delivers a textual block only when the user asks for one. If you want the skill to weigh the choice itself, write that selection rule here.

**Example of a stricter rule:**

> A textual notation is the default. We take the SVG route only when the layout carries the message (much nesting, layers as bands, a chain as a band) and the diagram does not need to stay readable as text; when in doubt, we choose the textual notation. Reason: the SVG route costs more agent work than a text block (about half a minute per diagram on `claude-sonnet-5-5`, longer on a slower model), so it must pay for itself in legibility.
>
> We do not migrate existing diagrams retroactively. If a document already carries a diagram block, **both** forms go in at the first touch; only at a second, substantive touch does the old block go.

## 2. Where the diagram lands

> Fill in which of the forms from `references/procedure.md` §8 applies to you, and where the files go.

**Example:**

> Spec and diagram share the same basename and sit **next to** the target document: `<basename>.json` and `<basename>.svg`. Embed with `![[name.svg]]` as an embedded file, not as an inline image, because then you lose zooming and panning on mobile.

## 3. What goes below the diagram

> By default, the skill puts six parts below a diagram. Adjust their form here; leave the order and the separation between part 3 and part 6 as they are.

**Example:**

> In this order: (1) a `> [!info]` callout saying what the diagram was worked out from and why the SVG route; (2) `![[name.svg]]`; (3) the hidden `<!-- layout: … -->` comment with the metrics line; (4) the legend line from `--legend` as a blockquote; (5) the gray provenance line; (6) the key points.
>
> **Parts 3 and 6 stay strictly separate.** Layout rationale is maintenance information for whoever changes the spec later and goes in the hidden comment; the visible explanation is **only** about modeling meaning and contains no statement about layout at all. Mix them, and the explanation reads as a justification and the meaning disappears.

## 4. Your own nesting rows (project rows)

> Did you come across a type pair that `nesting/needs-allowed-relation` rejects, but that is meaningful for *this* project (not a language question, so not a candidate for the skill's own nesting table)? Put it here as a **project row**. The script reads this block mechanically and includes it in every nesting check. You need to do nothing else for it, and a skill upgrade cannot overwrite this block, because it lives in *your* file.
>
> Schema and limits: see `references/background/notation-rules.md` §Project rows. In short: no wildcards, and only pairs that do not yet appear anywhere in the built-in nesting table, or the script fails loudly when it reads them. A project row is a **deviation** unless it names a `conformance` itself.

**Example:**

```json notation-rules
{
  "nesting": [
    { "container": ["Technology_SystemSoftware"],
      "nested": ["Application_Component"],
      "relation": "assignment",
      "direction": "source",
      "when": "only when <…>",
      "rationale": "<why this pair is meaningful for this project>" }
  ]
}
```

> **Policy (optional).** Without `policy`, the script silently allows every nesting from the table, a deviation included. If you want a deviation to stand out at the review gate, put `"policy": {"warn": ["deviation"]}` next to `nesting`: the nesting stays allowed, with a `WARNING` line. If you leave a conformance out of both `allow` and `warn` (for example `"policy": {"allow": ["standard", "tolerated"]}`), every nesting that has only such a row fails.
>
> If a nesting applies across projects instead (it is language, not a local convention), it does not belong here but in the skill's nesting table (`scripts/archimate_kit/data/notation-rules.json`, from which `references/notation-rules.md` is generated). See the repository's `MAINTAINING.md` for that process.
>
> A house-rules file from 0.x is not read. `archimate-view.py --migrate <path> --write` copies it to the new location and converts the block.

## 5. Language and tone

**Example:**

> Labels in Dutch, except when the system or service carries a fixed English name, which we use verbatim. No `(Type)` suffix in labels: the stereotype icon already carries the type (rule `label/no-type-suffix`).

> **Language of the generated lines (optional).** The legend line, the provenance line of `--embed` and the comment of `--plantuml` are English by default (`> Legend for the stereotype icons (…)`, `*Generated from …*`). If you want them in Dutch, put `"language": "nl"` in the `notation-rules` block of §4; a block with only that key is also fine:
>
> ```json notation-rules
> { "language": "nl" }
> ```
>
> The language applies to the whole project (every spec under this folder), not per spec. Values other than `"en"` and `"nl"` give an error. The diagram, the report lines and `Metrics:` stay English.

## 6. What we do *not* put in a view

> Optional, but useful. Note here the things that systematically end up wrongly in an ArchiMate view on your team.

**Example:**

> No open issues, no status information, no priorities in an ArchiMate view. They belong in the text around the diagram or in an overview of their own. An ArchiMate element gets no meaning that its type does not carry.
