# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The generator's names as one namespace, for the chain, the checks and the
exporters (`from . import facade as A`, then `A.<name>`).

`A.<name>` returns the current value from the module that defines the name,
via `lookup()`, just like the facade script archimate-view.py. The package
itself cannot play this role: `archimate_kit.layout` is both a submodule and
a function, and the submodule attribute wins.
"""


def __getattr__(name):
    import archimate_kit
    return archimate_kit.lookup(name)
