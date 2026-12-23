# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Run the popup's station recovery commands against a changing saved list."""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_recovery_actions(tmp_path: Path) -> None:
    """A message can only act on the failed station, never on a later play."""
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    main = (ui / "main.qml").read_text()
    methods = []
    for name in ("stationFailure", "failureText", "answerStationProblem"):
        method = re.search(rf"(?ms)^    function {name}\(.*?^    }}", main)
        assert method
        methods.append(method[0].replace("Plasmoid.configuration", "settings"))
    qml = """
import QtQuick
import QtTest
import "ui" as Ui
import "ui/RetryLogic.js" as RetryLogic
TestCase {
    id: root
    name: "RecoveryActions"
    ListModel { id: rows }
    QtObject {
        id: settings
        property int autoRetryKnocks: 3
        property string stationFailures: "{}"
    }
    Ui.StationCare { id: stationCare; stations: rows; config: settings }
    property string _currentOrigUrl: ""
    property bool _wantsPlaying: true
    property bool _casting: false
    property bool _alarmStandingOrder: false
    property int _healRetryAttempts: 0
    property string _previewUrl: ""
    property bool isConnected: true
    property bool playing: false
    property string action: ""
    property var notices: []
    readonly property var run: ({name:"Radio", orig:"https://radio.example/live", profile:{}, rows:[]})
    function isPlaying() {return playing}
    function i18n(text, a, b) {return a === undefined ? text : text.arg(a).arg(b)}
    function notify(title, body, icon) {notices.push(body)}
    function refreshServer(row) {action = "row " + row}
    function stopWithFade(keepRecording) {action = keepRecording ? "cancel retry" : "stop"}
    function _mayKnock(attempt) {return true}
    METHODS

    function init() {
        rows.clear()
        rows.append({name:run.name, hostname:run.orig})
        _currentOrigUrl = run.orig
        _wantsPlaying = true; _casting = false; _alarmStandingOrder = false; playing = false
        _previewUrl = ""; _healRetryAttempts = 0; action = ""; notices = []
        stationCare.dismiss()
    }
    function test_reordered_retry() {
        stationFailure(run, "missing", true)
        rows.insert(0, {name:run.name, hostname:run.orig + "2"})
        verify(answerStationProblem(true))
        compare(action, "row 1")
        verify(!answerStationProblem(true))
    }
    function test_keep_cancels_wait_without_changing_the_list() {
        stationFailure(run, "missing", true)
        verify(answerStationProblem(false))
        compare(action, "cancel retry")
        compare(rows.get(0).hostname, run.orig)
        compare(stationCare.problem, null)
        _wantsPlaying = false; action = ""
        stationFailure(run, "failed", false)
        verify(answerStationProblem(false))
        compare(action, "")
    }
    function test_old_actions_cannot_stop_a_different_source() {
        stationFailure(run, "missing", true)
        _currentOrigUrl = run.orig + "2"
        verify(!answerStationProblem(false))
        _currentOrigUrl = run.orig
        playing = true
        verify(!answerStationProblem(false))
        playing = false; _previewUrl = run.orig
        verify(!answerStationProblem(true))
        _previewUrl = ""; _alarmStandingOrder = true
        verify(!answerStationProblem(false))
        compare(action, "")
    }
    function test_explanation_changes_without_another_notification() {
        stationFailure(run, "directory", true)
        compare(notices.length, 1)
        verify(notices[0].includes("Could not finish"))
        verify(notices[0].includes("for a few minutes"))
        _healRetryAttempts = 1
        stationFailure(run, "unverified", true)
        compare(stationCare.problem.reason, "unverified")
        compare(notices.length, 1)
        settings.autoRetryKnocks = 0
        _healRetryAttempts = 0
        stationFailure(run, "failed", true)
        verify(notices[1].includes("in the background"))
    }
}
"""
    (tmp_path / "tst_recovery.qml").write_text(
        qml.replace("METHODS", "\n".join(methods))
    )
    result = subprocess.run(
        [runner, "-input", str(tmp_path)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
