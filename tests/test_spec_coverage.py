#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_spec_coverage.py — every public name in the code appears in a spec.

Why this exists: openspec/specs/ describes the current behavior, and nobody
checked that it is complete. A flag, an exit code or a report label could
land in the code without a requirement, and the specs would still read as
the whole truth. This test enumerates the public interface *from the code*
(never from a hand-kept list) and fails when an item does not appear in
the specs:

- every mode and option of `archimate-view.py` (MODES and OPTIONS in cli.py),
  `-h` and `--`, and every 0.x name that `--migrate` converts in a file
  (the rows of data/migrate-0x.json, without the script and flag rows);
- per mode, every exit code: the returns of its branch in cli.main, followed
  through literals, `if/else`, `or`, tuples, local names (in that branch
  only), `max`/`min` and calls into the package (by import, in the same
  module, or through the façade), plus every `sys.exit`/`SystemExit` in the
  functions the branch can reach; the `--doctor` fast path of the entry
  point; the `exit N` lines of doctor.sh; and the exit code run_entry_point
  gives every call on an error;
- the diagnostic prefixes and report labels (the CATEGORIES of the geometry
  check, the rows of the chain, capitals that lead a string, the padded
  labels of the nesting check and --doctor), the lead of every line passed
  to `print`/`.append`/`.write` (a status word in capitals, or a phrase of up
  to four words before `: ` or ` (`), the lead of a question appended to a
  message (` Did you mean …?`), and the fixed pieces of the RESULT line;
- the kinds and keys of the metrics log (also a `**dict` with literal keys),
  and the environment variables the code reads (`os.getenv`, `os.environ`
  and a copy of it, by `.get`, `.pop`, `[…]` or `in`; a literal or a module
  constant);
- the spec keys the schema accepts, the keys the generator drops from its
  input, and the keys and values of the notation-rules block (the policy
  keys from DEFAULT_POLICY);
- the files and markers the tool writes (embed markers, names joined to
  the temp dir, tempfile prefixes and suffixes).

What a walker cannot reduce (an exit code from an unknown call, a computed
environment variable, a `**` of non-literal keys) becomes an item with `?`
that fails, so a new pattern cannot slip through as silence.

Not enumerated, on purpose:
- the script and flag rows of data/migrate-0x.json: since 1.0 no script
  answers to an old name and an old flag is an unknown flag; `--migrate` only
  rewrites them in the free text of a provenance note, and the upgrade notes
  in CHANGELOG.md list them;
- a `sys.exit` in a function reached only through a name looked up at run
  time (`lookup("…")`, `getattr`);
- the wording of messages past their lead: an error text, a remedy, a
  sentence in the middle of a report line (a one-off audit by hand covered
  them);
- files the user names (the target paths).
- three narrow code shapes the walker does not follow (found in a review):
  `dict(os.environ).get(...)` without a name in between, a metrics key set
  with `record.setdefault(...)`, and a temp file name built with `+`; a policy key
  the validator accepts without a default in DEFAULT_POLICY;
- a label renamed to a word that another backtick quote in a plugin capability
  happens to contain (labels are matched across the plugin capabilities, not per
  requirement, unlike exit codes and RESULT phrases).

