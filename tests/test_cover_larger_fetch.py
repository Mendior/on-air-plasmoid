# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""Showing the cover larger must not fetch the picture a second time.

The larger view is a second Image with the cover's address. Qt hands two
Images the same pixmap when they ask for the same address in the same size
and with the same fitting mode, and fetches again when any of them differs,
so the promise hangs on CoverTouch.qml asking the way FullRepresentation.qml
does: two numbers, and no fitting mode on either. Here it is measured
instead of believed: a server on the loopback counts what is asked of it
while the real component shows a picture larger. The second run asks for
another size on purpose, to see that the count can go up at all.

The picture served is 400 pixels a side. Read without a fitting mode it
keeps that size, which is what lets the larger view stop at twice a
picture's own pixels; the same run checks that it did.
"""

import http.server
import os
import shutil
import struct
import subprocess
import threading
import time
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "package" / "contents" / "ui"
RUNNER = os.environ.get("QMLTESTRUNNER", "/usr/lib/qt6/bin/qmltestrunner")


def _png(side=400, rgb=(59, 238, 150), height=None, bands=False):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    if bands:
        row = b"\x00" + b"\xff\x00\x00" * 8 + bytes(rgb) * (side - 16) + b"\x00\x00\xff" * 8
    else:
        row = b"\x00" + bytes(rgb) * side
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, height or side, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * (height or side))) + chunk(b"IEND", b""))


HARNESS = """import QtQuick
import QtTest
import "%(ui)s"

FocusScope {
    id: root
    width: 420
    height: 420
    focus: true
    property color accent: "#3BEE96"
    property color accentTextOn: "#000000"
    function i18n(s) { return s; }
    function i18nc(context, s) { return s; }

    Item {
        x: 110; y: 110; width: 200; height: 200
        // The page's own cover, as FullRepresentation.qml declares it.
        CoverImage {
            id: cover
            anchors.fill: parent
            anchors.margins: 1
            source: "%(url)s"
        }
        CoverTouch {
            id: touch
            anchors.fill: parent
            face: root
            art: cover.status === Image.Ready ? cover.displaySource : ""
            largeDrawing: cover.largeDrawing
            natural: cover.natural
            open: function(address) {}
        }
    }
    Image { id: other; sourceSize.width: 300; sourceSize.height: 300; asynchronous: true }
    Canvas { id: sample; visible: false; width: 1; height: 1; contextType: "2d" }

    TestCase {
        name: "CoverLargerFetch"
        when: windowShown
        function pixelsOf(item) {
            var frame = null;
            verify(item.grabToImage(function(result) { frame = result; }));
            tryVerify(function() { return frame !== null; });
            var url = frame.url.toString();
            sample.loadImage(url);
            tryVerify(function() { return sample.isImageLoaded(url); });
            return sample.getContext("2d").createImageData(url);
        }
        function pixel(image, x, y) {
            var at = (y * image.width + x) * 4;
            return [image.data[at], image.data[at + 1], image.data[at + 2], image.data[at + 3]];
        }
        function test_the_cover_is_shown_larger() {
            tryCompare(cover, "status", Image.Ready, 10000);
            // Its own 400 pixels, drawn to cover the frame of 200.
            compare(cover.natural.width, 400);
            fuzzyCompare(cover._image.width, 198, 0.01);
            mouseClick(touch, 100, 100);
            verify(touch.larger);
            tryCompare(touch._largerImage, "status", Image.Ready, 10000);
            compare(touch._largerImage.natural.width, 400);
            verify(touch._largerImage._image.paintedWidth > 200);
            wait(50);
            var image = pixelsOf(touch._largerImage);
            compare(pixel(image, Math.floor(image.width / 2), Math.floor(image.height / 2)), [59, 238, 150, 255]);
            if (%(other)s) {
                other.source = cover.source;
                tryCompare(other, "status", Image.Ready, 10000);
            }
            wait(300);
        }
    }
}
"""


class _Server(http.server.ThreadingHTTPServer):
    """Keeps the path of every request it was sent."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Counting)
        self.asked: list[str] = []


DRAWING = (b'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="80" viewBox="0 0 200 80">'
           b'<rect width="200" height="80" fill="#223344"/></svg>')


