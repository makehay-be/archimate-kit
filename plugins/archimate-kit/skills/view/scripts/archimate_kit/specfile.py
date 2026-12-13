# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The one place where a spec is read from disk.

Every entry point (the CLI, the chain, the geometry check, the nesting check
and both exporters) reads a spec through load_spec(), so that a change to how
a spec is read happens in one place. A spec that cannot be read is an error in the invocation, a file that
is not a spec is an error in the spec: both exit with code 2 and a message,
never with a traceback.
"""
import difflib
import json
import os
import re

from .errors import SpecError, UsageError
from .messages import migrate_hint, set_source, warning
from .notation import _load_json
from .rules import MIGRATE_TABLE, use_spec_dir

LAYOUTS = ("row", "column")


def load_spec(path):
    """Read the spec at `path` (UTF-8 JSON) and return it.

    Raises UsageError if the file cannot be read, and SpecError if it is not
    JSON or not a JSON object with a non-empty list `elements`."""
    set_source(path)              # an ERROR line names this spec
    try:
        # utf-8-sig: a byte order mark (some Windows editors write one) is fine
        with open(path, encoding="utf-8-sig") as f:
            spec = json.load(f)
    except OSError as e:
        raise UsageError(f"cannot read the spec {path!r}: {e.strerror or e}")
    except ValueError as e:                   # also a file that is not UTF-8
        raise SpecError(f"not valid JSON ({e}).")
    problem = _shape_problem(spec)
    if problem:
        raise SpecError(problem)
    use_spec_dir(path)                 # the house rules next to this spec
    migrate_hint(path, old_names_in(spec))
    check_layout(spec, path)
    problems = type_problems(spec)
    if problems:
        raise SpecError(problems)
    strip_annotations(spec)
    if os.path.realpath(path) not in _warned:          # once per file per process
        _warned.add(os.path.realpath(path))
        for line in unknown_keys(spec):
            warning(f"{path}: {line}")
    return spec


_warned = set()


# The keys the generator knows, per kind of object, from the JSON Schema that
# ships with the package (data/spec.schema.json). A key that starts with `_`
# is a free note, unless it is a near miss of a known one (`_intros`).
SCHEMA = _load_json("spec.schema.json")
KNOWN_KEYS = {
    "the spec": set(SCHEMA["properties"]),
    "element": set(SCHEMA["$defs"]["element"]["properties"]),
    "relationship": set(SCHEMA["$defs"]["relation"]["properties"]),
}
# What the generator adds to a relationship itself: validate() sets `_nest`,
# `_conformance` and `_implicit`, autolayout() sets `_autoroute`. Read from a
# file, they would change the drawing (a `_nest` hides the line, an
# `_autoroute` route is spread like an automatic one) or pass for the
# generator's own verdict, so load_spec() drops them. `nest` is the key that
# asserts a nesting.
INTERNAL_KEYS = ("_nest", "_implicit", "_conformance", "_autoroute")


def strip_annotations(spec):
    """Drop the generator's own annotations from the relationships of a spec
    read from a file."""
    for r in spec.get("relations") or []:
        for key in INTERNAL_KEYS:
            r.pop(key, None)


def unknown_keys(spec):
    """One line per unknown key and kind of object, in the order found: the
    first object that has it, how many more do, and the nearest known key if
    there is one. A typo such as `fotter` would otherwise be dropped silently."""
    found = {}                      # (kind, key) -> [first object, count]

    def check(obj, kind, name):
        for key in obj:
            known = KNOWN_KEYS[kind]
            if key in known:
                continue
            if key.startswith("_"):
                near = difflib.get_close_matches(key, [k for k in known if k.startswith("_")], 1, 0.8)
                if not near:
                    continue        # a free note
            entry = found.setdefault((kind, key), [name, 0])
            entry[1] += 1

    check(spec, "the spec", None)
    stack = list(spec.get("elements") or [])
    while stack:
        el = stack.pop(0)
        if isinstance(el, dict):
            check(el, "element", el.get("id"))
            stack.extend(el.get("children") or [])
    for r in spec.get("relations") or []:
        if isinstance(r, dict):
            check(r, "relationship", f"{r.get('from')} → {r.get('to')}")
    lines = []
    for (kind, key), (name, count) in found.items():
        where = ("in the spec" if kind == "the spec"
                 else f"on {kind} {name!r}" if name is not None else f"on an {kind} without an id")
        more = f" (and {count - 1} more)" if count > 1 else ""
        line = f"unknown key {json.dumps(key, ensure_ascii=False)} {where}{more}."
        near = difflib.get_close_matches(key, sorted(KNOWN_KEYS[kind]), 1, 0.7)
        lines.append(line + (f" Did you mean {json.dumps(near[0])}?" if near else ""))
    return lines


# The 0.x names a spec may still carry, from data/migrate-0x.json: per key
# where it lived (at the top of the spec or on a relationship), and the
# layout values. load_spec() does not read them; it names them in one
# WARNING with the --migrate hint. A `_nest` written by hand is a 0.x habit
# too: 1.0 drops it like the generator's other annotations.
_OLD_KEYS = {where: {r["old"] for r in MIGRATE_TABLE["renames"]
                     if r["kind"] == "spec-key" and r["on"] == where}
             for where in ("spec", "relationship")}
_OLD_KEYS["relationship"].add("_nest")
_OLD_LAYOUTS = {r["old"] for r in MIGRATE_TABLE["renames"] if r["kind"] == "spec-value"}


def old_names_in(spec):
    """The 0.x names in `spec`, each once, in the order found: keys at the
    top, layout values, then keys on the relationships."""
    found = []

    def add(name):
        if name not in found:
            found.append(name)

    for key in spec:
        if key in _OLD_KEYS["spec"]:
            add(key)
    stack = [spec] + list(spec.get("elements") or [])
    while stack:
        obj = stack.pop(0)
        if isinstance(obj, dict):
            if isinstance(obj.get("layout"), str) and obj["layout"] in _OLD_LAYOUTS:
                add(obj["layout"])
            if obj is not spec:
                stack.extend(obj.get("children") or [])
    for r in spec.get("relations") or []:
        if isinstance(r, dict):
            for key in r:
                if key in _OLD_KEYS["relationship"]:
                    add(key)
    return found


def check_layout(spec, path=None):
    """A SpecError for a layout value other than "row" or "column", at the
    top of the spec or on an element. `--migrate` turns a 0.x value into its
    new one and any other value into "column", which is how 0.x drew it."""
    def check(obj, what):
        value = obj.get("layout")
        if value is None or value in LAYOUTS:
            return
        hint = (' `archimate-view.py --migrate` converts it (a 0.x value to its 1.0 name, any other '
                'value to "column", as 0.x drew it).' if isinstance(value, str) else "")
        raise SpecError(f'the layout of {what} must be "row" or "column", not '
                        f'{json.dumps(value, ensure_ascii=False)}.{hint}', source=path)

    check(spec, "the spec")
    stack = list(spec.get("elements") or [])
    while stack:
        el = stack.pop()
        if isinstance(el, dict):
            check(el, f"element {el.get('id')!r}")
            stack.extend(el.get("children") or [])


def is_spec_path(path):
    """Whether `path` names a spec: it ends in `.json`, in any case."""
    return path.lower().endswith(".json")


def write_output(path, text, newline="\n"):
    """Write `text` to `path`; a path that cannot be written (a folder that
    does not exist, no permission) is a UsageError (exit 2), not a traceback.
    By default every line ends in LF, on Windows too, so a generated file is
    the same on every platform; `newline=""` writes the line endings in `text`
    as they are."""
    try:
        with open(path, "w", encoding="utf-8", newline=newline) as f:
            f.write(text)
    except OSError as e:
        raise UsageError(f"cannot write it ({e.strerror or e})", source=path)


# ---- writing a spec back -------------------------------------------------------
# `--view`, `--nest` and `--pin-layout` write a spec back. They keep the style
# the file was written in: one line, indented (with its own indent unit), or
# compact, with one element or relationship per line (procedure §5). A spec
# that was written compactly stays compact, so its next edit stays cheap.
_ONE_OBJECT = re.compile(r'^\s*\{.*"(id|from)"\s*:.*\}[\s,\]}]*$')


def _depths(lines):
    """The bracket depth at the start of each line, outside JSON strings."""
    depths, depth, in_string, escaped = [], 0, False, False
    for line in lines:
        depths.append(depth)
        for ch in line:
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
            elif ch == '"':
                in_string = True
            elif ch in "{[":
                depth += 1
            elif ch in "}]":
                depth -= 1
    return depths


def spec_style(path):
    """`(kind, unit, newline)` of the spec file at `path`. kind is "line"
    (the whole spec on one line), "compact" (most elements and relationships
    on one line each) or "indent"; unit is the indentation of the first
    indented line at the shallowest depth (a top-level key, as a rule);
    newline is
    "\r\n" when the file uses it. Without a readable file: indented by two
    spaces."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            text = f.read()
    except (OSError, TypeError, ValueError):
        return "indent", "  ", "\n"
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.strip().splitlines()
    if len(lines) <= 1:
        return "line", "", newline
    indents = [(m.group(0), depth) for m, depth in
               ((re.match(r"[ \t]+", line), depth) for line, depth in zip(lines, _depths(lines)))
               if m]
    shallowest = min((depth for _, depth in indents), default=None)
    unit = next((i for i, depth in indents if depth == shallowest), "  ")
    # a line holding a whole element or relationship, against every line that
    # opens one: compact when most of them are on one line
    one = sum(1 for line in lines if _ONE_OBJECT.match(line))
    opened = sum(1 for line in lines if re.search(r'"(id|from)"\s*:', line))
    return ("compact" if one * 2 > opened else "indent"), unit, newline


