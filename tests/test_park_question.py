# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The shell line the idle clock asks before it takes the combined output down.

Run by a real shell with a stand-in pactl: HOST has to be the process that ran
it, which is how the widget knows its own streams, and END may only close a
reply whose three lists all came back.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest

PACTL = """#!/bin/sh
[ "$*" = "$FAIL_ON" ] && exit 1
case "$*" in
    "list short sinks") printf '57\\tonair_combined_7\\tPipeWire\\n' ;;
    "list sink-inputs") printf 'Sink Input #1\\n\\tSink: 57\\n' ;;
    "list clients") printf 'Client #9\\n' ;;
esac
"""


@pytest.fixture(scope="module")
def question(tmp_path_factory: pytest.TempPathFactory) -> str:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    logic = Path(__file__).resolve().parents[1] / "package/contents/ui/ParkLogic.js"
    case = tmp_path_factory.mktemp("park") / "tst_print.qml"
    case.write_text(
        f'import QtTest\nimport "{logic.as_uri()}" as Park\n'
        'TestCase { name: "Print"; function test_print() { console.log("Q=" + JSON.stringify(Park.QUESTION)) } }\n',
        encoding="utf-8",
    )
    result = subprocess.run(
        [runner, "-input", str(case)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, text=True, errors="replace", timeout=60, check=False,
    )
    printed = [line.split("Q=", 1)[1] for line in (result.stdout + result.stderr).splitlines() if "Q=" in line]
    assert printed, result.stdout + result.stderr
    return json.loads(printed[0])


def ask(question: str, tmp_path: Path, fail_on: str = "") -> str:
    pactl = tmp_path / "pactl"
    pactl.write_text(PACTL, encoding="utf-8")
    pactl.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "FAIL_ON": fail_on}
    return subprocess.run(
        ["sh", "-c", question], env=env, capture_output=True, text=True, timeout=30, check=False,
    ).stdout


def test_the_reply_names_the_asker_and_ends_with_end(question: str, tmp_path: Path) -> None:
    lines = ask(question, tmp_path).splitlines()
    assert lines[0] == f"HOST {os.getpid()}"
    assert lines[-1] == "END"
    assert lines[1:-1] == ["57\tonair_combined_7\tPipeWire", "Sink Input #1", "\tSink: 57", "Client #9"]


@pytest.mark.parametrize("fail_on", ["list short sinks", "list sink-inputs", "list clients"])
def test_a_list_that_fails_leaves_no_reply(question: str, tmp_path: Path, fail_on: str) -> None:
    assert "END" not in ask(question, tmp_path, fail_on)
