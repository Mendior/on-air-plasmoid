# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The mutation harness gets the same treatment it hands out.

Everything here is fast — no gate runs. The slow proof (a mutated tree turns
the gate red) stays scripts/mutants.py's own job; what these tests pin is the
harness bookkeeping that a 20-minute run would otherwise discover late or,
worse, not at all: anchors that rotted, a mutant that fakes its kill through
the size ratchet, an expect field that points at a test which does not exist.
"""

import io
import json
import re
import sys
from pathlib import Path

from mutant_tree import TEST_THING, build, gone, run, verdicts
from mutant_tree import load as _harness

ROOT = Path(__file__).resolve().parent.parent
MUTANTS_DIR = ROOT / "tests" / "mutants"


def _all(mod):
    files = sorted(MUTANTS_DIR.glob("*.mut"))
    assert files, "no mutants found"
    return [mod.parse(f) for f in files]


def test_every_mutant_parses_whole():
    mod = _harness()
    for m in _all(mod):
        for field in ("summary", "history", "find", "replace", "expect"):
            assert getattr(m, field).strip(), f"{m.name}: empty {field}"
        assert m.target.is_file(), f"{m.name}: target missing: {m.target}"


def test_every_anchor_still_bites_exactly_once():
    """Anchor rot answered in a second, not after a 20-minute run.

    mutants.py reports a moved anchor as BROKEN at run time, which is honest
    but late. Here the same drift is a red unit test in the ordinary gate, in
    the same commit that moved the code out from under the anchor.

    A substitution can remove a neighbouring anchor or repeat text from
    elsewhere. Check the edit where it was made, then restore that one
    span in memory so all anchors are checked against the original text.
    """
    import os

    mod = _harness()
    active = os.environ.get("ONAIR_ACTIVE_MUTANT", "")
    mutants = _all(mod)
    sources = {}
    if active:
        edit = next((m for m in mutants if m.name == active), None)
        assert edit is not None, f"unknown mutant: {active}"
        pos = int(os.environ["ONAIR_MUTANT_OFFSET"])
        text = edit.target.read_text(encoding="utf-8")
        assert pos >= 0 and text.startswith(edit.replace, pos), active
        sources[edit.target] = text[:pos] + edit.find + text[pos + len(edit.replace) :]
    for m in mutants:
        if m.target not in sources:
            sources[m.target] = m.target.read_text(encoding="utf-8")
        hits = sources[m.target].count(m.find)
        assert hits == 1, (
            f"{m.name}: anchor found {hits} times in {m.target.name} — "
            "rewrite the mutant in the commit that moved the code"
        )


def test_overlapping_mutants_do_not_trip_the_anchor_check(tmp_path, monkeypatch):
    """The replacement may exist elsewhere and a neighbour may share the line."""
    from dataclasses import replace

    import pytest

    mod = _harness()
    model = _all(mod)[0]
    target = tmp_path / "sample"
    original = "music off\nmusic on\n"
    target.write_text(original)
    first = replace(model, name="first", target=target, find="on", replace="off")
    second = replace(model, name="second", target=target, find="music on")
    monkeypatch.setattr(mod, "REPO", tmp_path)
    monkeypatch.setattr(sys.modules[__name__], "_all", lambda _: [first, second])
    monkeypatch.setenv("ONAIR_ACTIVE_MUTANT", first.name)
    monkeypatch.setenv("ONAIR_MUTANT_OFFSET", str(original.index("on")))
    offset = mod.apply_to(first, tmp_path)
    assert target.read_text() == "music off\nmusic off\n"
    test_every_anchor_still_bites_exactly_once()
    assert offset == original.index("on")

    target.write_text("music off\nmusic xx\n")
    with pytest.raises(AssertionError):
        test_every_anchor_still_bites_exactly_once()
    target.write_text("music off\nmusic off\nmusic on\n")
    with pytest.raises(AssertionError):
        test_every_anchor_still_bites_exactly_once()


def test_gate_timeout_cannot_kill_a_mutant(tmp_path, monkeypatch):
    import subprocess

    mod = _harness()

    def expire(*args, **kwargs):
        raise subprocess.TimeoutExpired("gate", 900)

    monkeypatch.setattr(mod.subprocess, "run", expire)
    outcome, note = mod.run_gate(tmp_path, quick=True)
    assert outcome is None
    assert "timed out" in note

    def interrupted(*args, **kwargs):
        return subprocess.CompletedProcess("gate", -15, "", "")

    monkeypatch.setattr(mod.subprocess, "run", interrupted)
    outcome, note = mod.run_gate(tmp_path, quick=True)
    assert outcome is None
    assert "signal 15" in note


def test_an_interrupted_mutation_stops_before_the_score(monkeypatch, capsys):
    """A control may be green even when the next gate does not finish."""
    mod = _harness()
    first = _all(mod)[0]
    monkeypatch.setattr(sys, "argv", ["mutants.py", "--only", first.name])
    monkeypatch.setattr(mod, "_copy_tree", lambda tree: None)
    monkeypatch.setattr(mod, "apply_to", lambda m, tree: 0)
    for stop_at in ("", first.name):

        def gate(tree, quick, active="", offset=-1, stop=stop_at):
            if active:
                assert offset == 0
            return (None, "timed out") if active == stop else (True, "passed")

        monkeypatch.setattr(mod, "run_gate", gate)
        assert mod.main() == 2
        out = capsys.readouterr().out
        assert "INCOMPLETE" in out and "killed" not in out


def test_a_control_gate_drops_inherited_mutation_details(tmp_path, monkeypatch):
    mod = _harness()
    monkeypatch.setenv("ONAIR_ACTIVE_MUTANT", "stale")
    monkeypatch.setenv("ONAIR_MUTANT_OFFSET", "12")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    gate = scripts / "dev.sh"
    gate.write_text(
        '#!/bin/sh\nprintf "%s/%s" "$ONAIR_ACTIVE_MUTANT" "$ONAIR_MUTANT_OFFSET"\n'
    )
    gate.chmod(0o755)
    assert mod.run_gate(tmp_path, quick=True) == (True, "lint: exit 0 · /")
    assert mod.run_gate(tmp_path, quick=True, active="first", offset=0) == (
        True,
        "lint: exit 0 · first/0",
    )


def test_no_mutant_on_a_ratcheted_file_grows_it():
    """A mutant that adds net lines to a size-ratcheted file fakes its kill.

    Measured 2026-08-09: mutant 01 carried one extra line, main.qml stood
    exactly on its 9520-line ceiling, and the run reported "killed" — by
    test_the_two_big_files_do_not_grow, which knows nothing about metadata
    latches. A kill must come from a guard that understands the bug, so on
    these files a mutant may keep or shrink the line count, never raise it.
    """
    mod = _harness()
    ratchet = json.loads(
        (ROOT / "tests" / "ratchet.json").read_text(encoding="utf-8")
    )
    capped = {ROOT / rel for rel in ratchet["lines"]}
    for m in _all(mod):
        if m.target not in capped:
            continue
        grow = len(m.replace.splitlines()) - len(m.find.splitlines())
        assert grow <= 0, (
            f"{m.name}: replacement adds {grow} line(s) to {m.target.name}, "
            "which sits under a line-count ratchet — the size lock would fake "
            "this kill. Keep the substitution line-neutral."
        )


def test_apply_refuses_a_missing_or_ambiguous_anchor(tmp_path):
    mod = _harness()
    m = _all(mod)[0]
    rel = m.target.relative_to(ROOT)
    scratch = tmp_path / rel
    scratch.parent.mkdir(parents=True)

    scratch.write_text("nothing to see here", encoding="utf-8")
    err = mod.apply_to(m, tmp_path)
    assert err and "anchor not found" in err

    scratch.write_text(m.find + "\n" + m.find, encoding="utf-8")
    err = mod.apply_to(m, tmp_path)
    assert err and "not unique" in err


def test_gate_output_that_is_not_utf8_still_gets_a_verdict(tmp_path):
    """qmltestrunner prints a failed compare of two strings in Latin-1. A
    title with an Estonian letter in it ("Päiksepoolsel tänaval") then
    arrives as a byte no UTF-8 reader accepts, and the run ended in a
    UnicodeDecodeError where its verdict should have stood. Met on
    2026-11-12 with mutant 461, whose kill prints such a title.
    """
    mod = _harness()
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    gate = scripts / "dev.sh"
    gate.write_bytes(b"#!/bin/sh\nprintf 'Actual   (): P\\344iksepoolsel\\n'\n"
                     b"printf 'lint FAILED: qml tests\\n'\nexit 1\n")
    gate.chmod(0o755)
    green, note = mod.run_gate(tmp_path, quick=True)
    assert green is False
    assert "lint FAILED: qml tests" in note


def test_every_named_expectation_exists():
    """An expect field may describe a wish, but a PATH it names must be real.

    The suite's convention: mutants whose killer exists name it by path
    (03, 05, 06, 08a, 08b); mutants whose killer is still to be written say
    so in words. What must never happen is a path or test name that points
    at nothing — a survivor report would then print a diagnosis nobody can
    follow.
    """
    mod = _harness()
    for m in _all(mod):
        for rel in re.findall(r"tests/[\w./-]+\.(?:py|qml)", m.expect):
            assert (ROOT / rel).is_file(), f"{m.name}: expect names missing {rel}"
        for rel, fn in re.findall(r"(tests/[\w./-]+\.(?:py|qml))::(\w+)", m.expect):
            body = (ROOT / rel).read_text(encoding="utf-8")
            # QML tests declare `function test_x()`, python ones `def test_x(`.
            # The name check used to cover .py alone, so a mutant naming a QML
            # killer had only its FILE verified — rename the test and the
            # survivor report would point at nothing.
            decl = f"def {fn}(" if rel.endswith(".py") else f"function {fn}("
            assert decl in body, (
                f"{m.name}: expect names {rel}::{fn}, which is not defined there"
            )


def test_the_shards_cover_the_corpus_once_and_only_once():
    """The nightly run is split across jobs. A mutant in no shard is a guard
    nobody checks any more, and nothing would say so."""
    mutants = _harness()
    names = [p.name for p in sorted(MUTANTS_DIR.glob("*.mut"))]
    for n in (1, 2, 3):
        parts = [mutants.shard_of(names, "%d/%d" % (k, n)) for k in range(1, n + 1)]
        flat = [x for part in parts for x in part]
        assert sorted(flat) == names, "shards of %d lose or repeat a mutant" % n
        assert max(len(p) for p in parts) - min(len(p) for p in parts) <= 1
    assert mutants.shard_of(["a", "b", "c", "d", "e"], "2/2") == ["b", "d"]


def test_a_shard_spec_that_makes_no_sense_is_refused():
    import pytest

    mutants = _harness()
    for bad in ("0/2", "3/2", "2", "a/b", "1/0", "", "1/2/3", "-1/2"):
        with pytest.raises(SystemExit):
            mutants.shard_of(["a", "b"], bad)


def test_a_shard_is_not_blamed_for_survivors_it_never_ran(tmp_path, capsys, monkeypatch):
    """The documented survivors live in one shard or the other. A shard that
    did not run one of them must not announce it as newly covered."""
    mutants = _harness()
    monkeypatch.setattr(mutants, "REPO", tmp_path)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/mutants_baseline.json").write_text(
        json.dumps({"expected_survivors": {"other-shard": "covered in another shard"}}))
    rc = mutants._baseline_verdict(set(), set(), ran={"some-other-mutant"})
    out = capsys.readouterr().out
    assert rc == 0
    assert "Good news" not in out


# The --named run. Each test below builds its own few-line tree, so these
# spawn a handful of pytest processes and no gate.


def test_a_test_is_found_by_path_by_module_and_by_its_name(tmp_path, monkeypatch):
    mod, tree = build(tmp_path, monkeypatch, {})
    by_path = mod.named_tests(tree, "Killed by tests/test_thing.py.")
    by_module = mod.named_tests(tree, "Killed by tst_thing.")
    by_name = mod.named_tests(tree, "The check\n  test_double sees it.")
    assert by_path.files == ["tests/test_thing.py"]
    assert by_module.files == ["tests/qml/tst_thing.qml"]
    assert by_name.files == ["tests/test_thing.py"]
    assert by_name.tests == {"tests/test_thing.py": {"test_double"}}
    both = mod.named_tests(tree, "tst_thing::test_answer, and test_double.")
    assert both.files == ["tests/qml/tst_thing.qml", "tests/test_thing.py"]
    assert both.tests == {
        "tests/qml/tst_thing.qml": {"test_answer"},
        "tests/test_thing.py": {"test_double"},
    }
    assert both.missing == []


def test_a_name_that_leads_nowhere_is_not_the_same_as_naming_nothing(
    tmp_path, monkeypatch
):
    mod, tree = build(tmp_path, monkeypatch, {})
    lost = mod.named_tests(tree, "tests/test_thing.py::test_gone or tests/test_old.py")
    assert lost.files == ["tests/test_thing.py"]
    assert lost.missing == ["tests/test_old.py", "test_gone"]
    assert mod.named_tests(tree, "The lint rule in dev.sh.") == mod.Named([], {}, [])


def test_a_red_control_stops_before_any_mutant(tmp_path, monkeypatch, capsys):
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {"01-double": ("pkg/thing.py", "x * 2", "x * 3", "test_double")},
        files={"tests/test_thing.py": TEST_THING.replace("== 4", "== 5")},
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert code == 2
    assert "unmutated control RED" in out and "tests/test_thing.py" in out
    assert verdicts(out) == {}


def test_a_mutant_that_names_no_test_has_a_lint_control(tmp_path, monkeypatch, capsys):
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {"01-name": ("pkg/thing.py", '"thing"', '"other"', "The lint rule.")},
        files={"scripts/dev.sh": "#!/bin/sh\necho 'lint FAILED'\nexit 1\n"},
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert code == 2
    assert "unmutated control RED" in out and "dev.sh lint" in out
    assert verdicts(out) == {}


def test_a_named_run_kills_and_names_the_survivor(tmp_path, monkeypatch, capsys):
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-double": ("pkg/thing.py", "x * 2", "x * 3", "test_double"),
            "02-name": ("pkg/thing.py", '"thing"', '"other"', "tst_thing"),
            "03-lint": ("pkg/thing.py", '"thing"', '"x"', "The lint rule."),
            "04-xfail": ("pkg/thing.py", "SLEEP = 0", "SLEEP = 1", "test_xf"),
        },
        files={
            "tests/test_thing.py": TEST_THING
            + "\n\n@pytest.mark.xfail\ndef test_xf():\n    assert False\n"
        },
    )
    code, out = run(mod, monkeypatch, capsys, "--named", "--jobs", "2")
    assert verdicts(out) == {
        "01-double": "killed",
        "02-name": "SURVIVED",
        "03-lint": "killed",
        "04-xfail": "SURVIVED",
    }
    assert code == 1
    assert "2/4 killed" in out


def test_a_timeout_is_not_a_kill_and_the_rest_still_run(tmp_path, monkeypatch, capsys):
    pid = tmp_path / "child.pid"
    waits = """

