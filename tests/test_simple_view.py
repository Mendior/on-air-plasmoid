# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Switch layouts with a real station toolbar and the applet's tab controller."""

import os
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("simple_at_start", [False, True])
def test_simple_view_can_be_left_as_it_was_entered(
    tmp_path: Path, simple_at_start: bool
) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    app = (ui / "main.qml").read_text()
    tabs = app[
        app.index("property int lastPlay:") : app.index(
            "// Only a definite Disconnected"
        )
    ]
    face = (ui / "FullRepresentation.qml").read_text()
    bar = face[face.index("id: listPage") : face.index("// ── Search 2.0 rail")]
    keys = face[
        face.index("function typeToSearch(") : face.index("function useDirectory(")
    ]
    start = face.index("\n    }", face.index("function onFavoriteNamesChanged()")) + 6
    reset = face[start : face.index("\n    Component.onCompleted:", start)]
    start = face.rindex("RowLayout {", 0, face.index("id: actionsRow"))
    actions = face[start : face.index("// Episode actions", start)]
    qml = """
import QtQuick
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import "ui"
import "ui/ViewLogic.js" as ViewLogic

Item {
    id: root
    width: 320
    height: 236
    property color accent: "green"
    property color accentTextOn: "black"
    property bool favoritesOnly: false
    property var favoriteNames: []
    property string searchFilter: ""
    property bool checkingDirectory: false
    property bool _wantsPlaying: false
    property bool _alarmStandingOrder: false
    property bool isConnected: true
    property string answer: ""
    property QtObject care: QtObject {
        property var problem: null
        readonly property int index: problem ? 2 : -1
    }
    function failureText(reason) { return "No other address was found for this station." }
    function answerStationProblem(retry) {
        answer = retry ? "retry" : "keep"
        care.problem = null
        return true
    }
    property bool _casting: false
    property bool faceShown: true
    property string currentStation: ""
    property string trackTitle: "Song"
    property string _previewUrl: ""
    property string _voteStatus: ""
    property string _currentOrigUrl: ""
    property bool recording: false
    property bool _recScheduled: false
    property bool recOnDisk: false
    property bool downloading: false
    property bool thrifty: true
    function recStop() { recording = false }
    function isFavorite(name) { return favoriteNames.indexOf(name) !== -1 }
    function isCurrentTrackLiked() { return false }
    function isPlaying() { return false }
    function i18n(s) { return s }
    QtObject {
        id: settings
        property bool simpleView: START_SIMPLE
        property bool showSearchRow: true
        property bool rememberLastTab: true
        property int lastTab: 3
        property bool showStationsTab: false
        property bool showPlayingTab: false
        property bool showMusicTab: true
        property bool showPodcastsTab: true
        property bool showTimersTab: true
    }
    TABS
    Component.onCompleted: _ensureViewVisible()
    Item {
        id: fullRepresentation
        anchors.fill: parent
        property bool directoriesAvailable: true
        property bool extraDirectories: false
        property bool songSearchAvailable: true
        property bool _podcastPlaying: false
        property bool _localPlayback: false
        property string webScopeCc: ""
        property string webScopeName: ""
        property string webSearchMode: "language"
        property var _rbTags: ["jazz"]
        property string query: ""
        function runWebSearch(text) { query = text }
        KEYS
        RESET
        ACTIONS
        ColumnLayout {
            BAR
            anchors.fill: parent
            Item {
                id: stationView
                Layout.fillHeight: true
                Layout.fillWidth: true
                function positionViewAtBeginning() {}
            }
        }
    }
    TestCase {
        name: "SimpleView"
        when: windowShown

        function test_station_outage_actions_in_both_views() {
            for (const simple of [false, true]) {
                settings.simpleView = simple
                settings.showSearchRow = false
                const issue = {name: "Deep House Lounge", reason: "missing", query: "deep house"}
                root.care.problem = issue
                const retry = findChild(listPage, "retryStation")
                const similar = findChild(listPage, "similarStations")
                const keep = findChild(listPage, "keepStation")
                verify(retry && similar && keep, "All three actions should be reachable in the station list")
                tryVerify(() => retry.visible && similar.visible && keep.visible)
                tryVerify(() => stationView.y >= retry.height)
                waitForRendering(retry, 150)
                verify(stationView.height >= 48)
                for (const b of [retry, similar, keep]) {
                    const p = b.mapToItem(listPage, 0, 0)
                    verify(p.x >= 0 && p.x + b.width <= listPage.width + 1)
                }
                mouseClick(retry)
                compare(root.answer, "retry")
                root.care.problem = issue
                waitForRendering(keep, 150)
                mouseClick(keep)
                compare(root.answer, "keep")
                root.care.problem = issue
                fullRepresentation.webScopeCc = "FI"
                waitForRendering(similar, 150)
                mouseClick(similar)
                compare(root.care.problem, null)
                compare(fullRepresentation.webScopeCc, "")
                compare(fullRepresentation.webSearchMode, "all")
                compare(fullRepresentation.query, "deep house")
                compare(filterField.text, "deep house")
                verify(filterField.visible)
                compare(settings.simpleView, simple)
                verify(!settings.showSearchRow)
                filterField.clear()
                verify(!filterField.visible)
            }
            settings.showSearchRow = true
            settings.simpleView = START_SIMPLE
        }

        function test_return_to_the_same_custom_layout() {
            if (START_SIMPLE) {
                compare(root.view, 0)
                compare(root.shownViews(), [true, true, false, false, false])
                root.view = 1
                settings.simpleView = false
            }
            compare(root.view, 3)
            compare(root.shownViews(), [false, false, true, true, true])
            root.view = 4
            settings.simpleView = true
            compare(root.shownViews(), [true, true, false, false, false])
            compare(root.view, 0)
            root.view = 1
            root.view = 2
            compare(root.view, 1, "A swipe opened the hidden library")
            compare(settings.lastTab, 4, "The regular layout lost its saved page")
            settings.simpleView = false
            compare(root.shownViews(), [false, false, true, true, true])
            compare(root.view, 4)
        }

        function test_search_and_empty_favorites() {
            settings.simpleView = false
            filterField.text = "Jazz"
            filterField.forceActiveFocus()
            fullRepresentation.query = "Jazz"
            fullRepresentation.webScopeCc = "FI"
            settings.simpleView = true
            verify(!filterField.visible)
            verify(!filterField.activeFocus)
            compare(root.searchFilter, "")
            compare(fullRepresentation.webScopeCc, "")
            compare(fullRepresentation.query, "")
            verify(!fullRepresentation.typeToSearch({text: "g", modifiers: 0}))
            const button = findChild(listPage, "simpleFavorites")
            verify(button && !button.visible, "No favorites yet, so show the full list")
            root.favoriteNames = ["KEXP"]
            tryVerify(() => button.visible && button.y >= Kirigami.Units.smallSpacing
                      && stationView.y - button.y - button.height >= Kirigami.Units.smallSpacing)
            verify(stationView.height >= 120 && button.width <= listPage.width)
            mouseClick(button)
            verify(root.favoritesOnly)
            root.favoriteNames = []
            verify(button.visible && button.checked)
            mouseClick(button)
            verify(!root.favoritesOnly, "An empty favorites list has no way back")
            verify(!button.visible)
            settings.simpleView = false
            verify(filterField.visible)
            compare(filterField.text, "")
        }

        function test_switch_back_to_a_list_without_a_favorites_button() {
            settings.simpleView = false
            settings.showSearchRow = false
            settings.rememberLastTab = false
            root.view = 2
            settings.simpleView = true
            root.favoritesOnly = true
            settings.simpleView = false
            compare(root.view, 2)
            verify(!root.favoritesOnly)
            verify(!settings.showSearchRow)
            verify(!filterField.visible)
        }

        function test_when_recording_the_stop_button_stays() {
            root.currentStation = "KEXP"
            root.recording = true
            settings.simpleView = true
            const buttons = () => Array.from(actionsRow.children).filter(b => b.visible && b.iconName)
            compare(buttons().map(b => b.iconName), ["non-starred-symbolic", "media-record"])
            verify(buttons()[1].enabledState)
            buttons()[1].clicked()
            verify(!root.recording)
            compare(buttons().map(b => b.iconName), ["non-starred-symbolic"])
            settings.simpleView = false
            compare(buttons().length, 6)
        }
    }
}
"""
    qml = (
        qml.replace("TABS", tabs)
        .replace("BAR", bar)
        .replace("KEYS", keys)
        .replace("RESET", reset)
    )
    qml = qml.replace("START_SIMPLE", str(simple_at_start).lower()).replace(
        "ACTIONS", actions
    )
    (tmp_path / "tst_simple.qml").write_text(
        qml.replace("Plasmoid.configuration", "settings")
    )
    result = subprocess.run(
        [runner, "-input", str(tmp_path)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
