#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Egon Greenberg
#
# SPDX-License-Identifier: LGPL-2.0-or-later

"""Break the widget on purpose and check that the gate notices.

A green suite proves nothing on its own: it can be green because the code is
right, or green because nothing looks at that code. Most mutants here are real
bugs this project has already shipped once, reduced to a single text swap; two
(07, 08b) are the untouched neighbour of a shipped bug — the same wrong edit
one call site over, which their own text says out loud. The gate must go RED
for every one of them; a mutant that survives marks a blind spot, and that
number is the only honest measure of what the tests are worth.

Mutants are stored as text substitutions rather than diffs on purpose — line
numbers drift with every commit and a patch that no longer applies looks
exactly like a mutant that was killed.

A kill only counts against a gate that was green to begin with, so the run
starts with the unmutated tree. Without that control, any unrelated red — a
broken working tree, a missing tool — reads as a perfect score, which is the
same lie in the other direction. Found the day the harness moved machines:
the work machine reported 01 "killed" when the only thing that had gone red
was the line-count ratchet noticing the mutant's own extra line.

A whole gate per mutant costs hours at this size, so ``--named`` gives each
mutant only the test files its expect block names, after those same files have
passed on the untouched tree. A kill is a test that went red, whatever made it
red. A run that timed out, crashed or lacked its runner says nothing about the
mutant, and a named test that was skipped has not looked at it. A mutant that
names no test gets dev.sh lint, and so does one whose expect names a script of
the gate, when its tests leave it standing.

A test that times what it does can fail only because many others run beside it.
A file that fails in company and passes on its own has its mutants judged one
at a time, and a kill by a test the mutant does not name is tried once more
with the machine to itself.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import functools
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MUTANTS_DIR = REPO / "tests" / "mutants"
# Fixed like QMLLINT in run_gate: a stray QMLTESTRUNNER=none in the shell
# would turn every QML test into a skip.
QML_RUNNER = "/usr/lib/qt6/bin/qmltestrunner"
# Seconds for one run of the whole gate, and of one test file under --named.
GATE_TIMEOUT = 2700
NAMED_TIMEOUT = 600

# Files whose runs, and whose mutants, always go one at a time. test_relayserve
# times what it does: it went red once with 16 runs and a container beside it,
# and passed three rounds of 16 runs without one.
LOAD_SENSITIVE: frozenset[str] = frozenset({"tests/test_relayserve.py"})
NOT_NAMED = " (not the test it names)"

TEST_PATH = re.compile(r"tests/(?:qml/)?(?:tst|test)_\w+\.(?:qml|py)")
TEST_WORD = re.compile(r"\b(?:tst|test)_\w+")
GATE_SCRIPT = re.compile(r"\bscripts/[\w-]+\.(?:py|sh)\b")
QML_VERDICT = re.compile(r"^(PASS|FAIL!|XPASS|XFAIL|SKIP)\s*: .*?::(\w+)\(", re.M)


@dataclass
class Mutant:
    name: str
    summary: str
    history: str
    target: Path
    find: str
    replace: str
    expect: str  # which check is supposed to catch it


def parse(path: Path) -> Mutant:
    """Read one .mut file. Blocks are `key:` followed by indented lines."""
    fields: dict[str, str] = {}
    key: str | None = None
    buf: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if raw.startswith("#"):
            continue
        if raw and not raw[0].isspace() and raw.rstrip().endswith(":"):
            if key is not None:
                fields[key] = "\n".join(buf).strip("\n")
            key = raw.rstrip()[:-1]
            buf = []
        elif key is not None:
            buf.append(raw.removeprefix("  "))
    if key is not None:
        fields[key] = "\n".join(buf).strip("\n")

    missing = {
        "summary",
        "history",
        "target",
        "find",
        "replace",
        "expect",
    } - fields.keys()
    if missing:
        sys.exit(f"{path.name}: missing field(s): {', '.join(sorted(missing))}")

    return Mutant(
        name=path.stem,
        summary=fields["summary"].strip(),
        history=fields["history"].strip(),
        target=REPO / fields["target"].strip(),
        find=fields["find"],
        replace=fields["replace"],
        expect=fields["expect"].strip(),
    )


def apply_to(mut: Mutant, tree: Path) -> int | str:
    """Return the substitution's character offset, or an error string."""
    rel = mut.target.relative_to(REPO)
    f = tree / rel
    if not f.is_file():
        return f"target missing: {rel}"
    text = f.read_text(encoding="utf-8")
    hits = text.count(mut.find)
    if hits == 0:
        # The code moved out from under the mutant. That is NOT a kill — it is a
        # mutant that has to be rewritten, and saying so loudly is the point.
        return "anchor not found (code changed — rewrite this mutant)"
    if hits > 1:
        return f"anchor is not unique ({hits} matches — make it longer)"
    offset = text.index(mut.find)
    f.write_text(text.replace(mut.find, mut.replace, 1), encoding="utf-8")
    return offset


