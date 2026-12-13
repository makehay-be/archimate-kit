#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# SPDX-FileCopyrightText: 2026 Make Hay BV
"""test_metrics_hook.py — regression test for the measurement hook
(`ARCHIMATE_METRICS_LOG`, `ARCHIMATE_RUN`; the variable of 0.x is not read).

Why this exists: the hook is inert as long as `ARCHIMATE_METRICS_LOG` is missing,
and a write error must never break a run. Since the measurement harness
(`benchmarks/harness.py`) was added, there is also the optional field `run`,
from `ARCHIMATE_RUN`: right after `spec`, only if the variable is set and not
empty. This test guards that field and the existing behavior around it. All
calls run as a subprocess with an explicitly built environment, because the
surrounding session may have set `ARCHIMATE_METRICS_LOG` itself.

    python3 tests/test_metrics_hook.py

Exit 0 = the hook does what the spec says.
"""
import json
import os
import subprocess
import sys
import tempfile

from paths import REPO, SKILL, TESTDATA, SCRIPTS as HERE  # noqa: E402,F401
GENERATOR = os.path.join(HERE, "archimate-view.py")
CHECKER = (os.path.join(HERE, "archimate-view.py"), "--check-geometry")
SPEC = os.path.join(SKILL, "references", "examples", "order-process.json")


