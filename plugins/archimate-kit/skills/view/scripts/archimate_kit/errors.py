# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The two exceptions that make the scripts exit with code 2: an error in the spec or in the invocation."""


class SpecError(Exception):
    """A spec that is wrong. Always fail loudly, never silently draw something wrong.

    `problems` is one message or a list of them; each becomes its own ERROR
    line. `source` names what is wrong (a house-rules file, say); without it
    the line names the spec being read (messages.current_source)."""

    def __init__(self, problems, source=None):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        self.source = source
        super().__init__("\n".join(self.problems))


class UsageError(Exception):
    """An invocation that is wrong (an unknown id in `--measure=`, a target path
    without `.svg` with `--chain`). A separate class from SpecError: the spec
    itself is fine, and the line reads `ERROR       command line: …`, or names
    `source` (the diagram that --embed needs, say) when the problem is a file,
    not the call. It also exits with code 2."""

    def __init__(self, message, source=None):
        self.source = source
        super().__init__(message)