def run_gate(
    tree: Path, quick: bool, active: str = "", offset: int = -1
) -> tuple[bool | None, str]:
    """Return True for green, False for a failure and None for an interrupted run.

    The anchor check needs the original offset because two different
    substitutions can affect the same line.
    """
    cmd = ["./scripts/dev.sh", "lint" if quick else "check"]
    env_note = "lint" if quick else "check"
    env = {**_clean_env(), "QMLLINT": "/usr/lib/qt6/bin/qmllint"}
    if active:
        env["ONAIR_ACTIVE_MUTANT"] = active
        env["ONAIR_MUTANT_OFFSET"] = str(offset)
    try:
        p = subprocess.run(
            cmd,
            cwd=tree,
            capture_output=True,
            text=True,
            # qmltestrunner writes the two sides of a failed compare in
            # Latin-1, so a title such as "Päiksepoolsel" is not UTF-8 here.
            errors="replace",
            timeout=GATE_TIMEOUT,
            env=env,
            check=False,  # a non-zero exit IS the expected outcome here
        )
    except subprocess.TimeoutExpired:
        return None, f"{env_note}: timed out"
    if p.returncode < 0:
        return None, f"{env_note}: terminated by signal {-p.returncode}"
    tail = (p.stdout + p.stderr).strip().splitlines()
    last = tail[-1] if tail else ""
    return p.returncode == 0, f"{env_note}: exit {p.returncode} · {last[:90]}"


def _clean_env() -> dict[str, str]:
    env = dict(os.environ)
    # A stray QMLTESTRUNNER=none in the shell would flip a real result:
    # tst_nameguard.qml is the ONLY thing that kills 08a, and dev.sh skips
    # the QML tests on that variable. A stray QMLLINT=none would skip the pass
    # that alone sees what 531 and 537 break, so it goes too, and run_gate pins
    # it to the Qt6 path.
    env.pop("QMLLINT", None)
    env.pop("QMLTESTRUNNER", None)
    env.pop("ONAIR_ACTIVE_MUTANT", None)
    env.pop("ONAIR_MUTANT_OFFSET", None)
    return env


def _copy_tree(dst: Path) -> None:
    shutil.copytree(
        REPO,
        dst,
        ignore=shutil.ignore_patterns(
            ".git", "__pycache__", "*.pyc", ".venv", "node_modules"
        ),
        symlinks=True,
    )


@dataclass
class Named:
    """What an expect block names: test files, tests in them, and the rest."""

    files: list[str]
    tests: dict[str, set[str]]  # the tests it names, by file
    missing: list[str]  # paths and names that lead nowhere
    lint: bool = False  # it names a script of the gate, so dev.sh lint may kill it


@functools.cache
def _named_in(path: Path) -> frozenset[str]:
    """Every test a file spells out, those of a QML harness held in a string
    too."""
    text = path.read_text(encoding="utf-8")
    return frozenset(re.findall(r"\b(?:def|function) (test_\w+)\s*\(", text))


@functools.cache
def _reported_in(path: Path) -> frozenset[str]:
    """The tests a run of the file reports by name. pytest knows its own
    functions, not what a harness among them holds."""
    if path.suffix != ".py":
        return _named_in(path)
    try:
        body = ast.parse(path.read_text(encoding="utf-8")).body
    except SyntaxError:
        return frozenset()  # the control run says what is wrong with it
    body += [sub for node in body if isinstance(node, ast.ClassDef) for sub in node.body]
    return frozenset(
        node.name
        for node in body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
    )


