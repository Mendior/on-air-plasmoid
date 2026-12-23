# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Exercise the popup's removal method against two saved names sharing a stream."""

import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "package/contents/ui"
RUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")


def test_removing_a_shared_stream_row(tmp_path: Path) -> None:
    if not os.access(RUNNER, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {RUNNER}; the qml job has one")
    # The same counters and config change handler as the independent list-write
    # fixtures, with the actual trash and write methods from the applet.
    harness = (ROOT / "tests/qml/tst_listwrite.qml").read_text()
    main = (UI / "main.qml").read_text()
    for name in ("removeStation", "_listWrite"):
        method = rf"(?ms)^    function {name}\(.*?^    }}"
        source = re.search(method, main)
        assert source
        harness, hits = re.subn(method, lambda _, body=source[0]: body, harness)
        assert hits == 1
    for name in ("_isAuditionedStation", "_markLastStation"):
        source = re.search(rf"(?ms)^    function {name}\(.*?^    }}", main)
        assert source, name
        harness = harness.replace("    TestCase {", source[0] + "\n    TestCase {", 1)
    (tmp_path / "ui").symlink_to(UI, target_is_directory=True)
    harness = harness.replace("../../package/contents/ui/", "ui/").replace(
        "Plasmoid.configuration.servers", "cfg.servers"
    ).replace("Plasmoid.configuration.lastStation", '""')
    harness = harness.replace(
        "import QtTest", 'import QtTest\nimport "ui/DoorLogic.js" as DoorLogic\n'
        'import "ui/ReorderLogic.js" as ReorderLogic\nimport "ui/SearchLogic.js" as SearchLogic'
    )
    harness = harness.replace("    TestCase {", """
    function _orderSpent() { _wantsPlaying = false; _orphanOrder = null; _healRetryAttempts = 0; healRetryTimer.stop() }
    property string _currentResolvedUrl: _currentOrigUrl
    property int _previewSeq: 0
    property var _lastAudition: null
    property var _orphanOrder: null
    property int _healRetryAttempts: 2
    property bool _casting: false
    Timer { id: healRetryTimer }
    Timer { id: netResumeTimer }
    function _icyStreamTarget(s) { return s }
    TestCase {
        function test_shared_data() {
            return [{tag: "audible"}, {tag: "recovering"}, {tag: "stale"}, {tag: "ordered"},
                    {tag: "filtered"}, {tag: "unfiltered"}]
        }
        function test_shared(data) {
            root._healRetryAttempts = 2
            cfg.servers = JSON.stringify([{name: "A", hostname: a, active: true},
                                          {name: "B", hostname: a, active: true}])
            var removeB = data.tag === "filtered" || data.tag === "unfiltered"
            playRow(removeB ? 0 : 1)
            if (data.tag === "recovering") playMusic.on = false
            var own = data.tag === "ordered"
            var stale = data.tag === "stale"
            var rows = ReorderLogic.buildFilteredRows(JSON.parse(cfg.servers), [],
                                                       data.tag === "filtered" ? "B" : "", false)
            var target = rows[own || data.tag === "unfiltered" ? 1 : 0]
            root.removeStation(target.originalIndex, stale ? "Missing" : target.name, target.hostname)
            settle()
            compare(stationsModel.count, stale ? 2 : 1)
            compare(root._wantsPlaying, !own)
            compare(playMusic.stops, own ? 1 : 0)
            compare(playMusic.on, !own && data.tag !== "recovering")
            compare(root._healRetryAttempts, own ? 0 : 2)
            if (!own) compare(stationsModel.get(root.lastPlay).name, removeB ? "A" : "B")
        }
""")
    suite = tmp_path / "tst_shared.qml"
    suite.write_text(harness)
    result = subprocess.run(
        [RUNNER, "-silent", "-input", str(suite), "ListWrite::test_shared"],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, capture_output=True, text=True,
        timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
