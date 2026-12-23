# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""What fits in the popup, measured on the applet's own blocks."""

from pathlib import Path

from qmlblocks import UI, block, run_qml

FACE = (UI / "FullRepresentation.qml").read_text(encoding="utf-8")

PRELUDE = """
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import "ui"
"""


def test_web_results_stay_clear_of_the_scroll_bar(tmp_path: Path) -> None:
    footer = block(FACE, "footer: Column {")
    width = footer[footer.index("width:") : footer.index("spacing:")]
    run_qml(tmp_path, PRELUDE + """
Item {
    width: 300
    height: 200
    PlasmaComponents3.ScrollView {
        id: scrollView
        anchors.fill: parent
        PlasmaComponents3.ScrollBar.horizontal.policy: PlasmaComponents3.ScrollBar.AlwaysOff
        contentItem: ListView {
            id: stationView
            leftMargin: Kirigami.Units.smallSpacing
            rightMargin: Kirigami.Units.smallSpacing
            model: 20
            delegate: Item { width: 10; height: 30 }
            footer: Column {
WIDTH
                Item { width: parent.width; height: 30 }
            }
        }
    }
    TestCase {
        name: "WebRows"
        when: windowShown
        function test_web_rows_end_before_the_bar() {
            const bar = scrollView.PlasmaComponents3.ScrollBar.vertical
            tryVerify(() => bar.visible && bar.width > 0, 2000, "no scroll bar to clear")
            waitForRendering(scrollView, 200)
            const row = stationView.footerItem.children[0]
            const right = row.mapToItem(scrollView, row.width, 0).x
            const edge = bar.mapToItem(scrollView, 0, 0).x
            verify(right <= edge, "a web row runs under the scroll bar: " + right + " > " + edge)
        }
    }
}
""".replace("WIDTH", width))


def test_timer_cards_stay_clear_of_the_scroll_bar(tmp_path: Path) -> None:
    run_qml(tmp_path, PRELUDE + """
Item {
    id: root
    width: 372
    height: 230
    property color accent: "green"
    property color accentText: "green"
    property var alarms: []
    property var recSchedules: []
    property int sleepRemainingSec: 0
    function _pad2(v) { return String(v).padStart(2, "0") }
    function canRecordUrl(url) { return true }
    function sleepFormatted() { return "" }
    function i18n(s, arg) { return arg === undefined ? s : s.arg(arg) }
    ListModel { id: stationsModel; ListElement { name: "First"; hostname: "https://first.example/" } }
PAGE
    Binding { target: timersPage; property: "width"; value: root.width }
    Binding { target: timersPage; property: "height"; value: root.height }
    TestCase {
        name: "TimerCards"
        when: windowShown
        function test_cards_end_before_the_bar() {
            const bar = timersPage.PlasmaComponents3.ScrollBar.vertical
            tryVerify(() => bar.visible && bar.width > 0, 2000, "no scroll bar to clear")
            waitForPolish(timersCol)
            const edge = bar.mapToItem(timersPage, 0, 0).x
            for (const card of timersCol.children) {
                if (!card.visible || card.width === 0)
                    continue
                const right = card.mapToItem(timersPage, card.width, 0).x
                verify(right <= edge, "a timer card runs under the scroll bar: " + right + " > " + edge)
            }
        }
    }
}
""".replace("PAGE", block(FACE, "id: timersPage")), QT_QUICK_CONTROLS_STYLE="org.kde.desktop")


def test_the_cast_glyph_keeps_its_colours(tmp_path: Path) -> None:
    button = block(FACE, "id: castBtn")
    button = button[: button.index("onClicked:")] + "}"
    run_qml(tmp_path, PRELUDE + """
Item {
    id: root
    width: 100
    height: 60
    property color accent: "green"
    property color accentTextOn: "white"
    property bool _casting: true
    property bool _castAvailable: true
    property string _castName: "Kitchen"
    function i18n(s) { return s }
    RowLayout {
BUTTON
    }
    TestCase {
        name: "CastGlyph"
        when: windowShown
        function test_casting_paints_nothing_over_the_screen() {
            verify(castBtn.checked)
            let glyph = null
            for (const child of castBtn.children)
                if (child.isMask !== undefined)
                    glyph = child
            compare(glyph.source, "video-display")
            verify(!glyph.isMask, "the full-colour screen is painted over in one colour")
        }
    }
}
""".replace("BUTTON", button))


