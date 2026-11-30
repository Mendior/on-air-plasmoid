# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Check where a saved station's delayed logo lands in the running widget."""

import os
import re
import subprocess
from pathlib import Path

import pytest


def test_backfilled_logo_follows_the_current_station(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    body = re.search(
        r"(?ms)^    function _favBackfillCommit\(\).*?^    }",
        (ui / "main.qml").read_text(),
    )
    assert body
    (tmp_path / "tst_backfill.qml").write_text(
        """
import QtQuick
import QtTest
import "ui/FaviconLogic.js" as FaviconLogic
TestCase {
    id: root
    name: "LogoArrival"
    property bool _favBackfillBusy: false
    property var _favBackfillFound: ({})
    property bool _reorderKeepPlaying: false
    property string _currentOrigUrl: ""
    property string currentStation: ""
    property string currentStationFavicon: ""
    QtObject { id: cfg; property string servers: "" }
"""
        + body[0].replace("Plasmoid.configuration.servers", "cfg.servers")
        + """
    function test_late_logo_data() {
        return [{tag:"still listening"}, {tag:"same name on a different stream"},
                {tag:"different name on the same stream"}, {tag:"stopped"},
                {tag:"active logo already set"}, {tag:"saved logo already set"},
                {tag:"legacy missing value"}, {tag:"another active local image"}]
    }
    function test_late_logo(data) {
        const host = "https://stream.example/kadi"
        const logo = "https://kadi.example/logo.jpg"
        const other = "https://other.example/logo.png"
        const keepSaved = data.tag === "saved logo already set"
        const missing = data.tag === "legacy missing value" ? "null" : ""
        cfg.servers = JSON.stringify([{name:"Kadi", hostname:host, favicon:keepSaved ? other : missing}])
        root.currentStation = "Kadi"
        root._currentOrigUrl = host
        root.currentStationFavicon = missing
        root._favBackfillFound = ({[host]:logo})
        if (data.tag === "same name on a different stream") root._currentOrigUrl = "https://other.example/live"
        if (data.tag === "different name on the same stream") root.currentStation = "Other"
        if (data.tag === "stopped") root.currentStation = ""
        if (data.tag === "active logo already set" || keepSaved) root.currentStationFavicon = other
        if (data.tag === "another active local image") root.currentStationFavicon = "file:///tmp/local-logo.png"
        const expected = data.tag === "still listening" || missing ? logo : root.currentStationFavicon
        root._favBackfillCommit()
        compare(JSON.parse(cfg.servers)[0].favicon, keepSaved ? other : logo)
        compare(root.currentStationFavicon, expected, "The delayed logo must follow the station still on screen")
    }
}
"""
    )
    result = subprocess.run(
        [runner, "-input", str(tmp_path)],
        capture_output=True,
        text=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
