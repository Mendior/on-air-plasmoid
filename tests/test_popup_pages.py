# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The Podcasts page's ways in and out, on the applet's own blocks."""

import threading
import time
from pathlib import Path

from qmlblocks import UI, block, run_qml

FACE = (UI / "FullRepresentation.qml").read_text(encoding="utf-8")


def test_deleting_the_last_download_leaves_the_empty_list(tmp_path: Path) -> None:
    episode = tmp_path / "Music/Podcasts/episode.mp3"
    episode.parent.mkdir(parents=True)
    episode.write_bytes(b"x")
    ready = tmp_path / "ready"

    # QML cannot remove a file; this side does it once the list has read it
    def delete_when_listed() -> None:
        for _ in range(1500):
            if ready.exists():
                episode.unlink()
                return
            time.sleep(0.02)

    helper = threading.Thread(target=delete_when_listed, daemon=True)
    helper.start()
    qml = """
import QtQuick
import QtTest
import Qt.labs.folderlistmodel
import "ui/PathLogic.js" as PathLogic

Item {
    id: root
    property bool _musicDirEnsured: true
    property string downloadDirPath: "MUSIC"
    Item { id: podcastPage; property bool downloadsMode: false }
FOLDER
    TestCase {
        name: "LastDownload"
        function test_the_view_goes_back_to_the_shows() {
            tryCompare(podcastFolder, "count", 1, 5000)
            podcastPage.downloadsMode = true
            const listed = new XMLHttpRequest()
            listed.open("PUT", "READY", false)
            listed.send("1")
            tryCompare(podcastFolder, "count", 0, 10000)
            verify(!podcastPage.downloadsMode, "left on an empty list whose button is hidden")
        }
    }
}
"""
    qml = qml.replace("MUSIC", str(tmp_path / "Music")).replace("READY", ready.as_uri())
    run_qml(tmp_path, qml.replace("FOLDER", block(FACE, "id: podcastFolder")), QML_XHR_ALLOW_FILE_WRITE="1")
    helper.join(timeout=5)


def test_podcast_downloads_opens_the_downloads(tmp_path: Path) -> None:
    click = block(FACE, "podcastPage.downloadsMode = true").replace(
        "onClicked: {", "function openDownloads() {", 1)
    shown = FACE[FACE.index("visible: !podcastPage.showingEpisodes && podcastPage.downloadsMode") :]
    shown = shown[: shown.index("PlasmaComponents3.ScrollBar")]
    state = [line for line in FACE.split("\n")
             if line.strip().startswith(("readonly property bool showingEpisodes:",
                                         "readonly property bool searching:"))]
    assert len(state) == 2
    run_qml(tmp_path, """
import QtQuick
import QtTest

Item {
    id: root
    width: 100
    height: 100
    property string podcastEpisodesFor: ""
    property string podcastFeedError: ""
    property int view: 2
    Item {
        id: podcastPage
        anchors.fill: parent
        property bool downloadsMode: false
        property bool trendingMode: false
STATE
        TextInput { id: podSearchField }
        Item {
            id: downloadsList
            SHOWN
        }
    }
CLICK
    TestCase {
        name: "PodcastDownloads"
        when: windowShown
        function test_open_data() {
            return [{tag: "a show open", feed: "https://example.invalid/feed.xml", query: ""},
                    {tag: "a search typed", feed: "", query: "jazz"}]
        }
        function test_open(data) {
            podcastPage.downloadsMode = false
            podcastPage.trendingMode = true
            root.view = 2
            root.podcastEpisodesFor = data.feed
            root.podcastFeedError = "This address is not a podcast feed."
            podSearchField.text = data.query
            root.openDownloads()
            compare(root.view, 3)
            verify(downloadsList.visible, "another part of the Podcasts page opened")
            compare(root.podcastFeedError, "")
        }
    }
}
""".replace("STATE", "\n".join(state)).replace("SHOWN", shown).replace("CLICK", click))


