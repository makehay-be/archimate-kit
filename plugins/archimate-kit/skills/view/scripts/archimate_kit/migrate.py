# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""`archimate-view.py --migrate <path>… [--write]`: rewrite old specs.

A spec written for 0.x uses Dutch keys and layout values. 1.0 does not
read them (the loader only says that --migrate converts them); this mode
rewrites them for good. Every 0.x name it knows is in data/migrate-0x.json,
the only place outside the history where they live.

- Without `--write` it is a dry run: a unified diff per file that would
  change, and exit 1 if any would (usable in CI); exit 0 if none.
- With `--write` it writes each changed file atomically (a temporary file
  next to it, then a rename), and exits 0.
- A path is a spec file or a folder; a folder is searched recursively for
  `*.json`, skipping hidden folders and `node_modules`/`__pycache__`. A JSON
  file without a list `elements` is not a spec and is skipped silently.
- The rewrite works on the tokens of the file, not on a parsed and re-dumped
  object: key order, indentation, compact arrays and the rest of the text
  stay as they are. Only the old key names, the old layout values and, in
  the old or new provenance note, the old script and flag names change.
- An unreadable file, invalid JSON or a key in both forms on one object is
  an error for that file (exit 2); the other files are still handled.
- Running it twice changes nothing the second time.

House rules: in a folder it also finds the 0.x house-rules file and writes
`.archimate-kit/house-rules.md` next to it, with the 0.x block as a
```json notation-rules``` block. It copies and does not move: users still on
0.x read the old file. Prose that names an old term (`review_terms` in
the table) gets a REVIEW line; the text itself stays as it is. A
house-rules file at the new place that still holds the 0.x block is
rewritten in place.

`_nest` on a relationship (set by hand) is always dropped: 1.0 does not read
it. Where the generator, with the house rules of the spec as this run
converts them, derives another value, a REVIEW line says how 0.x drew the
relationship, how 1.0 draws it, and how to get the 0.x drawing back.

