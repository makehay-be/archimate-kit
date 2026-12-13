#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_reading_budget.py — the core docs stay within their reading budget.

Why this exists: MAINTAINING.md §"Core and background" sets a reading budget in
bytes, because the turnaround time of a diagram scales with the text the
agent reads. Nothing enforced that budget, and at 0.17.0 four of the five
limits were already exceeded. This test works as a ratchet: a file or sum
within budget must stay there, and an overrun must not grow beyond the ceiling
below. Lower a ceiling as soon as the text shrinks; remove it as soon as the
text is back within budget.

    python3 test_reading_budget.py

Exit 0 = nothing has grown above its budget or ceiling.
"""
import os
import sys

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401

FILES = {
    "SKILL.md": "SKILL.md",
    "procedure.md": "references/procedure.md",
    "notation.md": "references/notation.md",
    "notation-rules.md": "references/notation-rules.md",
    "view-types.md": "references/view-types.md",
}

# Budget from MAINTAINING.md §"Core and background".
# view-types.md: no larger than at 0.17.0.
BUDGET = {
    "SKILL.md": 6000,
    "procedure.md": 8500,
    "notation.md": 8500,
    "notation-rules.md": 8500,
    "view-types.md": 2503,
    "start": 25500,            # SKILL.md + procedure + notation-rules + view-types
    "start+notation": 34000,
}

# Temporary ceilings above budget (levels at 0.17.0, only lowered since; last lowered when the rule codes went, before 1.0).
CEILING = {
    "SKILL.md": 7101,
    "procedure.md": 8613,
    "notation.md": 9010,
    "start": 26102,
    "start+notation": 35112,
}


def _sizes():
    m = {k: os.path.getsize(os.path.join(SKILL, p)) for k, p in FILES.items()}
    m["start"] = m["SKILL.md"] + m["procedure.md"] + m["notation-rules.md"] + m["view-types.md"]
    m["start+notation"] = m["start"] + m["notation.md"]
    return m


def test_within_budget_or_ceiling():
    errors = []
    for k, size in _sizes().items():
        limit = max(BUDGET[k], CEILING.get(k, 0))
        status = "ok" if size <= BUDGET[k] else f"over budget {BUDGET[k]}, ceiling {limit}"
        print(f"    {k:<20} {size:>6} B  {status}")
        if size > limit:
            errors.append(f"{k}: {size} B > {limit} B")
    assert not errors, "reading budget exceeded: " + "; ".join(errors)


def test_ceilings_are_not_too_loose():
    # a ceiling that is higher than the current size must come down to match
    sizes = _sizes()
    too_loose = [f"{k}: ceiling {p}, now {sizes[k]}" for k, p in CEILING.items()
               if sizes[k] < p and sizes[k] > BUDGET[k]]
    obsolete = [k for k in CEILING if sizes[k] <= BUDGET[k]]
    assert not too_loose, "lower the ceiling: " + "; ".join(too_loose)
    assert not obsolete, "within budget, remove the ceiling: " + ", ".join(obsolete)


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