def test_waits():
    if thing.SLEEP:
        child = subprocess.Popen(["sleep", str(thing.SLEEP)])
        pathlib.Path(%r).write_text(str(child.pid))
        child.wait()
""" % str(pid)
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-hang": ("pkg/thing.py", "SLEEP = 0", "SLEEP = 120", "test_waits"),
            "02-double": ("pkg/thing.py", "x * 2", "x * 3", "test_double"),
        },
        files={"tests/test_thing.py": TEST_THING + waits},
    )
    monkeypatch.setattr(mod, "NAMED_TIMEOUT", 8, raising=False)
    code, out = run(mod, monkeypatch, capsys, "--named", "--jobs", "1")
    assert verdicts(out) == {"01-hang": "INCOMPLETE", "02-double": "killed"}
    assert "timed out" in out and "1/1 killed" in out
    assert code == 2
    # What the test started goes with it, or a long run fills up with strays.
    assert gone(int(pid.read_text()))


def test_a_skipped_named_test_is_neither_a_kill_nor_a_survivor(
    tmp_path, monkeypatch, capsys
):
    skipped = """

@pytest.mark.skipif(True, reason="needs yt-dlp")
def test_name():
    assert thing.NAME == "thing"
"""
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-name": ("pkg/thing.py", '"thing"', '"other"', "test_name"),
            "02-name": ("pkg/thing.py", '"thing"', '"x"', "tests/test_needs.py"),
        },
        files={
            "tests/test_thing.py": TEST_THING + skipped,
            "tests/test_needs.py": "import pytest\n\n"
            'pytest.importorskip("no_such_module_here")\n\n\n'
            "def test_x():\n    pass\n",
        },
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert verdicts(out) == {"01-name": "NOT LOOKED AT", "02-name": "NOT LOOKED AT"}
    assert code == 0
    assert "2 not looked at" in out
    assert "tests/test_thing.py::test_name" in out and "tests/test_needs.py" in out


def test_a_missing_runner_or_test_is_incomplete_not_a_kill(
    tmp_path, monkeypatch, capsys
):
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-qml": ("pkg/thing.js", '"pass"', '"fail"', "tst_thing"),
            "02-gone": (
                "pkg/thing.py",
                '"thing"',
                '"x"',
                "tests/test_thing.py::test_gone",
            ),
        },
    )
    monkeypatch.setattr(mod, "QML_RUNNER", str(tmp_path / "nowhere"), raising=False)
    code, out = run(mod, monkeypatch, capsys, "--named", "--trust-green")
    assert verdicts(out) == {"01-qml": "INCOMPLETE", "02-gone": "INCOMPLETE"}
    assert "is not installed" in out and "test_gone" in out
    assert code == 2
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert code == 2
    assert "unmutated control INCOMPLETE" in out
    assert verdicts(out) == {}


def test_a_qml_verdict_comes_from_the_runners_own_lines(tmp_path, monkeypatch, capsys):
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-fail": ("pkg/thing.js", '"pass"', '"fail"', "tst_thing::test_answer"),
            "02-load": ("pkg/thing.js", '"pass"', '"compile"', "tst_thing"),
            "03-skip": ("pkg/thing.js", '"pass"', '"skip"', "tst_thing::test_answer"),
            "04-crash": ("pkg/thing.js", '"pass"', '"crash"', "tst_thing"),
            "05-same": ("pkg/thing.js", "= 42", "= 43", "tst_thing"),
        },
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert verdicts(out) == {
        "01-fail": "killed",
        "02-load": "killed",
        "03-skip": "NOT LOOKED AT",
        "04-crash": "INCOMPLETE",
        "05-same": "SURVIVED",
    }
    assert "no longer loads" in out
    assert code == 2


def test_the_clock_zones_come_from_the_gate():
    line = next(
        text
        for text in (ROOT / "scripts" / "dev.sh").read_text().splitlines()
        if "for zone in" in text
    )
    zones = tuple(line.split(" in ", 1)[1].split(";")[0].split())
    assert zones
    assert _harness().clock_zones(ROOT) == ("tests/qml/tst_alarmlogic.qml", zones)


def test_a_clock_change_test_runs_in_the_gates_zones(tmp_path, monkeypatch, capsys):
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {"01-zone": ("pkg/thing.js", '"pass"', '"zone"', "tst_thing::test_answer")},
        files={
            "scripts/dev.sh": "#!/bin/sh\n"
            "for zone in Zone/One Zone/Two; do :; done  # -input "
            "tests/qml/tst_thing.qml\n"
        },
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert verdicts(out) == {"01-zone": "killed"}
    assert code == 0


def test_named_shards_judge_every_mutant_exactly_once(tmp_path, monkeypatch, capsys):
    names = ["0%d-m" % i for i in range(1, 6)]
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            name: ("pkg/thing.py", "x * 2", "x * %d" % (i + 3), "test_double")
            for i, name in enumerate(names)
        },
    )
    seen = []
    for spec in ("1/2", "2/2"):
        code, out = run(
            mod, monkeypatch, capsys, "--named", "--trust-green", "--shard", spec
        )
        assert code == 0
        seen += list(verdicts(out))
    assert sorted(seen) == names


def test_flags_that_would_be_ignored_are_refused(tmp_path, monkeypatch, capsys):
    import pytest

    mutant = {"01-name": ("pkg/thing.py", '"thing"', '"other"', "test_double")}
    mod, _ = build(tmp_path, monkeypatch, mutant)
    for args in (["--named", "--quick"], ["--jobs", "4"], ["--named", "--jobs", "0"]):
        with pytest.raises(SystemExit):
            run(mod, monkeypatch, capsys, *args)


def test_the_full_gate_may_take_45_minutes(tmp_path, monkeypatch):
    import subprocess

    mod = _harness()
    seen = {}

    def fake(cmd, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(cmd, 0, "check OK", "")

    monkeypatch.setattr(mod.subprocess, "run", fake)
    mod.run_gate(tmp_path, quick=False)
    assert seen["timeout"] == 2700


def test_a_temp_folder_that_will_not_go_does_not_end_the_run(
    tmp_path, monkeypatch, capsys
):
    """A nightly run ended on "Directory not empty" while it was clearing up
    after a mutant, and every mutant after it went unjudged."""
    import errno
    import os

    import pytest

    mod, _ = build(
        tmp_path,
        monkeypatch,
        {"01-name": ("pkg/thing.py", '"thing"', '"other"', "test_double")},
    )
    real = os.rmdir

    def stubborn(path, *args, **kwargs):
        if os.path.basename(os.fspath(path)) == "tree":
            raise OSError(errno.ENOTEMPTY, "Directory not empty")
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os, "rmdir", stubborn)
    try:
        code, out = run(mod, monkeypatch, capsys, "--quick")
    except OSError as err:
        pytest.fail("the run ended while clearing up: %s" % err)
    assert code == 0 and "1/1 killed" in out


HARNESS = """

