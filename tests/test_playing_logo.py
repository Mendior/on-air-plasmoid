# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A station's logo on the Playing page: whole, sharp, readable, asked for once.

A 32-pixel favicon was drawn 310 wide on a 175% screen, 17 times its own size,
and a wide one was cut to its middle ("LAI RAADIO" read "I RAAD"). These run the
page's own art blocks and the choice of picture from FullRepresentation.qml
against pictures on a loopback server.
"""

import http.server
import struct
import threading
import zlib
from pathlib import Path

import pytest
from qmlblocks import UI, block, never_ends, run_qml

FACE = (UI / "FullRepresentation.qml").read_text(encoding="utf-8")
MAIN = (UI / "main.qml").read_text(encoding="utf-8")


def png(width, height, ink=(208, 0, 0, 255), ground=(0, 0, 0, 0), margin=0.0):
    """An RGBA picture: `ink` inside, `ground` around it in a margin of that share."""
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    left, top = int(width * margin), int(height * margin)
    row = bytes(ground) * left + bytes(ink) * (width - 2 * left) + bytes(ground) * left
    blank = bytes(ground) * width
    rows = [row if top <= y < height - top else blank for y in range(height)]
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + r for r in rows))) + chunk(b"IEND", b""))


class _Server(http.server.ThreadingHTTPServer):
    def __init__(self, pictures):
        super().__init__(("127.0.0.1", 0), _Picture)
        self.pictures = pictures
        self.asked: list[str] = []
        self.reading: set[_Picture] = set()  # who still reads the picture that never ends


class _Picture(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        assert isinstance(self.server, _Server)
        if self.path == "/reading":
            body = str(len(self.server.reading)).encode()
        else:
            self.server.asked.append(self.path)
            body = self.server.pictures.get(self.path)
        if self.path.startswith("/endless"):
            self.server.reading.add(self)
            never_ends(self)
            self.server.reading.discard(self)
            return
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # an oversized read the widget gave up on

    def log_message(self, format, *args):
        pass


PAGE = """import QtQuick
import QtQuick.Effects
import QtQuick.Layouts
import QtTest
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import "ui"
import "ui/CoverLogic.js" as CoverLogic
import "ui/ColorLogic.js" as ColorLogic
import "ui/ViewLogic.js" as ViewLogic

