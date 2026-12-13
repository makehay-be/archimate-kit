#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""archimate-view.py — generator for ArchiMate views as standalone SVG.

Why
---
Long-lived architecture diagrams deserve a notation that gives you control
over the layout. ArchiMate diagrams usually come from PlantUML, whose layout
engine produces crossings and detours you cannot adjust without restructuring
the model. This script closes that gap.

Its vocabulary is **exactly that of Archimate-PlantUML**
(`Application_Component`, `Business_Role`, …), so a spec is a 1-to-1
translation of a PlantUML block and both media share one vocabulary. And it
is the only notation in which the kit's three notation rules are
machine-enforced instead of remembered by hand (see
references/notation-rules.md):

  nesting/no-line-when-nested
        nesting replaces the line — a relation between parent and child is
        not drawn, but it does stay in the spec (the model remains the source
        of truth, and the spec can still be translated to PlantUML without
        loss).
  label/no-type-suffix
        no `(Type)` suffix in labels; `--legend` produces the legend line
        with exactly the types that occur in *this* diagram.
  nesting/needs-allowed-relation
        nesting is the preferred representation, but only for the type pairs
        in NESTING_RULES (standard, tolerated, deviation) plus, if present,
        project rows from a ```json notation-rules``` block in
        `.archimate-kit/house-rules.md` (see _load_project_nesting_rules),
        filtered by its policy.
        A pair that is not in the table makes the script fail loudly.

Usage
-----
  python3 archimate-view.py --help               # every mode, one line each
  python3 archimate-view.py                       # demo → stdout
  python3 archimate-view.py out.svg              # demo → out.svg
  python3 archimate-view.py spec.json out.svg    # own spec → out.svg
  python3 archimate-view.py spec.json --validate
                                                 # validate only, write nothing
  python3 archimate-view.py spec.json --measure  # geometry report → stdout
  python3 archimate-view.py spec.json --measure=id1,id2
                                                 # same, limited to those
                                                 # elements
  python3 archimate-view.py spec.json --legend   # legend line (label/no-type-suffix) → stdout
  python3 archimate-view.py spec.json --plantuml  # the same model as an
                                                 # Archimate-PlantUML block
                                                 # → stdout
  python3 archimate-view.py spec.json [target.json] --nest
                                                 # applies the nesting check's
                                                 # remedies to the spec
  python3 archimate-view.py spec.json [target.json] --pin-layout
                                                 # the 2D layout of a bare
                                                 # spec as pos/size in the
                                                 # spec → target.json or stdout
  python3 archimate-view.py --house-rules        # path to
                                                 # .archimate-kit/house-rules.md
                                                 # (upward lookup), or
                                                 # "no house rules"
  python3 archimate-view.py --types              # the vocabulary (element
                                                 # types per layer, relations,
                                                 # aliases) as ±1.6 KB of
                                                 # text → stdout
  python3 archimate-view.py --library b.svg      # overview diagram of all
                                                 # types and relations, from
                                                 # TYPES/RELATIONS
  python3 archimate-view.py spec.json [out.svg] --chain [--png-width=N] [--no-png]
                                                 # the whole check chain in
                                                 # one call: validation, SVG,
                                                 # the checks and the PNG →
                                                 # report (exit 0 green,
                                                 # 1 findings, 2 error in the
                                                 # spec or the call)
  python3 archimate-view.py spec.json [out.svg] --view [--png-width=N] [--no-png]
                                                 # one round: --nest on the
                                                 # spec itself, then --chain;
                                                 # fixes listed at the top,
                                                 # progress shown first
  python3 archimate-view.py spec.json target.md --embed
                                                 # the six parts of procedure
                                                 # §8 between markers in
                                                 # target.md
  python3 archimate-view.py --estimate source    # expected turnaround to the
                                                 # diagram and to the
                                                 # embedding
  python3 archimate-view.py --start source       # everything that precedes
                                                 # modeling, in one call:
                                                 # start clock and estimate,
                                                 # environment, house rules
                                                 # (with their content) and
                                                 # the vocabulary
  python3 archimate-view.py spec.json [spec.json …] --check-geometry
                                                 # the geometry checks
  python3 archimate-view.py spec.json [spec.json …] --check-nesting
                                                 # lines that could be nested
  python3 archimate-view.py spec.json out.drawio --drawio
                                                 # editable draw.io file
  python3 archimate-view.py spec.json out.archimate --archi [--link]
                                                 # Archi model (+ viewer link)
  python3 archimate-view.py --doctor             # can this environment run
                                                 # the skill? exit 0, 1 or 2

Flags
-----
One mode per call: two modes together are exit 2, and so is an option
without its mode (`--png-width=N` and `--no-png` belong to `--chain` and
`--view`). Every mistake on the command line is exit 2 with a message on
stderr, never a silent fallback to rendering: an unknown flag (with a
did-you-mean), an argument with a single `-` (only `-h` exists), a value
without `=` (`--png-width 900`) or on a flag that takes none (`--validate=1`).
`--` ends the options, so that a path may start with `-`. `-h`/`--help`
prints every mode, `--version` the plugin version; both go before any other
mode. The modes and their help text live in MODES in archimate_kit/cli.py.