class _Counting(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        assert isinstance(self.server, _Server)
        self.server.asked.append(self.path)
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_port}/small")
            self.end_headers()
            return
        drawing = self.path.startswith("/logo")
        body = DRAWING if drawing else _png()
        if self.path == "/portrait" or self.path.startswith("/logo-portrait"):
            body = DRAWING.replace(b'200', b'40')
            drawing = True
        if self.path == "/small":
            body = _png(32, height=15)
        if self.path == "/bands":
            body = _png(32, height=15, bands=True)
        if self.path == "/tall":
            body = _png(100, height=2000)
        if self.path == "/wide.png":
            body = _png(900, height=150)
        if self.path == "/huge.png":
            body = _png(2000)
        if self.path == "/slow":
            time.sleep(0.5)
        if self.path == "/bad":
            body = b"<html><svg>PrivateBrokenCover</svg></html>"
        if self.path == "/large":
            body += bytes(2097152)
        if self.path == "/large-svg":
            drawing = True
            body = DRAWING.replace(b"</svg>", b"<!--" + b"x" * 2097152 + b"--></svg>")
        self.send_response(200)
        self.send_header("Content-Type", "image/svg+xml" if drawing else "image/png")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass  # The client left a superseded or oversized response.

    def log_message(self, format, *args):
        pass


DRAWN = """import QtQuick
import QtTest
import "%(ui)s"

Item {
    width: 300
    height: 300
    CoverImage { id: page; width: 200; height: 200; source: "%(url)s" }
    property var requestedSizes: []
    Connections {
        target: page._image
        function onSourceChanged() {
            if (page._image.source.toString())
                requestedSizes.push(Qt.size(page._image.sourceSize.width, page._image.sourceSize.height))
        }
    }
    TestCase {
        name: "CoverDrawingFetch"
        when: windowShown
        function test_a_drawing_from_the_network_keeps_its_shape() {
            tryCompare(page, "status", Image.Ready, 10000);
            fuzzyCompare(page._image.width / page._image.height, 2.5, 0.1);
            fuzzyCompare(Math.min(page._image.width, page._image.height), 200, 0.5);
            wait(50);
            compare(grabImage(page).pixel(100, 100), "#223344");
            verify(page.natural.width <= 620 && page.natural.height <= 620,
                   "read at " + page.natural.width + " by " + page.natural.height);
            if (%(other)s) {
                compare(Math.max(page.natural.width, page.natural.height), 600);
                compare(requestedSizes, [Qt.size(600, 240)], "the first full request must already fit the drawing");
            }
            wait(300);
        }
    }
}
"""


def _fetches(tmp_path, other_size, path="/cover.png", harness=HARNESS):
    server = _Server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        test = tmp_path / ("tst_fetch_%s_%s.qml" % (path.strip("/").replace(".", "_"), other_size))
        test.write_text(harness % {
            "ui": UI.as_uri(),
            "url": "http://127.0.0.1:%d%s" % (server.server_address[1], path),
            "other": "true" if other_size else "false",
        }, encoding="utf-8")
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        done = subprocess.run([RUNNER, "-input", str(test)], capture_output=True, text=True, timeout=120, env=env)
        assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
        assert "Binding loop detected" not in done.stdout + done.stderr
        assert "data:application/octet-stream;base64," not in done.stdout + done.stderr
        return list(server.asked)
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(shutil.which(RUNNER) is None, reason="qmltestrunner is not installed here; the gate on a Qt machine runs this")
def test_the_larger_cover_is_the_picture_the_page_already_holds(tmp_path):
    assert _fetches(tmp_path, other_size=False) == ["/cover.png"], (
        "showing the cover larger fetched the picture again")
    assert _fetches(tmp_path, other_size=True) == ["/cover.png", "/cover.png"], (
        "an Image of another size did not fetch either, so the count above proves nothing")


@pytest.mark.skipif(shutil.which(RUNNER) is None, reason="qmltestrunner is not installed here; the gate on a Qt machine runs this")
def test_a_drawing_from_the_network_is_asked_for_its_shape_once(tmp_path):
    """A station's logo that is an SVG is on the network until the logo cache
    has it. Named ".svg", Qt fills the whole source size with it, 600 by 600
    whatever its shape, and a logo of 200 by 80 was drawn squeezed. Its shape
    is read off a copy of 16 pixels first: one more request for that one
    file, and then it is rendered in its shape inside the source size.

    The same drawing at a URL without an extension keeps its shape with one
    request. Qt 6.12.1 previously rendered this one into a square too.
    """
    assert _fetches(tmp_path, True, "/logo.svg", DRAWN) == ["/logo.svg", "/logo.svg"], (
        "a drawing named so is no longer asked for its shape, or is asked more than once")
    assert _fetches(tmp_path, False, "/logo", DRAWN) == ["/logo"], (
        "a picture that is not named a drawing is fetched more than once")


