# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""The popup at the sizes, fonts and languages the default does not show."""

import json
import re
from pathlib import Path

import pytest
from popupface import run_face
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


def write_fonts(config: Path, points: int) -> None:
    """The desktop's own font settings, the small font two points below."""
    config.mkdir(parents=True, exist_ok=True)
    (config / "kdeglobals").write_text(
        f"[General]\nfont=Noto Sans,{points},-1,5,400,0,0,0,0,0,0,0,0,0,0,1\n"
        f"smallestReadableFont=Noto Sans,{points - 2},-1,5,400,0,0,0,0,0,0,0,0,0,0,1\n")


def run_in_font(tmp_path: Path, qml: str, points: int) -> None:
    write_fonts(tmp_path / "config", points)
    run_qml(tmp_path, qml, XDG_CONFIG_HOME=str(tmp_path / "config"),
            QT_QPA_PLATFORMTHEME="kde", QT_QUICK_CONTROLS_STYLE="org.kde.desktop")


def test_the_output_menu_settles_whatever_size_the_window_jumps_to(tmp_path: Path) -> None:
    """Un-tiled with the menu open, it turned its scroll bar on and off without end and Plasma hung."""
    menu = block(FACE, "id: castMenu").replace("Plasmoid.configuration", "root.settings")
    rows = menu.index("\n", menu.index("spacing:", menu.index("id: castMenuColumn")))
    run_in_font(tmp_path, PRELUDE + """
Item {
    id: root
    width: 1700
    height: 1000
    property var settings: ({ castMenuHeight: 0 })
    Item {
        id: fullRepresentation
        Item {
            id: castBtn
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            width: 30
            height: 30
MENU
                        Item { Layout.fillWidth: true; Layout.preferredHeight: 230 }
                        PlasmaComponents3.Label {
                            Layout.fillWidth: true
                            text: "Bluetooth is off or no adapter is available — check System Settings."
                            wrapMode: Text.Wrap
                        }
        }}}}
        }
    }
    TestCase {
        id: jump
        name: "OutputMenuJump"
        when: windowShown
        property int turns: 0
        property var hung: []
        Connections {
            target: castMenuColumn
            function onWidthChanged() {
                if (++jump.turns < 100) return
                // A height of its own ends the loop, for a test that hangs says nothing
                jump.turns = 0
                jump.hung.push(fullRepresentation.width)
                castMenu._userMenuH = 200
            }
        }
        function test_no_width_goes_round_without_end() {
            for (let to = 312; to <= 390; to += 2) {
                castMenu._userMenuH = 0
                fullRepresentation.width = 1700
                fullRepresentation.height = 360
                castMenu.open()
                waitForRendering(root, 100)
                turns = 0
                fullRepresentation.width = to
                fullRepresentation.height = 600
                waitForRendering(root, 100)
                wait(20)
            }
            compare(hung.join(" "), "")
        }
        // Words that move when the bar comes can send it away again.
        function test_the_bar_moves_no_words() {
            castMenu._userMenuH = 0
            fullRepresentation.width = 378
            fullRepresentation.height = 900
            castMenu.open()
            const bar = castMenuScroll.PlasmaComponents3.ScrollBar.vertical
            tryVerify(() => !bar.visible && castMenuScroll.height >= castMenuColumn.implicitHeight)
            const width = castMenuColumn.width
            fullRepresentation.height = 300
            tryVerify(() => bar.visible && castMenuScroll.height < castMenuColumn.implicitHeight)
            compare(castMenuColumn.width, width)
            compare(width, castMenuScroll.availableWidth)
        }
    }
}
""".replace("MENU", menu[:rows]), 15)


# A station on the air, the Playing page open
ON_AIR = """
    function onAir(width, height) {
        stations(3)
        openPopup(width, height)
        root.view = 1
        tc.playing = true
        root.currentStation = "Station name"
        root.trackArtist = "The orchestra"
        root.trackTitle = "A song title long enough to take both of the lines it is given"
        root.title = root.trackArtist + " - " + root.trackTitle
        playMusic.source = "http://127.0.0.1/stream"
        playMusic.playbackState = 1
        playMusic.mediaStatus = 5
        root._playingStationBitrate = 128
        root.bigFace = "stop"
        root._wantsPlaying = true
        tryVerify(() => swipe().currentItem.mapToItem(swipe(), 0, 0).x === 0)
        waitForPolish(popup)
        wait(100)
    }
"""


