# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Station and show logos on their trays in the lists, read from the pixels.

A see-through logo the colour of the theme stood on a tray of that colour: a
white one read 1.3 to 1 on the light theme's list and a black one 2.4 on the
dark. These run the station row and each tray against a loopback server.
"""

import http.server
import struct
import threading
import zlib
from contextlib import contextmanager
from pathlib import Path

import pytest
from qmlblocks import UI, run_qml

FACE = (UI / "FullRepresentation.qml").read_text(encoding="utf-8")
EPISODE = (UI / "EpisodeListItem.qml").read_text(encoding="utf-8")

LIGHT = ("#eff0f1", "#232629")
DARK = ("#2a2e32", "#fcfcfc")
WHITE, BLACK = (255, 255, 255, 255), (0, 0, 0, 255)
COLOURS = {"red": (0xD0, 0x00, 0x00, 255), "green": (0x1D, 0xB9, 0x54, 255), "blue": (0x1D, 0x4E, 0xD8, 255)}


def png(ink, side=64):
    """A see-through square: `ink` in the middle half, nothing around it."""
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    margin = side // 4
    clear = bytes(4)
    row = clear * margin + bytes(ink) * (side - 2 * margin) + clear * margin
    rows = [row if margin <= y < side - margin else clear * side for y in range(side)]
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + r for r in rows))) + chunk(b"IEND", b""))


class _Logos(http.server.BaseHTTPRequestHandler):
    picture = b""
    asked: list[str] = []

    def do_GET(self):
        self.asked.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(self.picture)))
        self.end_headers()
        self.wfile.write(self.picture)

    def log_message(self, format, *args):
        pass


@contextmanager
def served(ink):
    handler = type("_One", (_Logos,), {"picture": png(ink), "asked": []})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield "http://127.0.0.1:%d/logo.png" % server.server_address[1], handler.asked
    finally:
        server.shutdown()
        server.server_close()


# What the row and the trays take from main.qml and the face around them.
SHEET = """import QtQuick
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import "ui"
import "ui/ColorLogic.js" as ColorLogic

TestCase {
    id: tc
    name: "ListLogos"
    width: 400; height: 300
    visible: true
    when: windowShown

    readonly property string art: "ART"
    property int lastPlay: -1
    property bool isError: false
    function i18n(s, a) { return a === undefined ? s : s.replace("%1", a) }
    function isPlaying() { return lastPlay >= 0 }
    function refreshServer(at) {}

    Item {
        id: root
        property string searchFilter: ""
        property bool favoritesOnly: false
        property bool faceShown: true
        property bool thrifty: false
        property bool _casting: false
        property bool _castLocalPlay: false
        property string title: ""
        property string trackTitle: ""
        property var _pausedFile: null
        property var care: ({ recurring: () => false })
        property color accent: "#6FCF97"
        property color accentBright: "#3BEE96"
        property color accentBrightText: "#38684c"
        property color accentTextOn: "#000000"
        property color accentTeal: "#2BB3A3"
        function faviconSrc(url) { return url }
        function faviconCacheBroken(url) {}
        function faviconSelfHeal() {}
        function isFavorite(name) { return false }
        function monogramText(name) { return "ST" }
        function monogramHue(name) { return 200 }
    }
    QtObject { id: playMusic; property int mediaStatus: 0 }
    QtObject { id: errorTimer; function stop() {} }
    QtObject { id: webItem; property bool compactRow: false; property var model: ({ favicon: tc.art }) }
    QtObject { id: podDlRow; property var meta: ({ art: tc.art }) }
    QtObject { id: showRow; property string title: "Show"; property string art: tc.art }
    QtObject { id: epsRow; property string show: "Show"; property string title: "Episode"; property string art: tc.art; property bool isThisPlaying: false }
    QtObject { id: epItem; property string episodeArt: tc.art; property bool isThisPlaying: false; property bool played: false }
    LogoBook { id: logoBook }
    ListModel { id: stations }

    Window {
        id: house
        visible: true
        width: 320; height: 120
        Item {
            id: sheet
            anchors.fill: parent
            Kirigami.Theme.inherit: false
            Kirigami.Theme.backgroundColor: "BACKGROUND"
            Kirigami.Theme.textColor: "TEXT"
            Rectangle { anchors.fill: parent; color: Kirigami.Theme.backgroundColor }
            SUBJECT
        }
    }

    function find(item, wanted) {
        if (wanted(item)) return item
        const kids = item.children || []
        for (let i = 0; i < kids.length; i++) {
            const found = find(kids[i], wanted)
            if (found) return found
        }
        return null
    }
    function picture() {
        const found = find(sheet, v => v.sourceSize !== undefined && v.status !== undefined && v.source.toString() === tc.art)
        verify(found !== null, "no picture of the logo")
        return found
    }
    // The logo's ink against the clear part above it, which shows the tray.
    function reading() {
        const img = picture()
        const middle = img.mapToItem(sheet, img.width / 2, img.height / 2)
        const frame = grabImage(sheet)
        const ink = frame.pixel(Math.round(middle.x), Math.round(middle.y))
        const tray = frame.pixel(Math.round(middle.x), Math.round(middle.y - 0.375 * img.height))
        return ColorLogic.contrast(ink, tray)
    }
    function arrived() {
        tryVerify(() => find(sheet, v => v.status === Image.Ready && v.source && v.source.toString() === tc.art) !== null, 10000)
        mouseMove(sheet, sheet.width - 2, sheet.height - 2)
        wait(400)   // the tray's colour eases in
    }
BODY
}
"""

# Below the corner where the cursor starts, or the row wears its hover face.
ROW = """ListView {
                anchors.fill: parent
                anchors.topMargin: 40
                model: stations
                delegate: MediaListItem {}
            }"""


def _run(tmp_path: Path, subject: str, body: str, theme, ink) -> list[str]:
    """What the loopback server was asked for."""
    with served(ink) as (art, asked):
        qml = (SHEET.replace("SUBJECT", subject).replace("BODY", body).replace("ART", art)
                    .replace("BACKGROUND", theme[0]).replace("TEXT", theme[1]))
        run_qml(tmp_path, qml, QT_SCALE_FACTOR="1")
        return asked


ADD = 'stations.append({ "name": "Station", "hostname": "h", "favicon": tc.art, "codec": "", "bitrate": 0 })'


@pytest.mark.parametrize(("theme", "ink"), [(LIGHT, WHITE), (DARK, BLACK), (LIGHT, BLACK), (DARK, WHITE)],
                         ids=["white on light", "black on dark", "black on light", "white on dark"])
def test_a_see_through_logo_the_colour_of_the_theme_reads_in_the_list(tmp_path, theme, ink):
    asked = _run(tmp_path, ROW, """
    function test_reads() {
        ADD
        arrived()
        tryVerify(() => reading() >= 3, 3000, "the logo stands at " + reading().toFixed(2) + " to 1")
    }
