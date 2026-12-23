# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The popup's long lists build rows for their window, not for their contents.

The face is built in a window that has no size yet, and a list nobody has
sized is as tall as everything in it, so it builds every row: opening the
popup over 1000 stations took 10.6 to 12.3 s and 770 MB. This builds the real
face the way the popup does (PlayerWindow makes it, PopupFace seats it) and
counts the rows each list makes.
"""

import os
import subprocess
from pathlib import Path

import pytest

QML = """
import QtQuick
import QtTest
import "ui"

TestCase {
    id: tc
    name: "PopupListRows"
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
    function isPlaying() { return false }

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
        property string downloadDirPath: MUSIC_DIR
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
        property int mediaStatus: 0
        property int playbackState: 0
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

    function openPopup() {
        var house = createTemporaryObject(houseComponent, tc)
        createTemporaryObject(popupComponent, tc, { "house": house, "width": 372, "height": 500 })
        verify(house.faceItem !== null, "no face was built")
        return house.faceItem
    }

    function cleanup() {
        root.view = 0
        stationsModel.clear()
        podcastEpSearchModel.clear()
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

    function listOf(item, wanted) {
        var list = find(item, v => v.delegate !== undefined && v.positionViewAtEnd !== undefined && wanted(v))
        verify(list !== null, "no such list on the face")
        return list
    }

    // The most rows the list has held at once, from here on.
    function watch(list) {
        var most = list.contentItem.children.length
        list.contentItem.childrenChanged.connect(() => most = Math.max(most, list.contentItem.children.length))
        return () => most
    }

    function test_the_first_open_builds_a_screenful_of_stations() {
        for (var i = 0; i < 1000; i++)
            stationsModel.append({ "name": "Station " + i, "hostname": "http://127.0.0.1/" + i,
                                   "favicon": "", "active": true, "codec": "", "bitrate": 0 })
        var face = openPopup()
        var stations = listOf(face, v => v.dragActive !== undefined)
        var most = watch(stations)
        tryCompare(stations, "count", 1000)
        wait(300)
        verify(most() > 0 && most() < 40, most() + " rows built over 1000 stations")
    }

    function test_downloaded_episodes_build_a_screenful() {
        root.view = 3
        var face = openPopup()
        var page = find(face, v => v.downloadsMode !== undefined)
        var downloads = listOf(page, v => v.model && String(v.model.folder).endsWith("/Podcasts"))
        var most = watch(downloads)
        tryCompare(downloads, "count", 200)   // the folder is read while the list is hidden
        wait(300)
        page.downloadsMode = true
        wait(300)
        verify(most() > 0 && most() < 40, most() + " rows built over 200 downloads")
    }

    function test_episode_hits_build_a_screenful() {
        for (var i = 0; i < 1000; i++)
            podcastEpSearchModel.append({ "title": "Episode " + i, "show": "s", "art": "", "url": "u" + i,
                                          "guid": "g" + i, "feed": "f", "dateMs": 0, "durationMs": 0 })
        root.view = 3
        var face = openPopup()
        var page = find(face, v => v.downloadsMode !== undefined)
        var hits = listOf(page, v => v.model === podcastEpSearchModel)
        var most = watch(hits)
        wait(300)   // nothing is typed yet, so the pane is hidden
        find(page, v => v.placeholderText !== undefined).text = "news"
        page.epSearchMode = true
        wait(300)
        verify(most() > 0 && most() < 40, most() + " rows built over 1000 episode hits")
    }
}
"""


def test_a_long_list_builds_rows_for_its_window(tmp_path: Path) -> None:
    runner = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")
    if not os.access(runner, os.X_OK):
        pytest.skip(f"no Qt 6 qmltestrunner at {runner}")
    ui = Path(__file__).resolve().parents[1] / "package/contents/ui"
    (tmp_path / "ui").symlink_to(ui, target_is_directory=True)
    music = tmp_path / "music"
    (music / "Podcasts").mkdir(parents=True)
    for i in range(200):
        (music / "Podcasts" / f"ep{i:04d}.mp3").write_bytes(b"")
    (tmp_path / "tst_rows.qml").write_text(QML.replace("MUSIC_DIR", f'"{music}"'))
    result = subprocess.run(
        [runner, "-input", str(tmp_path / "tst_rows.qml")],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, "\n".join(
        line for line in result.stdout.splitlines() if "QWARN" not in line) + result.stderr
