# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Run the applet's playback bindings with a local player and Cast session."""

import os
import re
import subprocess
from pathlib import Path
from xml.etree import ElementTree

import pytest

CONTENTS = Path(__file__).resolve().parents[1] / "package" / "contents"


def test_playback_sleep_is_opt_in() -> None:
    config = ElementTree.parse(CONTENTS / "config" / "main.xml")
    entry = config.find(".//{*}entry[@name='preventSleep']")
    assert entry is not None and entry.get("type") == "bool"
    assert entry.findtext("{*}default") == "false"


def test_playback_sleep_uses_the_listener_and_confirmed_receivers(
    tmp_path: Path,
) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip("Qt 6 qmltestrunner is unavailable")
    ui = CONTENTS / "ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    main = (ui / "main.qml").read_text()
    block = re.search(r"(?ms)^    PlaybackSleepControl \{(.*?)^    }", main)
    assert block, "the applet has no playback sleep control"
    bindings = (
        block[1]
        .replace("Plasmoid.configuration.", "cfg.")
        .replace("CastPlaybackWatcher {", "Ui.CastPlaybackWatcher {")
    )
    dispatch = re.search(r"(?m)^ +var sleepReply = .*\n +if \(sleepReply\).*", main)
    assert dispatch, "the applet has no Cast playback status reply handler"
    suite = tmp_path / "tst_playback.qml"
    suite.write_text(
        """
import QtQuick
import QtTest
import "ui" as Ui
import "ui/CastLogic.js" as CastLogic
TestCase {
    id: root
    name: "PlaybackSleepWiring"
    property bool local: false
    property bool _casting: false
    property string _castCurrentUrl: "https://radio.example/live"
    property var _castTargets: [{uuid: "speaker"}, {uuid: "refused"}]
    property var _castSession: CastLogic.fresh()
    property var requests: []
    property bool recording: true
    property bool _wantsPlaying: true
    function isPlaying() { return local }
    function _castExec(tag, argv) { requests.push([tag, argv]) }
    function exited(cmd, exitCode, stdout) {
"""
        + dispatch[0]
        + """
    }
    QtObject { id: cfg; property bool preventSleep: false }
    Ui.PlaybackSleepControl {
        sourceComponent: Component { QtObject {} }
"""
        + bindings
        + """
    }
    function init() {
        cfg.preventSleep = false
        local = false
        _casting = false
        _castSession = CastLogic.fresh()
        requests = []
    }
    function test_local_and_remote_playback() {
        local = true
        compare(sleepControl.active, false)
        cfg.preventSleep = true
        compare(sleepControl.active, true)
        local = false
        compare(sleepControl.active, false)
        _castSession = CastLogic.tried(_castSession, "speaker", 1)
        _casting = true
        compare(sleepControl.active, false)
        _castSession = CastLogic.answered(_castSession, "speaker", 1, true, "ok").session
        compare(sleepControl.active, false)
        tryCompare(requests, "length", 1)
        const [tag, args] = requests[0]
        compare(args[0], "playback-status")
        compare(args[1], _castCurrentUrl)
        compare(JSON.parse(args[2]), [{uuid: "speaker"}])
        exited(": " + tag + "; python3 cast.py ... # 10", 0, "__CAST_PLAYING__")
        compare(sleepControl.active, true)
        const request = sleepControl.item
        local = true
        local = false
        compare(sleepControl.item, request, "a playing receiver keeps the same suspend request")
        compare(requests.length, 1)
        _castSession = CastLogic.ended(_castSession)
        _casting = false
        compare(sleepControl.active, false)
    }
    function test_turning_off_local_sound_during_a_shared_broadcast() {
        cfg.preventSleep = true
        local = true
        const request = sleepControl.item
        _castSession = CastLogic.tried(CastLogic.fresh(), "speaker", 2)
        _casting = true
        compare(requests.length, 0)
        _castSession = CastLogic.answered(_castSession, "speaker", 2, true, "ok").session
        tryCompare(requests, "length", 1, 500)
        exited(": " + requests[0][0] + "; python3 cast.py ... # 12", 0, "__CAST_PLAYING__")
        local = false
        compare(sleepControl.item, request)
        local = true
        castPlayback.check()
        exited(": " + requests[1][0] + "; python3 cast.py ... # 13", 0, "__CAST_INACTIVE__")
        compare(sleepControl.item, request)
        local = false
        compare(sleepControl.active, false)
        castPlayback.check()
        exited(": " + requests[2][0] + "; python3 cast.py ... # 14", 1, "__CAST_PLAYING__")
        compare(sleepControl.active, false)
    }
    function test_local_sound_stops_while_the_first_status_is_in_flight_data() {
        return [
            {tag: "playing", status: "__CAST_PLAYING__", held: true},
            {tag: "paused", status: "__CAST_INACTIVE__", held: false},
            {tag: "unreachable", status: "__CAST_UNKNOWN__", held: false},
            {tag: "error", status: "", held: false}
        ]
    }
    function test_local_sound_stops_while_the_first_status_is_in_flight(data) {
        cfg.preventSleep = true
        local = true
        const request = sleepControl.item
        _castSession = CastLogic.tried(_castSession, "speaker", 3)
        _casting = true
        _castSession = CastLogic.answered(_castSession, "speaker", 3, true, "ok").session
        tryCompare(requests, "length", 1, 500)
        local = false
        compare(sleepControl.item, request, "keep the local request until the receiver answers")
        exited(": " + requests[0][0] + "; python3 cast.py ... # 15", 0, data.status)
        compare(sleepControl.item, data.held ? request : null)
    }
}
"""
    )
    result = subprocess.run(
        [runner, "-input", str(suite)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