""".replace("ADD", ADD), theme, ink)
    assert asked == ["/logo.png"], "reading the logo asked the network for it again"


# A tray that reads well enough already stays the tray it was.
KEPT = """
    function test_kept() {
        ADD
        arrived()
        const tray = picture().parent
        compare(String(tray.color), String(Qt.alpha(sheet.Kirigami.Theme.textColor, 0.1)), "the tray was changed")
    }
""".replace("ADD", ADD)


@pytest.mark.parametrize("colour", COLOURS)
@pytest.mark.parametrize("theme", [LIGHT, DARK], ids=["light", "dark"])
def test_a_logo_with_colours_of_its_own_keeps_its_tray(tmp_path, theme, colour):
    _run(tmp_path, ROW, KEPT, theme, COLOURS[colour])


@pytest.mark.parametrize(("theme", "ink"), [(LIGHT, BLACK), (DARK, WHITE)], ids=["black on light", "white on dark"])
def test_a_logo_that_already_reads_keeps_its_tray(tmp_path, theme, ink):
    _run(tmp_path, ROW, KEPT, theme, ink)


def test_the_playing_row_keeps_its_accent_tray(tmp_path):
    _run(tmp_path, ROW, """
    function test_current() {
        lastPlay = 0
        ADD
        arrived()
        compare(String(picture().parent.color), String(root.accent))
    }
""".replace("ADD", ADD), LIGHT, WHITE)


def test_a_logo_that_arrives_while_the_popup_is_shut_is_read_when_it_opens(tmp_path):
    _run(tmp_path, ROW, """
    function test_opened_later() {
        stations.append({ "name": "Station", "hostname": "h", "favicon": "", "codec": "", "bitrate": 0 })
        wait(100)
        house.visible = false
        stations.setProperty(0, "favicon", tc.art)
        tryVerify(() => find(sheet, v => v.status === Image.Ready && v.source && v.source.toString() === tc.art) !== null, 10000)
        wait(400)
        house.visible = true
        arrived()
        tryVerify(() => reading() >= 3, 3000, "the logo stands at " + reading().toFixed(2) + " to 1")
    }
""", LIGHT, WHITE)


def test_a_row_scrolled_away_while_its_logo_is_read_leaves_no_errors(tmp_path):
    """Once through 400 stations filled the journal with a hundred lines of
    "attempted to evaluate a function in an invalid context"."""
    logos = tmp_path / "logos"
    logos.mkdir()
    for i in range(120):
        (logos / str(i)).write_bytes(png(WHITE))
    _run(tmp_path, ROW, """
    function test_scrolled_by() {
        failOnWarning(/invalid context/)
        house.height = 700
        for (let i = 0; i < 120; i++)
            stations.append({ "name": "Station " + i, "hostname": "h" + i, "favicon": "LOGOS/" + i, "codec": "", "bitrate": 0 })
        const list = find(sheet, v => v.positionViewAtIndex !== undefined)
        for (let round = 0; round < 2; round++) {
            for (let i = 0; i < 120; i += 10) {
                list.positionViewAtIndex(i, ListView.Beginning)
                list.forceLayout()
                waitForRendering(list, 200)
            }
            wait(300)
        }
    }