def run_face_in_font(tmp_path: Path, tests: str, points: int) -> None:
    """The whole popup in the desktop's own font."""
    write_fonts(tmp_path / "config", points)
    run_face(tmp_path, ON_AIR + tests, XDG_CONFIG_HOME=str(tmp_path / "config"),
             QT_QPA_PLATFORMTHEME="kde", QT_QUICK_CONTROLS_STYLE="org.kde.desktop")


def test_a_played_song_stays_on_its_own_row_in_every_font(tmp_path: Path) -> None:
    height = "\n".join(line for line in FACE.split("\n") if "real _histRowH:" in line or "id: histLine" in line)
    for points in (10, 16):
        run_in_font(tmp_path / str(points), PRELUDE + """
Item {
    id: root
    width: 378
    height: 300
    property color accent: "#6FCF97"
    property color accentTextOn: "#04140B"
    property bool downloading: false
    function i18n(s, a) { return String(s).replace("%1", a) }
    function youtubeSearchFor(words) {}
    Item {
        id: libraryPage
        property bool showLiked: false
HEIGHT
    }
    ListView {
        id: historyView
        anchors.fill: parent
        spacing: 2
        model: ListModel {
            ListElement { ts: 0; when: "14:05"; artist: "Artist"; trackName: "Song"; station: "Station" }
            ListElement { ts: 0; when: "14:01"; artist: "Artist"; trackName: "Another song"; station: "Station" }
        }
DELEGATE
    }
    TestCase {
        name: "PlayedSongs"
        when: windowShown
        function test_both_lines_lie_on_the_row() {
            waitForRendering(root)
            const row = historyView.itemAtIndex(0)
            let lines = 0
            const look = item => {
                for (const child of item.children) {
                    if (child.text === "Station" || child.text === "Artist — Song") {
                        lines++
                        const top = child.mapToItem(row, 0, 0).y
                        verify(top >= 0 && top + child.height <= row.height,
                               child.text + " spans " + top + " to " + (top + child.height) + " on a row of " + row.height)
                    }
                    look(child)
                }
            }
            look(row)
            compare(lines, 2)
            // The list is a whole number of rows tall
            compare(historyView.itemAtIndex(1).y, libraryPage._histRowH)
        }
    }
}
""".replace("HEIGHT", height).replace("DELEGATE", block(FACE, "id: histItem")), points)


@pytest.mark.parametrize("points", [10, 15, 16])
def test_a_found_station_keeps_both_lines_on_its_row(tmp_path: Path, points: int) -> None:
    run_face_in_font(tmp_path, """
    function test_both_lines_lie_on_the_row_data() {
        return [ { tag: "compact", compact: true }, { tag: "full", compact: false } ]
    }
    function test_both_lines_lie_on_the_row(data) {
        Plasmoid.configuration.compactRows = data.compact
        stations(1)
        openPopup(378, 576)
        const web = stationView().webRows
        web.model.clear()
        for (const name of ["Jazz one", "Jazz two"])
            web.model.append({ "name": name, "url": "http://127.0.0.1/" + name, "rawUrl": "", "favicon": "", "rbUuid": name,
                               "codec": "MP3", "bitrate": 128, "country": "Estonia", "cc": "EE", "tags": "",
                               "clicks": 0, "votes": 5, "alive": -1 })
        tryVerify(() => web.count === 2)
        const row = web.itemAt(0)
        const lines = findAll(row, v => v.elide !== undefined && v.visible && v.text !== "")
        compare(lines.length, 2)
        tryVerify(() => lines[1].y > 0)
        for (const line of lines) {
            const top = line.mapToItem(row, 0, 0).y
            verify(top >= 0 && top + line.height <= row.height,
                   line.text + " spans " + top + " to " + (top + line.height) + " on a row of " + row.height)
        }
        // In the default font the rows keep their measure
        if (POINTS === 10) compare(row.height, Kirigami.Units.gridUnit * (data.compact ? 2.25 : 3))
        compare(web.itemAt(1).y, row.y + row.height + row.parent.spacing)
    }
    """.replace("POINTS", str(points)), points)


