# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""Text metrics without a renderer: the estimated width of a label and how it wraps."""
from .constants import WIDTH_PER_CHAR


# ---- text --------------------------------------------------------------------
def _text_width(text):
    return len(text) * WIDTH_PER_CHAR


def _wrap(label, max_px):
    """Word wrap on estimated width. A word that is too long by itself gets a
    line of its own (and so widens the box)."""
    words = str(label).split()
    if not words:
        return [""]
    lines, current = [], words[0]
    for w in words[1:]:
        if _text_width(current + " " + w) <= max_px:
            current += " " + w
        else:
            lines.append(current)
            current = w
    lines.append(current)
    return lines