def _holds_object(value):
    """Whether a dict or list holds a JSON object somewhere below it."""
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return any(isinstance(v, dict) or _holds_object(v) for v in items)


def _compact(value, unit, depth):
    if not _holds_object(value):
        return json.dumps(value, ensure_ascii=False)
    pad, inner = unit * depth, unit * (depth + 1)
    if isinstance(value, dict):
        parts = [f"{inner}{json.dumps(k, ensure_ascii=False)}: {_compact(v, unit, depth + 1)}"
                 for k, v in value.items()]
        return "{\n" + ",\n".join(parts) + "\n" + pad + "}"
    parts = [inner + _compact(v, unit, depth + 1) for v in value]
    return "[\n" + ",\n".join(parts) + "\n" + pad + "]"


def dump_spec(spec, style=("indent", "  ", "\n")):
    """The spec as JSON text in `style` (see spec_style()), without a final
    newline."""
    kind, unit, newline = style
    if kind == "line":
        text = json.dumps(spec, ensure_ascii=False)
    elif kind == "compact":
        text = _compact(spec, unit, 0)
    else:
        text = json.dumps(spec, ensure_ascii=False, indent=unit)
    return text.replace("\n", newline)


# ---- field types --------------------------------------------------------------
# The types come from the JSON Schema (data/spec.schema.json), so the schema
# and the check cannot drift apart. Left out: `label` on an element, `_intro`
# and `_key_points` (validate() checks them, with its own message), `layout`
# (check_layout() checks it), and the free notes that
# start with `_`.
_SKIP = {"the spec": {"elements", "relations", "layout"},
         "element": {"children", "label", "layout"},
         "relationship": set()}