@pytest.mark.parametrize("points, sizes", [(10, [[312, 360], [378, 400], [386, 466]]),
                                           (15, [[312, 360], [378, 360], [1700, 360], [378, 400], [386, 466]]),
                                           (16, [[378, 360], [378, 384]])])
def test_a_low_popup_keeps_the_play_button_in_view(tmp_path: Path, points: int, sizes: list) -> None:
    run_face_in_font(tmp_path, """
    function test_the_stop_button_is_in_view_data() {
        return SIZES.map(size => ({ "tag": size.join("x"), "width": size[0], "height": size[1] }))
    }
    function test_the_stop_button_is_in_view(size) {
        onAir(size.width, size.height)
        const page = find(face, v => v._reservedBelow !== undefined).parent.parent.parent
        const button = need(page, v => v.iconName === "media-playback-stop", "the stop button")
        const at = button.mapToItem(page, 0, 0)
        verify(at.y >= 0 && at.y + button.height <= page.height,
               "the button ends at " + (at.y + button.height) + " of " + page.height)
    }
""".replace("SIZES", json.dumps(sizes)), points)


@pytest.mark.parametrize("points", [10, 16, 18])
def test_the_heading_makes_room_in_a_low_popup(tmp_path: Path, points: int) -> None:
    run_face_in_font(tmp_path, """
    function test_the_pages_never_lose_by_it_and_nothing_is_cut() {
        onAir(378, 360)
        wait(400)    // the song's name has slid in
        const unit = Kirigami.Units.gridUnit
        const heading = need(face, v => v.hasStation !== undefined && v.primaryText !== undefined, "the heading")
        const lines = [heading.primaryText, heading.secondaryText].map(
            words => need(heading, v => v.text === words && v.lineCount !== undefined, words))
        let before = 0
        for (let height = unit * 20; height <= unit * 32; height += unit / 2) {
            popup.height = height
            tryVerify(() => face.height === height)
            waitForPolish(popup)
            const left = height - heading.height
            verify(left >= before, "a popup of " + height + " leaves the page " + left + " after " + before)
            before = left
            for (const line of lines.filter(line => line.visible)) {
                const at = line.mapToItem(heading, 0, 0)
                verify(at.y >= -1 && at.y + line.height <= heading.height + 1
                       && line.height >= line.implicitHeight - 1,
                       line.text + " at " + at.y + "+" + line.height + " of " + heading.height + ", needs " + line.implicitHeight)
            }
            // Half of the lowest popup went on the header and the footer
            if (height === unit * 20) verify(left >= unit * 17.5, "the lowest popup leaves " + left)
            verify(lines[0].visible)
            if (height >= unit * 24) verify(lines[1].visible)
        }
    }
""", points)


def catalog(language: str) -> dict[str, str]:
    """What the applet says in this language, without the plurals."""
    text = (UI.parents[2] / f"po/{language}.po").read_text(encoding="utf-8").replace('"\n"', "")
    pairs = re.findall(r'^msgid "(.+)"\nmsgstr "(.+)"$', text, re.MULTILINE)
    return {json.loads(f'"{english}"'): json.loads(f'"{translated}"') for english, translated in pairs}