Item {
    id: root
    width: 420
    height: 640
    Kirigami.Theme.inherit: false
    Kirigami.Theme.backgroundColor: "BACKGROUND"
    Kirigami.Theme.textColor: "TEXT"
    property color accent: "#6FCF97"
    property color accentBright: "#3BEE96"
    property color accentBrightText: "#38684c"
    property color accentTeal: "#2BB3A3"
    property int _accentMode: 0
    property int view: 1
    property bool faceShown: true
    property bool thrifty: false
    property string currentStation: "Station"
    property string currentStationFavicon: ""
    property string trackArtist: ""
    property string trackTitle: ""
    property string albumArtUrl: ""
    property string albumArtKind: ""
    property string trackArtUrl: ""
    property string imageurl: ""
    property string _podPlayingArt: ""
    property var settings: ({ showCoverArt: true, blurBackdrop: true })
    property bool isConnected: true
    property var _favBroken: ({})
    property var _favMap: ({})
    signal previewFailed(string url)
    LOGOBOOK
FAVICONSRC
    function faviconCacheBroken(url) {}
    function monogramText(name) { return "S" }
    function monogramHue(name) { return 100 }
    function i18n(s, a) { return a === undefined ? s : s.replace("%1", a) }
    function i18nc(c, s) { return s }
    readonly property string base: "BASE"
    readonly property string folder: "FOLDER"

    // The popup's own ground, which the frame and the plate are read against.
    Rectangle { anchors.fill: parent; color: Kirigami.Theme.backgroundColor }

    Item {
        id: fullRepresentation
        anchors.fill: parent
        property bool _streamActive: true
        property bool _podcastPlaying: false
CHOICE
FRESHLOOK
BACKDROP
        Item {
            id: nowPlayingFlick
            anchors.fill: parent
            ColumnLayout {
                id: nowPlayingPage
                anchors.fill: parent
ART
            }
        }
        Item { id: pillsRow; visible: false }
        Item { id: labelsCol }
        Item { id: transportRow }
        Item { id: seekRow; visible: false }
        Item { id: episodeControls; visible: false }
        Item { id: actionsRow; visible: false }
        Item { id: podcastActionsRow; visible: false }
    }

    TestCase {
        name: "PlayingLogo"
        when: windowShown

        function init() {
            root.width = 420
            root.currentStationFavicon = ""
            root.trackArtUrl = ""
            logoBook.failures = {}
            root._podPlayingArt = ""
            fullRepresentation._podcastPlaying = false
            fullRepresentation._brokenArtUrls = {}
            tryCompare(artImage, "status", Image.Null, 10000)
        }
        function show(address) {
            root.currentStationFavicon = address
            tryCompare(artImage, "status", Image.Ready, 10000)
            wait(100)
        }
        // How many connections still read the picture that never ends.
        function held() {
            let said = ""
            const ask = new XMLHttpRequest()
            ask.onreadystatechange = () => { if (ask.readyState === ask.DONE) said = ask.responseText }
            ask.open("GET", root.base + "/reading")
            ask.send()
            tryVerify(() => said !== "", 5000)
            return Number(said)
        }
        function touch() {
            for (const child of artContainer.children)
                if (child.largerOffered !== undefined) return child
        }
        // The item the record's mask is drawn by sits beside the logo it masks.
        function effect(item) {
            for (const child of item.parent.children)
                if (String(child).startsWith("QQuickMultiEffect")) return child
        }
BODY
    }
}
"""


def _page(tmp_path: Path, body: str, *, base="", folder="", background="#eff0f1", text="#232629", env=None):
    start = FACE.index("    property var _brokenArtUrls")
    choice = FACE[start:FACE.index("    Connections {", start)]
    book = next(line for line in MAIN.splitlines() if line.strip().startswith("LogoBook {"))
    qml = (PAGE.replace("CHOICE", choice)
               .replace("FRESHLOOK", block(FACE, "function onCurrentStationChanged() { fullRepresentation._brokenArtUrls"))
               .replace("LOGOBOOK", book.strip())
               .replace("FAVICONSRC", block(MAIN, "function faviconSrc(url) {"))
               .replace("BACKDROP", block(FACE, "PlayerBackdrop {"))
               .replace("ART", block(FACE, "id: artContainer"))
               .replace("BODY", body)
               .replace("BASE", base)
               .replace("FOLDER", folder)
               .replace("BACKGROUND", background)
               .replace("TEXT", text)
               .replace("Plasmoid.configuration", "root.settings"))
    run_qml(tmp_path, qml, **(env or {}))


def _served(tmp_path: Path, pictures: dict, body: str, **page) -> list[str]:
    server = _Server(pictures)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        _page(tmp_path, body, base="http://127.0.0.1:%d" % server.server_address[1], **page)
        return list(server.asked)
    finally:
        server.shutdown()
        server.server_close()


def _files(tmp_path: Path, pictures: dict) -> str:
    folder = tmp_path / "logos"
    folder.mkdir(exist_ok=True)
    for name, data in pictures.items():
        (folder / name).write_bytes(data)
    return folder.as_uri()


# The sizes and shapes a station's logo comes in. A drawing has no pixels of
# its own, so it has no size to double.
SIZES = [(16, 16), (32, 32), (64, 64), (96, 96), (200, 200), (600, 600), (900, 150), (150, 900)]


@pytest.mark.parametrize("scale", ["1", "1.25", "1.75", "2"])
def test_a_logo_is_shown_whole_at_no_more_than_twice_its_pixels(tmp_path, scale):
    pictures = {"%dx%d.png" % size: png(*size) for size in SIZES}
    folder = _files(tmp_path, pictures)
    rows = "".join('{ tag: "%dx%d", w: %d, h: %d },' % (w, h, w, h) for w, h in SIZES)
    _page(tmp_path, """
        function test_whole_data() { return [ROWS] }
        function test_whole(data) {
            show(root.folder + "/" + data.w + "x" + data.h + ".png")
            const img = artImage._image, dpr = Screen.devicePixelRatio
            verify(img.width <= artImage.width + 0.5 && img.height <= artImage.height + 0.5,
                   "cut by the frame: " + img.width + " by " + img.height + " in " + artImage.width)
            fuzzyCompare(img.width / img.height, data.w / data.h, 0.02 * data.w / data.h)
            // Read at most 600 pixels a side, so a wide or tall one is scaled from that.
            const read = artImage.natural
            verify(img.width * dpr <= 2 * read.width + 0.5 && img.height * dpr <= 2 * read.height + 0.5,
                   "drawn " + img.width * dpr + " screen pixels from " + read.width)
            // A square logo of at least half the frame's screen pixels fills it, as a cover does.
            if (data.w === data.h && data.w >= artImage.width * dpr / 2)
                compare(Math.round(img.width), Math.round(artImage.width))
            else if (data.w === data.h)
                fuzzyCompare(img.width * dpr, 2 * data.w, 1)
        }
    """.replace("ROWS", rows), folder=folder, env={"QT_SCALE_FACTOR": scale})


def test_a_drawing_and_see_through_logos_are_shown_whole(tmp_path):
    folder = _files(tmp_path, {"black.png": png(64, 64, (0, 0, 0, 255), margin=0.25),
                               "white.png": png(64, 64, (255, 255, 255, 255), margin=0.25)})
    (tmp_path / "logos" / "nodim.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="90" height="30" fill="#d00000"/></svg>')
    _page(tmp_path, """
        function test_whole_data() {
            return [{ tag: "black", file: "black.png", w: 1, h: 1 },
                    { tag: "white", file: "white.png", w: 1, h: 1 },
                    { tag: "a drawing that declares no size", file: "nodim.svg", w: 3, h: 1 }]
        }
        function test_whole(data) {
            show(root.folder + "/" + data.file)
            const img = artImage._image
            verify(img.width <= artImage.width + 0.5 && img.height <= artImage.height + 0.5,
                   "cut by the frame: " + img.width + " by " + img.height)
            fuzzyCompare(img.width / img.height, data.w / data.h, 0.05)
        }
    """, folder=folder)


def test_a_resized_popup_fits_the_logo_again(tmp_path):
    folder = _files(tmp_path, {"100.png": png(100, 100)})
    _page(tmp_path, """
        function test_resize() {
            show(root.folder + "/100.png")
            const img = artImage._image
            fuzzyCompare(img.width, 200, 0.5)   // twice its own pixels
            root.width = 200
            tryVerify(() => artImage.width < 180)
            // 100 pixels are now half the frame or more, so it fills it.
            tryVerify(() => Math.abs(img.width - artImage.width) < 0.5, 3000,
                      "drawn " + img.width + " in a frame of " + artImage.width)
            root.width = 420
            tryVerify(() => Math.abs(img.width - 200) < 0.5, 3000, "drawn " + img.width)
        }
    """, folder=folder, env={"QT_SCALE_FACTOR": "1"})


def test_a_song_cover_and_a_show_picture_fill_the_frame_as_before(tmp_path):
    folder = _files(tmp_path, {"cover.png": png(900, 150, (0, 120, 200, 255)), "small.png": png(32, 32)})
    _page(tmp_path, """
        function test_fills_data() {
            return [{ tag: "the song's cover", set: () => root.trackArtUrl = root.folder + "/cover.png" },
                    { tag: "a picture of the artist", set: () => { root.albumArtUrl = root.folder + "/cover.png"; root.albumArtKind = "artist" } },
                    { tag: "a show's picture", set: () => { fullRepresentation._podcastPlaying = true; root._podPlayingArt = root.folder + "/cover.png" } },
                    { tag: "the stream's picture", set: () => root.imageurl = root.folder + "/cover.png" }]
        }
        function cleanup() { root.albumArtUrl = ""; root.albumArtKind = ""; root.imageurl = "" }
        function test_fills(data) {
            root.currentStationFavicon = root.folder + "/small.png"
            data.set()
            tryVerify(() => artImage.source.toString().endsWith("cover.png") && artImage.status === Image.Ready, 10000)
            wait(100)
            compare(artImage._image.height, artImage.height)
            verify(artImage._image.width > artImage.width, "a wide cover is no longer cropped to fill")
        }
    """, folder=folder)


def test_a_framed_logo_does_not_breathe_and_a_cover_still_does(tmp_path):
    folder = _files(tmp_path, {"small.png": png(32, 32), "cover.png": png(900, 150)})
    _page(tmp_path, """
        function widest() {
            let most = 1
            for (let i = 0; i < 14; i++) { wait(100); most = Math.max(most, artFrame.scale) }
            return most
        }
        function test_breathing() {
            show(root.folder + "/small.png")
            compare(widest(), 1, "a sharp logo is resampled all the time")
            root.trackArtUrl = root.folder + "/cover.png"
            tryVerify(() => artImage.source.toString().endsWith("cover.png") && artImage.status === Image.Ready)
            verify(widest() > 1.001, "a cover no longer breathes")
            root.trackArtUrl = ""
            tryVerify(() => artImage.source.toString().endsWith("small.png") && artImage.status === Image.Ready)
            wait(100)
            compare(artFrame.scale, 1, "the logo is left scaled where the breath stopped")
        }
    """, folder=folder)


def test_a_small_logo_stands_on_a_calm_ground_of_its_own(tmp_path):
    folder = _files(tmp_path, {"32.png": png(32, 32)})
    _page(tmp_path, """
        function test_ground() {
            show(root.folder + "/32.png")
            // A point near the frame's corner, well clear of the picture.
            const at = artImage.mapToItem(root, artImage.width * 0.1, artImage.height * 0.1)
            const corner = grabImage(root).pixel(Math.round(at.x), Math.round(at.y))
            compare(String(corner), String(artImage._frame.item.surface))
        }
    """, folder=folder, env={"QT_SCALE_FACTOR": "1"})


def test_the_level_bars_stay_readable_over_a_framed_logo(tmp_path):
    folder = _files(tmp_path, {"32.png": png(32, 32)})
    _page(tmp_path, """
        function test_bars() {
            show(root.folder + "/32.png")
            verify(playingEq.visible)
            const read = ColorLogic.contrast(playingEq.barColor, artImage._frame.item.surface)
            verify(read >= 3, "level bars at " + read.toFixed(2) + " to 1")
        }
    """, folder=folder, env={"QT_SCALE_FACTOR": "1"})


@pytest.mark.parametrize(("theme", "background", "text", "ink"), [
    ("light", "#eff0f1", "#232629", (255, 255, 255, 255)),
    ("light", "#eff0f1", "#232629", (0, 0, 0, 255)),
    ("dark", "#2a2e32", "#fcfcfc", (255, 255, 255, 255)),
    ("dark", "#2a2e32", "#fcfcfc", (0, 0, 0, 255)),
    ("light", "#eff0f1", "#232629", (0x1d, 0xb9, 0x54, 255)),
    ("dark", "#2a2e32", "#fcfcfc", (0xd0, 0x00, 0x00, 255)),
])
@pytest.mark.parametrize("side", [64, 600])
def test_a_see_through_logo_can_be_read_on_what_stands_behind_it(tmp_path, theme, background, text, ink, side):
    folder = _files(tmp_path, {"logo.png": png(side, side, ink, margin=0.25)})
    _page(tmp_path, """
        // The logo's own ink against its clear part, which shows what is behind it.
        function reading() {
            const img = artImage._image
            const at = img.mapToItem(root, img.width / 2, img.height / 2)
            const frame = grabImage(root)
            const ink = frame.pixel(Math.round(at.x), Math.round(at.y))
            const ground = frame.pixel(Math.round(at.x), Math.round(at.y - 0.375 * img.height))
            return ColorLogic.contrast(ink, ground)
        }
        function test_reads() {
            show(root.folder + "/logo.png")
            tryVerify(() => reading() >= 3, 3000, "the logo stands at " + reading().toFixed(2) + " to 1")
        }
    """, folder=folder, background=background, text=text, env={"QT_SCALE_FACTOR": "1"})


@pytest.mark.parametrize("scale", ["1", "1.75", "2"])
def test_the_records_mask_is_as_sharp_as_the_screen(tmp_path, scale):
    folder = _files(tmp_path, {"200.png": png(200, 200)})
    _page(tmp_path, """
        function test_mask() {
            root.settings = { showCoverArt: false }
            root.currentStationFavicon = root.folder + "/200.png"
            tryCompare(vinylCenterLogo, "status", Image.Ready, 10000)
            wait(100)
            const mask = effect(vinylCenterLogo)
            verify(mask !== undefined, "the record's logo has no mask")
            const source = mask.maskSource, dpr = Screen.devicePixelRatio
            const pixels = source.textureSize.width > 0 ? source.textureSize.width : source.sourceItem.width * dpr
            verify(pixels >= vinylCenterLogo.width * dpr - 0.5,
                   "a mask of " + pixels + " pixels for a logo of " + vinylCenterLogo.width * dpr)
            compare(source.sourceItem.radius, source.sourceItem.width / 2)
            // What the shader makes of a half-covered pixel of the circle's edge:
            // smoothstep(min * (1 + spread) - spread, min * (1 + spread), alpha).
            const low = mask.maskThresholdMin * (1 + mask.maskSpreadAtMin) - mask.maskSpreadAtMin
            const high = mask.maskThresholdMin * (1 + mask.maskSpreadAtMin)
            const t = Math.max(0, Math.min(1, (0.25 - low) / (high - low || 1e-6)))
            const kept = t * t * (3 - 2 * t)
            verify(kept > 0.05 && kept < 0.5, "a quarter-covered edge pixel is kept at " + kept)
        }
    """, folder=folder, env={"QT_SCALE_FACTOR": scale})


def test_a_still_record_draws_nothing(tmp_path):
    folder = _files(tmp_path, {"200.png": png(200, 200)})
    _page(tmp_path, """
        property int frames: 0
        Connections {
            target: root.Window.window
            function onAfterRendering() { frames++ }
        }
        function test_idle() {
            root.settings = { showCoverArt: false }
            fullRepresentation._streamActive = false
            root.currentStationFavicon = root.folder + "/200.png"
            tryCompare(vinylCenterLogo, "status", Image.Ready, 10000)
            wait(1500)
            frames = 0
            wait(1000)
            compare(frames, 0, "something keeps drawing over a record that stands still")
        }
    """, folder=folder)


SHOWN_AND_BACK = """
        function test_once() {
            root.currentStationFavicon = root.base + "FIRST"
            tryCompare(artImage, "status", Image.Ready, 10000)
            tryCompare(vinylCenterLogo, "status", Image.Ready, 10000)
            wait(300)
            root.currentStationFavicon = root.base + "SECOND"
            wait(100)
            tryCompare(artImage, "status", Image.Ready, 10000)
            tryCompare(vinylCenterLogo, "status", Image.Ready, 10000)
            wait(300)
            fullRepresentation.visible = false
            root.view = 0
            wait(100)
            root.view = 1
            fullRepresentation.visible = true
            wait(300)
        }