"The specs" are openspec/specs/*/spec.md with the delta specs of every open
change applied (ADDED, MODIFIED and REMOVED by requirement title), without
the capabilities that describe other code (agent-measurement, repo-guards). An
identifier counts as mentioned when it stands in a backtick quote as a whole
token; a metrics name only in a requirement about the metrics log, a key of
the notation-rules block only in one about the house rules; an exit code
only in a requirement about its mode (title, one sentence, or one scenario);
a phrase of the RESULT line as whole words. ALLOWED lists the few items that
need no mention, each with its reason.

The self-tests mutate in memory: a spec without one mention, and code with a
new flag, exit code, log key, label, variable or file, must each fail.

    python3 tests/test_spec_coverage.py

Exit 0 = every enumerated item is in a spec.
"""
import ast
import glob
import json
import os
import re
import sys

from paths import REPO, SCRIPTS  # noqa: E402

KIT = os.path.join(SCRIPTS, "archimate_kit")
SPECS = os.path.join(REPO, "openspec", "specs")
CHANGES = os.path.join(REPO, "openspec", "changes")

# Items that need no mention in a spec, each with its reason.
ALLOWED = {
    ("spec key", "$schema"): "a pointer for editors to data/spec.schema.json; the generator "
                             "neither reads nor checks it",
    ("metrics key", "** in checks/geometry.py"): "log_check_metrics spreads one count per "
                             "category; those keys are the first column of CATEGORIES, "
                             "enumerated as metrics keys of their own",
}


# ---- the specs ------------------------------------------------------------------
_REQ = re.compile(r"^### Requirement: (.+)$", re.M)


def _blocks(text):
    """`{title: block}` for the requirement blocks of one spec or delta section."""
    heads = list(_REQ.finditer(text))
    out = {}
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        tail = re.search(r"^## ", text[m.end():end], re.M)
        out[m.group(1).strip()] = text[m.start():m.end() + tail.start() if tail else end]
    return out


def _sections(delta):
    """`{"ADDED": text, "MODIFIED": text, …}` for one delta spec."""
    parts = re.split(r"^## (ADDED|MODIFIED|REMOVED|RENAMED) Requirements\s*$", delta, flags=re.M)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}


def _read_specs():
    """`({capability: text}, [(capability, delta text)])` from disk: the main
    specs, and the delta specs of every open change in name order."""
    main, deltas = {}, []
    for path in sorted(glob.glob(os.path.join(SPECS, "*", "spec.md"))):
        with open(path, encoding="utf-8") as f:
            main[os.path.basename(os.path.dirname(path))] = f.read()
    for path in sorted(glob.glob(os.path.join(CHANGES, "*", "specs", "*", "spec.md"))):
        if os.sep + "archive" + os.sep in path:
            continue
        with open(path, encoding="utf-8") as f:
            deltas.append((os.path.basename(os.path.dirname(path)), f.read()))
    return main, deltas


def effective_specs(main=None, deltas=None):
    """`{capability: {title: block}}`: the main specs with the deltas applied
    (REMOVED, then MODIFIED and ADDED, by requirement title)."""
    if main is None:
        main, deltas = _read_specs()
    caps = {cap: _blocks(text) for cap, text in main.items()}
    for cap, text in deltas or []:
        sections = _sections(text)
        blocks = caps.setdefault(cap, {})
        for title in _blocks(sections.get("REMOVED", "")):
            blocks.pop(title, None)
        for kind in ("MODIFIED", "ADDED"):
            blocks.update(_blocks(sections.get(kind, "")))
    return caps


def all_blocks(caps):
    return [block for blocks in caps.values() for block in blocks.values()]


_EDGE = r"A-Za-z0-9_\-"


def quoted(token, text):
    """Whether `token` stands as a whole token inside a backtick quote."""
    pattern = re.compile(r"(?<![" + _EDGE + r"])" + re.escape(token) + r"(?![" + _EDGE + r"])")
    return any(pattern.search(q) for q in re.findall(r"`([^`\n]+)`", text))


def _norm(s):
    return re.sub(r"\s+", " ", s).strip()


# ---- the code -----------------------------------------------------------------
def read_sources():
    """`{relative path: source}` for every Python file of the package, the
    entry point and doctor.sh."""
    out = {}
    for path in sorted(glob.glob(os.path.join(KIT, "**", "*.py"), recursive=True)):
        with open(path, encoding="utf-8") as f:
            out[os.path.relpath(path, KIT)] = f.read()
    for name in ("archimate-view.py", "doctor.sh"):
        with open(os.path.join(SCRIPTS, name), encoding="utf-8") as f:
            out[name] = f.read()
    return out


def read_data(name):
    with open(os.path.join(KIT, "data", name), encoding="utf-8") as f:
        return json.load(f)


def _assigned(tree, name):
    """The value of the module-level assignment `name = …`."""
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return node.value
    raise KeyError(name)


def _function(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise KeyError(name)


def flags(src):
    """The mode flags and the options, read from MODES and OPTIONS in cli.py."""
    tree = ast.parse(src["cli.py"])
    modes = [row[0] for row in ast.literal_eval(_assigned(tree, "MODES"))]
    options = [row[0] for row in ast.literal_eval(_assigned(tree, "OPTIONS"))]
    return modes, options


def old_names(table):
    """Every 0.x name in data/migrate-0x.json, per kind."""
    return [(row["kind"], row["old"]) for row in table["renames"]]


# -- exit codes
UNKNOWN = "?"          # an exit code, kind or key the walker cannot reduce: it fails


def _py(src):
    return {path: text for path, text in src.items() if path.endswith(".py")}


def _top(tree, name):
    """The module-level function `name` of a module, or None."""
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


def _own(node):
    """The nodes of a function or branch, without those of nested functions."""
    todo = list(ast.iter_child_nodes(node))
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            todo.extend(ast.iter_child_nodes(n))


def _imports(path, nodes, src):
    """`{local name: (module path, function or None)}` for the
    `from … import …` statements among `nodes` of the module at `path`."""
    out = {}
    for node in nodes:
        if not isinstance(node, ast.ImportFrom):
            continue
        mod = (node.module or "").split(".") if node.module else []
        if node.level:
            base = os.path.dirname(path).split("/") if os.path.dirname(path) else []
            base = base[:len(base) - node.level + 1]
        elif mod and mod[0] == "archimate_kit":
            base, mod = [], mod[1:]
        else:
            continue
        for alias in node.names:
            name = alias.asname or alias.name
            if "/".join(base + mod + [alias.name]) + ".py" in src:
                out[name] = ("/".join(base + mod + [alias.name]) + ".py", None)
                continue
            for module in ("/".join(base + mod) + ".py", "/".join(base + mod + ["__init__"]) + ".py"):
                if module in src:
                    out[name] = (module, alias.name)
                    break
    return out


def _is_exit(node):
    """`sys.exit(…)`, or `raise SystemExit(…)` (the Call inside it)."""
    f = node.func if isinstance(node, ast.Call) else None
    return (isinstance(f, ast.Attribute) and f.attr == "exit" and getattr(f.value, "id", None) == "sys") \
        or (isinstance(f, ast.Name) and f.id == "SystemExit")


class _Exits:
    """Follows an exit code through the code: literals, `a if c else b`,
    `a or b`, the first element of a tuple, `max`/`min`, a name (its
    assignments in the same branch or function), and a call into a function
    of the package (by import, in the same module, or through the façade).
    What it cannot reduce becomes UNKNOWN."""

    def __init__(self, src):
        self.src = _py(src)
        self.trees = {path: ast.parse(text) for path, text in self.src.items()}
        self.scope = {path: _imports(path, tree.body, self.src) for path, tree in self.trees.items()}

    def _def(self, path, name):
        node = _top(self.trees[path], name)
        if node:
            return path, node
        # the façade (`A.name`) hands out the one module-level function of that name
        hits = [(p, _top(t, name)) for p, t in self.trees.items() if _top(t, name)]
        return hits[0] if len(hits) == 1 else None

    def callee(self, call, path, scope):
        f = call.func
        if isinstance(f, ast.Name):
            if f.id in scope and scope[f.id][1]:
                return self._def(*scope[f.id])
            node = _top(self.trees[path], f.id)
            return (path, node) if node else None
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) \
                and f.value.id in scope and scope[f.value.id][1] is None:
            return self._def(scope[f.value.id][0], f.attr)
        return None

    def _scope_in(self, path, func):
        scope = dict(self.scope[path])
        scope.update(_imports(path, _own(func), self.src))
        return scope

    def codes(self, expr, path, where, scope, depth=0):
        def again(e):
            return self.codes(e, path, where, scope, depth + 1)
        if depth > 10 or expr is None:
            return {UNKNOWN}
        if isinstance(expr, ast.Constant):
            ok = isinstance(expr.value, int) and not isinstance(expr.value, bool)
            return {expr.value} if ok else {UNKNOWN}
        if isinstance(expr, ast.IfExp):
            return again(expr.body) | again(expr.orelse)
        if isinstance(expr, ast.BoolOp):
            return set().union(*(again(v) for v in expr.values))
        if isinstance(expr, ast.Tuple) and expr.elts:
            return again(expr.elts[0])
        if isinstance(expr, ast.Name):
            found, hit = set(), False
            for node in _own(where):
                if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                    for t in node.targets if isinstance(node, ast.Assign) else [node.target]:
                        first = t.elts[0] if isinstance(t, ast.Tuple) and t.elts else t
                        if isinstance(first, ast.Name) and first.id == expr.id:
                            hit = True
                            found |= again(node.value)
            return found if hit else {UNKNOWN}
        if isinstance(expr, ast.Call):
            if isinstance(expr.func, ast.Name) and expr.func.id in ("max", "min"):
                return set().union(*(again(a) for a in expr.args))
            target = self.callee(expr, path, scope)
            if target is None:
                return {UNKNOWN}
            p, func = target
            returns = [n for n in _own(func) if isinstance(n, ast.Return)]
            fscope = self._scope_in(p, func)
            return set().union(*(self.codes(r.value, p, func, fscope, depth + 1)
                                 for r in returns)) if returns else {UNKNOWN}
        return {UNKNOWN}

    def exits(self, nodes, path, scope):
        """The codes of every `sys.exit` and `SystemExit` in `nodes` and in
        the functions they call, transitively."""
        found, seen = set(), set()
        todo = [(path, node, scope) for node in nodes]
        while todo:
            p, where, sc = todo.pop()
            for n in [where] + list(_own(where)):
                if not isinstance(n, ast.Call):
                    continue
                if _is_exit(n):
                    found |= self.codes(n.args[0], p, where, sc) if n.args else {0}
                target = self.callee(n, p, sc)
                if target and id(target[1]) not in seen:
                    seen.add(id(target[1]))
                    todo.append((target[0], target[1], self._scope_in(*target)))
        return found


def _mode(test):
    """The mode an `if` tests: its first `--` string."""
    for n in ast.walk(test):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith("--"):
            return n.value
    return None


def exit_codes(src):
    """`{mode: {codes}}` per mode of cli.main (None = rendering): the
    returns of its branch and every `sys.exit` it can reach; the branches of
    the entry point that skip cli.main (the `--doctor` fast path); `doctor.sh`
    with its own `exit N` lines; and `"every call"`, the codes run_entry_point
    turns an error into."""
    R = _Exits(src)
    main = _top(R.trees["cli.py"], "main")
    result = {}
    rest = []
    for stmt in main.body:
        mode = _mode(stmt.test) if isinstance(stmt, ast.If) else None
        if mode is None:
            rest.append(stmt)
            continue
        scope = R._scope_in("cli.py", stmt)
        codes = set()
        for node in _own(stmt):
            if isinstance(node, ast.Return):
                codes |= R.codes(node.value, "cli.py", stmt, scope)
        result.setdefault(mode, set()).update(codes | R.exits([stmt], "cli.py", scope))
    branch = ast.Module(body=rest, type_ignores=[])
    scope = R.scope["cli.py"]
    result[None] = R.exits(rest, "cli.py", scope)
    for node in _own(branch):
        if isinstance(node, ast.Return):
            result[None] |= R.codes(node.value, "cli.py", branch, scope)

    entry = R.trees["archimate-view.py"]
    for stmt in entry.body:
        mode = _mode(stmt.test) if isinstance(stmt, ast.If) else None
        if mode is None:
            continue
        # a module loaded by path: `x = …module_from_spec(…)` with one `.py` name in the branch
        files = [p for p in R.src if os.path.basename(p) in
                 {n.value for n in ast.walk(stmt) if isinstance(n, ast.Constant)
                  and isinstance(n.value, str) and n.value.endswith(".py")}]
        scope = {}
        for node in ast.walk(stmt):
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and \
                    getattr(node.value.func, "attr", None) == "module_from_spec" and len(files) == 1:
                scope.update({t.id: (files[0], None) for t in node.targets if isinstance(t, ast.Name)})
        result.setdefault(mode, set()).update(R.exits([stmt], "archimate-view.py", scope))

    if "doctor.sh" in src:
        result["doctor.sh"] = {int(c) for c in re.findall(r"^\s*exit (\S+)", src["doctor.sh"], re.M)
                               if c.isdigit()} | {UNKNOWN for c in re.findall(
                                   r"^\s*exit (\S+)", src["doctor.sh"], re.M) if not c.isdigit()}

    run = _top(R.trees["messages.py"], "run_entry_point")
    params = {a.arg for a in run.args.args}
    result["every call"] = set()
    for node in _own(run):
        if isinstance(node, ast.Return) and not (
                isinstance(node.value, ast.Call) and getattr(node.value.func, "id", None) in params):
            result["every call"] |= R.codes(node.value, "messages.py", run, {})
    return result


# A code after a separator that is followed by a lowercase word is a quantity
# ("exit 0 and 1 heading line"), unless the word is a separator or one of a few
# words that may close a list ("exit 0, 1, 1, 1 and 2 respectively",
# "exit code 0, 1 or 2 for the same environment").
_AFTER_LIST = r"(?:and|or|respectively|for|when|if|otherwise)\b"
_EXIT = re.compile(r"\b[Ee]xits?(?: with)?(?: ?codes?)?(?: is| of)?:? ?"
                   r"([0-9](?![0-9])(?:(?:,? and |,? or |, |/)[0-9](?![0-9])"
                   r"(?! (?!" + _AFTER_LIST + r")[a-z]))*)")


def stated_codes(block):
    """The exit codes a requirement block states (`exit 1`, `exit code 2`,
    `exit codes 0, 1, and 2`, `exit 0/1`; also `exitcode 2` without the space).
    A code is one digit: `0, 18 elements` states 0 only. A digit after a
    separator that a noun follows is a quantity, not a code
    (`exit 0 and 1 heading line` states 0 only)."""
    return {int(d) for m in _EXIT.finditer(block) for d in re.findall(r"[0-9]", m.group(1))}


# -- labels
_LABEL_CALLS = re.compile(r"\b(?:_row|_summary_row|_category|_detail|detail_line)\(\s*\"([^\"]+)\"")
# a lowercase label written out with its padding: `"OPEN         …"` and
# `"  ok "` of the nesting check, `"ok    python3 …"` of --doctor
_PADDED = re.compile(r"\bf?\"(?:\\n)?([a-z]+)( {2,})")
_PADDED_WIDTHS = {6, 13}           # --doctor; a detail of the nesting check
# a string (or the first piece of an f-string, or a line in it) that starts
# with a label: capitals up to two spaces, a colon, ` —` or the end
# (`"ERROR"`, `f"MIGRATE     {path}: …"`, `"RESULT: fully usable"`,
# `"NONE — …"`), or a capitalized word with a colon (`Diagram:`, `Usage:`)
_LEAD = re.compile(r"^([A-Z]{3,}(?: [A-Z]+)*)(?= {2,}|: | —|$)|^([A-Z][a-z]+:)(?= )", re.M)


def _strings(text):
    """Every string constant of a module except the docstrings, including
    the literal pieces of f-strings."""
    tree = ast.parse(text)
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
            and ast.get_docstring(n, clean=False) is not None}
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


# The lead of a line the tool prints: the leftmost string of a `print()`,
# `.append()` or `.write()` argument (through `+`, `.ljust()` and f-strings).
# A status word in capitals (`OK `, `NOTICE `), or a phrase of up to four
# words before `: ` or ` (` (`spec is valid: …`, `Relationships (63): …`).
_STATUS = re.compile(r"^([A-Z]{2,}(?: [A-Z]{2,})*)(?= |$)")
_PHRASE = re.compile(r"^([A-Za-z][a-z]+(?: [A-Za-z]+){0,3})(?=: | \(|:$| \($)")
# A question appended to a message: an f-string from a capital phrase to `?`
# (` Did you mean {name}?`).
_QUESTION = re.compile(r"^ ?([A-Z][a-z]+(?: [a-z]+){1,3}) $")


def _leftmost(node):
    while True:
        if isinstance(node, ast.BinOp):
            node = node.left
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in ("ljust", "rjust", "format"):
            node = node.func.value
        else:
            break
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr) and node.values and isinstance(node.values[0], ast.Constant):
        return node.values[0].value
    return None


def printed_leads(src):
    found = set()
    for path, text in _py(src).items():
        if path == "__init__.py":
            continue
        for n in ast.walk(ast.parse(text)):
            if isinstance(n, ast.JoinedStr) and len(n.values) >= 3 \
                    and isinstance(n.values[0], ast.Constant) and isinstance(n.values[-1], ast.Constant) \
                    and n.values[-1].value.startswith("?"):
                m = _QUESTION.match(n.values[0].value)
                if m:
                    found.add(m.group(1))
            if not (isinstance(n, ast.Call) and n.args and (
                    getattr(n.func, "id", None) == "print"
                    or getattr(n.func, "attr", None) in ("append", "write"))):
                continue
            lead = _leftmost(n.args[0])
            if lead is None:
                continue
            for pattern in (_STATUS, _PHRASE):
                m = pattern.match(lead.lstrip("\n"))
                if m:
                    found.add(m.group(1))
    return found


def labels(src):
    """The report labels and diagnostic prefixes in the code. `__init__.py`
    holds the table of public names, not output, so it is left out."""
    found = set()
    for path, text in _py(src).items():
        if path == "__init__.py":
            continue
        found.update(_LABEL_CALLS.findall(text))
        for label, pad in _PADDED.findall(text):
            if len(label) + len(pad) in _PADDED_WIDTHS:
                found.add(label)
        for string in _strings(text):
            for caps, word in _LEAD.findall(string.lstrip("\n")):
                found.add(caps or word)
    for row in _assigned(ast.parse(src["checks/geometry.py"]), "CATEGORIES").elts:
        found.add(row.elts[1].value)
    return found | printed_leads(src)


def result_phrases(src):
    """The fixed pieces of the RESULT lines: every string piece assigned to
    `outcome` in run_chain (the chain), without the joins between them, and
    the verdict of every `RESULT:` line of --doctor."""
    func = _function(ast.parse(src["chain.py"]), "run_chain")
    pieces = []
    for node in ast.walk(func):
        targets = node.targets if isinstance(node, ast.Assign) else \
            [node.target] if isinstance(node, ast.AugAssign) else []
        if not any(isinstance(t, ast.Name) and t.id == "outcome" for t in targets):
            continue
        for part in ast.walk(node.value):
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                pieces.append(part.value)
    for string in _strings(src["environment.py"]):
        pieces += re.findall(r"RESULT: (.+?)\s+\(exit", string)
    out = []
    for piece in pieces:
        piece = piece.strip(" —:.")
        if len(re.findall(r"[A-Za-z]+", piece)) >= 2:
            out.append(piece)
    return out


# -- metrics log
def _dict_keys(name, func):
    """The keys a local dict gets in `func`: `name = {…}` or `dict(k=…)`,
    `name["k"] = …`, `name.update(k=…)`; None when one is not a literal."""
    keys, hit = set(), False
    for n in _own(func):
        if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == name for t in n.targets):
            hit = True
            v = n.value
            if isinstance(v, ast.Dict) and all(isinstance(k, ast.Constant) for k in v.keys):
                keys |= {k.value for k in v.keys}
            elif isinstance(v, ast.Call) and getattr(v.func, "id", None) == "dict" and not v.args \
                    and all(k.arg for k in v.keywords):
                keys |= {k.arg for k in v.keywords}
            else:
                return None
        if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store) \
                and getattr(n.value, "id", None) == name:
            if not isinstance(n.slice, ast.Constant):
                return None
            keys.add(n.slice.value)
        if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "update" \
                and getattr(n.func.value, "id", None) == name:
            if n.args or not all(k.arg for k in n.keywords):
                return None
            keys |= {k.arg for k in n.keywords}
    return keys if hit else None


def metrics(src):
    """`(kinds, keys)` of the metrics log: the first argument and the keyword
    names of every `log_metrics(…)` call (a `**name` through the literal keys
    of that local dict), the fixed keys of a line, and the category keys
    that log_check_metrics spreads into its line. A kind or `**` it cannot
    read becomes `? in <file>`."""
    kinds, keys = set(), set()
    for path, text in _py(src).items():
        tree = ast.parse(text)
        for func in [tree] + [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
            for node in _own(func):
                if not (isinstance(node, ast.Call) and getattr(
                        node.func, "attr", getattr(node.func, "id", None)) == "log_metrics"):
                    continue
                if node.args and isinstance(node.args[0], ast.Constant):
                    kinds.add(node.args[0].value)
                else:
                    kinds.add(f"{UNKNOWN} in {path}")
                for k in node.keywords:
                    if k.arg:
                        keys.add(k.arg)
                        continue
                    spread = _dict_keys(k.value.id, func) if isinstance(k.value, ast.Name) else \
                        {x.value for x in k.value.keys} if isinstance(k.value, ast.Dict) and all(
                            isinstance(x, ast.Constant) for x in k.value.keys) else None
                    keys |= spread if spread is not None else {f"** in {path}"}
    embed = _function(ast.parse(src["embed.py"]), "log_metrics")
    for node in ast.walk(embed):
        if isinstance(node, ast.Dict):
            keys.update(k.value for k in node.keys if isinstance(k, ast.Constant))
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) \
                and getattr(node.value, "id", None) == "record":
            keys.add(node.slice.value)
    for row in _assigned(ast.parse(src["checks/geometry.py"]), "CATEGORIES").elts:
        keys.add(row.elts[0].value)
    return kinds, keys


# -- environment variables
def _module_strings(path, tree, src, trees):
    """`{NAME: "value"}` for the module-level string constants of a module,
    and those it imports by name from another module of the package."""
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            out.update({t.id: node.value.value for t in node.targets if isinstance(t, ast.Name)})
    for name, (module, attr) in _imports(path, ast.walk(tree), src).items():
        if attr and module in trees:
            for node in trees[module].body:
                if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and any(
                        getattr(t, "id", None) == attr for t in node.targets):
                    out[name] = node.value.value
    return out


def env_vars(src):
    """The environment variables the code reads or sets for a child:
    `os.getenv(x)`, `os.environ.get/pop/setdefault(x)`, `os.environ[x]`,
    `x in os.environ`, and the same on a local copy of `os.environ`. `x` is a
    literal or a module constant (also one imported from another module); any
    other `x` becomes `? in <file>`."""
    py = _py(src)
    trees = {path: ast.parse(text) for path, text in py.items()}
    found = set()
    for path, tree in trees.items():
        consts = _module_strings(path, tree, py, trees)
        copies = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign)
                  and "os.environ" in ast.unparse(n.value) for t in n.targets if isinstance(t, ast.Name)}

        def environ(node):
            return ast.unparse(node) == "os.environ" or getattr(node, "id", None) in copies
        for n in ast.walk(tree):
            arg = None
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.args and (
                    (n.func.attr == "getenv" and getattr(n.func.value, "id", None) == "os")
                    or (n.func.attr in ("get", "pop", "setdefault") and environ(n.func.value))):
                arg = n.args[0]
            elif isinstance(n, ast.Subscript) and environ(n.value):
                arg = n.slice
            elif isinstance(n, ast.Compare) and any(isinstance(o, (ast.In, ast.NotIn)) for o in n.ops) \
                    and environ(n.comparators[0]):
                arg = n.left
            if arg is None:
                continue
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                found.add(arg.value)
            elif isinstance(arg, ast.Name) and arg.id in consts:
                found.add(consts[arg.id])
            else:
                found.add(f"{UNKNOWN} in {path}")
    return found


# -- spec keys and the notation-rules block
def spec_keys(src):
    schema = read_data("spec.schema.json")
    keys = {("spec key", k) for k in schema["properties"]}
    keys |= {("element key", k) for k in schema["$defs"]["element"]["properties"]}
    keys |= {("relationship key", k) for k in schema["$defs"]["relation"]["properties"]}
    keys |= {("layout value", v) for v in schema["$defs"]["layout"]["enum"]}
    internal = ast.literal_eval(_assigned(ast.parse(src["specfile.py"]), "INTERNAL_KEYS"))
    keys |= {("dropped key", k) for k in internal}
    return keys


def house_rules_keys(src):
    tree = ast.parse(src["rules.py"])
    items = set()
    items |= {("row key", k) for k in ast.literal_eval(_assigned(tree, "ROW_KEYS"))}
    items |= {("direction", v) for v in ast.literal_eval(_assigned(tree, "DIRECTIONS"))}
    items |= {("language", v) for v in ast.literal_eval(_assigned(tree, "LANGUAGES"))}
    items.add(("block", ast.literal_eval(_assigned(tree, "BLOCK"))))
    # the top-level keys: the set the block is checked against
    reader = _function(tree, "_read_house_rules")
    for node in ast.walk(reader):
        if isinstance(node, ast.Set) and all(isinstance(e, ast.Constant) for e in node.elts):
            items |= {("block key", e.value) for e in node.elts}
    items |= {("policy key", k.value) for k in _assigned(tree, "DEFAULT_POLICY").keys}
    conformance = [r["conformance"] for r in read_data("notation-rules.json")["nesting"]]
    items |= {("conformance", c) for c in conformance}
    return items


# -- files and markers
def _template(node):
    """The fixed pieces of a file name: a str, or an f-string with its
    placeholders taken out (`archimate-kit-{base}-{h}.png` → `archimate-kit-`,
    `.png`); pieces of one character (`-`) say nothing."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, ast.JoinedStr):
        return tuple(v.value for v in node.values
                     if isinstance(v, ast.Constant) and len(v.value) > 1)
    return None


def outputs(src):
    """What the tool writes, as fixed pieces: the embed markers, and the
    names of its temporary files (a name joined to gettempdir(), directly or
    through a local variable, and the prefix and suffix of a tempfile call)."""
    items = set()
    marker = _assigned(ast.parse(src["embed.py"]), "EMBED_MARKER").value
    items.add(("embed marker", (f"<!-- {marker}:",)))
    items.add(("embed marker", (f"<!-- /{marker}:",)))
    items |= {("old embed marker", (f"<!-- {r['old']}:",))
              for r in read_data("migrate-0x.json")["renames"] if r["kind"] == "embed-marker"}
    for text in _py(src).values():
        tree = ast.parse(text)
        for node in ast.walk(tree):         # tempfile.mkstemp(prefix=…, suffix=…, dir=…)
            if isinstance(node, ast.Call) and getattr(node.func, "attr", None) in (
                    "mkstemp", "mkdtemp", "NamedTemporaryFile", "TemporaryDirectory"):
                pieces = tuple(k.value.value for k in node.keywords if k.arg in ("prefix", "suffix")
                               and isinstance(k.value, ast.Constant))
                if pieces:
                    items.add(("temporary file", pieces))
        for func in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)] + [tree]:
            for node in ast.walk(func):
                if not (isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "join"
                        and node.args and "gettempdir" in ast.dump(node.args[0])):
                    continue
                for arg in node.args[1:]:
                    names = [arg]
                    if isinstance(arg, ast.Name):      # name = f"…" if old else f"…"
                        names = []
                        for a in ast.walk(func):
                            if isinstance(a, ast.Assign) and any(
                                    getattr(t, "id", None) == arg.id for t in a.targets):
                                v = a.value
                                names += [v.body, v.orelse] if isinstance(v, ast.IfExp) else [v]
                    for name in names:
                        pieces = _template(name)
                        if pieces:
                            items.add(("temporary file", pieces))
    return items


def _quoted_pieces(pieces, text):
    """Whether one backtick quote holds every piece, in order."""
    for q in re.findall(r"`([^`\n]+)`", text):
        at = 0
        for piece in pieces:
            at = q.find(piece, at)
            if at < 0:
                break
            at += len(piece)
        else:
            return True
    return False


# ---- the check ------------------------------------------------------------------
# Capabilities that describe other code than the plugin: agent-measurement (the
# harness in benchmarks/) and repo-guards (the tools of the repository). A
# quote there says nothing about the plugin, so it covers no item.
NOT_PLUGIN = {"agent-measurement", "repo-guards"}
# Generic names (`exit`, `time`, `when`, `nested`) occur in many quotes. A
# metrics name counts only in a requirement about the metrics log, a key of
# the notation-rules block only in one about the house rules.
METRICS_SCOPE = re.compile(r"ARCHIMATE_METRICS_LOG|metrics (?:log|hook|line)", re.I)
HOUSE_RULES_SCOPE = re.compile(r"notation-rules|house[- ]rules", re.I)
HOUSE_RULES_KINDS = {"block", "old block", "block key", "policy key", "row key", "old row key",
                     "direction", "old direction", "language", "conformance"}

_SCENARIO = re.compile(r"^#### Scenario:", re.M)
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z`])")


def _named(name, text):
    """`name` as a whole token in `text`, quoted or not."""
    return re.search(r"(?<![" + _EDGE + r"])" + re.escape(name) + r"(?![" + _EDGE + r"])", text)


def about_mode(block, names, code):
    """Whether a requirement states `code` for the mode called `names`: its
    title names the mode and the block states the code; or one sentence of
    the statement quotes the mode and states the code; or a scenario runs
    the mode (WHEN) and states the code (THEN/AND). `names=None` is the
    rendering mode: a scenario that runs archimate-view.py without a mode."""
    title, _, body = block.partition("\n")
    parts = _SCENARIO.split(body)
    statement, scenarios = parts[0], parts[1:]
    if names and any(_named(n, title) for n in names) and code in stated_codes(block):
        return True
    if names and any(any(quoted(n, s) for n in names) and code in stated_codes(s)
                     for s in _SENTENCE.split(statement)):
        return True
    for scenario in scenarios:
        when = "\n".join(l for l in scenario.splitlines() if "**WHEN**" in l)
        then = "\n".join(l for l in scenario.splitlines() if "**THEN**" in l or "**AND**" in l)
        if code not in stated_codes(then):
            continue
        if names and any(quoted(n, when) for n in names):
            return True
        if names is None and quoted("archimate-view.py", when) and not re.search(r"`[^`]*\s--[a-z]", when):
            return True
    return False


def _phrase_in(phrase, flat):
    return re.search(r"(?<![A-Za-z])" + re.escape(_norm(phrase)) + r"(?![A-Za-z])", flat) is not None


def inventory(src=None, caps=None):
    """Every enumerated item as `(kind, item, covered)`."""
    src = src or read_sources()
    caps = caps or effective_specs()
    blocks = [b for cap, bs in caps.items() if cap not in NOT_PLUGIN for b in bs.values()]
    text = "\n".join(blocks)
    metrics_text = "\n".join(b for b in blocks if METRICS_SCOPE.search(b))
    rules_text = "\n".join(b for b in blocks if HOUSE_RULES_SCOPE.search(b))
    table = read_data("migrate-0x.json")
    items = []

    modes, options = flags(src)
    for flag in modes + options + ["-h"]:
        items.append(("flag", flag, quoted(flag, text)))
    items.append(("flag", "--", "`--`" in text))
    for kind, old in old_names(table):
        if kind in ("embed-marker", "script", "flag"):
            continue  # a marker counts once, as the whole marker, under outputs()
        items.append((f"old {kind.replace('-', ' ')}", old, quoted(old, text)))

    for mode, codes in sorted(exit_codes(src).items(), key=lambda kv: str(kv[0])):
        for code in sorted(codes, key=str):
            if mode == "every call":
                ok = any(code in stated_codes(b) and quoted("ERROR", b) for b in blocks)
                items.append(("exit code", f"every call → {code} (an error in the spec or the call)", ok))
                continue
            names = None if mode is None else [mode]
            ok = code != UNKNOWN and any(about_mode(b, names, code) for b in blocks)
            items.append(("exit code", f"{mode or 'rendering'} → {code}", ok))

    for label in sorted(labels(src)):
        items.append(("label", label, quoted(label, text)))
    flat = _norm(text)
    for phrase in result_phrases(src):
        items.append(("RESULT phrase", phrase, _phrase_in(phrase, flat)))

    kinds, keys = metrics(src)
    for kind in sorted(kinds):
        items.append(("metrics kind", kind, quoted(kind, metrics_text)))
    for key in sorted(keys):
        items.append(("metrics key", key, quoted(key, metrics_text)))
    for var in sorted(env_vars(src)):
        items.append(("environment variable", var, quoted(var, text)))

    for kind, key in sorted(spec_keys(src)):
        items.append((kind, key, quoted(key, text)))
    for kind, key in sorted(house_rules_keys(src)):
        items.append((kind, key, quoted(key, rules_text)))
    for kind, pieces in sorted(outputs(src)):
        items.append((kind, "<…>".join(pieces), _quoted_pieces(pieces, text)))
    return items


def missing(src=None, caps=None):
    """Every enumerated item that no spec mentions, as `(kind, item)`."""
    return [(kind, item) for kind, item, ok in inventory(src, caps)
            if not ok and (kind, item) not in ALLOWED]


# ---- tests ------------------------------------------------------------------------
def test_the_enumeration_finds_the_interface():
    """The enumeration is not empty by accident: it finds what we know is there."""
    src = read_sources()
    modes, options = flags(src)
    assert "--chain" in modes and "--png-width" in options and len(modes) >= 20, modes
    codes = exit_codes(src)
    three = {"--doctor", "--migrate", "--check-geometry", "--check-nesting"}
    two = {"--chain", "--view"}
    for mode in modes:
        want = {0, 1, 2} if mode in three else {0, 1} if mode in two else {0}
        assert codes[mode] == want, (mode, codes[mode])
    assert codes[None] == {0} and codes["doctor.sh"] == {2} and codes["every call"] == {2}, codes
    found = labels(src)
    assert {"ERROR", "WARNING", "BENT", "RESULT", "CROSSING", "OPEN", "MIGRATE",
            "REVIEW", "START", "FAIL", "OK", "spec is valid", "Relationships", "Did you mean"} <= found
    kinds, keys = metrics(src)
    assert {"render", "chain", "check-geometry", "migrate"} <= kinds, kinds
    assert {"time", "kind", "spec", "run", "crossings", "png"} <= keys, keys
    assert env_vars(src) == {"ARCHIMATE_METRICS_LOG", "ARCHIMATE_RUN"}, env_vars(src)
    assert "DEPRECATED" not in found, "the DEPRECATED channel is gone since 1.0"
    rules = house_rules_keys(src)
    assert {("block key", "language"), ("policy key", "warn"), ("policy key", "allow"),
            ("row key", "direction"), ("block", "notation-rules")} <= rules, sorted(rules)
    files = {pieces for _, pieces in outputs(src)}
    assert {("archimate-kit-doctor.svg",), ("archimate-kit-clock-", ".json"),
            ("archimate-kit-", ".png"), (".migrate-",)} <= files, files


def test_every_item_is_in_a_spec():
    gaps = missing()
    assert not gaps, ("not in any spec (openspec/specs/ plus the open changes):\n  "
                      + "\n  ".join(f"{kind}: {item}" for kind, item in gaps))


def test_allowed_entries_are_still_needed():
    """An ALLOWED entry for an item the code no longer has, or that a spec
    now mentions, is dead weight."""
    saved = dict(ALLOWED)
    try:
        ALLOWED.clear()
        gaps = set(missing())
    finally:
        ALLOWED.update(saved)
    stale = set(saved) - gaps
    assert not stale, f"ALLOWED holds entries that are no longer needed: {sorted(stale)}"


def _without(caps, token):
    """The specs with every occurrence of `token` replaced."""
    return {cap: {t: b.replace(token, "<gone>") for t, b in blocks.items()}
            for cap, blocks in caps.items()}


def test_a_removed_mention_fails():
    caps = effective_specs()
    src = read_sources()
    assert not missing(src, caps)
    for token, kind in (("--no-png", "flag"), ("OFF CANVAS", "label"),
                        ("ARCHIMATE_RUN", "environment variable"),
                        ("title_suffix", "spec key"), ("nesting_open", "metrics key")):
        gaps = missing(src, _without(caps, token))
        assert (kind, token) in gaps, (token, gaps)


# (file, old text, new text, the item that must then be missing). The old
# text occurs once in that file.
MUTATIONS = (
    # a mode, an exit code, through the branch, a callee, a helper, `or`, the entry point
    ("cli.py", '    ("--doctor", "--doctor",',
     '    ("--frobnicate", "--frobnicate", "x"),\n    ("--doctor", "--doctor",', ("flag", "--frobnicate")),
    ("cli.py", '        for line in type_names():\n            print(line)\n        return 0',
     '        for line in type_names():\n            print(line)\n        return 3', ("exit code", "--types → 3")),
    ("exporters/drawio.py", "def main(argv):\n", "def main(argv):\n    sys.exit(3)\n",
     ("exit code", "--drawio → 3")),
    ("exporters/drawio.py", "def main(argv):\n", "def _bad():\n    return 3\n\n\ndef main(argv):\n"
     "    return _bad()\n", ("exit code", "--drawio → 3")),
    ("cli.py", "code = drawio.main(", "code = 3 or drawio.main(", ("exit code", "--drawio → 3")),
    ("archimate-view.py", "sys.exit(_env.check())", "sys.exit(_env.check() or 4)", ("exit code", "--doctor → 4")),
    ("doctor.sh", "  exit 2\n", "  exit 3\n", ("exit code", "doctor.sh → 3")),
    ("messages.py", "            print(line, file=sys.stderr)\n    return 2",
     "            print(line, file=sys.stderr)\n    return 5",
     ("exit code", "every call → 5 (an error in the spec or the call)")),
    # metrics: a keyword, and one through `**`
    ("cli.py", 'log_metrics("embed", args[0])', 'log_metrics("embed", args[0], frobs=1)', ("metrics key", "frobs")),
    ("cli.py", 'log_metrics("embed", args[0])', 'extra = {"frobs": 1}\n        log_metrics("embed", args[0], **extra)',
     ("metrics key", "frobs")),
    # labels: a row, a status word, a printed lead, a question
    ("chain.py", '_summary_row("DIAGRAM",', '_summary_row("FROBNICATED",', ("label", "FROBNICATED")),
    ("exporters/archi.py", 'print(f"OK {out_path}")', 'print(f"FROBBED {out_path}")', ("label", "FROBBED")),
    ("exporters/archi.py", 'print(f"OK {out_path}")', 'print("NOTICE " + out_path)', ("label", "NOTICE")),
    ("legend.py", 'f"Relationships (', 'f"Connexions (', ("label", "Connexions")),
    ("cli.py", 'f"spec is valid: ', 'f"spec OK: ', ("label", "spec OK")),
    ("cli.py", 'f" Did you mean {', 'f" Perhaps you meant {', ("label", "Perhaps you meant")),
    # environment variables: a literal, getenv, `in`, a module constant
    ("embed.py", 'os.environ.get("ARCHIMATE_RUN")', 'os.environ.get("ARCHIMATE_FROB")',
     ("environment variable", "ARCHIMATE_FROB")),
    ("embed.py", 'os.environ.get("ARCHIMATE_RUN")', 'os.getenv("ARCHIMATE_FROB")',
     ("environment variable", "ARCHIMATE_FROB")),
    ("embed.py", 'os.environ.get("ARCHIMATE_RUN")', '("ARCHIMATE_FROB" in os.environ)',
     ("environment variable", "ARCHIMATE_FROB")),
    ("embed.py", 'os.environ.get("ARCHIMATE_RUN")', 'os.environ.get(FROB_ENV)',
     ("environment variable", "ARCHIMATE_FROB")),
    # the notation-rules block, RESULT, a temporary file
    ("rules.py", '{"nesting", "policy", "language"}', '{"nesting", "policy", "language", "frob"}',
     ("block key", "frob")),
    ("rules.py", 'DEFAULT_POLICY = {"allow": list(CONFORMANCE), "warn": []}',
     'DEFAULT_POLICY = {"allow": list(CONFORMANCE), "warn": [], "frob": []}', ("policy key", "frob")),
    ("chain.py", '"fix them together in one edit"', '"frobnicate them all at once"',
     ("RESULT phrase", "frobnicate them all at once")),
    ("migrate.py", 'prefix=".migrate-"', 'prefix=".frob-"', ("temporary file", ".frob-")),
)


def test_a_new_name_in_the_code_fails():
    src = read_sources()
    caps = effective_specs()
    for path, old, new, gap in MUTATIONS:
        assert src[path].count(old) == 1, (path, old)
        changed = dict(src, **{path: src[path].replace(old, new)})
        if "FROB_ENV" in new:
            changed[path] = 'FROB_ENV = "ARCHIMATE_FROB"\n' + changed[path]
        gaps = missing(changed, caps)
        assert gap in gaps, (gap, gaps)


def test_codes_stay_in_their_mode():
    """A name resolves inside its own branch: the `code` of --migrate gives
    --drawio and --archi nothing."""
    src = read_sources()
    changed = dict(src, **{"cli.py": src["cli.py"].replace(
        'code = migrate.migrate(args, "--write" in flags)',
        'code = 7 if not args else migrate.migrate(args, "--write" in flags)')})
    codes = exit_codes(changed)
    assert 7 in codes["--migrate"] and 7 not in codes["--drawio"] | codes["--archi"], codes


def test_an_unreadable_name_fails():
    """What the walkers cannot reduce is an item that fails, not silence."""
    src = read_sources()
    caps = effective_specs()
    for path, old, new, gap in (
            ("cli.py", "code = drawio.main(", "code = frob(drawio.main(", ("exit code", "--drawio → ?")),
            ("embed.py", 'os.environ.get("ARCHIMATE_RUN")', 'os.environ.get("ARCHIMATE_" + x)',
             ("environment variable", "? in embed.py")),
            ("cli.py", 'log_metrics("embed", args[0])', 'log_metrics("embed", args[0], **frob())',
             ("metrics key", "** in cli.py"))):
        changed = dict(src, **{path: src[path].replace(old, new).replace("frob(drawio.main(args)", "frob(drawio.main(args))")})
        assert gap in missing(changed, caps), (gap, missing(changed, caps))


def test_matching_is_scoped():
    """A quote in agent-measurement covers nothing; an exit code counts only in a
    requirement about its mode; a RESULT phrase only as whole words."""
    src = read_sources()
    caps = effective_specs()
    harness = dict(caps["agent-measurement"])
    harness["x"] = "### Requirement: x\nSHALL `--frobnicate`.\n"
    changed = dict(src, **{"cli.py": src["cli.py"].replace(
        '    ("--doctor", "--doctor",', '    ("--frobnicate", "--frobnicate", "x"),\n    ("--doctor", "--doctor",')})
    assert ("flag", "--frobnicate") in missing(changed, dict(caps, **{"agent-measurement": harness}))
    start = next(b for t, b in caps["markdown-embedding"].items() if t.startswith("--start "))
    assert quoted("--types", start) and not about_mode(start, ["--types"], 0)
    one = caps["plantuml-and-legend-output"]["One mode per call"]
    assert quoted("--archi", one) and not about_mode(one, ["--archi"], 0)
    assert about_mode("### Requirement: --x does y\nIt SHALL exit 0.\n", ["--x"], 0)
    assert about_mode("### Requirement: y\nWith `--x` it SHALL exit 1.\n", ["--x"], 1)
    assert not about_mode("### Requirement: y\nWith `--x` it works.\nOtherwise exit 1.\n", ["--x"], 1)
    assert _phrase_in("fix it", _norm("RESULT exit 1 — 1 finding: fix it"))
    assert not _phrase_in("fix it", _norm("fix items one by one"))
    assert stated_codes("exit 0 and 1 heading line") == {0}
    assert stated_codes("exit codes 0, 1, and 2") == {0, 1, 2}
    assert stated_codes("the exit code is 0, 18 elements") == {0}
    assert stated_codes("exit 0, 1, 1, 1 and 2 respectively") == {0, 1, 2}
    assert stated_codes("exit code 0, 1 or 2 for the same environment") == {0, 1, 2}


def test_the_delta_of_an_open_change_counts():
    """An ADDED requirement in an open change covers its item, a MODIFIED one
    replaces the old text, and a REMOVED one takes its mentions with it."""
    main = {"x": "# x\n\n## Requirements\n\n### Requirement: A\nSHALL `--old`.\n\n"
                 "### Requirement: B\nSHALL `--before`.\n"}
    deltas = [("x", "## ADDED Requirements\n\n### Requirement: C\nSHALL `--new`.\n\n"
                    "## MODIFIED Requirements\n\n### Requirement: B\nSHALL `--after`.\n\n"
                    "## REMOVED Requirements\n\n### Requirement: A\n**Reason**: gone.\n")]
    caps = effective_specs(main, deltas)
    assert sorted(caps["x"]) == ["B", "C"], sorted(caps["x"])
    text = "\n".join(all_blocks(caps))
    assert quoted("--new", text) and quoted("--after", text)
    assert not quoted("--old", text) and not quoted("--before", text)
    assert not quoted("--new", "\n".join(all_blocks(effective_specs(main, []))))


def main():
    counts = {}
    for kind, _, _ in inventory():
        counts[kind] = counts.get(kind, 0) + 1
    print("enumerated: " + ", ".join(f"{kind} {n}" for kind, n in sorted(counts.items())))
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