def named_tests(tree: Path, expect: str) -> Named:
    """The test files an expect block points at: by path, by module name, or
    by the name of a test, which is then looked for."""
    flat = " ".join(expect.split())
    files: set[str] = set()
    missing: list[str] = []
    for rel in TEST_PATH.findall(flat):
        if (tree / rel).is_file():
            files.add(rel)
        else:
            missing.append(rel)
    names = []
    for word in dict.fromkeys(TEST_WORD.findall(flat)):
        modules = [
            rel
            for rel in (f"tests/qml/{word}.qml", f"tests/{word}.py")
            if (tree / rel).is_file()
        ]
        if modules:
            files.update(modules)
        elif not any(Path(rel).stem == word for rel in missing):
            names.append(word)
    # "tests/test_x.py::test_x" names the test as well as the file.
    names = list(dict.fromkeys([*names, *re.findall(r"::(test_\w+)", flat)]))
    everywhere = [*tree.glob("tests/test_*.py"), *tree.glob("tests/qml/tst_*.qml")]
    for name in names:
        if any(name in _named_in(tree / rel) for rel in files):
            continue
        homes = [p for p in everywhere if name in _named_in(p)]
        files.update(str(p.relative_to(tree)) for p in homes)
        if not homes:
            missing.append(name)
    tests = {rel: set(_reported_in(tree / rel) & set(names)) for rel in files}
    return Named(
        sorted(files),
        {k: v for k, v in tests.items() if v},
        missing,
        bool(GATE_SCRIPT.search(flat)),
    )


def clock_zones(tree: Path) -> tuple[str, tuple[str, ...]]:
    """The QML file dev.sh runs once more in a few time zones, and the zones.

    Its clock change tests skip in UTC, which is where hosted runners are.
    """
    gate = (tree / "scripts" / "dev.sh").read_text(encoding="utf-8")
    found = re.search(r"for zone in ([^;\n]+); do.*?-input (\S+\.qml)", gate, re.S)
    return (found[2], tuple(found[1].split())) if found else ("", ())


@dataclass
class Run:
    """One named test file, run once."""

    red: list[str] = field(default_factory=list)
    ran: set[str] = field(default_factory=set)
    skipped: set[str] = field(default_factory=set)
    all_skipped: bool = False
    error: str = ""  # why this run says nothing


def _read_qml(out: str, code: int) -> Run:
    run = Run()
    for kind, name in QML_VERDICT.findall(out):
        if kind in ("FAIL!", "XPASS"):
            run.red.append(name)
        elif kind == "SKIP":
            if name == "initTestCase":
                run.all_skipped = True
            else:
                run.skipped.add(name)
        elif name not in ("initTestCase", "cleanupTestCase"):
            run.ran.add(name)
    if not run.red and (code != 0 or "\nTotals: " not in out):
        run.error = f"qmltestrunner ended with {code} and no failed test"
    return run


def _read_junit(report: Path, code: int) -> Run:
    try:
        cases = list(ET.parse(report).iter("testcase"))
    except (FileNotFoundError, ET.ParseError):
        return Run(error=f"pytest ended with {code} and left no report")
    run = Run()
    unloaded = False
    for case in cases:
        name = case.get("name", "").split("[")[0]
        skip = case.find("skipped")
        if not case.get("classname"):  # the module itself, not a test in it
            run.all_skipped = skip is not None
            unloaded = skip is None
        elif case.find("failure") is not None or case.find("error") is not None:
            run.red.append(name)
        elif skip is not None and skip.get("type") != "pytest.xfail":
            run.skipped.add(name)
        else:
            run.ran.add(name)
    if not run.red:
        if unloaded:
            run.error = "pytest could not load the file"
        elif code != 0 and not (code == 5 and run.all_skipped):
            run.error = f"pytest ended with {code} and no failed test"
    return run