QML = '''
function test_inner() {}
'''


def test_wrapper():
    assert thing.NAME == "thing"
"""


def test_a_function_inside_a_harness_is_not_waited_for_on_its_own(
    tmp_path, monkeypatch, capsys
):
    """pytest reports the function that runs a QML harness, never the ones the
    harness holds."""
    both = "tests/test_thing.py::test_wrapper, in test_inner."
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-inner": ("pkg/thing.py", "SLEEP = 0", "SLEEP = 1", "test_inner"),
            "02-both": ("pkg/thing.py", "SLEEP = 0", "SLEEP = 1", both),
            "03-caught": ("pkg/thing.py", '"thing"', '"other"', both),
        },
        files={"tests/test_thing.py": TEST_THING + HARNESS},
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert verdicts(out) == {
        "01-inner": "SURVIVED",
        "02-both": "SURVIVED",
        "03-caught": "killed",
    }
    assert "not the test it names" not in out
    assert code == 1


def test_a_skipped_test_is_seen_when_it_is_named_like_its_file(
    tmp_path, monkeypatch, capsys
):
    skipped = """

@pytest.mark.skipif(True, reason="needs ffmpeg")
def test_thing():
    assert thing.NAME == "thing"
"""
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-name": (
                "pkg/thing.py",
                '"thing"',
                '"other"',
                "tests/test_thing.py::test_thing.",
            )
        },
        files={"tests/test_thing.py": TEST_THING + skipped},
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert verdicts(out) == {"01-name": "NOT LOOKED AT"}
    assert code == 0


def test_a_test_file_that_does_not_parse_is_a_control_line(
    tmp_path, monkeypatch, capsys
):
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {"01-double": ("pkg/thing.py", "x * 2", "x * 3", "tests/test_thing.py")},
        files={"tests/test_thing.py": "def test_broken(:\n"},
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert code == 2
    assert "unmutated control INCOMPLETE  tests/test_thing.py" in out


def _span(log, name, before=""):
    """A test file that writes down when its run began and ended."""
    return """import pathlib
