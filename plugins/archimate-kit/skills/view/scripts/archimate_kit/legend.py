# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The legend line and the type list (--legend, --types)."""
from .notation import ALIASES, LAYER_NAME, LAYER_ORDER, RELATIONS, TYPES
from .model import _flatten
from .rules import project_language


# ---- label/no-type-suffix legend ---------------------------------------------
# The legend line lands in the user's document, so its language follows the
# house rules (`"language"` in the notation-rules block, rules.LANGUAGES); the
# type names in it are the ArchiMate names, in every language.
REF_CARDS_URL = "https://www.opengroup.org/sites/default/files/docs/downloads/n221p.pdf"
REF_SPEC_URL = "https://pubs.opengroup.org/architecture/archimate32-doc/"
LEGEND_TEXT = {
    "en": ("> Legend for the stereotype icons ({names}): "
           "[ArchiMate® 3.2 Specification — Reference Cards, free PDF, no account needed "
           "(The Open Group)]({cards}) · [full ArchiMate® 3.2 Specification (The Open Group, "
           "account required)]({spec})."),
    "nl": ("> Legende van de stereotype-iconen ({names}): "
           "[ArchiMate® 3.2 Specification — Reference Cards, gratis PDF, geen account nodig "
           "(The Open Group)]({cards}) · [volledige ArchiMate® 3.2 Specification (The Open Group, "
           "account nodig)]({spec})."),
}


def legend(spec, language=None):
    """The legend line for the icons in this spec, in `language` (default: the
    language of the house rules)."""
    by_id, _, _ = _flatten(spec.get("elements", []))
    seen, names = set(), []
    for el in by_id.values():
        name = TYPES[el["type"]][3]
        if name not in seen:
            seen.add(name)
            names.append(name)
    return LEGEND_TEXT[language or project_language()].format(
        names=", ".join(names), cards=REF_CARDS_URL, spec=REF_SPEC_URL)


def type_names():
    """The spec vocabulary as compact text: the element types per layer, the
    relation types and the aliases.

    The same tables that validation and the library diagram use (TYPES,
    RELATIONS, ALIASES, in the diagram's layer order), with no spec and no
    file. Looking up a macro name does not require opening the library
    diagram (±32 KB); that diagram remains the source for shapes and
    icons."""
    result = []
    for layer in LAYER_ORDER:
        names = [t for t, v in TYPES.items() if v[0] == layer]
        result.append(f"{LAYER_NAME[layer]} ({len(names)}): "
                      f"{', '.join(names)}")
    result.append(f"Relationships ({len(RELATIONS)}): {', '.join(RELATIONS)}")
    result.append("Aliases: " + ", ".join(f"{a} = {t}" for a, t in ALIASES.items()))
    return result
