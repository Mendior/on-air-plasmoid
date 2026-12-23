# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Exercise the Stations page's discovery controls in a compact window."""

import os
import subprocess
from pathlib import Path

import pytest


def test_search_history_leaves_room_to_select_a_station(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    source = (ui / "FullRepresentation.qml").read_text()
    start = source.index("// ── Search 2.0 rail")
    end = source.index("PlasmaComponents3.ScrollView {\n                id: scrollView", start)
    discovery = source[start:end].replace("Plasmoid.configuration", "settings")
    (tmp_path / "tst_discovery.qml").write_text("""
import QtQuick
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import "ui"
import "ui/SearchLogic.js" as SearchLogic
import "ui/ViewLogic.js" as ViewLogic

Item {
    id: fullRepresentation
    width: 372
    height: 178
    property string webScopeCc: ""
    property string webHomeCc: "FI"
    property string webHomeName: "Finland"
    property string webSearchMode: "all"
    property string webSearchOrder: "votes"
    property bool extraDirectories: false
    property bool directoryPartial: false
    property var _rbTags: ["rock", "pop", "jazz", "dance", "classical", "news", "80s", "90s"]
    property var webHistory: ["Intense Radio FLAC", "Radio Paradise Main Mix", "Radio Kadi Saaremaa",
        "Classical Radio Finland", "Radio Swiss Classic", "BBC Radio Scotland", "Deutschlandfunk Kultur", "HitMix Suomi"]
    function i18n(s, value) { return value === undefined ? s : s.arg(value) }
    QtObject { id: root; property string searchFilter: filterField.text }
    QtObject { id: recovery; property bool requested: false }
    QtObject { id: settings; property bool showDiscoveryRow: true; property bool simpleView: false }

    ColumnLayout {
        id: listPage
        property bool recoverySearch: false
        anchors.fill: parent
        spacing: 0
        TextInput { id: filterField; Layout.preferredHeight: 44; Layout.fillWidth: true }
""" + discovery + """
        Item { id: stations; Layout.fillHeight: true; Layout.fillWidth: true }
    }
    TestCase {
        name: "StationSearchLayout"
        when: windowShown
        function button(parent, label) {
            for (var child of parent.children) {
                if (child.text === label && child.checkable !== undefined) return child
                var match = button(child, label)
                if (match) return match
            }
            return null
        }
        function test_select_station_or_recall_last_history_chip() {
            for (var query of ["320 kb/s", "FLAC"]) {
                var shortcut = button(listPage, query)
                verify(shortcut !== null, query)
                shortcut.clicked()
                compare(filterField.text, query)
                filterField.text = ""
            }
            var last = button(listPage, "HitMix Suomi")
            verify(last !== null)
            tryVerify(() => stations.height >= Kirigami.Units.gridUnit * 3, 1000,
                      "The open Stations page must leave room to click a whole saved station")
            last.forceActiveFocus()
            tryVerify(() => {
                var p = last.mapToItem(listPage, 0, 0)
                return p.y >= filterField.height && p.y + last.height <= stations.y + 1
            }, 1000, "Focusing a history button must scroll it into view")
            mouseClick(last, last.width / 2, last.height / 2)
            compare(filterField.text, "HitMix Suomi")
            settings.simpleView = true
            tryVerify(() => stations.height >= listPage.height - filterField.height)
            settings.simpleView = false
            tryVerify(() => stations.height < listPage.height - filterField.height)
            settings.showDiscoveryRow = false
            tryVerify(() => stations.height >= listPage.height - filterField.height)
        }
    }
}
""")
    result = subprocess.run(
        [runner, "-input", str(tmp_path)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