import time


def test_span_%s():
%s    log = pathlib.Path(%r)
    with log.open("a") as out:
        out.write("+%s\\n")
    time.sleep(0.6)
    with log.open("a") as out:
        out.write("-%s\\n")
""" % (name, before, str(log), name, name)


def _beside(log, name):
    """The runs that were going on while one of `name` was."""
    going, met = [], []
    for line in log.read_text().split():
        sign, who = line[0], line[1:]
        if sign == "-":
            going.remove(who)
            continue
        if who == name:
            met += going
        elif name in going:
            met.append(who)
        going.append(who)
    return met


def _spans(tmp_path, monkeypatch, busy):
    """Six survivors, two on each of three files; `busy` is the third file."""
    log = tmp_path / "spans"
    mutants = {
        "%02d-%s" % (i, name): (
            "pkg/thing.py",
            "SLEEP = 0",
            "SLEEP = %d" % i,
            "tests/test_%s.py" % name,
        )
        for i, name in enumerate(("a", "a", "b", "b", "busy", "busy"), 1)
    }
    files = {
        "tests/test_a.py": _span(log, "a"),
        "tests/test_b.py": _span(log, "b"),
        "tests/test_busy.py": busy(log),
    }
    mod, _ = build(tmp_path, monkeypatch, mutants, files=files)
    return mod, log


def test_a_listed_load_sensitive_file_never_shares_the_machine(
    tmp_path, monkeypatch, capsys
):
    mod, log = _spans(tmp_path, monkeypatch, lambda log: _span(log, "busy"))
    listed = frozenset({"tests/test_busy.py"})
    monkeypatch.setattr(mod, "LOAD_SENSITIVE", listed, raising=False)
    code, out = run(mod, monkeypatch, capsys, "--named", "--jobs", "4")
    assert set(verdicts(out).values()) == {"SURVIVED"} and len(verdicts(out)) == 6
    assert log.read_text().count("+busy") == 3
    assert _beside(log, "busy") == []
    assert code == 1


def test_a_file_that_is_red_only_beside_others_is_run_on_its_own(
    tmp_path, monkeypatch, capsys
):
    """One timing test lost to fifteen other runs, and no mutant was judged."""
    once = (
        "    flag = pathlib.Path(%r)\n"
        "    if not flag.exists():\n"
        "        flag.write_text('')\n"
        "        raise AssertionError('a busy machine')\n"
    ) % str(tmp_path / "seen")
    mod, log = _spans(tmp_path, monkeypatch, lambda log: _span(log, "busy", once))
    code, out = run(mod, monkeypatch, capsys, "--named", "--jobs", "4")
    assert "load sensitive: tests/test_busy.py" in out
    assert "unmutated control RED" not in out
    assert set(verdicts(out).values()) == {"SURVIVED"} and len(verdicts(out)) == 6
    # The first run failed before it wrote anything: these are the ones after.
    assert log.read_text().count("+busy") == 3
    assert _beside(log, "busy") == []
    assert code == 1


def test_a_red_file_ends_the_control_before_the_lint_pass(
    tmp_path, monkeypatch, capsys
):
    ran = tmp_path / "gate-ran"
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-double": ("pkg/thing.py", "x * 2", "x * 3", "test_double"),
            "02-lint": ("pkg/thing.py", '"thing"', '"x"', "The lint rule."),
        },
        files={
            "scripts/dev.sh": "#!/bin/sh\ntouch '%s'\necho 'lint OK'\n" % ran,
            "tests/test_thing.py": TEST_THING.replace("== 4", "== 5"),
        },
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert code == 2 and verdicts(out) == {}
    assert not ran.exists()


def test_a_kill_by_a_test_it_does_not_name_is_looked_at_again(
    tmp_path, monkeypatch, capsys
):
    """With -x a flaky test ahead of the named one reads as a kill."""
    stray = """import os


