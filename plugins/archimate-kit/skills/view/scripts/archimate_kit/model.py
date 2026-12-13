# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The tree of a spec: flattening the elements, ancestors and descendants."""
from .notation import ALIASES, TYPES
from .errors import SpecError


# ---- reading the element tree ----------------------------------------------
def _flatten(elements, parent=None, result=None, parents=None, order=None):
    """Tree → flat index. Returns (by_id, parent_of, order)."""
    result = {} if result is None else result
    parents = {} if parents is None else parents
    order = [] if order is None else order
    for el in elements:
        eid = el.get("id")
        if not eid:
            raise SpecError(f"element without id: {el!r}")
        if eid in result:
            raise SpecError(f"duplicate element id: {eid!r}")
        el["type"] = ALIASES.get(el.get("type"), el.get("type"))
        if el["type"] not in TYPES:
            raise SpecError(
                f"unknown element type {el.get('type')!r} on {eid!r}. "
                f"Add it to data/archimate-3.2.json (layer, shape, icon and display name) "
                f"or use an existing type: "
                f"{', '.join(sorted(list(TYPES) + list(ALIASES)))}")
        if TYPES[el["type"]][1] == "point" and el.get("children"):
            raise SpecError(
                f"{eid!r} is a junction and cannot have children: a junction "
                f"is a point on a relationship, not a container.")
        result[eid] = el
        parents[eid] = parent
        order.append(eid)
        _flatten(el.get("children", []), eid, result, parents, order)
    return result, parents, order


def self_and_ancestors(parents, eid):
    """The element itself plus all its ancestors, up to the root."""
    result = set()
    while eid is not None:
        result.add(eid)
        eid = parents.get(eid)
    return result


def descendants(parents, eid):
    """All elements nested somewhere below `eid`."""
    result = set()
    for k in parents:
        if eid in self_and_ancestors(parents, k) and k != eid:
            result.add(k)
    return result
