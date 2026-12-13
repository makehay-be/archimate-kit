# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""archimate-view.py --check-nesting — which relations *should* have been nesting?

Why
---
`archimate-view.py --validate` guards the nestings you *have*: is the type pair in
the table, is the direction right, is the relation present. What it does
*not* see is the nesting you *miss* — a relation that according to
nesting/needs-allowed-relation (references/notation-rules.md) should be
containment but was left as a line. And that rule is binding: nesting is the **preferred representation** as soon as the
type pair is in the table, not an option you get to weigh per diagram.

That gap can cost an entire extra round: a model translated from a textual
diagram block keeps every relation as a line, even where the table already
settles that trade-off. This little script turns that question into a
mechanical check instead of something you have to remember.

Two checks
----------
**A · nestable relations that remained lines.** Every drawn relation whose type
pair has a specific row in the nesting table. Wildcard rows (composition/aggregation on `*`)
do not count — they would flag *every* composition, while the question here is
which relation has a row *of its own* that makes it nestable. Each hit gets one
of three verdicts:

  OPEN         can nest and does not. These are the cases to fix.
               Two flavors: directly, or — if the child is already inside its
               system — via the capability wrapper (a deviation), where the capability goes
               *into* that system as an intermediate layer
               (component ⊃ capability ⊃ function).
  multiple     the child realizes *more* than one capability, so the
               "exactly one" condition of the tolerated row fails. The line should stay.
  blocked      the child already has another parent and this is not a
               capability figure, so there is no intermediate layer that would
               still make it possible. An element has only one.

**B · data objects that sit outside their component.** Check A does not find
these, and that is not sloppiness but a property of the problem: `Application_
Component ⊃ Application_DataObject` is a **composition**, and a model carried
over from PlantUML has an `access` relation there and *no* composition. So
there *is* nothing to find — the relation has to be added. This check turns
the question around: which standalone data object is touched by only one
component? That is a candidate for nesting, provided the object really exists
only within that component. That condition remains your call: an "Invoice"
that lives elsewhere belongs outside, however many components it touches
here.

Usage
-----
  python3 archimate-view.py spec.json [spec2.json …] --check-nesting