def test_stray():
    flag = pathlib.Path(%r)
    if os.environ.get("ONAIR_ACTIVE_MUTANT") and not flag.exists():
        flag.write_text("")
        raise AssertionError("a busy machine")


def test_name():
    assert thing.NAME == "thing"


def test_double""" % str(tmp_path / "stray")
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-flake": ("pkg/thing.py", "SLEEP = 0", "SLEEP = 1", "test_double"),
            "02-other": ("pkg/thing.py", '"thing"', '"other"', "test_double"),
        },
        files={"tests/test_thing.py": TEST_THING.replace("def test_double", stray)},
    )
    code, out = run(mod, monkeypatch, capsys, "--named", "--jobs", "1")
    assert verdicts(out) == {"01-flake": "SURVIVED", "02-other": "killed"}
    assert out.count("running it again on its own") == 2
    assert "tests/test_thing.py::test_name (not the test it names)" in out
    assert code == 1


def test_nothing_a_named_test_started_outlives_its_run(tmp_path, monkeypatch, capsys):
    pid = tmp_path / "stray.pid"
    leaves = """

def test_leaves():
    child = subprocess.Popen(["sleep", "60"])
    pathlib.Path(%r).write_text(str(child.pid))
""" % str(pid)
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {"01-double": ("pkg/thing.py", "x * 2", "x * 3", "test_double")},
        files={"tests/test_thing.py": TEST_THING + leaves},
    )
    code, _ = run(mod, monkeypatch, capsys, "--named")
    assert code == 0
    assert gone(int(pid.read_text()))


def test_the_header_and_the_control_are_out_before_the_mutants_run(
    tmp_path, monkeypatch
):
    """A job killed at its time limit keeps only what it had already flushed."""

    class Piped(io.StringIO):
        sent = ""

        def flush(self):
            self.sent = self.getvalue()

    mod, _ = build(
        tmp_path,
        monkeypatch,
        {"01-double": ("pkg/thing.py", "x * 2", "x * 3", "test_double")},
    )
    out, seen, real = Piped(), [], mod._run_file

    def spy(*args, **kwargs):
        seen.append(out.sent)
        return real(*args, **kwargs)

    monkeypatch.setattr(mod, "_run_file", spy)
    monkeypatch.setattr(sys, "argv", ["mutants.py", "--named"])
    monkeypatch.setattr(sys, "stdout", out)
    assert mod.main() == 0
    assert "Running 1 mutant(s)" in seen[0]
    assert "unmutated control: 1 test file(s) green" in seen[1]


def test_a_file_named_as_a_whole_names_every_test_in_it(tmp_path, monkeypatch, capsys):
    expect = "test_double, and tests/qml/tst_thing.qml."
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {"01-answer": ("pkg/thing.js", '"pass"', '"fail"', expect)},
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert verdicts(out) == {"01-answer": "killed"}
    assert "tests/qml/tst_thing.qml::test_answer" in out
    assert "not the test it names" not in out and "on its own" not in out
    assert code == 0


def test_a_red_tree_is_said_at_the_first_file_that_is_red_on_its_own(
    tmp_path, monkeypatch, capsys
):
    """A broken branch must get its line before a job runs out of time."""
    log = tmp_path / "runs"
    red = """import pathlib


