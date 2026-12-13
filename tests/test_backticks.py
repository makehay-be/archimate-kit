#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_backticks.py — what the docs quote between backticks, the scripts print.

Why this exists: SKILL.md and references/ quote report labels and values
literally (`GEOMETRY`, `RESULT`, `OFF CANVAS`, `Metrics:`), and the agent looks
for exactly that text in the output. When the output is renamed and a doc is
not, the agent searches for a label that no longer exists, and no test notices.
This test takes every backtick-quoted text in SKILL.md and references/**/*.md
with at least three capital letters (or a capitalized word with a colon, such
as `Metrics:`) and checks that it occurs in the code (archimate_kit/**/*.py,
archimate-view.py) or in the goldens and examples, as a whole word.

A quote that holds a report value (`exit 0 — green`, anything with ` — `) or
one of the lowercase values in VALUES is checked too. A quote with a
placeholder (`<…>`, `…`, or a lone `N`, `K` or `M`) is a template: each fixed
piece of it (between placeholders and column padding) must occur, where a
plural may stand for the singular the code passes to `pluralize()`. Everything else that
is not printed output (type names, file names, colors) is in ALLOWED, each
with its reason. RETIRED lists the Dutch labels of 0.x, renamed to English in 1.0: some still occur
in the corpus (the examples embed an old layout comment), so the occurrence
check alone would let them through.

    python3 test_backticks.py