Exit code 1 as soon as anything is open, so that it can be used in a chain.
Requires only the Python standard library.
"""
import os
import sys

from ..messages import pluralize

# TYPES and NESTING_RULES come from the generator: that table lives in one
# place only.
from .. import facade as A


def _is_component(eid, by_id):
    return A.ALIASES.get(by_id[eid]["type"], by_id[eid]["type"]) == "Application_Component"


def _nearest_component(eid, by_id, parents):
    """The element itself if it is an Application_Component, else its first
    Application_Component ancestor, or None."""
    p = eid
    while p is not None:
        if _is_component(p, by_id):
            return p
        p = parents.get(p)
    return None


def check_a(by_id, parents, rels, remedies=None):
    """Nestable relations that were left as lines. Pass a list as `remedies`
    and every open case appends its fix to it, as data: `(child, into,
    relation)` with `relation` either None or the `(from, to, type)` to add.
    That way `archimate-view.py --nest` applies the same remedy that the
    `OPEN` line names."""
    caps = {}
    for r in rels:
        if r["type"] == "realization" and by_id[r["to"]]["type"] == "Strategy_Capability":
            caps.setdefault(r["from"], set()).add(r["to"])

    open_, justified = [], []
    # the rows the policy of the house rules permits, as validate() does
    policy = A.project_policy()
    permitted = set(policy["allow"]) | set(policy["warn"])
    all_rules = [row for row in A.NESTING_RULES + A._load_project_nesting_rules()
                 if row[3] in permitted]
    for r in rels:
        if r["_nest"]:
            continue
        for ct, kt, rt, conformance, direction in all_rules:
            if rt != r["type"] or "*" in ct or "*" in kt:
                continue
            # the direction column decides who is container and who is child
            container, child = (r["from"], r["to"]) if direction == "source" \
                else (r["to"], r["from"])
            if by_id[container]["type"] not in ct or by_id[child]["type"] not in kt:
                continue

            line = (f"{r['from']} -{r['type']}-> {r['to']}  "
                    f"({conformance}, container={container})")
            parent = parents.get(child)
            is_cap = by_id[container]["type"] == "Strategy_Capability"
            n_caps = len(caps.get(r["from"], ()))

            if is_cap and n_caps > 1:
                justified.append(f"multiple     {line} — {r['from']!r} realizes "
                              f"{n_caps} capabilities, so 'exactly one' fails")
            elif parent is None:
                open_.append(f"OPEN         {line} — directly nestable: put {child!r} "
                             f"in the `children` of {container!r}")
                if remedies is not None:
                    remedies.append([(child, container, None)])
            elif is_cap and by_id[parent]["type"] == "Application_Component" \
                    and "deviation" not in permitted:
                justified.append(f"blocked      {line} — {child!r} is already in {parent!r}, and "
                                 f"the policy in the house rules does not allow the "
                                 f"capability wrapper (deviation)")
            elif is_cap and by_id[parent]["type"] == "Application_Component":
                open_.append(f"OPEN         {line} — via a capability wrapper in {parent!r} (deviation), "
                             f"the capability as an intermediate layer in that component: put "
                             f"{container!r} in the `children` of {parent!r} (with a "
                             f"`realization` relationship from {parent!r} to {container!r}) "
                             f"and {child!r} in those of {container!r}")
                if remedies is not None:
                    remedies.append([(container, parent, (parent, container, "realization")),
                                     (child, container, None)])
            else:
                justified.append(f"blocked      {line} — {child!r} is already in {parent!r}, "
                              f"and that is not a capability figure")
            break
    return open_, justified


def check_b(by_id, parents, rels):
    """Standalone data objects that touch only one component. Only
    Application_Components count, directly or as the nearest ancestor of
    what the object touches; an object that touches no component (or has no
    relationship at all) is not this check's question and is left out."""
    open_, justified = [], []
    for eid, el in by_id.items():
        if el["type"] != "Application_DataObject" or parents.get(eid) is not None:
            continue
        touching = set()
        for r in rels:
            if r["_nest"]:
                continue
            if r["from"] == eid:
                touching.add(r["to"])
            elif r["to"] == eid:
                touching.add(r["from"])
        comps = {_nearest_component(x, by_id, parents) for x in touching} - {None}
        if not comps:
            continue
        who = ", ".join(sorted(comps))
        if len(comps) == 1:
            # other elements (a process, a node) do not count, but the line
            # names them, so it stays true and the modeler sees what else
            # draws a line to the object
            others = sorted(x for x in touching if _nearest_component(x, by_id, parents) is None)
            also = (f" of the components; {', '.join(others)} also "
                    f"{'touches' if len(others) == 1 else 'touch'} it") if others else ""
            open_.append(f"OPEN         data object {eid!r} touches only {who}{also} — "
                         f"candidate for composition nesting (verify that the "
                         f"object appears nowhere else)")
        else:
            justified.append(f"shared       data object {eid!r} touches {len(comps)}: {who}")
    return open_, justified


def check_spec(spec):
    """The check on an already loaded spec: `(open, justified)`, each a list of
    lines. Shared with the chain (`archimate-view.py --chain`), which loads the
    spec itself."""
    by_id, parents, rels = A.validate(spec)
    a_open, a_justified = check_a(by_id, parents, rels)
    b_open, b_justified = check_b(by_id, parents, rels)
    return a_open + b_open, a_justified + b_justified


def check_file(spec_path):
    spec = A.load_spec(spec_path)
    return check_spec(spec)


def main(argv):
    if len(argv) < 2:
        print(__doc__.strip().split("Usage")[1], file=sys.stderr)
        return 2
    total = 0
    for spec_path in argv[1:]:
        open_, justified = check_file(spec_path)
        total += len(open_)
        flag = "OPEN " if open_ else "  ok "
        print(f"{flag} {os.path.basename(spec_path)}: {len(open_)} open, "
              f"{pluralize(len(justified), 'drawn as a line', 'drawn as lines')}")
        for line in open_ + justified:
            print(f"      {line}")
        A.log_metrics("check-nesting", spec_path, nesting_open=len(open_),
                      nesting_as_line=len(justified))
    print(f"\n{pluralize(total, 'open case')} across {pluralize(len(argv) - 1, 'spec')}")
    return 1 if total else 0