Exit codes, for every script: 0 ok, 1 findings, 2 an error in the spec or in
the invocation (also a spec that cannot be read).

To adapt a spec: copy DEMO_SPEC from archimate_kit/cli.py into a .json file
and run again. Only the Python standard library is needed.

Spec fields
-----------
  title / desc : accessibility texts (<title>/<desc>) and also the title
                 shown in the diagram.
  width        : int, minimum width of the canvas (default: adapts to the
                 content). Set this only to make a series of diagrams the
                 same width.
  layout       : "row" (default) or "column" — whether the root elements are
                 placed side by side or one below the other. A bare spec (no
                 layout field anywhere) with at least one line gets a 2D
                 layout instead: see autolayout().
  gap          : int, space between the root elements (default 30)
  _intro       : str, the introductory frame of the embedding (`--embed`)
  _key_points  : list[str], the key points of the embedding (`--embed`)
  footer       : str, gray footer line (default: empty — no footer line is
                 drawn, and no space is reserved for it).
  elements     : tree of elements; each element =
                   id       : str, unique key (can be referenced from
                              relations)
                   type     : str, a key from TYPES (= the PlantUML macro
                              name) or from ALIASES. All element types of
                              ArchiMate 3.2 are covered; `--library`
                              draws them.
                   label    : str, without a `(Type)` suffix (label/no-type-suffix). For a
                              junction the label sits *below* the dot; keep
                              it short or leave it empty (the usual case).
                   children : list[element], optional — this is the nesting.
                              Siblings are made the same size (matching the
                              widest for column, the tallest for row) so their
                              edges line up — layout principle 5. That no
                              longer applies as soon as one child has its
                              own `pos`: the children then form a
                              hand-placed 2D grid and "the widest sibling"
                              no longer makes sense.
                   layout   : "row"|"column", direction of the children
                              (default column)
                   gap      : int, space between the children (default GAP).
                              Increase this when an arrow between two
                              nested elements is too short for its own
                              label.
                   size     : [w, h], hard override of the computed size
                   pos      : [x, y], absolute placement (skips auto-layout)
  relations    : list[relation]; each relation =
                   from, to  : element ids. With nesting the container is
                               usually `from`, but not always — the nesting
                               table prescribes the direction per type pair
                               (see archimate_kit/data/notation-rules.json,
                               field `direction`)
                   type      : str, a key from RELATIONS
                   label     : str or list[str]. A list renders as multiple
                               lines, which makes the label narrower —
                               useful for a horizontal arrow that is shorter
                               than its label.
                   route     : [[x,y], …] absolute waypoints, overriding the
                               automatic orthogonal route; at least two:
                               the first snaps to the edge of `from`, the
                               last to the edge of `to`
                   anchor    : [x, y], absolute placement of the line label

Known limitations
-----------------
* **No text measurement.** Without a renderer, label width is a per-character
  estimate (WIDTH_PER_CHAR); better slightly too generous than a label that
  runs into the edge. `--validate` warns when a label overflows its box, and
  `--measure` shows what that estimate yields: the computed box per element, the
  arrow length versus the label area, and, at a bend, the missing overlap in
  pixels.
* **No metamodel validation.** The script checks the type pair of every
  *nesting* against NESTING_RULES plus the project rows. Whether a relation between two
  types may exist at all remains your responsibility — *Mastering
  ArchiMate 3.2* remains the language reference; see
  references/notation-rules.md.
* **Simple routing.** Orthogonal L/Z routes between the nearest box edges,
  without crossing minimization. For a difficult line, pass `route`. That is
  deliberate: nesting/needs-allowed-relation turns most carrier relations into nesting, which leaves
  few lines to route.
* **A junction label falls outside its own box.** The dot is POINT_D wide and
  the label goes below it. The canvas grows to fit it on the right and at the
  bottom, but a long label on a junction near the left edge sticks out there
  (`--chain` reports it as OFF CANVAS). A junction usually should not carry a
  name anyway.
"""
import os
import sys

# No __pycache__ next to the scripts: the skill folder ends up in users'
# caches and repos (the plugin cache, a Copilot copy in .github/skills/).
sys.dont_write_bytecode = True

# The generator itself lives in the archimate_kit package next to this file.
# This file is the façade: the command-line entry point. Code inside the
# package, the tests and benchmarks/ import the package, never this file.
_HERE = os.path.dirname(os.path.realpath(__file__))

if __name__ == "__main__" and sys.argv[1:] == ["--doctor"]:
    # The environment check runs without the package: on a Python that is
    # too old the package may not load, and the check must still say so.
    import importlib.util
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    _spec = importlib.util.spec_from_file_location(
        "archimate_kit_environment", os.path.join(_HERE, "archimate_kit", "environment.py"))
    _env = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(_env)
    sys.exit(_env.check())

if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import archimate_kit as _kit  # noqa: E402
from archimate_kit.cli import main as _main  # noqa: E402
from archimate_kit.errors import UsageError, SpecError  # noqa: E402,F401


def __getattr__(name):
    """`A.<name>` returns the current value from the module that defines the
    name, even for a cache that is rebound when used (the project rows)."""
    return _kit.lookup(name)


def main(argv):
    return _main(argv)


if __name__ == "__main__":
    sys.exit(_kit.lookup("run_entry_point")(main, sys.argv))
