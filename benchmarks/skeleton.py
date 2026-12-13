#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""skeleton.py — turn a diagram spec into a structure-only bench spec.

Why
---
A bench spec has to carry the shape of a typical diagram, otherwise you
measure an artificial problem; its labels do not matter. This script keeps
the shape of a spec and replaces the content, so any diagram can serve as the
starting point for a new bench spec in a domain of your choosing.

It builds the new spec from an **allowlist** of fields that carry structure
only (`type`, the tree structure, the relation topology) and masks all the
rest. A field it does not know is dropped, so a field it was never told about
cannot carry content over.

What survives, and why that is allowed
--------------------------------------
* **`type`** — ArchiMate vocabulary, which says nothing about the content.
* **the nesting** — which element sits inside which other, and in what order.
* **the relation topology** — which relation between which two elements, of
  what type, and whether it carries a label. Plus `nest`, because that is a
  claim about the model.
* **the label size** — and this is the subtle one. Label width drives box size
  (`WIDTH_PER_CHAR`), box size drives the geometry, and the geometry *is* the
  baseline. Replacing a label with `E1` would therefore destroy the shape.
  So every character becomes an `x` and only **word boundaries and line
  breaks** remain: `_text_width()` counts characters and `_wrap()` breaks on
  spaces, so the skeleton renders *identically* to the source. That doubles
  as the check — the script measures both and reports whether they match.

What stays out: `_provenance`, `_layout`, `desc`, `title`, the coordinates,
and any field not named here.

The skeleton is **not a usable spec** — it does validate, but every label
reads as `xxxx xxx`. That is the point: it is an assignment to reskin, and
the masks show how much room each label has. Reskinning takes judgment and
happens at the gate, not here.

Usage
-----
  python3 benchmarks/skeleton.py source.json > skeleton.json

The check goes to stderr, so that stdout stays a clean spec.

The bench specs
---------------
The four bench specs (`bench-*.json`) were **not** built with it: they are
synthetic models, designed from target profile figures (size, nesting, grids)
alone. The script is there for a next profile: another shape, another domain.

Requires only the Python standard library.
"""
import copy
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
import importlib

bench = importlib.import_module("bench")

# Allowlist. Anything not listed here does not make it into the skeleton —
# that is the direction in which forgetting is safe.
ELEMENT_KEEP = ("type",)
RELATION_KEEP = ("type", "nest")

MASK_CHAR = "x"

SKELETON_NOTE = (
    "SKELETON — the shape of a source diagram, without the diagram. Every label "
    "is masked down to its size: each x is one character, spaces and lines are "
    "where they were, because label width drives box size and so the geometry. "
    "Reskin this in a neutral domain before you measure anything with it: give "
    "every element and every relationship a name that fits that domain and is "
    "about as long. Do not change the structure — types, nesting and "
    "relationships carry the shape to be measured. Reskinning takes judgment: "
    "present the model at the gate, as the skill prescribes."
)


def mask(label):
    """Return a mask of the same size, without content. Word boundaries and
    line breaks are kept, because `_wrap()` breaks on spaces and
    `_text_width()` counts characters — so the mask renders exactly as wide
    as the original."""
    if isinstance(label, list):
        return [mask(line) for line in label]
    return " ".join(MASK_CHAR * len(w) for w in str(label).split())


def skeleton(spec):
    """Build the skeleton spec and return (skeleton, number of elements)."""
    id_map = {}

    def new_id(old):
        if old not in id_map:
            id_map[old] = f"e{len(id_map) + 1}"
        return id_map[old]

    def loop(elements):
        result = []
        for el in elements:
            new = {"id": new_id(el["id"])}
            for v in ELEMENT_KEEP:
                if v in el:
                    new[v] = el[v]
            if "label" in el:
                new["label"] = mask(el["label"])
            children = loop(el.get("children", []))
            if children:
                new["children"] = children
            result.append(new)
        return result

    elements = loop(spec["elements"])

    relations = []
    for r in spec.get("relations", []):
        # 0.x reading: the source may still use the old keys `van`/`naar`
        new = {"from": new_id(r.get("from", r.get("van"))), "to": new_id(r.get("to", r.get("naar")))}
        for v in RELATION_KEEP:
            if v in r:
                new[v] = r[v]
        if r.get("label"):
            new["label"] = mask(r["label"])
        relations.append(new)

    return {
        "_skeleton": SKELETON_NOTE,
        "_bare": True,
        # The title *is* masked, the `desc` is not. Neither one drives the
        # measured geometry — verified by measurement — but the title can
        # overlap an element, and none of the nine geometry checks sees that; only
        # the chain's ON TITLE check does (MAINTAINING.md, "What the skill does not know about itself"). Its size is
        # therefore a real budget for whoever reskins. The `desc` matters for
        # none of that and as a mask would just be a block of 500 x's.
        "title": mask(spec.get("title", "title")),
        "desc": "To be written when reskinning — see `_skeleton`.",
        "elements": elements,
        "relations": relations,
    }, len(id_map)


def check_shape(source, result):
    """Check whether the shape really carried over.

    The skeleton should produce **exactly** the same geometry as the bare
    source: the masks are just as wide, the structure is the same. If it
    differs, something has been lost from the shape and the skeleton is no
    good as measurement material.
    """
    a = bench.count_findings(bench._bare(source))
    b = bench.count_findings(result)
    diff = [k for k in a if a[k] != b[k]]
    return a, b, diff


def main(argv):
    if len(argv) < 2:
        usage = __doc__[__doc__.index("Usage\n"):__doc__.index("\nThe bench specs")].rstrip()
        print(usage, file=sys.stderr)
        return 2
    if not os.path.exists(argv[1]):
        print(f"not found: {argv[1]}", file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as f:
        source = json.load(f)

    result, n = skeleton(copy.deepcopy(source))
    print(json.dumps(result, ensure_ascii=False, indent=2))

    a, b, diff = check_shape(source, copy.deepcopy(result))
    header = f"skeleton: {n} elements, {len(result['relations'])} relationships"
    if diff:
        print(f"{header}\nERROR — the shape did not stay the same:", file=sys.stderr)
        for k in diff:
            print(f"    {k}: source {a[k]} → skeleton {b[k]}", file=sys.stderr)
        print("    The skeleton cannot serve as a benchmark; report this.",
              file=sys.stderr)
        return 1
    print(f"{header} · baseline {a['total']} — identical to the bare source, "
          f"so the shape carried over.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except bench.A.SpecError as e:
        print(f"ERROR in the spec:\n{e}", file=sys.stderr)
        sys.exit(2)