""".replace("LOGOS", logos.as_uri()), LIGHT, WHITE)


def test_rows_that_go_while_their_logos_are_read_leave_the_panel_up(tmp_path, monkeypatch):
    """Typing into the search while the logos were being read took all of
    plasmashell down: Qt frees a grab with the item it was taken from, also
    while the render thread is still writing it."""
    monkeypatch.setenv("QSG_RENDER_LOOP", "threaded")
    monkeypatch.setenv("QSG_RHI_BACKEND", "null")
    logo = tmp_path / "logo.png"
    logo.write_bytes(png(WHITE, 16))
    _run(tmp_path, """Component {
                id: rowKind
                Item {
                    id: row
                    required property url logo
                    width: 40; height: 40
                    LogoImage { id: art; anchors.fill: parent; asynchronous: false; source: row.logo }
                    LogoInk { picture: art }
                }
            }
            Item { id: shelf; anchors.fill: parent }""", """
    function test_typed() {
        for (let round = 0; round < 400; round++) {
            const rows = []
            for (let i = 0; i < 40; i++)
                rows.push(rowKind.createObject(shelf, { logo: "LOGO?" + round + "-" + i, x: i * 5 }))
            wait(4)
            verify(find(house.contentItem, v => v.asker !== undefined && v.visible) === null, "a copy is on show")
            rows.forEach(row => row.destroy())
        }
        // What the rows left in the window goes too, once it has been read.
        tryVerify(() => find(house.contentItem, v => v instanceof Image) === null, 3000, "copies stayed behind")
    }
""".replace("LOGO", logo.as_uri()), LIGHT, WHITE)


def _tray(source: str, picture: str) -> str:
    """The object around the one that holds `picture`: the tray under it."""
    lines = source.split("\n")
    at = next(i for i, line in enumerate(lines) if picture in line)
    opening = [i for i in range(at) if lines[i].rstrip().endswith("{")]
    pad = len(lines[at]) - len(lines[at].lstrip())
    image = next(i for i in reversed(opening) if len(lines[i]) - len(lines[i].lstrip()) < pad)
    indent = len(lines[image]) - len(lines[image].lstrip())
    first = next(i for i in reversed(opening) if i < image and len(lines[i]) - len(lines[i].lstrip()) < indent)
    closing = lines[first][: len(lines[first]) - len(lines[first].lstrip())] + "}"
    last = next(i for i in range(first + 1, len(lines)) if lines[i] == closing)
    return "\n".join(lines[first : last + 1])


TRAYS = {
    "web result": (FACE, "source: logoBook.usable(webItem.model.favicon)", "Item { width: 40; height: 40\nTRAY }"),
    "downloaded episode": (FACE, "? podDlRow.meta.art", "RowLayout {\nTRAY }"),
    "subscribed show": (FACE, "source: showRow.art", "RowLayout {\nTRAY }"),
    "recent episode": (FACE, "source: epsRow.art", "RowLayout {\nTRAY }"),
    "episode": (EPISODE, "source: epItem.episodeArt", "Item { width: 40; height: 40\nTRAY }"),
}


@pytest.mark.parametrize(("theme", "ink"), [(LIGHT, WHITE), (DARK, BLACK)], ids=["white on light", "black on dark"])
@pytest.mark.parametrize("name", TRAYS)
def test_the_other_trays_let_a_logo_be_read_too(tmp_path, name, theme, ink):
    source, picture, holder = TRAYS[name]
    _run(tmp_path, holder.replace("TRAY", _tray(source, picture)), """
    function test_reads() {
        arrived()
        tryVerify(() => reading() >= 3, 3000, "the logo stands at " + reading().toFixed(2) + " to 1")
    }
""", theme, ink)


@pytest.mark.parametrize("theme", [LIGHT, DARK], ids=["light", "dark"])
@pytest.mark.parametrize("name", TRAYS)
def test_a_coloured_logo_keeps_the_other_trays_as_they_were(tmp_path, name, theme):
    source, picture, holder = TRAYS[name]
    wash = {"web result": "Qt.alpha(root.accentTeal, 0.15)",
            "episode": "Qt.alpha(sheet.Kirigami.Theme.textColor, 0.08)"}.get(name, "Qt.alpha(sheet.Kirigami.Theme.textColor, 0.1)")
    _run(tmp_path, holder.replace("TRAY", _tray(source, picture)), """
    function test_kept() {
        arrived()
        compare(String(picture().parent.color), String(WASH), "the tray was changed")
    }
""".replace("WASH", wash), theme, COLOURS["red"])