def test_the_timers_of_a_new_listener_stay_in_the_popup(tmp_path: Path) -> None:
    """No alarm and no recording set yet: two sentences stand where the rows will be."""
    page = block(FACE, "id: timersPage").replace("ViewLogic.pageLive(timersPage, swipeView)", "true")
    words = {po.stem: catalog(po.stem) for po in sorted((UI.parents[2] / "po").glob("*.po"))}
    said = set(re.findall(r'i18n\("([^"]+)"', page))
    words = {language: {k: v for k, v in entries.items() if k in said} for language, entries in words.items()}
    assert len(words) > 12 and all(len(entries) > 25 for entries in words.values())
    for points in (10, 15):
        run_in_font(tmp_path / str(points), PRELUDE + """
import "ui/RecLogic.js" as RecLogic
Item {
    id: root
    width: 312
    height: 270
    property color accent: "#6FCF97"
    property color accentText: "#38684c"
    property int sleepRemainingSec: 0
    property var alarms: []
    property var recSchedules: []
    property var words: ({})
    readonly property var catalogs: (WORDS)
    function i18n(s, a) { return (words[s] || s).replace("%1", a) }
    function sleepFormatted() { return "1:29:59" }
    function _pad2(v) { return String(v).padStart(2, "0") }
    function canRecordUrl(url) { return true }
    ListModel { id: stationsModel; ListElement { name: "A station"; hostname: "https://example.invalid/" } }
    Item {
        anchors.fill: parent
PAGE
        Binding { target: timersPage; property: "width"; value: root.width }
        Binding { target: timersPage; property: "height"; value: root.height }
    }
    TestCase {
        name: "Timers"
        when: windowShown
        // Everything drawn past the inner edge of its panel, or past the end of its own box
        function outside(item, panel, out) {
            for (const kid of item.children) {
                if (!kid.visible || kid.width <= 0) continue
                const end = kid.mapToItem(panel, kid.width, 0).x
                const what = kid.text || kid.displayText || String(kid)
                if (end > panel.width + 0.5) out.push(what + " ends at " + end + " of " + panel.width)
                if (kid.elide === Text.ElideNone && kid.contentWidth > kid.width + 0.5)
                    out.push(what + " takes " + kid.contentWidth + " of its " + kid.width)
                if (!(kid instanceof QQC2.Control)) outside(kid, panel, out)
            }
            return out
        }
        function test_nothing_leaves_its_panel_data() {
            return ["en"].concat(Object.keys(root.catalogs)).map(language => ({ tag: language }))
        }
        function test_nothing_leaves_its_panel(data) {
            root.words = root.catalogs[data.tag] || {}
            const now = () => [sleepCol, alarmCol, schedCol].reduce((out, panel) => outside(panel, panel, out), [])
            for (const width of [312, 378]) for (const asleep of [0, 5399]) for (const weekly of [1, 2]) {
                root.width = width
                root.sleepRemainingSec = asleep
                alarmRepeat.currentIndex = schedRepeat.currentIndex = weekly
                for (let turns = 0; turns < 20 && now().length > 0; turns++) wait(10)
                verify(now().length === 0, width + " px: " + now().join("; "))
            }
        }
    }
}
""".replace("WORDS", json.dumps(words, ensure_ascii=False)).replace("PAGE", page), points)


