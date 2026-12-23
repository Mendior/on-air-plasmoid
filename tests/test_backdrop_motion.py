# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The light behind the player moves only while a station plays.

It drifted under a stopped radio in the popup and the window, about a tenth of
a processor core for a picture nobody was listening to. Builds the real face the
way the popup does, and draws the backdrop alone for a radio never played.
"""

import os
import subprocess
from pathlib import Path

import pytest

QML = """
import QtQuick
import QtMultimedia
import QtTest
import "ui"

TestCase {
    id: tc
    name: "BackdropMotion"
    width: 400; height: 600
    visible: true
    when: windowShown

    // The face takes these from the shell it is built in, main.qml.
    property bool isError: false
    property bool isConnected: true
    property int lastPlay: -1
    function i18n(s) { return s }
    function i18nc(c, s) { return s }
    function i18np(s, p, n) { return n === 1 ? s : p }
    function i18ncp(c, s, p, n) { return n === 1 ? s : p }
    function isPlaying() { return playMusic.playbackState === MediaPlayer.PlayingState }

    Item {
        id: root
        property bool faceShown: true
        property int view: 0
        property string searchFilter: ""
        property bool favoritesOnly: false
        property var favoriteNames: []
        property bool planar: false
        property bool thrifty: false
        property int _accentMode: 0
        property color accent: "green"
        property color accentTeal: "teal"
        property string podcastEpisodesFor: ""
        property string downloadDirPath: ""
        property bool _musicDirEnsured: true
        signal musicDirReady()
        function viewVisible(i) { return true }
        function episodeState() { return "" }
    }
    ListModel { id: stationsModel; dynamicRoles: true }
    ListModel { id: podcastEpisodesModel }
    ListModel { id: podcastSearchModel }
    ListModel { id: podcastTrendingModel }
    ListModel { id: podcastSubsModel }
    ListModel { id: podcastEpSearchModel }
    ListModel { id: historyModel }
    ListModel { id: likedModel }
    QtObject {
        id: playMusic
        property int mediaStatus: MediaPlayer.NoMedia
        property int playbackState: MediaPlayer.StoppedState
        property string source: ""
        property real position: 0
        property real duration: 0
        property var metaData: null
        property string errorString: ""
    }

    // The same pieces main.qml puts together.
    Component { id: faceComponent; FullRepresentation { anchors.fill: parent; focus: true } }
    Component { id: houseComponent; PlayerWindow { face: faceComponent } }
    Component { id: popupComponent; PopupFace {} }
    Component {
        id: neverPlayed
        PlayerBackdrop {
            width: 400; height: 600
            plain: false; motionAllowed: false; streamActive: false; playingPage: true
            accent: "green"; accentTeal: "teal"; artwork: ""
        }
    }

    function init() {
        root.planar = false
        root.thrifty = false
        playMusic.playbackState = MediaPlayer.StoppedState
        playMusic.mediaStatus = MediaPlayer.NoMedia
    }

    function find(item, wanted) {
        if (wanted(item)) return item
        var kids = item.children || []
        for (var i = 0; i < kids.length; i++) {
            var found = find(kids[i], wanted)
            if (found) return found
        }
        return null
    }

    function test_the_light_moves_only_under_a_playing_station_data() {
        return [{tag: "popup and window", planar: false}, {tag: "desktop", planar: true}]
    }
    function test_the_light_moves_only_under_a_playing_station(data) {
        root.planar = data.planar
        var house = createTemporaryObject(houseComponent, tc)
        createTemporaryObject(popupComponent, tc, { "house": house, "width": 372, "height": 500 })
        var backdrop = find(house.faceItem, v => v.motionAllowed !== undefined)
        var light = find(backdrop, v => v.drifting !== undefined)
        var patch = light.children[0]

        verify(!light.drifting, "a radio that never played moves")
        var at = patch.x
        wait(300)
        compare(patch.x, at)

        playMusic.playbackState = MediaPlayer.PlayingState
        playMusic.mediaStatus = MediaPlayer.BufferedMedia
        verify(light.drifting, "a playing station stands still")
        tryVerify(() => patch.x !== at)

        playMusic.playbackState = MediaPlayer.StoppedState
        verify(!light.drifting, "a stopped station still moves")
        playMusic.playbackState = MediaPlayer.PlayingState
        root.thrifty = true
        verify(!light.drifting, "the battery saver is not obeyed")
    }

    function test_a_radio_that_never_played_still_has_its_light() {
        var backdrop = createTemporaryObject(neverPlayed, tc)
        wait(300)
        var picture = grabImage(backdrop)
        // The first patch hangs over the top left corner, the right edge is bare.
        verify(!Qt.colorEqual(picture.pixel(40, 60), picture.pixel(390, 300)), "the backdrop is empty")
    }
}
"""


def test_the_backdrop_moves_only_while_a_station_plays(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    (tmp_path / "tst_backdrop.qml").write_text(QML, encoding="utf-8")
    result = subprocess.run(
        [runner, "-input", str(tmp_path / "tst_backdrop.qml")],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, encoding="utf-8", timeout=60, check=False,
    )
    assert result.returncode == 0, "\n".join(
        line for line in result.stdout.splitlines() if "QWARN" not in line) + result.stderr