def _environment(**extra):
    """Return this test's environment without any `ARCHIMATE_*`, plus
    whatever is requested."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("ARCHIMATE_")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(extra)
    return env


def _command(script, args):
    """`script` is a path, or (path, mode flag) for a mode of archimate-view.py."""
    if isinstance(script, tuple):
        return [sys.executable, script[0], *args, *script[1:]]
    return [sys.executable, script, *args]


def _run(script, args, env, cwd):
    return subprocess.run(_command(script, args), cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=120)


def _lines(log_path):
    with open(log_path, encoding="utf-8") as f:
        return [json.loads(r) for r in f.read().splitlines() if r.strip()]


def test_without_variables_no_file():
    with tempfile.TemporaryDirectory() as t:
        result = _run(CHECKER, [SPEC], _environment(), t)
        assert result.returncode == 0 or result.returncode == 1, result.stderr
        assert os.listdir(t) == [], f"something was created after all: {os.listdir(t)}"


def test_measurement_alone_gives_no_run():
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "m.log")
        result = _run(CHECKER, [SPEC], _environment(ARCHIMATE_METRICS_LOG=log), t)
        assert result.returncode in (0, 1), result.stderr
        assert result.stderr == "", result.stderr
        lines = _lines(log)
        assert len(lines) == 1
        assert "run" not in lines[0]
        # the shape: `time`, `kind`, `spec`, then the counts
        assert list(lines[0])[:4] == ["time", "kind", "spec", "total"]
        assert lines[0]["kind"] == "check-geometry" and lines[0]["total"] == 0
        with open(log, encoding="utf-8") as f:
            raw = f.read()
        assert '"kind": "check-geometry", "spec": "order-process.json", "total": 0,' in raw


def test_both_variables_put_run_right_after_spec():
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "m.log")
        env = _environment(ARCHIMATE_METRICS_LOG=log, ARCHIMATE_RUN="r1")
        _run(CHECKER, [SPEC], env, t)
        _run(GENERATOR, [SPEC, "--validate"], env, t)
        _run(GENERATOR, [SPEC, "--measure"], env, t)
        _run(GENERATOR, [SPEC, "--legend"], env, t)
        _run(GENERATOR, [SPEC, "--plantuml"], env, t)
        _run(GENERATOR, [SPEC, os.path.join(t, "out.svg")], env, t)
        _run(GENERATOR, [SPEC, "--check-nesting"], env, t)
        _run(GENERATOR, [SPEC, os.path.join(t, "out.drawio"), "--drawio"], env, t)
        _run(GENERATOR, [SPEC, os.path.join(t, "out.archimate"), "--archi"], env, t)
        lines = _lines(log)
        assert [r["kind"] for r in lines] == [
            "check-geometry", "validate", "measure", "legend", "plantuml", "render",
            "check-nesting", "drawio", "archi"]
        for r in lines:
            assert list(r)[:4] == ["time", "kind", "spec", "run"], list(r)
            assert r["run"] == "r1" and r["spec"] == "order-process.json"
        assert list(lines[0])[4:] == ["total", "segments", "crossings", "lines_through_box",
                                      "overlaps", "in_header_band", "outside_parent",
                                      "labels_on_arrow", "labels_on_box", "detached_ends",
                                      "close_parallels"], list(lines[0])
        assert list(lines[1])[4:] == ["elements", "relations", "nestings", "lines",
                                      "bent_lines", "label_warnings"], list(lines[1])
        assert list(lines[5])[4:] == ["width", "height", "elements", "nestings", "lines",
                                      "to_file"], list(lines[5])
        assert list(lines[6])[4:] == ["nesting_open", "nesting_as_line"], list(lines[6])
        assert lines[0]["total"] == 0 and lines[5]["to_file"] is True
        with open(log, encoding="utf-8") as f:
            first = f.readline()
        assert '"kind": "check-geometry", "spec": "order-process.json", "run": "r1", "total": 0,' in first


def test_run_alone_creates_no_file():
    with tempfile.TemporaryDirectory() as t:
        without_run = _run(GENERATOR, [SPEC, "--validate"], _environment(), t)
        with_run = _run(GENERATOR, [SPEC, "--validate"], _environment(ARCHIMATE_RUN="r1"), t)
        assert os.listdir(t) == [], f"something was created after all: {os.listdir(t)}"
        assert (with_run.returncode, with_run.stdout, with_run.stderr) == \
            (without_run.returncode, without_run.stdout, without_run.stderr)


def test_empty_run_gives_no_field():
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "m.log")
        _run(CHECKER, [SPEC], _environment(ARCHIMATE_METRICS_LOG=log, ARCHIMATE_RUN=""), t)
        lines = _lines(log)
        assert len(lines) == 1 and "run" not in lines[0]


def test_unwritable_path_gives_normal_output():
    with tempfile.TemporaryDirectory() as t:
        unreachable = os.path.join(t, "missing", "m.log")
        normal = _run(CHECKER, [SPEC], _environment(), t)
        broken = _run(CHECKER, [SPEC],
                      _environment(ARCHIMATE_METRICS_LOG=unreachable, ARCHIMATE_RUN="r1"), t)
        assert broken.returncode == normal.returncode
        assert broken.stdout == normal.stdout and broken.stderr == normal.stderr
        assert not os.path.exists(unreachable)
        # also for the generator: exit 0 and the same output
        g1 = _run(GENERATOR, [SPEC, "--validate"], _environment(), t)
        g2 = _run(GENERATOR, [SPEC, "--validate"],
                    _environment(ARCHIMATE_METRICS_LOG=unreachable), t)
        assert g2.returncode == 0 and (g2.stdout, g2.stderr) == (g1.stdout, g1.stderr)


def test_the_0x_variable_is_not_read():
    """Since 1.0 only ARCHIMATE_METRICS_LOG switches the hook on; the name of
    0.x writes nothing and prints nothing."""
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "m.log")
        result = _run(GENERATOR, [SPEC, os.path.join(t, "out.svg"), "--chain", "--no-png"],
                      _environment(ARCHIMATE_METING=log), t)
        assert result.returncode == 0, result.stderr
        assert result.stderr == "" and not os.path.exists(log), result.stderr


def test_the_new_name_ignores_the_0x_one():
    with tempfile.TemporaryDirectory() as t:
        new, old = os.path.join(t, "new.log"), os.path.join(t, "old.log")
        result = _run(CHECKER, [SPEC], _environment(ARCHIMATE_METRICS_LOG=new,
                                                    ARCHIMATE_METING=old), t)
        assert result.stderr == "", result.stderr
        assert len(_lines(new)) == 1 and not os.path.exists(old)


def test_the_migrate_table_maps_every_old_log_key():
    """The old Dutch keys and kinds of a log line map to the new ones in
    `metrics_log` of data/migrate-0x.json: an old line, mapped, has exactly the
    keys of a new line of the same kind."""
    with open(os.path.join(HERE, "archimate_kit", "data", "migrate-0x.json"), encoding="utf-8") as f:
        mapping = json.load(f)["metrics_log"]
    old = {"tijd": "2026-01-01T00:00:00", "soort": "controle", "spec": "x.json", "totaal": 1,
           "segmenten": 9, "kruisingen": 1, "door_box": 0, "overlap": 0, "in_kopband": 0,
           "buiten_ouder": 0, "dekt_pijl": 0, "label_over": 0, "los_van_element": 0,
           "evenwijdig": 0}
    new = {mapping["keys"].get(k, k): v for k, v in old.items()}
    new["kind"] = mapping["kinds"].get(new["kind"], new["kind"])
    with tempfile.TemporaryDirectory() as t:
        log = os.path.join(t, "m.log")
        _run(CHECKER, [SPEC], _environment(ARCHIMATE_METRICS_LOG=log), t)
        assert list(new) == list(_lines(log)[0]), (list(new), list(_lines(log)[0]))
    assert new["kind"] == "check-geometry"
    assert set(mapping["kinds"].values()) <= {
        "render", "validate", "measure", "legend", "plantuml", "embed", "chain",
        "check-geometry", "check-nesting", "drawio", "archi", "migrate"}
    assert mapping["values"]["png"] == {"mislukt": "failed", "geen_rasterizer": "no_rasterizer",
                                        "overgeslagen": "skipped"}


def main():
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print(f"ok  {t.__name__}")
    print(f"{len(tests)} test(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
