# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Run the directory helper through Plasma's executable engine."""

import json
import os
import subprocess
from pathlib import Path

import pytest


def test_directory_arguments_and_late_replies(tmp_path: Path) -> None:
    """Search text reaches one argument unchanged and only the current answer is displayed."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    script = tmp_path / "station reader's test.py"
    script.write_text("""import json, sys, time
from pathlib import Path
with Path(__file__).with_suffix(".log").open("a") as log:
    print(sys.argv[1], file=log, flush=True)
if any(arg in sys.argv for arg in ("--query=slow", "--query=superseded")):
    time.sleep(0.5)
if "--query=invalid" in sys.argv:
    print("[]")
else:
    print(json.dumps(dict(rows=sys.argv[1:], more=False, partial=False, error=False)))
""")
    qml = """
import QtQuick
import QtTest
import "ui" as ARP
TestCase {
    id: tc
    name: "DirectoryArguments"
    when: windowShown
    property var answer: null
    property bool stale: false
    ARP.DirectorySearch { id: directory; scriptPath: SCRIPT }
    function test_literal_arguments_and_superseded_query() {
        const q = "-O'Brien & jazz; 90s"
        directory.request({query:"slow",mode:"name"}, 0, 30, () => { stale = true })
        wait(100)
        directory.request({query:"superseded",mode:"name"}, 0, 30, () => { stale = true })
        wait(100)
        directory.request({query:q,mode:"genre",country:"EE",audio:{codec:"AAC+",min:80,max:320}},
                          17, 30, r => { answer = r })
        tryVerify(() => answer !== null, 5000)
        verify(!answer.error, JSON.stringify(answer))
        compare(answer.rows, ["--query="+q,"--mode=genre","--offset=17","--limit=30",
                              "--order=relevance","--country=EE","--codec=AAC+","--min-rate=80","--max-rate=320"])
        wait(750)
        verify(!stale)
        answer = null
        directory.request({query:"invalid",mode:"name"}, 0, 30, r => { answer = r })
        tryVerify(() => answer !== null, 5000)
        verify(answer.error && !answer.more)
        directory.request({query:"slow",mode:"all"}, 0, 30, () => { stale = true })
        directory.request({query:"abandoned",mode:"all"}, 0, 30, () => { stale = true })
        directory.generation++
        wait(750)
        verify(!stale, "The listener already left this catalogue")
        answer = null
        directory.request({query:"reconnect",mode:"all"}, 0, 30, r => { answer = r }, true)
        tryVerify(() => answer !== null, 5000)
        verify(answer.rows.includes("--retry-failed"))
    }
}
"""
    (tmp_path / "tst_directory_arguments.qml").write_text(qml.replace("SCRIPT", json.dumps(str(script))))
    result = subprocess.run([runner, "-input", str(tmp_path)], capture_output=True, text=True, check=False,
                            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, timeout=25)
    assert result.returncode == 0, result.stdout + result.stderr
    assert script.with_suffix(".log").read_text().splitlines() == [
        "--query=slow", "--query=-O'Brien & jazz; 90s", "--query=invalid", "--query=slow", "--query=reconnect",
    ], "Typing during an index refresh should queue just the latest search"