"""


@pytest.mark.parametrize(("first", "second", "pictures"), [
    ("/a.png", "/b.png", {"/a.png": png(64, 64), "/b.png": png(64, 64, (0, 0, 0, 255))}),
    # A 12 MB logo was asked for three times: the cover, the blur and the record.
    ("/a.png", "/b.png", {"/a.png": png(2200, 2200), "/b.png": png(2200, 2200, (0, 0, 0, 255))}),
    ("/a", "/b", {"/a": png(64, 64), "/b": png(64, 64, (0, 0, 0, 255))}),
])
def test_a_station_logo_is_asked_for_once(tmp_path, first, second, pictures):
    asked = _served(tmp_path, pictures, SHOWN_AND_BACK.replace("FIRST", first).replace("SECOND", second))
    assert asked == [first, second], "a logo was asked for again"


@pytest.mark.parametrize("path", ["/a", "/a.png"])
def test_a_logo_is_asked_for_once_however_often_a_song_cover_comes_and_goes(tmp_path, path):
    folder = _files(tmp_path, {"cover.png": png(300, 300, (0, 120, 200, 255))})
    asked = _served(tmp_path, {path: png(64, 64)}, """
        function shown(ending) {
            tryVerify(() => artImage.source.toString().endsWith(ending) && artImage.status === Image.Ready, 10000)
            wait(300)
        }
        function test_once() {
            root.currentStationFavicon = root.base + "PATH"
            shown("PATH")
            tryCompare(vinylCenterLogo, "status", Image.Ready, 10000)
            for (let song = 0; song < 2; song++) {
                root.trackArtUrl = root.folder + "/cover.png"
                shown("/cover.png")
                tryCompare(vinylCenterLogo, "status", Image.Ready, 10000)
                root.trackArtUrl = ""
                shown("PATH")
            }
        }
    """.replace("PATH", path), folder=folder)
    assert asked == [path], "a logo was asked for again"


@pytest.mark.parametrize("path", ["/a", "/a.png"])
def test_a_logo_under_a_song_cover_is_not_asked_for_again_when_the_cover_goes(tmp_path, path):
    folder = _files(tmp_path, {"cover.png": png(300, 300, (0, 120, 200, 255))})
    asked = _served(tmp_path, {path: png(64, 64)}, """
        function test_once() {
            root.trackArtUrl = root.folder + "/cover.png"
            root.currentStationFavicon = root.base + "PATH"
            tryCompare(artImage, "status", Image.Ready, 10000)
            tryCompare(vinylCenterLogo, "status", Image.Ready, 10000)
            wait(300)
            root.trackArtUrl = ""
            tryVerify(() => artImage.source.toString().endsWith("PATH") && artImage.status === Image.Ready, 10000)
            wait(300)
        }
    """.replace("PATH", path), folder=folder)
    assert asked == [path], "a logo was asked for again"


@pytest.mark.parametrize("path", ["/gone.png", "/gone"])
def test_a_logo_that_is_not_there_is_asked_for_once(tmp_path, path):
    asked = _served(tmp_path, {}, """
        function test_once() {
            root.currentStationFavicon = root.base + "PATH"
            tryVerify(() => Object.keys(fullRepresentation._brokenArtUrls).length === 1, 10000)
            wait(300)
            root.view = 0
            wait(100)
            root.view = 1
            wait(300)
            compare(artImage.source.toString(), "")
        }
    """.replace("PATH", path))
    assert asked == [path], "a missing logo was asked for again"


# With the covers switched off the record reads the logo itself.
@pytest.mark.parametrize("covers", ["true", "false"])
def test_a_logo_that_failed_rests_until_the_network_or_a_press_asks_again(tmp_path, covers):
    asked = _served(tmp_path, {}, """
        function asks(address) {
            root.currentStationFavicon = address
            const picture = COVERS ? artImage : vinylCenterLogo
            compare(picture.source.toString(), address)
            tryCompare(picture, "source", "", 10000)
            wait(300)
        }
        function rests() {
            wait(300)
            compare(artImage.source.toString() + vinylCenterLogo.source.toString(), "")
        }
        function test_rests() {
            root.settings = { showCoverArt: COVERS }
            asks(root.base + "/gone.png")
            root.trackTitle = "The next song"
            rests()
            // Another station and back again.
            root.currentStation = "Other"
            root.currentStationFavicon = ""
            wait(50)
            root.currentStation = "Station"
            root.currentStationFavicon = root.base + "/gone.png"
            rests()
            root.isConnected = false
            rests()
            root.isConnected = true
            asks(root.base + "/gone.png")
            rests()
            // A press on the station frees its logo (refreshServer in main.qml).
            logoBook.forgive(root.base + "/gone.png")
            asks(root.base + "/gone.png")
        }
    """.replace("COVERS", covers))
    assert asked == ["/gone.png"] * 3, "one request, one when the network came back and one for the press"


def test_a_song_cover_lost_with_the_network_is_asked_for_again_when_it_returns(tmp_path):
    asked = _served(tmp_path, {"/logo.png": png(64, 64)}, """
        function shown(ending) {
            tryVerify(() => artImage.source.toString().endsWith(ending) && artImage.status === Image.Ready, 10000)
            wait(300)
        }
        function test_again() {
            root.currentStationFavicon = root.base + "/logo.png"
            root.trackArtUrl = root.base + "/cover.png"
            shown("/logo.png")
            root.isConnected = false
            wait(300)
            root.isConnected = true
            compare(artImage.source.toString(), root.base + "/cover.png")
            shown("/logo.png")
        }
    """)
    assert [path for path in asked if path == "/cover.png"] == ["/cover.png"] * 2


@pytest.mark.parametrize("covers", ["true", "false"])
def test_a_logo_that_never_ends_is_let_go(tmp_path, covers):
    asked = _served(tmp_path, {}, """
        function test_let_go() {
            root.settings = { showCoverArt: COVERS }
            artImage.patienceMs = vinylCenterLogo.patienceMs = 1500
            const picture = COVERS ? artImage : vinylCenterLogo
            root.currentStationFavicon = root.base + "/endless.png"
            tryCompare(picture, "status", Image.Loading, 2000)
            wait(300)
            compare(held(), 1)
            tryVerify(() => picture.status !== Image.Loading, 8000, "still loading past its patience")
            wait(500)
            compare(held(), 0, "the connection is still open")
        }
    """.replace("COVERS", covers))
    assert asked == ["/endless.png"], "a logo that was let go is asked for again"


def test_a_song_cover_that_never_ends_gives_way_to_the_logo(tmp_path):
    asked = _served(tmp_path, {"/logo.png": png(64, 64)}, """
        function test_gives_way() {
            artImage.patienceMs = 1500
            root.currentStationFavicon = root.base + "/logo.png"
            root.trackArtUrl = root.base + "/endless.png"
            tryCompare(artImage, "status", Image.Loading, 2000)
            wait(300)
            compare(held(), 1)
            tryVerify(() => artImage.source.toString().endsWith("/logo.png") && artImage.status === Image.Ready, 8000,
                      "the page still waits for the cover")
            wait(500)
            compare(held(), 0, "the connection is still open")
        }
    """)
    assert sorted(asked) == ["/endless.png", "/logo.png"]


# The larger view grows out of the picture on the page: a logo shown whole has
# to start at that size, not at the size that would cut it to fill the frame.
@pytest.mark.parametrize("size", [(600, 540), (1200, 1200)])
def test_the_larger_view_opens_from_the_picture_as_the_page_shows_it(tmp_path, size):
    folder = _files(tmp_path, {"logo.png": png(*size)})
    _page(tmp_path, """
        function larger(item) {
            if (item.fromScale !== undefined) return item
            for (let i = 0; i < item.children.length; i++) {
                const found = larger(item.children[i])
                if (found) return found
            }
            return null
        }
        function test_opens() {
            root.width = 600
            show(root.folder + "/logo.png")
            verify(touch().largerOffered, "no larger view to open for a frame of " + artImage.width)
            const big = larger(fullRepresentation), img = artImage._image
            fuzzyCompare(big.fromScale * big.width, img.width, 2.5)
            fuzzyCompare(big.fromScale * big.height, img.height, 2.5)
        }
    """, folder=folder, env={"QT_SCALE_FACTOR": "1"})


@pytest.mark.parametrize(("size", "offered"), [((32, 32), False), ((1200, 1200), True), ((900, 150), False)])
def test_the_larger_view_is_offered_as_before(tmp_path, size, offered):
    folder = _files(tmp_path, {"logo.png": png(*size)})
    _page(tmp_path, """
        function test_offered() {
            root.width = 600
            show(root.folder + "/logo.png")
            compare(touch().largerOffered, OFFERED)
        }
    """.replace("OFFERED", "true" if offered else "false"), folder=folder, env={"QT_SCALE_FACTOR": "1"})