def _kill_group(pid: int) -> None:
    # The floor is there because killpg(1) reaches every process the user has.
    if pid > 1:
        with contextlib.suppress(ProcessLookupError):  # nothing was left in it
            os.killpg(pid, signal.SIGKILL)


def _run_in_group(
    cmd: list[str], tree: Path, env: dict[str, str], log: Path
) -> int | None:
    """The exit status, or None after NAMED_TIMEOUT. The command leads a process
    group of its own, so whatever it started goes down with it."""
    with log.open("wb") as out:
        p = subprocess.Popen(
            cmd,
            cwd=tree,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            return p.wait(timeout=NAMED_TIMEOUT)
        except subprocess.TimeoutExpired:
            return None
        finally:
            # However the run ended. The pid keeps naming the group for as long
            # as anything in it is alive.
            _kill_group(p.pid)
            p.wait()


def _run_once(tree: Path, rel: str, extra: dict[str, str]) -> Run:
    env = {**_clean_env(), "QT_QPA_PLATFORM": "offscreen", **extra}
    # A caller's -n would clash with no:xdist below.
    env.pop("PYTEST_ADDOPTS", None)
    with tempfile.TemporaryDirectory(
        prefix="onair-mutant-", ignore_cleanup_errors=True
    ) as tmp:
        log, report = Path(tmp) / "log", Path(tmp) / "report.xml"
        if rel.endswith(".qml"):
            cmd = [QML_RUNNER, "-input", rel]
        else:
            cmd = [sys.executable, "-m", "pytest", "-q", "-x", rel]
            cmd += ["-p", "no:cacheprovider", "-p", "no:xdist"]
            cmd += [f"--junitxml={report}"]
        try:
            code = _run_in_group(cmd, tree, env, log)
        except FileNotFoundError:
            return Run(error=f"{cmd[0]} is not installed")
        if code is None:
            return Run(error=f"timed out after {NAMED_TIMEOUT} s")
        if rel.endswith(".qml"):
            return _read_qml(log.read_text(encoding="utf-8", errors="replace"), code)
        return _read_junit(report, code)


def _run_file(tree: Path, rel: str, extra: dict[str, str] | None = None) -> list[Run]:
    clocked, zones = clock_zones(tree)
    envs = [extra or {}]
    if rel == clocked:
        envs += [{**envs[0], "TZ": zone} for zone in zones]
    return [_run_once(tree, rel, env) for env in envs]


def _kill_note(named: Named, red: list[tuple[str, str]]) -> str:
    if all(test == "compile" for _, test in red):
        return f"{red[0][0]} no longer loads"

    def is_named(hit: tuple[str, str]) -> bool:
        # A file named without one of its tests names them all.
        wanted = named.tests.get(hit[0])
        return not wanted or hit[1] in wanted

    hit = next(filter(is_named, red), red[0])
    return f"{hit[0]}::{hit[1]}{'' if is_named(hit) else NOT_NAMED}"


def _verdict(named: Named, runs: dict[str, list[Run]]) -> tuple[str, str]:
    """The word for one mutant and what it rests on."""
    red = [(rel, test) for rel, rs in runs.items() for r in rs for test in r.red]
    if red:
        return "killed", _kill_note(named, red)
    why = [f"{rel}: {r.error}" for rel, rs in runs.items() for r in rs if r.error]
    why += [f"{name} is not there" for name in named.missing]
    looked, skipped = False, []
    for rel, rs in runs.items():
        ran = set().union(*(r.ran for r in rs))
        passed_over = set().union(*(r.skipped for r in rs))
        whole = all(r.all_skipped for r in rs)
        wanted = named.tests.get(rel, set())
        if wanted and not whole and (gone := wanted - ran - passed_over):
            why.append(f"{rel}: {', '.join(sorted(gone))} did not run")
        elif not (wanted or whole or ran or passed_over):
            why.append(f"{rel}: no test ran")
        looked = looked or bool(ran & wanted if wanted else ran)
        here = [f"{rel}::{t}" for t in sorted(wanted or passed_over) if t not in ran]
        skipped += here or ([rel] if whole else [])
    if why:
        return "INCOMPLETE", "; ".join(dict.fromkeys(why))
    if not looked:
        return "NOT LOOKED AT", ", ".join(skipped)
    return "SURVIVED", f"skipped: {', '.join(skipped)}" if skipped else ""


def _judge(m: Mutant, named: Named) -> tuple[str, str, float]:
    start = time.monotonic()
    tested = bool(named.files or named.missing)
    word, note = _by_tests(m, named) if tested else _by_lint(m)
    if tested and named.lint and word in ("SURVIVED", "NOT LOOKED AT"):
        lint_word, lint_note = _by_lint(m)
        # A green lint does not make up for a test that never looked.
        if word == "SURVIVED" or lint_word != "SURVIVED":
            word, note = lint_word, lint_note
    return word, note, time.monotonic() - start


@contextlib.contextmanager
def _mutated(m: Mutant) -> Iterator[tuple[Path, int | str]]:
    """A copy of the tree with the mutant in it, and where it went in."""
    with tempfile.TemporaryDirectory(
        prefix="onair-mutant-", ignore_cleanup_errors=True
    ) as tmp:
        tree = Path(tmp) / "tree"
        _copy_tree(tree)
        yield tree, apply_to(m, tree)


def _by_tests(m: Mutant, named: Named) -> tuple[str, str]:
    with _mutated(m) as (tree, offset):
        if isinstance(offset, str):
            return "BROKEN", offset
        env = {"ONAIR_ACTIVE_MUTANT": m.name, "ONAIR_MUTANT_OFFSET": str(offset)}
        runs = {}
        for rel in named.files:
            runs[rel] = _run_file(tree, rel, env)
            if any(r.red for r in runs[rel]):
                break
        return _verdict(named, runs)


def _by_lint(m: Mutant) -> tuple[str, str]:
    with _mutated(m) as (tree, offset):
        if isinstance(offset, str):
            return "BROKEN", offset
        green, note = run_gate(tree, True, active=m.name, offset=offset)
        word = "INCOMPLETE" if green is None else "SURVIVED" if green else "killed"
        return word, note


def _control(
    pool: ThreadPoolExecutor, files: list[str], lint: bool
) -> set[str] | None:
    """The same runs on the untouched tree. Anything red or unfinished here
    would read as a kill later, so it stops the run.

    A file that fails beside the others gets a second run on its own. If that
    one passes, the file is load sensitive and its name comes back, so that its
    mutants run one at a time as well. None means the tree is not green.
    """

    def one(rel: str) -> list[Run]:
        with tempfile.TemporaryDirectory(
            prefix="onair-mutant-", ignore_cleanup_errors=True
        ) as tmp:
            tree = Path(tmp) / "tree"
            _copy_tree(tree)
            return _run_file(tree, rel)

    def fault(runs: list[Run]) -> tuple[str, str] | None:
        if red := [t for r in runs for t in r.red]:
            return "RED", ", ".join(red[:4])
        errors = [r.error for r in runs if r.error]
        return ("INCOMPLETE", errors[0]) if errors else None

    start = time.monotonic()
    crowd = [rel for rel in files if rel not in LOAD_SENSITIVE]
    done: dict[str, list[Run]] = {}
    shaky: set[str] = set()
    for rel, runs in zip(crowd, pool.map(one, crowd), strict=True):
        done[rel] = runs
        if found := fault(runs):
            shaky.add(rel)
            word = "red" if found[0] == "RED" else "unfinished"
            print(
                f"  {word} beside the others, {rel}: {found[1]}."
                " It gets a run on its own.",
                flush=True,
            )
    # Everything in the pool is back, so the rest has the machine to itself.
    for rel in sorted(shaky) + [rel for rel in files if rel not in done]:
        done[rel] = one(rel)
        if found := fault(done[rel]):
            print(f"  unmutated control {found[0]:10}  {rel}: {found[1]}", flush=True)
            return None
        if rel in shaky:
            print(
                f"  load sensitive: {rel} passes on its own,"
                " its mutants run one at a time",
                flush=True,
            )
    skipped: list[str] = []
    for rel in files:
        ran = set().union(*(r.ran for r in done[rel]))
        passed_over = set().union(*(r.skipped for r in done[rel])) - ran
        skipped += [f"{rel}::{t}" for t in sorted(passed_over)]
        skipped += [rel] if all(r.all_skipped for r in done[rel]) else []
    if lint:
        with tempfile.TemporaryDirectory(
            prefix="onair-mutant-", ignore_cleanup_errors=True
        ) as tmp:
            tree = Path(tmp) / "tree"
            _copy_tree(tree)
            green, note = run_gate(tree, True)
        if green is not True:
            word = "INCOMPLETE" if green is None else "RED"
            print(f"  unmutated control {word:10}  dev.sh lint: {note}", flush=True)
            return None
    if skipped:
        print(f"  skipped on this machine: {', '.join(skipped)}", flush=True)
    print(
        f"  unmutated control: {len(files)} test file(s)"
        f"{' and dev.sh lint' if lint else ''} green,"
        f" {time.monotonic() - start:.0f} s\n",
        flush=True,
    )
    return shaky


def run_named(
    mutants: list[Mutant], jobs: int, trust_green: bool, check_baseline: bool
) -> int:
    named = {m.name: named_tests(REPO, m.expect) for m in mutants}
    files = sorted({rel for n in named.values() for rel in n.files})
    # A mutant that names no test is judged by a whole lint pass, so those go
    # one at a time, after the rest.
    linted = [m for m in mutants if not (named[m.name].files or named[m.name].missing)]
    beside = [m for m in mutants if m not in linted]
    lint = bool(linted) or any(n.lint for n in named.values())
    print(
        f"Running {len(mutants)} mutant(s) against the test files each one names,"
        f" {jobs} at a time\n",
        flush=True,
    )
    start = time.monotonic()
    results: dict[str, tuple[str, str]] = {}

    def told(m: Mutant, word: str, note: str, secs: float) -> None:
        results[m.name] = word, note
        print(f"  {m.name:32} {word:13} {note} [{secs:.0f} s]", flush=True)

    pool = ThreadPoolExecutor(jobs)
    try:
        alone = set(LOAD_SENSITIVE)
        if trust_green:
            print("  (control run skipped on --trust-green)\n", flush=True)
        else:
            shaky = _control(pool, files, lint=lint)
            if shaky is None:
                print("\nThe tests are not green before any mutation. Fix that first,")
                print("or every mutant reads as killed.")
                return 2
            alone |= shaky
        # So does what may need the lint pass.
        solo = [
            m
            for m in beside
            if named[m.name].lint or alone & set(named[m.name].files)
        ]
        crowd = [m for m in beside if m not in solo]
        again = []
        judged = pool.map(lambda m: _judge(m, named[m.name]), crowd)
        for m, (word, note, secs) in zip(crowd, judged, strict=True):
            if word == "killed" and note.endswith(NOT_NAMED):
                again.append(m)
                print(f"  {m.name:32} {note}, running it again on its own", flush=True)
            else:
                told(m, word, note, secs)
        # One at a time from here on, with the pool empty.
        for m in [*again, *solo, *linted]:
            told(m, *_judge(m, named[m.name]))
    finally:
        # Otherwise an interrupt waits for every mutant still in the queue.
        pool.shutdown(cancel_futures=True)

    def those(word: str) -> list[tuple[Mutant, str]]:
        return [(m, results[m.name][1]) for m in mutants if results[m.name][0] == word]

    killed, survived = those("killed"), those("SURVIVED")
    broken, unfinished = those("BROKEN"), those("INCOMPLETE")
    unseen = those("NOT LOOKED AT")
    print(f"\n  {len(killed)}/{len(killed) + len(survived)} killed", end="")
    if unseen:
        print(f" · {len(unseen)} not looked at", end="")
    if unfinished:
        print(f" · {len(unfinished)} incomplete", end="")
    if broken:
        print(f" · {len(broken)} broken (anchor moved)", end="")
    print(f"\n  {time.monotonic() - start:.0f} s in all")

    _report("The named tests pass with these:", survived, broken)
    stale = [
        (m, ", ".join(named[m.name].missing)) for m in mutants if named[m.name].missing
    ]
    for title, rows in (
        ("Not looked at, every test they name was skipped here:", unseen),
        ("INCOMPLETE, no verdict and not a kill:", unfinished),
        (
            "Killed only because a test file no longer loads:",
            [(m, note) for m, note in killed if note.endswith(" no longer loads")],
        ),
        ("Naming a test that is not there:", stale),
    ):
        if rows:
            print(f"\n{title}")
            for m, note in rows:
                print(f"  · {m.name}: {note}")

    if check_baseline:
        rc = _baseline_verdict(
            {m.name for m, _ in survived},
            {m.name for m, _ in broken},
            ran={m.name for m, _ in killed + survived + broken},
        )
    else:
        rc = 1 if survived or broken else 0
    # At a desk without some tool a skipped test is no fault. The nightly run has
    # them all, and there a mutant nobody looked at is a guard nobody checked.
    silent = len(unfinished) + (len(unseen) if check_baseline else 0)
    if silent:
        print(f"\nNo verdict for {silent} mutant(s), so the run fails.")
        return 2
    return rc


def _report(
    heading: str,
    survived: list[tuple[Mutant, str]],
    broken: list[tuple[Mutant, str]],
) -> None:
    if survived:
        print(f"\n{heading}")
        for m, _ in survived:
            print(f"  · {m.name}: {m.summary}")
            print(f"      was expected to trip: {m.expect}")
            print(f"      real incident: {m.history}")
    if broken:
        print("\nBroken — rewrite the anchor, do not count these:")
        for m, err in broken:
            print(f"  · {m.name}: {err}")


def shard_of(items: list, spec: str) -> list:
    """The K-th of N interleaved slices of `items`, for spec "K/N".

    The nightly job runs the slices side by side, so that each stays well
    inside its time limit. Interleaved, not halved, so a new mutant at the end
    of the list lands in alternating shards and neither one grows alone. Every item is in exactly
    one shard. A spec that is not "K/N" with 1 <= K <= N is an error, never a
    silent full run.
    """
    try:
        k_text, n_text = spec.split("/")
        k, n = int(k_text), int(n_text)
    except ValueError:
        sys.exit(f"--shard wants K/N, got {spec!r}")
    if not 1 <= k <= n:
        sys.exit(f"--shard wants 1 <= K <= N, got {spec!r}")
    return items[k - 1 :: n]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--quick",
        action="store_true",
        help="run dev.sh lint instead of dev.sh check (faster, weaker)",
    )
    ap.add_argument(
        "--named",
        action="store_true",
        help="run only the test files each mutant names instead of the whole gate",
    )
    ap.add_argument(
        "--jobs",
        type=int,
        help="how many mutants --named runs side by side (default: one per processor)",
    )
    ap.add_argument("--only", help="run a single mutant by name")
    ap.add_argument("--list", action="store_true", help="list mutants and exit")
    ap.add_argument(
        "--trust-green",
        action="store_true",
        help="skip the unmutated control run (only when the gate just passed)",
    )
    ap.add_argument(
        "--check-baseline",
        action="store_true",
        help="exit nonzero on a REGRESSION vs tests/mutants_baseline.json "
        "(a mutant that was being killed now survives) and on a mutant with "
        "no verdict; the documented survivors staying alive is green. For the "
        "nightly CI job.",
    )
    ap.add_argument(
        "--shard",
        metavar="K/N",
        help="run only the K-th of N interleaved slices of the corpus "
        "(the nightly job runs the slices side by side)",
    )
    args = ap.parse_args()
    if args.jobs is not None and (not args.named or args.jobs < 1):
        ap.error("--jobs takes 1 or more and only means something with --named")
    if args.named and args.quick:
        ap.error("--quick changes nothing with --named, which runs no gate")

    files = sorted(MUTANTS_DIR.glob("*.mut"))
    if not files:
        sys.exit(f"no mutants in {MUTANTS_DIR}")
    mutants = [parse(f) for f in files]
    if args.shard:
        mutants = shard_of(mutants, args.shard)
    if args.only:
        mutants = [m for m in mutants if m.name == args.only]
        if not mutants:
            sys.exit(f"no such mutant: {args.only}")

    if args.list:
        for m in mutants:
            print(f"{m.name:32} {m.summary}")
        return 0

    if args.named:
        jobs = args.jobs or len(os.sched_getaffinity(0))
        return run_named(mutants, jobs, args.trust_green, args.check_baseline)

    killed, survived, broken = [], [], []
    print(
        f"Running {len(mutants)} mutant(s) against dev.sh "
        f"{'lint' if args.quick else 'check'}\n"
    )

    # The control: the same gate on the same tree, nothing mutated. A red here
    # makes every "killed" below meaningless, so the run refuses to continue.
    if args.trust_green:
        print("  (control run skipped on --trust-green)\n")
    else:
        print(f"  {'unmutated control':32} ", end="", flush=True)
        with tempfile.TemporaryDirectory(
            prefix="onair-mutant-", ignore_cleanup_errors=True
        ) as tmp:
            tree = Path(tmp) / "tree"
            _copy_tree(tree)
            green, note = run_gate(tree, args.quick)
        if green is None:
            print(f"INCOMPLETE   {note}")
            return 2
        if not green:
            print(f"RED      {note}")
            print("\nThe gate is red before any mutation. Fix that first —")
            print("against a red gate every mutant reads as killed.")
            return 2
        print(f"green    {note}\n")

    for m in mutants:
        print(f"  {m.name:32} ", end="", flush=True)
        with tempfile.TemporaryDirectory(
            prefix="onair-mutant-", ignore_cleanup_errors=True
        ) as tmp:
            tree = Path(tmp) / "tree"
            # Copy the working tree, not a git checkout: the mutant has to face
            # the code as it stands right now, including uncommitted work.
            _copy_tree(tree)
            offset = apply_to(m, tree)
            if isinstance(offset, str):
                print(f"BROKEN   {offset}")
                broken.append((m, offset))
                continue
            green, note = run_gate(tree, args.quick, active=m.name, offset=offset)
            if green is None:
                print(f"INCOMPLETE   {note}")
                return 2
            if green:
                print(f"SURVIVED {note}")
                survived.append((m, note))
            else:
                print(f"killed   {note}")
                killed.append((m, note))

    total = len(killed) + len(survived)
    print(f"\n  {len(killed)}/{total} killed", end="")
    if broken:
        print(f" · {len(broken)} broken (anchor moved)", end="")
    print()

    _report("Survived — the gate does not look at these:", survived, broken)

    if args.check_baseline:
        return _baseline_verdict(
            {m.name for m, _ in survived},
            {m.name for m, _ in broken},
            ran={m.name for m in mutants},
        )

    # Survivors are the finding, not a failure of this script. Exit 1 so the
    # number can gate a ratchet later, once the baseline is known.
    return 1 if survived or broken else 0