@pytest.mark.skipif(shutil.which(RUNNER) is None, reason="requires Qt Quick")
def test_switching_station_drawings_never_resizes_the_previous_source(tmp_path):
    harness = """import QtQuick
import QtTest
import "%(ui)s"
Item {
    width: 220; height: 220
    CoverImage { id: page; anchors.fill: parent }
    property var wrongSizes: []
    Connections {
        target: page._image
        function checkSize() {
            const source = page._image.source.toString()
            if (!source) return
            const size = page._image.sourceSize
            const portrait = source.includes("portrait")
            if (size.width !== (portrait ? 300 : 600) || size.height !== (portrait ? 600 : 240))
                wrongSizes.push([source.slice(source.lastIndexOf("/") + 1), size.width, size.height])
        }
        function onSourceChanged() { checkSize() }
        function onSourceSizeChanged() { checkSize() }
    }
    TestCase {
        name: "ChangingStationDrawing"
        when: windowShown
        function test_switch() {
            for (let i = 0; i < 8; i++) {
                const portrait = i %% 2 === 1
                const url = "%(url)s" + (portrait ? "-portrait" : "-wide") + i + ".svg"
                page.source = url
                tryVerify(() => page._image.source.toString() === url && page.status === Image.Ready)
                compare(page.natural, portrait ? Qt.size(300, 600) : Qt.size(600, 240))
            }
            compare(wrongSizes, [], "each active URL should be painted at its own measured size")
        }
    }
}
"""
    expected = [f"/logo-{'portrait' if i % 2 else 'wide'}{i}.svg" for i in range(8)]
    reads = _fetches(tmp_path, False, "/logo", harness)
    assert sorted(reads) == sorted(expected * 2), "each station needs its sketch and one full drawing"


@pytest.mark.skipif(shutil.which(RUNNER) is None, reason="requires Qt Quick")
@pytest.mark.parametrize(("path", "width", "height", "colour"), [
    ("/portrait", 300, 600, "#223344"), ("/tall", 30, 600, "#3bee96"), ("/small", 32, 15, "#3bee96"),
])
def test_an_extensionless_picture_keeps_its_pixels_and_its_shape(tmp_path, path, width, height, colour):
    start = DRAWN.index("            fuzzyCompare(")
    end = DRAWN.index("            wait(300);", start)
    harness = DRAWN[:start] + f"""
            compare(page.natural, Qt.size({width}, {height}));
            wait(50);
            compare(grabImage(page).pixel(100, 100), "{colour}");
""" + DRAWN[end:]
    assert _fetches(tmp_path, False, path, harness) == [path]


@pytest.mark.skipif(shutil.which(RUNNER) is None, reason="requires Qt Quick")
@pytest.mark.parametrize(("path", "count"), [("/record", 1), ("/large", 2)])
def test_a_raster_at_an_endpoint_opens_larger_without_another_request(tmp_path, path, count):
    assert _fetches(tmp_path, False, path) == [path] * count


@pytest.mark.skipif(shutil.which(RUNNER) is None, reason="requires Qt Quick")
def test_a_large_svg_at_an_endpoint_keeps_its_shape_in_both_views(tmp_path):
    harness = HARNESS.replace("compare(cover.natural.width, 400);", "compare(cover.natural, Qt.size(600, 240));")
    harness = harness.replace("width: 420", "width: 900")
    harness = harness.replace("width: 200; height: 200", "width: 160; height: 160")
    harness = harness.replace("fuzzyCompare(cover._image.width, 198, 0.01);", "")
    harness = harness.replace("compare(touch._largerImage.natural.width, 400);",
                              "compare(touch._largerImage.natural, Qt.size(600, 240));")
    harness = harness.replace("[59, 238, 150, 255]", "[34, 51, 68, 255]")
    assert _fetches(tmp_path, False, "/large-svg", harness) == ["/large-svg"] * 3


