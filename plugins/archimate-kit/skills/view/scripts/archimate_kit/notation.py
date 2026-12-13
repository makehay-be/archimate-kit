# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The notation: layers with their colors, the element types (Archimate-PlantUML macro names) and the relations."""
import json
import os

# The notation itself is data: data/archimate-3.2.json holds the layers, the
# element types, the aliases and the relations. This module reads it once and
# offers it in the shapes the rest of the generator uses. The draw.io and Archi
# exporters take their per-type and per-relation columns (`drawio`, `archi`)
# from the same file. A new type with an existing layer, shape and icon is
# only a change to that file (with its `drawio` and `archi` columns; a new
# layer also needs a `drawio_fill`); a new icon or shape also needs code
# (icons.py, render_svg.py). tests/test_notation_data.py checks that the data and the
# code agree.
_DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def _load_json(name):
    """Read one of the package's data files."""
    with open(os.path.join(_DATA_DIR, name), encoding="utf-8") as f:
        return json.load(f)


_NOTATION = _load_json("archimate-3.2.json")


# ---- layers: (fill, border) — Archi default colors, so an SVG render and a
# ---- PlantUML render look like siblings. No aspect coloring.
LAYER = {k: (layer["fill"], layer["border"]) for k, layer in _NOTATION["layers"].items()}

# order in which the layers appear on the library view (and in LAYER_NAME)
LAYER_ORDER = list(_NOTATION["layer_order"])
LAYER_NAME = {k: _NOTATION["layers"][k]["name"] for k in LAYER_ORDER}

# ---- element types: macro name -> (layer, shape, icon, display name) ---------
# The macro name is exactly the Archimate-PlantUML one, so a spec is a 1-to-1
# translation of a PlantUML block. Shape: rect | stadium | process | octagon |
# header | dashed | point. An unknown type fails loudly.
#
# Shape follows the kind of element, not the layer: active/passive structure
# gets square corners (`rect`), internal behavior rounded ones (`process`), a
# service the stadium (`stadium`), motivation the octagon, passive objects the
# header-bar notation (`header`), and a junction is a point (`point`), not a box.
#
# Icons are reused where ArchiMate reuses them: one process arrow for
# Business/Application/Technology Process, one function chevron, one
# interaction disc, one event pennant, one service stadium, one collaboration
# pair, one interface lollipop, one representation wave (also Deliverable), one
# role cylinder (also Stakeholder). 63 types share 42 glyphs. Physical uses the
# technology colors on purpose, as the standard does.
TYPES = {k: (t["layer"], t["shape"], t["icon"], t["name"])
         for k, t in _NOTATION["types"].items()}

# Archimate-PlantUML has a few macro names that produce exactly the same
# element. A spec can use them (so a PlantUML block still carries over without
# loss), but they get no row of their own in TYPES; otherwise the same element
# would appear twice on the library view.
ALIASES = dict(_NOTATION["aliases"])

# Deliberately not a type: `Group` and `Boundary` from Archimate-PlantUML. They
# are not ArchiMate elements but purely visual frames — in this route a frame
# is layout, and layout belongs in `pos`/`size`, not in the model.

# ---- relations: type -> (dash pattern, source marker, target marker) ---------
# In ArchiMate the line ends are what actually carries the meaning.
RELATIONS = {k: (r["dash"], r["source_marker"], r["target_marker"])
             for k, r in _NOTATION["relations"].items()}