def _baseline_verdict(survived: set, broken: set, ran: set | None = None) -> int:
    """Green while the survivors stay within the documented blind-spot list.

    A NEW survivor means a guard that used to catch its bug no longer does —
    the whole reason the nightly run exists. A documented survivor that got
    killed is good news and asks for the baseline to tighten. A broken anchor
    proves nothing and is a failure here, same as in the ordinary gate.
    """
    import json

    path = REPO / "tests" / "mutants_baseline.json"
    expected = set(json.loads(path.read_text(encoding="utf-8"))["expected_survivors"])
    # A shard answers only for what it ran: a documented survivor that lives
    # in the other shard has not been "covered", it has not been looked at.
    if ran is not None:
        expected &= ran

    regressed = survived - expected
    recovered = expected - survived - broken

    if recovered:
        print(
            "\nGood news — these blind spots are now covered; drop them from "
            "tests/mutants_baseline.json in the commit that added the test:"
        )
        for name in sorted(recovered):
            print(f"  · {name}")

    if not regressed and not broken:
        print(f"\nBaseline holds: {len(survived)} survivor(s), all documented.")
        return 0

    if regressed:
        print("\nREGRESSION — a mutant that used to be caught now survives:")
        for name in sorted(regressed):
            print(f"  · {name} — a guard lost its teeth; find what changed")
    if broken:
        print("\nBROKEN anchors block the verdict — rewrite them:")
        for name in sorted(broken):
            print(f"  · {name}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
