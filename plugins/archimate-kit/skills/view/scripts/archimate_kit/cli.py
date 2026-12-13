# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""The command line of archimate-view.py: arguments and modes."""
import difflib
import itertools
import json
import os
import re
import sys
import textwrap
from .notation import ALIASES, RELATIONS, TYPES
from .errors import UsageError
from .specfile import is_spec_path, load_spec, write_output
from .model import _flatten
from .messages import bent, warning
from .rules import HOUSE_RULES_RELPATH, _find_house_rules_path, old_names
from .validate import policy_warnings, validate
from .layout import apply_nesting, pin_layout
from .geometry import check_dimensions, check_labels, measure
from .render_svg import render
from .library import library
from .legend import legend, type_names
from .plantuml import plantuml
from .embed import embed, log_metrics, diagram_progress, estimate, start
from .messages import pluralize


# ---- demo --------------------------------------------------------------------
DEMO_SPEC = {
    "title": "Demo — the three allowed nestings side by side",
    "desc": ("Three examples of nesting from the nesting table, taken from the bundled "
             "order process: an application service in its component (realization), a "
             "process in its role (assignment) and a component in the node that hosts it "
             "(serving)."),
    "layout": "row",
    "elements": [
        {"id": "sales", "type": "Business_Role", "label": "Sales",
         "children": [
             {"id": "process_order", "type": "Business_Process", "label": "Process the web order"},
         ]},
        {"id": "cluster", "type": "Technology_Node", "label": "Application cluster",
         "children": [
             {"id": "stock_app", "type": "Application_Component", "label": "Inventory management",
              "children": [
                  {"id": "reservation", "type": "Application_Service", "label": "Reservation"},
              ]},
         ]},
    ],
    "relations": [
        {"from": "sales", "to": "process_order", "type": "assignment"},
        {"from": "cluster", "to": "stock_app", "type": "serving", "label": "hosting"},
        {"from": "stock_app", "to": "reservation", "type": "realization"},
        {"from": "reservation", "to": "process_order", "type": "serving", "label": "reserves"},
    ],
}


# ---- the command line ----------------------------------------------------------
# The modes, in one catalog: `--help` prints it, and the parser uses it to
# reject an unknown flag (with a did-you-mean) and two modes in one call.
# (flag, usage, what it does)
MODES = (
    ("--help", "-h, --help", "print this help"),
    ("--version", "--version", "print the version"),
    ("--library", "--library [library.svg]", "draw every element type and relation (the library)"),
    ("--types", "--types", "list the element types per layer, the relations and the aliases"),
    ("--house-rules", "--house-rules", "print the path of the house rules that apply here"),
    ("--estimate", "--estimate [source]", "start the clock and estimate how long until the "
                                          "diagram is ready and until it is embedded"),
    ("--start", "--start [source]", "everything before modeling: start the clock, estimate, "
                                    "check the environment, print the house rules and the "
                                    "vocabulary"),
    ("--legend", "spec.json --legend", "print the legend line (label/no-type-suffix)"),
    ("--plantuml", "spec.json --plantuml", "print the same model as an Archimate-PlantUML block"),
    ("--chain", "spec.json [out.svg] --chain", "render to a file and run every check "
                                               "(does not open a viewer)"),
    ("--view", "spec.json [out.svg] --view", "rewrite spec.json in place with --nest, then "
                                             "run --chain (does not open a viewer)"),
    ("--embed", "spec.json target.md --embed", "embed the diagram in a Markdown document"),
    ("--nest", "spec.json [out.json] --nest", "nest the elements whose relation allows it; "
                                              "writes out.json, or stdout"),
    ("--pin-layout", "spec.json [out.json] --pin-layout", "write the computed layout into the "
                                                          "spec; writes out.json, or stdout"),
    ("--measure", "spec.json --measure[=id,id]", "print the computed geometry"),
    ("--validate", "spec.json --validate", "validate the spec without writing anything"),
    ("--check-geometry", "spec.json [spec.json …] --check-geometry",
     "run the geometry checks on one or more specs"),
    ("--check-nesting", "spec.json [spec.json …] --check-nesting",
     "list the relationships drawn as lines that could have been nested"),
    ("--drawio", "spec.json out.drawio --drawio", "export the diagram as an editable draw.io file"),
    ("--archi", "spec.json out.archimate --archi", "export the model and the view as an Archi "
                                                   "model (.archimate)"),
    ("--doctor", "--doctor", "check whether this environment can run the skill"),
    ("--migrate", "--migrate path [path …]", "show how the specs and house rules under the paths "
                                              "change to the current names; with --write, rewrite them"),
)
# options that only mean something in a mode: (option, usage, what it does, the modes)
OPTIONS = (
    ("--png-width", "--png-width=N", "PNG width in pixels", ("--chain", "--view")),
    ("--no-png", "--no-png", "skip the PNG", ("--chain", "--view")),
    ("--link", "--link", "also print a link that opens the model in Archi's online viewer",
     ("--archi",)),
    ("--write", "--write", "write the changes instead of showing them", ("--migrate",)),
)
# flags that take a value, only as `--flag=value`; `--measure` also stands alone
VALUE_FLAGS = ("--measure", "--png-width")
VALUE_REQUIRED = ("--png-width",)
# How many positional arguments (paths) a mode takes: (at least, at most);
# None means no upper bound. Modes that render the demo without a spec keep
# doing so, so most have no lower bound here. `--types` and `--house-rules`
# read no spec, but accept one in the usual first place and ignore it; the
# report modes (`--validate`, `--measure`, `--legend`, `--plantuml`) accept the
# usual second place (a target) as rendering does, and write nothing there.
# `None` as the key is rendering (no mode flag).
ARGUMENT_COUNTS = {
    None: (0, 2), "--library": (0, 1), "--types": (0, 1), "--house-rules": (0, 1),
    "--estimate": (0, 1), "--start": (0, 1), "--legend": (0, 2), "--plantuml": (0, 2),
    "--chain": (0, 2), "--view": (0, 2), "--embed": (0, 2), "--nest": (0, 2),
    "--pin-layout": (0, 2), "--measure": (0, 2), "--validate": (0, 2),
    "--check-geometry": (1, None), "--check-nesting": (1, None),
    "--drawio": (2, 2), "--archi": (2, 2), "--doctor": (0, 0), "--migrate": (1, None),
}
# pairs of modes that may appear in one call; none do today (SKILL.md, the
# references, the tests and the harness never combine two modes)
ALLOWED_COMBINATIONS = frozenset()