def test_the_output_menu_keeps_its_buttons_in_the_narrowest_popup(tmp_path: Path) -> None:
    tune = block(FACE, "visible: root.sync._combineWantActive")
    assert "id: syncSlider" in tune
    balance = block(FACE, "id: balanceRow")
    balance = balance[balance.index("RowLayout {"):]
    for points in (10, 16):
        run_in_font(tmp_path / str(points), PRELUDE + """
Item {
    id: root
    width: 400
    height: 400
    readonly property var words: ({ "Sync fine-tune": "Точне налаштування синхронізації", "ms": "мс" })
    function i18n(s) { return words[s] || s }
    function i18nc(context, s) { return s }
    property QtObject settings: QtObject { property int syncOffsetMs: 154; property bool combineWanted: true }
    property QtObject sync: QtObject {
        property bool _combineWantActive: true
        property bool _combineIdleParked: false
        property int _exclRev: 0
        property int _trimRev: 0
        property int _chanRev: 0
        function setSyncOffset(ms) {}
        function _trimKeyForSink(sink) { return sink }
        function syncDeviceIncluded(key) { return true }
        function outputDescription(sink) { return "JBL Xtreme 3" }
        function portUnplugged(sink) { return false }
        function trimOf(key) { return 1 }
        function channelOf(key) { return "S" }
    }
    ColumnLayout {
        id: menu
        TUNE
        Repeater { id: speakers; model: ["one"]; delegate: BALANCE }
    }
    TestCase {
        name: "OutputMenu"
        when: windowShown
        function check(width) {
            menu.width = width
            waitForRendering(root, 200)
            wait(30)
            for (const row of [syncSlider.parent, speakers.itemAt(0)]) {
                verify(row.x + row.width <= width, "a row ends at " + (row.x + row.width) + " of " + width)
                for (const item of row.children) {
                    verify(item.x + item.width <= row.width,
                           (item.text || "the slider") + " ends at " + (item.x + item.width) + " of " + row.width)
                    if (item.from !== undefined)
                        verify(item.width >= Kirigami.Units.gridUnit * 3.5, "a slider of " + item.width + " px")
                }
            }
        }
        // 312 px of popup leave the menu's content 278
        function test_the_rows_end_inside_the_menu() { check(278) }
        // The words wrap, and in a menu wide enough they stand on one line
        function test_the_words_are_all_there() {
            const label = syncSlider.parent.children[0]
            verify(label.text.startsWith("Точне"))
            check(278)
            verify(!label.truncated && label.contentWidth <= label.width + 1)
            check(700)
            compare(label.lineCount, 1)
            compare(speakers.itemAt(0).children[1].width, Kirigami.Units.gridUnit * 8)
        }
    }
}
""".replace("TUNE", tune.replace("Plasmoid.configuration", "root.settings"))
   .replace("BALANCE", balance), points)


# The five tabs as two of the languages name them, and the widest font a desktop is likely to have
TABS = {
    "uk": ("Станції", "Відтворення", "Моя музика", "Подкасти", "Таймери"),
    "de": ("Sender", "Wiedergabe läuft", "Meine Musik", "Podcasts", "Timer"),
}


def test_no_tab_breaks_a_word_in_the_middle(tmp_path: Path) -> None:
    english = ("Stations", "Playing", "My Music", "Podcasts", "Timers")
    for language, points in (("uk", 10), ("uk", 16), ("de", 16)):
        words = dict(zip(english, TABS[language], strict=True))
        run_in_font(tmp_path / f"{language}{points}", PRELUDE + """
import "ui/ViewLogic.js" as ViewLogic
Item {
    id: root
    width: Kirigami.Units.gridUnit * 21
    height: 200
    property int view: 0
    readonly property var words: (WORDS)
    function viewVisible(view) { return true }
    function i18n(s) { return words[s] || s }
    QtObject {
        id: fullRepresentation
        property real _navTabsNeed: 0
        property int _visibleTabCount: 5
    }
    Item { id: headingRow; width: parent.width; height: 40 }
BAR
    TestCase {
        name: "Tabs"
        when: windowShown
        // Told to break between words only, a word too long for its tab sticks out.
        function test_the_longest_word_fits_its_tab_at_every_width() {
            for (const width of [316, 330, 350, 360, 378, 400, 425, 460, 513]) {
                root.width = width
                waitForRendering(root)
                for (let i = 0; i < navTabs.count; i++) {
                    const tab = navTabs.itemAt(i)
                    compare(tab.display, QQC2.AbstractButton.TextUnderIcon)
                    const label = tab.contentItem.label
                    label.wrapMode = Text.WordWrap
                    verify(label.contentWidth <= label.width,
                           tab.text + " takes " + label.contentWidth + " of " + label.width + " px in a bar of " + width)
                    verify(tab.font.pointSize >= Kirigami.Theme.smallFont.pointSize * 0.5)
                }
            }
        }
    }
}
""".replace("WORDS", json.dumps(words, ensure_ascii=False)).replace("BAR", block(FACE, "id: navTabs")), points)


