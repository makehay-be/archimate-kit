# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""paths.py — the repo's fixed paths, shared by the test scripts.

The tests live outside the plugin (`tests/`), so they do not ship to users'
plugin cache. Every test script takes its paths from here instead of deriving
them itself, so a future move touches only one file.

Every test script imports this file first, so this is also where we set
`sys.dont_write_bytecode`: that way, a test that imports the `archimate_kit`
package directly leaves no `__pycache__` behind in the skill directory.
"""
import atexit
import os
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True

TESTS = os.path.dirname(os.path.abspath(__file__))
TESTDATA = os.path.join(TESTS, "testdata")
REPO = os.path.dirname(TESTS)
PLUGIN = os.path.join(REPO, "plugins", "archimate-kit")
SKILL = os.path.join(PLUGIN, "skills", "view")
SCRIPTS = os.path.join(SKILL, "scripts")
EXAMPLES = os.path.join(SKILL, "references", "examples")
BENCHMARKS = os.path.join(REPO, "benchmarks")

# The package `archimate_kit` lives in the scripts directory: tests import it
# directly (`from archimate_kit import facade as A`), never a script.
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)


# An empty home folder for the calls that look for an old install
# (`--doctor`, `--start`): on a machine where archimate-svg is still installed,
# their output would otherwise get one line more than in CI.
EMPTY_HOME = tempfile.mkdtemp(prefix="archimate-home-")
atexit.register(shutil.rmtree, EMPTY_HOME, True)