_MODE_FLAGS = tuple(m[0] for m in MODES)
_KNOWN_FLAGS = _MODE_FLAGS + tuple(o[0] for o in OPTIONS)
_OLD_FLAGS = old_names("flag")          # 0.x flag -> 1.0 flag, for the message only


def _unknown_flag(name):
    """The message for an unknown flag: for a flag of 0.x, its 1.0 name (as
    guidance: the flag still does nothing); otherwise a likely typo."""
    new = _OLD_FLAGS.get(name)
    if new:
        return f"unknown flag {name} (a 0.x flag; the 1.0 flag is {new})."
    return f"unknown flag {name}.{_did_you_mean(name)}"


def _did_you_mean(name):
    match = difflib.get_close_matches(name, _KNOWN_FLAGS, n=1, cutoff=0.6)
    return f" Did you mean {match[0]}?" if match else ""


def _version():
    """The version in archimate-kit's own .claude-plugin/plugin.json, at the
    plugin root four folders above this file; None in a copy of the skill
    without it (a Copilot copy holds only the skill folder). The fixed path
    and the name check keep a project's own plugin.json out of it."""
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), *[os.pardir] * 4))
    try:
        with open(os.path.join(root, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict) or manifest.get("name") != "archimate-kit":
        return None
    return manifest.get("version")


def _version_line():
    return f"archimate-view {_version() or '(version unknown: no plugin.json next to this copy)'}"


def _help():
    """The help text: one line per mode and option, wrapped at 79 columns."""
    rows = [("spec.json [out.svg]", "render the SVG (without a spec: the demo)")]
    rows += [(usage, what) for _, usage, what in MODES]
    width = max(len(usage) for usage, _ in rows) + 4
    options = [(usage, f"{what}; only with {' or '.join(modes)}")
               for _, usage, what, modes in OPTIONS]
    options.append(("--", "end of options: treat what follows as a path, even if it "
                          "starts with -"))

    def lines(pairs):
        out = []
        for usage, what in pairs:
            text = textwrap.wrap(what, 79 - width, break_on_hyphens=False)
            out.append(f"  {usage.ljust(width - 2)}{text[0]}")
            out += [" " * width + more for more in text[1:]]
        return out

    return "\n".join([_version_line(), "",
                      "usage: archimate-view.py [spec.json] [out] [mode] [options]", "",
                      "modes (one per call):"] + lines(rows)
                     + ["", "options:"] + lines(options))


def _parse_arguments(argv):
    """Split the arguments into positionals, flags and flags with a value.

    Every mistake is a UsageError (exit 2), so that a typo or an old flag
    never falls through to rendering a demo on stdout:
    - an unknown `--flag`, with a did-you-mean;
    - an argument with a single `-` (only `-h` exists); `--` ends the options,
      so that a path may start with `-`;
    - a value without `=` (`--png-width 900`), or a value on a flag that takes
      none (`--validate=1`);
    - a value flag given twice (`--measure=a --measure=b`);
    - two modes in one call, or an option without its mode;
    - more positional arguments than the mode takes, or fewer than it needs
      (ARGUMENT_COUNTS).
    `-h` counts as `--help`. `--help` and `--version` go before any other
    mode."""
    args, flags, values = [], set(), {}
    rest = argv[1:]
    i = 0
    while i < len(rest):
        a = rest[i]
        i += 1
        if a == "--":
            args += rest[i:]
            break
        if a == "-h":
            flags.add("--help")
            continue
        if not a.startswith("--"):
            if a.startswith("-"):
                raise UsageError(f"unknown argument {a}: a flag starts with `--`."
                                 f"{_did_you_mean('--' + a.lstrip('-'))} "
                                 f"If a path starts with -, put `--` before it.")
            args.append(a)
            continue
        name, eq, value = a.partition("=")
        if name not in _KNOWN_FLAGS:
            raise UsageError(_unknown_flag(name))
        if eq and name not in VALUE_FLAGS:
            raise UsageError(f"{name} takes no value ({a}).")
        if name in VALUE_FLAGS and (name in values or name in flags):
            raise UsageError(f"{name} is given twice: give one value.")
        if eq:
            values[name] = value
            continue
        # `--measure order` is a forgotten `=`; `--measure out.svg` or
        # `--measure spec.json` is a path next to a bare --measure
        if name in VALUE_REQUIRED or (name in VALUE_FLAGS and i < len(rest)
                                      and not rest[i].startswith("-")
                                      and not re.search(r"[./\\]", rest[i])):
            hint = f"{name}={rest[i]}" if i < len(rest) and not rest[i].startswith("-") \
                else f"{name}=<value>"
            raise UsageError(f"{name} takes its value only with `=`: use {hint}.")
        flags.add(name)
    present = flags | set(values)
    if present & {"--help", "--version"}:
        return args, present & {"--help", "--version"}, {}
    modes = sorted(f for f in present if f in _MODE_FLAGS)
    for x, y in itertools.combinations(modes, 2):
        if frozenset((x, y)) not in ALLOWED_COMBINATIONS:
            raise UsageError(f"{x} and {y} cannot be combined: choose one mode per call.")
    for option, _, _, its_modes in OPTIONS:
        if option in present and not present & set(its_modes):
            raise UsageError(f"{option} belongs to {' or '.join(its_modes)}.")
    mode = modes[0] if modes else None
    least, most = ARGUMENT_COUNTS[mode]
    if len(args) < least or (most is not None and len(args) > most):
        usage = next((u for f, u, _ in MODES if f == mode), "spec.json [out.svg]")
        if most == 0:
            raise UsageError(f"{mode} takes no arguments. Usage: archimate-view.py {usage}")
        too_many = most is not None and len(args) > most
        raise UsageError(f"{'too many' if too_many else 'too few'} arguments. "
                         f"Usage: archimate-view.py {usage}")
    return args, flags, values


def main(argv):
    args, flags, values = _parse_arguments(argv)

    if "--help" in flags:
        print(_help())
        return 0

    if "--version" in flags:
        print(_version_line())
        return 0

    if "--library" in flags:
        svg, (W, H) = library()
        if args:
            write_output(args[0], svg + "\n")
            print(f"{args[0]} written — {W:.0f}x{H:.0f}, {len(TYPES)} types "
                  f"({pluralize(len(ALIASES), 'alias', 'aliases')}), "
                  f"{len(RELATIONS)} relationship types")
        else:
            print(svg)
        return 0

    if "--types" in flags:
        for line in type_names():
            print(line)
        return 0

    if "--house-rules" in flags:
        # the same upward search as the project rows, so the agent does not have to
        # look for the file itself
        found_path = _find_house_rules_path()
        print(found_path if found_path else f"no house rules — looked for {HOUSE_RULES_RELPATH} "
                              f"from {os.getcwd()} upward")
        return 0

    if "--estimate" in flags:
        print(estimate(args[0] if args else None))
        return 0

    if "--start" in flags:
        for line in start(args[0] if args else None):
            print(line)
        return 0

    if "--doctor" in flags:
        from . import environment
        return environment.check()

    if "--migrate" in flags:
        from . import migrate
        code = migrate.migrate(args, "--write" in flags)
        log_metrics("migrate", None, write="--write" in flags, exit=code)
        return code

    if "--check-geometry" in flags:
        from .checks import geometry
        return geometry.main(["archimate-view.py"] + args)

    if "--check-nesting" in flags:
        from .checks import nesting
        return nesting.main(["archimate-view.py"] + args)

    if "--drawio" in flags:
        from .exporters import drawio
        code = drawio.main(args)
        log_metrics("drawio", args[0], exit=code)
        return code

    if "--archi" in flags:
        from .exporters import archi
        code = archi.main(args, link="--link" in flags)
        log_metrics("archi", args[0], exit=code)
        return code

    # The chain reads its spec itself.
    if "--chain" in flags:
        from . import chain
        width = values.get("--png-width")
        exit_code, report = chain.run_chain(args, width, "--no-png" in flags)
        print(report)
        return exit_code

    # `--view`: first runs `--nest` on the spec file itself, then the chain,
    # with the fixes at the top of the report. The chain's heading line stays
    # unchanged.
    if "--view" in flags:
        from . import chain
        width = values.get("--png-width")
        spec_path = chain._check_args(args, width)[0]
        repair = apply_nesting(chain._read_spec(spec_path), spec_path, spec_path)[0]
        repair = re.sub(r"^.*? written — ", "", repair)
        exit_code, report = chain.run_chain(args, width, "--no-png" in flags)
        print(diagram_progress(exit_code))
        print(chain._summary_row("NEST", repair))
        print(report)
        return exit_code

    if "--embed" in flags:
        if len(args) != 2 or not is_spec_path(args[0]):
            raise UsageError("--embed needs a spec and a target document. Usage: "
                             "archimate-view.py spec.json target.md --embed")
        spec = load_spec(args[0])
        for line in embed(spec, args[0], args[1]):
            print(line)
        log_metrics("embed", args[0])
        return 0

    spec = DEMO_SPEC
    target = None
    spec_path = None
    if args and is_spec_path(args[0]):
        spec_path = args[0]
        spec = load_spec(args[0])
        target = args[1] if len(args) > 1 else None
    elif args:
        target = args[0]

    if "--legend" in flags:
        validate(spec)
        print(legend(spec))
        log_metrics("legend", spec_path)
        return 0

    if "--plantuml" in flags:
        validate(spec)
        print(plantuml(spec))
        log_metrics("plantuml", spec_path)
        return 0

    if "--nest" in flags:
        for line in apply_nesting(spec, target, spec_path):
            print(line)
        return 0

    if "--pin-layout" in flags:
        for line in pin_layout(spec, target, spec_path):
            print(line)
        return 0

    if "--measure" in flags or "--measure" in values:
        ids = values["--measure"].split(",") if "--measure" in values else None
        for line in measure(spec, ids):
            print(line)
        log_metrics("measure", spec_path)
        return 0

    if "--validate" in flags:
        validate(spec)
        for line in policy_warnings(spec.get("relations", [])):
            warning(line)
        warnings = check_labels(spec)
        for w in warnings:
            warning(w)
        bends = check_dimensions(spec)
        for name, legs in bends:
            bent(f"{name} ({legs} legs). Align the two elements (notation.md §5.1) "
                 f"or keep the bend on purpose.")
        n_rel = len(spec.get("relations", []))
        n_nest = sum(1 for r in spec.get("relations", []) if r.get("_nest"))
        n_line = n_rel - n_nest
        n_el = len(_flatten(spec['elements'])[0])
        print(f"spec is valid: {pluralize(n_el, 'element')}, "
              f"{pluralize(n_rel, 'relationship')} ({n_nest} nested, "
              f"{pluralize(n_line, 'drawn as a line', 'drawn as lines')}), "
              f"{n_line - len(bends)}/{n_line} straight lines, "
              f"{pluralize(len(warnings), 'label warning')}")
        log_metrics("validate", spec_path, elements=n_el,
                relations=n_rel, nestings=n_nest, lines=n_line,
                bent_lines=len(bends), label_warnings=len(warnings))
        return 0

    svg, (W, H) = render(spec)
    n_nest = sum(1 for r in spec.get("relations", []) if r.get("_nest"))
    n_line = len(spec.get("relations", [])) - n_nest
    if target:
        write_output(target, svg + "\n")
        print(f"{target} written — {W:.0f}x{H:.0f}, "
              f"{pluralize(len(_flatten(spec['elements'])[0]), 'element')}, "
              f"{pluralize(n_nest, 'nesting')}, {pluralize(n_line, 'line')}")
    else:
        print(svg)
    log_metrics("render", spec_path, width=round(W), height=round(H),
            elements=len(_flatten(spec["elements"])[0]),
            nestings=n_nest, lines=n_line, to_file=bool(target))
    return 0