def test_the_smallest_width_does_not_depend_on_the_tabs_names(tmp_path: Path) -> None:
    """The tabs show their icons alone in a narrow popup, so a wide one can be made narrow again."""
    run_face_in_font(tmp_path, """
    function test_a_tab_gone_and_back_leaves_the_floor_alone() {
        stations(1)
        openPopup(312, 576)
        const floor = face.Layout.minimumWidth
        verify(floor <= 312, "the floor starts at " + floor)
        popup.width = 637
        const names = () => findAll(face, v => v.text === "My Music" && v.contentWidth > 0 && onScreen(v))
        tryVerify(() => names().length > 0, 2000, "the tabs show no names")
        for (const views of [[true, true, true, true, false], [true, true, true, true, true]]) {
            root.views = views
            wait(100)
            compare(face.Layout.minimumWidth, floor)
        }
    }
    """, 16)


def test_the_wake_up_popup_shows_its_whole_title(tmp_path: Path) -> None:
    for points in (10, 16):
        run_in_font(tmp_path / str(points), PRELUDE + """
Item {
    id: root
    width: 312
    height: 360
    readonly property var words: ({
        "Wake up with this show, daily": "Прокидатися з цією передачею, щодня",
        "Set": "Встановити"
    })
    function i18n(s) { return words[s] || s }
    Item {
        id: fullRepresentation
        anchors.fill: parent
        Item { id: podAlarmBtn; x: 180; width: 40; height: 40 }
POPUP
    }
    TestCase {
        name: "WakeUp"
        when: windowShown
        function test_nothing_in_it_is_wider_than_the_popup() {
            podAlarmPopup.open()
            tryVerify(() => podAlarmPopup.opened)
            const page = podAlarmPopup.contentItem
            const title = page.children[0]
            verify(title.text.startsWith("Прокидатися"))
            for (const row of page.children)
                verify(row.x + row.width <= page.width,
                       (row.text || "the clock") + " is " + row.width + " px wide in a popup with " + page.width)
            verify(title.contentWidth <= title.width && !title.truncated)
            podAlarmPopup.close()
            tryVerify(() => !podAlarmPopup.visible)
        }
    }
}
""".replace("POPUP", block(FACE, "id: podAlarmPopup")), points)


def test_the_cover_menu_lies_over_the_pills_below_it(tmp_path: Path) -> None:
    run_face_in_font(tmp_path, """
    SignalSpy { id: backToLive; signalName: "live" }

    function test_a_click_on_the_menu_is_not_the_pills() {
        onAir(378, 700)
        root.tsShifted = true
        // A cover of little more than its smallest, so the menu is taller than it
        const art = find(face, v => v._reservedBelow !== undefined)
        for (let height = 700; art._side > Kirigami.Units.gridUnit * 3.5 && height > 400; height -= 6) {
            popup.height = height
            waitForPolish(popup)
            wait(20)
        }
        verify(art.visible, "no cover")
        const touch = need(face, v => v.openLinks !== undefined, "the cover's menu")
        touch.open = address => {}
        touch.openLinks()
        waitForRendering(popup, 200)
        const row = need(face, v => v.behindOf !== undefined, "the pills")
        const pill = findChild(row, "shiftPillBody")
        backToLive.target = row
        const at = pill.mapToItem(touch._linksPanel, pill.width / 2, pill.height / 2)
        verify(touch._linksPanel.contains(at), "the menu lies over the pill")
        mouseClick(pill)
        compare(backToLive.count, 0)
    }
""", 16)


