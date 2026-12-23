# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Which notice main.qml's notify() raises.

One door for every notice: a wake-up's own, with its Stop, a saved file's, with
the way to the file, and the plain one. notify() is taken from main.qml and run
around notices that only count what is sent to them.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "package" / "contents" / "ui"


def test_notify_picks_the_notice(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    body = re.search(r"(?ms)^( +)function notify\(.*?^\1}", (UI / "main.qml").read_text())
    assert body
    notify = body[0].replace(" as AlarmNotice", "").replace(" as SavedFileNotice", "")
    suite = tmp_path / "tst_notices.qml"
    suite.write_text("""
import QtQuick
import QtTest
import "ui/NameGuard.js" as NameGuard

TestCase {
    id: root
    name: "Notices"
    property var sent: []
    function viewVisible(view) { return true }
    function maker(kind) {
        return { createObject: function(parent, facts) {
            return { sendEvent: function() { root.sent.push({ kind: kind, facts: facts }) } }
        } }
    }
    property var alarmNotice: maker("ring")
    property var savedFileNotice: maker("saved")
    property var dlNotification: ({ sendEvent: function() { root.sent.push({ kind: "plain", facts: this }) } })
""" + notify + """
    function init() { sent = [] }
    function test_a_wake_up_gets_its_stop() {
        var stop = function() {}
        notify("Wake-up alarm", "A & B <FM>", "clock", "", stop)
        compare(sent.length, 1)
        compare(sent[0].kind, "ring")
        compare(sent[0].facts.stopRadio, stop)
        compare(sent[0].facts.text, "A &amp; B &lt;FM&gt;")
        compare(sent[0].facts.title, "Wake-up alarm")
        compare(sent[0].facts.iconName, "clock")
    }
    function test_a_saved_file_and_a_plain_notice_stay_as_they_were() {
        notify("Saved", "Song", "audio-x-generic", "/home/u/Music/song.mp3")
        notify("Heads up", "Words", "dialog-information")
        compare(sent.map(function(n) { return n.kind }), ["saved", "plain"])
        compare(sent[0].facts.filePath, "/home/u/Music/song.mp3")
        compare(sent[1].facts.title, "Heads up")
    }
}
""")
    run = subprocess.run([runner, "-input", str(suite)], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                         capture_output=True, text=True, errors="replace", timeout=60, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