def test_%s():
    with pathlib.Path(%r).open("a") as out:
        out.write("%s ")
    raise AssertionError("broken")
"""
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-a": ("pkg/thing.py", "x * 2", "x * 3", "tests/test_a.py"),
            "02-b": ("pkg/thing.py", "x * 2", "x * 4", "tests/test_b.py"),
        },
        files={
            "tests/test_a.py": red % ("a", str(log), "a"),
            "tests/test_b.py": red % ("b", str(log), "b"),
        },
    )
    code, out = run(mod, monkeypatch, capsys, "--named", "--jobs", "2")
    assert code == 2 and verdicts(out) == {}
    assert out.count("red beside the others") == 2
    assert out.count("unmutated control RED") == 1
    assert sorted(log.read_text().split()) == ["a", "a", "b"]


def test_every_listed_load_sensitive_file_exists():
    """A renamed file would drop out of the list without a word."""
    listed = getattr(_harness(), "LOAD_SENSITIVE", frozenset())
    assert listed
    assert [rel for rel in listed if not (ROOT / rel).is_file()] == []


def test_a_mutant_that_names_a_gate_script_gets_the_lint_when_its_tests_pass(
    tmp_path, monkeypatch, capsys
):
    """What qmllint alone can see has no test to name, only the script."""
    backed = "The lint, scripts/dev.sh. tests/test_thing.py::test_double backs it."
    skipped = """

