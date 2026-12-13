# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The PlantUML output: the same model as an Archimate-PlantUML block (--plantuml)."""
from .model import _flatten
from .rules import project_language

# The comment lines above the model: they land in the user's document, so
# their language follows the house rules, like the legend line.
COMMENT = {
    "en": ["' Generated from the diagram spec with --plantuml.",
           "' Same model, no layout: PlantUML decides the placement here,",
           "' and every relationship is a line, including the nestings from the SVG route."],
    "nl": ["' Gegenereerd uit de diagramspecificatie met --plantuml.",
           "' Zelfde model, zonder layout: PlantUML bepaalt hier zelf de plaatsing,",
           "' en elke relatie is een lijn — ook de nestingen uit de SVG-route."],
}


def _pu_id(eid):
    """Element id → PlantUML alias: only letters, digits and underscores."""
    return "".join(c if c.isalnum() or c == "_" else "_" for c in eid)


def _pu_aliases(order):
    """`{id: alias}`, unique: two ids that give the same alias (`a-b` and
    `a_b`) would merge into one element in PlantUML. An id that is already a
    valid alias keeps it; another id gets its plain alias if that is still
    free, else `_2`, `_3`, …, skipping an alias that is already taken."""
    aliases = {eid: eid for eid in order if _pu_id(eid) == eid}
    taken = set(aliases)
    for eid in order:
        if eid in aliases:
            continue
        alias, n = _pu_id(eid), 2
        while alias in taken:
            alias, n = f"{_pu_id(eid)}_{n}", n + 1
        taken.add(alias)
        aliases[eid] = alias
    return aliases


def _pu_text(v):
    """Label → PlantUML string. A list becomes multiple lines."""
    if isinstance(v, (list, tuple)):
        v = "\\n".join(str(r) for r in v)
    return str(v).replace('"', "'")


def plantuml(spec, language=None):
    """Same model, different notation: the spec as an Archimate-PlantUML block.

    This is the skill's text output. The SVG route is the default; if the
    user or the house rules ask for text, the skill should deliver this block
    rather than point to it.

    The translation is lossless with respect to the model, and that is not a
    promise but a consequence of two design choices: the element types ARE
    the Archimate-PlantUML macro names (notation.md §2), and every nesting carries
    its own relation in `relations`, because the validator rejects nesting
    without a relation. What does get lost is purely presentation: `pos`,
    `size`, `route`, `anchor`, and the choice to show a relation as
    containment. In PlantUML every relation becomes a line — exactly the
    presentation that nesting/no-line-when-nested avoids here.
    """
    by_id, _, order = _flatten(spec.get("elements", []))
    alias = _pu_aliases(order)
    result = ["@startuml", "!include <archimate/Archimate>", ""]
    if spec.get("title"):
        result += [f"title {_pu_text(spec['title'])}", ""]
    result += COMMENT[language or project_language()] + [""]
    for eid in order:
        el = by_id[eid]
        result.append(f'{el["type"]}({alias[eid]}, "{_pu_text(el.get("label", ""))}")')
    result.append("")
    for r in spec.get("relations", []):
        macro = "Rel_" + r["type"].capitalize()
        src, dst = alias[r["from"]], alias[r["to"]]
        if r.get("label"):
            result.append(f'{macro}({src}, {dst}, "{_pu_text(r["label"])}")')
        else:
            result.append(f"{macro}({src}, {dst})")
    result += ["", "@enduml"]
    return "\n".join(result)
