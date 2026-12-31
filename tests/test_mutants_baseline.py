# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The mutation baseline names only real, currently-surviving mutants.

The nightly run trusts tests/mutants_baseline.json to say which blind spots
are expected, so a name that rotted out of the mutant set, or a survivor the
file forgot to list, would quietly break the regression check. These are fast
checks that do NOT run the mutation suite; they keep the file, and the way the
nightly run reads it, honest so that its verdict means something.
"""

import json
import re
from pathlib import Path

from mutant_tree import TEST_THING, build, run, verdicts

ROOT = Path(__file__).resolve().parent.parent
MUTANTS_DIR = ROOT / "tests" / "mutants"
BASELINE = json.loads(
    (ROOT / "tests" / "mutants_baseline.json").read_text(encoding="utf-8")
)


def _mutant_names():
    return {p.stem for p in MUTANTS_DIR.glob("*.mut")}


def test_every_expected_survivor_is_a_real_mutant():
    names = _mutant_names()
    for name, reason in BASELINE["expected_survivors"].items():
        assert name in names, (
            "mutants_baseline.json expects %r to survive, but no such .mut "
            "file exists — remove it or fix the name" % name)
        assert reason.strip(), (
            "%s is listed with no reason — a blind spot without a reason is "
            "just a hole nobody has to justify" % name)


def test_the_baseline_is_not_the_whole_set():
    # If every mutant were expected to survive, the suite would prove nothing.
    # The baseline must be a strict subset — some mutants MUST be killed.
    expected = set(BASELINE["expected_survivors"])
    names = _mutant_names()
    assert expected < names, (
        "the baseline lists every mutant (or an unknown one); at least one "
        "mutant must be expected to die, or the nightly run is toothless")
    assert len(names) - len(expected) >= 1


def test_a_named_run_answers_to_the_baseline(tmp_path, monkeypatch, capsys):
    mutant = {"01-name": ("pkg/thing.py", '"thing"', '"other"', "test_double")}
    mod, _ = build(tmp_path, monkeypatch, mutant, survivors=["01-name"])
    code, out = run(mod, monkeypatch, capsys, "--named", "--check-baseline")
    assert code == 0 and "Baseline holds" in out
    mod, _ = build(tmp_path / "new", monkeypatch, mutant)
    code, out = run(mod, monkeypatch, capsys, "--named", "--check-baseline")
    assert code == 1 and "REGRESSION" in out


def test_an_unjudged_survivor_is_not_announced_as_covered(
    tmp_path, monkeypatch, capsys
):
    """A documented blind spot that was never judged has not been covered."""
    skipped = """

@pytest.mark.skipif(True, reason="no tool")
def test_name():
    assert thing.NAME == "thing"
"""
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-skip": ("pkg/thing.py", '"thing"', '"other"', "test_name"),
            "02-gone": ("pkg/thing.py", '"thing"', '"x"', "tests/test_old.py"),
        },
        files={"tests/test_thing.py": TEST_THING + skipped},
        survivors=["01-skip", "02-gone"],
    )
    code, out = run(
        mod, monkeypatch, capsys, "--named", "--trust-green", "--check-baseline"
    )
    assert verdicts(out) == {"01-skip": "NOT LOOKED AT", "02-gone": "INCOMPLETE"}
    assert code == 2
    assert "Good news" not in out


def test_the_nightly_run_fails_on_a_mutant_nobody_looked_at(
    tmp_path, monkeypatch, capsys
):
    """A desk without a tool may skip a test. The night that skips it has checked nothing."""
    skipped = """

@pytest.mark.skipif(True, reason="no tool")
def test_name():
    assert thing.NAME == "thing"
"""
    mod, _ = build(
        tmp_path,
        monkeypatch,
        {
            "01-skip": ("pkg/thing.py", '"thing"', '"other"', "test_name"),
            "02-double": ("pkg/thing.py", "x * 2", "x * 3", "test_double"),
        },
        files={"tests/test_thing.py": TEST_THING + skipped},
        survivors=[],
    )
    code, out = run(mod, monkeypatch, capsys, "--named", "--check-baseline")
    assert verdicts(out) == {"01-skip": "NOT LOOKED AT", "02-double": "killed"}
    assert code == 2
    assert "No verdict for 1 mutant(s), so the run fails." in out


def test_the_nightly_shards_agree_with_themselves():
    """The shard count stands in three places. A matrix of four with "/3" in
    the command would run some mutants twice and refuse the fourth job."""
    text = (ROOT / ".github" / "workflows" / "nightly.yml").read_text(encoding="utf-8")
    listed = re.search(r"^ +shard: \[([\d, ]+)\]$", text, re.M)
    assert listed, "no shard list in the matrix"
    shards = [int(x) for x in listed.group(1).split(",")]
    count = len(shards)
    assert shards == list(range(1, count + 1))
    assert "mutation baseline (${{ matrix.shard }}/%d)" % count in text
    command = re.search(r"^ +run: (.*scripts/mutants\.py.*)$", text, re.M)
    assert command, "the job does not run the harness"
    assert "--shard ${{ matrix.shard }}/%d" % count in command.group(1)
    assert "--named" in command.group(1) and "--check-baseline" in command.group(1)