def _resolve(schema):
    ref = schema.get("$ref", "")
    return SCHEMA["$defs"][ref.rsplit("/", 1)[-1]] if ref else schema


def _fits(value, schema):
    schema = _resolve(schema)
    if "oneOf" in schema:
        return any(_fits(value, s) for s in schema["oneOf"])
    kind = schema.get("type")
    if kind == "string":
        return isinstance(value, str)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "array":
        return (isinstance(value, list)
                and schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value))
                and all(_fits(v, schema.get("items", {})) for v in value))
    return True


def _describe(schema):
    schema = _resolve(schema)
    if "oneOf" in schema:
        return " or ".join(_describe(s) for s in schema["oneOf"])
    kind = schema.get("type")
    if kind == "array" and schema.get("minItems") == schema.get("maxItems") == 2:
        return "a list of two numbers"
    if kind == "array":
        item = _describe(schema.get("items", {}))
        plural = item.replace("a list of", "lists of").replace("a string", "strings")
        return f"a list of {plural}"
    return {"string": "a string", "number": "a number", "boolean": "true or false"}.get(kind, kind)


def type_problems(spec):
    """One message per field whose value has the wrong type (`"width": "800"`,
    a `size` of one number, a number as a relationship label), and per
    `route` of one point, in the order found. The generator would otherwise
    stop with a traceback halfway through drawing."""
    problems = []

    def check(obj, kind, where, schema):
        for key, value in obj.items():
            if key.startswith("_") or key in _SKIP[kind] or key not in schema["properties"]:
                continue
            sub = schema["properties"][key]
            if not _fits(value, sub):
                problems.append(f"`{key}` {where} must be {_describe(sub)}, not "
                                f"{json.dumps(value, ensure_ascii=False)[:40]}.")

    check(spec, "the spec", "in the spec", SCHEMA)
    stack = list(spec["elements"])
    while stack:
        el = stack.pop(0)
        name = el.get("id") if isinstance(el.get("id"), str) else None
        check(el, "element", f"of element {name!r}" if name else "of an element",
              SCHEMA["$defs"]["element"])
        stack.extend(el.get("children", []))
    for r in spec.get("relations", []):
        where = f"of relationship {r.get('from')!r} → {r.get('to')!r}"
        check(r, "relationship", where, SCHEMA["$defs"]["relation"])
        if isinstance(r.get("route"), list) and len(r["route"]) == 1:
            problems.append(f"`route` {where} has one point; a route needs at least two: the "
                            f"first snaps to the edge of {r.get('from')!r}, the last to the edge "
                            f"of {r.get('to')!r}.")
    return problems


def _shape_problem(spec):
    """What is wrong with the outline of `spec` (objects and lists where the
    generator expects them), or None. validate() checks the content; this
    makes sure it never meets a string where it walks a list."""
    if not isinstance(spec, dict) or not isinstance(spec.get("elements"), list) \
            or not spec["elements"]:
        return "a spec must be a JSON object with a non-empty `elements` list."
    stack = list(spec["elements"])
    while stack:
        el = stack.pop()
        if not isinstance(el, dict):
            return f"an element must be a JSON object, not {json.dumps(el, ensure_ascii=False)[:40]}."
        children = el.get("children", [])
        if not isinstance(children, list):
            return f"`children` of element {el.get('id')!r} is not a list."
        stack.extend(children)
    relations = spec.get("relations", [])
    if not isinstance(relations, list) or not all(isinstance(r, dict) for r in relations):
        return "`relations` must be a list of JSON objects."
    return None
