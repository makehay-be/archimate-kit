#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_package.py — the structure of the package `archimate_kit` matches
what the facade and MAINTAINING.md ("How the generator is built") promise.

Why this exists: the facade `archimate-view.py` forwards every name from the
module that defines it, via the table `ORIGIN`. That table is maintained by
hand. Anyone who adds, renames or moves a function without updating the
table breaks every hyphenated script, test or measurement that looks up that
name via the facade, and that only shows up at the first call. The
translation of all identifiers into English renames hundreds of names: this
test catches every forgotten row right away. It also guards the load order: a
module imports only from modules listed earlier in `MODULES`, with one
documented exception.

    python3 test_package.py

Exit 0 = table, modules and load order are correct.
"""
import ast
import importlib
import importlib.util
import os
import subprocess
import sys

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401
PACKAGE = os.path.join(HERE, "archimate_kit")

# The only import that goes against the load order (at the bottom of
# layout.py, see __init__.py).
BACKWARD = {("layout", "geometry")}
# Names the facade script defines itself: `main` calls `cli.main`.
OWN_TO_FACADE = {"main"}

if HERE not in sys.path:
    sys.path.insert(0, HERE)
kit = importlib.import_module("archimate_kit")


def _tree(module):
    with open(os.path.join(PACKAGE, module + ".py"), encoding="utf-8") as f:
        return ast.parse(f.read())


def _definitions(tree):
    """Return the names that a module defines itself at the top level."""
    result = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            result.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            target_nodes = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target_node in target_nodes:
                for n in ast.walk(target_node):
                    if isinstance(n, ast.Name):
                        result.add(n.id)
    return {n for n in result if not (n.startswith("__") and n.endswith("__"))}


def test_modules_are_all_files():
    files = []
    for dirpath, dirnames, names in os.walk(PACKAGE):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        prefix = os.path.relpath(dirpath, PACKAGE).replace(os.sep, ".")
        for n in names:
            if n.endswith(".py") and n != "__init__.py":
                files.append(n[:-3] if prefix == "." else f"{prefix}.{n[:-3]}")
    listed = list(kit.MODULES) + list(kit.ON_DEMAND)
    assert sorted(listed) == sorted(files), (
        f"MODULES + ON_DEMAND {sorted(listed)} ≠ files {sorted(files)}")
    assert len(set(listed)) == len(listed), "a module appears twice in MODULES or ON_DEMAND"


def test_generator_does_not_load_the_modes():
    # The generator (MODULES) imports a mode only inside a function, never at
    # load time: the modes reach the generator through the facade, and a
    # load-time import would close a cycle. Checked in a fresh process, so any
    # form of import counts (relative, absolute, inside try/except).
    code = ("import sys\nsys.dont_write_bytecode = True\n"
            f"sys.path.insert(0, {HERE!r})\n"
            "import archimate_kit as kit\n"
            "print('\\n'.join(m for m in kit.ON_DEMAND if 'archimate_kit.' + m in sys.modules))\n")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "", "loaded on importing the package: " + r.stdout.split()[0]


def test_every_mode_imports():
    for module in kit.ON_DEMAND:
        importlib.import_module("archimate_kit." + module)


def test_origin_covers_every_definition():
    seen = {}
    errors = []
    for module in kit.MODULES:
        for def_name in sorted(_definitions(_tree(module))):
            if def_name in seen:
                errors.append(f"{def_name!r} is defined in both {seen[def_name]} and {module}")
            seen[def_name] = module
            if kit.ORIGIN.get(def_name) != module:
                errors.append(f"{def_name!r} is in {module}.py, ORIGIN says "
                              f"{kit.ORIGIN.get(def_name)!r}")
    for def_name, module in sorted(kit.ORIGIN.items()):
        if seen.get(def_name) != module:
            errors.append(f"ORIGIN[{def_name!r}] = {module!r}, but {module}.py does not "
                          f"define that name")
    assert not errors, "ORIGIN disagrees with the modules:\n  " + "\n  ".join(errors)


def test_load_order():
    position = {m: i for i, m in enumerate(kit.MODULES)}
    errors = []
    for module in kit.MODULES:
        for node in ast.walk(_tree(module)):
            if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module:
                source = node.module.split(".")[0]
                if source in {m.split(".")[0] for m in kit.ON_DEMAND}:
                    continue                    # a mode, imported inside a function
                if position[source] >= position[module] and (module, source) not in BACKWARD:
                    errors.append(f"{module} imports from {source} (line {node.lineno})")
    assert not errors, "import against the load order:\n  " + "\n  ".join(errors)


def test_one_entry_point():
    # Since 1.0 scripts/ holds one entry point and its shell wrapper; the
    # shims under the 0.x names are gone, and a 0.x name is an unknown file.
    entries = sorted(n for n in os.listdir(HERE) if os.path.isfile(os.path.join(HERE, n)))
    assert entries == ["archimate-view.py", "doctor.sh"], entries


def test_facade_gives_the_live_name():
    spec = importlib.util.spec_from_file_location("archimate_kit_package_test",
                                                  os.path.join(HERE, "archimate-view.py"))
    facade = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(facade)
    for def_name, module in kit.ORIGIN.items():
        if def_name in OWN_TO_FACADE:
            continue
        real = getattr(importlib.import_module("archimate_kit." + module), def_name)
        assert getattr(facade, def_name) is real, f"the facade returns something else for {def_name!r}"
    try:
        facade.does_not_exist
    except AttributeError:
        pass
    else:
        raise AssertionError("an unknown name should raise AttributeError")
    # a value that a module rebinds comes through live
    rules = importlib.import_module("archimate_kit.rules")
    old = rules._spec_dir
    try:
        rules._spec_dir = "marker"
        assert facade._spec_dir == "marker"
    finally:
        rules._spec_dir = old


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
