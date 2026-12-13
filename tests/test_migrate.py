#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_migrate.py — the spec keys of 0.x and `archimate-view.py --migrate`.

Why this exists: since 1.0 a spec uses English keys (`from`/`to`, `footer`,
`_intro`, `_key_points`, layout `row`/`column`), and no mode reads the old
ones: a spec in the 0.x dialect gets a WARNING that names
`--migrate`, and then fails or draws like any spec with unknown keys.
`--migrate` must rewrite it without touching anything else: the same key
order and indentation, and nothing more to do the second time.

    python3 tests/test_migrate.py

Exit 0 = the 0.x dialect is not read and --migrate does what the spec says.
"""
import json
import re
import os
import shutil
import subprocess
import sys
import tempfile

from paths import TESTDATA, EMPTY_HOME, SCRIPTS  # noqa: E402

GENERATOR = os.path.join(SCRIPTS, "archimate-view.py")
OLD = os.path.join(TESTDATA, "old-dialect.json")
sys.path.insert(0, SCRIPTS)
from archimate_kit import migrate as M  # noqa: E402
from archimate_kit.specfile import check_layout, old_names_in  # noqa: E402
from archimate_kit.errors import SpecError  # noqa: E402


def _env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("ARCHIMATE_")}
    env.update(HOME=EMPTY_HOME, PYTHONDONTWRITEBYTECODE="1")
    return env


def _run(*args, cwd):
    return subprocess.run([sys.executable, GENERATOR, *args], cwd=cwd, env=_env(),
                          capture_output=True, text=True, timeout=300)


def test_every_mode_refuses_the_0x_fixture_until_it_is_migrated():
    # the 0.x fixture: exit 2 in every mode, with the --migrate hint first on
    # stderr and nothing written; its migrated copy works
    with tempfile.TemporaryDirectory() as t:
        shutil.copy(OLD, os.path.join(t, "old.json"))
        shutil.copy(OLD, os.path.join(t, "new.json"))
        assert _run("--migrate", "new.json", "--write", cwd=t).returncode == 0
        calls = (("--validate",), ("x.svg",), ("--measure",), ("--legend",), ("--plantuml",),
                 ("x.svg", "--chain", "--no-png"), ("--check-geometry",), ("--check-nesting",),
                 ("x.drawio", "--drawio"), ("x.archimate", "--archi"), ("x.json", "--nest"),
                 ("x.json", "--pin-layout"))
        for call in calls:
            old = _run("old.json", *call, cwd=t)
            assert old.returncode == 2 and old.stdout == "", (call, old.returncode, old.stdout)
            lines = old.stderr.splitlines()
            assert lines[0] == ("WARNING     old.json: _herkomst, _oefening, _kaal, _inleiding, _leespunten, "
                                "voet, kolom, rij, van, naar are 0.x names, which 1.0 does not read. "
                                "Run: archimate-view.py --migrate old.json --write"), (call, lines)
            assert "DEPRECATED" not in old.stderr, (call, old.stderr)
            assert not [f for f in os.listdir(t) if f.startswith("x.")], (call, os.listdir(t))
            new = _run("new.json", *call, cwd=t)
            assert new.returncode in (0, 1) and "WARNING" not in new.stderr, (call, new.stderr)
            for f in [f for f in os.listdir(t) if f.startswith("x.") or f.startswith("new.")
                      and f != "new.json"]:
                os.remove(os.path.join(t, f))


def test_an_unknown_layout_value_stops_every_mode():
    # strict since 1.0: exit 2 with a pointer to --migrate, which makes it a column
    with tempfile.TemporaryDirectory() as t:
        spec = {"title": "t", "elements": [{"id": "a", "type": "Application_Component", "label": "A", "layout": "rijen",
                                            "children": [{"id": "b", "type": "Application_Service", "label": "B"}]}],
                "relations": [{"from": "a", "to": "b", "type": "realization"}]}
        with open(os.path.join(t, "s.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f)
        r = _run("s.json", "x.svg", cwd=t)
        assert r.returncode == 2 and ('ERROR       s.json: the layout of element \'a\' must be "row" or '
                                      '"column", not "rijen". `archimate-view.py --migrate` converts it') \
            in r.stderr, r.stderr
        m = _run("--migrate", "s.json", "--write", cwd=t)
        assert m.returncode == 0 and 'REVIEW      s.json: layout "rijen"' in m.stdout, m.stdout
        assert _run("s.json", "x.svg", cwd=t).returncode == 0
        spec["elements"][0]["layout"] = 3
        with open(os.path.join(t, "s.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f)
        r = _run("s.json", "x.svg", cwd=t)
        assert r.returncode == 2 and "--migrate" not in r.stderr, r.stderr


def test_write_follows_links_keeps_the_bom_and_reports_a_read_only_folder():
    with tempfile.TemporaryDirectory() as t:
        with open(OLD, encoding="utf-8") as f:
            old = f.read()
        with open(os.path.join(t, "target.json"), "w", encoding="utf-8") as f:
            f.write("\ufeff" + old)
        os.symlink("target.json", os.path.join(t, "link.json"))
        r = _run("--migrate", "link.json", "--write", cwd=t)
        assert r.returncode == 0, r.stdout + r.stderr
        assert os.path.islink(os.path.join(t, "link.json")), "the link stays a link"
        with open(os.path.join(t, "target.json"), encoding="utf-8") as f:
            text = f.read()
        assert text.startswith("\ufeff{") and '"from"' in text, text[:40]
        if os.name == "posix" and os.geteuid() != 0:
            ro = os.path.join(t, "ro")
            os.mkdir(ro)
            shutil.copy(OLD, os.path.join(ro, "s.json"))
            shutil.copy(OLD, os.path.join(t, "good.json"))
            os.chmod(ro, 0o555)
            try:
                r = _run("--migrate", "ro/s.json", "good.json", "--write", cwd=t)
            finally:
                os.chmod(ro, 0o755)
            assert r.returncode == 2 and "Traceback" not in r.stderr, r.stdout + r.stderr
            # ERROR on stderr, like every other mode; MIGRATE stays on stdout
            assert "ERROR       ro/s.json: cannot write it" in r.stderr, r.stderr
            assert "ERROR" not in r.stdout, r.stdout
            assert "MIGRATE     good.json: rewrote " in r.stdout, r.stdout


def test_the_0x_names_and_the_layout_check():
    spec = {"title": "t", "layout": "kolom", "voet": "v", "_inleiding": "i", "_leespunten": ["p"],
            "elements": [{"id": "a", "type": "Application_Component", "layout": "rij",
                          "children": [{"id": "b", "type": "Application_Service", "label": "B"}]}],
            "relations": [{"van": "a", "naar": "b", "type": "realization", "_nest": True}]}
    assert old_names_in(spec) == ["voet", "_inleiding", "_leespunten", "kolom", "rij", "van", "naar",
                                  "_nest"], old_names_in(spec)
    assert old_names_in({"title": "t", "elements": [{"id": "a", "layout": "row"}],
                         "relations": [{"from": "a", "to": "a", "nest": True}]}) == []
    check_layout({"layout": "row", "elements": [{"id": "a", "layout": "column"}]})
    for bad, message in (({"elements": [{"id": "a", "layout": "rij"}]}, 'must be "row" or "column", not "rij"'),
                         ({"elements": [{"id": "a", "layout": "rijen"}]}, 'must be "row" or "column", not "rijen"'),
                         ({"layout": "kolom", "elements": []}, 'the layout of the spec must be')):
        try:
            check_layout(bad)
        except SpecError as e:
            assert message in str(e), (bad, e)
        else:
            raise AssertionError(f"no SpecError: {bad}")


def test_migrate_keeps_the_text_and_is_idempotent():
    text = ('{\n  "_herkomst": "python3 ../scripts/archimate-svg.py x.json x.svg --keten --geen-png",\n'
            '  "layout": "rij",\n  "voet": "v",\n'
            '  "elements": [ {"id": "a", "type": "Application_Component", "layout": "rijen",\n'
            '                 "children": [{"id": "b", "type": "Application_Service", "van": 1}]} ],\n'
            '  "relations": [{"van":"a","naar":"b","type":"realization", "label": "van naar"}]\n}\n')
    new, changes, notes = M.migrate_text(text)
    assert new == ('{\n  "_provenance": "python3 ../scripts/archimate-view.py x.json x.svg --chain --no-png",\n'
                   '  "layout": "row",\n  "footer": "v",\n'
                   '  "elements": [ {"id": "a", "type": "Application_Component", "layout": "column",\n'
                   '                 "children": [{"id": "b", "type": "Application_Service", "van": 1}]} ],\n'
                   '  "relations": [{"from":"a","to":"b","type":"realization", "label": "van naar"}]\n}\n'), new
    assert ("rijen", "column") in changes and ("archimate-svg.py", "archimate-view.py") in changes
    assert notes == ['layout "rijen" was drawn as a column so far; it is now "column"'], notes
    assert M.migrate_text(new) == (new, [], [])
    assert json.loads(new)["relations"][0]["from"] == "a"


def test_migrate_cli_dry_run_write_and_errors():
    with tempfile.TemporaryDirectory() as t:
        sub = os.path.join(t, "folder", "deeper")
        os.makedirs(sub)
        os.makedirs(os.path.join(t, ".git"))
        shutil.copy(OLD, os.path.join(sub, "a.json"))
        shutil.copy(OLD, os.path.join(t, ".git", "hidden.json"))
        with open(os.path.join(t, "not-a-spec.json"), "w") as f:
            f.write('{"name": "x"}')
        before = open(os.path.join(sub, "a.json"), "rb").read()
        dry = _run("--migrate", ".", cwd=t)
        assert dry.returncode == 1, dry.stdout + dry.stderr
        assert "MIGRATE     ./folder/deeper/a.json: would rewrite _herkomst → _provenance, " in dry.stdout and "van → from, naar → to" in dry.stdout, dry.stdout
        assert '-      "van": ' in dry.stdout and '+      "from": ' in dry.stdout
        assert dry.stdout.splitlines()[-1].startswith("MIGRATE     read 1 spec; 1 to rewrite")
        assert open(os.path.join(sub, "a.json"), "rb").read() == before, "a dry run writes nothing"
        wet = _run("--migrate", ".", "--write", cwd=t)
        assert wet.returncode == 0 and "MIGRATE     ./folder/deeper/a.json: rewrote " in wet.stdout, wet.stdout
        assert open(os.path.join(t, ".git", "hidden.json"), "rb").read() == before
        assert not [f for f in os.listdir(sub) if f.startswith(".migrate-")], "no leftover file"
        again = _run("--migrate", ".", cwd=t)
        assert again.returncode == 0 and "; 0 to rewrite, " in again.stdout, again.stdout
        # the folder walk reads `.JSON` too, skips a non-spec silently, and keeps ERROR off stdout
        shutil.copy(OLD, os.path.join(sub, "Old.JSON"))
        r = _run("--migrate", ".", cwd=t)
        assert r.returncode == 1 and "MIGRATE     ./folder/deeper/Old.JSON: would rewrite " in r.stdout, r.stdout
        assert r.stderr == "" and "ERROR" not in r.stdout, r.stdout + r.stderr
        os.remove(os.path.join(sub, "Old.JSON"))
        # a file named on the command line that is not a spec, or is broken: exit 2
        assert _run("--migrate", "not-a-spec.json", cwd=t).returncode == 2
        with open(os.path.join(t, "broken.json"), "w") as f:
            f.write('{"elements": [')
        assert _run("--migrate", "broken.json", cwd=t).returncode == 2
        with open(os.path.join(t, "double.json"), "w") as f:
            f.write('{"elements": [], "relations": [{"van": "a", "from": "a"}]}')
        r = _run("--migrate", "double.json", cwd=t)
        assert r.returncode == 2 and "has both `van` and `from`" in r.stderr, r.stderr
        # --write belongs to --migrate; --migrate needs a path
        assert _run("x.json", "--write", cwd=t).returncode == 2
        assert _run("--migrate", cwd=t).returncode == 2


OLD_HOUSE_RULES = """# Huisregels