Exit 0 = every quoted output value exists.
"""
import glob
import os
import re
import sys

from paths import REPO, SKILL, TESTDATA, EXAMPLES, SCRIPTS as HERE  # noqa: E402,F401

DOCS = [os.path.join(SKILL, "SKILL.md")] + sorted(
    glob.glob(os.path.join(SKILL, "references", "**", "*.md"), recursive=True))

# Quotes that are not printed output, so the corpus need not contain them.
ALLOWED = (
    # the placeholder for the skill directory, and the commands built on it
    (r"SKILLDIR|python3 SKILLDIR/.*", "placeholder for the skill directory"),
    (r"\$CLAUDE_PLUGIN_ROOT/.*", "environment variable of Claude Code, not of the scripts"),
    (r"(\.\./)*[\w.-]+\.md", "file name"),
    (r"#[0-9A-F]{6}", "layer color of draw.io, quoted from its documentation"),
    (r"exitX/exitY/entryX/entryY|.*=.*;", "draw.io style keys and style strings"),
    (r"[A-Z][a-z]+_[A-Za-z]+( [⊃→] [A-Z][a-z]+_[A-Za-z]+)*",
     "ArchiMate type name or type pair; test_rules_md.py checks the pairs against the data"),
    (r'"Contract Management \(Capability\)"', "example label of a spec"),
    (r"requester → gateway → API", "example chain in the prose"),
    (r"chain PNG \(.*\)", "value of the closing block the agent writes (Step 5), not printed"),
    (r"Files:|Step 5:|Intentional:|Duration:",
     "label of the closing block the agent writes (SKILL.md); the harness reads it, no script "
     "prints it"),
)

# Lowercase report values the agent reads (procedure.md, SKILL.md).
# (`fast path`, `viewed via …` and `chain PNG …` are values of the closing block that
# the agent writes itself, like its labels in ALLOWED.)
VALUES = (r"none", r"laid out by the generator.*", r"skipped.*", r"green.*")

# The 0.x report labels, renamed from Dutch to English in 1.0. A doc that quotes one
# of these points the agent to a label the scripts no longer print.
RETIRED = ("GEOMETRIE", "NIET 1D", "LABEL BREED", "PORTRET", "UITKOMST", "PLAATCHECK",
           "BUITEN CANVAS", "TITEL OVER", "GEEN", "OMGEVING", "HUISREGELS", "TYPEN",
           "NIET UITGEVOERD", "Meetregel:", "PLAAT", "NESTEN", "DOZEN", "KRUISING", "DOOR BOX",
           "KOPBAND", "UITSTEKER", "DEKT PIJL", "LABEL OVER", "LOS VAN ELEMENT", "EVENWIJDIG",
           "Bestanden:", "Stap 5:", "Bewust:", "Doorlooptijd:")

# The Dutch report values of 0.x. Checked only in short quotes (a quote
# is a value, not prose) and as a whole word that is not part of a longer
# hyphenated name.
RETIRED_VALUES = ("geen", "snelpad", "bekeken via", "keten-PNG", "gelegd door de generator",
                  "aanvaard", "groen", "zachte melding", "zachte meldingen", "verstreken",
                  "plaat klaar", "bevinding", "bevindingen", "niet gemeten")

# A quote with at least this many capitals counts as a label. Chosen by eye, not measured.
MIN_CAPITALS = 3
# A retired value counts only in a quote up to this length: a quote up to this length is a
# value, not prose. Chosen by eye, not measured.
SHORT_QUOTE = 60

FENCE = re.compile(r"^```.*?^```", re.M | re.S)
QUOTE = re.compile(r"`([^`\n]+)`")
PLACEHOLDER = re.compile(r"<[^>]*>|…|(?<!\w)[NKM](?!\w)")
LABEL = re.compile(r"[A-Z][A-Z0-9]+(?: [A-Z][A-Z0-9]+)*")


def _corpus():
    files = glob.glob(os.path.join(HERE, "archimate_kit", "**", "*.py"), recursive=True)
    files.append(os.path.join(HERE, "archimate-view.py"))
    for root in (os.path.join(TESTDATA, "golden"), EXAMPLES):
        files += [p for p in glob.glob(os.path.join(root, "**", "*"), recursive=True)
                  if os.path.isfile(p)]
    parts = []
    for p in files:
        try:
            with open(p, encoding="utf-8") as f:
                parts.append(f.read())
        except UnicodeDecodeError:
            continue                                   # a PNG among the examples
    return "\n".join(parts)


def _occurs(text, corpus):
    return re.search(r"(?<!\w)" + re.escape(text) + r"(?!\w)", corpus) is not None


def _quotes(text):
    """Backtick quotes outside fenced blocks, with at least three capitals or as `Word:`."""
    for m in QUOTE.finditer(FENCE.sub("", text)):
        q = m.group(1)
        if (sum(c.isupper() for c in q) >= MIN_CAPITALS or re.fullmatch(r"[A-Z][a-z]+(?: \d+)?:", q)
                or re.search(r"\bexit \d| — ", q)
                or any(re.fullmatch(v, q) for v in VALUES)):
            yield q


def _piece_occurs(piece, corpus):
    """A fixed piece of a template, or its singular: `soft warnings` may come
    from `pluralize(n, "soft warning")`, `boxes` from `"box"`."""
    return any(_occurs(form, corpus) for form in
               (piece, re.sub(r"(?<=x)es\b|(?<=[a-z])s\b", "", piece)))


def _pieces(quote):
    """The fixed pieces of a template: split at placeholders and column padding,
    trimmed of edge punctuation, without pieces that hold no letters."""
    for piece in re.split(r"<[^>]*>|…|(?<!\w)[NKM](?!\w)|\d+|\s{2,}|: ", quote):
        piece = piece.strip(" :;,.()·—-→")
        if re.search(r"[a-zA-Z]{2}", piece):
            yield piece


def _problem(quote, corpus):
    if any(re.fullmatch(pattern, quote) for pattern, _ in ALLOWED):
        return None
    if _occurs(quote, corpus):
        return None
    if PLACEHOLDER.search(quote) or re.search(r"\s{2,}|\d", quote):
        missing = [p for p in _pieces(quote) if not _piece_occurs(p, corpus)]
        return f"piece(s) {missing} not printed" if missing else None
    return "not printed by any script"


def test_quoted_output_exists():
    corpus = _corpus()
    errors = []
    for doc in DOCS:
        with open(doc, encoding="utf-8") as f:
            text = f.read()
        for q in _quotes(text):
            problem = _problem(q, corpus)
            if problem:
                errors.append(f"{os.path.relpath(doc, SKILL)}: `{q}` — {problem}")
    assert not errors, "quoted output does not exist:\n  " + "\n  ".join(errors)


def test_no_retired_label_is_quoted():
    # also inside fenced blocks: the closing block of SKILL.md is one
    errors = []
    for doc in DOCS:
        with open(doc, encoding="utf-8") as f:
            text = f.read()
        quoted = list(QUOTE.findall(text)) + FENCE.findall(text)
        for old in RETIRED:
            if any(_occurs(old, q) for q in quoted):
                errors.append(f"{os.path.relpath(doc, SKILL)}: `{old}`")
        short = [q for q in QUOTE.findall(FENCE.sub("", text)) if len(q) <= SHORT_QUOTE]
        for old in RETIRED_VALUES:
            pattern = r"(?<![\w-])" + re.escape(old) + r"(?![\w-])"
            if any(re.search(pattern, q) for q in short):
                errors.append(f"{os.path.relpath(doc, SKILL)}: `{old}`")
    assert not errors, "old label still quoted: " + ", ".join(errors)


def test_the_check_catches_a_retired_label():
    # the test above would be worthless if the checks could not see one
    corpus = _corpus()
    assert _problem("GEOMETRIE", corpus) and not _problem("GEOMETRY", corpus)
    assert _problem("UITKOMST", corpus) and not _problem("RESULT", corpus)
    assert _problem("PNG GEEN", corpus)
    assert not _problem("RESULT      exit 0 — green, but N soft warnings", corpus)
    assert _problem("UITKOMST    exit 0 — groen, maar N zachte melding(en)", corpus)
    assert list(_quotes("x `Meetregel:` y")) == ["Meetregel:"]
    assert not _problem("Metrics:", corpus)
    assert all(_occurs(old, f"`{old}`") for old in RETIRED)
    # report values in the decision table, and a stale tail after a label
    assert not _problem("exit 0 — green", corpus)
    assert _problem("exit 0 — groen, maar N zachte meldingen", corpus)
    assert _problem("GEOMETRY    N bevindingen", corpus)
    assert not _problem("GEOMETRY    N findings", corpus)
    assert list(_quotes("`laid out by the generator, accepted` `none` `geen`")) == [
        "laid out by the generator, accepted", "none"]


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