@pytest.mark.skipif(shutil.which(RUNNER) is None, reason="requires Qt Quick")
def test_a_small_endpoint_logo_keeps_its_own_pixels_on_a_scaled_screen(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_SCALE_FACTOR", "1.75")
    harness = HARNESS.replace("width: 200; height: 200", "width: 12; height: 12")
    harness = harness.replace("compare(cover.natural.width, 400);", "compare(cover.natural, Qt.size(32, 15));")
    harness = harness.replace("fuzzyCompare(cover._image.width, 198, 0.01);", "")
    harness = harness.replace("mouseClick(touch, 100, 100)", "mouseClick(touch, 5, 5)")
    harness = harness.replace("compare(touch._largerImage.natural.width, 400);",
                              "compare(touch._largerImage.natural, Qt.size(32, 15));")
    harness = harness.replace("verify(touch._largerImage._image.paintedWidth > 200);",
                              "verify(touch._largerImage._image.paintedWidth > cover._image.paintedWidth);")
    harness = harness.replace("if (%(other)s)", """
            compare(pixel(image, 3, 3), [255, 0, 0, 255]);
            compare(pixel(image, image.width - 4, image.height - 3), [0, 0, 255, 255]);
            if (%(other)s)""")
    assert _fetches(tmp_path, False, "/bands", harness) == ["/bands"]


@pytest.mark.skipif(shutil.which(RUNNER) is None, reason="requires Qt Quick")
def test_changing_an_endpoint_drops_the_old_response_and_reports_invalid_art(tmp_path):
    start = DRAWN.index('            tryCompare(page,')
    end = DRAWN.index("            wait(300);", start)
    harness = DRAWN[:start] + """
            wait(300);  // on the wire by now, and the server answers only at 500
            page.source = "%(url)s".replace("/slow", "/small");
            tryCompare(page, "status", Image.Ready);
            compare(page.natural, Qt.size(32, 15));
            wait(650);
            compare(page.natural, Qt.size(32, 15));
            page.source = "%(url)s".replace("/slow", "/bad");
            tryCompare(page, "status", Image.Error);
            page.source = "%(url)s".replace("/slow", "/redirect");
            tryCompare(page, "status", Image.Error);
            page.source = "%(url)s".replace("/slow", "/small");
            tryCompare(page, "status", Image.Ready);
            compare(page.natural, Qt.size(32, 15));
""" + DRAWN[end:]
    # The redirect leads to another host in private space and is not followed:
    # XMLHttpRequest used to fetch it and throw the answer away.
    assert _fetches(tmp_path, False, "/slow", harness) == ["/slow", "/small", "/bad", "/redirect", "/small"]


@pytest.mark.skipif(shutil.which(RUNNER) is None, reason="requires Qt Quick")
def test_a_failed_station_picture_yields_to_its_logo_without_a_binding_loop(tmp_path):
    """Run the Playing page's actual handler against a non-image StreamUrl."""
    face = (UI / "FullRepresentation.qml").read_text(encoding="utf-8")
    start = face.index("CoverImage {\n                            id: artImage")
    end = face.index("\n                        }", start)
    page = face[start:end] + "\n}"
    harness = """
import QtQuick
import QtTest
import "%(ui)s"
import "%(ui)s/CoverLogic.js" as CoverLogic

Item {
    id: root
    width: 200; height: 200
    property string currentStationFavicon: "%(url)s".replace("/bad", "/small")
    function faviconSrc(url) { return url }
    function faviconCacheBroken(url) { test.fail("The healthy logo must stay cached") }
    Item {
        id: fullRepresentation
        anchors.fill: parent
        property var _brokenArtUrls: ({})
        readonly property string _bestArtUrl: CoverLogic.failedRecently(_brokenArtUrls, "%(url)s", Date.now())
            ? root.currentStationFavicon : "%(url)s"
        """ + page + """
    }
    TestCase {
        id: test
        name: "CoverFallback"
        when: windowShown
        function test_logo() {
            tryCompare(artImage, "status", Image.Ready)
            compare(artImage.source.toString(), root.currentStationFavicon)
            compare(artImage.natural, Qt.size(32, 15))
        }
    }
}
"""
    assert _fetches(tmp_path, False, "/bad", harness) == ["/bad", "/small"]