## Eigen nesting-rijen (Tier D)

```json nesting-regels
[{"container": ["Technology_SystemSoftware"], "genest": ["Application_Component"],
  "relatie": "assignment", "richting": "bron", "waarom": "platform"}]
```
"""
NEST_SPEC = """{
  "title": "t",
  "elements": [{"id": "s", "type": "Technology_SystemSoftware", "label": "P",
                "children": [{"id": "c", "type": "Application_Component", "label": "D"}]},
               {"id": "x", "type": "Application_Component", "label": "X"}],
  "relations": [
    {"from": "s", "to": "c", "type": "assignment", "_nest": true},
    {"from": "x", "to": "c", "type": "serving", "_nest": true}
  ]
}
"""


def test_migrate_copies_the_house_rules_and_drops_nest():
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, ".archimate-svg"))
        old = os.path.join(t, ".archimate-svg", "huisregels.md")
        with open(old, "w", encoding="utf-8") as f:
            f.write(OLD_HOUSE_RULES)
        with open(os.path.join(t, "s.json"), "w", encoding="utf-8") as f:
            f.write(NEST_SPEC)
        dry = _run("--migrate", ".", cwd=t)
        assert dry.returncode == 1, dry.stdout + dry.stderr
        assert ("MIGRATE     ./.archimate-kit/house-rules.md: would write .archimate-svg/huisregels.md → "
                ".archimate-kit/house-rules.md, nesting-regels → notation-rules, genest → nested, "
                "relatie → relation, richting → direction, bron → source, waarom → rationale") in dry.stdout, dry.stdout
        assert "REVIEW      ./.archimate-svg/huisregels.md: the text mentions 'Tier D'" in dry.stdout
        assert not os.path.exists(os.path.join(t, ".archimate-kit")), "a dry run writes nothing"
        # the spec is checked against the house rules as converted, not yet written
        assert "does not validate" not in dry.stdout and ("REVIEW      ./s.json: 0.x drew x → c as nesting; "
                                                          "1.0 draws a line.") in dry.stdout, dry.stdout
        wet = _run("--migrate", ".", "--write", cwd=t)
        assert wet.returncode == 0, wet.stdout + wet.stderr
        assert wet.stdout.splitlines()[-1] == ("MIGRATE     read 1 spec and 1 house-rules file; "
                                               "2 rewritten, 0 errors"), wet.stdout
        new = open(os.path.join(t, ".archimate-kit", "house-rules.md"), encoding="utf-8").read()
        assert open(old, encoding="utf-8").read() == OLD_HOUSE_RULES, "the old file stays"
        assert "```json notation-rules\n{\n" in new and '"direction": "source"' in new, new
        assert '"policy": {"allow": ["standard", "tolerated", "deviation"], "warn": []}' in new, new
        assert "## Eigen nesting-rijen (Tier D)" in new, "the text stays"
        # the spec: _nest always goes; where 0.x drew it otherwise, a REVIEW line says so
        spec = open(os.path.join(t, "s.json"), encoding="utf-8").read()
        assert '{"from": "s", "to": "c", "type": "assignment"},' in spec, spec
        assert '{"from": "x", "to": "c", "type": "serving"}' in spec and "_nest" not in spec, spec
        assert ("REVIEW      ./s.json: 0.x drew x → c as nesting; 1.0 draws a line. Put 'c' in the "
                "`children` of 'x' (or the other way around) to nest it") in wet.stdout, wet.stdout
        # the new rules work, nothing warns any more, and a second run changes nothing
        check = _run(os.path.join(t, "s.json"), "--validate", cwd=t)
        assert check.returncode == 0 and check.stderr == "", check.stderr
        again = _run("--migrate", ".", cwd=t)
        assert again.returncode == 0 and "; 0 to rewrite, " in again.stdout, again.stdout


def _project(t, house_rules, spec=NEST_SPEC, newline="\n"):
    os.makedirs(os.path.join(t, ".archimate-svg"))
    with open(os.path.join(t, ".archimate-svg", "huisregels.md"), "w", encoding="utf-8", newline=newline) as f:
        f.write(house_rules)
    with open(os.path.join(t, "s.json"), "w", encoding="utf-8") as f:
        f.write(spec)


def test_migrate_drops_keys_the_new_block_refuses_and_keeps_the_project_working():
    rules = OLD_HOUSE_RULES.replace('"waarom": "platform"', '"remark": "x", "conformance": "standard"')
    with tempfile.TemporaryDirectory() as t:
        _project(t, rules)
        # the 0.x house rules are not read: the nesting their row allows fails
        assert _run("s.json", "--validate", cwd=t).returncode == 2
        wet = _run("--migrate", ".", "--write", cwd=t)
        assert wet.returncode == 0, wet.stdout + wet.stderr
        assert "row 1: dropped the key 'remark'" in wet.stdout, wet.stdout
        assert "row 1: dropped the key 'conformance'" in wet.stdout, wet.stdout
        new = open(os.path.join(t, ".archimate-kit", "house-rules.md"), encoding="utf-8").read()
        assert "remark" not in new and "conformance" not in new, new
        check = _run("s.json", "--validate", cwd=t)
        assert check.returncode == 0, check.stderr


def test_migrate_rewrites_the_direction_doel_to_target():
    # the second 0.x direction value: `doel` becomes `target`, as `bron` becomes `source`
    rules = ('```json nesting-regels\n[{"container": ["Business_Actor"], "genest": ["Application_Component"], '
             '"relatie": "serving", "richting": "doel"}]\n```\n')
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, "p1", ".archimate-kit"))
        with open(os.path.join(t, "p1", ".archimate-kit", "house-rules.md"), "w", encoding="utf-8") as f:
            f.write("# House rules\n\n" + rules)
        dry = _run("--migrate", "p1", cwd=t)
        assert dry.returncode == 1, dry.stdout + dry.stderr
        assert ("MIGRATE     p1/.archimate-kit/house-rules.md: would rewrite nesting-regels → notation-rules, "
                "genest → nested, relatie → relation, richting → direction, doel → target") in dry.stdout, dry.stdout
        assert '"direction": "target"' in dry.stdout, dry.stdout


def test_migrate_refuses_a_block_it_cannot_convert():
    rules = OLD_HOUSE_RULES.replace('"relatie": "assignment"', '"relatie": "hosts"')
    with tempfile.TemporaryDirectory() as t:
        _project(t, rules)
        wet = _run("--migrate", ".", "--write", cwd=t)
        assert wet.returncode == 2, wet.stdout + wet.stderr
        assert "the converted block is not valid: notation-rules.nesting[0]: unknown relationship type 'hosts'" in wet.stderr, wet.stderr
        assert not os.path.exists(os.path.join(t, ".archimate-kit", "house-rules.md"))


def test_migrate_keeps_crlf_line_endings():
    with tempfile.TemporaryDirectory() as t:
        _project(t, OLD_HOUSE_RULES, newline="\r\n")
        wet = _run("--migrate", ".", "--write", cwd=t)
        assert wet.returncode == 0, wet.stdout + wet.stderr
        with open(os.path.join(t, ".archimate-kit", "house-rules.md"), "rb") as f:
            new = f.read()
        assert b"```json notation-rules\r\n{\r\n" in new and b"nesting-regels" not in new, new
        assert b"\n" not in new.replace(b"\r\n", b""), "no bare LF"
        check = _run("s.json", "--validate", cwd=t)
        assert "nesting-regels → notation-rules" not in check.stderr, check.stderr


def test_a_malformed_spec_with_nest_does_not_stop_the_run():
    bad = ('{"title": "t", "elements": [{"id": "a", "type": "Application_Component", "label": "A"}], '
           '"relations": [{"from": ["a"], "to": "a", "type": "serving", "_nest": true}]}')
    junk = ('{"title": "t", "elements": [{"id": "a", "type": "Application_Component", "label": "A"}], '
            '"relations": [{"from": "a", "to": "a", "type": "serving", "_nest": true}, "junk"]}')
    with tempfile.TemporaryDirectory() as t:
        _project(t, OLD_HOUSE_RULES)
        for name, text in (("bad.json", bad), ("junk.json", junk)):
            with open(os.path.join(t, name), "w", encoding="utf-8") as f:
                f.write(text)
        dry = _run("--migrate", ".", cwd=t)
        assert "Traceback" not in dry.stderr, dry.stderr
        assert dry.returncode == 1, dry.stdout + dry.stderr
        assert "REVIEW      ./bad.json: dropped _nest unchecked: the spec does not validate" in dry.stdout, dry.stdout
        assert "REVIEW      ./junk.json: dropped _nest unchecked: the spec does not validate" in dry.stdout, dry.stdout
        assert "read 3 specs and 1 house-rules file" in dry.stdout, dry.stdout


def test_migrate_refuses_a_file_with_both_blocks():
    """A house-rules file with a 0.x block next to a notation-rules block: two
    notation-rules blocks would make every later run fail, so exit 2 and
    nothing written."""
    both = OLD_HOUSE_RULES + '\n```json notation-rules\n{"nesting": []}\n```\n'
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, ".archimate-kit"))
        path = os.path.join(t, ".archimate-kit", "house-rules.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(both)
        wet = _run("--migrate", ".", "--write", cwd=t)
        assert wet.returncode == 2, wet.stdout + wet.stderr
        assert ("ERROR       ./.archimate-kit/house-rules.md: both a nesting-regels and a notation-rules "
                "block; merge them first") in wet.stderr, wet.stderr
        assert open(path, encoding="utf-8").read() == both, "nothing written"


def test_a_named_spec_is_checked_against_the_0x_house_rules_above_it():
    """`--migrate sub/s.json`, the command the hint names, with the 0.x house
    rules in a parent folder: the spec is checked against them as --migrate
    would convert them, and a REVIEW line names the folder to convert."""
    with tempfile.TemporaryDirectory() as t:
        _project(t, OLD_HOUSE_RULES)
        os.makedirs(os.path.join(t, "sub"))
        os.replace(os.path.join(t, "s.json"), os.path.join(t, "sub", "s.json"))
        sub = os.path.join(t, "sub")
        t = os.path.realpath(t)                 # the folder as the script sees it
        dry = _run("--migrate", "s.json", cwd=sub)
        assert dry.returncode == 1, dry.stdout + dry.stderr
        assert "does not validate" not in dry.stdout, dry.stdout
        assert "REVIEW      s.json: 0.x drew x → c as nesting; 1.0 draws a line." in dry.stdout, dry.stdout
        assert ("REVIEW      s.json: checked against the house rules in "
                f"{os.path.join(t, '.archimate-svg', 'huisregels.md')} as --migrate would convert them; "
                f"convert that file too: archimate-view.py --migrate {t} --write") in dry.stdout, dry.stdout
        assert not os.path.exists(os.path.join(t, ".archimate-kit")), "only the named spec is written"


def test_drop_member_keeps_the_layout():
    assert M._drop_member('{"a": 1, "_nest": true, "b": 2}', 9, 22) == '{"a": 1, "b": 2}'
    text = '{\n  "a": 1,\n  "_nest": true\n}'
    start = text.index('"_nest"')
    assert M._drop_member(text, start, start + len('"_nest": true')) == '{\n  "a": 1\n}'


OLD_EMBED = ("# Note\n\nText `<!-- archimate-svg: x -->` in prose.\n\n"
             "<!-- archimate-svg: diagram -->\nIntroduction.\n\n> Legende van de stereotype-iconen (Goal): …\n"
             "<!-- /archimate-svg: diagram -->\n\nAfter the block.\n")


def test_migrate_rewrites_the_embed_markers_in_markdown():
    """In *.md only the two marker lines change; the content of the
    block stays, with a REVIEW line; a skill copy is skipped."""
    new_markers = (OLD_EMBED.replace("<!-- archimate-svg: diagram -->", "<!-- archimate-kit: diagram -->")
                   .replace("<!-- /archimate-svg: diagram -->", "<!-- /archimate-kit: diagram -->")
                   .replace("`<!-- archimate-svg: x -->`", "`<!-- archimate-kit: x -->`"))
    new_text, changes, notes = M.migrate_markdown_text(OLD_EMBED)
    assert new_text == new_markers and changes == [("archimate-svg", "archimate-kit")], (new_text, changes)
    # `<!-- archimate-svg: x -->` quoted in prose has no closing marker: no block, no REVIEW line
    assert notes == ["block diagram: the content is still the old output; run --view and --embed again "
                     "to refresh it"], notes
    assert M.migrate_markdown_text(new_text) == (new_text, [], [])
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(os.path.join(t, "notes"))
        os.makedirs(os.path.join(t, "skill-copy"))
        for rel in ("notes/target.md", "skill-copy/procedure.md"):
            with open(os.path.join(t, rel), "w", encoding="utf-8") as f:
                f.write(OLD_EMBED)
        with open(os.path.join(t, "skill-copy", "SKILL.md"), "w", encoding="utf-8") as f:
            f.write("# skill\n")
        with open(os.path.join(t, "notes", "binary.md"), "wb") as f:
            f.write(b"\xff\xfe<!-- archimate-svg: y -->")
        dry = _run("--migrate", ".", cwd=t)
        assert dry.returncode == 1, dry.stdout + dry.stderr
        assert "MIGRATE     ./notes/target.md: would rewrite archimate-svg → archimate-kit" in dry.stdout, dry.stdout
        assert "REVIEW      ./notes/target.md: block diagram: the content is still the old output" in dry.stdout
        assert "skill-copy" not in dry.stdout, dry.stdout
        assert dry.stdout.splitlines()[-1] == ("MIGRATE     read 0 specs and 1 Markdown file; 1 to rewrite, "
                                               "0 errors. Write them with --write."), dry.stdout
        # `.MD` is Markdown too, named or in a folder, never a spec
        with open(os.path.join(t, "Note.MD"), "w", encoding="utf-8") as f:
            f.write(OLD_EMBED)
        named = _run("--migrate", "Note.MD", cwd=t)
        assert named.returncode == 1 and named.stderr == "", named.stdout + named.stderr
        assert "MIGRATE     Note.MD: would rewrite archimate-svg → archimate-kit" in named.stdout, named.stdout
        os.remove(os.path.join(t, "Note.MD"))
        wet = _run("--migrate", ".", "--write", cwd=t)
        assert wet.returncode == 0 and "MIGRATE     ./notes/target.md: rewrote archimate-svg → archimate-kit" \
            in wet.stdout, wet.stdout
        assert open(os.path.join(t, "notes", "target.md"), encoding="utf-8").read() == new_markers
        assert open(os.path.join(t, "skill-copy", "procedure.md"), encoding="utf-8").read() == OLD_EMBED
        named = _run("--migrate", os.path.join("skill-copy", "procedure.md"), cwd=t)
        assert named.returncode == 1 and "would rewrite archimate-svg → archimate-kit" in named.stdout, named.stdout
        assert _run("--migrate", ".", cwd=t).returncode == 0


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
