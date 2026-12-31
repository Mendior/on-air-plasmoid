# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Replay a station after its saved stream has come back."""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_recovered_stream_starts_a_fresh_wait(tmp_path: Path) -> None:
    """A second interruption needs its own five minutes before a move."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    timer = re.search(
        r"(?ms)^    Timer \{\n        id: healProofTimer\n.*?^    }",
        (ui / "main.qml").read_text(),
    )
    assert timer
    qml = """
import QtQuick
import QtTest
import "ui"
import "ui/HealLogic.js" as HealLogic
import "ui/TableLogic.js" as TableLogic

TestCase {
    id: root
    name: "HealProof"
    property string _currentOrigUrl: "https://radio.example/live"
    property string _healPendingUrl: ""
    property var _healDeadSince: ({})
    property var _healLater: null
    property var reply: null
    function isPlaying() { return true }
    function _healCommit() { fail("the saved stream answered") }
    KinHunt {
        id: kinHunt
        app: root
        function probe(url, done) { root.reply = done }
    }
    TIMER
    function init() {
        var saved = _currentOrigUrl
        var move = { name: "Jazz", oldUrl: saved, newUrl: saved + "2" }
        _healDeadSince[saved] = 1000
        // The backup started five seconds after the original stream failed.
        kinHunt.remember(move, 6000)
        _healLater = move
        healProofTimer.triggered()
    }
    function test_fresh_wait() {
        reply(200, "audio/mpeg")
        compare(_healLater, null)
        compare(HealLogic.moveWhen("permanent", _healDeadSince[_currentOrigUrl], 321000), "later")
    }
    function test_replay_during_the_last_five_seconds() {
        var other = { name: "Folk", oldUrl: "https://folk.example/a", newUrl: "https://folk.example/b" }
        kinHunt.remember(other, 300000)
        reply(200, "audio/mpeg")
        compare(kinHunt.firstDoor(_currentOrigUrl, "Jazz", 302000), "")
        compare(kinHunt.firstDoor(other.oldUrl, "Folk", 302000), other.newUrl)
    }
    function test_late_answer_from_a_previous_play() {
        _healLater = kinHunt.pendingMove(_currentOrigUrl, "Jazz", 300000)
        reply(200, "audio/mpeg")
        verify(_healLater !== null)
        compare(_healDeadSince[_currentOrigUrl], 1000)
        compare(kinHunt.firstDoor(_currentOrigUrl, "Jazz", 302000), _healLater.newUrl)
    }
}
"""
    (tmp_path / "tst_proof.qml").write_text(qml.replace("TIMER", timer[0]))
    result = subprocess.run(
        [runner, "-input", str(tmp_path)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