def test_the_narrowest_popup_holds_the_action_row(tmp_path: Path) -> None:
    floor = next(line for line in FACE.split("\n") if line.strip().startswith("Layout.minimumWidth:"))
    run_qml(tmp_path, PRELUDE + """
Item {
    id: root
    width: 700
    height: 100
    property string currentStation: "KEXP"
    property string trackTitle: "Song"
    property string title: "Artist - Song"
    property string _previewUrl: ""
    property string _previewUuid: ""
    property string _previewSaveUrl: ""
    property string _currentOrigUrl: "https://example.invalid/live"
    property string _voteStatus: ""
    property bool recording: false
    property bool _recScheduled: false
    property bool recOnDisk: false
    property bool downloading: false
    property bool faceShown: true
    property bool thrifty: true
    property color accent: "green"
    property color accentTextOn: "black"
    function i18n(s) { return s }
    function isPlaying() { return false }
    function isFavorite(name) { return false }
    function isCurrentTrackLiked() { return false }
    function canRecordUrl(url) { return true }
    function upstreamSourceString() { return "" }
    QtObject { id: fadeOutAnimation; property bool running: false }
    Item {
        id: listPage
        property bool simpleView: false
    }
    Item {
        id: fullRepresentation
        // The floor with the tab bar switched off, the narrowest it gets
        property real _navTabsNeed: 0
        property bool _podcastPlaying: false
        property bool _localPlayback: false
        width: FLOOR
        height: 80
        ColumnLayout {
            anchors.fill: parent
ROW
        }
    }
    TestCase {
        name: "NarrowActions"
        when: windowShown
        function test_every_button_is_whole() {
            waitForPolish(actionsRow)
            let shown = 0
            for (const button of actionsRow.children) {
                if (!button.visible || !button.iconName)
                    continue
                shown++
                const left = button.mapToItem(fullRepresentation, 0, 0).x
                verify(left >= 0 && left + button.width <= fullRepresentation.width,
                       button.iconName + " is cut: " + left + " of " + fullRepresentation.width)
            }
            compare(shown, 6)
        }
    }
}
""".replace("FLOOR", floor.split(":", 1)[1].strip()).replace("ROW", block(FACE, "id: actionsRow")))


def test_an_episode_keeps_its_buttons_at_the_default_size(tmp_path: Path) -> None:
    page = block(FACE, "id: nowPlayingFlick").replace(
        "Plasmoid.configuration", "settings").replace("Plasmoid.title", "root.appTitle")
    # The default popup is 21 by 32 grid units; its header and footer leave
    # the page about 21.5 of those
    run_qml(tmp_path, PRELUDE + """
import QtQuick.Effects
import "ui/PodcastLogic.js" as PodcastLogic
import "ui/TransportLogic.js" as TransportLogic
import "ui/ColorLogic.js" as ColorLogic
import "ui/ViewLogic.js" as ViewLogic

Item {
    id: root
    width: Kirigami.Units.gridUnit * 21
    height: Kirigami.Units.gridUnit * 21.5
    property color accent: "#6FCF97"
    property color accentBright: "#3BEE96"
    property color accentTeal: "#2BB3A3"
    property color accentText: "#38684c"
    property color accentBrightText: "#38684c"
    property color accentTextOn: "#04140B"
    property string appTitle: "On Air"
    property string title: "Radio"
    property string currentStation: "Station name"
    property string currentStationFavicon: ""
    property string trackTitle: "An episode title long enough to take two whole lines on the page"
    property string trackArtist: "Show name"
    property string albumArtUrl: ""
    property string albumArtKind: ""
    property string _podPlayingKey: "key"
    property string _podPlayingShow: "Show name"
    property string _podPlayingArt: ""
    property int _podPlayedRev: 0
    property string _currentEpisodeFeed: "https://example.invalid/feed.xml"
    property string podcastEpisodesFor: ""
    property var _podChaptersCur: []
    property var _podSilCur: []
    property real podcastRate: 1.0
    property string _previewUrl: ""
    property string _previewSaveUrl: ""
    property string _previewUuid: ""
    property var _lastAudition: null
    property var _pausedFile: null
    property string _voteStatus: ""
    property string _currentOrigUrl: ""
    property string bigFace: "pause"
    property bool canPlay: true
    property bool _casting: false
    property bool _wantsPlaying: false
    property bool _tsPaused: false
    property bool tsShifted: false
    property bool tsStepReady: false
    property bool downloading: false
    property bool recording: false
    property bool _recScheduled: false
    property string _recStationName: ""
    property bool recOnDisk: false
    property bool faceShown: false
    property bool thrifty: true
    property int view: 1
    property int lastPlay: 0
    function viewVisible(view) { return true }
    function isFavorite(name) { return false }
    function isCurrentTrackLiked() { return false }
    function isEpisodePlayed(key, feed) { return false }
    function faviconSrc(url) { return url }
    function monogramText(name) { return "S" }
    function monogramHue(name) { return 100 }
    function upstreamSourceString() { return "" }
    function canRecordUrl(url) { return true }
    function tsBehindText(position) { return "" }
    function recCounterText() { return "" }
    function i18n(s, a, b) { return String(s).replace("%1", a).replace("%2", b) }
    function isPlaying() { return true }
    ListModel { id: stationsModel; ListElement { name: "A" } ListElement { name: "B" } }
    QtObject { id: playMusic; property double duration: 3600000; property double position: 1000; property var source: "" }
    QtObject { id: listPage; property bool simpleView: false }
    QtObject { id: settings; property bool showCoverArt: true; property bool showBitrateBadge: true; property bool podcastSkipSilence: false }
    QtObject { id: fadeOutAnimation; property bool running: false }
    Binding { target: nowPlayingFlick; property: "width"; value: fullRepresentation.width }
    Binding { target: nowPlayingFlick; property: "height"; value: fullRepresentation.height }
    Item {
        id: fullRepresentation
        anchors.fill: parent
        property bool _streamActive: true
        property bool _podcastPlaying: true
        property bool _localPlayback: true
        property int _nowBitrate: 128
        property string _bitrateSourceText: ""
        property string _bestArtUrl: ""
        property var _brokenArtUrls: ({})
PAGE
    }
    TestCase {
        name: "EpisodePage"
        when: windowShown
        function test_the_episode_buttons_are_in_view() {
            waitForRendering(root)
            tryVerify(() => podcastActionsRow.visible)
            waitForPolish(nowPlayingPage)
            let shown = 0
            for (const button of podcastActionsRow.children) {
                if (!button.visible || !button.iconName)
                    continue
                shown++
                const top = button.mapToItem(nowPlayingFlick, 0, 0).y
                verify(top + button.height <= nowPlayingFlick.height,
                       button.iconName + " is below the fold: " + (top + button.height) + " of " + nowPlayingFlick.height)
            }
            compare(shown, 2)
        }
    }
}
""".replace("PAGE", page), QT_QPA_PLATFORMTHEME="kde", QT_QUICK_CONTROLS_STYLE="org.kde.desktop")


