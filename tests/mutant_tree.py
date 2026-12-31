# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A throwaway tree to point scripts/mutants.py at, so its tests take seconds.

A module, the tests that look at it, a few mutants, a stand-in for dev.sh and
one for qmltestrunner that prints what the real runner prints.
"""

import importlib.util
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERDICT_LINE = re.compile(
    r"^  (\d+-[\w-]+) +(killed|SURVIVED|BROKEN|INCOMPLETE|NOT LOOKED AT)\b", re.M
)

THING = """\
SLEEP = 0
NAME = "thing"


def double(x):
    return x * 2
"""

TEST_THING = """\
import importlib.util
import pathlib
import subprocess

import pytest

spec = importlib.util.spec_from_file_location(
    "thing", pathlib.Path(__file__).resolve().parent.parent / "pkg" / "thing.py"
)
thing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(thing)


def test_double():
    assert thing.double(2) == 4
"""

# Red when the module's name was changed, as the lint rules would be.
GATE = """\
#!/bin/sh
if grep -q 'NAME = "thing"' pkg/thing.py; then echo "lint OK"; exit 0; fi
echo "lint FAILED: name"
exit 1
"""

THING_JS = """\
var runner = "pass";
var answer = 42;
"""

TST_THING = """\
import QtTest
TestCase {
    name: "Thing"
    function test_answer() {}
    function test_other() {}
}
"""

# The runner reads which verdict to print out of the module, so that a mutant
# picks it. The lines are the ones qmltestrunner prints under Qt 6.12.
RUNNER = """\
#!{python}
import os
import sys
from pathlib import Path

mode = Path("pkg/thing.js").read_text().split('runner = "')[1].split('"')[0]
if mode == "zone":
    mode = "fail" if os.environ.get("TZ") == "Zone/Two" else "skip"
case = "qmltestrunner::Thing::"
print("********* Start testing of qmltestrunner *********")
if mode == "compile":
    print("FAIL!  : qmltestrunner::tst_thing::compile() NoSuchType is not a type")
    print("Totals: 0 passed, 1 failed, 0 skipped, 0 blacklisted, 1ms")
    sys.exit(1)
print("PASS   : " + case + "initTestCase()")
if mode == "crash":
    print("QFATAL : " + case + "test_answer() gone", flush=True)
    os.abort()
if mode == "fail":
    print("FAIL!  : " + case + "test_answer() Compared values are not the same")
    print("   Actual   (): 2")
elif mode == "skip":
    print("SKIP   : " + case + "test_answer() no tool")
else:
    print("PASS   : " + case + "test_answer()")
print("PASS   : " + case + "test_other()")
print("PASS   : " + case + "cleanupTestCase()")
print("Totals: 3 passed, 0 failed, 0 skipped, 0 blacklisted, 1ms")
sys.exit(1 if mode == "fail" else 0)
"""


def load():
    spec = importlib.util.spec_from_file_location(
        "mutants", ROOT / "scripts" / "mutants.py"
    )
    assert spec is not None and spec.loader is not None, "mutants.py is not loadable"
    mod = importlib.util.module_from_spec(spec)
    # dataclass introspection needs the module registered before exec.
    sys.modules["mutants"] = mod
    spec.loader.exec_module(mod)
    return mod


def _mutant(target, find, replace, expect):
    def block(text):
        return "".join("  %s\n" % line for line in text.splitlines())

    fields = {
        "summary": "a fake",
        "history": "a fake",
        "target": target,
        "find": find,
        "replace": replace,
        "expect": expect,
    }
    return "".join("%s:\n%s" % (key, block(text)) for key, text in fields.items())


def build(tmp_path, monkeypatch, mutants, files=None, survivors=()):
    """A harness that believes `tmp_path/tree` is the repository.

    `mutants` maps a name to (target, find, replace, expect).
    """
    tree = tmp_path / "tree"
    content = {
        "pkg/thing.py": THING,
        "pkg/thing.js": THING_JS,
        "tests/test_thing.py": TEST_THING,
        "tests/qml/tst_thing.qml": TST_THING,
        "scripts/dev.sh": GATE,
        "tests/mutants_baseline.json": json.dumps(
            {"expected_survivors": {name: "documented" for name in survivors}}
        ),
        **(files or {}),
    }
    for name, parts in mutants.items():
        content["tests/mutants/%s.mut" % name] = _mutant(*parts)
    for rel, text in content.items():
        path = tree / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    (tree / "scripts" / "dev.sh").chmod(0o755)
    runner = tmp_path / "qmltestrunner"
    runner.write_text(RUNNER.replace("{python}", sys.executable), encoding="utf-8")
    runner.chmod(0o755)
    mod = load()
    monkeypatch.setattr(mod, "REPO", tree)
    monkeypatch.setattr(mod, "MUTANTS_DIR", tree / "tests" / "mutants")
    monkeypatch.setattr(mod, "QML_RUNNER", str(runner), raising=False)
    return mod, tree


def run(mod, monkeypatch, capsys, *args):
    monkeypatch.setattr(sys, "argv", ["mutants.py", *args])
    code = mod.main()
    return code, capsys.readouterr().out


def verdicts(out):
    """Name to verdict, from the lines the run prints as it goes."""
    return dict(VERDICT_LINE.findall(out))


def gone(pid):
    """True once the process has ended. A container may leave it a zombie."""
    for _ in range(50):
        try:
            stat = Path("/proc/%d/stat" % pid).read_text()
        except FileNotFoundError:
            return True
        if stat.rsplit(")", 1)[1].split()[0] in ("Z", "X"):
            return True
        time.sleep(0.1)
    return False
