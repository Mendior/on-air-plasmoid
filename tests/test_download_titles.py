# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Exercise the two title-cleanup paths at the applet's downloader boundary."""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_download_button_keeps_the_requested_recording(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    main = (ui / "main.qml").read_text()
    start = re.search(r"(?ms)^    function downloadTrack\(raw\).*?^    }", main)
    receive = re.search(
        r'(?ms)^            if \(cmd.indexOf\(": AI_CLEAN;"\) === 0\) \{.*?^            }',
        main,
    )
    assert start and receive
    suite = tmp_path / "tst_download.qml"
    suite.write_text(
        """
import QtQuick
import QtTest
import "ui/TrackLogic.js" as TrackLogic

TestCase {
    id: root
    name: "Download"
    property bool downloading: false
    property bool enabledHelper: false
    property string _dlPendingRaw: ""
    property string query: ""
    property string command: ""
    Timer { id: dlGuardTimer }
    function _startDownload(value) { query = value }
    function _cleanQueryLocal(value) { return TrackLogic.cleanQueryLocal(value) }
    QtObject { id: executable; function exec(value) { root.command = value } }
    function test_edition_data() {
        const raw = "Moloko - Sing It Back (Boris Musical Mix) [128 kbps]"
        const want = "Moloko - Sing It Back (Boris Musical Mix)"
        return [
            {tag:"local", raw:raw, reply:null, want:want},
            {tag:"helper omits the mix", raw:raw, reply:"Moloko - Sing It Back", want:want},
            {tag:"helper substitutes another mix", raw:raw, reply:"Moloko - Sing It Back (Original Mix)", want:want},
            {tag:"different song with the same credit", raw:raw, reply:"Moloko - Familiar Feeling (Boris Musical Mix)", want:want},
            {tag:"different artist with the same credit", raw:raw, reply:"Someone Else - Sing It Back (Boris Musical Mix)", want:want},
            {tag:"broadcast gives the mix after a dash", raw:"Moloko - Sing It Back - Boris Musical Mix", reply:"Moloko - Sing It Back", want:want},
            {tag:"empty helper", raw:raw, reply:"", want:want},
            {tag:"helper keeps the mix", raw:raw, reply:want, want:want},
            {tag:"station text", raw:"NOW PLAYING: Queen - Radio Ga Ga (station ident: 128 kbps)",
             reply:null, want:"Queen - Radio Ga Ga"},
            {tag:"live stream label", raw:"Queen - Radio Ga Ga [LIVE STREAM: 128 kbps]", reply:null, want:"Queen - Radio Ga Ga"},
            {tag:"artist and song are not versions", raw:"Live - The Mix [256 kbps]", reply:null, want:"Live - The Mix"},
            {tag:"helper fixes artist spelling", raw:"Qveen - Radio Ga Ga [128 kbps]",
             reply:"Queen - Radio Ga Ga", want:"Queen - Radio Ga Ga"}
        ]
    }
    function test_edition(data) {
        downloading = false; command = ""; query = ""
        enabledHelper = data.reply !== null
        downloadTrack(data.raw)
        if (enabledHelper) {
            verify(command.startsWith(": AI_CLEAN;"))
            receive(command, data.reply)
        }
        compare(query, data.want)
    }
"""
        + start[0].replace("Plasmoid.configuration.aiHelperEnabled", "enabledHelper")
        + "\nfunction receive(cmd, stdout) {\n"
        + receive[0]
        + "\n}\n}\n"
    )
    result = subprocess.run(
        [runner, "-input", str(suite)],
        capture_output=True,
        text=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