Markdown: in `*.md` it rewrites only the two marker lines of an embedded
block with the 0.x marker, `<!-- <old>: x -->` and `<!-- /<old>: x -->`, to
`archimate-kit`. The content of the block stays as it is, with a REVIEW
line: the next `--view` and `--embed` refresh it. A folder with a SKILL.md
(a copy of the skill) is skipped: its docs describe the markers, they do not
hold a diagram.
"""
import difflib
import json
import os
import re
import sys
import tempfile

from .messages import pluralize
from . import rules as _rules

SKIP_DIRS = {"node_modules", "__pycache__"}
_TABLE = _rules.MIGRATE_TABLE
_ROWS = _TABLE["renames"]
RELATION_KEYS = {r["old"]: r["new"] for r in _ROWS if r["kind"] == "spec-key" and r["on"] == "relationship"}
TOP_KEYS = {r["old"]: r["new"] for r in _ROWS if r["kind"] == "spec-key" and r["on"] == "spec"}
LAYOUT_VALUES = _rules.old_names("spec-value")
# the provenance note, under its old and its new key
_PROVENANCE_KEYS = {k for k, v in TOP_KEYS.items() if v == "_provenance"} | {"_provenance"}
# script and flag names in the free text of the provenance note; the longest first,
# so that a long old name is not read as a shorter one it starts with
_COMMANDS = sorted(((r["old"], r["new"]) for r in _ROWS if r["kind"] in ("script", "flag")),
                   key=lambda pair: -len(pair[0]))
_COMMAND_RE = re.compile("|".join(r"(?<![\w-])" + re.escape(old) + r"(?![\w-])"
                                  for old, _ in _COMMANDS))
_COMMAND_NEW = dict(_COMMANDS)
# the embed markers in Markdown: old -> new
_MARKERS = list(_rules.old_names("embed-marker").items())
_MARKER_RE = re.compile(r"<!-- (/?)(" + "|".join(re.escape(old) for old, _ in _MARKERS)
                        + r"): ([^\n]*?) -->")
_MARKER_NEW = dict(_MARKERS)


class _Conflict(Exception):
    pass


class _Scanner:
    """A minimal JSON reader that records where each object key and each
    string value sits in the text, with the path that leads to it."""

    _WS = re.compile(r"[ \t\r\n]*")
    _STRING = re.compile(r'"(?:[^"\\]|\\.)*"', re.S)
    _ATOM = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null")

    def __init__(self, text):
        self.text = text
        self.keys = []      # (start, end, key, path of the object)
        self.members = []   # (start of the key, end of the value, key, path of the object)
        self.strings = []   # (start, end, value, path of the value)

    def scan(self):
        i = self._value(self._ws(0), ())
        if self._ws(i) != len(self.text):
            raise ValueError("text after the JSON document")

    def _ws(self, i):
        return self._WS.match(self.text, i).end()

    def _string(self, i):
        m = self._STRING.match(self.text, i)
        if not m:
            raise ValueError(f"string expected at position {i}")
        return m.end(), json.loads(m.group(0))

    def _value(self, i, path):
        c = self.text[i:i + 1]
        if c == "{":
            i = self._ws(i + 1)
            if self.text[i:i + 1] == "}":
                return i + 1
            while True:
                start = i
                i, key = self._string(i)
                self.keys.append((start, i, key, path))
                i = self._ws(i)
                if self.text[i:i + 1] != ":":
                    raise ValueError(f"':' expected at position {i}")
                i = self._value(self._ws(i + 1), path + (key,))
                self.members.append((start, i, key, path))
                i = self._ws(i)
                if self.text[i:i + 1] == ",":
                    i = self._ws(i + 1)
                    continue
                if self.text[i:i + 1] == "}":
                    return i + 1
                raise ValueError(f"',' or '}}' expected at position {i}")
        if c == "[":
            i = self._ws(i + 1)
            if self.text[i:i + 1] == "]":
                return i + 1
            n = 0
            while True:
                i = self._ws(self._value(i, path + (n,)))
                n += 1
                if self.text[i:i + 1] == ",":
                    i = self._ws(i + 1)
                    continue
                if self.text[i:i + 1] == "]":
                    return i + 1
                raise ValueError(f"',' or ']' expected at position {i}")
        if c == '"':
            end, value = self._string(i)
            self.strings.append((i, end, value, path))
            return end
        m = self._ATOM.match(self.text, i)
        if not m:
            raise ValueError(f"unexpected character at position {i}")
        return m.end()


def _is_element_path(path):
    """`("elements", 0)`, `("elements", 0, "children", 2)`, …"""
    if len(path) < 2 or path[0] != "elements" or len(path) % 2:
        return False
    return all(isinstance(path[k], int) for k in range(1, len(path), 2)) and \
        all(path[k] == "children" for k in range(2, len(path), 2))


def migrate_text(text):
    """Return `(new_text, changes, notes)` for the spec in `text`: the
    rewritten text, the `(old, new)` names it changed (each once, in order)
    and notes for the reader (an unknown layout value). Raises ValueError for
    text that is not a JSON object, and _Conflict for a key in both forms."""
    scanner = _Scanner(text)
    scanner.scan()
    edits, changes, notes = [], [], []
    keys_by_object = {}
    for start, end, key, path in scanner.keys:
        keys_by_object.setdefault(path, set()).add(key)

    def change(old, new):
        if (old, new) not in changes:
            changes.append((old, new))

    for start, end, key, path in scanner.keys:
        table = None
        if path == ():
            table = TOP_KEYS
        elif len(path) == 2 and path[0] == "relations" and isinstance(path[1], int):
            table = RELATION_KEYS
        if table and key in table:
            new = table[key]
            if new in keys_by_object[path]:
                where = "the spec" if path == () else f"relationship {path[1] + 1}"
                raise _Conflict(f"{where} has both `{key}` and `{new}`: keep one")
            edits.append((start, end, json.dumps(new, ensure_ascii=False)))
            change(key, new)
    for start, end, value, path in scanner.strings:
        if path and path[-1] == "layout" and (path[:-1] == () or _is_element_path(path[:-1])):
            if value in LAYOUT_VALUES:
                edits.append((start, end, json.dumps(LAYOUT_VALUES[value])))
                change(value, LAYOUT_VALUES[value])
            elif value not in ("row", "column"):
                # what 0.x drew it as: anything but its row value was a column
                edits.append((start, end, '"column"'))
                change(value, "column")
                notes.append(f'layout {json.dumps(value, ensure_ascii=False)} '
                             f'was drawn as a column so far; it is now "column"')
        elif len(path) == 1 and path[0] in _PROVENANCE_KEYS:
            new_value = _COMMAND_RE.sub(lambda m: _COMMAND_NEW[m.group(0)], value)
            if new_value != value:
                edits.append((start, end, json.dumps(new_value, ensure_ascii=False)))
                for old, new in _COMMANDS:
                    if re.search(r"(?<![\w-])" + re.escape(old) + r"(?![\w-])", value):
                        change(old, new)
    if not edits:
        return text, [], notes
    out, last = [], 0
    for start, end, replacement in sorted(edits):
        out.append(text[last:start])
        out.append(replacement)
        last = end
    out.append(text[last:])
    return "".join(out), changes, notes


def _drop_member(text, start, end):
    """`text` without the object member from `start` (its key) to `end` (the
    end of its value), and the comma that separates it from a neighbor."""
    after = end
    while after < len(text) and text[after] in " \t\r\n":
        after += 1
    if text[after:after + 1] == ",":                  # a member follows
        after += 1
        while after < len(text) and text[after] in " \t\r\n":
            after += 1
        return text[:start] + text[after:]
    before = start - 1
    while before >= 0 and text[before] in " \t\r\n":
        before -= 1
    if text[before:before + 1] == ",":                # the last member
        return text[:before] + text[end:]
    return text[:start] + text[end:]                  # the only member


def drop_nest(text, path):
    """Return `(new_text, changes, notes)`: `_nest` removed from every
    relationship. A note for each one where the generator, with the house
    rules for `path`, derives another value, and one when the spec does not
    validate, so that nothing could be compared."""
    scanner = _Scanner(text)
    scanner.scan()
    spans = [(start, end, p[1]) for start, end, key, p in scanner.members
             if key == "_nest" and len(p) == 2 and p[0] == "relations" and isinstance(p[1], int)]
    if not spans:
        return text, [], []
    from .specfile import _shape_problem, check_layout, strip_annotations
    from .validate import validate
    spec = json.loads(text)

    def dropped(notes):
        new_text = text
        for start, end, _ in sorted(spans, reverse=True):
            new_text = _drop_member(new_text, start, end)
        return new_text, [("_nest", "(dropped)")], notes

    problem = _shape_problem(spec)
    if problem:
        return dropped([f"dropped _nest unchecked: the spec does not validate ({problem}); "
                        f"check the nestings once it does"])
    given = {i: spec["relations"][i]["_nest"] for _, _, i in spans}
    for r in spec.get("relations") or []:
        if isinstance(r, dict):
            r.pop("_nest", None)
    try:
        check_layout(spec)
        strip_annotations(spec)
        _rules.use_spec_dir(path)
        _, _, relations = validate(spec)
    except Exception as e:          # SpecError, or a value of the wrong type
        first = (str(e).splitlines() or [type(e).__name__])[0]
        return dropped([f"dropped _nest unchecked: the spec does not validate ({first}); "
                        f"check the nestings once it does"])
    notes = []
    for _, _, i in spans:
        derived = relations[i].get("_nest", False)
        if bool(given[i]) != bool(derived):
            r = relations[i]
            a, b = r.get("from"), r.get("to")
            notes.append(f"0.x drew {a} → {b} as nesting; 1.0 draws a line. Put {b!r} in the "
                         f"`children` of {a!r} (or the other way around) to nest it, with a "
                         f"relationship the nesting table allows."
                         if given[i] else
                         f"0.x drew {a} → {b} as a line; 1.0 nests it, as the nesting table says.")
    return dropped(notes)


# ---- house rules ------------------------------------------------------------
# the row keys of the 0.x block: the old ones renamed, the ones that kept
# their name (`container`) as they are
_OLD_ROW_KEYS = dict(_rules.old_names("row-key"), container="container")
_OLD_DIRECTIONS = _rules.old_names("row-value")
_OLD_TERMS = tuple(_TABLE["review_terms"])
_OLD_BLOCK_RE = re.compile(r"```json " + _rules.OLD_BLOCK + r"[ \t]*\r?\n(.*?)```", re.S)


def migrate_house_rules_text(text):
    """Return `(new_text, changes, notes)` for a house-rules file: the old
    0.x block as a notation-rules block with English row keys and
    a policy that keeps today's behavior. Raises ValueError for an old block
    that is not a JSON list of objects."""
    blocks = _OLD_BLOCK_RE.findall(text)
    changes, notes = [], []
    if blocks and re.search(r"```json " + re.escape(_rules.BLOCK) + r"[ \t]*\r?\n", text):
        raise ValueError(f"both a {_rules.OLD_BLOCK} and a {_rules.BLOCK} block; merge them first")
    if len(blocks) > 1:
        raise ValueError(f"{len(blocks)} {_rules.OLD_BLOCK} blocks; merge them into one first")
    if blocks:
        try:
            rows = json.loads(blocks[0])
        except ValueError as e:
            raise ValueError(f"the {_rules.OLD_BLOCK} block is not valid JSON ({e})")
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ValueError(f"the {_rules.OLD_BLOCK} block is not a list of objects")
        changes.append((_rules.OLD_BLOCK, _rules.BLOCK))
        new_rows = []
        for n, row in enumerate(rows):
            new_row = {}
            for k, v in row.items():
                if k not in _OLD_ROW_KEYS:
                    # the old reader ignored any other key (and always counted
                    # a row as deviation); the new block refuses unknown keys
                    notes.append(f"row {n + 1}: dropped the key {k!r}, which the "
                                 f"{_rules.BLOCK} block does not accept"
                                 + (" (the old block counted every row as a deviation)"
                                    if k == "conformance" else
                                    "; move its content into 'rationale' to keep it"))
                    continue
                new_k = _OLD_ROW_KEYS.get(k, k)
                if new_k != k and (k, new_k) not in changes:
                    changes.append((k, new_k))
                if new_k == "direction" and v in _OLD_DIRECTIONS:
                    if (v, _OLD_DIRECTIONS[v]) not in changes:
                        changes.append((v, _OLD_DIRECTIONS[v]))
                    v = _OLD_DIRECTIONS[v]
                new_row[new_k] = v
            new_rows.append(new_row)
        from .errors import SpecError
        try:
            _rules._check_rows("", new_rows)
        except SpecError as e:
            raise ValueError("the converted block is not valid: " + "; ".join(
                p.rstrip(".") for p in e.problems))      # with the row: nesting[0]: …
        # one row per line, as people write the block by hand
        policy = {"allow": list(_rules.DEFAULT_POLICY["allow"]), "warn": []}
        lines = ",\n".join("    " + json.dumps(r, ensure_ascii=False) for r in new_rows)
        body = (f'{{\n  "policy": {json.dumps(policy)},\n  "nesting": ['
                + (f"\n{lines}\n  " if new_rows else "") + "]\n}")
        if "\r\n" in text:
            body = body.replace("\n", "\r\n")
        eol = "\r\n" if "\r\n" in text else "\n"
        text = _OLD_BLOCK_RE.sub(lambda m: f"```json {_rules.BLOCK}{eol}{body}{eol}```", text, count=1)
    prose = _OLD_BLOCK_RE.sub("", text)
    for term in _OLD_TERMS:
        if term in prose:
            notes.append(f"the text mentions {term!r}: review it (see references/house-rules.example.md)")
    return text, changes, notes


def _house_rules_files(paths):
    """`(source, target)` per house-rules file under `paths`: the old file
    and the new path next to it, or a new file and itself."""
    seen = set()
    for path in paths:
        if os.path.isdir(path):
            for dirpath, dirnames, _ in os.walk(path):
                dirnames[:] = sorted(d for d in dirnames
                                     if not d.startswith(".") and d not in SKIP_DIRS)
                for rel in (_rules.OLD_HOUSE_RULES_RELPATH, _rules.HOUSE_RULES_RELPATH):
                    candidate = os.path.join(dirpath, rel)
                    if os.path.isfile(candidate) and candidate not in seen:
                        seen.add(candidate)
                        yield candidate, _target(candidate)
        elif path.endswith(_rules.OLD_HOUSE_RULES_RELPATH) or path.endswith(_rules.HOUSE_RULES_RELPATH):
            if path not in seen:
                seen.add(path)
                yield path, _target(path)


def _old_house_rules_above(spec_path):
    """The 0.x house-rules file that the spec at `spec_path` would have read:
    the nearest one from its folder upward, if no new file comes first."""
    d = os.path.dirname(os.path.abspath(spec_path))
    while True:
        if os.path.isfile(os.path.join(d, _rules.HOUSE_RULES_RELPATH)):
            return None
        old = os.path.join(d, _rules.OLD_HOUSE_RULES_RELPATH)
        if os.path.isfile(old):
            return old
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _target(path):
    if path.endswith(_rules.OLD_HOUSE_RULES_RELPATH):
        project = path[:-len(_rules.OLD_HOUSE_RULES_RELPATH)]
        return os.path.join(project, _rules.HOUSE_RULES_RELPATH) if project else _rules.HOUSE_RULES_RELPATH
    return path


def _spec_files(paths):
    """The JSON files under `paths`, in a stable order; a file given by name
    is always included."""
    for path in paths:
        if os.path.isdir(path):
            for dirpath, dirnames, names in os.walk(path):
                dirnames[:] = sorted(d for d in dirnames
                                     if not d.startswith(".") and d not in SKIP_DIRS)
                for name in sorted(names):
                    if name.lower().endswith(".json"):
                        yield os.path.join(dirpath, name), False
        elif not (path.endswith(_rules.OLD_HOUSE_RULES_RELPATH)
                  or path.endswith(_rules.HOUSE_RULES_RELPATH) or path.lower().endswith(".md")):
            yield path, True


def migrate_markdown_text(text):
    """Return `(new_text, changes, notes)` for a Markdown file: the old embed
    markers rewritten to the new ones, nothing else."""
    found = _MARKER_RE.findall(text)
    if not found:
        return text, [], []
    new_text = _MARKER_RE.sub(lambda m: f"<!-- {m.group(1)}{_MARKER_NEW[m.group(2)]}: {m.group(3)} -->", text)
    changes = []
    for _, old, _ in found:
        if (old, _MARKER_NEW[old]) not in changes:
            changes.append((old, _MARKER_NEW[old]))
    # A block has an opening and a closing marker; a marker quoted in prose is not one.
    opened = {name for slash, _, name in found if not slash}
    blocks = sorted(opened & {name for slash, _, name in found if slash})
    notes = [f"block {name}: the content is still the old output; run --view and --embed again "
             f"to refresh it" for name in blocks]
    return new_text, changes, notes


def _markdown_files(paths):
    """The Markdown files under `paths`, in a stable order: a folder is
    searched like for specs, but a folder with a SKILL.md is skipped; a file
    given by name is always included."""
    for path in paths:
        if os.path.isdir(path):
            for dirpath, dirnames, names in os.walk(path):
                if "SKILL.md" in names:
                    dirnames[:] = []
                    continue
                dirnames[:] = sorted(d for d in dirnames
                                     if not d.startswith(".") and d not in SKIP_DIRS)
                for name in sorted(names):
                    if name.lower().endswith(".md"):
                        yield os.path.join(dirpath, name)
        elif path.lower().endswith(".md") and not (path.endswith(_rules.OLD_HOUSE_RULES_RELPATH)
                                           or path.endswith(_rules.HOUSE_RULES_RELPATH)):
            yield path


def _looks_like_spec(text):
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return isinstance(data, dict) and isinstance(data.get("elements"), list)


def _write_atomically(path, text):
    # through a symbolic link to the file it points to, so the link stays a link
    path = os.path.realpath(path)
    folder = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".migrate-", suffix=os.path.splitext(path)[1], dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        try:
            os.chmod(tmp, os.stat(path).st_mode & 0o777)
        except OSError:
            pass
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _printer(line):
    """Print a line: an ERROR line on stderr, like every other mode, the rest
    (MIGRATE, REVIEW and the diffs) on stdout."""
    print(line, file=sys.stderr if line.startswith("ERROR") else sys.stdout)


def migrate(paths, write, out=_printer):
    """Migrate the specs under `paths`; return the exit code (see the module
    docstring). Prints a diff or a `written` line per changed file and a
    summary line."""
    changed = errors = specs = 0
    # the specs are checked against the house rules as this run converts them,
    # also a 0.x file above a named spec that the paths do not hold
    house_files = list(_house_rules_files(paths))
    in_run = {os.path.abspath(source) for source, _ in house_files}
    above = {}                        # spec path -> a 0.x file above it, outside the run
    for path, _ in _spec_files(paths):
        old = _old_house_rules_above(path)
        if old and os.path.abspath(old) not in in_run:
            above[path] = old
    for source, target in house_files + [(old, _target(old)) for old in set(above.values())]:
        if target != source and os.path.exists(target):
            continue                  # the new file exists and takes precedence
        try:
            with open(source, encoding="utf-8", newline="") as f:
                _rules.use_converted(target, migrate_house_rules_text(f.read())[0])
        except (OSError, UnicodeDecodeError, ValueError):
            pass                      # reported with the house-rules file below
    for path, named in _spec_files(paths):
        try:
            with open(path, encoding="utf-8", newline="") as f:
                text = f.read()
            bom = text[:1] == "\ufeff"
            text = text[1:] if bom else text
        except (OSError, UnicodeDecodeError) as e:
            out(f"ERROR       {path}: cannot read it ({getattr(e, 'strerror', None) or e})")
            errors += 1
            continue
        is_spec = _looks_like_spec(text)
        if not is_spec:
            if named:
                what = ("not valid JSON" if is_spec is None
                        else "not a spec (a JSON object with an `elements` list)")
                out(f"ERROR       {path}: {what}")
                errors += 1
            continue
        specs += 1
        try:
            new_text, changes, notes = migrate_text(text)
            new_text, nest_changes, nest_notes = drop_nest(new_text, path)
            changes, notes = changes + nest_changes, notes + nest_notes
            if path in above:
                project = os.path.dirname(os.path.dirname(os.path.abspath(above[path])))
                notes.append(f"checked against the house rules in {above[path]} as --migrate would "
                             f"convert them; convert that file too: archimate-view.py --migrate "
                             f"{project} --write")
        except (ValueError, _Conflict) as e:
            out(f"ERROR       {path}: {e}")
            errors += 1
            continue
        if new_text == text:
            for note in notes:
                out(f"REVIEW      {path}: {note}")
            continue
        changed += 1
        for note in notes:
            out(f"REVIEW      {path}: {note}")
        summary = ", ".join(f"{old} → {new}" for old, new in changes)
        if write:
            try:
                _write_atomically(path, ("\ufeff" if bom else "") + new_text)
            except OSError as e:
                out(f"ERROR       {path}: cannot write it ({e.strerror or e})")
                errors += 1
                changed -= 1
                continue
            out(f"MIGRATE     {path}: rewrote {summary}")
        else:
            out(f"MIGRATE     {path}: would rewrite {summary}")
            for line in difflib.unified_diff(text.splitlines(), new_text.splitlines(),
                                             f"{path} (now)", f"{path} (after --migrate)",
                                             lineterm="", n=0):
                out(line)
    house = 0
    for source, target in list(_house_rules_files(paths)):    # before writing any
        house += 1
        result = _migrate_house_rules(source, target, write, out)
        if result == "error":
            errors += 1
        elif result == "changed":
            changed += 1
    markdown = 0
    for path in _markdown_files(paths):
        result = _migrate_markdown(path, write, out)
        if result == "skip":
            continue
        markdown += 1
        if result == "error":
            errors += 1
        elif result == "changed":
            changed += 1
    parts = [pluralize(specs, "spec")] + ([pluralize(house, "house-rules file")] if house else []) \
        + ([pluralize(markdown, "Markdown file")] if markdown else [])
    read = ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else parts[0]
    done = f"{changed} rewritten" if write else f"{changed} to rewrite"
    out(f"MIGRATE     read {read}; {done}, {pluralize(errors, 'error')}"
        + ("" if write or not changed else ". Write them with --write."))
    if errors:
        return 2
    return 1 if changed and not write else 0


def _migrate_house_rules(source, target, write, out):
    """Migrate one house-rules file; return "error", "changed" or "same"."""
    try:
        with open(source, encoding="utf-8", newline="") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        out(f"ERROR       {source}: cannot read it ({getattr(e, 'strerror', None) or e})")
        return "error"
    try:
        new_text, changes, notes = migrate_house_rules_text(text)
    except ValueError as e:
        out(f"ERROR       {source}: {e}")
        return "error"
    if target != source:
        if os.path.exists(target):
            out(f"REVIEW      {source}: {target} already exists and takes precedence; nothing copied. "
                f"Delete the old file once your whole team uses 1.x.")
            return "same"
        changes = [(_rules.OLD_HOUSE_RULES_RELPATH, _rules.HOUSE_RULES_RELPATH)] + changes
    elif new_text == text:
        return "same"
    for note in notes:
        out(f"REVIEW      {source}: {note}")
    summary = ", ".join(f"{old} → {new}" for old, new in changes)
    if write:
        try:
            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
            _write_atomically(target, new_text)
        except OSError as e:
            out(f"ERROR       {target}: cannot write it ({e.strerror or e})")
            return "error"
        out(f"MIGRATE     {target}: {'wrote' if target != source else 'rewrote'} {summary}"
            + (f" (the old {source} stays for users still on 0.x)" if target != source else ""))
    else:
        out(f"MIGRATE     {target}: would {'write' if target != source else 'rewrite'} {summary}")
        for line in difflib.unified_diff(text.splitlines(), new_text.splitlines(),
                                         f"{source} (now)", f"{target} (after --migrate)",
                                         lineterm="", n=0):
            out(line)
    return "changed"


def _migrate_markdown(path, write, out):
    """Migrate the embed markers of one Markdown file; return "error",
    "changed", "same" or "skip" (not UTF-8: not a document of ours)."""
    try:
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
    except UnicodeDecodeError:
        return "skip"
    except OSError as e:
        out(f"ERROR       {path}: cannot read it ({e.strerror or e})")
        return "error"
    new_text, changes, notes = migrate_markdown_text(text)
    if new_text == text:
        return "same"
    for note in notes:
        out(f"REVIEW      {path}: {note}")
    summary = ", ".join(f"{old} → {new}" for old, new in changes)
    if write:
        try:
            _write_atomically(path, new_text)
        except OSError as e:
            out(f"ERROR       {path}: cannot write it ({e.strerror or e})")
            return "error"
        out(f"MIGRATE     {path}: rewrote {summary}")
    else:
        out(f"MIGRATE     {path}: would rewrite {summary}")
        for line in difflib.unified_diff(text.splitlines(), new_text.splitlines(),
                                         f"{path} (now)", f"{path} (after --migrate)",
                                         lineterm="", n=0):
            out(line)
    return "changed"
