# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""Validating a spec: types, relations and the three notation rules
nesting/no-line-when-nested, label/no-type-suffix and
nesting/needs-allowed-relation."""
import json

from .notation import RELATIONS, TYPES
from .errors import SpecError
from .model import _flatten
from .specfile import check_layout
from .rules import (BLOCK, CONFORMANCE, HOUSE_RULES_RELPATH, NESTING_RULES, _load_project_nesting_rules,
                    _rules_for_generic, permitted_rules, project_policy)

_table = None      # the permitted rows during one validate() call

# The ids of the three notation rules, as the messages name them
# (references/notation-rules.md has a section per id).
NO_LINE_WHEN_NESTED = "nesting/no-line-when-nested"
NO_TYPE_SUFFIX = "label/no-type-suffix"
NEEDS_ALLOWED_RELATION = "nesting/needs-allowed-relation"


def _rules_for(ptype, ctype):
    """All nesting rules — the built-in NESTING_RULES, plus the project rows
    from the house rules if there are any — that apply to this type pair and
    whose conformance the policy of the house rules allows or warns about.
    validate() looks the table up once per call, not once per pair."""
    return _rules_for_generic(_table if _table is not None else permitted_rules(), ptype, ctype)


def policy_warnings(relations):
    """One line per nesting whose conformance the policy of the house rules
    puts under `warn`: allowed, but worth a second look at the review gate."""
    warn = set(project_policy()["warn"])
    return [f"nesting {r['from']} → {r['to']} ({r['type']}) is a {r['_conformance']} "
            f"(policy: warn)" for r in relations if r.get("_conformance") in warn]


def _nest_relations(pid, cid, ptype, ctype):
    """The relations the nesting table allows for this pair, as `(from, to,
    type)`: specific rows first (composition and aggregation always apply)."""
    result = []
    for rel, _conformance, direction in sorted(
            _rules_for(ptype, ctype),
            key=lambda x: (x[0] in ("composition", "aggregation"), CONFORMANCE.index(x[1]))):
        option = ((pid, cid) if direction == "source" else (cid, pid)) + (rel,)
        if option not in result:
            result.append(option)
    return result


def _nesting_allowed(ptype, ctype, rtype, container_is_source):
    """Return the conformance (standard, tolerated or deviation; a project row
    is a deviation) if this nesting is allowed in this direction."""
    wanted = "source" if container_is_source else "target"
    for rel, conformance, direction in _rules_for(ptype, ctype):
        if rel == rtype and direction == wanted:
            return conformance
    return None


def validate(spec):
    """See _validate(); binds the nesting table for the length of the call."""
    global _table
    _table = permitted_rules()
    try:
        return _validate(spec)
    finally:
        _table = None


def _validate(spec):
    """Checks the spec against the three notation rules. Returns (index, parents,
    relations). Every relation gets a `_nest` flag: True = drawn as containment.
    The layout values are checked here too, for a spec built in memory."""
    check_layout(spec)
    by_id, parents, _ = _flatten(spec.get("elements", []))
    relations = spec.get("relations", [])
    problems = []
    for eid, el in by_id.items():
        # A junction is drawn without text, so it may leave out its label.
        point = el.get("type") in TYPES and TYPES[el["type"]][1] == "point"
        if not isinstance(el.get("label"), str) and not (point and "label" not in el):
            problems.append(f"element {eid!r} has no `label` as a string"
                            + ("" if "label" not in el
                               else f", but {json.dumps(el['label'], ensure_ascii=False)}")
                            + '; an empty string ("") is fine')
    if "_intro" in spec and not isinstance(spec["_intro"], str):
        problems.append("`_intro` must be a string (procedure §8, part 1)")
    if "_key_points" in spec and not (isinstance(spec["_key_points"], list) and all(
            isinstance(p, str) for p in spec["_key_points"])):
        problems.append("`_key_points` must be a list of strings (procedure §8, part 6)")

    # relation index keyed on (from, to)
    by_pair = {}
    for r in relations:
        for field in ("from", "to"):
            if r.get(field) not in by_id:
                problems.append(f"relationship refers to unknown id {r.get(field)!r}: {r!r}")
        if r.get("type") not in RELATIONS:
            problems.append(
                f"unknown relationship type {r.get('type')!r} between "
                f"{r.get('from')!r} and {r.get('to')!r}. Valid: "
                f"{', '.join(sorted(RELATIONS))}")
        by_pair.setdefault((r.get("from"), r.get("to")), []).append(r)
    if problems:
        raise SpecError(problems)

    # label/no-type-suffix — no (Type) suffix in labels
    # `Junction_And`/`Junction_Or` stay out of this set: their tail ("And",
    # "Or") is not a type name, and "(and)" at the end of a label would raise a
    # false alarm.
    suffixes = {f"({n})".lower() for _, shape, _, n in TYPES.values()
                      if shape != "point"}
    suffixes |= {f"({t.split('_')[-1]})".lower() for t, v in TYPES.items()
                       if v[1] != "point"}
    for eid, el in by_id.items():
        lab = str(el.get("label", "")).strip().lower()
        if not lab.endswith(")"):
            continue                       # every suffix ends in ")"; the 2D
                                           # layout calls validate() hundreds
                                           # of times
        for suf in suffixes:
            if lab.endswith(suf):
                problems.append(
                    f"{NO_TYPE_SUFFIX} — the label of {eid!r} ends in a type suffix "
                    f"{suf!r}: {el.get('label')!r}. Drop the suffix; the "
                    f"stereotype icon and the legend line (--legend) already "
                    f"show the type.")
                break

    # nesting/needs-allowed-relation — every nesting must have a relation that is in the
    # table, in the direction that table row prescribes
    for cid, pid in parents.items():
        if pid is None:
            continue
        ptype, ctype = by_id[pid]["type"], by_id[cid]["type"]
        candidates = by_pair.get((pid, cid), []) + by_pair.get((cid, pid), [])
        if not candidates:
            # the remedy: the relations the nesting table allows for this
            # pair, specific rows first (composition and aggregation always apply)
            options = [f'{{"from": "{src}", "to": "{dst}", "type": "{rel}"}}'
                      for src, dst, rel in _nest_relations(pid, cid, ptype, ctype)]
            problems.append(
                f"{NEEDS_ALLOWED_RELATION} — {cid!r} is nested in {pid!r}, but the spec has no "
                f"relationship between them. Nesting without a relationship is not "
                f"allowed: the model must still state what the containment "
                f"means ({NO_LINE_WHEN_NESTED} drops the line, not the relationship). Add one "
                f"that the nesting table allows: " + ", or ".join(options[:3])
                + " (`--nest` adds the first one).")
            continue
        allowed = _rules_for(ptype, ctype)
        found = False
        for r in candidates:
            conformance = _nesting_allowed(ptype, ctype, r["type"], r["from"] == pid)
            if conformance is not None:
                r["_nest"] = True
                r["_conformance"] = conformance
                found = True
        if not found:
            options = ", ".join(
                f"{rel} (container = {ri}, {c})" for rel, c, ri in allowed) or "none"
            refused = sorted({c for _, c, _ in _rules_for_generic(
                NESTING_RULES + _load_project_nesting_rules(), ptype, ctype)} - {c for _, c, _ in allowed})
            if refused:
                options += (f" (the policy in the house rules does not allow "
                            f"{', '.join(refused)} for this pair)")
            present = ", ".join(
                f"{r['type']} from {r['from']} to {r['to']}" for r in candidates)
            problems.append(
                f"{NEEDS_ALLOWED_RELATION} — nesting {ptype} ⊃ {ctype} ({pid!r} ⊃ {cid!r}) is not "
                f"allowed with the relationships in the spec: {present}. For this type pair "
                f"the nesting table and the project rows allow: {options}. "
                f"Either the direction is wrong, or this pair is not a valid "
                f"nesting and the relationship should stay a line, or the "
                f"table needs a new row: for the whole skill in "
                f"data/notation-rules.json (references/notation-rules.md), or "
                f"for this project as a project row in a ```json "
                f"{BLOCK}``` block in {HOUSE_RULES_RELPATH}.")

    # nesting/no-line-when-nested — an explicit nest flag on something that is not containment
    for r in relations:
        if r.get("nest") and not r.get("_nest"):
            problems.append(
                f"{NO_LINE_WHEN_NESTED} — relationship {r.get('from')!r} → {r.get('to')!r} has "
                f"nest: true, but {r.get('to')!r} is not a child of "
                f"{r.get('from')!r} in the elements tree.")
        r.setdefault("_nest", False)

    # A relation between an element and something nested deeper inside it (not
    # a direct child) says what the nesting already shows: implicit, not drawn.
    # A line from a container to its grandchild would otherwise cut straight
    # through its own header and siblings. Note: the check below also covers a second relation to a
    # direct child; test_modeling_rules.py pins that current behavior.
    def ancestors(eid):
        result, p = set(), parents.get(eid)
        while p is not None:
            result.add(p)
            p = parents.get(p)
        return result
    for r in relations:
        if not r["_nest"] and (r.get("from") in ancestors(r.get("to"))
                               or r.get("to") in ancestors(r.get("from"))):
            r["_nest"] = True
            r["_implicit"] = True

    if problems:
        raise SpecError(problems)
    return by_id, parents, relations
