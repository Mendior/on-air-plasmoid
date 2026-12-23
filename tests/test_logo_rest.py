# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A logo address that failed is left alone for a while.

A row scrolled back into view asked a dead address again, every time. The two
rows that draw a station's logo are lifted out of the applet and rebuilt here
over and over, and a server on the loopback counts what they ask. An icon
address that is really the station's stream never ends, so the same rows are
held to a time limit that closes the connection. The Playing page is held to
both in test_playing_logo.py, where the whole page stands.
"""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from qmlblocks import UI, block, never_ends, run_qml

MAIN = (UI / "main.qml").read_text(encoding="utf-8")
FACE = (UI / "FullRepresentation.qml").read_text(encoding="utf-8")
ROW = (UI / "MediaListItem.qml").read_text(encoding="utf-8")

SITES = {
    "station row": block(ROW, "id: faviconImage"),
    "search result": block(FACE, "catalogue favicons are"),
}


HARNESS = """
import QtQuick
import QtQuick.Effects
import QtTest
import "ui"

Item {
    id: root
    width: 100; height: 100
    property bool isConnected: true
    property var _favBroken: ({})
    property var _favMap: ({})
    property string currentStationFavicon: "URL"
    property var model: ({ name: "Radio", hostname: "http://127.0.0.1/live", favicon: "URL", index: 0 })
    function faviconCacheBroken(url) {}
    function faviconSelfHeal(hostname, index, name, failed) {}
    BOOK
    FAVICONSRC
    QtObject { id: webItem; property var model: root.model }
    QtObject { id: listItem; property int targetIndex: 0; property bool hovered: false }
    Loader {
        id: row
        active: false
        sourceComponent: Component {
            Item {
                width: 40; height: 40
                SITE
            }
        }
    }
    TestCase {
        name: "LogoRest"
        when: windowShown
        function draw() {
            row.active = true
            const picture = row.item.children[0]
            tryVerify(() => picture.status !== Image.Loading, 5000)
            wait(150)
            row.active = false
            wait(50)
        }
        TESTS
    }
}
"""

COMES_BACK = """
        function test_the_row_comes_back() {
            draw(); draw(); draw()
            // The network went and came back: every logo may be asked again.
            root.isConnected = false
            root.isConnected = true
            draw(); draw()
        }
"""

NEVER_ENDS = """
        function held() {
            let said = ""
            const ask = new XMLHttpRequest()
            ask.onreadystatechange = () => { if (ask.readyState === ask.DONE) said = ask.responseText }
            ask.open("GET", "REPORT")
            ask.send()
            tryVerify(() => said !== "", 5000)
            return Number(said)
        }
        function test_the_picture_that_never_ends() {
            row.active = true
            const picture = row.item.children[0]
            tryCompare(picture, "status", Image.Loading, 2000)
            wait(300)
            compare(held(), 1)
            tryVerify(() => picture.status !== Image.Loading, 8000, "still loading past its patience")
            wait(500)
            compare(held(), 0, "the connection is still open")
            // Given up is failed: the row drawn again does not start over.
            row.active = false
            wait(50)
            draw()
        }
"""


def _draw(tmp_path, site, handler, tests, patience=None):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_address[1]
    lines = [line.strip() for line in MAIN.splitlines()]
    book = next((line for line in lines if line.startswith("LogoBook {")), "")
    drawn = SITES[site]
    if patience:
        drawn = drawn.replace("LogoImage {", "LogoImage { patienceMs: %d" % patience, 1)
    try:
        run_qml(tmp_path, HARNESS.replace("TESTS", tests.replace("REPORT", base + "/report"))
                .replace("URL", base + "/logo.png")
                .replace("BOOK", book)
                .replace("FAVICONSRC", block(MAIN, "function faviconSrc(url) {"))
                .replace("SITE", drawn))
    finally:
        server.shutdown()
        server.server_close()


def _asks(tmp_path, site):
    asked: list[str] = []

    class Gone(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_error(404)

        def log_message(self, format, *args):
            pass

    _draw(tmp_path, site, Gone, COMES_BACK)
    return len(asked)


@pytest.mark.parametrize("site", list(SITES))
def test_a_logo_that_failed_is_not_asked_again_at_once(tmp_path, site):
    assert _asks(tmp_path, site) == 2, "one request, and one more when the network came back"


def test_a_deliberate_press_asks_for_the_station_s_logo_again():
    refresh = MAIN.split("function refreshServer(", 1)[1].split("\n    function ", 1)[0]
    assert "if (userInitiated !== false) logoBook.forgive(station.favicon);" in refresh


@pytest.mark.parametrize("site", list(SITES))
def test_a_logo_that_never_ends_is_let_go(tmp_path, site):
    asked: list[str] = []
    lock = threading.Lock()
    open_now = [0]

    class Endless(BaseHTTPRequestHandler):
        """Headers of a picture, then bytes for as long as anyone reads."""

        def do_GET(self):
            if self.path == "/report":
                body = str(open_now[0]).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            asked.append(self.path)
            with lock:
                open_now[0] += 1
            never_ends(self)
            with lock:
                open_now[0] -= 1

        def log_message(self, format, *args):
            pass

    _draw(tmp_path, site, Endless, NEVER_ENDS, patience=1500)
    assert len(asked) == 1, asked