def test_ctrl_f_works_on_a_kirigami_with_a_single_focus_key(tmp_path: Path) -> None:
    # Kirigami had one focusSequence until 6.18. This stand-in is that older one.
    older = tmp_path / "older/org/kde/kirigami"
    older.mkdir(parents=True)
    (older / "qmldir").write_text("module org.kde.kirigami\nSearchField 2.20 SearchField.qml\n")
    (older / "SearchField.qml").write_text("""
import QtQuick
TextInput {
    id: field
    property alias focusSequence: key.sequence
    focusSequence: StandardKey.Find
    Shortcut { id: key; onActivated: field.forceActiveFocus() }
}
""")
    run_qml(tmp_path, """
import QtQuick
import QtTest
import "ui"

Item {
    id: root
    width: 200
    height: 100
    property int view: 0
    PageSearchField { id: stations; inFront: root.view === 0 }
    PageSearchField { id: podcasts; inFront: root.view === 3 }
    TestCase {
        name: "OlderKirigami"
        when: windowShown
        function test_the_page_in_front_gets_the_keys() {
            for (const [view, field] of [[0, stations], [3, podcasts], [0, stations]]) {
                root.view = view
                root.forceActiveFocus()
                keySequence(StandardKey.Find)
                tryVerify(() => field.activeFocus, 1000, "Ctrl+F reached no field on page " + view)
            }
        }
    }
}
""", QML_IMPORT_PATH=str(tmp_path / "older"))


def test_ctrl_f_reaches_the_search_field_in_front(tmp_path: Path) -> None:
    # The popup's own line for the view of the pages: what it says about keys
    # is part of what Ctrl+F meets.
    view = next(line.strip() for line in FACE.split("\n") if line.strip().startswith("id: swipeView"))
    run_qml(tmp_path, """
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import "ui"

Item {
    id: root
    width: 400
    height: 300
    property int view: 0
    property string searchFilter: ""
    property string podcastFeedError: ""
    property string podcastEpisodesFor: ""
    function i18n(s) { return s }
    QQC2.SwipeView {
        VIEW
        anchors.fill: parent
        currentIndex: root.view
        ColumnLayout {
            Item { id: listPage; property string unavailableUrl: ""; property bool recoverySearch: false }
STATIONS
        }
        Item {}
        Item {}
        ColumnLayout {
            Item { id: podcastPage; readonly property bool showingEpisodes: root.podcastEpisodesFor !== "" }
            Timer { id: podSearchDebounce }
PODCASTS
        }
    }
    TestCase {
        name: "CtrlF"
        when: windowShown
        function test_front_page_data() {
            return [{tag: "stations", view: 0}, {tag: "podcasts", view: 3},
                    {tag: "an open show", view: 3, show: "https://example.invalid/feed.xml"},
                    {tag: "stations, a show left open", view: 0, show: "https://example.invalid/feed.xml"}]
        }
        function test_front_page(data) {
            root.podcastEpisodesFor = ""
            root.view = data.view
            tryCompare(swipeView, "currentIndex", data.view)
            const field = data.view === 0 ? filterField : podSearchField
            field.text = "old words"
            field.deselect()
            root.forceActiveFocus()
            root.podcastEpisodesFor = data.show || ""
            root.podcastFeedError = "This address is not a podcast feed."
            keySequence(StandardKey.Find)
            tryVerify(() => field.activeFocus, 1000, "Ctrl+F reached no field")
            verify(field.visible, "typing would go into a hidden field")
            compare(field.selectedText, "old words")
            // Only the page in front lets go of its show, as its back button does.
            compare(root.podcastEpisodesFor, data.view === 3 ? "" : data.show || "")
            if (data.view === 3 && data.show) compare(root.podcastFeedError, "")
            // Back on the shows the field answers for itself again.
            root.forceActiveFocus()
            verify(!field.activeFocus)
            keySequence(StandardKey.Find)
            tryVerify(() => field.activeFocus, 1000, "Ctrl+F reached no field a second time")
        }
    }
}
""".replace("VIEW", view).replace("STATIONS", block(FACE, "id: filterField"))
            .replace("PODCASTS", block(FACE, "id: podSearchField")))