def test_the_episode_seek_bar_has_no_ticks(tmp_path: Path) -> None:
    run_qml(tmp_path, PRELUDE + """
Item {
    width: 300
    height: 60
    function i18n(s) { return s }
    QtObject { id: playMusic; property double duration: 3600000; property double position: 1000 }
    ColumnLayout {
        anchors.fill: parent
SLIDER
    }
    TestCase {
        name: "SeekTicks"
        when: windowShown
        // Plasma's desktop style draws a tick every step: 720 of them on an hour
        function test_the_groove_is_bare() {
            compare(seekSlider.background.activeControl, "")
        }
    }
}
""".replace("SLIDER", block(FACE, "id: seekSlider")), QT_QUICK_CONTROLS_STYLE="org.kde.desktop")


def test_a_running_recording_keeps_its_button_when_the_station_is_gone(tmp_path: Path) -> None:
    """A settings page's audition stops the station and leaves the instant
    recording running, and nothing else on this page can end it."""
    run_qml(tmp_path, PRELUDE + """
Item {
    id: root
    width: 700
    height: 100
    // What a stop leaves: no station, no song, the widget's own title.
    property string currentStation: ""
    property string trackTitle: ""
    property string appTitle: "On Air"
    property string title: "On Air"
    property string _previewUrl: ""
    property string _previewUuid: ""
    property string _previewSaveUrl: ""
    property string _currentOrigUrl: "https://example.invalid/live"
    property string _voteStatus: ""
    property bool recording: false
    property bool _recScheduled: false
    property bool recOnDisk: false
    property bool downloading: false
    property bool faceShown: true
    property bool thrifty: true
    property color accent: "green"
    property color accentTextOn: "black"
    function i18n(s) { return s }
    function isPlaying() { return false }
    function isFavorite(name) { return false }
    function isCurrentTrackLiked() { return false }
    function canRecordUrl(url) { return true }
    function upstreamSourceString() { return "" }
    function recCounterText() { return "0:12" }
    QtObject { id: fadeOutAnimation; property bool running: false }
    Item {
        id: listPage
        property bool simpleView: false
    }
    Item {
        id: fullRepresentation
        property bool _podcastPlaying: false
        property bool _localPlayback: false
        anchors.fill: parent
        ColumnLayout {
            anchors.fill: parent
ROW
        }
    }
    TestCase {
        name: "RecordingWithoutAStation"
        when: windowShown
        function cleanup() { root.recording = false; root._recScheduled = false }
        function shown() {
            const found = {}
            for (const button of actionsRow.children)
                if (button.visible && button.iconName)
                    found[button.iconName] = button
            return found
        }
        function test_no_row_without_a_station_or_a_recording() {
            verify(!actionsRow.visible)
        }
        function test_the_record_button_stays_and_shows_that_it_runs() {
            root.recording = true
            tryVerify(() => actionsRow.visible)
            const record = shown()["media-record"]
            verify(record.checked)
            verify(record.enabledState, "the recording cannot be ended")
            for (const name in shown())
                if (name !== "media-record")
                    verify(!shown()[name].enabledState, name + " acts on a station that is not there")
        }
        function test_a_scheduled_recording_adds_no_row() {
            root.recording = true
            root._recScheduled = true
            verify(!actionsRow.visible)
        }
    }
}
""".replace("ROW", block(FACE, "id: actionsRow").replace("Plasmoid.title", "root.appTitle")))
