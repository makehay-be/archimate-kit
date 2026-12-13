#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_notation_data.py — the notation data agrees with the code that uses it.

Why this exists: the notation and the nesting table are data
(`archimate_kit/data/archimate-3.2.json` and `notation-rules.json`). A type
with a typo in its layer, an icon the code cannot draw or a nesting row with an
unknown direction would otherwise only surface as a crash halfway through a
render, or not at all: the Archi export silently writes an unknown type as a
Grouping. This test checks every reference from the data to the code, and that
the draw.io and Archi columns cover every type and relation.

    python3 tests/test_notation_data.py

Exit 0 = every layer, shape, icon, marker, type and nesting row is known.
"""
import json
import os
import re
import sys

from paths import SCRIPTS  # noqa: E402

DATA = os.path.join(SCRIPTS, "archimate_kit", "data")
sys.path.insert(0, SCRIPTS)
from archimate_kit import constants, icons, notation  # noqa: E402
from archimate_kit.errors import SpecError  # noqa: E402

# the shapes render_svg.py and layout.py know how to draw
SHAPES = {"rect", "stadium", "process", "octagon", "header", "dashed", "point"}


def _json(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def test_every_type_has_a_known_layer_shape_and_icon():
    data = _json("archimate-3.2.json")
    layers = data["layers"]
    assert set(data["layer_order"]) == set(layers), "layer_order and layers do not cover the same layers"
    for name, t in data["types"].items():
        assert t["layer"] in layers, f"{name}: unknown layer {t['layer']!r}"
        assert t["shape"] in SHAPES, f"{name}: unknown shape {t['shape']!r}"
        if t["shape"] == "point":
            continue                      # a junction is drawn as a point, without an icon
        try:
            icons._icon(t["icon"], 0, 0)
        except SpecError as e:
            raise AssertionError(f"{name}: icons.py cannot draw the icon {t['icon']!r}") from e
    for alias, target in data["aliases"].items():
        assert target in data["types"], f"alias {alias} points to unknown type {target!r}"


def test_every_relation_marker_is_defined():
    # MARKERS defines the ids with MARKER_PREFIX; the data names them without it
    ids = re.findall(r'id="([a-z_-]+)"', constants.MARKERS)
    assert ids and all(i.startswith(constants.MARKER_PREFIX) for i in ids), ids
    known = {i[len(constants.MARKER_PREFIX):] for i in ids}
    for name, r in _json("archimate-3.2.json")["relations"].items():
        for end in ("source_marker", "target_marker"):
            assert r[end] is None or r[end] in known, f"{name}: marker {r[end]!r} is not in MARKERS"


def test_the_exporters_cover_every_type_and_relation():
    data = _json("archimate-3.2.json")
    for name, t in data["types"].items():
        assert t.get("archi", {}).get("class"), f"{name}: no Archi class (field archi.class)"
        d = t.get("drawio", {})
        assert "junction_style" in d or "app_type" in d, f"{name}: no draw.io style (field drawio)"
        if "app_type" in d and "color_style" not in d:
            assert data["layers"][t["layer"]].get("drawio_fill"), \
                f"{name}: layer {t['layer']} has no drawio_fill and the type has no color_style"
        if d.get("app_type") == "location":
            assert "color_style" in d, f"{name}: a location gets the Location color (color_style)"
    assert 'type="or"' in data["types"]["Junction_Or"]["archi"].get("xml_attr", ""), \
        "Junction_Or: Archi has only one Junction class; OR needs type=\"or\""
    for name, r in data["relations"].items():
        assert r.get("drawio", "").startswith("html=1;"), f"{name}: no draw.io line style"
        assert "archi" in r, f"{name}: field archi is missing"
        assert (r["archi"] is None) == (name == "association"), \
            f"{name}: only association falls back to AssociationRelationship (archi: null)"
    # the exporters can style every type, with and without children
    from archimate_kit.exporters import archi, drawio
    for name in notation.TYPES:
        for el in ({"type": name}, {"type": name, "children": [{}]}):
            assert drawio.element_style(el), f"{name}: no draw.io style"
        assert archi.TYPE_MAP[name], f"{name}: no Archi class"
    assert set(archi.REL_TYPE_MAP) == set(notation.RELATIONS) - {"association"}


def test_every_nesting_row_refers_to_known_values():
    rules = _json("notation-rules.json")
    register = rules["conformance"]
    assert list(register) == ["standard", "tolerated", "deviation"], list(register)
    assert all(set(c) == {"description"} for c in register.values()), register
    known_types = set(notation.TYPES) | set(notation.ALIASES) | {"*"}
    for i, row in enumerate(rules["nesting"], 1):
        where = f"row {i} ({row.get('relation')})"
        assert row["relation"] in notation.RELATIONS, f"{where}: unknown relationship"
        assert row["direction"] in ("source", "target"), f"{where}: direction {row['direction']!r}"
        assert row["conformance"] in register, f"{where}: conformance {row['conformance']!r}"
        extra = set(row) - {"container", "nested", "relation", "direction", "conformance",
                            "when", "note", "rationale"}
        assert not extra, f"{where}: unknown fields {sorted(extra)}"
        for side in ("container", "nested"):
            assert row[side], f"{where}: {side} is empty"
            unknown = [t for t in row[side] if t not in known_types]
            assert not unknown, f"{where}: unknown types in {side}: {unknown}"


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