def test_a_search_without_results_keeps_its_words_in_a_low_popup(tmp_path: Path) -> None:
    run_in_font(tmp_path, PRELUDE + """
import "ui/ViewLogic.js" as ViewLogic
Item {
    id: root
    width: 312
    height: 400
    property bool favoritesOnly: false
    property var favoriteNames: []
    property string searchFilter: "zzqqxxyy"
    function i18n(s) { return s }
    QtObject { id: stationView; property int count: 0 }
    ListModel { id: webResultsModel }
    QtObject { id: webSearchDebounce; property bool running: false }
    QtObject {
        id: fullRepresentation
        property bool webSearching: false
        property bool webSearchFailed: false
        property var _webPage: ({ more: false })
        property bool directoriesAvailable: true
        property bool extraDirectories: false
    }
    Item {
        id: place
        width: parent.width
EMPTY
    }
    TestCase {
        name: "NothingFound"
        when: windowShown
        function test_the_picture_goes_and_the_words_stay_data() {
            return [ { tag: "low", height: 120, picture: false }, { tag: "high", height: 300, picture: true } ]
        }
        function test_the_picture_goes_and_the_words_stay(data) {
            place.height = data.height
            waitForPolish(emptyList)
            const [picture, ...words] = Array.from(emptyList.children)
            compare(picture.opacity > 0, data.picture)
            for (const part of words) {
                const at = part.mapToItem(place, 0, 0).y
                verify(at >= 0 && at + part.height <= place.height, part.text + " at " + at + "+" + part.height + " of " + place.height)
            }
            if (data.picture) compare(Math.round(emptyList.y + emptyList.height / 2), place.height / 2)
        }
    }
}
""".replace("EMPTY", block(FACE, "id: emptyList")), 15)


def test_an_empty_page_keeps_its_words_in_a_low_popup(tmp_path: Path) -> None:
    """My Music, the shows and the episode search, as someone who has none of them yet sees them."""
    pages = [block(FACE, marker) for marker in ("visible: musicFolder.count === 0", "visible: showsView.count === 0", "visible: epSearchView.count === 0")]
    words = {language: catalog(language) for language in ("de", "uk")}
    said = set(re.findall(r'i18n\("([^"]+)"', "".join(pages)))
    run_in_font(tmp_path, PRELUDE + """
Item {
    id: root
    width: 312
    height: 400
    property bool podcastSearchBusy: false
    property bool podcastTrendingBusy: false
    property bool podcastSearchUnreached: false
    property bool podcastEpSearchUnreached: true
    property var words: ({})
    readonly property var catalogs: (WORDS)
    function i18n(s) { return words[s] || s }
    QtObject { id: podcastPage; property bool searching: false; property bool searchIsUrl: false; property bool trendingMode: false }
    QtObject { id: musicFolder; property int count: 0 }
    QtObject { id: showsView; property int count: 0 }
    QtObject { id: epSearchView; property int count: 0 }
    Item { id: places; width: parent.width; PLACES }
    TestCase {
        name: "EmptyPages"
        when: windowShown
        function test_the_picture_goes_and_the_words_stay_data() {
            return [ { tag: "low", height: 170, picture: false }, { tag: "high", height: 420, picture: true } ]
        }
        function test_the_picture_goes_and_the_words_stay(data) {
            for (const language of ["en", "de", "uk"]) for (const place of places.children) {
                root.words = root.catalogs[language] || {}
                place.height = data.height
                waitForPolish(root.Window.window)
                const page = place.children[0]
                const [picture, ...words] = Array.from(page.children)
                compare(picture.opacity > 0, page.height <= place.height, language + ": " + words[0].text)
                verify(!data.picture || picture.opacity > 0)
                for (const part of words) {
                    const at = part.mapToItem(place, 0, 0).y
                    verify(!part.visible || at >= 0 && at + part.height <= place.height,
                           part.text + " at " + at + "+" + part.height + " of " + place.height)
                }
            }
        }
    }
}
""".replace("WORDS", json.dumps({language: {k: v for k, v in entries.items() if k in said} for language, entries in words.items()}, ensure_ascii=False))
        .replace("PLACES", "\n".join("Item { width: parent.width\n" + page + "\n}" for page in pages)), 16)


