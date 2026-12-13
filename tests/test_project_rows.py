#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_project_rows.py — the project rows (project-specific nesting rules) from
`.archimate-kit/house-rules.md`: every error in the block is rejected loudly,
and a valid row allows a nesting that would otherwise fail on
nesting/needs-allowed-relation.

Why this exists: the corpus has no house rules, so in the regression set the
project-row loader only ran in `test_shared_instance.py` (one broken block). Every other
rejection — a second block, a wildcard, a wrong direction, a pair that is
already in NESTING_RULES — was not tested anywhere, while those are
precisely the messages a user reads when their house rules are wrong. Since
1.0 the place and the block of 0.x are not read: they get the --migrate hint.

Each test runs the CLI (`--validate`) in its own temporary working directory,
because the house rules are cached per process and found via the working
directory.

    python3 test_project_rows.py

Exit 0 = every error is reported as expected.
"""
import json
import os
import subprocess
import sys
import tempfile

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401
GEN = os.path.join(HERE, "archimate-view.py")

# System software ⊃ component via assignment is in no row of
# NESTING_RULES: without a house rule this spec fails on nesting/needs-allowed-relation.
SPEC = {
    "title": "test — project rows",
    "elements": [{"id": "s", "type": "Technology_SystemSoftware", "label": "Platform",
                  "children": [{"id": "c", "type": "Application_Component", "label": "Service"}]}],
    "relations": [{"from": "s", "to": "c", "type": "assignment"}],
}
ROW = {"container": ["Technology_SystemSoftware"], "nested": ["Application_Component"],
       "relation": "assignment", "direction": "source"}
NEW = os.path.join(".archimate-kit", "house-rules.md")
OLD = os.path.join(".archimate-svg", "huisregels.md")


def _block(content, policy=None):
    """A notation-rules block; a list becomes {"nesting": list}."""
    if isinstance(content, list):
        content = {"nesting": content, **({"policy": policy} if policy is not None else {})}
    body = content if isinstance(content, str) else json.dumps(content)
    return f"```json notation-rules\n{body}\n```\n"


def _old_block(rows):
    return f"```json nesting-regels\n{json.dumps(rows)}\n```\n"


def _check(house_rules=None, spec=SPEC, subdir="", where=NEW):
    """Run `--validate` in a fresh working directory; return (exit, stdout,
    stderr, path)."""
    with tempfile.TemporaryDirectory() as t:
        if house_rules is not None:
            os.makedirs(os.path.join(t, os.path.dirname(where)))
            with open(os.path.join(t, where), "w", encoding="utf-8") as f:
                f.write("# House rules\n\nFree text.\n\n" + house_rules)
        workdir = os.path.join(t, subdir)
        os.makedirs(workdir, exist_ok=True)
        spec_path = os.path.join(workdir, "spec.json")
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(spec, f)
        r = subprocess.run([sys.executable, GEN, spec_path, "--validate"], capture_output=True,
                           text=True, cwd=workdir,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        return r.returncode, r.stdout, r.stderr, os.path.join(t, where)


def _rejects(house_rules, *parts):
    code, out, err, rules_path = _check(house_rules)
    assert code == 2, (code, out, err)
    # every problem is its own ERROR line, with the house-rules file as source
    assert err.startswith(f"ERROR       {rules_path}: "), err
    for s in parts:
        # the path as found from the folder of the spec (not resolved)
        s = s.replace("{path}", rules_path)
        assert s in err, f"{s!r} is missing from the message:\n{err}"
    return err


# ---- the green path ---------------------------------------------------------
def test_without_house_rules_the_nesting_fails_on_needs_allowed_relation():
    code, _, err, _ = _check()
    assert code == 2 and "nesting/needs-allowed-relation — nesting Technology_SystemSoftware ⊃ Application_Component" in err, err


def test_valid_row_allows_the_nesting():
    code, out, err, _ = _check(_block([dict(ROW, when="only for platforms",
                                           rationale="for the record")]))
    assert code == 0, (code, out, err)


def test_house_rules_found_from_a_subdir():
    code, out, err, _ = _check(_block([ROW]), subdir=os.path.join("a", "b"))
    assert code == 0, (code, out, err)


def test_alias_in_the_row_becomes_canonical():
    spec = {"title": "t", "elements": [
        {"id": "g", "type": "Grouping", "label": "Group",
         "children": [{"id": "c", "type": "Application_Component", "label": "Service"}]}],
        "relations": [{"from": "g", "to": "c", "type": "assignment"}]}
    row = {"container": ["Other_Grouping"], "nested": ["Application_Component"],
           "relation": "assignment", "direction": "source"}
    code, out, err, _ = _check(_block([row]), spec=spec)
    assert code == 0, (code, out, err)


def test_direction_target_reverses_the_relation():
    code, _, err, _ = _check(_block([dict(ROW, direction="target")]))
    assert code == 2 and "assignment (container = target, deviation)" in err, err


def test_other_code_block_does_not_count():
    code, _, err, _ = _check("```json\n" + json.dumps({"nesting": [ROW]}) + "\n```\n")
    assert code == 2 and "nesting/needs-allowed-relation — " in err, err


# ---- the block as a whole ---------------------------------------------------
def test_two_blocks():
    _rejects(_block([ROW]) + "\nmore text\n\n" + _block([]),
             "{path}: found 2 ```json notation-rules``` blocks.",
             "Merge all project rows into one block.")


def test_invalid_json():
    _rejects(_block('[{"container": ["Grouping"],'),
             "{path}: the notation-rules block is not valid JSON (")


def test_not_a_list():
    _rejects(_block(json.dumps([ROW])), "{path}: the notation-rules block must be an object with \"nesting\"")


# ---- each row ---------------------------------------------------------------
def test_row_not_an_object():
    _rejects(_block([["Grouping"]]),
             "{path}: notation-rules.nesting[0]: every row must be an object, not a list.")


def test_empty_container_and_missing_nested():
    _rejects(_block([dict(ROW, container=[])]),
             "{path}: notation-rules.nesting[0]: 'container' must be a non-empty list of type names.")
    _rejects(_block([{k: v for k, v in ROW.items() if k != "nested"}]),
             "{path}: notation-rules.nesting[0]: 'nested' must be a non-empty list of type names.")
    _rejects(_block([dict(ROW, container="Technology_SystemSoftware")]),
             "'container' must be a non-empty list")


def test_unknown_type_and_wildcard():
    _rejects(_block([dict(ROW, nested=["*", "Application_Thing"])]),
             "notation-rules.nesting[0]: unknown type ['*', 'Application_Thing']. A project row allows no "
             "wildcards")


def test_unknown_relation_type():
    _rejects(_block([dict(ROW, relation="uses")]),
             "notation-rules.nesting[0]: unknown relationship type 'uses'. Valid: ", "assignment")


def test_wrong_direction():
    # `bron` is the 0.x value, which `--migrate` converts; in the new block it is an error
    _rejects(_block([dict(ROW, direction="bron")]),
             "notation-rules.nesting[0]: 'direction' must be 'source' or 'target', not 'bron'.")


def test_pair_already_in_nesting_rules():
    # a specific standard row
    _rejects(_block([{"container": ["Application_Component"], "nested": ["Application_Function"],
                     "relation": "assignment", "direction": "source"}]),
             "notation-rules.nesting[0]: Application_Component ⊃ Application_Function via "
             "'assignment' is already in the built-in nesting table (standard)", "not a house rule")
    # the composition wildcard row applies to *every* pair, even in the other
    # direction
    _rejects(_block([dict(ROW, relation="composition", direction="target")]),
             "via 'composition' is already in the built-in nesting table (standard)")
    # tolerated and deviation rows count too
    _rejects(_block([{"container": ["Technology_Node"], "nested": ["Application_Component"],
                     "relation": "serving", "direction": "source"}]),
             "is already in the built-in nesting table (tolerated)")


def test_duplicate_row_in_the_same_block():
    _rejects(_block([ROW, dict(ROW, direction="target")]),
             "notation-rules.nesting[1]: Technology_SystemSoftware ⊃ Application_Component via "
             "'assignment' already appears earlier in this notation-rules block.")


def test_all_row_errors_in_one_message():
    err = _rejects(_block([1, dict(ROW, relation="uses"), ROW, dict(ROW, direction="x")]),
                   "{path}: notation-rules.nesting[0]: every row",
                   "\nERROR       {path}: notation-rules.nesting[1]: unknown relationship type",
                   "\nERROR       {path}: notation-rules.nesting[3]: 'direction'")
    assert "notation-rules.nesting[2]" not in err, err


# ---- the new block: keys and policy ---------------------------------------
def test_an_old_key_in_the_new_block_names_the_new_one():
    _rejects(_block([{"container": ["Technology_SystemSoftware"], "genest": ["Application_Component"],
                      "relation": "assignment", "direction": "source"}]),
             "notation-rules.nesting[0]: unknown key 'genest'; in the notation-rules block it is 'nested'.")


def test_an_unknown_top_key():
    _rejects(_block({"nesting": [ROW], "rows": []}), "unknown key 'rows' in the notation-rules block")


# ---- the language of the text in the user's document ------------------------
def test_language_is_read_and_defaults_to_english():
    sys.path.insert(0, HERE)
    from archimate_kit import rules as R
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, ".archimate-kit"))
        rules_path = os.path.join(t, NEW)
        for body, expected in (('{"language": "nl"}', "nl"), ('{"language": "en", "nesting": []}', "en"),
                               ('{"nesting": []}', "en")):
            with open(rules_path, "w", encoding="utf-8") as f:
                f.write(f"```json notation-rules\n{body}\n```\n")
            assert R._read_house_rules(rules_path) == ([], R.DEFAULT_POLICY, expected), body
        with open(rules_path, "w", encoding="utf-8") as f:
            f.write("# House rules without a block\n")
        assert R._read_house_rules(rules_path)[2] == "en"
    assert R.LANGUAGES == ("en", "nl") and R.DEFAULT_LANGUAGE == "en"


def test_a_block_with_only_a_language_is_valid():
    code, out, err, _ = _check(_block({"language": "nl"}), spec=dict(SPEC, relations=[], elements=[
        {"id": "s", "type": "Technology_SystemSoftware", "label": "Platform"}]))
    assert code == 0 and err == "", (code, out, err)


def test_a_bad_language():
    _rejects(_block({"nesting": [ROW], "language": "fr"}),
             "notation-rules.language: must be 'en' or 'nl', not 'fr'.")
    _rejects(_block({"language": ["nl"]}), "notation-rules.language: must be 'en' or 'nl', not ['nl'].")


def test_policy_warn_allows_with_a_warning():
    code, out, err, _ = _check(_block([ROW], policy={"warn": ["deviation"]}))
    assert code == 0, (code, out, err)
    assert err == "WARNING     nesting s → c (assignment) is a deviation (policy: warn)\n", err


def test_policy_warn_also_in_the_chain():
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, ".archimate-kit"))
        with open(os.path.join(t, NEW), "w", encoding="utf-8") as f:
            f.write(_block([ROW], policy={"warn": ["deviation"]}))
        with open(os.path.join(t, "spec.json"), "w", encoding="utf-8") as f:
            json.dump(SPEC, f)
        r = subprocess.run([sys.executable, GEN, "spec.json", "--chain", "--no-png"], capture_output=True,
                           text=True, cwd=t, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    assert "WARNING     nesting s → c (assignment) is a deviation (policy: warn)" in r.stderr, (r.returncode, r.stderr)
    assert r.stdout.splitlines()[-1].startswith(
        "RESULT      exit 0 — green, but 1 soft warning: mention it at the review gate"), r.stdout


def test_policy_without_deviation_refuses_the_row():
    code, _, err, _ = _check(_block([ROW], policy={"allow": ["standard", "tolerated"]}))
    assert code == 2, (code, err)
    assert "(the policy in the house rules does not allow deviation for this pair)" in err, err


def test_a_bad_policy():
    _rejects(_block([ROW], policy={"allow": ["standard"], "warn": ["standard"]}),
             "notation-rules.policy: 'standard' is in both allow and warn.")
    _rejects(_block([ROW], policy={"allow": ["tier A"]}), "notation-rules.policy.allow: must be a list of")
    _rejects(_block([ROW], policy={"deny": []}), "notation-rules.policy: must be an object with only")


def test_a_row_can_name_its_conformance():
    code, out, err, _ = _check(_block([dict(ROW, conformance="tolerated")],
                                      policy={"warn": ["deviation"]}))
    assert code == 0 and err == "", (code, err)


def test_the_nesting_check_follows_the_policy():
    # sw and app as loose elements with an assignment line: the project row
    # makes it nestable, unless the policy refuses deviation
    loose = {"title": "t", "elements": [
        {"id": "sw", "type": "Technology_SystemSoftware", "label": "P"},
        {"id": "app", "type": "Application_Component", "label": "D"}],
        "relations": [{"from": "sw", "to": "app", "type": "assignment"}]}
    for policy, code, expected in ((None, 1, "OPEN         sw -assignment-> app  (deviation, container=sw)"),
                                   ({"allow": ["standard", "tolerated"]}, 0, "0 open")):
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(os.path.join(t, ".archimate-kit"))
            with open(os.path.join(t, NEW), "w", encoding="utf-8") as f:
                f.write(_block([ROW], policy=policy))
            with open(os.path.join(t, "s.json"), "w", encoding="utf-8") as f:
                json.dump(loose, f)
            r = subprocess.run([sys.executable, GEN, "s.json", "--check-nesting"], capture_output=True,
                               text=True, cwd=t, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        assert r.returncode == code and expected in r.stdout, (policy, r.returncode, r.stdout, r.stderr)


# ---- the place and the block of 0.x are not read ------------------------------
OLD_ROW = {"container": ["Technology_SystemSoftware"], "genest": ["Application_Component"],
           "relatie": "assignment", "richting": "bron", "voorwaarde": "x", "waarom": "y"}


def test_the_0x_path_is_not_read():
    code, out, err, path = _check(_old_block([OLD_ROW]), where=OLD)
    project = os.path.dirname(os.path.dirname(path))
    assert code == 2, (code, out, err)
    first, second = err.splitlines()[:2]
    assert first == (f"WARNING     {path}: .archimate-svg/huisregels.md is a 0.x file, which 1.0 "
                     f"does not read. Run: archimate-view.py --migrate {project} --write"), err
    assert second.startswith("ERROR       ") and "nesting/needs-allowed-relation — " in second, err
    assert "DEPRECATED" not in err


def test_a_0x_block_is_not_read():
    code, out, err, path = _check(_old_block([OLD_ROW]))
    project = os.path.dirname(os.path.dirname(path))
    assert code == 2, (code, out, err)
    assert err.startswith(f"WARNING     {path}: nesting-regels is a 0.x name, which 1.0 does not "
                          f"read. Run: archimate-view.py --migrate {project} --write\n"), err
    assert "nesting/needs-allowed-relation — " in err, err


def test_next_to_a_notation_rules_block_a_0x_block_only_gets_the_hint():
    code, _, err, path = _check(_block([ROW]) + _old_block([]))
    assert code == 0, err
    assert err.startswith(f"WARNING     {path}: nesting-regels is a 0.x name") and \
        len(err.splitlines()) == 1, err


def test_next_to_the_new_file_the_0x_file_is_not_mentioned():
    with tempfile.TemporaryDirectory() as t:
        for where, text in ((NEW, _block([ROW])), (OLD, "broken ```json nesting-regels\n[\n```")):
            os.makedirs(os.path.join(t, os.path.dirname(where)))
            with open(os.path.join(t, where), "w", encoding="utf-8") as f:
                f.write(text)
        with open(os.path.join(t, "spec.json"), "w", encoding="utf-8") as f:
            json.dump(SPEC, f)
        r = subprocess.run([sys.executable, GEN, "spec.json", "--validate"], capture_output=True,
                           text=True, cwd=t, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    assert r.returncode == 0 and r.stderr == "", r.stderr


def test_the_folder_of_the_spec_counts_before_the_working_directory():
    # house rules next to the spec, the command run from elsewhere
    with tempfile.TemporaryDirectory() as t:
        project, elsewhere = os.path.join(t, "project"), os.path.join(t, "elsewhere")
        os.makedirs(os.path.join(project, ".archimate-kit"))
        os.makedirs(elsewhere)
        with open(os.path.join(project, NEW), "w", encoding="utf-8") as f:
            f.write(_block([ROW]))
        with open(os.path.join(project, "spec.json"), "w", encoding="utf-8") as f:
            json.dump(SPEC, f)
        r = subprocess.run([sys.executable, GEN, os.path.join(project, "spec.json"), "--validate"],
                           capture_output=True, text=True, cwd=elsewhere,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    assert r.returncode == 0, r.stderr


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
