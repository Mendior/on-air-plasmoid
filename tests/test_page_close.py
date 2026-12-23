# SPDX-FileCopyrightText: 2026 Egon Greenberg
# SPDX-License-Identifier: LGPL-2.0-or-later
"""A settings page closed while the directory is still answering.

tst_pageclose holds the rule with stand-in requests. This runs the pages
against a slow server on 127.0.0.1 with Qt's own XMLHttpRequest, the way the
fault was met: leaving the Search page quickly logged "_clearXhrTimeout is
not defined" when the server list arrived after the page was gone. Nothing
outside 127.0.0.1 is asked.
"""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from qmlblocks import run_qml

pytestmark = pytest.mark.slow


class Slow(BaseHTTPRequestHandler):
    asked: list[str] = []

    def do_GET(self):
        Slow.asked.append(self.path)
        time.sleep(0.3)
        body = b"[]"
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass  # the page gave the request up

    def log_message(self, format, *args):
        pass


@pytest.fixture
def server():
    Slow.asked = []
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/" % httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


QML = """
import QtQuick
import QtTest

TestCase {
    id: tc
    name: "PageCloseOverTheWire"
    when: windowShown
    width: 800
    height: 600
    visible: true

    property QtObject plasmoid: QtObject {
        property QtObject configuration: QtObject {
            property string servers: ""
            property real speedfactor: 1
            function writeConfig() {}
        }
    }
    function i18n(s) { return s }
    function i18np(one, many, n) { return n === 1 ? one : many }

    // Qt's own request, sent to the local server whatever address it is given.
    property int made: 0
    function local() {
        var real = new XMLHttpRequest()
        tc.made++
        return {
            HEADERS_RECEIVED: 2, LOADING: 3, DONE: 4,
            get readyState() { return real.readyState },
            get status() { return real.status },
            get responseText() { return real.responseText },
            get responseURL() { return real.responseURL },
            set onreadystatechange(handler) { real.onreadystatechange = handler },
            open: function(method, url) { real.open(method, "BASE?asked=" + encodeURIComponent(url)) },
            setRequestHeader: function(name, value) { real.setRequestHeader(name, value) },
            getResponseHeader: function(name) { return real.getResponseHeader(name) },
            send: function() { real.send() },
            abort: function() { real.abort() }
        }
    }
    function leave(file, props, act) {
        failOnWarning(/ReferenceError|TypeError|is not defined/)
        var c = Qt.createComponent(Qt.resolvedUrl("ui/config/" + file))
        compare(c.status, Component.Ready, c.errorString())
        var page = c.createObject(tc, props)
        verify(page !== null)
        if (act) act(page)
        verify(tc.made > 0, "the page asked nothing")
        page.destroy()
        // The server answers 0.3 s after it is asked.
        wait(900)
    }

    function test_leaving_the_search_page_before_the_answer() {
        plasmoid.configuration.servers = "[]"
        leave("configSearch.qml", { makeRequest: local, makeCheckRequest: local })
        compare(tc.made, 1, "the server list answered after the page was gone and a search followed")
    }

    function test_leaving_the_stations_page_during_a_logo_search() {
        tc.made = 0
        plasmoid.configuration.servers = JSON.stringify([
            { name: "Alpha", hostname: "http://a.invalid/s", favicon: "", active: true }])
        leave("configGeneral.qml", { makeRequest: local }, function(page) {
            verify(page.hasOwnProperty("makeRequest"), "no stand-in for the directory")
            page._apiServers = ["nobody@127.0.0.1:9/#"]
            page.fetchMissingLogos()
        })
        compare(tc.made, 1, "the search went on after the page was gone")
    }
}
"""


def test_a_page_closed_before_the_answer_does_nothing_more(tmp_path, server):
    run_qml(tmp_path, QML.replace("BASE", server), QT_FORCE_STDERR_LOGGING="1")
    assert len(Slow.asked) == 2, Slow.asked