@pytest.mark.skipif(True, reason="needs yt-dlp")
def test_name():
    assert thing.NAME == "thing"
"""
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-name": ("pkg/thing.py", '"thing"', '"other"', backed),
            "02-sleep": ("pkg/thing.py", "SLEEP = 0", "SLEEP = 1", backed),
            "03-skipped": ("pkg/thing.py", '"thing"', '"x"', "scripts/dev.sh, test_name"),
            "04-double": ("pkg/thing.py", "x * 2", "x * 3", "test_double"),
            "05-unseen": (
                "pkg/thing.py",
                "SLEEP = 0",
                "SLEEP = 2",
                "scripts/dev.sh, test_name",
            ),
        },
        files={"tests/test_thing.py": TEST_THING + skipped},
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert verdicts(out) == {
        "01-name": "killed",
        "02-sleep": "SURVIVED",
        "03-skipped": "killed",
        "04-double": "killed",
        "05-unseen": "NOT LOOKED AT",
    }
    # The lint pass has the machine to itself, after what runs side by side.
    assert out.index("04-double") < out.index("01-name")
    assert "test file(s) and dev.sh lint green" in out
    assert code == 1


def test_a_red_lint_stops_a_mutant_that_names_a_gate_script(
    tmp_path, monkeypatch, capsys
):
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-name": (
                "pkg/thing.py",
                '"thing"',
                '"other"',
                "scripts/dev.sh, behind tests/test_thing.py::test_double.",
            )
        },
        files={"scripts/dev.sh": "#!/bin/sh\necho 'lint FAILED'\nexit 1\n"},
    )
    code, out = run(mod, monkeypatch, capsys, "--named")
    assert code == 2 and verdicts(out) == {}
    assert "unmutated control RED" in out and "dev.sh lint" in out