def test_long_words_stay_clear_of_the_buttons_beside_them(tmp_path: Path) -> None:
    heading = block(FACE, "visible: historyModel.count > 0 || likedModel.count > 0")
    more = block(FACE, 'objectName: "moreWebResults"')
    run_in_font(tmp_path, PRELUDE + """
Item {
    id: root
    width: 312
    height: 360
    property color accent: "#6FCF97"
    property color accentText: "#38684c"
    readonly property var words: ({
        "Recently played": "Нещодавно відтворені",
        "Show more results": "Показати більше результатів"
    })
    function i18n(s, a, b) { return (words[s] || s).replace("%1", a).replace("%2", b) }
    ListModel { id: historyModel; ListElement { name: "a" } }
    ListModel { id: likedModel }
    ListModel { id: webResultsModel }
    QtObject { id: libraryPage; property bool showLiked: false }
    QtObject {
        id: fullRepresentation
        property var _webPage: ({})
        property var _directorySpec: null
        property bool webSearching: false
        property bool webSearchFailed: false
        property int webResultCapMax: 9
    }
    QtObject { id: search; function pageOpen() { return true } }
    ColumnLayout {
        id: page
        anchors.left: parent.left
        anchors.right: parent.right
HEADING
        Item {
            Layout.fillWidth: true
            implicitHeight: 40
MORE
        }
    }
    TestCase {
        name: "LongWords"
        when: windowShown
        function test_the_heading_shortens_before_its_buttons() {
            waitForPolish(page)
            const label = page.children[0].children[1]
            verify(label.text.startsWith("Нещодавно"))
            verify(label.contentWidth <= label.width, "the words take " + label.contentWidth + " px of " + label.width)
        }
        function test_the_button_under_the_results_stays_in_the_popup() {
            const button = findChild(root, "moreWebResults")
            verify(button.visible)
            verify(button.x >= 0 && button.x + button.width <= button.parent.width,
                   "it lies at " + button.x + "+" + button.width + " of " + button.parent.width)
        }
    }
}
""".replace("HEADING", heading).replace("MORE", more.replace("SearchLogic", "search")), 16)


def test_the_recording_format_fits_a_narrow_settings_window(tmp_path: Path) -> None:
    run_in_font(tmp_path, PRELUDE + """
Item {
    id: tc
    width: 413
    height: 360
    property QtObject plasmoid: QtObject { property QtObject configuration: QtObject {} }
    function i18n(s) { return s }
    Loader {
        id: loader
        anchors.fill: parent
        source: "ui/config/configRecording.qml"
    }
    TestCase {
        name: "RecordingFormat"
        when: windowShown
        function find(item, wanted) {
            if (wanted(item)) return item
            for (const kid of item.children) {
                const hit = find(kid, wanted)
                if (hit) return hit
            }
            return null
        }
        function test_the_box_ends_inside_the_page() {
            verify(loader.item !== null)
            waitForRendering(loader, 500)
            const box = find(loader.item, item => item.hasOwnProperty("currentIndex") && item.textRole === "text")
            verify(box !== null)
            const end = box.mapToItem(tc, box.width, 0).x
            verify(end <= tc.width, "it ends at " + end + " of " + tc.width)
        }
    }
}
""", 16)


def test_a_logo_is_read_at_the_pixels_it_is_drawn_on(tmp_path: Path) -> None:
    """On a screen at 300% a row's logo covers 102 pixels; read at 64 it was a blur."""
    row = block((UI / "MediaListItem.qml").read_text(encoding="utf-8"), "id: faviconImage")
    logo = (UI.parents[2] / "screenshots/stations.png").as_uri()
    run_qml(tmp_path, PRELUDE + """
Item {
    id: root
    width: 36
    height: 36
    property var model: ({ favicon: "LOGO" })
    function faviconSrc(url) { return url }
IMAGE
    TestCase {
        name: "LogoPixels"
        when: windowShown
        function test_the_logo_is_not_a_blur() {
            tryCompare(faviconImage, "status", Image.Ready)
            const drawn = faviconImage.height * Screen.devicePixelRatio
            const read = Math.max(faviconImage.implicitWidth, faviconImage.implicitHeight)
            verify(drawn / read < 1.1, "read at " + read + ", drawn on " + drawn)
        }
        function test_its_size_does_not_wait_for_the_row() {
            // A size that arrives with the row's width fetches the logo a second time
            const size = faviconImage.sourceSize.width
            root.width = 200
            compare(faviconImage.sourceSize.width, size)
        }
    }
}
""".replace("LOGO", logo).replace("IMAGE", row), QT_SCALE_FACTOR="3")
